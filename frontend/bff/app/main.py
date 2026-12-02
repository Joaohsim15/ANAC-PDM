"""BFF do frontend de demonstracao (Trabalho Final, bonus).

Serve o React buildado e repassa chamadas de predicao a anac-api, que
continua privada: o React so fala com este BFF, same-origin, sem precisar de
CORS. A conta padrao do Compute Engine (que roda este servico, igual aos
outros do projeto) ja tem roles/run.invoker na anac-api — ver
docs/tf-operacao.md.

GET  /healthz       -> saude do BFF (nao confundir com GET /health da anac-api)
GET  /api/schema    -> schemas/features.json, para o React montar o formulario
GET  /api/examples  -> voos de exemplo prontos
POST /api/predict   -> repassa a POST /predict da anac-api, anexa nivel_risco
POST /api/explain   -> repassa a POST /explain da anac-api
GET  /api/dashboard -> saude do streaming, qualidade do modelo e orquestracao (BigQuery)
"/"                 -> estaticos do React (build do Vite)
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from .auth import TokenIdentidadeGoogle
from .dashboard import ClienteDashboardBigQuery
from .examples import EXEMPLOS
from .proxy import ClienteAnacApi, ErroConexao, ErroTimeout
from .risco import nivel_risco
from .schema import load_contract

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
logger = logging.getLogger("anac-frontend-bff")

# build do Vite copiado para /app/static na imagem (ver frontend/Dockerfile)
_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def build_cliente() -> ClienteAnacApi:
    base_url = os.environ["ANAC_API_URL"]
    return ClienteAnacApi(base_url=base_url, provedor_token=TokenIdentidadeGoogle(audiencia=base_url))


def build_dashboard() -> ClienteDashboardBigQuery:
    return ClienteDashboardBigQuery(
        project=os.environ.get("PROJECT_ID", ""), dataset=os.environ.get("DATASET", "tf_anac")
    )


async def _repassar(cliente: ClienteAnacApi, operacao: str, features: dict[str, Any]) -> dict[str, Any]:
    metodo = getattr(cliente, operacao)
    try:
        resposta = await metodo(features)
    except ErroTimeout as exc:
        raise HTTPException(status_code=504, detail="tempo limite ao chamar anac-api") from exc
    except ErroConexao as exc:
        raise HTTPException(status_code=502, detail="anac-api inacessivel") from exc
    if resposta.status_code != 200:
        detail = resposta.body.get("detail", resposta.body) if isinstance(resposta.body, dict) else resposta.body
        raise HTTPException(status_code=resposta.status_code, detail=detail)
    return resposta.body


def create_app(
    cliente: ClienteAnacApi | None = None,
    static_dir: str | os.PathLike[str] | None = None,
    dashboard: ClienteDashboardBigQuery | None = None,
) -> FastAPI:
    app = FastAPI(title="ANAC-PDM — frontend de demonstracao", version="1.0.0")
    app.state.cliente = cliente or build_cliente()
    app.state.dashboard = dashboard or build_dashboard()
    contrato = load_contract()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/schema")
    def schema() -> dict[str, Any]:
        return contrato

    @app.get("/api/examples")
    def examples() -> dict[str, Any]:
        return EXEMPLOS

    @app.post("/api/predict")
    async def api_predict(features: dict[str, Any], request: Request) -> dict[str, Any]:
        corpo = dict(await _repassar(request.app.state.cliente, "predict", features))
        corpo["nivel_risco"] = nivel_risco(corpo["prob_atraso"])
        return corpo

    @app.post("/api/explain")
    async def api_explain(features: dict[str, Any], request: Request) -> dict[str, Any]:
        return await _repassar(request.app.state.cliente, "explain", features)

    @app.get("/api/dashboard")
    def api_dashboard(request: Request, atualizar: bool = False) -> dict[str, Any]:
        return request.app.state.dashboard.coletar(forcar=atualizar)

    diretorio_estatico = Path(static_dir) if static_dir else _STATIC_DIR
    if diretorio_estatico.is_dir():
        app.mount("/", StaticFiles(directory=str(diretorio_estatico), html=True), name="static")
    else:
        logger.warning("diretorio estatico %s nao encontrado; so as rotas /api ficam disponiveis", diretorio_estatico)

    return app
