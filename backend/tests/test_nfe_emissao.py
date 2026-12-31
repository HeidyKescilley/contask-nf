"""Emissão de NF-e e NFC-e: chave, XML, CSOSN, API pública e SEFAZ simulada."""
from decimal import Decimal

import pytest
from lxml import etree

from app.nfe import chave as chaves
from app.nfe.xml_nota import DadosNota, Endereco, Item, Pessoa, assinar, montar, validar_xsd
from tests.certs import criar_pfx
from tests.test_api_publica import _chave, _h
from tests.test_emissor_cadastros import OUTRO, _empresa_propria
from tests.test_empresas import CLIENTE, SENHA, _contabilidade

NS = {"n": "http://www.portalfiscal.inf.br/nfe"}


@pytest.fixture()
def sefaz_nfe(monkeypatch):
    from app.nfe import motor, simulada
    s = simulada.SefazSimulada()

    def fabrica(amb, modelo, uf, pfx, senha):
        return simulada.cliente(amb, modelo, uf, s, pfx, senha)

    monkeypatch.setattr(motor, "fabrica_cliente", fabrica)
    return s


def _ender():
    return Endereco(logradouro="SBS Quadra 2", numero="10", bairro="Asa Sul", municipio="Brasilia",
                    cod_municipio="5300108", uf="DF", cep="70040902")


def _dados(modelo=55, csosn="102", ncm="61091000"):
    dest = Pessoa(documento=CLIENTE, nome="Cliente Teste Ltda", endereco=_ender()) if modelo == 55 else None
    return DadosNota(
        modelo=modelo, ambiente=2, serie=1, numero=1,
        emitente=Pessoa(documento=OUTRO, nome="EMPRESA PROPRIA LTDA", ie="123456789", endereco=_ender()),
        crt="1",
        itens=[Item(codigo="SKU1", descricao="Camiseta", ncm=ncm, cfop="5102", unidade="UN",
                    quantidade=Decimal("1"), valor_unitario=Decimal("50.00"), csosn=csosn)],
        destinatario=dest, cnf="12345678",
    )


def test_dv_da_chave():
    chave = chaves.montar(cuf=53, aamm="2612", cnpj=OUTRO, modelo=55, serie=1, nnf=1, tp_emis=1, cnf="12345678")
    assert len(chave) == 44 and chaves.valida(chave)
    assert not chaves.valida(chave[:-1] + ("0" if chave[-1] != "0" else "1"))


def test_xml_nfe_passa_no_xsd_e_assina():
    from app.emissor import assinatura
    nfe, chave, _ = montar(_dados())
    chave_priv, cert = assinatura.carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)
    assinar(nfe, chave_priv, cert)
    validar_xsd(nfe)
    assert nfe.find("n:infNFe", NS).get("Id") == f"NFe{chave}"
    assert nfe.find(".//n:CSOSN", NS).text == "102"
    assert nfe.find(".//n:dest/n:xNome", NS).text.startswith("NF-E EMITIDA EM AMBIENTE DE HOMOLOGACAO")
    assert assinatura.conferir(nfe, assinatura.ISSNET)


def test_xml_nfce_leva_qrcode_v3():
    from app.emissor import assinatura
    nfe, chave, _ = montar(_dados(modelo=65))
    chave_priv, cert = assinatura.carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)
    assinar(nfe, chave_priv, cert)
    qr = nfe.find("n:infNFeSupl/n:qrCode", NS).text
    assert f"p={chave}|3|2" in qr
    assert nfe.find(".//n:xProd", NS).text.startswith("NOTA FISCAL EMITIDA EM AMBIENTE DE HOMOLOGACAO")
    validar_xsd(nfe)


def _pronta_nfe(cliente):
    assert _contabilidade(cliente).status_code == 200
    e = _empresa_propria(cliente, dados_brasilapi=(
        '{"opcao_pelo_simples": true, "codigo_municipio_ibge": 5300108, "uf": "DF",'
        ' "municipio": "BRASILIA", "logradouro": "SBS Quadra 2", "numero": "10",'
        ' "bairro": "Asa Sul", "cep": "70040902"}'
    )).json()["empresa"]
    cliente.put("/api/emissor/empresas/emissao", json={"empresa_ids": [e["id"]], "emite": True})
    return e


def _cadastro(cliente, e):
    chave = _chave(cliente)
    r = cliente.put(f"/api/v1/empresas/{e['cnpj']}/nfe", headers=_h(chave), json={
        "inscricao_estadual": "123456789", "logradouro": "SBS Quadra 2", "numero": "10",
        "bairro": "Asa Sul", "cep": "70040902", "codigo_municipio": "5300108",
        "municipio": "Brasilia", "uf": "DF",
    })
    assert r.status_code == 200, r.text
    return chave


