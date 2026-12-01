"""Pipeline Beam de streaming, com dois ramos no mesmo job.

METAR (ingestao):
    anac-metar -> valida contra o contrato -> tb_anac_stream_metar
                                           └─> anac-metar-dlq (fora do contrato)

Voos programados (inferencia em tempo real):
    anac-voos -> valida -> agrupa em lotes (BatchElements)
              -> POST /predict/lote na API do Cloud Run (retry com backoff)
              -> evento + probabilidade -> tb_anac_stream_voos_predicoes
              └─> anac-voos-dlq (fora do contrato ou API indisponivel)

Os dois ramos compartilham schemas/features.json com a API. Um job so, e nao
dois, porque o Dataflow cobra por worker ligado.

Uso (Dataflow): ver scripts/tf/dataflow_start.sh, que passa todos os argumentos.
"""

import argparse
import json
import logging
import time
from pathlib import Path

import apache_beam as beam
from apache_beam.io.gcp.bigquery import BigQueryDisposition, WriteToBigQuery
from apache_beam.io.gcp.bigquery_tools import RetryStrategy
from apache_beam.io.gcp.pubsub import ReadFromPubSub, WriteToPubSub
from apache_beam.metrics import Metrics
from apache_beam.options.pipeline_options import PipelineOptions, SetupOptions, StandardOptions

from pipeline.inference import (
    ClienteApiPredicao,
    FalhaInferencia,
    PoliticaRetry,
    TokenIdentidadeGoogle,
    chamar_com_retry,
    enriquecer,
    payload_do_evento,
)
from pipeline.transforms import (
    METAR_EVENT_FIELDS,
    VOO_EVENT_FIELDS,
    InvalidEvent,
    dead_letter_record,
    metar_feature_names,
    parse_event,
    parse_voo_event,
)

DEAD_LETTER = "dead_letter"
# lido no lancamento e serializado junto com o DoFn: os workers nao leem arquivo
CONTRACT_PATH = Path(__file__).resolve().parents[3] / "schemas" / "features.json"



class ParseEvent(beam.DoFn):
    """Valida cada mensagem; as invalidas saem pela tag de dead-letter."""

    def __init__(self, contract: dict) -> None:
        self._contract = contract
        self._valid = Metrics.counter("anac", "eventos_validos")
        self._invalid = Metrics.counter("anac", "eventos_dead_letter")

    def process(self, message):
        try:
            row = parse_event(message.data, self._contract, publish_ts=message.publish_time)
        except InvalidEvent as exc:
            self._invalid.inc()
            logging.warning("evento invalido: %s", exc)
            yield beam.pvalue.TaggedOutput(DEAD_LETTER, dead_letter_record(message.data, str(exc)))
            return
        self._valid.inc()
        yield row


class ParseVooEvent(beam.DoFn):
    """Valida o evento de voo programado; os invalidos nem chegam a API."""

    def __init__(self, contract: dict) -> None:
        self._contract = contract
        self._valid = Metrics.counter("anac", "voos_validos")
        self._invalid = Metrics.counter("anac", "voos_dead_letter_validacao")

    def process(self, message):
        try:
            row = parse_voo_event(message.data, self._contract, publish_ts=message.publish_time)
        except InvalidEvent as exc:
            self._invalid.inc()
            logging.warning("voo invalido: %s", exc)
            yield beam.pvalue.TaggedOutput(DEAD_LETTER, dead_letter_record(message.data, str(exc)))
            return
        self._valid.inc()
        yield row


class PreverAtraso(beam.DoFn):
    """Recebe um lote de voos validos, chama a API uma vez e enriquece cada um.

    O cliente HTTP nasce no setup() (uma sessao por worker, reaproveitada entre
    lotes), e nao no construtor: o DoFn e serializado e enviado aos workers.
    """

    def __init__(
        self,
        api_url: str,
        feature_names: list[str],
        politica: PoliticaRetry,
        timeout_s: float,
        autenticar: bool = True,
    ) -> None:
        self._api_url = api_url
        self._feature_names = feature_names
        self._politica = politica
        self._timeout_s = timeout_s
        self._autenticar = autenticar
        self._cliente: ClienteApiPredicao | None = None
        self._ok = Metrics.counter("anac", "voos_preditos")
        self._falhas = Metrics.counter("anac", "voos_dead_letter_inferencia")
        self._repeticoes = Metrics.counter("anac", "api_repeticoes")
        self._tamanho_lote = Metrics.distribution("anac", "api_tamanho_lote")
        self._latencia = Metrics.distribution("anac", "api_latencia_ms")

    def setup(self) -> None:
        token = TokenIdentidadeGoogle(self._api_url) if self._autenticar else None
        self._cliente = ClienteApiPredicao(self._api_url, timeout_s=self._timeout_s, provedor_token=token)

    def _ao_repetir(self, tentativa: int, erro: Exception) -> None:
        self._repeticoes.inc()
        logging.warning("API falhou na tentativa %d, repetindo: %s", tentativa, erro)

    def process(self, lote: list[dict]):
        assert self._cliente is not None
        voos = [payload_do_evento(evento, self._feature_names) for evento in lote]
        self._tamanho_lote.update(len(lote))
        inicio = time.perf_counter()
        try:
            resposta, tentativas = chamar_com_retry(
                lambda: self._cliente.prever(voos), self._politica, ao_repetir=self._ao_repetir
            )
        except FalhaInferencia as exc:
            # o lote inteiro vai para o dead-letter com o motivo; o pipeline segue
            self._falhas.inc(len(lote))
            logging.error("lote de %d voos sem predicao: %s", len(lote), exc)
            for evento in lote:
                payload = json.dumps(evento, ensure_ascii=False, default=str).encode("utf-8")
                yield beam.pvalue.TaggedOutput(
                    DEAD_LETTER, dead_letter_record(payload, str(exc), etapa="inferencia")
                )
            return
        latencia_ms = (time.perf_counter() - inicio) * 1000
        self._latencia.update(int(latencia_ms))
        self._ok.inc(len(lote))
        yield from enriquecer(lote, resposta, tentativas, latencia_ms)


