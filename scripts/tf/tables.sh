#!/usr/bin/env bash
# Cria (uma vez; idempotente) as tabelas, views e a procedure do Trabalho Final.
source "$(dirname "$0")/_env.sh"

for sql in \
  sql/streaming/create_table_stream_voos_predicoes.sql \
  sql/orquestracao/create_table_orquestracao_log.sql \
  sql/orquestracao/create_view_saude_streaming.sql \
  sql/gold/create_procedure_reprocessar_predicoes.sql \
  sql/gold/create_view_desempenho_streaming.sql; do
  "${ROOT_DIR}/scripts/run_sql.sh" "${ROOT_DIR}/${sql}" >/dev/null
  log "ok: ${sql}"
done
