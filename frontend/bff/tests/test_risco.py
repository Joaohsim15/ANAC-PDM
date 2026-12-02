from app.risco import nivel_risco


def test_faixas_de_risco_mesmos_limiares_da_anac_api():
    assert nivel_risco(0.60) == "alto"
    assert nivel_risco(0.599999) == "medio"
    assert nivel_risco(0.50) == "medio"
    assert nivel_risco(0.499999) == "baixo"
