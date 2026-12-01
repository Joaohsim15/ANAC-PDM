#!/usr/bin/env bash
# Publica voos programados em anac-voos.
#   ./simulate_voos.sh                         -> executa o Cloud Run Job (como o n8n faz)
#   ./simulate_voos.sh --local [args...]       -> roda o simulador nesta maquina
# Exemplos de args: --limite 50 --hora-inicial 17 --invalido --dry-run
source "$(dirname "$0")/_env.sh"

if [[ "${1:-}" == "--local" ]]; then
  shift
  cd "${ROOT_DIR}/streaming/producer" || exit 1
  exec uv run --no-project --python 3.12 --with-requirements requirements.txt \
    python -m simulator_voos --project "${PROJECT_ID}" --topic "${VOOS_TOPIC}" "$@"
fi

ARGS="--project,${PROJECT_ID},--topic,${VOOS_TOPIC}"
for a in "$@"; do ARGS="${ARGS},${a}"; done
log "executando o job ${SIMULADOR_JOB} (${ARGS})"
gcloud run jobs execute "${SIMULADOR_JOB}" --project "${PROJECT_ID}" --region "${REGION}" \
  --args="${ARGS}" --wait
