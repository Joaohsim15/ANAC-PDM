# Build a partir da raiz do repositorio, para levar schemas/features.json junto:
#   docker build -f frontend/Dockerfile -t anac-frontend .
FROM node:22-slim AS build-frontend
WORKDIR /app
COPY frontend/app/package*.json ./
RUN npm ci
COPY frontend/app ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

# so as dependencias do pyproject; o codigo roda direto de /app
COPY frontend/bff/pyproject.toml ./
RUN python -c "import tomllib; print('\\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > requirements.txt \
    && pip install --no-cache-dir -r requirements.txt

COPY schemas/features.json ./schemas/features.json
COPY frontend/bff/app ./app
COPY --from=build-frontend /app/dist ./static

RUN useradd --uid 10001 --no-create-home appuser
USER appuser

CMD exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT} --workers 1
