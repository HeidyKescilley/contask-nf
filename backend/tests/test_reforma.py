"""Módulo Reforma tributária: consulta de produtos, simulador 2027, check-up de fornecedor e monitor de créditos."""
import io
import zipfile

import pytest

from app.consulta import tributaria
from app.reforma import fornecedor, produtos

EMPRESA = "11222333000181"
CLIENTE_PJ = "44555666000177"
FORN_SIMPLES = "22333444000155"
FORN_REGULAR = "33444555000166"
CONTADOR = "55666777000188"


def _nfe(chave, emit, dest, itens, *, crt="3", tp="1", mod="55", dia="2026-03-10"):
    dets = "".join(
        f'<det nItem="{i}"><prod><cProd>{i}</cProd><xProd>{x}</xProd><NCM>{ncm}</NCM><CFOP>{cfop}</CFOP>'
        f'<vProd>{v}</vProd></prod><imposto><PIS><PISAliq><CST>01</CST></PISAliq></PIS></imposto></det>'
        for i, (x, ncm, cfop, v) in enumerate(itens, 1))
    dest_xml = f"<dest><CNPJ>{dest}</CNPJ><xNome>Destino</xNome></dest>" if dest else ""
    return (f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe{chave}" versao="4.00">'
            f"<ide><mod>{mod}</mod><tpNF>{tp}</tpNF><dhEmi>{dia}T10:00:00-03:00</dhEmi></ide>"
            f"<emit><CNPJ>{emit}</CNPJ><xNome>Emitente {emit[:4]}</xNome><CRT>{crt}</CRT></emit>{dest_xml}"
            f"{dets}</infNFe></NFe></nfeProc>").encode()


def _nfse(chave, prest, toma, valor, desc="Honorários contábeis", simples="1"):
    return (f'<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse"><infNFSe Id="NFS{chave}"><emit><CNPJ>{prest}</CNPJ>'
            f"<xNome>Contabilidade</xNome></emit><DPS><infDPS><dhEmi>2026-03-15T09:00:00-03:00</dhEmi>"
            f"<prest><CNPJ>{prest}</CNPJ><regTrib><opSimpNac>{simples}</opSimpNac></regTrib></prest>"
            f"<toma><CNPJ>{toma}</CNPJ><xNome>Padaria</xNome></toma><serv><cServ><cTribNac>171901</cTribNac>"
            f"<xDescServ>{desc}</xDescServ></cServ></serv><valores><vServPrest><vServ>{valor}</vServ></vServPrest></valores>"
            f"</infDPS></DPS></infNFSe></NFSe>").encode()


def _zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("venda.xml", _nfe("1" * 44, EMPRESA, CLIENTE_PJ, [("PAO FRANCES KG", "19059090", "5101", "1000.00")]))
        z.writestr("nfce.xml", _nfe("2" * 44, EMPRESA, None, [("BOLO DE CENOURA", "19052090", "5101", "500.00")], mod="65"))
        z.writestr("farinha.xml", _nfe("3" * 44, FORN_SIMPLES, EMPRESA, [("FARINHA DE TRIGO 25KG", "11010010", "5102", "400.00")], crt="1"))
        z.writestr("freezer.xml", _nfe("4" * 44, FORN_REGULAR, EMPRESA, [("FREEZER HORIZONTAL", "84183000", "5102", "3000.00")]))
        z.writestr("devolucao.xml", _nfe("5" * 44, CLIENTE_PJ, EMPRESA, [("PAO FRANCES KG", "19059090", "5202", "100.00")]))
        z.writestr("contador.xml", _nfse("6" * 50, CONTADOR, EMPRESA, "300.00", simples="1"))
        z.writestr("outro_ano.xml", _nfe("7" * 44, EMPRESA, CLIENTE_PJ, [("PAO", "19059090", "5101", "999.00")], dia="2025-12-31"))
        z.writestr("leia.txt", "nada")
    return buf.getvalue()


def test_base_oficial_separa_o_imposto_seletivo():
    """Os cClassTrib do Imposto Seletivo repetem códigos do IBS/CBS e não podem substituir a descrição deles."""
    c = tributaria.base()["cclasstrib"]["000001"]
    assert c["descricao"].startswith("Situações tributadas integralmente")
    assert tributaria.base()["cclasstrib"]["200003"]["cst"] == "200"


