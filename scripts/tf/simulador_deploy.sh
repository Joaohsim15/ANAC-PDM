#!/usr/bin/env bash
# Build da imagem do simulador de voos e deploy como Cloud Run Job. O job nao
# custa nada parado; cada execucao (disparada pelo n8n ou por simulate_voos.sh)
# roda o simulador uma vez e termina.
source "$(dirname "$0")/_env.sh"

TAG="$(git -C "${ROOT_DIR}" rev-parse --short HEAD)"
IMAGE="${IMAGE_REPO}/${SIMULADOR_JOB}:${TAG}"

log "build ${IMAGE}"
gcloud builds submit "${ROOT_DIR}" --project "${PROJECT_ID}" --region "${REGION}" \
  --config "${ROOT_DIR}/scripts/tf/cloudbuild-docker.yaml" \
  --substitutions "_IMAGE=${IMAGE},_DOCKERFILE=streaming/producer/Dockerfile"

log "deploy do job ${SIMULADOR_JOB}"
# args padrao; o n8n sobrescreve a cada execucao (data, hora, limite, run_id)
gcloud run jobs deploy "${SIMULADOR_JOB}" --project "${PROJECT_ID}" --region "${REGION}" \
  --image "${IMAGE}" \
  --args="--project,${PROJECT_ID},--topic,${VOOS_TOPIC}" \
  --tasks 1 --max-retries 0 --task-timeout 15m \
  --cpu 1 --memory 512Mi \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=${PROJECT_ID}" \
  --labels "projeto=anac-pdm,entrega=tf"
