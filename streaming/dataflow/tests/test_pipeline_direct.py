"""Roda o DoFn de validacao no DirectRunner, sem Pub/Sub nem BigQuery."""

import json
from datetime import datetime, timezone

import apache_beam as beam
from apache_beam.io.gcp.pubsub import PubsubMessage
from apache_beam.testing.test_pipeline import TestPipeline
from apache_beam.testing.util import assert_that, equal_to

from pipeline.run import DEAD_LETTER, ParseEvent, load_contract
from tests.test_transforms import EVENTO

CONTRACT = load_contract()


def test_dofn_separa_validos_e_dead_letter():
    publish = datetime(2026, 10, 23, 14, 0, 3, tzinfo=timezone.utc)
    valido = PubsubMessage(json.dumps(EVENTO).encode(), {}, publish_time=publish)
    invalido = PubsubMessage(json.dumps({**EVENTO, "ds_situacao_partida": "x"}).encode(), {}, publish_time=publish)
    lixo = PubsubMessage(b"nao e json", {}, publish_time=publish)

    with TestPipeline() as p:
        out = (
            p
            | beam.Create([valido, invalido, lixo])
            | beam.ParDo(ParseEvent(CONTRACT)).with_outputs(DEAD_LETTER, main="validos")
        )
        assert_that(out.validos | "ids" >> beam.Map(lambda r: r["event_id"]), equal_to([EVENTO["event_id"]]), label="validos")
        assert_that(
            out[DEAD_LETTER] | "erros" >> beam.Map(lambda b: json.loads(b)["error"].split(":")[0]),
            equal_to(["campos fora do contrato", "mensagem nao e JSON UTF-8"]),
            label="dead_letter",
        )


# ------------------------------------------- ramo de voos, com API local ---

import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402

from pipeline.inference import PoliticaRetry  # noqa: E402
from pipeline.run import ParseVooEvent, PreverAtraso  # noqa: E402
from tests.test_transforms import VOO  # noqa: E402

FEATURES = [spec["name"] for spec in CONTRACT["features"]]


class ApiInstavel(BaseHTTPRequestHandler):
    """API local: a primeira chamada devolve 503, as demais respondem."""

    chamadas: list[int] = []

    def do_POST(self):  # noqa: N802
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ApiInstavel.chamadas.append(len(corpo["voos"]))
        if len(ApiInstavel.chamadas) == 1:
            self.send_response(503)
            self.end_headers()
            return
        resposta = {
            "predicoes": [{"prob_atraso": 0.61, "nivel_risco": "alto"} for _ in corpo["voos"]],
            "modelo": "fake", "contrato_versao": 2, "predito_em": "2026-12-04T13:00:00+00:00",
        }
        dados = json.dumps(resposta).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def log_message(self, *args):
        pass


def _api_local(handler):
    servidor = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor, f"http://127.0.0.1:{servidor.server_port}"


def test_voos_sao_preditos_em_lote_com_retry():
    ApiInstavel.chamadas = []
    servidor, url = _api_local(ApiInstavel)
    publish = datetime(2026, 12, 4, 13, 0, 1, tzinfo=timezone.utc)
    voos = [PubsubMessage(json.dumps({**VOO, "event_id": f"v{i}"}).encode(), {}, publish_time=publish) for i in range(3)]
    invalido = PubsubMessage(json.dumps({**VOO, "event_id": "x", "atrasou": 1}).encode(), {}, publish_time=publish)
    politica = PoliticaRetry(max_tentativas=3, espera_inicial_s=0.01)
    try:
        with TestPipeline() as p:
            validados = (
                p
                | beam.Create([*voos, invalido])
                | beam.ParDo(ParseVooEvent(CONTRACT)).with_outputs(DEAD_LETTER, main="validos")
            )
            preditos = (
                validados.validos
                | beam.BatchElements(min_batch_size=3, max_batch_size=3)
                | beam.ParDo(PreverAtraso(url, FEATURES, politica, 5.0, autenticar=False)).with_outputs(
                    DEAD_LETTER, main="enriquecidos"
                )
            )
            assert_that(
                preditos.enriquecidos | beam.Map(lambda r: (r["event_id"], r["prob_atraso"], r["tentativas_api"])),
                equal_to([("v0", 0.61, 2), ("v1", 0.61, 2), ("v2", 0.61, 2)]),
                label="enriquecidos",
            )
            assert_that(
                validados[DEAD_LETTER] | "etapa" >> beam.Map(lambda b: json.loads(b)["etapa"]),
                equal_to(["validacao"]),
                label="dead_letter_validacao",
            )
    finally:
        servidor.shutdown()
    # um lote de 3 voos = uma requisicao; a primeira falhou e foi repetida
    assert ApiInstavel.chamadas == [3, 3]


class ApiForaDoAr(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(503)
        self.end_headers()

    def log_message(self, *args):
        pass


def test_api_fora_do_ar_manda_lote_para_dead_letter_sem_derrubar():
    servidor, url = _api_local(ApiForaDoAr)
    msg = PubsubMessage(json.dumps(VOO).encode(), {}, publish_time=datetime(2026, 12, 4, tzinfo=timezone.utc))
    politica = PoliticaRetry(max_tentativas=2, espera_inicial_s=0.01)
    try:
        with TestPipeline() as p:
            preditos = (
                p
                | beam.Create([msg])
                | beam.ParDo(ParseVooEvent(CONTRACT)).with_outputs(DEAD_LETTER, main="validos")
            ).validos | beam.BatchElements(min_batch_size=1, max_batch_size=1) | beam.ParDo(
                PreverAtraso(url, FEATURES, politica, 5.0, autenticar=False)
            ).with_outputs(DEAD_LETTER, main="enriquecidos")
            assert_that(preditos.enriquecidos, equal_to([]), label="nada_gravado")
            assert_that(
                preditos[DEAD_LETTER] | beam.Map(lambda b: (json.loads(b)["etapa"], "apos 2 tentativas" in json.loads(b)["error"])),
                equal_to([("inferencia", True)]),
                label="dead_letter_inferencia",
            )
    finally:
        servidor.shutdown()
