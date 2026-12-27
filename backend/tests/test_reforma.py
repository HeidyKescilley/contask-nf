"""Módulo Reforma tributária: consulta de produtos, simulador 2027, check-up de fornecedor e monitor de créditos."""
import io
import zipfile

import pytest

from app.consulta import tributaria
from app.reforma import cnd, fornecedor, produtos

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


def test_imposto_seletivo_por_periodo_e_sem_aliquota(cliente):
    """Refrigerante aparecia só com a alíquota cheia: a base perdia as alíquotas do IS que têm data de fim."""
    item = cliente.get("/api/reforma/produtos", params={"q": "2202.10.00"}).json()["itens"][0]
    sel = item["imposto_seletivo"]
    assert sel["aliquota"] == 10 and sel["periodos"][0]["fim"] == "2033-12-31" and not sel["sem_aliquota"]
    assert "10% de 2027 a 2033" in sel["texto"] and "primeiro fornecimento" in sel["texto"]
    cerveja = produtos.imposto_seletivo("22030000")
    assert [x["aliquota"] for x in cerveja["periodos"]] == [3, 5, 7, 9, 11, 20]
    assert produtos.imposto_seletivo("24021000")["ad_rem"][0]["unidade"] == "vintena"
    caminhao = produtos.imposto_seletivo("87042110")  # sujeito ao IS, ainda sem alíquota na tabela da Receita
    assert caminhao["sem_aliquota"] and caminhao["aliquota"] is None and "ainda não está na tabela" in caminhao["texto"]
    assert produtos.imposto_seletivo("22011000") is None  # água sem açúcar
    publico = cliente.get("/api/publico/produtos", params={"q": "2202.10.00"})
    assert publico.status_code == 200 and "10% de 2027 a 2033" in publico.json()["itens"][0]["imposto_seletivo"]["texto"]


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
    assert res["aliquotas"]["total"] == pytest.approx(10.5)
    assert t["reforma_debito"] == pytest.approx(1400 * 0.105, abs=0.02)
    assert t["reforma_credito"] == pytest.approx(400 * 0.01 + 3000 * 0.105 + 300 * 0.105, abs=0.03)
    assert t["reforma"] == 0 and t["saldo_credor_final"] > 0  # comprou mais do que vendeu: crédito acumulado
    assert t["compras_de_simples"] == 400.0  # a farinha (o contador não é do Simples: opSimpNac 1)
    titulos = [p["titulo"] for p in res["pontos"]]
    assert "Padaria e confeitaria" in titulos and "Produtos que podem ter redução ou alíquota zero" in titulos
    assert "Uso e consumo passa a dar crédito" in titulos and "Fornecedores do Simples geram menos crédito" in titulos

    # a pessoa confirma que o pão francês tem alíquota zero
    g = grupos["PAO FRANCES KG"]["grupo"]
    assert cliente.put(f"/api/reforma/simulacoes/{sid}/grupos/{g}", json={"reducao": 100}).status_code == 200
    res = cliente.post(f"/api/reforma/simulacoes/{sid}/calcular").json()["resultado"]
    assert res["totais"]["reforma_debito"] == pytest.approx(500 * 0.105, abs=0.02)  # só o bolo (a devolução era do pão)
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
                  "data_inicio_atividade": "2015-01-10", "data_situacao_cadastral": "2015-01-10", "opcao_pelo_simples": False, "opcao_pelo_mei": False,
                  "capital_social": 200000, "cnae_fiscal_descricao": "Comércio atacadista", "municipio": "BRASILIA", "uf": "DF"}


@pytest.fixture()
def cnpj_publico(monkeypatch):
    dados = dict(DADOS_PUBLICOS)
    monkeypatch.setattr(fornecedor, "consultar_cnpj", lambda cnpj: {"bruto": dict(dados)})
    return dados


