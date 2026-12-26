"""Itens da NF-e (modelos 55 e 65) com o que a precificação e o ICMS na entrada usam.

Só leitura do XML que já está no servidor ou que a pessoa enviou: nada é gravado aqui. Valores em Decimal.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from lxml import etree

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
ZERO = Decimal("0")


def _l(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _f(el, nome: str):
    if el is None:
        return None
    return next((x for x in el if _l(x) == nome), None)


def _t(el, nome: str) -> str:
    x = _f(el, nome)
    return (x.text or "").strip() if x is not None and x.text else ""


def _d(el, nome: str) -> Decimal:
    try:
        return Decimal(_t(el, nome) or "0")
    except InvalidOperation:
        return ZERO


def _busca(el, nome: str):
    return next((x for x in el.iter() if _l(x) == nome), None)


def limpar_doc(v: str | None) -> str:
    """CNPJ pode ter letras desde 2026: nunca filtrar só dígitos."""
    return "".join(c for c in (v or "").upper() if c.isalnum())


@dataclass
class Item:
    n_item: int
    codigo: str
    ean: str
    descricao: str
    ncm: str
    cest: str
    cfop: str
    unidade: str
    quantidade: Decimal
    v_prod: Decimal
    v_frete: Decimal
    v_seg: Decimal
    v_outro: Decimal
    v_desc: Decimal
    orig: str
    cst: str  # CST (2 dígitos) ou CSOSN (3 dígitos)
    v_icms: Decimal
    p_icms: Decimal
    v_bc_st: Decimal
    v_icms_st: Decimal
    v_fcp_st: Decimal
    v_st_retido: Decimal  # vICMSSTRet: ST recolhida antes (CST 60 / CSOSN 500)
    v_ipi: Decimal
    cst_pis: str
    cclasstrib: str
    servico: bool  # item de ISSQN em nota conjugada

    @property
    def v_st(self) -> Decimal:
        """ST destacada pelo fornecedor nesta nota (ICMS-ST + FCP-ST)."""
        return self.v_icms_st + self.v_fcp_st

    @property
    def valor_operacao(self) -> Decimal:
        return self.v_prod + self.v_frete + self.v_seg + self.v_outro - self.v_desc


@dataclass
class Nota:
    chave: str
    numero: str
    modelo: str
    data: date | None
    tipo: str  # tpNF: 0 entrada do emitente, 1 saída
    finalidade: str  # finNFe: 1 normal, 2 complementar, 3 ajuste, 4 devolução
    emitente_doc: str
    emitente_nome: str
    emitente_uf: str
    emitente_crt: str
    destinatario_doc: str
    destinatario_nome: str
    destinatario_uf: str
    destinatario_ie: str
    ind_ie_dest: str
    itens: list[Item] = field(default_factory=list)

    @property
    def emitente_simples(self) -> bool:
        return self.emitente_crt in ("1", "2", "4")


def _data(v: str) -> date | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v[:19]).date()
    except ValueError:
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None


def _icms(imp):
    grupo = _f(imp, "ICMS")
    if grupo is None:
        return None
    return next((x for x in grupo if isinstance(x.tag, str)), None)


def ler(xml: bytes) -> Nota | None:
    """A nota, ou None se o XML não for NF-e/NFC-e (resumo, evento, NFS-e)."""
    try:
        raiz = etree.fromstring(xml, _PARSER)
    except etree.XMLSyntaxError:
        return None
    inf = _busca(raiz, "infNFe")
    if inf is None:
        return None
    ide, emit, dest = _f(inf, "ide"), _f(inf, "emit"), _f(inf, "dest")
    if ide is None or emit is None:
        return None
    end_emit, end_dest = _f(emit, "enderEmit"), _f(dest, "enderDest")
    nota = Nota(
        chave=(inf.get("Id") or "").removeprefix("NFe"), numero=_t(ide, "nNF"), modelo=_t(ide, "mod"),
        data=_data(_t(ide, "dhEmi") or _t(ide, "dEmi")), tipo=_t(ide, "tpNF"), finalidade=_t(ide, "finNFe") or "1",
        emitente_doc=limpar_doc(_t(emit, "CNPJ") or _t(emit, "CPF")), emitente_nome=_t(emit, "xNome"),
        emitente_uf=_t(end_emit, "UF"), emitente_crt=_t(emit, "CRT"),
        destinatario_doc=limpar_doc(_t(dest, "CNPJ") or _t(dest, "CPF")), destinatario_nome=_t(dest, "xNome"),
        destinatario_uf=_t(end_dest, "UF"), destinatario_ie=_t(dest, "IE"), ind_ie_dest=_t(dest, "indIEDest"),
    )
    for det in (x for x in inf if _l(x) == "det"):
        p, imp = _f(det, "prod"), _f(det, "imposto")
        if p is None:
            continue
        icms = _icms(imp)
        ipi = _f(_f(imp, "IPI"), "IPITrib")
        pis = next((x for x in (_f(imp, "PIS") if imp is not None and _f(imp, "PIS") is not None else []) if isinstance(x.tag, str)), None)
        ibscbs = _f(imp, "IBSCBS")
        ean = _t(p, "cEAN")
        nota.itens.append(Item(
            n_item=int(det.get("nItem") or len(nota.itens) + 1), codigo=_t(p, "cProd"),
            ean="" if ean.upper() in ("", "SEM GTIN") else ean, descricao=_t(p, "xProd"), ncm=_t(p, "NCM"),
            cest=_t(p, "CEST"), cfop=_t(p, "CFOP"), unidade=_t(p, "uCom"), quantidade=_d(p, "qCom"),
            v_prod=_d(p, "vProd"), v_frete=_d(p, "vFrete"), v_seg=_d(p, "vSeg"), v_outro=_d(p, "vOutro"),
            v_desc=_d(p, "vDesc"), orig=_t(icms, "orig"), cst=_t(icms, "CST") or _t(icms, "CSOSN"),
            v_icms=_d(icms, "vICMS"), p_icms=_d(icms, "pICMS"), v_bc_st=_d(icms, "vBCST"),
            v_icms_st=_d(icms, "vICMSST"), v_fcp_st=_d(icms, "vFCPST"), v_st_retido=_d(icms, "vICMSSTRet"),
            v_ipi=_d(ipi, "vIPI"), cst_pis=_t(pis, "CST"), cclasstrib=_t(ibscbs, "cClassTrib"),
            servico=icms is None and _f(imp, "ISSQN") is not None,
        ))
    return nota