def bigquery_schema_voos(contract: dict) -> dict:
    """Evento de voo + features do contrato + o que a API acrescentou."""
    fields = [
        {"name": "event_id", "type": "STRING", "mode": "REQUIRED"},
        {"name": "event_ts", "type": "TIMESTAMP", "mode": "REQUIRED"},
        {"name": "publish_ts", "type": "TIMESTAMP", "mode": "NULLABLE"},
        {"name": "ingest_ts", "type": "TIMESTAMP", "mode": "REQUIRED"},
    ]
    fields += [
        {"name": name, "type": bq_type, "mode": "NULLABLE"}
        for name, bq_type in VOO_EVENT_FIELDS.items()
        if name not in ("event_id", "event_ts")
    ]
    fields += [{"name": s["name"], "type": s["type"], "mode": "NULLABLE"} for s in contract["features"]]
    fields += [
        {"name": "prob_atraso", "type": "FLOAT64", "mode": "REQUIRED"},
        {"name": "nivel_risco", "type": "STRING", "mode": "NULLABLE"},
        {"name": "modelo", "type": "STRING", "mode": "NULLABLE"},
        {"name": "contrato_versao", "type": "INT64", "mode": "NULLABLE"},
        {"name": "predito_em", "type": "TIMESTAMP", "mode": "NULLABLE"},
        {"name": "latencia_api_ms", "type": "FLOAT64", "mode": "NULLABLE"},
        {"name": "tentativas_api", "type": "INT64", "mode": "NULLABLE"},
    ]
    return {"fields": fields}


def bigquery_schema(contract: dict) -> dict:
    fields = [
        {"name": "event_id", "type": "STRING", "mode": "REQUIRED"},
        {"name": "event_ts", "type": "TIMESTAMP", "mode": "REQUIRED"},
        {"name": "publish_ts", "type": "TIMESTAMP", "mode": "NULLABLE"},
        {"name": "ingest_ts", "type": "TIMESTAMP", "mode": "REQUIRED"},
    ]
    fields += [
        {"name": name, "type": bq_type, "mode": "NULLABLE"}
        for name, bq_type in METAR_EVENT_FIELDS.items()
        if name not in ("event_id", "event_ts")
    ]
    feature_names = metar_feature_names(contract)
    fields += [
        {"name": s["name"], "type": s["type"], "mode": "NULLABLE"}
        for s in contract["features"]
        if s["name"] in feature_names
    ]
    return {"fields": fields}


def load_contract(path: Path = CONTRACT_PATH) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _gravar_bigquery(table: str, schema: dict) -> WriteToBigQuery:
    return WriteToBigQuery(
        table=table,
        schema=schema,
        # a tabela e criada antes pelo SQL versionado (particionada e clusterizada)
        create_disposition=BigQueryDisposition.CREATE_NEVER,
        write_disposition=BigQueryDisposition.WRITE_APPEND,
        # streaming inserts aceitam DATETIME/TIMESTAMP como texto ISO e gravam em segundos
        method=WriteToBigQuery.Method.STREAMING_INSERTS,
        insert_retry_strategy=RetryStrategy.RETRY_ON_TRANSIENT_ERROR,
    )


