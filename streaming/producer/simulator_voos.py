"""Simulador de voos programados: rele o historico e republica no Pub/Sub.

Le voos reais de um dia da Gold com clima (tb_anac_gold_features_atraso_clima),
desloca a partida prevista para hoje e publica um evento por voo em anac-voos.
O Dataflow consome cada evento, chama a API de predicao e grava o resultado.
Nenhuma fonte externa e consultada: a API da ANAC e a IEM nunca sao chamadas.

O evento leva so o que se sabe antes da decolagem: as 19 features do contrato
(o clima e o METAR mais recente antes da partida, casado na Gold) e as chaves
do voo. Atraso real, situacao e horario real ficam na Gold e so voltam a se
encontrar com a predicao na reconciliacao.

Roda no terminal ou como Cloud Run Job (anac-simulador-voos), disparado pelo n8n.

Uso:
    python -m simulator_voos --project $PROJECT --topic anac-voos \\
        --data-referencia 2024-12-20 --limite 200 --por-segundo 10
    python -m simulator_voos --project $PROJECT --invalido   # 1 evento para o dead-letter
"""

import argparse
import json
import logging
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

def _contract_paths(here: Path) -> tuple[Path, ...]:
    """Onde procurar o contrato: na imagem, ao lado do codigo (/app/schemas);
    no repositorio, dois niveis acima. Na imagem /app nao tem dois niveis
    acima, por isso o calculo nao usa parents[2] direto."""
    return tuple(base / "schemas" / "features.json" for base in (here.parent, *here.parents[1:3]))


_CONTRACT_PATHS = _contract_paths(Path(__file__).resolve())

logger = logging.getLogger("anac-simulador-voos")


def load_contract() -> dict[str, Any]:
    for path in _CONTRACT_PATHS:
        if path.is_file():
            with path.open(encoding="utf-8") as f:
                return json.load(f)
    raise FileNotFoundError(f"schemas/features.json nao encontrado em {_CONTRACT_PATHS}")


def contract_filters(contract: dict[str, Any]) -> list[str]:
    """Condicoes SQL equivalentes ao contrato.

    O historico tem ~0,03% de linhas sujas (assentos negativos, equipamento
    nulo). O pipeline as recusaria; o simulador nem as publica, para que a demo
    do dead-letter seja um passo explicito (--invalido), nao um acaso.
    Feature nullable (clima) pode faltar: so o valor preenchido e checado.
    """
    conditions = []
    for spec in contract["features"]:
        name = spec["name"]
        nullable = spec.get("nullable", False)
        checks = []
        if "pattern" in spec:
            checks.append(f"REGEXP_CONTAINS({name}, r'{spec['pattern']}')")
        if "enum" in spec:
            values = ", ".join(f"'{v}'" for v in spec["enum"])
            checks.append(f"{name} IN ({values})")
        if "minimum" in spec:
            checks.append(f"{name} >= {spec['minimum']}")
        if "maximum" in spec:
            checks.append(f"{name} <= {spec['maximum']}")
        if nullable:
            conditions += [f"({name} IS NULL OR {check})" for check in checks]
        else:
            conditions += [f"{name} IS NOT NULL", *checks]
    return conditions


def build_query(project: str, contract: dict[str, Any]) -> str:
    feature_names = [spec["name"] for spec in contract["features"]]
    # colunas enumeradas a partir do contrato; nunca SELECT *. O rotulo
    # (atrasou) e o atraso real ficam de fora de proposito
    columns = ",\n  ".join(["nr_voo", "dt_referencia", "dt_partida_prevista", *feature_names])
    filters = "\n  AND ".join(
        [
            "dt_referencia = @data_referencia",
            "hora_partida_prevista >= @hora_inicial",
            "nr_voo IS NOT NULL",
            *contract_filters(contract),
        ]
    )
    return f"""
SELECT
  {columns}
FROM `{project}.tf_anac.tb_anac_gold_features_atraso_clima`
WHERE {filters}
ORDER BY dt_partida_prevista, sg_empresa_icao, nr_voo
LIMIT @limite
"""


def departure_offset(reference_day: date, today: date) -> timedelta:
    """Desloca o dia de referencia inteiro para hoje, mantendo a hora do voo.

    As features dia_semana e mes continuam as do historico: o modelo precisa
    ver o voo como ele foi programado, nao a data da demo.
    """
    return datetime.combine(today, datetime.min.time()) - datetime.combine(reference_day, datetime.min.time())


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def to_event(row: dict[str, Any], feature_names: list[str], offset: timedelta, run_id: str, now: datetime) -> dict[str, Any]:
    original = row["dt_partida_prevista"]
    event = {name: row[name] for name in feature_names}
    event.update(
        {
            "event_id": str(uuid.uuid4()),
            "event_ts": now.astimezone(timezone.utc).isoformat(),
            "nr_voo": str(row["nr_voo"]),
            "dt_partida_prevista": (original + offset).isoformat(),
            "dt_referencia_original": _iso(row["dt_referencia"]),
            "dt_partida_prevista_original": original.isoformat(),
            "simulation_run_id": run_id,
        }
    )
    return event