@pytest.fixture()
def certidao(monkeypatch):
    """Troca a FiscalAPI por respostas na memória: {cnpj: Certidao ou ErroCnd}; o padrão é negativa."""
    from datetime import date, timedelta
    estado = {"resposta": cnd.Certidao("negativa", date.today(), date.today() + timedelta(days=180), "AAAA.BBBB", b"%PDF-1.4 x"),
              "chamadas": []}

    def consultar(cnpj):
        estado["chamadas"].append(cnpj)
        if isinstance(estado["resposta"], Exception):
            raise estado["resposta"]
        return estado["resposta"]
    monkeypatch.setattr(cnd, "consultar", consultar)
    return estado


def _checkup(cliente, cnpj=FORN_REGULAR):
    r = cliente.post("/api/reforma/fornecedores", json={"cnpj": cnpj})
    assert r.status_code == 201, r.text
    return cliente.get(f"/api/reforma/fornecedores/{r.json()['id']}").json() | {"aviso": r.json()["aviso"]}


def test_sem_certidao_nao_ha_nota(cliente, cnpj_publico):
    c = _checkup(cliente)
    assert c["nota"] is None and c["faixa"] is None and "ainda não está ligada" in c["aviso"]
    assert c["significado"].startswith("Sem nota")
    assert cliente.put(f"/api/reforma/fornecedores/{c['id']}/cnd", json={"resultado": "negativa"}).status_code in (404, 405)


