"""Montagem do XML da NF-e (55) e da NFC-e (65), leiaute 4.00, para MEI e Simples."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.sax.saxutils import escape

from lxml import etree

from app.nfe import chave as chaves
from app.nfe import qrcode as qr
from app.nfe.endpoints import cuf
from app.nfe.validacao import NotaInvalida, conferir_documento, conferir_item, conferir_pagamento, crt_de

NS = "http://www.portalfiscal.inf.br/nfe"
BRASILIA = timezone(timedelta(hours=-3))
HOMOLOG_DEST = "NF-E EMITIDA EM AMBIENTE DE HOMOLOGACAO - SEM VALOR FISCAL"
HOMOLOG_ITEM = "NOTA FISCAL EMITIDA EM AMBIENTE DE HOMOLOGACAO - SEM VALOR FISCAL"
XSD_DIR = Path(__file__).with_name("xsd")
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
Q = Decimal("0.01")
Q4 = Decimal("0.0001")


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


def _m(v) -> str:
    return f"{_d(v).quantize(Q, rounding=ROUND_HALF_UP):.2f}"


def _q(v, casas=Q4) -> str:
    return f"{_d(v).quantize(casas, rounding=ROUND_HALF_UP)}"


def _dig(v) -> str:
    return "".join(c for c in str(v or "") if c.isdigit())


def _txt(v, maximo: int) -> str:
    return escape(" ".join(str(v or "").split())[:maximo])


@dataclass
class Endereco:
    logradouro: str
    numero: str
    bairro: str
    municipio: str
    cod_municipio: str
    uf: str
    cep: str
    complemento: str | None = None
    fone: str | None = None


@dataclass
class Pessoa:
    documento: str  # CPF ou CNPJ; vazio na NFC-e sem destinatário
    nome: str
    ie: str | None = None
    ind_ie: str = "9"  # 1 contribuinte, 2 isento, 9 não contribuinte
    endereco: Endereco | None = None
    email: str | None = None


@dataclass
class Item:
    codigo: str
    descricao: str
    ncm: str
    cfop: str
    unidade: str
    quantidade: Decimal
    valor_unitario: Decimal
    csosn: str
    origem: str = "0"
    desconto: Decimal = Decimal("0")
    p_cred_sn: Decimal | None = None
    cest: str | None = None
    ean: str = "SEM GTIN"


@dataclass
class DadosNota:
    modelo: int  # 55 ou 65
    ambiente: int  # 1 ou 2
    serie: int
    numero: int
    emitente: Pessoa
    crt: str
    itens: list[Item]
    natureza: str = "VENDA"
    destinatario: Pessoa | None = None
    pagamento: dict | None = None
    informacoes: str | None = None
    cnf: str | None = None
    emitido_em: datetime | None = None
    tipo: int = 1  # 0 entrada, 1 saída
    finalidade: int = 1
    ind_final: int | None = None
    ind_pres: int | None = None
    p_cred_sn: Decimal | None = None
    transporte: dict | None = None  # modalidade, valor_frete, valor_seguro, transportadora, veiculo, volumes
    nfe_referenciada: str | None = None  # chave da nota de origem (devolução)
    avisos: list[str] = field(default_factory=list)


def _ie(v: str | None) -> str:
    t = "".join(c for c in str(v or "") if c.isalnum())
    return t or ""


def _ender(tag: str, e: Endereco) -> str:
    cpl = f"<xCpl>{_txt(e.complemento, 60)}</xCpl>" if e.complemento else ""
    fone = f"<fone>{_dig(e.fone)}</fone>" if e.fone and _dig(e.fone) else ""
    cep = _dig(e.cep).zfill(8)[:8]
    return (f"<{tag}><xLgr>{_txt(e.logradouro, 60)}</xLgr><nro>{_txt(e.numero or 'S/N', 60)}</nro>"
            f"{cpl}<xBairro>{_txt(e.bairro, 60)}</xBairro><cMun>{_dig(e.cod_municipio)}</cMun>"
            f"<xMun>{_txt(e.municipio, 60)}</xMun><UF>{e.uf.upper()}</UF><CEP>{cep}</CEP>"
            f"<cPais>1058</cPais><xPais>BRASIL</xPais>{fone}</{tag}>")


def _icms(item: Item, p_cred: Decimal | None) -> str:
    orig = item.origem if item.origem in "012345678" else "0"
    if item.csosn == "101":
        aliq = item.p_cred_sn if item.p_cred_sn is not None else p_cred
        v_cred = (_d(item.quantidade) * _d(item.valor_unitario) - _d(item.desconto)) * _d(aliq) / Decimal(100)
        return (f"<ICMS><ICMSSN101><orig>{orig}</orig><CSOSN>101</CSOSN>"
                f"<pCredSN>{_m(aliq)}</pCredSN><vCredICMSSN>{_m(v_cred)}</vCredICMSSN></ICMSSN101></ICMS>")
    if item.csosn == "500":
        return f"<ICMS><ICMSSN500><orig>{orig}</orig><CSOSN>500</CSOSN></ICMSSN500></ICMS>"
    tag = "ICMSSN102"
    return f"<ICMS><{tag}><orig>{orig}</orig><CSOSN>{item.csosn}</CSOSN></{tag}></ICMS>"


MODALIDADES_FRETE = {"0", "1", "2", "3", "4", "9"}


def _ratear(total: Decimal, bases: list[Decimal]) -> list[Decimal]:
    """Divide o frete (ou o seguro) entre os itens pelo valor de cada um; o último leva a sobra dos centavos."""
    total = total.quantize(Q, rounding=ROUND_HALF_UP)
    if not total or not bases:
        return [Decimal("0")] * len(bases)
    soma = sum(bases) or Decimal(len(bases))
    partes = [((b if sum(bases) else Decimal(1)) * total / soma).quantize(Q, rounding=ROUND_HALF_UP) for b in bases]
    partes[-1] += total - sum(partes)
    return partes


def _transp(t: dict | None, modelo: int, id_dest: int) -> str:
    t = t or {}
    mod = str(t.get("modalidade") if t.get("modalidade") is not None else "9")
    if mod not in MODALIDADES_FRETE:
        raise NotaInvalida("Modalidade do frete inválida: use 0, 1, 2, 3, 4 ou 9.")
    if modelo == 65:
        return "<transp><modFrete>9</modFrete></transp>"
    partes = [f"<transp><modFrete>{mod}</modFrete>"]
    tr = t.get("transportadora") or {}
    if any(tr.get(k) for k in ("documento", "nome", "inscricao_estadual", "endereco", "municipio", "uf")):
        doc = _dig(tr.get("documento"))
        if doc:
            conferir_documento(doc, "da transportadora")
        tag = "CPF" if len(doc) == 11 else "CNPJ"
        ie = _ie(tr.get("inscricao_estadual"))
        partes.append(
            "<transporta>" + (f"<{tag}>{doc}</{tag}>" if doc else "")
            + (f"<xNome>{_txt(tr.get('nome'), 60)}</xNome>" if tr.get("nome") else "")
            + (f"<IE>{ie}</IE>" if ie else "")
            + (f"<xEnder>{_txt(tr.get('endereco'), 60)}</xEnder>" if tr.get("endereco") else "")
            + (f"<xMun>{_txt(tr.get('municipio'), 60)}</xMun>" if tr.get("municipio") else "")
            + (f"<UF>{str(tr.get('uf')).upper()[:2]}</UF>" if tr.get("uf") else "")
            + "</transporta>")
    v = t.get("veiculo") or {}
    placa = "".join(c for c in str(v.get("placa") or "").upper() if c.isalnum())
    if placa and id_dest == 1:  # a SEFAZ não aceita o grupo do veículo em operação interestadual
        partes.append(f"<veicTransp><placa>{placa}</placa>"
                      + (f"<UF>{str(v.get('uf')).upper()[:2]}</UF>" if v.get("uf") else "")
                      + "</veicTransp>")
    for vol in t.get("volumes") or []:
        if not any(vol.get(k) for k in ("quantidade", "especie", "marca", "numeracao", "peso_liquido", "peso_bruto")):
            continue
        partes.append(
            "<vol>" + (f"<qVol>{int(vol['quantidade'])}</qVol>" if vol.get("quantidade") else "")
            + (f"<esp>{_txt(vol.get('especie'), 60)}</esp>" if vol.get("especie") else "")
            + (f"<marca>{_txt(vol.get('marca'), 60)}</marca>" if vol.get("marca") else "")
            + (f"<nVol>{_txt(vol.get('numeracao'), 60)}</nVol>" if vol.get("numeracao") else "")
            + (f"<pesoL>{_q(vol.get('peso_liquido'), Decimal('0.001'))}</pesoL>" if vol.get("peso_liquido") else "")
            + (f"<pesoB>{_q(vol.get('peso_bruto'), Decimal('0.001'))}</pesoB>" if vol.get("peso_bruto") else "")
            + "</vol>")
    partes.append("</transp>")
    return "".join(partes)


def montar(d: DadosNota) -> tuple[etree._Element, str, str]:
    """Devolve (NFe sem assinatura, chave, cNF)."""
    if d.modelo not in (55, 65):
        raise NotaInvalida("Modelo inválido: use 55 (NF-e) ou 65 (NFC-e).")
    if not d.itens:
        raise NotaInvalida("Informe ao menos um item.")
    if d.emitente.endereco is None:
        raise NotaInvalida("Informe o endereço completo do emitente.")
    ie = _ie(d.emitente.ie)
    if not ie:
        raise NotaInvalida("Informe a inscrição estadual da empresa.")
    crt = d.crt or crt_de(None, None)
    for it in d.itens:
        conferir_item({
            "ncm": it.ncm, "cfop": it.cfop, "csosn": it.csosn, "quantidade": it.quantidade,
            "valor_unitario": it.valor_unitario, "descricao": it.descricao, "codigo": it.codigo,
            "p_cred_sn": it.p_cred_sn,
        }, crt=crt, modelo=d.modelo, p_cred_sn=d.p_cred_sn)

    agora = (d.emitido_em or datetime.now(BRASILIA)).astimezone(BRASILIA).replace(microsecond=0)
    c_nf = d.cnf or chaves.cnf_aleatorio(d.numero)
    uf = d.emitente.endereco.uf.upper()
    chave = chaves.montar(cuf=cuf(uf), aamm=chaves.aamm_de(agora), cnpj=_dig(d.emitente.documento),
                          modelo=d.modelo, serie=d.serie, nnf=d.numero, tp_emis=1, cnf=c_nf)

    dest = d.destinatario
    if d.modelo == 55:
        if dest is None or not _dig(dest.documento) or not dest.nome or dest.endereco is None:
            raise NotaInvalida("A NF-e exige destinatário com documento, nome e endereço.")
    if dest is not None and _dig(dest.documento):
        conferir_documento(_dig(dest.documento), "do destinatário")
    if dest is not None and dest.ind_ie == "1" and not _ie(dest.ie):
        raise NotaInvalida("Destinatário contribuinte do ICMS: informe a inscrição estadual.")
    ref = _dig(d.nfe_referenciada)
    if d.finalidade == 4 and len(ref) != 44:
        raise NotaInvalida("Nota de devolução: informe a chave (44 dígitos) da nota de origem.")
    if ref and len(ref) != 44:
        raise NotaInvalida("A chave da nota referenciada precisa ter 44 dígitos.")
    transp = d.transporte or {}
    v_frete_total = _d(transp.get("valor_frete")) if d.modelo == 55 else Decimal("0")
    v_seg_total = _d(transp.get("valor_seguro")) if d.modelo == 55 else Decimal("0")
    if v_frete_total < 0 or v_seg_total < 0:
        raise NotaInvalida("O valor do frete e o do seguro não podem ser negativos.")
    bases = [(_d(it.quantidade) * _d(it.valor_unitario)).quantize(Q, rounding=ROUND_HALF_UP) - _d(it.desconto)
             for it in d.itens]
    fretes = _ratear(v_frete_total, bases)
    seguros = _ratear(v_seg_total, bases)
    if d.modelo == 65:
        if dest and dest.endereco is None and _dig(dest.documento):
            # NFC-e aceita destinatário só com CPF/CNPJ e nome
            pass

    v_prod = Decimal("0")
    v_desc = Decimal("0")
    dets = []
    for i, it in enumerate(d.itens, 1):
        q = _d(it.quantidade)
        vu = _d(it.valor_unitario)
        bruto = (q * vu).quantize(Q, rounding=ROUND_HALF_UP)
        desc = _d(it.desconto).quantize(Q, rounding=ROUND_HALF_UP)
        v_prod += bruto
        v_desc += desc
        xprod = it.descricao
        if d.ambiente == 2 and d.modelo == 65 and i == 1:
            xprod = HOMOLOG_ITEM
        ean = it.ean or "SEM GTIN"
        cest = f"<CEST>{_dig(it.cest)}</CEST>" if it.cest and _dig(it.cest) else ""
        vdesc = f"<vDesc>{_m(desc)}</vDesc>" if desc else ""
        vfrete = f"<vFrete>{_m(fretes[i - 1])}</vFrete>" if fretes[i - 1] else ""
        vseg = f"<vSeg>{_m(seguros[i - 1])}</vSeg>" if seguros[i - 1] else ""
        dets.append(
            f'<det nItem="{i}"><prod><cProd>{_txt(it.codigo, 60)}</cProd><cEAN>{ean}</cEAN>'
            f"<xProd>{_txt(xprod, 120)}</xProd><NCM>{_dig(it.ncm)}</NCM>{cest}"
            f"<CFOP>{_dig(it.cfop)}</CFOP><uCom>{_txt(it.unidade or 'UN', 6)}</uCom>"
            f"<qCom>{_q(q)}</qCom><vUnCom>{_q(vu, Decimal('0.0000000001'))}</vUnCom>"
            f"<vProd>{_m(bruto)}</vProd><cEANTrib>{ean}</cEANTrib>"
            f"<uTrib>{_txt(it.unidade or 'UN', 6)}</uTrib><qTrib>{_q(q)}</qTrib>"
            f"<vUnTrib>{_q(vu, Decimal('0.0000000001'))}</vUnTrib>{vfrete}{vseg}{vdesc}<indTot>1</indTot></prod>"
            f"<imposto>{_icms(it, d.p_cred_sn)}"
            f"<PIS><PISOutr><CST>49</CST><vBC>0.00</vBC><pPIS>0.00</pPIS><vPIS>0.00</vPIS></PISOutr></PIS>"
            f"<COFINS><COFINSOutr><CST>49</CST><vBC>0.00</vBC><pCOFINS>0.00</pCOFINS><vCOFINS>0.00</vCOFINS></COFINSOutr></COFINS>"
            f"</imposto></det>"
        )

    v_frete = sum(fretes, Decimal("0"))
    v_seg = sum(seguros, Decimal("0"))
    v_nf = (v_prod - v_desc + v_frete + v_seg).quantize(Q, rounding=ROUND_HALF_UP)
    pag = conferir_pagamento(d.pagamento, v_nf)
    if pag["valor"] == 0:
        pag["valor"] = v_nf

    # NF-e para quem não é contribuinte do ICMS (pessoa física, por exemplo) é sempre a consumidor final
    nao_contrib = dest is None or (dest.ind_ie or "9") == "9"
    ind_final = d.ind_final if d.ind_final is not None else (1 if d.modelo == 65 or nao_contrib else 0)
    ind_pres = d.ind_pres if d.ind_pres is not None else 1
    id_dest = 1
    if d.modelo == 55 and dest and dest.endereco and dest.endereco.uf.upper() != uf:
        id_dest = 2

    dest_xml = ""
    if dest and (_dig(dest.documento) or dest.nome):
        doc = _dig(dest.documento)
        tag_doc = "CPF" if len(doc) == 11 else "CNPJ"
        nome = dest.nome
        if d.ambiente == 2:
            nome = HOMOLOG_DEST
        end = _ender("enderDest", dest.endereco) if dest.endereco else ""
        ie_dest = ""
        ind = dest.ind_ie or "9"
        if ind == "1" and dest.ie:
            ie_dest = f"<IE>{_ie(dest.ie)}</IE>"
        email = f"<email>{_txt(dest.email, 60)}</email>" if dest.email else ""
        dest_xml = (f"<dest><{tag_doc}>{doc}</{tag_doc}><xNome>{_txt(nome, 60)}</xNome>"
                    f"{end}<indIEDest>{ind}</indIEDest>{ie_dest}{email}</dest>")

    emit = d.emitente
    fant = ""
    xml = (
        f'<NFe xmlns="{NS}"><infNFe Id="NFe{chave}" versao="4.00">'
        f"<ide><cUF>{cuf(uf):02d}</cUF><cNF>{c_nf}</cNF><natOp>{_txt(d.natureza, 60)}</natOp>"
        f"<mod>{d.modelo}</mod><serie>{d.serie}</serie><nNF>{d.numero}</nNF>"
        f"<dhEmi>{agora.isoformat()}</dhEmi><tpNF>{d.tipo}</tpNF><idDest>{id_dest}</idDest>"
        f"<cMunFG>{_dig(emit.endereco.cod_municipio)}</cMunFG><tpImp>{4 if d.modelo == 65 else 1}</tpImp>"
        f"<tpEmis>1</tpEmis><cDV>{chave[-1]}</cDV><tpAmb>{d.ambiente}</tpAmb>"
        f"<finNFe>{d.finalidade}</finNFe><indFinal>{ind_final}</indFinal><indPres>{ind_pres}</indPres>"
        f"<procEmi>0</procEmi><verProc>ContaskNF 1.0</verProc>"
        + (f"<NFref><refNFe>{ref}</refNFe></NFref>" if ref else "") + f"</ide>"
        f"<emit><CNPJ>{_dig(emit.documento)}</CNPJ><xNome>{_txt(emit.nome, 60)}</xNome>{fant}"
        f"{_ender('enderEmit', emit.endereco)}<IE>{ie}</IE><CRT>{crt}</CRT></emit>"
        f"{dest_xml}{''.join(dets)}"
        f"<total><ICMSTot><vBC>0.00</vBC><vICMS>0.00</vICMS><vICMSDeson>0.00</vICMSDeson>"
        f"<vFCP>0.00</vFCP><vBCST>0.00</vBCST><vST>0.00</vST><vFCPST>0.00</vFCPST>"
        f"<vFCPSTRet>0.00</vFCPSTRet><vProd>{_m(v_prod)}</vProd><vFrete>{_m(v_frete)}</vFrete>"
        f"<vSeg>{_m(v_seg)}</vSeg><vDesc>{_m(v_desc)}</vDesc><vII>0.00</vII><vIPI>0.00</vIPI>"
        f"<vIPIDevol>0.00</vIPIDevol><vPIS>0.00</vPIS><vCOFINS>0.00</vCOFINS>"
        f"<vOutro>0.00</vOutro><vNF>{_m(v_nf)}</vNF></ICMSTot></total>"
        f"{_transp(d.transporte, d.modelo, id_dest)}"
        f"<pag><detPag><tPag>{pag['forma']}</tPag><vPag>{_m(pag['valor'])}</vPag></detPag></pag>"
    )
    if d.informacoes:
        xml += f"<infAdic><infCpl>{_txt(d.informacoes, 5000)}</infCpl></infAdic>"
    xml += "</infNFe>"
    if d.modelo == 65:
        xml += (f"<infNFeSupl><qrCode>{escape(qr.montar(chave, d.ambiente, uf))}</qrCode>"
                f"<urlChave>{escape(qr.url_chave(uf, d.ambiente))}</urlChave></infNFeSupl>")
    xml += "</NFe>"
    raiz = etree.fromstring(xml.encode(), parser=_PARSER)
    return raiz, chave, c_nf


def assinar(nfe: etree._Element, chave_privada, cert) -> None:
    from app.emissor import assinatura
    inf = nfe.find(f"{{{NS}}}infNFe")
    assinatura.assinar(nfe, inf, chave_privada, cert, assinatura.ISSNET)


def validar_xsd(nfe: etree._Element) -> None:
    schema = etree.XMLSchema(etree.parse(str(XSD_DIR / "nfe_v4.00.xsd")))
    if not schema.validate(nfe):
        erro = schema.error_log.last_error
        raise NotaInvalida(f"O XML da nota não passou no schema oficial: {erro}")


def envelope_envio(nfe_assinada: bytes, id_lote: str) -> bytes:
    return (f'<enviNFe xmlns="{NS}" versao="4.00"><idLote>{id_lote}</idLote>'
            f"<indSinc>1</indSinc>").encode() + nfe_assinada + b"</enviNFe>"


def proc_nfe(nfe_assinada: bytes, prot: bytes) -> bytes:
    return (b'<?xml version="1.0" encoding="utf-8"?>'
            + f'<nfeProc xmlns="{NS}" versao="4.00">'.encode()
            + nfe_assinada + prot + b"</nfeProc>")
