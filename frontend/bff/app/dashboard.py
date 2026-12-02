"""Dashboard de operacao: saude do streaming, qualidade do modelo, orquestracao.

Le direto do BigQuery, das mesmas views e tabela que o monitoramento manual
(sql/orquestracao, sql/streaming, sql/gold) e o n8n (TF-02/TF-03) ja usam —
nenhuma consulta nova e agregacao e feita aqui, so SELECT nas views existentes.
Cache curto em memoria (30 s): o botao de atualizar pode ser clicado varias
vezes na apresentacao, e cada consulta tem custo real de BigQuery.

Cada uma das 4 consultas falha isoladamente (ex.: tabela nao existe nessa
sessao, sem permissao) sem derrubar as demais — mesma filosofia de
Promise.allSettled no React (predict/explain) e do "falha de log nao derruba
/predict" em api/app/main.py.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Protocol

logger = logging.getLogger("anac-frontend-bff")

_SQL_SAUDE_STREAMING = """
SELECT fluxo, eventos_15min, ultimo_ingest, segundos_desde_ultimo, lag_p95_s,
       latencia_api_p95_ms, repeticoes_api
FROM `{project}.{dataset}.vw_anac_saude_streaming`
"""

_SQL_DESEMPENHO_MODELO = """
SELECT voos, voos_reconciliados, taxa_real_atraso, prob_media,
       acuracia_limiar_50, brier, latencia_api_p95_ms, lag_p95_s
FROM `{project}.{dataset}.vw_anac_gold_desempenho_streaming`
"""

_SQL_ORQUESTRACAO = """
SELECT workflow, COUNT(*) AS execucoes, COUNTIF(status = 'ok') AS ok,
       COUNTIF(status = 'falha') AS falhas, COUNTIF(status = 'erro') AS erros,
       MAX(executado_em) AS ultima_execucao
FROM `{project}.{dataset}.tb_anac_orquestracao_log`
WHERE DATE(executado_em) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)
GROUP BY workflow
ORDER BY workflow
"""

_SQL_ALERTAS = """
SELECT executado_em, workflow, status, mensagem
FROM `{project}.{dataset}.tb_anac_orquestracao_log`
WHERE DATE(executado_em) >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)
  AND executado_em >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR)
  AND status != 'ok'
ORDER BY executado_em DESC
LIMIT 10
"""


class ExecutorQuery(Protocol):
    def __call__(self, sql: str) -> list[dict[str, Any]]: ...


class ClienteDashboardBigQuery:
    def __init__(
        self,
        project: str,
        dataset: str,
        executor: ExecutorQuery | None = None,
        cache_ttl_s: float = 30.0,
    ) -> None:
        self._project = project
        self._dataset = dataset
        self._executor = executor or self._executar_bigquery
        self._bq_client: Any = None
        self._cache: dict[str, Any] | None = None
        self._cache_ts = 0.0
        self._cache_ttl_s = cache_ttl_s

    def _executar_bigquery(self, sql: str) -> list[dict[str, Any]]:
        from google.cloud import bigquery

        if self._bq_client is None:
            self._bq_client = bigquery.Client(project=self._project or None)
        return [dict(linha.items()) for linha in self._bq_client.query(sql).result()]

    def _rodar(self, template: str) -> tuple[list[dict[str, Any]] | None, str | None]:
        sql = template.format(project=self._project, dataset=self._dataset)
        try:
            return self._executor(sql), None
        except Exception as exc:
            logger.warning("consulta do dashboard falhou: %s", exc)
            return None, str(exc)

    def coletar(self, forcar: bool = False) -> dict[str, Any]:
        agora = time.monotonic()
        if not forcar and self._cache is not None and agora - self._cache_ts < self._cache_ttl_s:
            return self._cache

        saude, erro_saude = self._rodar(_SQL_SAUDE_STREAMING)
        desempenho, erro_desempenho = self._rodar(_SQL_DESEMPENHO_MODELO)
        orquestracao, erro_orquestracao = self._rodar(_SQL_ORQUESTRACAO)
        alertas, erro_alertas = self._rodar(_SQL_ALERTAS)

        erros = {
            k: v
            for k, v in {
                "saude_streaming": erro_saude,
                "desempenho_modelo": erro_desempenho,
                "orquestracao": erro_orquestracao,
                "alertas_24h": erro_alertas,
            }.items()
            if v is not None
        }

        resultado = {
            "saude_streaming": saude,
            "desempenho_modelo": desempenho[0] if desempenho else None,
            "orquestracao": orquestracao,
            "alertas_24h": alertas,
            "erros": erros,
        }
        self._cache = resultado
        self._cache_ts = agora
        return resultado
