"""Precificação para a reforma: testes de aceitação da especificação (Genforce, planilha enviada aos clientes),
decisões da CONTELB, vendas enviadas por XML, ligação com a compra, cálculo salvo e isolamento. Dados fictícios."""
from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from app.core.config import config
from app.core.db import nova_sessao
from app.models import Empresa, NfeEntrada
from app.reforma import precificacao as m
from tests.certs import dv_cnpj

EMPRESA = dv_cnpj("223334440001")
FORNECEDOR = dv_cnpj("887776660001")
NS = "http://www.portalfiscal.inf.br/nfe"
Z = D(0)


def venda(**k):
    return m.Venda(**{**dict(preco=D("387.30"), aliquota=D("0.04"), tipo="mercadoria", sem_pis_cofins=False, cclasstrib="000001"), **k})


def compra(**k):
    return m.Compra(**{**dict(preco=D("259.78"), frete=Z, ipi=Z, st=Z, icms=D("259.78") * D("0.04"), tipo="mercadoria",
                              simples=False, credito_simples=Z, cclasstrib="000001"), **k})


LP = m.Opcoes("presumido", True, D("0.0365"))
LR = m.Opcoes("real", True, D("0.0365"))


def test_genforce_fornecedor_mantem_e_baixa():
    r = m.calcular(venda(), compra(), LP)
    assert r["custo_hoje"] == D("249.39")
    assert {k: r["mantem"][k] for k in ("custo_2027", "ps", "cbs", "ibs", "nota")} == \
        {"custo_2027": D("249.39"), "ps": D("372.82"), "cbs": D("37.22"), "ibs": D("0.36"), "nota": D("410.40")}
    assert {k: r["baixa"][k] for k in ("custo_2027", "economia", "ps", "cbs", "ibs", "nota")} == \
        {"custo_2027": D("240.29"), "economia": D("9.10"), "ps": D("363.11"), "cbs": D("36.25"), "ibs": D("0.35"), "nota": D("399.71")}


def test_variacao_separa_pis_cofins_do_credito_e_diz_a_base_do_icms():
    """A tela dizia que o preço "cai com o crédito", mas quase tudo é o PIS e a Cofins saindo do preço."""
    r = m.calcular(venda(), compra(), LP)
    for c in (r["mantem"], r["baixa"]):
        assert abs(c["variacao_pis_cofins"] + c["variacao_compra"] - c["variacao_credito"]) < D("0.000001")
    assert r["mantem"]["variacao_pis_cofins"] < 0 and r["mantem"]["variacao_compra"] == 0  # fornecedor mantém: só PIS e Cofins
    assert r["baixa"]["variacao_compra"] < 0  # o fornecedor baixa: entra o crédito
    sem = m.calcular(venda(sem_pis_cofins=True), compra(), LP)
    assert sem["mantem"]["variacao_pis_cofins"] == 0
    margem = m.calcular(venda(preco=Z), compra(), LP, m.Margem(D("0.2"), "custo", D("0.05")))
    assert abs(margem["mantem"]["variacao_pis_cofins"] + margem["mantem"]["variacao_compra"]
               - margem["mantem"]["variacao_credito"]) < D("0.000001")
    assert "sem a CBS e o IBS na base" in r["nota_base"] and "art. 12" in r["nota_base"]
    assert "ISS" in m.calcular(venda(tipo="servico"), None, LP)["nota_base"]


def test_fornecedor_do_simples_sem_percentual_na_nota():
    r = m.calcular(venda(), compra(simples=True), LP)
    assert r["mantem"]["custo_2027"] == D("249.39") and r["mantem"]["nota"] == D("410.40") and r["baixa"] is None


@pytest.mark.parametrize("v,o,nota", [
    (venda(preco=D("156.08"), aliquota=Z), LP, D("166.03")),
    (venda(preco=D("145.62"), aliquota=D("0.05"), tipo="servico"), LP, D("153.46")),
    (venda(preco=D("164.61"), aliquota=Z), LR, D("165.07")),
    (venda(preco=D("141.34"), aliquota=D("0.05"), tipo="servico"), LR, D("140.30")),
    (venda(preco=D("139.53"), aliquota=D("0.02"), tipo="servico", cclasstrib="200029"), LP, D("139.40")),
])
def test_planilha_enviada_aos_clientes(v, o, nota):
    assert abs(m.calcular(v, None, o, exigir_custo=False)["mantem"]["nota"] - nota) <= D("0.0101")


