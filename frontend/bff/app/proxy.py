"""Cliente HTTP da anac-api, com o token de identidade do BFF.

So repassa /predict e /explain: a validacao de autoridade do payload (422) e
sempre da anac-api — o BFF nao reimplementa o contrato de features.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

logger = logging.getLogger("anac-frontend-bff")


class ProvedorToken(Protocol):
    def token(self) -> str | None: ...


class ErroTimeout(Exception):
    """A anac-api nao respondeu dentro do timeout."""


class ErroConexao(Exception):
    """Nao foi possivel alcancar a anac-api (DNS, conexao recusada, etc.)."""


class RespostaApi:
    __slots__ = ("status_code", "body")

    def __init__(self, status_code: int, body: Any) -> None:
        self.status_code = status_code
        self.body = body


class ClienteAnacApi:
    """POST /predict e POST /explain na anac-api, com sessao HTTP reaproveitada."""

    def __init__(
        self,
        base_url: str,
        provedor_token: ProvedorToken,
        cliente: httpx.AsyncClient | None = None,
        timeout_s: float = 15.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._provedor_token = provedor_token
        self._timeout_s = timeout_s
        self._cliente = cliente or httpx.AsyncClient()

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        try:
            token = self._provedor_token.token()
        except Exception as exc:
            # sem servidor de metadados (ex.: rodando local) — segue sem
            # Authorization; o 403 da anac-api e o sinal de diagnostico,
            # igual a filosofia de "falha de log nao derruba /predict" em
            # api/app/main.py::_log_prediction_safely
            logger.warning("nao foi possivel obter token de identidade; chamando sem Authorization: %s", exc)
            token = None
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _chamar(self, rota: str, payload: dict[str, Any]) -> RespostaApi:
        try:
            resposta = await self._cliente.post(
                f"{self._base_url}{rota}",
                json=payload,
                headers=self._headers(),
                timeout=self._timeout_s,
            )
        except httpx.TimeoutException as exc:
            raise ErroTimeout(str(exc)) from exc
        except httpx.RequestError as exc:
            raise ErroConexao(str(exc)) from exc
        try:
            corpo = resposta.json()
        except ValueError:
            corpo = {"detail": resposta.text[:500]}
        return RespostaApi(status_code=resposta.status_code, body=corpo)

    async def predict(self, features: dict[str, Any]) -> RespostaApi:
        return await self._chamar("/predict", features)

    async def explain(self, features: dict[str, Any]) -> RespostaApi:
        return await self._chamar("/explain", features)
