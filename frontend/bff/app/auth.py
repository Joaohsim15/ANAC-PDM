"""Token de identidade para chamar a anac-api (Cloud Run privado).

Copia de streaming/dataflow/pipeline/inference.py::TokenIdentidadeGoogle. O
repositorio nao tem um pacote Python compartilhado entre api/,
streaming/dataflow/ e frontend/bff/ — cada um tem build, deploy e runtime
proprios. Criar essa infraestrutura agora, para 20 linhas estaveis, nao se
justifica. Se a classe for duplicada uma terceira vez, considerar extrair
para um pacote comum.
"""

from __future__ import annotations

import time


class TokenIdentidadeGoogle:
    """Token de identidade da conta do servico para chamar o Cloud Run privado.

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
