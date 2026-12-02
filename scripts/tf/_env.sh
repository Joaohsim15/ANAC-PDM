# shellcheck shell=bash
# Carregado pelos scripts do Trabalho Final: reaproveita o .env e as funcoes do
# T2 (scripts/t2/_env.sh) e acrescenta os recursos novos.
source "$(dirname "${BASH_SOURCE[0]}")/../t2/_env.sh"

# streaming de voos programados (o ramo que chama a API)
VOOS_TOPIC="${VOOS_TOPIC:-anac-voos}"
VOOS_DLQ_TOPIC="${VOOS_DLQ_TOPIC:-anac-voos-dlq}"
VOOS_SUBSCRIPTION="${VOOS_SUBSCRIPTION:-anac-voos-dataflow}"
VOOS_STREAM_TABLE="${VOOS_STREAM_TABLE:-tb_anac_stream_voos_predicoes}"
# um job so com os dois ramos (METAR e voos); substitui o anac-stream-metar do T2
DATAFLOW_JOB="${DATAFLOW_JOB:-anac-stream}"
SIMULADOR_JOB="${SIMULADOR_JOB:-anac-simulador-voos}"

# n8n: Cloud Run + Cloud SQL Postgres
N8N_SERVICE="${N8N_SERVICE:-anac-n8n}"
N8N_VERSION="${N8N_VERSION:-2.49.9}"
N8N_SQL_INSTANCE="${N8N_SQL_INSTANCE:-anac-n8n-pg}"
N8N_SQL_TIER="${N8N_SQL_TIER:-db-f1-micro}"
N8N_DB_NAME="${N8N_DB_NAME:-n8n}"
N8N_DB_USER="${N8N_DB_USER:-n8n}"
N8N_SECRET_DB_PASSWORD="${N8N_SECRET_DB_PASSWORD:-anac-n8n-db-password}"
N8N_SECRET_ENCRYPTION_KEY="${N8N_SECRET_ENCRYPTION_KEY:-anac-n8n-encryption-key}"
N8N_SERVICE_ACCOUNT="${N8N_SERVICE_ACCOUNT:-}"

# frontend de demonstracao (bonus, fora do escopo contratado): React + BFF
# no mesmo Cloud Run, publico, repassando chamadas a API privada
FRONTEND_SERVICE="${FRONTEND_SERVICE:-anac-frontend}"

log() { printf '\033[1;35m[tf]\033[0m %s\n' "$*"; }

# URL de um servico do Cloud Run (vazio se nao existir)
run_url() {
  gcloud run services describe "$1" --project "${PROJECT_ID}" --region "${REGION}" \
    --format="value(status.url)" 2>/dev/null
}

# id do job Dataflow ativo pelo nome (vazio se nao houver)
active_job_id() {
  gcloud dataflow jobs list --project "${PROJECT_ID}" --region "${REGION}" --status=active \
    --filter="name=$1" --format="value(id)" 2>/dev/null | head -n1
}

# conta de servico padrao do Compute Engine (usada quando nenhuma SA dedicada e informada)
default_compute_sa() {
  local number="" i
  # a leitura do projeto as vezes leva 429 (cota compartilhada do gcloud): repete
  for i in 1 2 3; do
    number="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)' 2>/dev/null)" && [[ -n "${number}" ]] && break
    sleep $((i * 5))
  done
  if [[ -z "${number}" ]]; then
    echo "nao consegui ler o numero do projeto ${PROJECT_ID}" >&2
    return 1
  fi
  echo "${number}-compute@developer.gserviceaccount.com"
}