def _corpo_nfe(**extra):
    return {
        "destinatario": {
            "documento": CLIENTE, "nome": "Cliente Teste Ltda",
            "endereco": {"logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul",
                         "cep": "70040902", "codigo_municipio": "5300108", "municipio": "Brasilia", "uf": "DF"},
        },
        "itens": [{"codigo": "SKU1", "descricao": "Camiseta", "ncm": "61091000", "cfop": "5102",
                   "quantidade": 1, "valor_unitario": 50, "csosn": "102"}],
        **extra,
    }


def test_cadastro_e_emissao_nfe(cliente, sefaz_nfe):
    e = _pronta_nfe(cliente)
    chave = _cadastro(cliente, e)
    cad = cliente.get(f"/api/v1/empresas/{e['cnpj']}/nfe", headers=_h(chave)).json()
    assert cad["pronta"] is True and cad["crt"] == "1"
    r = cliente.post("/api/v1/nfe/validar", headers=_h(chave), json=_corpo_nfe(emitente_cnpj=e["cnpj"]))
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True and len(r.json()["chave"]) == 44
    r = cliente.post("/api/v1/nfe", headers=_h(chave), json=_corpo_nfe(emitente_cnpj=e["cnpj"], referencia="P-1"))
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["situacao"] == "autorizada" and n["ambiente"] == "homologacao" and n["chave"]
    xml = cliente.get(n["links"]["xml"], headers=_h(chave))
    assert xml.status_code == 200 and b"nfeProc" in xml.content
    # mesma referência devolve a mesma nota
    r2 = cliente.post("/api/v1/nfe", headers=_h(chave), json=_corpo_nfe(emitente_cnpj=e["cnpj"], referencia="P-1"))
    assert r2.status_code == 201 and r2.json()["id"] == n["id"]
    lista = cliente.get("/api/v1/nfe", headers=_h(chave)).json()
    assert lista["total"] == 1
    c = cliente.post(f"/api/v1/nfe/{n['id']}/cancelamento", headers=_h(chave),
                     json={"justificativa": "Cancelamento de teste da homologacao."})
    assert c.status_code == 200, c.text
    assert c.json()["situacao"] == "cancelada"


def test_nfce_sem_destinatario(cliente, sefaz_nfe):
    e = _pronta_nfe(cliente)
    chave = _cadastro(cliente, e)
    r = cliente.post("/api/v1/nfce", headers=_h(chave), json={
        "emitente_cnpj": e["cnpj"],
        "itens": [{"codigo": "SKU1", "descricao": "Agua", "ncm": "22011000", "cfop": "5102",
                   "quantidade": 2, "valor_unitario": 3.5, "csosn": "102"}],
        "pagamento": {"forma": "17"},
    })
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["tipo"] == "nfce" and n["qr_code"] and "|3|" in n["qr_code"]


def test_rejeicao_ncm_e_mei_csosn(cliente, sefaz_nfe):
    e = _pronta_nfe(cliente)
    chave = _cadastro(cliente, e)
    r = cliente.post("/api/v1/nfe", headers=_h(chave), json=_corpo_nfe(
        emitente_cnpj=e["cnpj"],
        itens=[{"codigo": "X", "descricao": "Item", "ncm": "00000000", "cfop": "5102",
                "quantidade": 1, "valor_unitario": 10, "csosn": "102"}]))
    assert r.status_code == 422
    assert r.json()["nota"]["situacao"] == "rejeitada"
    # MEI não usa CSOSN 101
    from app.core.db import nova_sessao
    from app.models import EmissorEmpresa
    with nova_sessao() as db:
        cfg = db.get(EmissorEmpresa, e["id"])
        cfg.op_simples = "2"
        db.commit()
    r = cliente.post("/api/v1/nfe/validar", headers=_h(chave), json=_corpo_nfe(
        emitente_cnpj=e["cnpj"],
        itens=[{"codigo": "X", "descricao": "Item", "ncm": "61091000", "cfop": "5102",
                "quantidade": 1, "valor_unitario": 10, "csosn": "101", "p_cred_sn": 2.5}]))
    assert r.status_code == 422 and "MEI" in r.json()["detail"]


