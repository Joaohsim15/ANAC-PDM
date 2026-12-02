"""Cliente HTTP da anac-api: token, repasse de erro e timeouts, sem rede."""

import asyncio

import httpx
import pytest

from app.proxy import ClienteAnacApi, ErroConexao, ErroTimeout


def run(coro):
    return asyncio.run(coro)


class TokenFalso:
    def __init__(self, token: str = "tkn", falha: bool = False) -> None:
        self._token = token
        self.falha = falha

    def token(self):
        if self.falha:
            raise RuntimeError("sem servidor de metadados")
        return self._token


def _cliente(handler, provedor_token=None) -> ClienteAnacApi:
    transporte = httpx.MockTransport(handler)
    http_cliente = httpx.AsyncClient(transport=transporte)
    return ClienteAnacApi(
        base_url="https://anac-api.example",
        provedor_token=provedor_token or TokenFalso(),
        cliente=http_cliente,
    )


def test_predict_envia_token_e_rota_certa():
    recebido = {}

    def handler(request: httpx.Request) -> httpx.Response:
        recebido["url"] = str(request.url)
        recebido["headers"] = dict(request.headers)
        return httpx.Response(200, json={"prob_atraso": 0.61})

    cliente = _cliente(handler)
    resposta = run(cliente.predict({"mes": "12"}))

    assert resposta.status_code == 200
    assert resposta.body == {"prob_atraso": 0.61}
    assert recebido["url"] == "https://anac-api.example/predict"
    assert recebido["headers"]["authorization"] == "Bearer tkn"


def test_explain_chama_a_rota_de_explicacao():
    recebido = {}

    def handler(request: httpx.Request) -> httpx.Response:
        recebido["url"] = str(request.url)
        return httpx.Response(200, json={"prob_atraso": 0.61, "atribuicoes": []})

    cliente = _cliente(handler)
    run(cliente.explain({"mes": "12"}))

    assert recebido["url"] == "https://anac-api.example/explain"


def test_repassa_502_sem_reescrever():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"detail": "falha ao obter a predicao do modelo"})

    cliente = _cliente(handler)
    resposta = run(cliente.predict({}))

    assert resposta.status_code == 502
    assert resposta.body == {"detail": "falha ao obter a predicao do modelo"}


def test_repassa_422_sem_reescrever():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": [{"loc": ["body", "mes"], "msg": "invalido"}]})

    cliente = _cliente(handler)
    resposta = run(cliente.predict({}))

    assert resposta.status_code == 422
    assert resposta.body["detail"][0]["msg"] == "invalido"


def test_timeout_vira_erro_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("lento")

    cliente = _cliente(handler)
    with pytest.raises(ErroTimeout):
        run(cliente.predict({}))


def test_erro_conexao_vira_erro_conexao():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusado")

    cliente = _cliente(handler)
    with pytest.raises(ErroConexao):
        run(cliente.predict({}))


def test_falha_ao_obter_token_nao_derruba_a_chamada():
    recebido = {}

    def handler(request: httpx.Request) -> httpx.Response:
        recebido["headers"] = dict(request.headers)
        return httpx.Response(200, json={"prob_atraso": 0.1})

    cliente = _cliente(handler, provedor_token=TokenFalso(falha=True))
    resposta = run(cliente.predict({}))

    assert resposta.status_code == 200
    assert "authorization" not in recebido["headers"]
