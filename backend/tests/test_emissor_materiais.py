"""Materiais da obra fora da base do ISS (itens 7.02 e 7.05, LC 116, art. 7º, § 2º, I): vDedRed na NT 004 e no
ISSNet do DF, vAjusteBC na NT 009, tipo 2 - Materiais."""
from decimal import Decimal

import pytest
from lxml import etree

from app.emissor import assinatura
from app.emissor import especiais as esp
from app.emissor.dps import NT004, NT009, RESTRITA, DpsInvalida, montar, montar_issnet, validar, validar_xsd, validar_xsd_issnet
from app.emissor.issnet import mensagens as issnet_msg
from tests.certs import criar_pfx
from tests.test_emissor_cadastros import OUTRO
from tests.test_emissor_issnet import _dados_issnet
from tests.test_emissor_motor import NS, _dados, _emissao, _pronta, sefin  # noqa: F401
from tests.test_empresas import SENHA

END = {"cep": "70040-010", "cod_municipio": "5300108", "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul"}
CHAVE_NFE = "53261212345678000199550010000012341000012345"
DOCS = [
    {"tipo": "nfe", "chave": CHAVE_NFE, "data": "2026-12-01", "valor_total": "800,00", "valor_usado": "300.00",
     "fornecedor_documento": "12.345.678/0001-99", "fornecedor_nome": "Casa do Construtor"},
    {"tipo": "outro", "numero": "R-15", "descricao": "Recibo de areia", "data": "2026-12-02", "valor_usado": "50"},
]


def _com(d, ctribnac="070201", **grupos):
    d.ctribnac = ctribnac
    norm = esp.normalizar({"obra": {"endereco": END}, **grupos}, d.ctribnac, d.cindop) or {}
    d.obra, d.materiais = norm.get("obra"), norm.get("materiais")
    return d


def _assinar(raiz, modo=None):
    chave, cert = assinatura.carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)
    if modo:
        assinatura.assinar(raiz, raiz[0], chave, cert, modo)
    else:
        assinatura.assinar(raiz, raiz[0], chave, cert)
    return raiz


def _filhos(el):
    return [c.tag.split("}")[1] for c in el]


def test_so_os_itens_702_e_705_aceitam_materiais():
    assert all(esp.aceita_materiais(c) for c in ("070201", "070202", "070501", "070502"))
    assert not esp.aceita_materiais("070401") and not esp.aceita_materiais("171901")
    assert esp.normalizar({"materiais": {"valor": "100"}}, "171901", None) is None


def test_normalizar_valor_e_documentos():
    n = esp.normalizar({"materiais": {"valor": "1.234,5".replace(".", "")}}, "070201", None)
    assert n["materiais"] == {"valor": "1234.50", "documentos": []}
    n = esp.normalizar({"materiais": {"valor": "999", "documentos": DOCS}}, "070501", None)
    m = n["materiais"]
    assert m["valor"] == "350.00"  # a soma do usado, não o valor digitado
    assert m["documentos"][0]["fornecedor_documento"] == "12345678000199"
    assert m["documentos"][0]["valor_total"] == "800.00"
    assert m["documentos"][1]["valor_total"] == "50.00"  # sem o total, vale o usado
    for doc, msg in (({**DOCS[0], "chave": "123"}, "44 dígitos"),
                     ({**DOCS[0], "valor_usado": "900"}, "não pode passar"),
                     ({**DOCS[1], "descricao": ""}, "número e a descrição"),
                     ({**DOCS[0], "data": ""}, "data de emissão"),
                     ({**DOCS[0], "tipo": "boleto"}, "escolha o tipo")):
        with pytest.raises(ValueError, match=msg):
            esp.normalizar({"materiais": {"documentos": [doc]}}, "070201", None)
    assert esp.normalizar({"materiais": {"valor": "0"}}, "070201", None) is None


@pytest.mark.parametrize("leiaute", [NT004, NT009])
def test_valor_total_nos_dois_leiautes(app_teste, leiaute):
    d = _com(_dados(), materiais={"valor": "400"})
    raiz = _assinar(montar(d, leiaute))
    validar_xsd(raiz, RESTRITA, leiaute=leiaute)
    v = raiz[0].find("n:valores", NS)
    assert _filhos(v)[:2] == ["vServPrest", "vDedRed" if leiaute == NT004 else "vAjusteBC"]
    caminho = "n:vDedRed/n:vDR" if leiaute == NT004 else "n:vAjusteBC/n:vAjusteBCISSQN"
    assert v.find(caminho, NS).text == "400.00"


@pytest.mark.parametrize("leiaute", [NT004, NT009])
def test_documentos_nos_dois_leiautes(app_teste, leiaute):
    d = _com(_dados(), materiais={"documentos": DOCS})
    raiz = _assinar(montar(d, leiaute))
    validar_xsd(raiz, RESTRITA, leiaute=leiaute)
    v = raiz[0].find("n:valores", NS)
    if leiaute == NT004:
        docs = v.findall("n:vDedRed/n:documentos/n:docDedRed", NS)
        assert [x.find("n:tpDedRed", NS).text for x in docs] == ["2", "2"]
        assert docs[0].find("n:chNFe", NS).text == CHAVE_NFE
        assert docs[0].find("n:vDeducaoReducao", NS).text == "300.00"
        assert docs[0].find("n:fornec/n:CNPJ", NS).text == "12345678000199"
        assert docs[1].find("n:nDoc", NS).text == "R-15 - Recibo de areia"
    else:
        docs = v.findall("n:vAjusteBC/n:documentos/n:docAjusteBC", NS)
        assert [x.find("n:tpAjusteBC", NS).text for x in docs] == ["2", "2"]
        assert docs[0].find("n:dFeNacional/n:tipoChaveDFe", NS).text == "2"
        assert docs[0].find("n:vAjusteAplic", NS).text == "300.00"
        assert docs[1].find("n:docOutro/n:xDoc", NS).text == "Recibo de areia"


