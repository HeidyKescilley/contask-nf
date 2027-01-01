"""NF-e de saída importadas: o XML emitido pela empresa vai para as saídas (não para as entradas), aparece na lista,
sai na exportação em prestados/NF-e e pode ser duplicado no emissor. Dados fictícios."""
import io
import zipfile

from app.core.db import nova_sessao
from app.models import NfeEntrada, NfeSaida
from tests.test_assistente import llm  # noqa: F401 (fixture)
from tests.test_busca import C3, base  # noqa: F401 (fixture)
from tests.test_exportacao import emp  # noqa: F401 (fixture)
from tests.test_entradas_captura import OUTRO, chave, proc_cancelamento, proc_nfe
from tests.test_sefaz_entradas import NS_NFE


def saida(ch: str, emit: str, dest: str = OUTRO) -> bytes:
    return (f'<nfeProc xmlns="{NS_NFE}" versao="4.00"><NFe><infNFe Id="NFe{ch}" versao="4.00"><ide>'
            f"<natOp>VENDA DE MERCADORIA</natOp><mod>55</mod><serie>1</serie><nNF>321</nNF>"
            f"<dhEmi>2026-11-10T10:00:00-03:00</dhEmi><tpNF>1</tpNF><finNFe>1</finNFe></ide>"
            f"<emit><CNPJ>{emit}</CNPJ><xNome>Empresa</xNome></emit>"
            f"<dest><CNPJ>{dest}</CNPJ><xNome>Cliente Ficticio Ltda</xNome><enderDest><xLgr>Rua A</xLgr><nro>10</nro>"
            f"<xBairro>Centro</xBairro><cMun>5208707</cMun><xMun>Goiania</xMun><UF>GO</UF><CEP>74000000</CEP>"
            f"</enderDest><indIEDest>9</indIEDest></dest>"
            f"<det nItem=\"1\"><prod><cProd>P1</cProd><cEAN>SEM GTIN</cEAN><xProd>Caneta azul</xProd><NCM>96081000</NCM>"
            f"<CFOP>6102</CFOP><uCom>UN</uCom><qCom>3.0000</qCom><vUnCom>2.5000000000</vUnCom><vProd>7.50</vProd></prod>"
            f"<imposto><ICMS><ICMSSN102><orig>0</orig><CSOSN>102</CSOSN></ICMSSN102></ICMS></imposto></det>"
            f"<total><ICMSTot><vProd>7.50</vProd><vFrete>5.00</vFrete><vNF>12.50</vNF></ICMSTot></total>"
            f"<transp><modFrete>0</modFrete><vol><qVol>1</qVol><esp>CAIXA</esp></vol></transp>"
            f"<pag><detPag><tPag>17</tPag><vPag>12.50</vPag></detPag></pag>"
            f"<infAdic><infCpl>Pedido 55</infCpl></infAdic></infNFe></NFe>"
            f"<protNFe><infProt><chNFe>{ch}</chNFe><nProt>7</nProt></infProt></protNFe></nfeProc>").encode()


