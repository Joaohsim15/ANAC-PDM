#!/usr/bin/env bash
# LIGA o job de streaming do Trabalho Final (cobrado por hora ligado), com os
# dois ramos: METAR (ingestao) e voos (chama a API e grava a predicao).
# Desligar ao fim com dataflow_drain.sh. Devolve o terminal assim que o job e
# submetido; ele leva ~4 min ate processar.
source "$(dirname "$0")/_env.sh"

if [[ -n "$(active_job_id "${DATAFLOW_JOB}")" ]]; then
  log "job ${DATAFLOW_JOB} ja esta ativo; nada a fazer"
  exit 0
fi
# o job do T2 le a mesma assinatura de METAR: os dois juntos dividiriam as mensagens
if [[ -n "$(metar_active_job_id)" ]]; then
  log "o job do T2 (${METAR_DATAFLOW_JOB}) esta ativo; drene-o antes: scripts/t2/dataflow_drain_metar.sh"
  exit 1
fi

API_URL="$(run_url "${API_SERVICE}")"
: "${API_URL:?servico ${API_SERVICE} nao encontrado; rode scripts/t2/api_deploy.sh}"

# array vazio + set -u quebra no bash 3.2 (padrao do macOS): expandir com ${SA_FLAG[@]+...}
SA_FLAG=()
[[ -n "${DATAFLOW_SERVICE_ACCOUNT}" ]] && SA_FLAG=(--service_account_email "${DATAFLOW_SERVICE_ACCOUNT}")

cd "${ROOT_DIR}/streaming/dataflow" || exit 1
log "lancando ${DATAFLOW_JOB} em ${REGION} (API: ${API_URL})"
# setuptools: o Beam empacota pipeline/ com setup.py, e o ambiente do uv nao o traz
uv run --no-project --python 3.12 --with-requirements requirements.txt --with setuptools \
  python -m pipeline.run \
  --domain todos \
  --input_subscription "projects/${PROJECT_ID}/subscriptions/${METAR_SUBSCRIPTION}" \
  --output_table "${PROJECT_ID}:${DATASET}.${METAR_STREAM_TABLE}" \
  --dead_letter_topic "projects/${PROJECT_ID}/topics/${METAR_DLQ_TOPIC}" \
  --voos_subscription "projects/${PROJECT_ID}/subscriptions/${VOOS_SUBSCRIPTION}" \
  --voos_output_table "${PROJECT_ID}:${DATASET}.${VOOS_STREAM_TABLE}" \
  --voos_dead_letter_topic "projects/${PROJECT_ID}/topics/${VOOS_DLQ_TOPIC}" \
  --api_url "${API_URL}" \
  --contract "${ROOT_DIR}/schemas/features.json" \
  --runner DataflowRunner \
  --project "${PROJECT_ID}" --region "${REGION}" \
  --job_name "${DATAFLOW_JOB}" \
  --temp_location "gs://${DATAFLOW_BUCKET}/temp" \
  --staging_location "gs://${DATAFLOW_BUCKET}/staging" \
  --setup_file ./setup.py \
  --machine_type e2-standard-2 --num_workers 1 --max_num_workers 2 \
  --enable_streaming_engine \
  --no_wait_until_finish \
  --labels projeto=anac-pdm --labels entrega=tf \
  ${SA_FLAG[@]+"${SA_FLAG[@]}"}

log "acompanhe em https://console.cloud.google.com/dataflow/jobs?project=${PROJECT_ID}"
