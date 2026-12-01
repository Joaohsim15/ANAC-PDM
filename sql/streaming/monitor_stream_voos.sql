-- ============================================================================
-- Streaming - consultas da demo: voos chegando ja com a predicao da API
-- Olha so os ultimos 15 min de processamento. O filtro em event_ts limita a
-- varredura as particoes de ontem e hoje.
-- ============================================================================

-- 1. Volume, lag e latencia da chamada a API
SELECT
  COUNT(DISTINCT event_id)                                                  AS voos_15min,
  COUNT(DISTINCT simulation_run_id)                                         AS execucoes_simulador,
  ROUND(AVG(prob_atraso), 4)                                                AS prob_media,
  ROUND(APPROX_QUANTILES(latencia_api_ms, 100)[OFFSET(95)], 1)              AS latencia_api_p95_ms,
  ROUND(AVG(TIMESTAMP_DIFF(predito_em, publish_ts, MILLISECOND)) / 1000, 2) AS lag_medio_ate_predicao_s,
  COUNTIF(tentativas_api > 1)                                               AS voos_com_retry
FROM `${PROJECT_ID}.tf_anac.tb_anac_stream_voos_predicoes`
WHERE DATE(event_ts) BETWEEN DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY) AND CURRENT_DATE()
  AND ingest_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 15 MINUTE);

-- 2. Voos de maior risco recebidos agora
SELECT
  predito_em,
  sg_empresa_icao, nr_voo, sg_icao_origem, sg_icao_destino,
  FORMAT_DATETIME('%H:%M', dt_partida_prevista) AS partida,
  clima_fenomenos,
  ROUND(prob_atraso, 3)                         AS prob_atraso,
  nivel_risco,
  tentativas_api
FROM `${PROJECT_ID}.tf_anac.tb_anac_stream_voos_predicoes`
WHERE DATE(event_ts) BETWEEN DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY) AND CURRENT_DATE()
  AND ingest_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 15 MINUTE)
ORDER BY prob_atraso DESC
LIMIT 10;

-- 3. Distribuicao por nivel de risco
SELECT nivel_risco, COUNT(*) AS voos, ROUND(AVG(prob_atraso), 3) AS prob_media
FROM `${PROJECT_ID}.tf_anac.tb_anac_stream_voos_predicoes`
WHERE DATE(event_ts) BETWEEN DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY) AND CURRENT_DATE()
  AND ingest_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 15 MINUTE)
GROUP BY nivel_risco
ORDER BY prob_media DESC;