def build_voos_branch(pipeline: beam.Pipeline, args: argparse.Namespace, contract: dict) -> None:
    feature_names = [spec["name"] for spec in contract["features"]]
    politica = PoliticaRetry(max_tentativas=args.api_max_tentativas)
    parsed = (
        pipeline
        | "LerVoos" >> ReadFromPubSub(subscription=args.voos_subscription, with_attributes=True)
        | "ValidarVoo" >> beam.ParDo(ParseVooEvent(contract)).with_outputs(DEAD_LETTER, main="validos")
    )
    preditos = (
        parsed.validos
        # agrupa os voos que chegam juntos: uma requisicao HTTP por lote, nao
        # por voo. O teto de espera garante que um voo isolado nao fica parado
        # esperando o lote encher
        | "AgruparEmLotes" >> beam.BatchElements(
            min_batch_size=1,
            max_batch_size=args.lote_max,
            max_batch_duration_secs=args.lote_espera_max_s,
        )
        | "ChamarApiPredicao" >> beam.ParDo(
            PreverAtraso(args.api_url, feature_names, politica, args.api_timeout_s, autenticar=not args.api_sem_token)
        ).with_outputs(DEAD_LETTER, main="enriquecidos")
    )
    _ = preditos.enriquecidos | "GravarPredicoes" >> _gravar_bigquery(
        args.voos_output_table, bigquery_schema_voos(contract)
    )
    _ = (
        (parsed[DEAD_LETTER], preditos[DEAD_LETTER])
        | "JuntarDeadLetterVoos" >> beam.Flatten()
        | "PublicarDeadLetterVoos" >> WriteToPubSub(topic=args.voos_dead_letter_topic)
    )


def build_pipeline(pipeline: beam.Pipeline, args: argparse.Namespace, contract: dict) -> None:
    if args.domain in ("metar", "todos"):
        build_metar_branch(pipeline, args, contract)
    if args.domain in ("voos", "todos"):
        build_voos_branch(pipeline, args, contract)


def build_metar_branch(pipeline: beam.Pipeline, args: argparse.Namespace, contract: dict) -> None:
    parsed = (
        pipeline
        | "LerPubSub" >> ReadFromPubSub(subscription=args.input_subscription, with_attributes=True)
        | "Validar" >> beam.ParDo(ParseEvent(contract)).with_outputs(DEAD_LETTER, main="validos")
    )
    _ = parsed.validos | "GravarBigQuery" >> WriteToBigQuery(
        table=args.output_table,
        schema=bigquery_schema(contract),
        # a tabela e criada antes pelo SQL versionado (particionada e clusterizada)
        create_disposition=BigQueryDisposition.CREATE_NEVER,
        write_disposition=BigQueryDisposition.WRITE_APPEND,
        # streaming inserts aceitam DATETIME/TIMESTAMP como texto ISO e gravam em segundos
        method=WriteToBigQuery.Method.STREAMING_INSERTS,
        insert_retry_strategy=RetryStrategy.RETRY_ON_TRANSIENT_ERROR,
    )
    _ = parsed[DEAD_LETTER] | "PublicarDeadLetter" >> WriteToPubSub(topic=args.dead_letter_topic)


def parse_args(argv: list[str] | None = None) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--domain", choices=["metar", "voos", "todos"], default="todos",
        help="ramos do pipeline: metar (ingestao), voos (inferencia) ou os dois",
    )
    parser.add_argument("--contract", default=str(CONTRACT_PATH), help="caminho de schemas/features.json")
    # ramo METAR (nomes mantidos do T2: scripts/t2/dataflow_start_metar.sh)
    parser.add_argument("--input_subscription", help="assinatura de METAR")
    parser.add_argument("--output_table", help="PROJETO:DATASET.TABELA do METAR")
    parser.add_argument("--dead_letter_topic", help="dead-letter do METAR")
    # ramo de voos
    parser.add_argument("--voos_subscription")
    parser.add_argument("--voos_output_table", help="PROJETO:DATASET.TABELA das predicoes")
    parser.add_argument("--voos_dead_letter_topic")
    parser.add_argument("--api_url", help="URL base da API de predicao no Cloud Run")
    parser.add_argument("--lote_max", type=int, default=50, help="maximo de voos por chamada a API")
    parser.add_argument("--lote_espera_max_s", type=float, default=2.0, help="espera maxima para fechar um lote")
    parser.add_argument("--api_timeout_s", type=float, default=10.0)
    parser.add_argument("--api_max_tentativas", type=int, default=5)
    parser.add_argument("--api_sem_token", action="store_true", help="nao envia token (API local, testes)")
    args, beam_args = parser.parse_known_args(argv)

    obrigatorios = []
    if args.domain in ("metar", "todos"):
        obrigatorios += ["input_subscription", "output_table", "dead_letter_topic"]
    if args.domain in ("voos", "todos"):
        obrigatorios += ["voos_subscription", "voos_output_table", "voos_dead_letter_topic", "api_url"]
    faltando = [f"--{nome}" for nome in obrigatorios if not getattr(args, nome)]
    if faltando:
        parser.error(f"--domain {args.domain} exige {' '.join(faltando)}")
    return args, beam_args


def main(argv: list[str] | None = None) -> None:
    args, beam_args = parse_args(argv)

    options = PipelineOptions(beam_args)
    options.view_as(StandardOptions).streaming = True
    options.view_as(SetupOptions).save_main_session = False
    contract = load_contract(Path(args.contract))
    with beam.Pipeline(options=options) as pipeline:
        build_pipeline(pipeline, args, contract)


if __name__ == "__main__":
    logging.getLogger().setLevel(logging.INFO)
    main()