def test_materiais_no_issnet(app_teste):
    for grupo in ({"valor": "400"}, {"documentos": DOCS}):
        d = _com(_dados_issnet(), materiais=grupo)
        raiz = _assinar(montar_issnet(d), assinatura.ISSNET)
        validar_xsd_issnet(etree.fromstring(issnet_msg.gerar_nfse(raiz).encode("utf-8")))
        assert raiz[0].find("n:valores/n:vDedRed", NS) is not None


def test_regras_antes_de_enviar(app_teste):
    d = _com(_dados(), materiais={"valor": "400"})
    d.valor = Decimal("400")
    with pytest.raises(DpsInvalida, match="menor que o valor do serviço"):
        validar(d)
    d = _com(_dados(), materiais={"valor": "100"})
    d.prestador.op_simples = "2"
    with pytest.raises(DpsInvalida, match="MEI"):
        validar(d)


def test_emissao_com_materiais_pela_api(cliente, sefin):
    e, _ = _pronta(cliente)
    s = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos",
                     json={"descricao": "Reforma", "ctribnac": "070201", "cnbs": "101011100"}).json()
    obra = {"endereco": {**END, "cod_municipio": None}}
    corpo = _emissao(e, s, obra=obra, materiais={"documentos": [{**DOCS[0], "valor_total": "800.00"}]})
    r = cliente.post("/api/emissor/notas/validar", json=corpo)
    assert r.status_code == 200, r.text
    itens = {i["id"]: i for i in r.json()["itens"]}
    assert "R$ 300,00" in itens["materiais"]["detalhe"], r.json()
    r = cliente.post("/api/emissor/notas", json=corpo)
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["materiais"]["valor"] == "300.00" and n["valor_servico"] == 1000.0
    inf = etree.fromstring(sefin.recebidas[-1])[0]
    assert inf.find(".//n:docAjusteBC/n:vAjusteAplic", NS) is not None or inf.find(".//n:docDedRed", NS) is not None


def test_planilha_de_lote_le_o_valor_dos_materiais():
    from app.emissor import lote
    assert "materiais" in lote.GRUPOS_COLUNAS
    g = lote._grupos_da_linha({"materiais_valor": "1.250,00"}, ["obra", "materiais"])
    assert g["materiais"] == {"valor": "1250.00", "documentos": []}
    assert "materiais" not in lote._grupos_da_linha({"materiais_valor": "100"}, ["obra"])


def test_e0441_aprendido_barra_antes_de_enviar(cliente, sefin):
    from sqlalchemy import select

    from app.core.db import nova_sessao
    from app.emissor.catalogo_erros import ajuda
    from app.models import EmissorEmpresa, FalhaEmissao, NotaEmitida
    assert ajuda("E0441")["previne"] is True
    e, _ = _pronta(cliente)
    s = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos",
                     json={"descricao": "Reforma", "ctribnac": "070501", "cnbs": "101011100"}).json()
    corpo = _emissao(e, s, obra={"endereco": {**END, "cod_municipio": None}}, materiais={"valor": "300.00"})
    with nova_sessao() as db:
        cfg = db.scalar(select(EmissorEmpresa).where(EmissorEmpresa.empresa_id == e["id"]))
        cfg.op_simples = "3"
        db.commit()
    r = cliente.post("/api/emissor/notas", json=corpo)  # sem recusa conhecida: vai
    assert r.status_code == 201, r.text
    with nova_sessao() as db:  # a Sefin recusou uma nota do mesmo município e código com E0441
        n = db.get(NotaEmitida, r.json()["id"])
        db.add(FalhaEmissao(escritorio_id=n.escritorio_id, empresa_id=n.empresa_id, nota_id=n.id, codigo="E0441",
                            canal="nacional", ambiente=n.ambiente, origem="tela"))
        db.commit()
    enviadas = len(sefin.recebidas)
    r = cliente.post("/api/emissor/notas", json=corpo)
    assert r.status_code == 422 and "E0441" in r.text, r.text
    assert len(sefin.recebidas) == enviadas  # nada foi à Sefin
    v = cliente.post("/api/emissor/notas/validar", json=corpo).json()
    assert any(i["situacao"] == "erro" and "E0441" in i["detalhe"] for i in v["itens"]), v
    sem = {k: v for k, v in corpo.items() if k != "materiais"}
    assert cliente.post("/api/emissor/notas", json=sem).status_code == 201  # sem os materiais, sai
    s2 = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos",  # outro código do mesmo município: não é barrado
                      json={"descricao": "Obra", "ctribnac": "070201", "cnbs": "101011100"}).json()
    r = cliente.post("/api/emissor/notas", json={**corpo, "servico_id": s2["id"]})
    assert r.status_code == 201, r.text