def test_checkup_com_certidao_automatica(cliente, cnpj_publico, certidao):
    c = _checkup(cliente)
    assert certidao["chamadas"] == [FORN_REGULAR]
    assert c["cnd"]["resultado"] == "negativa" and not c["cnd_consultando"] and c["nota"] >= 85 and c["faixa"] == "A"
    assert cliente.get("/api/reforma/fornecedores").json()["certidoes"]["usadas"] == 1
    r = cliente.get(f"/api/reforma/fornecedores/{c['id']}/cnd.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    # repetir o check-up (ou pedir outra no mesmo dia) não gasta de novo
    _checkup(cliente)
    r = cliente.post(f"/api/reforma/fornecedores/{c['id']}/atualizar").json()
    assert "já foi consultada hoje" in r["aviso"] and len(certidao["chamadas"]) == 1


def test_certidao_que_falha_nao_gasta_nem_da_nota(cliente, cnpj_publico, certidao):
    certidao["resposta"] = cnd.ErroCnd("A Receita está demorando.")
    c = _checkup(cliente)
    assert c["nota"] is None and c["cnd_erro"] == "A Receita está demorando."
    assert cliente.get("/api/reforma/fornecedores").json()["certidoes"]["usadas"] == 0


def test_empresa_baixada_tem_nota_zero_sem_gastar_certidao(cliente, cnpj_publico, certidao):
    cnpj_publico.update(descricao_situacao_cadastral="BAIXADA")
    c = _checkup(cliente)
    assert c["nota"] == 0 and c["faixa"] == "E" and "baixada" in c["eliminatorio"] and certidao["chamadas"] == []


def test_limite_de_certidoes_do_plano(cliente, cnpj_publico, certidao, monkeypatch):
    from app.core import planos
    monkeypatch.setattr(planos, "CNDS_SEM_PLANO", 1)
    _checkup(cliente)
    c = _checkup(cliente, FORN_SIMPLES)
    assert "acabaram" in c["aviso"] and c["nota"] is None and len(certidao["chamadas"]) == 1
    # apagar o check-up não devolve a vaga
    feito = next(x for x in cliente.get("/api/reforma/fornecedores").json()["checkups"] if x["cnpj"] == FORN_REGULAR)
    cliente.delete(f"/api/reforma/fornecedores/{feito['id']}")
    assert cliente.get("/api/reforma/fornecedores").json()["certidoes"]["restantes"] == 0


def _avaliar(resultado="negativa", **dados):
    from datetime import date
    hoje = date(2026, 12, 18)
    cert = {"resultado": resultado, "data": "2026-12-18", "validade": "2027-06-16", "consulta_id": 1} if resultado else None
    base = {"descricao_situacao_cadastral": "ATIVA", "data_inicio_atividade": "2005-03-01",
            "data_situacao_cadastral": "2005-03-01", "capital_social": 1_000_000}
    return fornecedor.avaliar(base | dados, cert, [], hoje)


def test_regras_da_nota():
    assert sum(fornecedor.PESOS.values()) == 100
    assert _avaliar()["nota"] == 100
    assert _avaliar(None)["nota"] is None
    # com débito, nem uma empresa antiga e grande passa de 25
    r = _avaliar("positiva")
    assert r["nota"] == 25 and r["faixa"] == "E" and "débitos federais" in r["limite_nota"]
    # recusa da Receita não é prova de débito: nota baixa, sem afirmar que deve
    r = _avaliar("nao_liberada")
    assert r["nota"] == 40 and r["faixa"] == "D" and "débitos" not in r["limite_nota"]
    assert _avaliar("positiva_efeito_negativa")["nota"] == 75
    # dentro do prazo, a nova que não saiu no site da Receita não tira pontos
    r = _avaliar("negativa_nao_renovada")
    assert r["nota"] == 100 and not r["limite_nota"] and "até 16/06/2027" in r["fatores"][0]["explicacao"]
    assert _avaliar("efeito_negativa_nao_renovada")["nota"] == 75
    # empresa nova não tem nota alta, mesmo sem débito
    assert _avaliar(data_inicio_atividade="2026-09-01", data_situacao_cadastral="2026-09-01")["nota"] <= 45
    assert _avaliar(data_inicio_atividade="2026-03-01", data_situacao_cadastral="2026-03-01")["nota"] <= 60
    # reativada há pouco perde pontos; o que não veio vale zero, não some da conta
    assert _avaliar(data_situacao_cadastral="2026-08-01")["nota"] == 88
    assert _avaliar(data_inicio_atividade=None, data_situacao_cadastral=None, capital_social=None)["nota"] == 50
    # o regime não muda a nota, só o crédito
    r = _avaliar(opcao_pelo_simples=True)
    assert r["nota"] == 100 and r["credito"]["nivel"] == "parcial"
    assert fornecedor.avaliar({"descricao_situacao_cadastral": "ATIVA"}, None, [{"cadastro": "CEIS", "tipo": "x", "orgao": "y"}],
                              __import__("datetime").date(2026, 12, 18))["nota"] == 0


def test_certidao_vencida_tira_a_nota():
    from datetime import date
    cert = {"resultado": "negativa", "data": "2026-01-10", "validade": "2026-07-09", "consulta_id": 1}
    r = fornecedor.avaliar({"descricao_situacao_cadastral": "ATIVA"}, cert, None, date(2026, 12, 18))
    assert r["nota"] is None and r["fatores"][0]["resultado"] == "Vencida"


def test_vigilancia_renova_a_certidao_e_ve_a_queda(cliente, cnpj_publico, certidao):
    from datetime import timedelta
    from app.core.db import nova_sessao
    from app.models import FornecedorCheckup, agora
    c = _checkup(cliente)
    cliente.put(f"/api/reforma/fornecedores/{c['id']}/vigiar", json={"vigiar": True})
    certidao["resposta"] = cnd.Certidao("positiva")
    with nova_sessao() as db:
        f = db.get(FornecedorCheckup, c["id"])
        f.consultado_em = agora() - timedelta(days=31)
        f.cnd = {**f.cnd, "consultada_em": "2026-01-01"}
        db.commit()
        feitos = fornecedor.revisar_vigiados(db)
        assert [(x.nota, antes) for x, antes in feitos] == [(25, c["nota"])]


def test_fiscalapi_espera_a_emissao_e_le_a_certidao(app_teste, monkeypatch):
    import base64
    import httpx
    from app.core import config as cfg
    monkeypatch.setenv("CONTASK_FISCALAPI_CHAVE", "fapi_teste")
    cfg.config.cache_clear()
    monkeypatch.setattr(cnd.time, "sleep", lambda s: None)
    pedidos = []

    def responder(req):
        pedidos.append(req)
        if len(pedidos) == 1:
            return httpx.Response(200, headers={"Retry-After": "15"}, json={"source_status": {"error_code": "EM_PROCESSAMENTO"}, "result": None})
        return httpx.Response(200, json={"source_status": {"status": "success"}, "result": {
            "tipo": "cnd_federal", "status": "positiva_com_efeitos_de_negativa", "validade_iso": "2027-06-16", "emissao_iso": "2026-12-18",
            "protocolo": "A1B2.C3D4.E5F6.A7B8", "pdf_base64": base64.b64encode(b"%PDF-1.4 certidao").decode()}})
    # filial: a consulta vai pelo CNPJ da matriz
    r = cnd._consultar("11222333000262", httpx.Client(transport=httpx.MockTransport(responder)))
    assert r.resultado == "positiva_efeito_negativa" and r.validade.isoformat() == "2027-06-16" and r.pdf.startswith(b"%PDF")
    assert len(pedidos) == 2 and pedidos[0].url.params["cnpj"] == EMPRESA and pedidos[0].headers["x-api-key"] == "fapi_teste"
    recusa = {"source_status": {"status": "success", "error_code": ""}, "result": {
        "status": "positiva", "status_raw": "As informações disponíveis são insuficientes para emitir a certidão pela Internet.",
        "validade_iso": "", "emissao_iso": "", "protocolo": "", "pdf_base64": ""}}
    r = cnd._consultar(FORN_REGULAR, httpx.Client(transport=httpx.MockTransport(lambda q: httpx.Response(200, json=recusa))))
    assert r == cnd.Certidao("nao_liberada")

    # certidão antiga ainda válida: lê essa primeiro e tenta uma nova; a recusa ou a falha da nova não some com ela
    def com_antiga(nova):
        ordem = []

        def resp(q):
            ordem.append(q.url.params["emitir_nova"])
            if ordem[-1] == "true":
                return httpx.Response(200, json=nova)
            return httpx.Response(200, json={"source_status": {}, "result": {
                "status": "negativa", "modo": "consulta", "emissao_iso": "2026-10-01", "validade_iso": "2099-03-30",
                "pdf_base64": base64.b64encode(b"%PDF-1.4 antiga").decode()}})
        c = cnd._consultar(FORN_REGULAR, httpx.Client(transport=httpx.MockTransport(resp)))
        assert ordem == ["false", "true"]
        return c
    r = com_antiga(recusa)
    assert r.resultado == "negativa_nao_renovada" and r.pdf and r.validade.year == 2099
    assert com_antiga({"source_status": {"error_code": "PROVIDER_ERROR"}, "result": None}).resultado == "negativa"
    nova = {"source_status": {}, "result": {"status": "negativa", "modo": "emissao", "emissao_iso": "2026-12-18",
            "validade_iso": "2099-06-16", "pdf_base64": base64.b64encode(b"%PDF-1.4 nova").decode()}}
    assert com_antiga(nova).pdf == b"%PDF-1.4 nova"
    for codigo, nossa in ((402, True), (500, False)):
        with pytest.raises(cnd.ErroCnd) as e:
            cnd._consultar(FORN_REGULAR, httpx.Client(transport=httpx.MockTransport(lambda q, c=codigo: httpx.Response(c))))
        assert e.value.nossa is nossa and "fapi" not in str(e.value)
    cfg.config.cache_clear()


def test_conta_so_da_reforma(app_teste, certidao, cnpj_publico, monkeypatch):
    """Formulário do site: conta de 14 dias, 5 certidões, só as rotas da reforma e só os planos dela."""
    from fastapi.testclient import TestClient
    from app.api import leads
    from app.core import autenticacao as auth
    monkeypatch.setattr(leads, "enviar_acesso", lambda *a: "enviado")
    monkeypatch.setattr(auth, "senha_aleatoria", lambda: "Senha-Provisoria-9")
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        pedido = {"nome": "Mercado Exemplo", "segmento": "nenhum", "email": "r@exemplo.test", "telefone": "61999990000", "produto": "reforma"}
        assert c.post("/api/publico/teste", json=pedido).status_code == 201
        c.post("/api/auth/entrar", json={"email": "r@exemplo.test", "senha": "Senha-Provisoria-9"})
        c.post("/api/auth/senha", json={"senha_atual": "Senha-Provisoria-9", "senha_nova": "Outra-Senha-2026"})
        esc = c.get("/api/auth/eu").json()["escritorio"]
        assert esc["produto"] == "reforma"
        assert c.get("/api/uso").json()["periodo_teste"]["dias_restantes"] == 14
        for rota in ("/api/empresas", "/api/emissor/notas", "/api/buscas", "/api/consulta/tributaria"):
            assert c.get(rota).status_code == 403, rota
        assert c.get("/api/reforma/fornecedores").json()["certidoes"] == {"limite": 5, "usadas": 0, "restantes": 5, "teste": True, "ativa": True}
        e = c.get("/api/assinatura").json()
        assert [(p["codigo"], p["preco"], p["cnds"]) for p in e["planos"]] == [
            ("reforma_50", 49.9, 50), ("reforma_100", 79.9, 100), ("reforma_200", 129.9, 200)]


def test_antes_da_certidao_ligada_o_pedido_vira_lista_de_espera(app_teste):
    from fastapi.testclient import TestClient
    from app.core.db import nova_sessao
    from app.models import Lead, Usuario
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/publico/reforma").json() == {"aberto": False}
        for _ in range(2):
            r = c.post("/api/publico/teste", json={"nome": "Mercado Exemplo", "segmento": "nenhum", "email": "r@exemplo.test",
                                                   "telefone": "61999990000", "produto": "reforma"})
            assert r.status_code == 201 and r.json()["envio"] == "espera"
    with nova_sessao() as db:
        leads = db.query(Lead).filter_by(email="r@exemplo.test").all()
        assert [(x.campanha, x.resultado) for x in leads] == [("reforma", "lista_espera")]
        assert db.query(Usuario).filter_by(email="r@exemplo.test").count() == 0


def test_fornecedores_dos_xmls_do_simulador(cliente):
    sid = cliente.post("/api/reforma/simulacoes", json={"cnpj": EMPRESA, "nome": "X", "regime": "real"}).json()["id"]
    cliente.post(f"/api/reforma/simulacoes/{sid}/arquivos", files=[("arquivos", ("n.zip", _zip(), "application/zip"))])
    docs = {f["cnpj"] for f in cliente.get("/api/reforma/fornecedores/das-notas").json()["fornecedores"]}
    assert {FORN_SIMPLES, FORN_REGULAR} <= docs and EMPRESA not in docs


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


# ------------------------------------------------------------------ check-up em lote e fornecedores por XML

def _rodar_fila():
    from app.core.db import nova_sessao
    from app.reforma import lote
    with nova_sessao() as db:
        while (item := lote.proximo(db)) is not None:
            lote.processar(db, item)


def _enviar_zip(cliente):
    return cliente.post("/api/reforma/fornecedores/das-notas/arquivos", files=[("arquivos", ("n.zip", _zip(), "application/zip"))])


def _das_notas(cliente):
    return {f["cnpj"]: f for f in cliente.get("/api/reforma/fornecedores/das-notas").json()["fornecedores"]}


def test_importa_fornecedores_pelos_xmls(cliente):
    r = _enviar_zip(cliente)
    assert r.status_code == 200, r.text
    # farinha, freezer e contador; as vendas da própria empresa não a transformam em fornecedora
    f = _das_notas(cliente)
    assert set(f) == {FORN_SIMPLES, FORN_REGULAR, CONTADOR} and r.json()["novos"] == 3 and r.json()["fornecedores"] == 3
    assert f[FORN_REGULAR]["valor"] == 3000 and f[FORN_REGULAR]["notas"] == 1 and f[FORN_REGULAR]["importado"]
    assert f[FORN_REGULAR]["gasta"] and f[FORN_REGULAR]["checkup"] is None
    # as mesmas notas não contam de novo
    d = _enviar_zip(cliente).json()
    assert d["notas"] == 0 and d["repetidas"] > 0 and _das_notas(cliente)[FORN_REGULAR]["valor"] == 3000
    r = cliente.post("/api/reforma/fornecedores/das-notas/arquivos", files=[("arquivos", ("x.xml", b"nada", "application/xml"))])
    assert r.json()["ignorados"] == 1 and r.json()["notas"] == 0
    assert cliente.delete("/api/reforma/fornecedores/das-notas").status_code == 204 and _das_notas(cliente) == {}


def test_checkup_em_lote(cliente, cnpj_publico, certidao):
    r = cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR, FORN_SIMPLES, FORN_REGULAR]})
    assert r.status_code == 202 and r.json()["na_fila"] == 2
    assert certidao["chamadas"] == []  # nada é feito durante a requisição
    _rodar_fila()
    d = cliente.get("/api/reforma/fornecedores").json()
    assert d["lote"]["prontos"] == 2 and d["lote"]["andamento"] == 0 and d["certidoes"]["usadas"] == 2
    assert {c["cnd"]["resultado"] for c in d["checkups"]} == {"negativa"}
    # repetir em até 30 dias não gasta
    cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR]})
    _rodar_fila()
    assert len(certidao["chamadas"]) == 2
    assert cliente.delete("/api/reforma/fornecedores/lote").status_code == 204
    assert cliente.get("/api/reforma/fornecedores").json()["lote"] is None