def test_consulta_de_produto_pelo_ncm_e_pela_descricao(cliente):
    r = cliente.get("/api/reforma/produtos", params={"q": "1905.90.90"})
    assert r.status_code == 200, r.text
    item = r.json()["itens"][0]
    assert item["ncm"] == "19059090" and item["regime_diferenciado"]
    cesta = next(c for c in item["classificacoes"] if c["codigo"] == "200003")
    assert cesta["anexo"] == "I" and "pão francês" in cesta["condicao"]
    assert cesta["aliquotas"][1]["efetivas"]["total"] == 0  # alíquota zero em 2027
    assert item["classificacoes"][-1]["codigo"] == "000001" and item["classificacoes"][-1]["alternativa"]
    assert "2202" in [i["ncm"][:4] for i in cliente.get("/api/reforma/produtos", params={"q": "refrigerante"}).json()["itens"]]
    assert produtos.reducao_provavel("19059090")["reducao_cbs"] == 100
    assert produtos.reducao_provavel("84183000") is None


def test_simulador_completo(cliente):
    r = cliente.post("/api/reforma/simulacoes", json={"cnpj": "11.222.333/0001-81", "nome": "Padaria Exemplo",
                                                      "regime": "presumido", "atividade": "1091102 Fabricação de produtos de padaria"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = cliente.post(f"/api/reforma/simulacoes/{sid}/arquivos", files=[("arquivos", ("notas.zip", _zip(), "application/zip"))])
    assert r.status_code == 200, r.text
    assert r.json()["itens"] == 6  # a nota de 2025 fica de fora
    # mandar de novo não duplica
    assert cliente.post(f"/api/reforma/simulacoes/{sid}/arquivos",
                        files=[("arquivos", ("notas.zip", _zip(), "application/zip"))]).json()["itens"] == 0
    grupos = {g["descricao"]: g for g in cliente.get(f"/api/reforma/simulacoes/{sid}/grupos").json()["grupos"]
              if g["classe"] != "devolucao"}
    assert grupos["PAO FRANCES KG"]["classe"] == "venda" and grupos["PAO FRANCES KG"]["sugestao"]["reducao"] == 100
    assert grupos["FARINHA DE TRIGO 25KG"]["classe"] == "insumo"  # indústria: insumo
    assert grupos["FREEZER HORIZONTAL"]["classe"] == "ativo"
    assert grupos["Honorários contábeis"]["classe"] == "uso_consumo"
    devol = [g for g in cliente.get(f"/api/reforma/simulacoes/{sid}/grupos").json()["grupos"] if g["classe"] == "devolucao"]
    assert len(devol) == 1 and devol[0]["papel"] == "venda"

    res = cliente.post(f"/api/reforma/simulacoes/{sid}/calcular").json()["resultado"]
    t = res["totais"]
    assert t["receita"] == 1400.0
    assert t["atual"] == pytest.approx(1400 * 0.0365, abs=0.02)
    assert res["aliquotas"]["total"] == pytest.approx(11.3)
    assert t["reforma_debito"] == pytest.approx(1400 * 0.113, abs=0.02)
    assert t["reforma_credito"] == pytest.approx(400 * 0.01 + 3000 * 0.113 + 300 * 0.113, abs=0.03)
    assert t["reforma"] == 0 and t["saldo_credor_final"] > 0  # comprou mais do que vendeu: crédito acumulado
    assert t["compras_de_simples"] == 400.0  # a farinha (o contador não é do Simples: opSimpNac 1)
    titulos = [p["titulo"] for p in res["pontos"]]
    assert "Padaria e confeitaria" in titulos and "Produtos que podem ter redução ou alíquota zero" in titulos
    assert "Uso e consumo passa a dar crédito" in titulos and "Fornecedores do Simples geram menos crédito" in titulos

    # a pessoa confirma que o pão francês tem alíquota zero
    g = grupos["PAO FRANCES KG"]["grupo"]
    assert cliente.put(f"/api/reforma/simulacoes/{sid}/grupos/{g}", json={"reducao": 100}).status_code == 200
    res = cliente.post(f"/api/reforma/simulacoes/{sid}/calcular").json()["resultado"]
    assert res["totais"]["reforma_debito"] == pytest.approx(500 * 0.113, abs=0.02)  # só o bolo (a devolução era do pão)
    assert cliente.put(f"/api/reforma/simulacoes/{sid}/grupos/{g}", json={"classe": "ativo"}).status_code == 422

    pdf = cliente.get(f"/api/reforma/simulacoes/{sid}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert cliente.post(f"/api/reforma/simulacoes/{sid}/ia").status_code == 409  # IA desligada: avisa, não quebra


def test_simples_mostra_a_escolha_do_das(cliente):
    sid = cliente.post("/api/reforma/simulacoes", json={"cnpj": EMPRESA, "nome": "Padaria", "regime": "simples",
                                                        "atividade": "4721102 Padaria e confeitaria"}).json()["id"]
    cliente.post(f"/api/reforma/simulacoes/{sid}/arquivos", files=[("arquivos", ("n.zip", _zip(), "application/zip"))])
    res = cliente.post(f"/api/reforma/simulacoes/{sid}/calcular").json()["resultado"]
    assert res["das"]["anexo"] == "I" and res["simples"]["no_das"] == pytest.approx(1400 * 0.06 * 0.155, abs=0.02)
    assert "Ficar com tudo no DAS ou recolher CBS e IBS por fora" in [p["titulo"] for p in res["pontos"]]


DADOS_PUBLICOS = {"razao_social": "FORNECEDOR EXEMPLO LTDA", "descricao_situacao_cadastral": "ATIVA",
                  "data_inicio_atividade": "2015-01-10", "opcao_pelo_simples": False, "opcao_pelo_mei": False,
                  "capital_social": 200000, "cnae_fiscal_descricao": "Comércio atacadista", "municipio": "BRASILIA", "uf": "DF"}


@pytest.fixture()
def cnpj_publico(monkeypatch):
    dados = dict(DADOS_PUBLICOS)
    monkeypatch.setattr(fornecedor, "consultar_cnpj", lambda cnpj: {"bruto": dict(dados)})
    return dados


def test_checkup_de_fornecedor(cliente, cnpj_publico):
    r = cliente.post("/api/reforma/fornecedores", json={"cnpj": "33.444.555/0001-66"})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["nota"] == 100 and c["faixa"] == "A" and c["parcial"]  # sem CND: nota parcial
    cnd = next(f for f in c["fatores"] if f["chave"] == "cnd")
    assert cnd["pontos"] is None and cnd["resultado"] == "Não consultada"
    # a pessoa emitiu a certidão no site da Receita e ela saiu positiva
    r = cliente.put(f"/api/reforma/fornecedores/{c['id']}/cnd", json={"resultado": "positiva", "data": "2026-12-10"})
    c = r.json()
    assert c["nota"] == round(50 / 85 * 100) and c["faixa"] == "C" and not c["parcial"]
    # empresa nova e do Simples pesa mais
    cnpj_publico.update(data_inicio_atividade="2026-09-01", opcao_pelo_simples=True)
    c = cliente.post(f"/api/reforma/fornecedores/{c['id']}/atualizar").json()
    assert c["nota"] < 30 and c["faixa"] == "E"
    # baixada: eliminatório
    cnpj_publico.update(descricao_situacao_cadastral="BAIXADA")
    c = cliente.post(f"/api/reforma/fornecedores/{c['id']}/atualizar").json()
    assert c["nota"] == 0 and "baixada" in c["eliminatorio"]
    assert len(c["historico"]) == 1  # mesmo dia: uma linha só
    assert cliente.put(f"/api/reforma/fornecedores/{c['id']}/vigiar", json={"vigiar": True}).json()["vigiar"]
    assert cliente.post("/api/reforma/fornecedores", json={"cnpj": "123"}).status_code == 422


def test_isolamento_entre_escritorios(app_teste, cliente, cnpj_publico):
    from tests.test_monitoramento import _cliente_ana
    sid = cliente.post("/api/reforma/simulacoes", json={"cnpj": EMPRESA, "nome": "X", "regime": "real"}).json()["id"]
    cid = cliente.post("/api/reforma/fornecedores", json={"cnpj": FORN_REGULAR}).json()["id"]
    ana = _cliente_ana(app_teste, cliente)
    assert ana.get(f"/api/reforma/simulacoes/{sid}").status_code == 404
    assert ana.get(f"/api/reforma/simulacoes/{sid}/pdf").status_code == 404
    assert ana.get(f"/api/reforma/fornecedores/{cid}").status_code == 404
    assert ana.get("/api/reforma/fornecedores").json()["checkups"] == []
    assert ana.get("/api/reforma/creditos").status_code == 200


def test_reforma_exige_login(app_teste):
    from fastapi.testclient import TestClient
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/reforma/produtos", params={"q": "arroz"}).status_code == 401
        assert c.get("/api/reforma/simulacoes").status_code == 401


def test_consulta_publica_do_site(app_teste):
    from fastapi.testclient import TestClient
    from app.api.reforma import limite_publico
    limite_publico._erros.clear()
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        r = c.get("/api/publico/produtos", params={"q": "pão francês"})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["itens"][0]["ncm"] == "19059090" and len(d["itens"]) <= 5
        assert d["itens"][0]["classificacoes"][0]["total_2027"] == 0
        assert c.get("/api/publico/produtos", params={"q": "a"}).status_code == 422
        for _ in range(60):
            c.get("/api/publico/produtos", params={"q": "arroz"})
        assert c.get("/api/publico/produtos", params={"q": "arroz"}).status_code == 429
    limite_publico._erros.clear()
