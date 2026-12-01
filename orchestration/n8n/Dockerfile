# n8n com os workflows do repositorio embutidos. A cada inicializacao, o
# entrypoint importa e publica os workflows versionados: o Git e a fonte da
# verdade, e uma edicao feita so na UI some no proximo deploy (exporte-a para
# orchestration/n8n/workflows/ antes).
# Build a partir da raiz do repositorio:
#   docker build -f orchestration/n8n/Dockerfile -t anac-n8n .
ARG N8N_VERSION=2.49.9
FROM n8nio/n8n:${N8N_VERSION}

COPY --chown=node:node orchestration/n8n/workflows /opt/anac/workflows
# o entrypoint ja e executavel no Git (o COPY preserva o modo)
COPY --chown=node:node orchestration/n8n/entrypoint.sh /opt/anac/entrypoint.sh

ENTRYPOINT ["tini", "--", "/opt/anac/entrypoint.sh"]