def invalid_event(run_id: str, now: datetime) -> dict[str, Any]:
    """Evento com campo pos-partida: o pipeline recusa e manda ao dead-letter."""
    return {
        "event_id": f"invalido-{uuid.uuid4()}",
        "event_ts": now.astimezone(timezone.utc).isoformat(),
        "nr_voo": "0000",
        "dt_partida_prevista": now.replace(tzinfo=None, microsecond=0).isoformat(),
        "simulation_run_id": run_id,
        "sg_empresa_icao": "GLO",
        "ds_situacao_partida": "Atraso 30-60",
    }


def fetch_rows(project: str, reference_day: date, hour: int, limit: int, contract: dict[str, Any]) -> list[dict[str, Any]]:
    from google.cloud import bigquery

    client = bigquery.Client(project=project)
    job = client.query(
        build_query(project, contract),
        job_config=bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("data_referencia", "DATE", reference_day),
                bigquery.ScalarQueryParameter("hora_inicial", "INT64", hour),
                bigquery.ScalarQueryParameter("limite", "INT64", limit),
            ]
        ),
    )
    rows = [dict(r.items()) for r in job.result()]
    # a Gold e a fonte; se ela nao devolveu nada, nao finge que publicou
    if not rows:
        raise RuntimeError(f"nenhum voo na Gold para {reference_day} a partir das {hour}h")
    return rows


def publish(events: Iterable[dict[str, Any]], project: str, topic: str, per_second: float) -> int:
    from google.cloud import pubsub_v1

    publisher = pubsub_v1.PublisherClient()
    topic_path = publisher.topic_path(project, topic)
    interval = 1.0 / per_second if per_second > 0 else 0.0
    futures = []
    for i, event in enumerate(events, start=1):
        futures.append(publisher.publish(topic_path, json.dumps(event).encode("utf-8")))
        if i % 25 == 0:
            logger.info("%d eventos publicados", i)
        if interval:
            time.sleep(interval)
    # confirma cada publicacao: falha aqui e erro, nao silencio
    for future in futures:
        future.result(timeout=60)
    return len(futures)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True)
    parser.add_argument("--topic", default="anac-voos")
    parser.add_argument("--data-referencia", type=date.fromisoformat, default=date(2024, 12, 20),
                        help="dia do historico a reler (AAAA-MM-DD); o padrao esta no periodo de avaliacao")
    parser.add_argument("--hora-inicial", type=int, default=6, help="primeira hora de partida prevista (0-23)")
    parser.add_argument("--limite", type=int, default=200, help="maximo de voos publicados")
    parser.add_argument("--por-segundo", type=float, default=10.0, help="ritmo de publicacao (0 = sem pausa)")
    parser.add_argument("--run-id", help="identificador da execucao (o n8n informa o seu); padrao: gerado")
    parser.add_argument("--invalido", action="store_true", help="publica tambem 1 evento fora do contrato")
    parser.add_argument("--dry-run", action="store_true", help="imprime os eventos em vez de publicar")
    args = parser.parse_args(argv)
    if not 0 <= args.hora_inicial <= 23:
        parser.error("--hora-inicial deve ficar entre 0 e 23")
    if args.limite < 1:
        parser.error("--limite deve ser positivo")
    return args


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)
    contract = load_contract()
    feature_names = [spec["name"] for spec in contract["features"]]
    now = datetime.now(timezone.utc)
    run_id = args.run_id or f"sim-voos-{now:%Y%m%dT%H%M%S}"

    rows = fetch_rows(args.project, args.data_referencia, args.hora_inicial, args.limite, contract)
    offset = departure_offset(args.data_referencia, now.date())
    events = [to_event(r, feature_names, offset, run_id, now) for r in rows]
    if args.invalido:
        events.append(invalid_event(run_id, now))
    logger.info("run_id=%s voos=%d data_referencia=%s", run_id, len(events), args.data_referencia)

    if args.dry_run:
        for event in events[:5]:
            print(json.dumps(event, ensure_ascii=False))
        return 0
    sent = publish(events, args.project, args.topic, args.por_segundo)
    # o n8n procura esta linha no log do job
    logger.info("concluido: run_id=%s publicados=%d topico=%s", run_id, sent, args.topic)
    return 0


if __name__ == "__main__":
    sys.exit(main())