def test_saida_importada_lista_exporta_e_duplica(base, cliente):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("s1.xml", saida(chave(201), C3))
        z.writestr("s2.xml", saida(chave(202), C3))
        z.writestr("c2.xml", proc_cancelamento(chave(202)))
        z.writestr("e1.xml", proc_nfe(chave(203), C3))  # entrada continua indo para as entradas
    r = cliente.post("/api/notas/importar", files=[("arquivos", ("notas.zip", buf.getvalue(), "application/zip"))])
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["nfe_saidas"], d["nfe_novas"], d["sem_empresa"]) == (2, 1, 0)
    assert d["empresas"][0]["saidas"] == 2
    with nova_sessao() as db:
        entradas = {n.chave for n in db.query(NfeEntrada).filter(NfeEntrada.empresa_id == base[C3])}
        saidas = {n.chave: n.situacao for n in db.query(NfeSaida).filter(NfeSaida.empresa_id == base[C3])}
    assert entradas == {chave(203)}
    assert saidas == {chave(201): "autorizada", chave(202): "cancelada"}

    # A mesma de novo é repetida
    d = cliente.post("/api/notas/importar", files=[("arquivos", ("s1.xml", saida(chave(201), C3), "application/xml"))]).json()
    assert d["nfe_saidas"] == 0 and d["duplicadas"] == 1

    lista = cliente.get(f"/api/empresas/{base[C3]}/saidas").json()
    assert lista["total"] == 2 and lista["totais"]["canceladas"] == 1
    assert lista["totais"]["valor_autorizado"] in (12.5, "12.50")
    nota = next(i for i in lista["itens"] if i["chave"] == chave(201))
    assert nota["destinatario_nome"] == "Cliente Ficticio Ltda" and nota["destinatario_uf"] == "GO"
    assert cliente.get(f"/api/empresas/{base[C3]}/saidas?q=Ficticio").json()["total"] == 2
    assert cliente.get(f"/api/saidas/{nota['id']}/xml").status_code == 200
    pdf = cliente.get(f"/api/saidas/{nota['id']}/danfe")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # Cópia para o emissor: destinatário, itens, frete, pagamento e informações, sem número
    c = cliente.get(f"/api/saidas/{nota['id']}/copia").json()
    assert c["operacao"] == "venda" and c["natureza"] == "VENDA DE MERCADORIA"
    assert c["destinatario"]["documento"] == OUTRO and c["destinatario"]["endereco"]["cod_municipio"] == "5208707"
    assert c["itens"][0] == {"codigo": "P1", "descricao": "Caneta azul", "ncm": "96081000", "cest": None, "ean": None,
                             "cfop": "6102", "unidade": "UN", "quantidade": 3.0, "valor_unitario": 2.5,
                             "desconto": 0.0, "origem": "0", "csosn": "102"}
    assert c["transporte"]["modalidade"] == "0" and c["transporte"]["valor_frete"] == 5.0
    assert c["pagamento"] == {"forma": "17"} and c["informacoes"] == "Pedido 55"
    assert "numero" not in c and "chave" not in c

    # Exportação de NF-e de saída: prestados/NF-e, com o cancelamento em eventos/NF-e
    from tests.test_exportacao import _exportar
    previa, x, _, zf = _exportar(cliente, base[C3], documento="nfe", tipo="prestados", status="todas")
    assert previa["nfe"] == 2 and previa["nfe_saidas"] == 2 and x["referencia"] == "Saída"
    nomes = [n for n in zf.namelist() if n.endswith(".xml")]
    assert sum(n.startswith("prestados/NF-e/") for n in nomes) == 2 and not any(n.startswith("tomados/") for n in nomes)
    assert sum(n.startswith("eventos/NF-e/") for n in nomes) == 1
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))["NF-e de saída"]
    assert ws.max_row == 3
    # Entradas continuam no pedido de entradas, sem as saídas
    previa, _, _, zf = _exportar(cliente, base[C3], documento="nfe", tipo="tomados", status="todas")
    assert previa["nfe"] == 1 and not any(n.startswith("prestados/") for n in zf.namelist())


def test_saida_isolada_entre_escritorios(base, cliente):
    cliente.post("/api/notas/importar", files=[("arquivos", ("s.xml", saida(chave(211), C3), "application/xml"))])
    with nova_sessao() as db:
        nid = db.query(NfeSaida).filter(NfeSaida.chave == chave(211)).one().id
    cliente.post("/api/auth/sair")
    assert cliente.post("/api/auth/cadastrar", json={"nome": "Outro", "email": "o3@contask.local",
                                                     "senha": "Senha-Forte-123"}).status_code == 201
    assert cliente.get(f"/api/saidas/{nid}").status_code == 404
    assert cliente.get(f"/api/saidas/{nid}/copia").status_code == 404


def test_mcp_lista_saidas_e_traz_os_dados_para_duplicar(cliente, emp, llm):
    from tests.test_assistente import _chamar, _ligar
    from tests.test_exportacao import EMP
    eid, _ = emp
    assert cliente.post("/api/notas/importar", files=[("arquivos", ("s.xml", saida(chave(221), EMP), "application/xml"))]).json()["nfe_saidas"] == 1
    _ligar(cliente)
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Agente"}).json()["token"]
    r, _ = _chamar(cliente, token, "nfe_de_saida", {"empresa": EMP})
    assert r["total"] == 1
    nid = r["itens"][0]["id"]
    d, _ = _chamar(cliente, token, "nfe_de_saida", {"empresa": EMP, "duplicar_id": nid})
    assert d["dados_para_duplicar"]["itens"][0]["descricao"] == "Caneta azul"
    assert d["nota"]["empresa_id"] == eid