def test_telas_emitem_nfe_e_nfce_pela_sessao(cliente, sefaz_nfe):
    e = _pronta_nfe(cliente)
    lista = cliente.get("/api/emissor-nfe/empresas").json()
    assert any(x["id"] == e["id"] and x["emite"] is False for x in lista)
    bloqueada = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/notas", json=_corpo_nfe())
    assert bloqueada.status_code == 422
    cad = cliente.put(f"/api/emissor-nfe/empresas/{e['id']}", json={
        "inscricao_estadual": "123456789", "logradouro": "SBS Quadra 2", "numero": "10",
        "bairro": "Asa Sul", "cep": "70040902", "codigo_municipio": "5300108",
        "municipio": "Brasilia", "uf": "DF", "emite": True,
    })
    assert cad.status_code == 200, cad.text
    assert cad.json()["pronta"] is True and cad.json()["emite"] is True
    r = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/notas/validar", json=_corpo_nfe())
    assert r.status_code == 200 and r.json()["ok"] is True
    r = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/notas", json=_corpo_nfe(referencia="TELA-1"))
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["situacao"] == "autorizada" and n["ambiente"] == "homologacao"
    assert n["links"]["xml"].startswith("/api/emissor-nfe/notas/")
    xml = cliente.get(n["links"]["xml"])
    assert xml.status_code == 200 and b"nfeProc" in xml.content
    lista_notas = cliente.get(f"/api/emissor-nfe/empresas/{e['id']}/notas").json()
    assert lista_notas["total"] == 1 and lista_notas["totais"]["autorizadas"] == 1
    canc = cliente.post(f"/api/emissor-nfe/notas/{n['id']}/cancelamento",
                        json={"justificativa": "Cancelamento de teste da tela"})
    assert canc.status_code == 200 and canc.json()["situacao"] == "cancelada"

    cliente.put("/api/emissor-nfce/empresas/emissao", json={"empresa_ids": [e["id"]], "emite": True})
    corpo = {"itens": [{"codigo": "PAO", "descricao": "Pao", "ncm": "19059090", "cfop": "5102",
                        "quantidade": 1, "valor_unitario": 5, "csosn": "102"}]}
    r = cliente.post(f"/api/emissor-nfce/empresas/{e['id']}/notas", json=corpo)
    assert r.status_code == 201, r.text
    assert r.json()["modelo"] == 65 and r.json()["qr_code"]


def test_producao_fechada(cliente, sefaz_nfe, monkeypatch):
    e = _pronta_nfe(cliente)
    chave = _chave(cliente, ambiente="producao")
    _cadastro(cliente, e)
    from app.core.db import nova_sessao
    from app.models import EmissorNfe
    with nova_sessao() as db:
        cfg = db.get(EmissorNfe, e["id"])
        cfg.producao_liberada = True
        db.commit()
    r = cliente.post("/api/v1/nfe", headers=_h(chave), json=_corpo_nfe(emitente_cnpj=e["cnpj"]))
    # sem CONTASK_NFE_PRODUCAO a nota sai em homologação
    assert r.status_code == 201, r.text
    assert r.json()["ambiente"] == "homologacao"


def test_xml_com_frete_transportadora_volumes_e_devolucao():
    from app.emissor import assinatura
    d = _dados()
    d.itens.append(Item(codigo="SKU2", descricao="Bermuda", ncm="62034200", cfop="5102", unidade="UN",
                        quantidade=Decimal("1"), valor_unitario=Decimal("30.00"), csosn="102"))
    d.transporte = {"modalidade": "1", "valor_frete": "10.00", "valor_seguro": "1.00",
                    "transportadora": {"documento": CLIENTE, "nome": "Transportes Teste", "uf": "DF",
                                       "municipio": "Brasilia", "endereco": "SIA Trecho 1"},
                    "veiculo": {"placa": "ABC1D23", "uf": "DF"},
                    "volumes": [{"quantidade": 2, "especie": "CAIXA", "peso_liquido": "3.5", "peso_bruto": "4"}]}
    nfe, chave, _ = montar(d)
    chave_priv, cert = assinatura.carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)
    assinar(nfe, chave_priv, cert)
    validar_xsd(nfe)
    fretes = [Decimal(x.text) for x in nfe.findall(".//n:prod/n:vFrete", NS)]
    assert sum(fretes) == Decimal("10.00") and len(fretes) == 2
    assert nfe.find(".//n:ICMSTot/n:vFrete", NS).text == "10.00"
    assert nfe.find(".//n:ICMSTot/n:vNF", NS).text == "91.00"  # 50 + 30 + 10 de frete + 1 de seguro
    assert nfe.find(".//n:transp/n:modFrete", NS).text == "1"
    assert nfe.find(".//n:transporta/n:xNome", NS).text == "Transportes Teste"
    assert nfe.find(".//n:veicTransp/n:placa", NS).text == "ABC1D23"
    assert nfe.find(".//n:vol/n:pesoL", NS).text == "3.500"
    assert nfe.find(".//n:detPag/n:vPag", NS).text == "91.00"
    # devolução exige a chave da nota de origem e leva o NFref
    d2 = _dados()
    d2.finalidade = 4
    with pytest.raises(Exception, match="chave"):
        montar(d2)
    d2.nfe_referenciada = chave
    nfe2, _, _ = montar(d2)
    assinar(nfe2, chave_priv, cert)
    validar_xsd(nfe2)
    assert nfe2.find(".//n:ide/n:NFref/n:refNFe", NS).text == chave


