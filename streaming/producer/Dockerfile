# Simulador de voos programados, executado como Cloud Run Job.
# Build a partir da raiz do repositorio (leva schemas/features.json junto):
#   docker build -f streaming/producer/Dockerfile -t anac-simulador-voos .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY streaming/producer/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY schemas/features.json ./schemas/features.json
COPY streaming/producer/simulator_voos.py ./

RUN useradd --uid 10001 --no-create-home appuser
USER appuser

# os argumentos vem do job (padrao) ou do n8n (por execucao)
ENTRYPOINT ["python", "-m", "simulator_voos"]
