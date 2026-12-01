#!/usr/bin/env bash
# Liga ou desliga a instancia Cloud SQL do n8n (cobrada por hora ligada).
#   ./n8n_sql.sh ligar | parar
# Com a instancia parada o n8n nao sobe: ligue antes de n8n_deploy.sh.
source "$(dirname "$0")/_env.sh"

case "${1:-}" in
  ligar) POLICY=ALWAYS ;;
  parar) POLICY=NEVER ;;
  *) echo "uso: $0 ligar|parar" >&2; exit 2 ;;
esac
log "${N8N_SQL_INSTANCE}: activation-policy=${POLICY}"
gcloud sql instances patch "${N8N_SQL_INSTANCE}" --project "${PROJECT_ID}" --activation-policy "${POLICY}" --quiet
