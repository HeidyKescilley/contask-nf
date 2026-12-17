"""Leitura item a item das notas para o simulador 2027: NF-e e NFC-e (modelos 55 e 65), NFS-e do padrão
nacional e NFS-e municipal (ABRASF). Só o que o cálculo usa: quem vende e quem compra, data, código (NCM ou
item da LC 116/NBS), CFOP, CST do PIS, cClassTrib (notas de 2026 já trazem o grupo do IBS/CBS) e valor.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from lxml import etree

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
_ZERO = Decimal("0")


@dataclass
class ItemNota:
    documento: str  # nfe|nfce|nfse
    chave: str
    data: date
    emitente_doc: str | None
    emitente_nome: str | None
    emitente_simples: bool | None  # CRT 1/4 (NF-e) ou optante do Simples (NFS-e)
    destinatario_doc: str | None
    destinatario_nome: str | None
    saida: bool  # nota de saída do emitente (tpNF = 1); NFS-e é sempre saída do prestador
    codigo: str | None
    descricao: str
    cfop: str | None
    cst_pis: str | None
    cclasstrib: str | None
    valor: Decimal


def _l(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _f(el, *caminho: str):
    """Primeiro descendente pelo caminho de nomes locais (ignora namespace)."""
    atual = el
    for nome in caminho:
        if atual is None:
            return None
        atual = next((x for x in atual if _l(x) == nome), None)
    return atual


def _t(el, *caminho: str) -> str | None:
    x = _f(el, *caminho)
    return (x.text or "").strip() or None if x is not None else None


def _busca(el, nome: str):
    return next((x for x in el.iter() if _l(x) == nome), None)


def _bt(el, nome: str) -> str | None:
    x = _busca(el, nome)
    return (x.text or "").strip() or None if x is not None else None


def _dec(v: str | None) -> Decimal:
    try:
        return Decimal((v or "0").replace(",", ".").strip() or "0")
    except InvalidOperation:
        return _ZERO


def _data(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v.strip()[:19]).date()
    except ValueError:
        try:
            return date.fromisoformat(v.strip()[:10])
        except ValueError:
            return None


def _doc(el) -> str | None:
    if el is None:
        return None
    return _t(el, "CNPJ") or _t(el, "CPF") or _t(el, "Cnpj") or _t(el, "Cpf") or _bt(el, "Cnpj") or _bt(el, "Cpf")


def ler(xml: bytes) -> list[ItemNota]:
    """Itens da nota, ou [] se o XML não for uma nota conhecida (evento, resumo, outro documento)."""
    try:
        raiz = etree.fromstring(xml, _PARSER)
    except etree.XMLSyntaxError:
        return []
    inf = _busca(raiz, "infNFe")
    if inf is not None:
        return _nfe(raiz, inf)
    inf = _busca(raiz, "infNFSe")
    if inf is not None:
        return _nfse_nacional(inf)
    inf = _busca(raiz, "InfNfse")
    if inf is not None:
        return _abrasf(inf)
    return []


def _nfe(raiz, inf) -> list[ItemNota]:
    ide, emit, dest = _f(inf, "ide"), _f(inf, "emit"), _f(inf, "dest")
    chave = (inf.get("Id") or "").removeprefix("NFe") or _bt(raiz, "chNFe") or ""
    dia = _data(_t(ide, "dhEmi") or _t(ide, "dEmi"))
    if not chave or dia is None:
        return []
    crt = _t(emit, "CRT")
    base = dict(documento="nfce" if _t(ide, "mod") == "65" else "nfe", chave=chave, data=dia,
                emitente_doc=_doc(emit), emitente_nome=_t(emit, "xNome"),
                emitente_simples=crt in ("1", "4") if crt else None,
                destinatario_doc=_doc(dest), destinatario_nome=_t(dest, "xNome") if dest is not None else None,
                saida=_t(ide, "tpNF") != "0")
    itens = []
    for det in (x for x in inf if _l(x) == "det"):
        prod, imp = _f(det, "prod"), _f(det, "imposto")
        if prod is None:
            continue
        valor = _dec(_t(prod, "vProd")) - _dec(_t(prod, "vDesc"))
        pis = _f(imp, "PIS") if imp is not None else None
        cst = next((_t(g, "CST") for g in pis if _t(g, "CST")), None) if pis is not None else None
        ibscbs = _f(imp, "IBSCBS") if imp is not None else None
        itens.append(ItemNota(**base, codigo=re.sub(r"\D", "", _t(prod, "NCM") or "") or None,
                              descricao=(_t(prod, "xProd") or "Item sem descrição")[:200],
                              cfop=_t(prod, "CFOP"), cst_pis=cst,
                              cclasstrib=_t(ibscbs, "cClassTrib") if ibscbs is not None else None, valor=valor))
    return itens


def _nfse_nacional(inf) -> list[ItemNota]:
    dps = _busca(inf, "infDPS")
    if dps is None:
        return []
    chave = (inf.get("Id") or "").removeprefix("NFS")
    dia = _data(_t(dps, "dhEmi") or _t(dps, "dCompet"))
    prest, toma, serv = _f(dps, "prest"), _f(dps, "toma"), _f(dps, "serv")
    if not chave or dia is None or serv is None:
        return []
    op_simples = _bt(prest, "opSimpNac") if prest is not None else None
    c_serv = _f(serv, "cServ")
    codigo = (_t(c_serv, "cTribNac") or "") if c_serv is not None else ""
    nbs = _t(c_serv, "cNBS") if c_serv is not None else None
    valor = _dec(_bt(dps, "vServ"))
    emit = _f(inf, "emit")
    return [ItemNota(documento="nfse", chave=chave, data=dia,
                     emitente_doc=_doc(prest) or _doc(emit), emitente_nome=_t(emit, "xNome") or _t(prest, "xNome"),
                     emitente_simples=op_simples in ("2", "3") if op_simples else None,
                     destinatario_doc=_doc(toma), destinatario_nome=_t(toma, "xNome") if toma is not None else None,
                     saida=True, codigo=(nbs or codigo)[:12] or None,
                     descricao=((_t(c_serv, "xDescServ") if c_serv is not None else None) or "Serviço")[:200],
                     cfop=None, cst_pis=None, cclasstrib=_bt(dps, "cClassTrib"), valor=valor)]


def _abrasf(inf) -> list[ItemNota]:
    serv = _busca(inf, "Servico")
    if serv is None:
        return []
    numero = _bt(inf, "Numero") or ""
    prest = _busca(inf, "PrestadorServico") or _busca(inf, "Prestador")
    toma = _busca(inf, "TomadorServico") or _busca(inf, "Tomador")
    doc_prest = _doc(prest)
    dia = _data(_bt(inf, "DataEmissao") or _bt(inf, "Competencia"))
    if dia is None:
        return []
    optante = _bt(inf, "OptanteSimplesNacional")
    return [ItemNota(documento="nfse", chave=f"MUN{doc_prest or ''}{numero}"[:50], data=dia,
                     emitente_doc=doc_prest, emitente_nome=_bt(prest, "RazaoSocial") if prest is not None else None,
                     emitente_simples=optante == "1" if optante else None,
                     destinatario_doc=_doc(toma), destinatario_nome=_bt(toma, "RazaoSocial") if toma is not None else None,
                     saida=True, codigo=re.sub(r"[^\d.]", "", _bt(serv, "ItemListaServico") or "")[:12] or None,
                     descricao=(_bt(serv, "Discriminacao") or "Serviço")[:200], cfop=None, cst_pis=None, cclasstrib=None,
                     valor=_dec(_bt(serv, "ValorServicos")))]
