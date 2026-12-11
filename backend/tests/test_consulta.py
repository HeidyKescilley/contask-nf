"""Consulta tributária (reforma) e de retenções: busca por texto, item, código e NBS, alíquotas e regras."""
from datetime import date
from decimal import Decimal

from app.consulta import retencoes, tributaria


def test_interpreta_o_que_foi_digitado():
    assert tributaria.interpretar("1.1302.21.00") == ("nbs", "113022100")
    assert tributaria.interpretar("17.19.01") == ("ctribnac", "171901")
    assert tributaria.interpretar("171901") == ("ctribnac", "171901")
    assert tributaria.interpretar("17.19") == ("item", "17.19")
    assert tributaria.interpretar("7.02") == ("item", "7.02")
    assert tributaria.interpretar("honorários contábeis")[0] == "texto"


def test_contabilidade_pelo_texto_codigo_e_nbs():
    dia = date(2026, 12, 11)
    for q in ("contabilidade", "honorários contábeis", "17.19", "17.19.01", "1.1302.21.00"):
        r = tributaria.consultar(q, dia)
        assert r["itens"][0]["item"] == "17.19", q
    it = tributaria.consultar("17.19", dia)["itens"][0]
    assert [c["codigo"] for c in it["ctribnac"]] == ["171901"]
    assert {n["codigo"] for n in it["nbs"]} == {"113022100", "113022200", "113022300"}
    assert all(o["cindop"]["codigo"] == "100301" for n in it["nbs"] for o in n["opcoes"])
    [c] = it["classificacoes"]
    assert (c["codigo"], c["cst"], c["reducao"]["cbs"]) == ("200052", "200", 30.0)
    a26, a27 = c["aliquotas"]
    assert a26["efetivas"]["cbs"] == 0.63 and a26["efetivas"]["ibs"] == 0.07 and a26["efetivas"]["total"] == 0.7
    assert a27["projecao"] and a27["efetivas"]["cbs"] == 7.84 and a27["efetivas"]["total"] == 7.91
    # NBS informada: só ela aparece no item
    so = tributaria.consultar("1.1302.21.00", dia)["itens"][0]
    assert [n["codigo"] for n in so["nbs"]] == ["113022100"]


def test_aliquotas_de_hoje_e_do_ano_que_vem():
    r = tributaria.consultar("17.19", date(2026, 12, 11))
    a26, a27 = r["anos"]
    assert (a26["ano"], a26["cbs"], a26["ibs_uf"], a26["ibs_mun"], a26["projecao"]) == (2026, 0.9, 0.1, 0.0, False)
    assert (a27["ano"], a27["cbs"], a27["ibs_uf"], a27["ibs_mun"], a27["projecao"]) == (2027, 11.2, 0.05, 0.05, True)


def test_outros_servicos_e_busca_sem_resultado():
    dia = date(2026, 12, 11)
    assert tributaria.consultar("locação de imóveis", dia)["itens"][0]["item"] == "99.03.01"
    assert tributaria.consultar("advogado", dia)["itens"][0]["item"] in {"17.14", "15.18"}
    assert "17.14" in [i["item"] for i in tributaria.consultar("advogado", dia)["itens"]]
    assert tributaria.consultar("desenvolvimento de software", dia)["itens"][0]["item"] == "01.01"
    obra = tributaria.consultar("7.02", dia)["itens"][0]
    assert {"200045", "200046"} <= {c["codigo"] for c in obra["classificacoes"]}
    assert tributaria.consultar("xyzwq", dia)["itens"] == []


def test_retencoes_contabilidade_simples_e_2027():
    v = Decimal("10000")
    r = {x["tributo"]: x for x in retencoes.avaliar("17.19", v, simples=False, ano=2026)["linhas"]}
    assert (r["IRRF"]["situacao"], r["IRRF"]["valor"]) == ("sim", 150.0)
    assert (r["PIS"]["valor"], r["COFINS"]["valor"], r["CSLL"]["valor"]) == (65.0, 300.0, 100.0)
    assert r["INSS"]["situacao"] == "nao" and r["ISS"]["situacao"] == "depende"
    assert retencoes.avaliar("17.19", v, ano=2026)["liquido"] == 9385.0
    # Simples: nada federal
    s = {x["tributo"]: x["situacao"] for x in retencoes.avaliar("17.19", v, simples=True, ano=2026)["linhas"]}
    assert s["IRRF"] == s["PIS"] == s["COFINS"] == s["CSLL"] == "nao"
    # 2027: PIS e COFINS extintos, fica a CSLL
    t = [x["tributo"] for x in retencoes.avaliar("17.19", v, ano=2027)["linhas"]]
    assert "PIS" not in t and "COFINS" not in t and "CSLL" in t
    # retenção somada de até R$ 10,00 dispensada
    p = {x["tributo"]: x for x in retencoes.avaliar("17.19", Decimal("150"), ano=2026)["linhas"]}
    assert p["PIS"]["situacao"] == "nao" and "dispensada" in p["PIS"]["motivo"] and "6,98" in p["PIS"]["motivo"]


def test_retencoes_limpeza_e_obra():
    r = {x["tributo"]: x for x in retencoes.avaliar("7.10", Decimal("1000"), ano=2026)["linhas"]}
    assert (r["IRRF"]["aliquota"], r["INSS"]["situacao"], r["ISS"]["situacao"]) == (1.0, "depende", "sim")
    obra = retencoes.avaliar("7.02", Decimal("1000"), simples=True, ano=2026)
    o = {x["tributo"]: x["situacao"] for x in obra["linhas"]}
    assert o["INSS"] == "depende" and o["ISS"] == "sim" and "execução da obra" in obra["iss_local"]
    # Simples fora do Anexo IV: sem INSS
    assert {x["tributo"]: x["situacao"] for x in retencoes.avaliar("8.02", Decimal("1000"), simples=True)["linhas"]}["INSS"] == "nao"


def test_rotas_exigem_login_e_validam(cliente, app_teste):
    from fastapi.testclient import TestClient
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as anonimo:
        assert anonimo.get("/api/consulta/tributaria?q=contabilidade").status_code == 401
    r = cliente.get("/api/consulta/tributaria", params={"q": "contabilidade"})
    assert r.status_code == 200 and r.json()["itens"][0]["item"] == "17.19"
    assert cliente.get("/api/consulta/tributaria", params={"q": "a"}).status_code == 422
    r = cliente.get("/api/consulta/retencoes", params={"q": "17.19", "valor": "1.000,00", "simples": "false"})
    assert r.status_code == 200
    linhas = {x["tributo"]: x for x in r.json()["itens"][0]["ano_atual"]["linhas"]}
    assert linhas["IRRF"]["valor"] == 15.0
    assert cliente.get("/api/consulta/retencoes", params={"q": "17.19", "valor": "abc"}).status_code == 422
    assert cliente.get("/api/consulta/retencoes", params={"q": "17.19", "aliquota_iss": "9"}).status_code == 422
