"""Tributação do ISSQN na DPS (tribISSQN): automática pelo código e editável na nota (E0532, E0540, E0592, E0580)."""
import pytest
from lxml import etree

from app.emissor.dps import NT004, NT009, RESTRITA, DpsInvalida, montar, validar, validar_xsd
from tests.test_emissor_motor import NS, _assinada, _dados, _emissao, _pronta, sefin  # noqa: F401


def _tm(raiz):
    return raiz[0].find("n:valores/n:trib/n:tribMun", NS)


def test_servico_99_sai_como_nao_incidencia(app_teste):
    d = _dados()
    d.ctribnac = "990101"
    raiz = _assinada(d)
    validar_xsd(raiz, RESTRITA)
    assert _tm(raiz).find("n:tribISSQN", NS).text == "4"
    d.trib_issqn = "1"
    with pytest.raises(DpsInvalida, match="E0532"):
        validar(d)


@pytest.mark.parametrize("leiaute", [NT004, NT009])
def test_nao_incidencia_escolhida_na_nota(app_teste, leiaute):
    d = _dados()
    d.trib_issqn = "4"
    d.prestador.reg_esp_trib = "6"  # sociedade de profissionais: vai 0 fora da operação tributável (E0172)
    raiz = montar(d, leiaute)
    tm = _tm(raiz)
    assert tm.find("n:tribISSQN", NS).text == "4" and tm.find("n:pAliq", NS) is None
    assert tm.find("n:tpRetISSQN", NS).text == "1"
    assert raiz[0].find("n:prest/n:regTrib/n:regEspTrib", NS).text == "0"
    d.retencoes.iss = True
    with pytest.raises(DpsInvalida, match="E0580"):
        validar(d)


def test_imunidade_exige_o_tipo(app_teste):
    d = _dados()
    d.trib_issqn = "2"
    with pytest.raises(DpsInvalida, match="E0592"):
        validar(d)
    d.tp_imunidade = "3"
    raiz = _assinada(d)
    validar_xsd(raiz, RESTRITA)
    tm = _tm(raiz)
    assert [c.tag.split("}")[1] for c in tm][:2] == ["tribISSQN", "tpImunidade"]
    assert tm.find("n:tpImunidade", NS).text == "3"
    d.trib_issqn = "1"
    with pytest.raises(DpsInvalida, match="E0592"):
        validar(d)
    d.trib_issqn = "3"
    with pytest.raises(DpsInvalida, match="exterior"):
        d.tp_imunidade = None
        validar(d)


def test_tributacao_pela_api_e_no_reenvio(cliente, sefin):
    e, s = _pronta(cliente)
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s))
    assert r.status_code == 201 and r.json()["tributacao_iss"] == "1" and r.json()["tipo_imunidade"] is None
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, tributacao_iss="4"))
    assert r.status_code == 201, r.text
    assert r.json()["tributacao_iss"] == "4"
    assert _tm(etree.fromstring(sefin.recebidas[-1])).find("n:tribISSQN", NS).text == "4"
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, tributacao_iss="2"))
    assert r.status_code == 422 and "imunidade" in r.text
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, tributacao_iss="5"))
    assert r.status_code == 422
