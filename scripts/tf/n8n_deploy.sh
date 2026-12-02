#!/usr/bin/env bash
# Build da imagem do n8n (com os workflows do repositorio) e deploy no Cloud Run.
#   ./n8n_deploy.sh          -> min-instances=0 (escala a zero; agendamentos nao disparam parado)
#   ./n8n_deploy.sh --demo   -> min-instances=1 e CPU sempre alocada: agendamentos rodam
# A UI do n8n e publica (tem login proprio, criado no primeiro acesso). Os
# workflows chamam o GCP com a conta de servico do Cloud Run, sem credencial
# guardada no n8n.
source "$(dirname "$0")/_env.sh"

MIN_INSTANCES=0
CPU_FLAG=(--cpu-throttling)
if [[ "${1:-}" == "--demo" ]]; then
  MIN_INSTANCES=1
  CPU_FLAG=(--no-cpu-throttling)
fi

API_URL="$(run_url "${API_SERVICE}")"
: "${API_URL:?servico ${API_SERVICE} nao encontrado; rode scripts/t2/api_deploy.sh}"
SQL_CONN="${PROJECT_ID}:${REGION}:${N8N_SQL_INSTANCE}"

TAG="$(git -C "${ROOT_DIR}" rev-parse --short HEAD)"
IMAGE="${IMAGE_REPO}/${N8N_SERVICE}:${N8N_VERSION}-${TAG}"

log "build ${IMAGE}"
gcloud builds submit "${ROOT_DIR}" --project "${PROJECT_ID}" --region "${REGION}" \
  --config "${ROOT_DIR}/scripts/tf/cloudbuild-kaniko.yaml" \
  --substitutions "_IMAGE=${IMAGE},_DOCKERFILE=orchestration/n8n/Dockerfile,_N8N_VERSION=${N8N_VERSION}"

SA_FLAG=()
[[ -n "${N8N_SERVICE_ACCOUNT}" ]] && SA_FLAG=(--service-account "${N8N_SERVICE_ACCOUNT}")

# configuracao lida pelos workflows via $env (nada de projeto fixo no JSON)
ENV_VARS="N8N_PORT=5678,N8N_PROTOCOL=https,N8N_ENDPOINT_HEALTH=health"
ENV_VARS+=",DB_TYPE=postgresdb,DB_POSTGRESDB_HOST=/cloudsql/${SQL_CONN},DB_POSTGRESDB_PORT=5432"
ENV_VARS+=",DB_POSTGRESDB_DATABASE=${N8N_DB_NAME},DB_POSTGRESDB_USER=${N8N_DB_USER},DB_POSTGRESDB_SCHEMA=public"
ENV_VARS+=",GENERIC_TIMEZONE=America/Sao_Paulo,TZ=America/Sao_Paulo"
ENV_VARS+=",N8N_BLOCK_ENV_ACCESS_IN_NODE=false,N8N_DIAGNOSTICS_ENABLED=false,N8N_PERSONALIZATION_ENABLED=false"
ENV_VARS+=",EXECUTIONS_DATA_PRUNE=true,EXECUTIONS_DATA_MAX_AGE=168"
ENV_VARS+=",ANAC_PROJECT_ID=${PROJECT_ID},ANAC_REGION=${REGION},ANAC_DATASET=${DATASET}"
ENV_VARS+=",ANAC_API_URL=${API_URL},ANAC_DATAFLOW_JOB=${DATAFLOW_JOB},ANAC_SIMULADOR_JOB=${SIMULADOR_JOB}"
ENV_VARS+=",ANAC_VERTEX_ENDPOINT_NAME=${VERTEX_ENDPOINT_NAME}"

log "deploy ${N8N_SERVICE} (min-instances=${MIN_INSTANCES})"
gcloud run deploy "${N8N_SERVICE}" --project "${PROJECT_ID}" --region "${REGION}" \
  --image "${IMAGE}" ${SA_FLAG[@]+"${SA_FLAG[@]}"} \
  --allow-unauthenticated --port 5678 \
  --cpu 1 --memory 2Gi --cpu-boost "${CPU_FLAG[@]}" \
  --min-instances "${MIN_INSTANCES}" --max-instances 1 \
  --add-cloudsql-instances "${SQL_CONN}" \
  --set-secrets "DB_POSTGRESDB_PASSWORD=${N8N_SECRET_DB_PASSWORD}:latest,N8N_ENCRYPTION_KEY=${N8N_SECRET_ENCRYPTION_KEY}:latest" \
  --set-env-vars "${ENV_VARS}" \
  --labels "projeto=anac-pdm,entrega=tf"

URL="$(run_url "${N8N_SERVICE}")"
# URLs publicas que o n8n usa em links e webhooks; so se conhecem apos o 1o deploy
gcloud run services update "${N8N_SERVICE}" --project "${PROJECT_ID}" --region "${REGION}" \
  --update-env-vars "N8N_HOST=${URL#https://},WEBHOOK_URL=${URL}/,N8N_EDITOR_BASE_URL=${URL}/" >/dev/null
log "n8n em ${URL}"
