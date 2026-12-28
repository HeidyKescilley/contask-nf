"""Notas de entrada (NF-e): cliente da Distribuição DF-e, ciência assinada e leitura dos XMLs. Dados fictícios."""
import base64
import gzip
from decimal import Decimal

import httpx
import pytest
from lxml import etree

from app.emissor import assinatura
from app.sefaz import nfe
from app.sefaz.distribuicao import (
    ClienteSefaz, ConsumoIndevido, ErroSefaz, NS_NFE, URLS_DIST, URLS_EVENTO,
)
from tests.certs import criar_pfx, dv_cnpj

CNPJ = dv_cnpj("112223330001")
FORNECEDOR = dv_cnpj("998887770001")
CHAVE = "53261211222333000181550010000012341000012345"
SENHA = "S3nh@-Teste!"

RES_NFE = f"""<resNFe xmlns="{NS_NFE}" versao="1.01"><chNFe>{CHAVE}</chNFe><CNPJ>{FORNECEDOR}</CNPJ>
<xNome>Fornecedor Exemplo Ltda</xNome><IE>0712345600123</IE><dhEmi>2026-12-01T10:00:00-03:00</dhEmi><tpNF>1</tpNF>
<vNF>1234.56</vNF><digVal>abc=</digVal><dhRecbto>2026-12-01T10:00:05-03:00</dhRecbto><nProt>353260000000001</nProt>
<cSitNFe>1</cSitNFe></resNFe>"""

PROC_NFE = f"""<nfeProc xmlns="{NS_NFE}" versao="4.00"><NFe><infNFe Id="NFe{CHAVE}" versao="4.00">
<ide><mod>55</mod><serie>1</serie><nNF>1234</nNF><natOp>Venda de mercadoria</natOp><dhEmi>2026-12-01T10:00:00-03:00</dhEmi><tpNF>1</tpNF></ide>
<emit><CNPJ>{FORNECEDOR}</CNPJ><xNome>Fornecedor Exemplo Ltda</xNome><enderEmit><UF>SP</UF></enderEmit><IE>123</IE></emit>
<dest><CNPJ>{CNPJ}</CNPJ><xNome>Padaria Exemplo Ltda</xNome></dest>
<total><ICMSTot><vProd>1200.00</vProd><vICMS>144.00</vICMS><vST>0.00</vST><vFrete>34.56</vFrete><vIPI>0.00</vIPI>
<vDesc>0.00</vDesc><vNF>1234.56</vNF></ICMSTot><IBSCBSTot><gIBS><vIBS>1.20</vIBS></gIBS><gCBS><vCBS>10.80</vCBS></gCBS></IBSCBSTot></total>
</infNFe></NFe><protNFe versao="4.00"><infProt><chNFe>{CHAVE}</chNFe><dhRecbto>2026-12-01T10:00:05-03:00</dhRecbto>
<nProt>353260000000001</nProt><cStat>100</cStat></infProt></protNFe></nfeProc>"""

RES_EVENTO = f"""<resEvento xmlns="{NS_NFE}" versao="1.01"><cOrgao>35</cOrgao><CNPJ>{FORNECEDOR}</CNPJ><chNFe>{CHAVE}</chNFe>
<dhEvento>2026-12-02T09:00:00-03:00</dhEvento><tpEvento>110111</tpEvento><nSeqEvento>1</nSeqEvento><xEvento>Cancelamento</xEvento>
<dhRecbto>2026-12-02T09:00:01-03:00</dhRecbto><nProt>353260000000002</nProt></resEvento>"""


def _zip(xml: str) -> str:
    return base64.b64encode(gzip.compress(xml.encode())).decode()


def ret_dist(c_stat: str, ult: int, maximo: int, docs: list[tuple[int, str, str]] = ()) -> bytes:
    lote = "".join(f'<docZip NSU="{n:015d}" schema="{s}">{_zip(x)}</docZip>' for n, s, x in docs)
    lote = f"<loteDistDFeInt>{lote}</loteDistDFeInt>" if docs else ""
    return f"""<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope">
<soap:Body><nfeDistDFeInteresseResponse xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe">
<nfeDistDFeInteresseResult><retDistDFeInt xmlns="{NS_NFE}" versao="1.01"><tpAmb>1</tpAmb><verAplic>1.0</verAplic>
<cStat>{c_stat}</cStat><xMotivo>Motivo {c_stat}</xMotivo><dhResp>2026-12-06T10:00:00-03:00</dhResp>
<ultNSU>{ult:015d}</ultNSU><maxNSU>{maximo:015d}</maxNSU>{lote}</retDistDFeInt></nfeDistDFeInteresseResult>
</nfeDistDFeInteresseResponse></soap:Body></soap:Envelope>""".encode()


