"""Voos de exemplo prontos para o formulario, copiados de api/app/main.py::EXEMPLOS.

Dados estaticos, nao o contrato de features (esse continua vindo so de
schemas/features.json via schema.py). O exemplo "invalido" de main.py nao
entra aqui: serve para testar a validacao da API pelo /docs, nao para
preencher um formulario de demonstracao.
"""

from __future__ import annotations

from typing import Any

_VOO_EXEMPLO: dict[str, Any] = {
    "sg_empresa_icao": "GLO",
    "sg_icao_origem": "SBGO",
    "sg_icao_destino": "SBGR",
    "cd_tipo_linha": "N",
    "sg_equipamento_icao": "B738",
    "dia_semana": "6",
    "mes": "12",
    "nr_assentos_ofertados": 186,
    "hora_partida_prevista": 18,
    "duracao_prevista_min": 75,
}

EXEMPLOS: dict[str, dict[str, Any]] = {
    "com_trovoada": {
        "titulo": "Com METAR: trovoada (TS) na origem",
        "voo": {
            **_VOO_EXEMPLO,
            "clima_temperatura_c": 27.0,
            "clima_umidade_relativa_pct": 74.0,
            "clima_velocidade_vento_kmh": 14.8,
            "clima_rajada_vento_kmh": None,
            "clima_visibilidade_m": 9999.0,
            "clima_pressao_hpa": 1012.0,
            "clima_cobertura_nuvens": "SCT",
            "clima_altura_nuvens_m": 900.0,
            "clima_fenomenos": "TS",
        },
    },
    "sem_estacao": {
        "titulo": "Sem METAR: aerodromo sem estacao, clima nulo",
        "voo": dict(_VOO_EXEMPLO),
    },
}