def test_destinatario_cpf_invalido_e_indicador_ie():
    from app.nfe import motor
    from app.nfe.validacao import NotaInvalida
    d = _dados()
    d.destinatario.documento = "12345678900"
    with pytest.raises(NotaInvalida, match="CPF ou CNPJ do destinatário"):
        montar(d)
    assert motor.indicador_ie({"inscricao_estadual": "0745123400191"}) == "1"
    assert motor.indicador_ie({"inscricao_estadual": "ISENTO"}) == "2"
    assert motor.indicador_ie({"inscricao_estadual": ""}) == "9"
    # sem IE: não contribuinte e consumidor final; com IE: contribuinte, a IE vai no XML
    nfe, _, _ = montar(_dados())
    assert nfe.find(".//n:dest/n:indIEDest", NS).text == "9" and nfe.find(".//n:ide/n:indFinal", NS).text == "1"
    d3 = _dados()
    d3.destinatario.ie, d3.destinatario.ind_ie = "0745123400191", "1"
    nfe3, _, _ = montar(d3)
    assert nfe3.find(".//n:dest/n:IE", NS).text == "0745123400191" and nfe3.find(".//n:ide/n:indFinal", NS).text == "0"


def test_rascunho_e_reenvio_da_rejeitada_pela_tela(cliente, sefaz_nfe):
    e = _pronta_nfe(cliente)
    cliente.put(f"/api/emissor-nfe/empresas/{e['id']}", json={
        "inscricao_estadual": "123456789", "logradouro": "SBS Quadra 2", "numero": "10",
        "bairro": "Asa Sul", "cep": "70040902", "codigo_municipio": "5300108",
        "municipio": "Brasilia", "uf": "DF", "emite": True,
    })
    corpo = _corpo_nfe(transporte={"modalidade": "0", "valor_frete": 5}, informacoes="Pedido 10")
    r = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/rascunhos", json=corpo)
    assert r.status_code == 201, r.text
    rasc = r.json()
    assert rasc["situacao"] == "rascunho" and rasc["numero"] == 0 and rasc["valor"] == 55
    assert rasc["transporte"]["valor_frete"] == "5" or float(rasc["transporte"]["valor_frete"]) == 5
    assert rasc["informacoes"] == "Pedido 10"
    # edita: NCM errado, salva e envia -> rejeitada com número
    corpo["itens"][0]["ncm"] = "00000000"
    assert cliente.put(f"/api/emissor-nfe/notas/{rasc['id']}", json=corpo).status_code == 200
    r = cliente.post(f"/api/emissor-nfe/notas/{rasc['id']}/emitir")
    assert r.status_code == 422, r.text
    numero = cliente.get(f"/api/emissor-nfe/notas/{rasc['id']}").json()["numero"]
    assert numero >= 1
    # corrige a rejeitada e reenvia: mesmo número, autorizada
    corpo["itens"][0]["ncm"] = "61091000"
    assert cliente.put(f"/api/emissor-nfe/notas/{rasc['id']}", json=corpo).status_code == 200
    r = cliente.post(f"/api/emissor-nfe/notas/{rasc['id']}/emitir")
    assert r.status_code == 201, r.text
    assert r.json()["situacao"] == "autorizada" and r.json()["numero"] == numero
    # autorizada não se edita nem se apaga
    assert cliente.put(f"/api/emissor-nfe/notas/{rasc['id']}", json=corpo).status_code == 409
    assert cliente.delete(f"/api/emissor-nfe/notas/{rasc['id']}").status_code == 409
    outro = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/rascunhos", json=corpo).json()
    assert cliente.delete(f"/api/emissor-nfe/notas/{outro['id']}").status_code == 200
    ncm = cliente.get("/api/emissor-nfe/ncm?q=camiseta").json()
    assert isinstance(ncm, list)