def test_lote_que_nao_cabe_no_plano_nao_comeca(cliente, cnpj_publico, certidao, monkeypatch):
    from app.core import planos
    monkeypatch.setattr(planos, "CNDS_SEM_PLANO", 1)
    r = cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR, FORN_SIMPLES]})
    assert r.status_code == 409 and "precisa de 2" in r.json()["detail"]
    assert cliente.get("/api/reforma/fornecedores").json()["lote"] is None
    # duas filiais da mesma empresa usam uma certidão só
    filial = FORN_REGULAR[:8] + "000247"
    assert cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR, filial]}).status_code == 202
    _rodar_fila()
    d = cliente.get("/api/reforma/fornecedores").json()
    assert len(certidao["chamadas"]) == 1 and d["certidoes"]["usadas"] == 1 and d["lote"]["prontos"] == 2
    assert all(c["nota"] is not None and c["cnd"]["resultado"] == "negativa" for c in d["checkups"])
    for c in d["checkups"]:
        assert cliente.get(f"/api/reforma/fornecedores/{c['id']}/cnd.pdf").status_code == 200


def test_falha_no_lote_aparece_e_nao_para_os_outros(cliente, cnpj_publico, certidao, monkeypatch):
    certo = certidao["resposta"]

    def consultar(cnpj):
        if cnpj == FORN_REGULAR:
            raise cnd.ErroCnd("A Receita está demorando.")
        return certo
    monkeypatch.setattr(cnd, "consultar", consultar)
    cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR, FORN_SIMPLES]})
    _rodar_fila()
    d = cliente.get("/api/reforma/fornecedores").json()
    assert d["lote"]["prontos"] == 1 and d["lote"]["erros"][0]["erro"] == "A Receita está demorando."
    assert d["certidoes"]["usadas"] == 1


