#!/usr/bin/env bash
# Build e deploy do frontend de demonstracao (React + BFF) no Cloud Run.
#   ./frontend_deploy.sh          -> min-instances=0 (escala a zero)
#   ./frontend_deploy.sh --demo   -> min-instances=1, sem cold start na apresentacao
# E publico (--allow-unauthenticated): quem acessa e o publico da apresentacao,
# nao um servico do GCP. A anac-api continua privada — o BFF embutido repassa
# as chamadas com o token de identidade da conta padrao do Compute, que ja tem
# roles/run.invoker nela (ver docs/tf-operacao.md). Bonus, fora do escopo
# contratado: se este deploy falhar, nao afeta n8n/Dataflow/API.
source "$(dirname "$0")/_env.sh"

MIN_INSTANCES=0
[[ "${1:-}" == "--demo" ]] && MIN_INSTANCES=1

API_URL="$(run_url "${API_SERVICE}")"
: "${API_URL:?servico ${API_SERVICE} nao encontrado; rode scripts/t2/api_deploy.sh}"

TAG="$(git -C "${ROOT_DIR}" rev-parse --short HEAD)"
IMAGE="${IMAGE_REPO}/${FRONTEND_SERVICE}:${TAG}"

log "build ${IMAGE}"
gcloud builds submit "${ROOT_DIR}" --project "${PROJECT_ID}" --region "${REGION}" \
  --config "${ROOT_DIR}/scripts/tf/cloudbuild-docker.yaml" \
  --substitutions "_IMAGE=${IMAGE},_DOCKERFILE=frontend/Dockerfile"

log "deploy ${FRONTEND_SERVICE} (min-instances=${MIN_INSTANCES}, publico)"
gcloud run deploy "${FRONTEND_SERVICE}" --project "${PROJECT_ID}" --region "${REGION}" \
  --image "${IMAGE}" \
  --allow-unauthenticated --port 8080 \
  --cpu 1 --memory 512Mi --concurrency 40 --timeout 30 \
  --min-instances "${MIN_INSTANCES}" --max-instances 2 \
  --set-env-vars "ANAC_API_URL=${API_URL},PROJECT_ID=${PROJECT_ID},DATASET=${DATASET}" \
  --labels "projeto=anac-pdm,entrega=tf"

URL="$(run_url "${FRONTEND_SERVICE}")"
log "frontend em ${URL}"
