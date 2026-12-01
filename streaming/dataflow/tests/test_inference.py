"""Retry, backoff e enriquecimento da chamada a API, sem rede e sem Beam."""

import pytest
import requests

from pipeline.inference import (
    ClienteApiPredicao,
    ErroApi,
    FalhaInferencia,
    PoliticaRetry,
    chamar_com_retry,
    enriquecer,
    payload_do_evento,
)

POLITICA = PoliticaRetry(max_tentativas=4, espera_inicial_s=0.5, fator=2.0, espera_max_s=3.0)


class Roteiro:
    """Chamada falsa que executa uma sequencia de resultados/erros."""

    def __init__(self, *passos):
        self.passos = list(passos)
        self.chamadas = 0

    def __call__(self):
        self.chamadas += 1
        passo = self.passos.pop(0)
        if isinstance(passo, Exception):
            raise passo
        return passo


def test_backoff_exponencial_com_teto():
    # sorteio 1.0 = espera maxima de cada tentativa: 0,5 -> 1 -> 2 -> 3 (teto)
    assert [POLITICA.espera(t, 1.0) for t in (1, 2, 3, 4)] == [0.5, 1.0, 2.0, 3.0]
    # jitter "equal": nunca menos que metade do teto
    assert POLITICA.espera(3, 0.0) == 1.0


def test_repete_falha_transitoria_e_devolve_tentativas():
    esperas = []
    chamada = Roteiro(ErroApi("503", transitorio=True), TimeoutError("lento"), {"ok": True})
    resultado, tentativas = chamar_com_retry(chamada, POLITICA, dormir=esperas.append, sortear=lambda: 1.0)
    assert resultado == {"ok": True}
    assert tentativas == 3
    assert esperas == [0.5, 1.0]


def test_erro_definitivo_nao_repete():
    chamada = Roteiro(ErroApi("422", transitorio=False))
    with pytest.raises(FalhaInferencia) as exc:
        chamar_com_retry(chamada, POLITICA, dormir=lambda s: None)
    assert chamada.chamadas == 1
    assert exc.value.tentativas == 1


def test_esgota_tentativas():
    chamada = Roteiro(*[ConnectionError("recusada")] * 4)
    with pytest.raises(FalhaInferencia, match="apos 4 tentativas"):
        chamar_com_retry(chamada, POLITICA, dormir=lambda s: None)
    assert chamada.chamadas == 4


class RespostaFalsa:
    def __init__(self, status, corpo=None):
        self.status_code = status
        self._corpo = corpo or {}
        self.text = str(corpo)

    def json(self):
        return self._corpo


class SessaoFalsa:
    def __init__(self, *respostas):
        self.respostas = list(respostas)
        self.enviados = []

    def post(self, url, json, headers, timeout):
        self.enviados.append({"url": url, "json": json, "headers": headers})
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


class TokenFalso:
    def __init__(self):
        self.invalidado = 0

    def token(self):
        return "tkn"

    def invalidar(self):
        self.invalidado += 1


def test_cliente_envia_lote_com_token():
    sessao = SessaoFalsa(RespostaFalsa(200, {"predicoes": [{"prob_atraso": 0.2}]}))
    cliente = ClienteApiPredicao("https://api/", provedor_token=TokenFalso(), sessao=sessao)
    cliente.prever([{"mes": "12"}])
    assert sessao.enviados[0]["url"] == "https://api/predict/lote"
    assert sessao.enviados[0]["json"] == {"voos": [{"mes": "12"}]}
    assert sessao.enviados[0]["headers"]["Authorization"] == "Bearer tkn"


@pytest.mark.parametrize("status, transitorio", [(503, True), (429, True), (401, True), (403, False), (422, False)])
def test_cliente_classifica_status(status, transitorio):
    cliente = ClienteApiPredicao("https://api", sessao=SessaoFalsa(RespostaFalsa(status)))
    with pytest.raises(ErroApi) as exc:
        cliente.prever([{}])
    assert exc.value.transitorio is transitorio


def test_cliente_401_renova_o_token():
    token = TokenFalso()
    cliente = ClienteApiPredicao("https://api", provedor_token=token, sessao=SessaoFalsa(RespostaFalsa(401)))
    with pytest.raises(ErroApi):
        cliente.prever([{}])
    assert token.invalidado == 1


def test_cliente_timeout_vira_transitorio():
    cliente = ClienteApiPredicao("https://api", sessao=SessaoFalsa(requests.Timeout()))
    with pytest.raises(TimeoutError):
        cliente.prever([{}])


def test_cliente_recusa_200_com_contagem_errada():
    # HTTP 200 nao prova resposta completa: um voo sem predicao e falha
    sessao = SessaoFalsa(RespostaFalsa(200, {"predicoes": [{"prob_atraso": 0.2}]}))
    cliente = ClienteApiPredicao("https://api", sessao=sessao)
    with pytest.raises(ErroApi) as exc:
        cliente.prever([{}, {}])
    assert exc.value.transitorio is False


def test_payload_leva_so_features():
    evento = {"event_id": "x", "nr_voo": "1", "mes": "12", "clima_fenomenos": None}
    assert payload_do_evento(evento, ["mes", "clima_fenomenos"]) == {"mes": "12", "clima_fenomenos": None}


def test_enriquecer_preserva_ordem_e_anexa_predicao():
    eventos = [{"event_id": "a"}, {"event_id": "b"}]
    resposta = {
        "predicoes": [{"prob_atraso": 0.7, "nivel_risco": "alto"}, {"prob_atraso": 0.1, "nivel_risco": "baixo"}],
        "modelo": "vertex:1", "contrato_versao": 2, "predito_em": "2026-12-04T13:00:00Z",
    }
    linhas = enriquecer(eventos, resposta, tentativas=2, latencia_ms=123.45)
    assert [(l["event_id"], l["prob_atraso"], l["nivel_risco"]) for l in linhas] == [("a", 0.7, "alto"), ("b", 0.1, "baixo")]
    assert linhas[0]["tentativas_api"] == 2
    assert linhas[0]["latencia_api_ms"] == 123.5
    assert linhas[0]["predito_em"] == "2026-12-04T13:00:00Z"