def cliente(responder, pfx=None) -> ClienteSefaz:
    return ClienteSefaz(ambiente=1, pfx=pfx, senha=SENHA, transport=httpx.MockTransport(responder))


def test_distribuicao_por_nsu_monta_pedido_e_le_documentos():
    pedidos = []

    def responder(req: httpx.Request):
        pedidos.append(req)
        return httpx.Response(200, content=ret_dist("138", 2, 5, [(1, "resNFe_v1.01.xsd", RES_NFE),
                                                                    (2, "resEvento_v1.01.xsd", RES_EVENTO)]))

    with cliente(responder) as c:
        r = c.distribuicao(uf="DF", doc=CNPJ, ult_nsu=0)
    req = pedidos[0]
    assert str(req.url) == URLS_DIST[1]
    assert "application/soap+xml" in req.headers["content-type"]
    corpo = etree.fromstring(req.content)
    dist = next(e for e in corpo.iter() if etree.QName(e).localname == "distDFeInt")
    textos = {etree.QName(e).localname: e.text for e in dist.iter()}
    assert textos["cUFAutor"] == "53" and textos["CNPJ"] == CNPJ and textos["ultNSU"] == "0" * 15
    assert textos["tpAmb"] == "1"
    assert (r.c_stat, r.ult_nsu, r.max_nsu, r.fim) == ("138", 2, 5, False)
    assert [d.tipo for d in r.documentos] == ["resNFe", "resEvento"]


def test_distribuicao_por_chave_e_fim_da_fila():
    def responder(req):
        assert b"<consChNFe><chNFe>" + CHAVE.encode() in req.content
        return httpx.Response(200, content=ret_dist("138", 7, 7, [(7, "procNFe_v4.00.xsd", PROC_NFE)]))

    with cliente(responder) as c:
        r = c.distribuicao(uf="DF", doc=CNPJ, chave=CHAVE)
    assert r.fim and r.documentos[0].tipo == "procNFe"


def test_137_e_fim_sem_documentos():
    with cliente(lambda req: httpx.Response(200, content=ret_dist("137", 9, 9))) as c:
        r = c.distribuicao(uf="DF", doc=CNPJ, ult_nsu=9)
    assert r.fim and r.documentos == []


def test_656_vira_consumo_indevido_com_ult_nsu():
    with cliente(lambda req: httpx.Response(200, content=ret_dist("656", 42, 0))) as c:
        with pytest.raises(ConsumoIndevido) as e:
            c.distribuicao(uf="DF", doc=CNPJ, ult_nsu=0)
    assert e.value.ult_nsu == 42 and e.value.c_stat == "656"


def test_outra_rejeicao_vira_erro_com_codigo():
    with cliente(lambda req: httpx.Response(200, content=ret_dist("593", 0, 0))) as c:
        with pytest.raises(ErroSefaz) as e:
            c.distribuicao(uf="DF", doc=CNPJ, ult_nsu=0)
    assert e.value.c_stat == "593"


def test_ciencia_assinada_no_padrao_nfe():
    pfx = criar_pfx("PADARIA EXEMPLO", cnpj=CNPJ)
    enviados = []

    def responder(req):
        enviados.append(req)
        return httpx.Response(200, content=f"""<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope"><soap:Body>
<nfeRecepcaoEventoNFResult xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeRecepcaoEvento4">
<retEnvEvento xmlns="{NS_NFE}" versao="1.00"><idLote>1</idLote><tpAmb>1</tpAmb><cOrgao>91</cOrgao><cStat>128</cStat>
<xMotivo>Lote de Evento Processado</xMotivo><retEvento versao="1.00"><infEvento><tpAmb>1</tpAmb><cOrgao>91</cOrgao>
<cStat>135</cStat><xMotivo>Evento registrado e vinculado a NF-e</xMotivo><chNFe>{CHAVE}</chNFe><tpEvento>210210</tpEvento>
<nProt>891260000000001</nProt></infEvento></retEvento></retEnvEvento></nfeRecepcaoEventoNFResult></soap:Body></soap:Envelope>""".encode())

    with cliente(responder, pfx=pfx) as c:
        r = c.ciencia(doc=CNPJ, chave=CHAVE)
    assert r.ok and r.protocolo == "891260000000001"
    req = enviados[0]
    assert str(req.url) == URLS_EVENTO[1]
    env = etree.fromstring(req.content)
    evento = next(e for e in env.iter() if etree.QName(e).localname == "evento")
    inf = evento.find(f"{{{NS_NFE}}}infEvento")
    assert inf.get("Id") == f"ID210210{CHAVE}01"
    assert inf.findtext(f"{{{NS_NFE}}}cOrgao") == "91"
    assert inf.findtext(f"{{{NS_NFE}}}tpEvento") == "210210"
    assert inf.findtext(f"{{{NS_NFE}}}detEvento/{{{NS_NFE}}}descEvento") == "Ciencia da Operacao"
    # A assinatura confere tanto dentro do envelope quanto no envEvento tirado dele, sem limpar namespaces
    # (com prefixo soap12 no envelope, a C14N inclusiva mudava o infEvento e a SEFAZ devolvia 297)
    assert assinatura.conferir(evento, assinatura.ISSNET)
    env_evento = etree.fromstring(etree.tostring(evento.getparent()))
    assert assinatura.conferir(env_evento.find(f"{{{NS_NFE}}}evento"), assinatura.ISSNET)