def test_lote_parado_e_retomado(cliente, cnpj_publico, certidao):
    from app.core.db import nova_sessao
    from app.reforma import lote
    cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR, FORN_SIMPLES]})
    with nova_sessao() as db:
        assert lote.proximo(db)
    cliente.delete("/api/reforma/fornecedores/lote")  # tira só o que não começou
    assert cliente.get("/api/reforma/fornecedores").json()["lote"]["total"] == 1
    with nova_sessao() as db:
        assert lote.proximo(db) is None
        lote.retomar(db)  # o servidor reiniciou
    _rodar_fila()
    assert cliente.get("/api/reforma/fornecedores").json()["lote"]["prontos"] == 1 and len(certidao["chamadas"]) == 1


def test_trabalhadores_fazem_a_fila(cliente, cnpj_publico, certidao):
    import time
    from app.core.db import nova_sessao
    from app.reforma import lote
    t = lote.Trabalhadores(nova_sessao, pausa_s=0.05)
    t.iniciar()
    try:
        cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR, FORN_SIMPLES, CONTADOR]})
        for _ in range(100):
            r = cliente.get("/api/reforma/fornecedores").json()["lote"]
            if not r["andamento"]:
                break
            time.sleep(0.1)
        assert r["prontos"] == 3 and len(certidao["chamadas"]) == 3
    finally:
        t.parar()