def test_monofasico_nao_desconta_pis_cofins():
    r = m.calcular(venda(sem_pis_cofins=True), compra(), LP)
    assert (r["mantem"]["ps"], r["mantem"]["nota"]) == (D("387.30"), D("426.34"))


def test_o_lucro_em_reais_fica_igual():
    for o in (LP, LR):
        for mono in (False, True):
            v = venda(aliquota=D("0.2"), sem_pis_cofins=mono)
            r = m.calcular(v, compra(icms=D(40), ipi=D(12), st=D(5), frete=D(3)), o)
            hoje = v.preco * (1 - v.aliquota - r["pis"] - r["irc"]) - r["custo_hoje"]
            for x in (r["mantem"], r["baixa"]):
                assert abs(x["ps"] * (1 - v.aliquota - r["irc"]) - x["custo_2027"] - hoje) < D("0.02")


def test_classificacao_oficial_e_regra_especial():
    assert m.reducao("000001") == (Z, Z)
    assert m.reducao("200025") == (D(1), D("0.6"))
    for cod in ("410001", "550001", "999999"):
        assert m.reducao(cod) is None
    with pytest.raises(m.Recusa) as e:
        m.calcular(venda(cclasstrib="410001"), None, LP)
    assert e.value.motivo == "regra_especial"


def test_lucro_real_exige_custo_e_simples_nao_calcula():
    with pytest.raises(m.Recusa) as e:
        m.calcular(venda(), None, LR)
    assert e.value.motivo == "sem_custo"
    with pytest.raises(m.Recusa):
        m.calcular(venda(), compra(), m.Opcoes("simples", True, Z))


def test_ipi_e_custo_maior_e_centavos():
    r = m.calcular(venda(), compra(ipi=D(10)), LP)
    assert r["custo_hoje"] == D("259.39") and r["mantem"]["economia"] == D("10.00")
    with pytest.raises(m.Recusa) as e:
        m.calcular(venda(preco=D(10)), compra(), LP)
    assert e.value.motivo == "custo_maior"
    assert m.calcular(venda(preco=D("0.04")), None, LP)["mantem"]["ps"] == D("0.0385")


def test_produto_novo_pela_margem_sobre_o_custo_da_o_mesmo_que_manter_o_lucro():
    r = m.calcular(venda(preco=Z), compra(), LP, m.Margem(D("0.3"), "custo", Z))
    igual = m.calcular(venda(preco=r["preco_hoje"]), compra(), LP)
    assert abs(igual["mantem"]["nota"] - r["mantem"]["nota"]) < D("0.0201")
    with pytest.raises(m.Recusa):
        m.calcular(venda(preco=Z), compra(), LP, m.Margem(D("0.95"), "preco", Z))


# ---------------------------------------------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------------------------------------------

def _nfe(ch: str, emit: str, dest: str, tp: str, desc: str, ean: str, preco: str, icms: str, crt: str = "3") -> bytes:
    return (f'<nfeProc xmlns="{NS}"><NFe><infNFe Id="NFe{ch}" versao="4.00"><ide><mod>55</mod><nNF>8943</nNF>'
            f"<dhEmi>2026-12-10T10:00:00-03:00</dhEmi><tpNF>{tp}</tpNF><finNFe>1</finNFe></ide>"
            f"<emit><CNPJ>{emit}</CNPJ><xNome>Emitente</xNome><enderEmit><UF>DF</UF></enderEmit><CRT>{crt}</CRT></emit>"
            f"<dest><CNPJ>{dest}</CNPJ><xNome>Cliente</xNome><enderDest><UF>DF</UF></enderDest></dest>"
            f'<det nItem="1"><prod><cProd>A1</cProd><cEAN>{ean}</cEAN><xProd>{desc}</xProd><NCM>84719012</NCM><CFOP>5102</CFOP>'
            f"<uCom>UN</uCom><qCom>2</qCom><vProd>{preco}</vProd></prod><imposto><ICMS><ICMS00><orig>0</orig><CST>00</CST>"
            f"<vICMS>{icms}</vICMS></ICMS00></ICMS><PIS><PISAliq><CST>01</CST></PISAliq></PIS></imposto></det>"
            f"</infNFe></NFe></nfeProc>").encode()


