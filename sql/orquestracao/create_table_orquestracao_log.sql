-- ============================================================================
-- Orquestracao - log de execucao dos workflows do n8n
-- Escrita por: orchestration/n8n/workflows (TF-00 a TF-03), via BigQuery jobs.query
-- ----------------------------------------------------------------------------
-- Uma linha por execucao de workflow (status ok/falha) e uma por erro nao
-- tratado (status erro, gravada pelo TF-00). E o canal de alerta do projeto:
-- sql/orquestracao/consultas_orquestracao.sql lista o que falhou.
-- O estado interno do n8n (workflows, historico) fica no Cloud SQL; esta
-- tabela e o registro analitico, consultavel junto com o resto do dataset.
-- ============================================================================

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.tf_anac.tb_anac_orquestracao_log`
(
  executado_em  TIMESTAMP NOT NULL OPTIONS (description = "Instante do registro"),
  workflow      STRING    NOT NULL OPTIONS (description = "Nome do workflow no n8n"),
  execucao_id   STRING             OPTIONS (description = "Id da execucao no n8n (abre o historico na UI)"),
  status        STRING    NOT NULL OPTIONS (description = "ok, falha (verificacao reprovada) ou erro (falha nao tratada)"),
  mensagem      STRING             OPTIONS (description = "Resumo legivel do resultado ou do erro"),
  detalhe       STRING             OPTIONS (description = "JSON com as metricas ou checagens da execucao")
)
PARTITION BY DATE(executado_em)
CLUSTER BY workflow, status
OPTIONS (
  description = "ORQUESTRACAO - execucoes e alertas dos workflows n8n.",
  partition_expiration_days = 90,
  labels = [("camada", "orquestracao")]
);
