"""O simulador de voos publica so o que o pipeline aceita, e nada pos-partida."""

import json
from datetime import date, datetime, timezone

import pytest

from simulator_voos import _contract_paths, build_query, departure_offset, invalid_event, load_contract, parse_args, to_event

CONTRACT = load_contract()
FEATURES = [spec["name"] for spec in CONTRACT["features"]]
NOW = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
ROW = {
    "nr_voo": 9609,
    "dt_referencia": date(2024, 12, 20),
    "dt_partida_prevista": datetime(2024, 12, 20, 18, 0),
    "sg_empresa_icao": "GLO", "sg_icao_origem": "SBGO", "sg_icao_destino": "SBGR",
    "cd_tipo_linha": "N", "sg_equipamento_icao": "B738", "dia_semana": "6", "mes": "12",
    "nr_assentos_ofertados": 186, "hora_partida_prevista": 18, "duracao_prevista_min": 75,
    "clima_temperatura_c": 27.0, "clima_umidade_relativa_pct": 74.0, "clima_velocidade_vento_kmh": 14.8,
    "clima_rajada_vento_kmh": None, "clima_visibilidade_m": 9999.0, "clima_pressao_hpa": 1012.0,
    "clima_cobertura_nuvens": "SCT", "clima_altura_nuvens_m": 900.0, "clima_fenomenos": "TS",
}


def test_query_enumera_colunas_sem_rotulo_nem_select_estrela():
    sql = build_query("proj", CONTRACT)
    assert "SELECT *" not in sql.upper()
    assert "tb_anac_gold_features_atraso_clima" in sql
    for name in FEATURES:
        assert name in sql
    for proibido in [*CONTRACT["forbidden_inputs"], "atrasou", "faixa_atraso"]:
        assert proibido not in sql.split("FROM")[0], f"{proibido} no SELECT"


def test_query_aceita_clima_ausente_e_exige_o_resto():
    sql = build_query("proj", CONTRACT)
    assert "nr_assentos_ofertados IS NOT NULL" in sql
    assert "(clima_umidade_relativa_pct IS NULL OR clima_umidade_relativa_pct >= 0)" in sql


def test_evento_desloca_a_partida_e_guarda_a_chave_original():
    offset = departure_offset(date(2024, 12, 20), NOW.date())
    event = to_event(ROW, FEATURES, offset, "run-1", NOW)
    assert event["dt_partida_prevista"] == "2026-12-04T18:00:00"
    assert event["dt_partida_prevista_original"] == "2024-12-20T18:00:00"
    assert event["dt_referencia_original"] == "2024-12-20"
    assert event["nr_voo"] == "9609"
    assert event["simulation_run_id"] == "run-1"
    # o voo continua sendo o programado: dia da semana e mes do historico
    assert event["dia_semana"] == "6"


def test_todo_evento_publicado_passa_no_pipeline():
    # simulador e pipeline compartilham o contrato: o que um publica o outro aceita
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dataflow"))
    from pipeline.transforms import InvalidEvent, parse_voo_event

    offset = departure_offset(date(2024, 12, 20), NOW.date())
    event = to_event(ROW, FEATURES, offset, "run-1", NOW)
    row = parse_voo_event(json.dumps(event).encode(), CONTRACT)
    assert row["event_id"] == event["event_id"]
    with pytest.raises(InvalidEvent, match="fora do contrato"):
        parse_voo_event(json.dumps(invalid_event("run-1", NOW)).encode(), CONTRACT)


@pytest.mark.parametrize("argv", [["--hora-inicial", "24"], ["--limite", "0"]])
def test_argumentos_fora_da_faixa(argv):
    with pytest.raises(SystemExit):
        parse_args(["--project", "p", *argv])


def test_contrato_e_encontrado_na_imagem_e_no_repositorio():
    from pathlib import Path

    # na imagem o codigo fica em /app, sem dois niveis acima
    assert Path("/app/schemas/features.json") in _contract_paths(Path("/app/simulator_voos.py"))
    repo = Path("/r/streaming/producer/simulator_voos.py")
    assert Path("/r/schemas/features.json") in _contract_paths(repo)
