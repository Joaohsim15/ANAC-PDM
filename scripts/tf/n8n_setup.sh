#!/usr/bin/env bash
# Prepara, uma unica vez, o que o n8n precisa para guardar estado: instancia
# Cloud SQL Postgres, banco, usuario e os dois segredos (senha do banco e chave
# de criptografia das credenciais do n8n) no Secret Manager.
# Nenhum segredo passa pelo terminal nem pelo Git: sao gerados aqui e vao
# direto para o Secret Manager.
# Custo: a instancia db-f1-micro e cobrada por hora ligada (~US$ 0,015/h).
# Desliga com n8n_sql.sh parar.
source "$(dirname "$0")/_env.sh"

gcloud services enable sqladmin.googleapis.com secretmanager.googleapis.com --project "${PROJECT_ID}"

if ! gcloud sql instances describe "${N8N_SQL_INSTANCE}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  log "criando ${N8N_SQL_INSTANCE} (${N8N_SQL_TIER}, Postgres 17; leva ~10 min)"
  gcloud sql instances create "${N8N_SQL_INSTANCE}" --project "${PROJECT_ID}" \
    --region "${REGION}" --database-version POSTGRES_17 --edition ENTERPRISE \
    --tier "${N8N_SQL_TIER}" --storage-size 10 --storage-type HDD \
    --no-backup --availability-type zonal
fi

if ! gcloud sql databases describe "${N8N_DB_NAME}" --instance "${N8N_SQL_INSTANCE}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud sql databases create "${N8N_DB_NAME}" --instance "${N8N_SQL_INSTANCE}" --project "${PROJECT_ID}"
fi

# segredo gerado e gravado sem eco no terminal
create_secret() {
  local name="$1" bytes="$2"
  if gcloud secrets describe "${name}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
    log "segredo ${name} ja existe"
    return 1
  fi
  openssl rand -hex "${bytes}" | tr -d '\n' | gcloud secrets create "${name}" \
    --project "${PROJECT_ID}" --replication-policy automatic --data-file=- \
    --labels "projeto=anac-pdm" >/dev/null
  log "segredo ${name} criado"
}

create_secret "${N8N_SECRET_ENCRYPTION_KEY}" 32 || true
if create_secret "${N8N_SECRET_DB_PASSWORD}" 24; then
  gcloud sql users create "${N8N_DB_USER}" --instance "${N8N_SQL_INSTANCE}" --project "${PROJECT_ID}" \
    --password "$(gcloud secrets versions access latest --secret "${N8N_SECRET_DB_PASSWORD}" --project "${PROJECT_ID}")"
fi

SA="${N8N_SERVICE_ACCOUNT}"
[[ -z "${SA}" ]] && SA="$(default_compute_sa)"
log "concedendo a ${SA} leitura dos segredos"
for s in "${N8N_SECRET_DB_PASSWORD}" "${N8N_SECRET_ENCRYPTION_KEY}"; do
  gcloud secrets add-iam-policy-binding "${s}" --project "${PROJECT_ID}" \
    --member "serviceAccount:${SA}" --role roles/secretmanager.secretAccessor >/dev/null
done
log "pronto; agora rode scripts/tf/n8n_deploy.sh"
