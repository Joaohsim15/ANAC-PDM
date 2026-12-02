from app.schema import load_contract


def test_contrato_tem_19_features_10_obrigatorias_9_nullable():
    contrato = load_contract()
    features = contrato["features"]
    assert len(features) == 19
    obrigatorias = [f for f in features if not f.get("nullable")]
    nullable = [f for f in features if f.get("nullable")]
    assert len(obrigatorias) == 10
    assert len(nullable) == 9
