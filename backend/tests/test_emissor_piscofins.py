"""Apuração própria do PIS/COFINS (empresa fora do Simples): CST e alíquotas na DPS, guardados e copiados ao duplicar."""
from decimal import Decimal as D

import pytest
from lxml import etree

from app.emissor.dps import PRODUCAO, RESTRITA, montar, montar_issnet, validar_xsd
from tests.test_emissor_ibscbs import _presumido, _regular
from tests.test_emissor_issnet import _dados_issnet
from tests.test_emissor_motor import CLIENTE, NS, _assinada, _emissao, sefin  # noqa: F401 (fixture)

N = NS


def _pc(raiz):
    return raiz.find(".//n:tribFed/n:piscofins", N)


@pytest.mark.parametrize("amb", [RESTRITA, PRODUCAO])
def test_cst_e_aliquotas_vao_na_dps_sem_retencao(amb):
    d = _regular(amb)
    d.retencoes.cst_piscofins, d.retencoes.aliq_pis, d.retencoes.aliq_cofins = "01", D("0.65"), D("3.00")
    raiz = _assinada(d)
    validar_xsd(raiz, amb)
    pc = _pc(raiz)
    assert [c.tag.split("}")[1] for c in pc] == ["CST", "vBCPisCofins", "pAliqPis", "pAliqCofins", "vPis", "vCofins", "tpRetPisCofins"]
    assert (pc.findtext("n:CST", namespaces=N), pc.findtext("n:vBCPisCofins", namespaces=N), pc.findtext("n:vPis", namespaces=N),
            pc.findtext("n:vCofins", namespaces=N), pc.findtext("n:tpRetPisCofins", namespaces=N)) == ("01", "1000.00", "6.50", "30.00", "0")
    assert raiz.find(".//n:tribFed/n:vRetCSLL", N) is None  # sem retenção


def test_so_o_cst_e_com_retencao():
    d = _regular(PRODUCAO)
    d.retencoes.cst_piscofins, d.retencoes.pis, d.retencoes.cofins, d.retencoes.csll = "01", D("6.5"), D("30"), D("10")
    raiz = _assinada(d)
    validar_xsd(raiz, PRODUCAO)
    pc = _pc(raiz)
    assert [c.tag.split("}")[1] for c in pc] == ["CST", "tpRetPisCofins"] and pc.findtext("n:tpRetPisCofins", namespaces=N) == "3"
    assert raiz.findtext(".//n:tribFed/n:vRetCSLL", namespaces=N) == "46.50"


def test_sem_cst_fica_como_antes():
    assert _pc(montar(_regular(PRODUCAO))) is None
    d = _regular(PRODUCAO)
    d.retencoes.irrf = D("15")
    assert _pc(montar(d)) is None and montar(d).find(".//n:tribFed/n:vRetIRRF", N) is not None


def test_issnet_leva_o_mesmo_grupo():
    d = _dados_issnet()
    d.retencoes.cst_piscofins, d.retencoes.aliq_pis, d.retencoes.aliq_cofins = "01", D("0.65"), D("3.00")
    pc = montar_issnet(d).find(".//{*}tribFed/{*}piscofins")
    assert [c.tag.split("}")[-1] for c in pc] == ["CST", "vBCPisCofins", "pAliqPis", "pAliqCofins", "vPis", "vCofins", "tpRetPisCofins"]


def test_emite_guarda_e_duplica_o_cst(cliente, sefin):
    e, s = _presumido(cliente)
    corpo = {"descricao": "Honorários contábeis", "ctribnac": "171901", "cnbs": "113022100", "cindop": "100301", "cclasstrib": "000001"}
    assert cliente.put(f"/api/emissor/servicos/{s['id']}", json=corpo).status_code == 200
    tomador = {"documento": CLIENTE, "nome": "Tomador Teste Ltda", "cep": "01310100", "cod_municipio": "3550308",
               "logradouro": "Avenida Paulista", "numero": "1000", "bairro": "Bela Vista"}
    ruim = cliente.post("/api/emissor/notas", json=_emissao(e, s, tomador=tomador, piscofins={"cst": "47"}))
    assert ruim.status_code == 422 and sefin.recebidas == []
    pc = {"cst": "01", "aliq_pis": "0.65", "aliq_cofins": "3.00"}
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, tomador=tomador, piscofins=pc))
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["piscofins"] == {"cst": "01", "aliq_pis": 0.65, "aliq_cofins": 3.0}
    enviado = etree.fromstring(sefin.recebidas[-1])
    assert _pc(enviado).findtext("n:CST", namespaces=N) == "01"

    # duplicar uma nota emitida fora do Contask lê o CST e as alíquotas do XML
    from app.api.emissor_notas import modelo_do_xml
    assert modelo_do_xml(etree.tostring(enviado))["piscofins"] == {"cst": "01", "aliq_pis": 0.65, "aliq_cofins": 3.0}


def test_simples_ignora_o_cst(cliente, sefin):
    from tests.test_emissor_motor import _pronta
    e, s = _pronta(cliente)
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, piscofins={"cst": "01", "aliq_pis": "0.65", "aliq_cofins": "3"}))
    assert r.status_code == 201, r.text
    assert r.json()["piscofins"] is None and _pc(etree.fromstring(sefin.recebidas[-1])) is None
