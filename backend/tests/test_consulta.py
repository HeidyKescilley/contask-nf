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
    # o benefício depende de requisito: a tributação integral aparece junto, e antes
    integral, c = it["classificacoes"]
    assert integral["codigo"] == "000001" and integral["alternativa"] and integral["condicoes"] is None
    assert (c["codigo"], c["cst"], c["reducao"]["cbs"]) == ("200052", "200", 30.0)
    a26, a27 = c["aliquotas"]
    assert a26["efetivas"]["cbs"] == 0.63 and a26["efetivas"]["ibs"] == 0.07 and a26["efetivas"]["total"] == 0.7
    assert not a27["projecao"] and a27["efetivas"]["cbs"] == 7.28 and a27["efetivas"]["total"] == 7.35
    # NBS informada: só ela aparece no item
    so = tributaria.consultar("1.1302.21.00", dia)["itens"][0]
    assert [n["codigo"] for n in so["nbs"]] == ["113022100"]


def test_aliquotas_de_hoje_e_do_ano_que_vem():
    r = tributaria.consultar("17.19", date(2026, 12, 11))
    a26, a27 = r["anos"]
    assert (a26["ano"], a26["cbs"], a26["ibs_uf"], a26["ibs_mun"], a26["projecao"]) == (2026, 0.9, 0.1, 0.0, False)
    assert (a27["ano"], a27["cbs"], a27["ibs_uf"], a27["ibs_mun"], a27["projecao"]) == (2027, 10.4, 0.05, 0.05, False)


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


def test_aliquota_fixa_e_base_reduzida():
    """221001 (locação com alíquota sobre a receita bruta) usa a alíquota própria, não a de referência."""
    from app.consulta.tributaria import _efetivas, aliquotas, base
    d = base()
    a26, a27 = aliquotas(d, 2026), aliquotas(d, 2027)
    loc = d["cclasstrib"]["221001"]
    e26 = _efetivas(loc, a26, "221001")
    assert (e26["cbs"], e26["ibs"], e26["total"]) == (3.285, 0.365, 3.65)
    e27 = _efetivas(loc, a27, "221001")
    assert e27["total"] == 3.65 and e27["cbs"] is None and "487" in e27["regra"]
    # setor financeiro: uniforme do setor, sem a alíquota de referência no ano sem valor
    assert _efetivas(d["cclasstrib"]["010002"], a27, "010002")["total"] == 10.85
    assert _efetivas(d["cclasstrib"]["010002"], aliquotas(d, 2029), "010002")["total"] is None
    # transporte internacional: base reduzida a 50%
    assert _efetivas(d["cclasstrib"]["222001"], a26, "222001")["total"] == 0.5
    # na consulta do serviço
    it = tributaria.consultar("99.03.01", date(2026, 12, 11))["itens"][0]
    c = {x["codigo"]: x for x in it["classificacoes"]}["221001"]
    assert [x["efetivas"]["total"] for x in c["aliquotas"]] == [3.65, 3.65]


def test_sugestoes_enquanto_digita(cliente):
    def itens(q):
        r = cliente.get("/api/consulta/sugestoes", params={"q": q})
        assert r.status_code == 200
        return [x["item"] for x in r.json()]
    assert itens("contab")[0] == "17.19"
    assert itens("honor cont")[0] == "17.19"
    assert "17.14" in itens("advog")
    assert itens("alug imo")[0] == "99.03.01"
    assert itens("17.1")[:3] == ["17.10", "17.11", "17.12"]
    assert itens("990301") == ["99.03.01"]
    assert itens("x") == []


def test_condicoes_de_uso_acompanham_a_aliquota():
    """Ninguém pode ler os 3,65% da locação sem ler, junto, que o contrato é antigo e com prazo determinado."""
    it = tributaria.consultar("99.03.01", date(2026, 12, 18))["itens"][0]
    codigos = [c["codigo"] for c in it["classificacoes"]]
    assert codigos[0] == "200027" and codigos[-1] == "221001"
    c = it["classificacoes"][-1]["condicoes"]
    texto = " ".join([c["resumo"], *c["exige"], *c["atencao"]])
    assert c["nivel"] == "restrita" and "16/01/2025" in c["resumo"] and "prazo determinado" in c["resumo"]
    assert "31/12/2025" in texto and "31/12/2028" in texto and "Registro" in texto and "art. 487" in c["base"]


def test_todo_beneficio_tem_condicao():
    from app.consulta import condicoes
    d = tributaria.base()
    for cod, c in d["cclasstrib"].items():
        x = condicoes.de(cod, c)
        if c["cst"] != "000" or any((c.get("reducao") or {}).values()):
            assert x and x["resumo"] and x["base"] and x["nivel"] in condicoes.ORDEM, cod
    # texto próprio, e não o aviso genérico, para toda classificação que a NFS-e usa na correlação
    usadas = {linha[3] for linha in d["correlacao"]} if len(d["correlacao"][0]) > 3 else set()
    usadas = {u for u in usadas if u in d["cclasstrib"]}
    assert "221001" in usadas
    assert [u for u in sorted(usadas) if d["cclasstrib"][u]["cst"] != "000" and u not in condicoes.CONDICOES
            and not u.startswith("8200")] == []
    assert set(condicoes.CONDICOES) <= set(d["cclasstrib"])


def test_condicoes_nos_produtos_e_no_emissor(cliente):
    from app.emissor import tabelas
    from app.reforma import produtos

    def classes(ncm):
        return [c["codigo"] for c in produtos.consultar(ncm)["itens"][0]["classificacoes"]]
    assert classes("4901.99.00")[0] == "410008"          # livro é imune
    assert "200032" in classes("3004.90.69")             # medicamento
    assert "200013" in classes("9619.00.00")             # saúde menstrual
    op = {c["codigo"]: c for c in tabelas.opcoes_ibscbs()["cclasstrib"]}
    assert "16/01/2025" in op["221001"]["condicoes"]["resumo"] and op["000001"]["condicoes"] is None
