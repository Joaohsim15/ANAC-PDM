#!/usr/bin/env bash
# DESLIGA o job de streaming do Trabalho Final. O drain processa o que ja
# chegou ao Pub/Sub antes de encerrar: nenhum evento se perde.
source "$(dirname "$0")/_env.sh"

JOB_ID="$(active_job_id "${DATAFLOW_JOB}")"
if [[ -z "${JOB_ID}" ]]; then
  log "nenhum job ${DATAFLOW_JOB} ativo"
  exit 0
fi
log "drenando ${DATAFLOW_JOB} (${JOB_ID})"
gcloud dataflow jobs drain "${JOB_ID}" --project "${PROJECT_ID}" --region "${REGION}"
