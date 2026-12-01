-- ============================================================================
-- Orquestracao - consultas de acompanhamento dos workflows n8n
-- ============================================================================

-- 1. Alertas e erros das ultimas 24 h (o canal de alerta do projeto)
SELECT executado_em, workflow, status, mensagem, execucao_id
FROM `${PROJECT_ID}.tf_anac.tb_anac_orquestracao_log`
WHERE DATE(executado_em) >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)
  AND executado_em >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR)
  AND status != 'ok'
ORDER BY executado_em DESC;

-- 2. Execucoes por workflow nos ultimos 7 dias
SELECT
  workflow,
  COUNT(*)                     AS execucoes,
  COUNTIF(status = 'ok')       AS ok,
  COUNTIF(status = 'falha')    AS falhas,
  COUNTIF(status = 'erro')     AS erros,
  MAX(executado_em)            AS ultima_execucao
FROM `${PROJECT_ID}.tf_anac.tb_anac_orquestracao_log`
WHERE DATE(executado_em) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)
GROUP BY workflow
ORDER BY workflow;

-- 3. Execucoes das ultimas 2 h, uma por linha (a sessao em curso, sem o
--    historico de quando a infraestrutura estava desligada de proposito)
SELECT executado_em, workflow, status, mensagem
FROM `${PROJECT_ID}.tf_anac.tb_anac_orquestracao_log`
WHERE DATE(executado_em) >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)
  AND executado_em >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 2 HOUR)
ORDER BY executado_em DESC;
