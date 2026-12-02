from app.dashboard import ClienteDashboardBigQuery


def test_coletar_roda_as_4_consultas_e_usa_1a_linha_do_desempenho():
    chamadas = []

    def executor(sql: str):
        chamadas.append(sql)
        if "vw_anac_saude_streaming" in sql:
            return [{"fluxo": "voos_predicoes", "eventos_15min": 12}]
        if "vw_anac_gold_desempenho_streaming" in sql:
            return [{"acuracia_limiar_50": 0.7}]
        if "GROUP BY workflow" in sql:
            return [{"workflow": "TF-01", "execucoes": 5}]
        return [{"workflow": "TF-00", "status": "erro"}]

    cliente = ClienteDashboardBigQuery(project="proj", dataset="tf_anac", executor=executor)
    resultado = cliente.coletar()

    assert len(chamadas) == 4
    assert resultado["saude_streaming"] == [{"fluxo": "voos_predicoes", "eventos_15min": 12}]
    assert resultado["desempenho_modelo"] == {"acuracia_limiar_50": 0.7}
    assert resultado["orquestracao"] == [{"workflow": "TF-01", "execucoes": 5}]
    assert resultado["alertas_24h"] == [{"workflow": "TF-00", "status": "erro"}]
    assert resultado["erros"] == {}


def test_falha_de_uma_consulta_nao_derruba_as_demais():
    def executor(sql: str):
        if "tb_anac_orquestracao_log" in sql:
            raise RuntimeError("tabela nao encontrada")
        return [{"ok": True}]

    cliente = ClienteDashboardBigQuery(project="proj", dataset="tf_anac", executor=executor)
    resultado = cliente.coletar()

    assert resultado["saude_streaming"] == [{"ok": True}]
    assert resultado["orquestracao"] is None
    assert resultado["alertas_24h"] is None
    assert "orquestracao" in resultado["erros"]
    assert "alertas_24h" in resultado["erros"]


def test_cache_evita_nova_consulta_dentro_do_ttl():
    contagem = {"n": 0}

    def executor(sql: str):
        contagem["n"] += 1
        return [{"ok": True}]

    cliente = ClienteDashboardBigQuery(project="proj", dataset="tf_anac", executor=executor, cache_ttl_s=60.0)
    cliente.coletar()
    cliente.coletar()

    assert contagem["n"] == 4  # 4 consultas na 1a chamada, nenhuma na 2a (cache)


def test_forcar_ignora_o_cache():
    contagem = {"n": 0}

    def executor(sql: str):
        contagem["n"] += 1
        return [{"ok": True}]

    cliente = ClienteDashboardBigQuery(project="proj", dataset="tf_anac", executor=executor, cache_ttl_s=60.0)
    cliente.coletar()
    cliente.coletar(forcar=True)

    assert contagem["n"] == 8