def _empresa(cliente) -> int:
    esc = cliente.get("/api/auth/eu").json()["escritorio"]["id"]
    pasta = config().dados_dir / "entradas"
    pasta.mkdir(parents=True, exist_ok=True)
    ch = "5" * 44
    (pasta / "compra.xml").write_bytes(_nfe(ch, FORNECEDOR, EMPRESA, "1", "Bomba hidraulica", "7891234567895", "519.56", "20.78"))
    with nova_sessao() as db:
        e = Empresa(escritorio_id=esc, cnpj=EMPRESA, razao_social="Genforce", uf="DF", dados_brasilapi={"cnae_fiscal": 4744001})
        db.add(e)
        db.flush()
        db.add(NfeEntrada(empresa_id=e.id, chave=ch, completa=True, numero="19269", situacao="autorizada", modelo="55",
                          emitente_nome="Fornecedor", data_emissao=datetime.now(timezone.utc), xml_path="entradas/compra.xml"))
        db.commit()
        return e.id


def test_fluxo_completo_pela_api(cliente):
    emp = _empresa(cliente)
    cfg = cliente.get(f"/api/empresas/{emp}/precificacao/config").json()
    assert cfg["atividade"] == "comercio" and cfg["regime"] is None and cfg["parametros"]["inicio"] == "2027-03-01"
    r = cliente.post(f"/api/empresas/{emp}/precificacao/calcular", json={"produto": "X", "venda": {"preco": "387.30", "aliquota": "4"}})
    assert r.status_code == 422 and "regime" in r.json()["detail"]
    cliente.put(f"/api/empresas/{emp}/precificacao/config", json={"regime": "presumido", "atividade": "comercio"})

    # venda enviada por XML: só o item fica guardado; nota de outra empresa é ignorada
    venda_xml = _nfe("6" * 44, EMPRESA, FORNECEDOR, "1", "Bomba hidraulica", "7891234567895", "774.60", "30.98")
    outra = _nfe("7" * 44, FORNECEDOR, EMPRESA, "1", "Outra", "", "10.00", "0")
    r = cliente.post(f"/api/empresas/{emp}/precificacao/vendas",
                     files=[("arquivos", ("v.xml", venda_xml, "text/xml")), ("arquivos", ("o.xml", outra, "text/xml"))])
    assert r.json() == {"arquivos_xml": 2, "itens_novos": 1, "ignorados": 0, "outras_notas": 1}
    prod = cliente.get(f"/api/empresas/{emp}/precificacao/vendas").json()["produtos"][0]
    assert prod["preco"] == 387.3 and round(prod["aliquota"], 2) == 4.0

    # a compra liga pelo código de barras, com a mesma unidade
    lig = cliente.get(f"/api/empresas/{emp}/precificacao/compras?venda={prod['id']}").json()["ligada"]
    assert lig["por"] == "ean" and lig["fator"] == 1.0 and round(lig["compra"]["preco"], 2) == 259.78

    c = lig["compra"]
    r = cliente.post(f"/api/empresas/{emp}/precificacao/calcular", json={
        "produto": prod["descricao"], "salvar": True,
        "venda": {"preco": str(prod["preco"]), "aliquota": str(prod["aliquota"])},
        "compra": {"preco": str(c["preco"]), "icms": str(c["icms"])},
        "origem": {"venda": prod["chave"], "compra": c["nota_id"]}})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["mantem"]["nota"] == 410.4 and res["baixa"]["nota"] == 399.71 and res["id"]
    hist = cliente.get(f"/api/empresas/{emp}/precificacao/historico").json()["calculos"]
    assert hist[0]["preco_2027"] == 410.4 and hist[0]["usuario"]
    salvo = cliente.get(f"/api/precificacao/calculos/{res['id']}").json()
    assert salvo["entrada"]["config"]["regime"] == "presumido" and salvo["resultado"]["mantem"]["nota"] == 410.4


def test_simples_nao_calcula_e_outro_escritorio_nao_ve(cliente, app_teste):
    emp = _empresa(cliente)
    cliente.put(f"/api/empresas/{emp}/precificacao/config", json={"regime": "simples"})
    r = cliente.post(f"/api/empresas/{emp}/precificacao/calcular", json={"produto": "X", "venda": {"preco": "10", "aliquota": "0"}})
    assert r.status_code == 422 and "Simples" in r.json()["detail"]
    from fastapi.testclient import TestClient
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as outro:
        assert outro.post("/api/auth/cadastrar", json={"nome": "Outro", "email": "outro2@contask.local",
                                                        "senha": "Senha-Forte-123"}).status_code == 201
        assert outro.get(f"/api/empresas/{emp}/precificacao/config").status_code == 404
        assert outro.get(f"/api/empresas/{emp}/precificacao/compras").status_code == 404
