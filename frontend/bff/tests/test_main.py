import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.proxy import RespostaApi


class FakeCliente:
    def __init__(self, predict_resposta=None, explain_resposta=None) -> None:
        self._predict = predict_resposta or RespostaApi(
            200,
            {
                "prob_atraso": 0.61,
                "modelo": "fake",
                "contrato_versao": 2,
                "latencia_ms": 12.0,
                "predito_em": "2026-12-04T12:00:00Z",
            },
        )
        self._explain = explain_resposta or RespostaApi(
            200,
            {
                "prob_atraso": 0.61,
                "valor_base": 0.5,
                "atribuicoes": [{"feature": "mes", "atribuicao": 0.1}],
                "modelo": "fake-explain",
                "contrato_versao": 2,
                "latencia_ms": 30.0,
                "predito_em": "2026-12-04T12:00:00Z",
            },
        )
        self.chamadas: list[tuple[str, dict]] = []

    async def predict(self, features):
        self.chamadas.append(("predict", features))
        return self._predict

    async def explain(self, features):
        self.chamadas.append(("explain", features))
        return self._explain


class FakeDashboard:
    def __init__(self, resultado=None) -> None:
        self._resultado = resultado or {
            "saude_streaming": [],
            "desempenho_modelo": None,
            "orquestracao": [],
            "alertas_24h": [],
            "erros": {},
        }
        self.chamadas: list[bool] = []

    def coletar(self, forcar=False):
        self.chamadas.append(forcar)
        return self._resultado


@pytest.fixture
def fake_cliente():
    return FakeCliente()


@pytest.fixture
def fake_dashboard():
    return FakeDashboard()


@pytest.fixture
def client(fake_cliente, fake_dashboard):
    with TestClient(create_app(cliente=fake_cliente, dashboard=fake_dashboard)) as c:
        yield c


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_schema_devolve_os_19_campos(client):
    campos = client.get("/api/schema").json()["features"]
    assert len(campos) == 19


def test_examples_devolve_os_dois_exemplos(client):
    assert set(client.get("/api/examples").json()) == {"com_trovoada", "sem_estacao"}


def test_predict_anexa_nivel_risco(client, fake_cliente):
    resp = client.post("/api/predict", json={"mes": "12"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["prob_atraso"] == 0.61
    assert body["nivel_risco"] == "alto"
    assert fake_cliente.chamadas == [("predict", {"mes": "12"})]


def test_explain_repassa_atribuicoes(client):
    resp = client.post("/api/explain", json={"mes": "12"})
    assert resp.status_code == 200
    assert resp.json()["atribuicoes"] == [{"feature": "mes", "atribuicao": 0.1}]
    # /explain nao ganha nivel_risco: so o /predict anexa
    assert "nivel_risco" not in resp.json()


def test_predict_repassa_erro_da_anac_api_sem_reescrever():
    cliente = FakeCliente(predict_resposta=RespostaApi(422, {"detail": "payload invalido"}))
    with TestClient(create_app(cliente=cliente)) as c:
        resp = c.post("/api/predict", json={})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "payload invalido"


def test_estaticos_servidos_na_raiz(tmp_path, fake_cliente):
    (tmp_path / "index.html").write_text("<html>frontend</html>")
    with TestClient(create_app(cliente=fake_cliente, static_dir=tmp_path)) as c:
        resp = c.get("/")
    assert resp.status_code == 200
    assert "frontend" in resp.text


def test_sem_diretorio_estatico_api_continua_disponivel(tmp_path, fake_cliente):
    with TestClient(create_app(cliente=fake_cliente, static_dir=tmp_path / "nao-existe")) as c:
        assert c.get("/healthz").status_code == 200
        assert c.get("/").status_code == 404


def test_dashboard_devolve_o_resultado_do_cliente(client, fake_dashboard):
    resp = client.get("/api/dashboard")
    assert resp.status_code == 200
    assert resp.json() == fake_dashboard._resultado
    assert fake_dashboard.chamadas == [False]


def test_dashboard_atualizar_forca_o_cliente(client, fake_dashboard):
    client.get("/api/dashboard?atualizar=true")
    assert fake_dashboard.chamadas == [True]
