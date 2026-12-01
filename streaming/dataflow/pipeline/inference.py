"""Chamada a API de predicao (Cloud Run) de dentro do pipeline.

Sem Beam aqui: o DoFn em pipeline/run.py so liga este cliente ao fluxo, e os
testes exercitam retry, backoff e enriquecimento sem GCP.

Fluxo de um lote de voos ja validados:
    features do contrato -> POST /predict/lote (uma requisicao por lote)
    -> resposta com uma probabilidade por voo, na mesma ordem
    -> cada evento ganha prob_atraso, nivel_risco, modelo e instante da predicao

Falha transitoria (timeout, conexao, 408/429/5xx, token expirado) e repetida
com backoff exponencial e jitter. Falha definitiva (outro 4xx, resposta
incoerente, tentativas esgotadas) levanta FalhaInferencia; o DoFn manda o lote
para o dead-letter sem derrubar o pipeline.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

# 401: o token de identidade expirou entre o cache e a chamada; renovar e
# repetir resolve. 403 nao entra: e permissao, e repetir nao muda nada.
STATUS_TRANSITORIOS = frozenset({401, 408, 429, 500, 502, 503, 504})


class ErroApi(Exception):
    """Resposta da API que nao e sucesso."""

    def __init__(self, mensagem: str, transitorio: bool, status: int | None = None) -> None:
        super().__init__(mensagem)
        self.transitorio = transitorio
        self.status = status


class FalhaInferencia(Exception):
    """O lote nao obteve predicao: vai para o dead-letter."""

    def __init__(self, mensagem: str, tentativas: int) -> None:
        super().__init__(mensagem)
        self.tentativas = tentativas


@dataclass(frozen=True)
class PoliticaRetry:
    """Backoff exponencial: 0,5 s, 1 s, 2 s, 4 s... ate espera_max_s.

    Com 5 tentativas o pior caso soma ~7,5 s de espera por lote, abaixo do
    ack deadline de 60 s da assinatura do Pub/Sub.
    """

    max_tentativas: int = 5
    espera_inicial_s: float = 0.5
    fator: float = 2.0
    espera_max_s: float = 8.0

    def espera(self, tentativa: int, sorteio: float) -> float:
        """Espera antes da tentativa seguinte a `tentativa` (1 = a primeira).

        Jitter "equal": metade fixa e metade sorteada. Evita que os workers que
        falharam juntos voltem todos no mesmo instante.
        """
        teto = min(self.espera_max_s, self.espera_inicial_s * self.fator ** (tentativa - 1))
        return teto / 2 + sorteio * teto / 2


def chamar_com_retry(
    chamada: Callable[[], Any],
    politica: PoliticaRetry,
    dormir: Callable[[float], None] = time.sleep,
    sortear: Callable[[], float] = random.random,
    ao_repetir: Callable[[int, Exception], None] | None = None,
) -> tuple[Any, int]:
    """Executa `chamada` repetindo as falhas transitorias. Devolve (resultado, tentativas)."""
    for tentativa in range(1, politica.max_tentativas + 1):
        try:
            return chamada(), tentativa
        except ErroApi as exc:
            if not exc.transitorio:
                raise FalhaInferencia(f"erro definitivo da API: {exc}", tentativa) from exc
            erro: Exception = exc
        except (TimeoutError, ConnectionError) as exc:
            erro = exc
        if tentativa == politica.max_tentativas:
            raise FalhaInferencia(
                f"API indisponivel apos {tentativa} tentativas: {erro}", tentativa
            ) from erro
        if ao_repetir:
            ao_repetir(tentativa, erro)
        dormir(politica.espera(tentativa, sortear()))
    raise AssertionError("inalcancavel")  # pragma: no cover


class ProvedorToken(Protocol):
    def token(self) -> str | None: ...

    def invalidar(self) -> None: ...


class TokenIdentidadeGoogle:
    """Token de identidade da conta do worker para chamar o Cloud Run privado.

    Vem do servidor de metadados (nenhuma chave no codigo). Fica em cache por
    45 min, abaixo da validade de 1 h do token.
    """

    VALIDADE_S = 45 * 60

    def __init__(self, audiencia: str) -> None:
        self._audiencia = audiencia
        self._token: str | None = None
        self._obtido_em = 0.0

    def token(self) -> str | None:
        if self._token is None or time.monotonic() - self._obtido_em > self.VALIDADE_S:
            import google.auth.transport.requests
            import google.oauth2.id_token

            self._token = google.oauth2.id_token.fetch_id_token(
                google.auth.transport.requests.Request(), self._audiencia
            )
            self._obtido_em = time.monotonic()
        return self._token

    def invalidar(self) -> None:
        self._token = None


class ClienteApiPredicao:
    """POST /predict/lote com uma sessao HTTP reaproveitada entre lotes."""

    def __init__(
        self,
        url_base: str,
        timeout_s: float = 10.0,
        provedor_token: ProvedorToken | None = None,
        sessao: Any = None,
    ) -> None:
        self._url = url_base.rstrip("/") + "/predict/lote"
        self._timeout_s = timeout_s
        self._provedor_token = provedor_token
        if sessao is None:
            import requests

            sessao = requests.Session()
        self._sessao = sessao

    def prever(self, voos: list[dict[str, Any]]) -> dict[str, Any]:
        import requests

        headers = {"Content-Type": "application/json"}
        token = self._provedor_token.token() if self._provedor_token else None
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            resposta = self._sessao.post(
                self._url, json={"voos": voos}, headers=headers, timeout=self._timeout_s
            )
        except requests.Timeout as exc:
            raise TimeoutError(f"timeout de {self._timeout_s}s") from exc
        except requests.ConnectionError as exc:
            raise ConnectionError(str(exc)) from exc

        if resposta.status_code == 401 and self._provedor_token:
            self._provedor_token.invalidar()
        if resposta.status_code != 200:
            raise ErroApi(
                f"HTTP {resposta.status_code}: {resposta.text[:200]}",
                transitorio=resposta.status_code in STATUS_TRANSITORIOS,
                status=resposta.status_code,
            )
        corpo = resposta.json()
        predicoes = corpo.get("predicoes")
        if not isinstance(predicoes, list) or len(predicoes) != len(voos):
            # resposta incoerente nao melhora repetindo
            raise ErroApi("resposta sem uma predicao por voo", transitorio=False, status=200)
        return corpo


def payload_do_evento(evento: dict[str, Any], feature_names: list[str]) -> dict[str, Any]:
    """So as features do contrato: chaves e metadados do evento nao vao a API."""
    return {name: evento.get(name) for name in feature_names}


def enriquecer(
    eventos: list[dict[str, Any]],
    resposta: dict[str, Any],
    tentativas: int,
    latencia_ms: float,
) -> list[dict[str, Any]]:
    """Anexa a predicao a cada evento, na ordem em que foram enviados."""
    enriquecidos = []
    for evento, predicao in zip(eventos, resposta["predicoes"], strict=True):
        enriquecidos.append(
            {
                **evento,
                "prob_atraso": float(predicao["prob_atraso"]),
                "nivel_risco": predicao.get("nivel_risco"),
                "modelo": resposta.get("modelo"),
                "contrato_versao": resposta.get("contrato_versao"),
                "predito_em": resposta.get("predito_em"),
                "latencia_api_ms": round(latencia_ms, 1),
                "tentativas_api": tentativas,
            }
        )
    return enriquecidos
