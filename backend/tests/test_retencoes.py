"""Retenções lidas do XML (os dois leiautes de tpRetPisCofins) e preenchimento das notas antigas."""
from decimal import Decimal as D

from tests.adn_simulado import chave_fake, nfse_xml
from app.fiscal.parser import parse_nfse


def _trib(iss_ret="1", tp=None, pis=None, cof=None, csll=None, irrf=None, cp=None):
    pc = ""
    if tp is not None:
        pc = "<piscofins><CST>01</CST>" + (f"<vPis>{pis}</vPis>" if pis else "") + (f"<vCofins>{cof}</vCofins>" if cof else "") \
            + f"<tpRetPisCofins>{tp}</tpRetPisCofins></piscofins>"
    fed = pc + (f"<vRetCP>{cp}</vRetCP>" if cp else "") + (f"<vRetIRRF>{irrf}</vRetIRRF>" if irrf else "") \
        + (f"<vRetCSLL>{csll}</vRetCSLL>" if csll else "")
    return f"<trib><tribMun><tribISSQN>1</tribISSQN><tpRetISSQN>{iss_ret}</tpRetISSQN></tribMun><tribFed>{fed}</tribFed></trib>"


def _ret(**kw):
    xml = nfse_xml(chave_fake(1), prest="11444777000161", toma="11222333000181", valor="1000.00",
                   iss=kw.pop("iss", "20.00"), trib=_trib(**kw))
    return {k: v for k, v in parse_nfse(xml).retencoes.items()}


def test_nt004_tudo_retido_reparte_pela_soma():
    r = _ret(iss_ret="2", tp="3", pis="6.50", cof="30.00", csll="46.50", irrf="15.00")
    assert (r["ret_pis"], r["ret_cofins"], r["ret_csll"]) == (D("6.50"), D("30.00"), D("10.00"))
    assert r["ret_irrf"] == D("15.00") and r["ret_iss"] == D("20.00")


def test_nt004_emissor_que_poe_so_a_csll():
    r = _ret(tp="3", pis="6.50", cof="30.00", csll="10.00")
    assert (r["ret_pis"], r["ret_cofins"], r["ret_csll"]) == (D("6.50"), D("30.00"), D("10.00"))


def test_nt004_so_a_soma_usa_aliquotas_padrao():
    r = _ret(tp="3", csll="46.50")
    assert (r["ret_pis"], r["ret_cofins"], r["ret_csll"]) == (D("6.50"), D("30.00"), D("10.00"))
    assert r["ret_iss"] == 0  # ISS não retido


def test_nt004_csll_sozinha_e_nada_retido():
    r = _ret(tp="8", pis="6.50", cof="30.00", csll="10.00")
    assert (r["ret_pis"], r["ret_cofins"], r["ret_csll"]) == (0, 0, D("10.00"))
    r = _ret(tp="0", pis="6.50", cof="30.00")
    assert (r["ret_pis"], r["ret_cofins"], r["ret_csll"]) == (0, 0, 0)


def test_leiaute_100():
    r = _ret(tp="1", pis="6.50", cof="30.00", csll="10.00")
    assert (r["ret_pis"], r["ret_cofins"], r["ret_csll"]) == (D("6.50"), D("30.00"), D("10.00"))
    r = _ret(tp="2", pis="6.50", cof="30.00", csll="10.00")  # PIS/COFINS não retidos: vPis/vCofins são só apuração
    assert (r["ret_pis"], r["ret_cofins"], r["ret_csll"]) == (0, 0, D("10.00"))


def test_iss_pelo_intermediario_e_sem_tributacao():
    assert _ret(iss_ret="3")["ret_iss"] == D("20.00")
    xml = nfse_xml(chave_fake(2), prest="11444777000161", toma=None)
    assert set(parse_nfse(xml).retencoes.values()) == {0}


def test_preenche_notas_antigas_e_lista(cliente, tmp_path):
    from app.core.config import config
    from app.core.db import nova_sessao
    from app.fiscal import retencoes_antigas
    from app.models import Empresa, Nota

    base = config().dados_dir
    xml = nfse_xml(chave_fake(3), prest="11444777000161", toma="11222333000181", valor="1000.00", iss="20.00",
                   trib=_trib(iss_ret="2", tp="3", pis="6.50", cof="30.00", csll="46.50", irrf="15.00"))
    (base / "x").mkdir(parents=True, exist_ok=True)
    (base / "x" / "n.xml").write_bytes(xml)
    with nova_sessao() as db:
        e = Empresa(escritorio_id=1, cnpj="11444777000161", razao_social="PRESTADOR FICTICIO LTDA")
        db.add(e)
        db.flush()
        db.add_all([Nota(empresa_id=e.id, chave=chave_fake(3), papel="prestada", status="autorizada", valor_servico=D("1000"), xml_path="x/n.xml"),
                    Nota(empresa_id=e.id, chave=chave_fake(4), papel="prestada", valor_servico=D("1"), xml_path="x/nao-existe.xml")])
        db.commit()
        eid = e.id
    assert retencoes_antigas.preencher(nova_sessao) == 1
    assert retencoes_antigas.preencher(nova_sessao) == 0  # a sem XML fica nula e não trava
    r = cliente.get(f"/api/empresas/{eid}/notas", params={"papel": "prestada"})
    assert r.status_code == 200, r.text
    n = next(x for x in r.json()["itens"] if x["chave"] == chave_fake(3))
    assert float(n["ret_csll"]) == 10.0 and float(n["ret_iss"]) == 20.0 and float(n["ret_irrf"]) == 15.0
    tot = r.json()["totais"]
    assert float(tot["ret_pis"]) == 6.5 and float(tot["ret_cofins"]) == 30.0 and float(tot["ret_iss"]) == 20.0