def test_evento_duplicado_conta_como_ok():
    from app.sefaz.distribuicao import RetornoEvento
    assert RetornoEvento("573", "Duplicidade de evento", None, b"").ok
    assert not RetornoEvento("596", "Fora do prazo", None, b"").ok


def test_le_resumo():
    n = nfe.ler(RES_NFE.encode())
    assert isinstance(n, nfe.NotaEntrada) and not n.completa
    assert (n.chave, n.emitente_doc, n.valor_total, n.numero, n.serie, n.modelo) == (
        CHAVE, FORNECEDOR, Decimal("1234.56"), "1234", "1", "55")


def test_le_nota_completa_com_ibs_cbs():
    n = nfe.ler(PROC_NFE.encode())
    assert n.completa and n.destinatario_doc == CNPJ and n.emitente_uf == "SP"
    assert (n.valor_produtos, n.valor_icms, n.valor_frete, n.valor_ibs, n.valor_cbs) == (
        Decimal("1200.00"), Decimal("144.00"), Decimal("34.56"), Decimal("1.20"), Decimal("10.80"))
    assert n.protocolo == "353260000000001" and n.natureza == "Venda de mercadoria"


def test_le_eventos_e_situacao_pelos_eventos():
    ev = nfe.ler(RES_EVENTO.encode())
    assert isinstance(ev, nfe.EventoEntrada) and ev.codigo == "110111" and ev.chave == CHAVE
    assert nfe.situacao("1", []) == "autorizada"
    assert nfe.situacao("1", ["210210", "110111"]) == "cancelada"
    assert nfe.situacao("2", []) == "denegada"
    # o cSitNFe=3 do resumo não muda a situação: o cancelamento vem como evento
    assert nfe.situacao("3", []) == "autorizada"
    assert nfe.manifestacao(["210210"]) == "210210"
    assert nfe.manifestacao(["210210", "210200"]) == "210200"
    assert nfe.manifestacao([]) is None


def test_xml_desconhecido_ou_quebrado():
    with pytest.raises(nfe.XmlNfeInvalido):
        nfe.ler(b"<outra/>")
    with pytest.raises(nfe.XmlNfeInvalido):
        nfe.ler(b"<quebrado")


def test_consulta_pela_chave_devolve_documento_sem_nsu():
    """Na consChNFe a SEFAZ devolve o docZip sem o atributo NSU (visto em produção em 06/12/2026)."""
    from app.sefaz.distribuicao import ler_distribuicao
    corpo = ret_dist("138", 0, 0, [(1, "resNFe_v1.01.xsd", "<resNFe/>")]).replace(
        b'NSU="000000000000001" ', b"")
    corpo = corpo.replace(b"<ultNSU>000000000000000</ultNSU><maxNSU>000000000000000</maxNSU>", b"")
    r = ler_distribuicao(corpo)
    assert r.c_stat == "138" and len(r.documentos) == 1 and r.documentos[0].nsu is None


def test_operacao_nao_realizada_leva_a_justificativa():
    from app.sefaz.distribuicao import pedido_evento
    pfx = criar_pfx("PADARIA EXEMPLO", cnpj=CNPJ)
    chave_privada, cert = assinatura.carregar_chave(pfx, SENHA)
    corpo = pedido_evento(ambiente=2, doc=CNPJ, chave=CHAVE, tipo="210240", chave_privada=chave_privada, cert=cert,
                          justificativa="Mercadoria   devolvida <avaria>")
    env = etree.fromstring(corpo)
    det = next(e for e in env.iter() if etree.QName(e).localname == "detEvento")
    assert det.findtext(f"{{{NS_NFE}}}xJust") == "Mercadoria devolvida <avaria>"
    with pytest.raises(ValueError):
        pedido_evento(ambiente=2, doc=CNPJ, chave=CHAVE, tipo="210240", chave_privada=chave_privada, cert=cert,
                      justificativa="curta")