def test_resultado_da_certidao_na_lista_das_notas(cliente, cnpj_publico, certidao):
    from datetime import date
    _enviar_zip(cliente)
    for resultado, alvo in (("positiva", FORN_REGULAR), ("positiva_efeito_negativa", FORN_SIMPLES), ("nao_liberada", CONTADOR)):
        certidao["resposta"] = cnd.Certidao(resultado, date.today())
        _checkup(cliente, alvo)
        f = _das_notas(cliente)[alvo]
        assert f["checkup"]["cnd"]["resultado"] == resultado and not f["gasta"]


def test_lote_e_importacao_isolados_por_escritorio(app_teste, cliente, cnpj_publico, certidao):
    from tests.test_monitoramento import _cliente_ana
    ana = _cliente_ana(app_teste, cliente)
    _enviar_zip(cliente)
    cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_REGULAR]})
    assert _das_notas(ana) == {} and ana.get("/api/reforma/fornecedores").json()["lote"] is None
    ana.delete("/api/reforma/fornecedores/lote")
    ana.delete("/api/reforma/fornecedores/das-notas")
    assert len(_das_notas(cliente)) == 3
    assert cliente.get("/api/reforma/fornecedores").json()["lote"]["andamento"] == 1


def test_reforma_segue_a_empresa_selecionada(cliente, cnpj_publico, certidao):
    outra = "99888777000161"
    cliente.post("/api/reforma/fornecedores/das-notas/arquivos", files=[
        ("arquivos", ("a.xml", _nfe("1" * 44, FORN_REGULAR, EMPRESA, [("FARINHA", "11010010", "5102", "400.00")]), "application/xml")),
        ("arquivos", ("b.xml", _nfe("2" * 44, FORN_SIMPLES, outra, [("FARINHA", "11010010", "5102", "900.00")]), "application/xml")),
        # a EMPRESA também vende para a outra: é fornecedora dela, e só dela
        ("arquivos", ("c.xml", _nfe("3" * 44, EMPRESA, outra, [("PAO", "19059090", "5101", "50.00")]), "application/xml"))])

    def das(empresa=None):
        d = cliente.get("/api/reforma/fornecedores/das-notas", params={"empresa": empresa} if empresa else {}).json()
        return {f["cnpj"] for f in d["fornecedores"]}, {c["cnpj"] for c in d["compradores"]}
    assert das() == ({FORN_REGULAR, FORN_SIMPLES}, {EMPRESA, outra})
    assert das(EMPRESA)[0] == {FORN_REGULAR} and das(outra)[0] == {FORN_SIMPLES, EMPRESA}

    def feitos(empresa=None):
        d = cliente.get("/api/reforma/fornecedores", params={"empresa": empresa} if empresa else {}).json()
        return {c["cnpj"] for c in d["checkups"]}, d["outros"], d["lote"]
    # digitado com uma empresa selecionada fica nela, mesmo sem nota; o das notas aparece na empresa que comprou
    assert cliente.post("/api/reforma/fornecedores", json={"cnpj": CONTADOR, "empresa": EMPRESA}).status_code == 201
    cliente.post("/api/reforma/fornecedores/lote", json={"cnpjs": [FORN_SIMPLES], "empresa": outra})
    _rodar_fila()
    assert feitos()[0] == {CONTADOR, FORN_SIMPLES}
    assert feitos(EMPRESA)[:2] == ({CONTADOR}, 1) and feitos(outra)[:2] == ({FORN_SIMPLES}, 1)
    assert len(feitos(EMPRESA)[2]["checkups"]) == 1
    # a certidão é da conta: pedir o mesmo fornecedor em outra empresa não gasta outra
    n = len(certidao["chamadas"])
    cliente.post("/api/reforma/fornecedores", json={"cnpj": CONTADOR, "empresa": outra})
    assert len(certidao["chamadas"]) == n and CONTADOR in feitos(outra)[0]
    cliente.delete("/api/reforma/fornecedores/das-notas", params={"empresa": outra})
    assert das(outra)[0] == set() and das(EMPRESA)[0] == {FORN_REGULAR} and FORN_SIMPLES in feitos(outra)[0]
