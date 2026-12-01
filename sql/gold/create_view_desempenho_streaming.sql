-- ============================================================================
-- Gold - desempenho do modelo em producao (ultimos 7 dias de predicoes)
-- Origem : tb_anac_gold_predicoes_voos (sql/gold/create_procedure_reprocessar_predicoes.sql)
-- Lida pelo workflow TF-03 do n8n e pelos slides.
-- ----------------------------------------------------------------------------
-- A saida do modelo e probabilidade; o limiar de 0,5 aqui serve so para a
-- acuracia. O Brier score mede a probabilidade em si (0 = perfeito; prever
-- sempre a taxa base de ~17% da cerca de 0,14).
-- ============================================================================

CREATE OR REPLACE VIEW `${PROJECT_ID}.tf_anac.vw_anac_gold_desempenho_streaming`
OPTIONS (description = "Acuracia, Brier e latencia das predicoes em tempo real reconciliadas com o atraso real.")
AS
SELECT
  COUNT(*)                                                         AS voos,
  COUNT(atrasou_real)                                              AS voos_reconciliados,
  ROUND(AVG(atrasou_real), 4)                                      AS taxa_real_atraso,
  ROUND(AVG(prob_atraso), 4)                                       AS prob_media,
  ROUND(AVG(IF(atrasou_real IS NULL, NULL, IF(IF(prob_atraso >= 0.5, 1, 0) = atrasou_real, 1, 0))), 4) AS acuracia_limiar_50,
  ROUND(AVG(POW(prob_atraso - atrasou_real, 2)), 4)                AS brier,
  ROUND(APPROX_QUANTILES(latencia_api_ms, 100)[OFFSET(95)], 1)     AS latencia_api_p95_ms,
  ROUND(APPROX_QUANTILES(lag_publicacao_predicao_s, 100)[OFFSET(95)], 2) AS lag_p95_s
FROM `${PROJECT_ID}.tf_anac.tb_anac_gold_predicoes_voos`
WHERE DATE(event_ts) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY);
