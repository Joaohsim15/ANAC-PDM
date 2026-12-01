-- ============================================================================
-- Orquestracao - frescor dos fluxos de streaming, lido pelo TF-02 do n8n
-- ----------------------------------------------------------------------------
-- Uma linha por fluxo nos ultimos 15 min de processamento. O filtro em
-- DATE(event_ts) limita a varredura as particoes de ontem e hoje.
-- Fluxo parado aparece com eventos_15min = 0 e segundos_desde_ultimo NULL.
-- ============================================================================

CREATE OR REPLACE VIEW `${PROJECT_ID}.tf_anac.vw_anac_saude_streaming`
OPTIONS (description = "Frescor, lag e latencia dos fluxos de streaming nos ultimos 15 min.")
AS
WITH metar AS (
  SELECT ingest_ts, publish_ts
  FROM `${PROJECT_ID}.tf_anac.tb_anac_stream_metar`
  WHERE DATE(event_ts) BETWEEN DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY) AND CURRENT_DATE()
    AND ingest_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 15 MINUTE)
),
voos AS (
  SELECT ingest_ts, publish_ts, latencia_api_ms, tentativas_api
  FROM `${PROJECT_ID}.tf_anac.tb_anac_stream_voos_predicoes`
  WHERE DATE(event_ts) BETWEEN DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY) AND CURRENT_DATE()
    AND ingest_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 15 MINUTE)
)
SELECT
  'metar'                                                          AS fluxo,
  COUNT(*)                                                         AS eventos_15min,
  MAX(ingest_ts)                                                   AS ultimo_ingest,
  TIMESTAMP_DIFF(CURRENT_TIMESTAMP(), MAX(ingest_ts), SECOND)      AS segundos_desde_ultimo,
  ROUND(APPROX_QUANTILES(TIMESTAMP_DIFF(ingest_ts, publish_ts, MILLISECOND), 100)[OFFSET(95)] / 1000, 2) AS lag_p95_s,
  CAST(NULL AS FLOAT64)                                            AS latencia_api_p95_ms,
  CAST(NULL AS INT64)                                              AS repeticoes_api
FROM metar
UNION ALL
SELECT
  'voos_predicoes',
  COUNT(*),
  MAX(ingest_ts),
  TIMESTAMP_DIFF(CURRENT_TIMESTAMP(), MAX(ingest_ts), SECOND),
  ROUND(APPROX_QUANTILES(TIMESTAMP_DIFF(ingest_ts, publish_ts, MILLISECOND), 100)[OFFSET(95)] / 1000, 2),
  APPROX_QUANTILES(latencia_api_ms, 100)[OFFSET(95)],
  COUNTIF(tentativas_api > 1)
FROM voos;
