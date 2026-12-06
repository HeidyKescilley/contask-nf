"""Leitura dos documentos da Distribuição DF-e da NF-e: resNFe, procNFe, resEvento e procEventoNFe.

A situação da nota vem só dos eventos (regra do projeto); veja `situacao()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

from lxml import etree

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)

CANCELAMENTO = {"110111", "110112"}  # cancelamento e cancelamento por substituição
MANIFESTACOES = {
    "210200": "Confirmação da Operação",
    "210210": "Ciência da Operação",
    "210220": "Desconhecimento da Operação",
    "210240": "Operação não Realizada",
}
CONCLUSIVAS = {"210200", "210220", "210240"}
DESCRICOES = {
    "110110": "Carta de Correção",
    "110111": "Cancelamento",
    "110112": "Cancelamento por substituição",
    **MANIFESTACOES,
}


class XmlNfeInvalido(ValueError):
    pass


def _local(el) -> str:
    return etree.QName(el).localname


def _filho(el, *caminho: str):
    atual = el
    for nome in caminho:
        if atual is None:
            return None
        atual = next((e for e in atual if isinstance(e.tag, str) and _local(e) == nome), None)
    return atual


def _txt(el, *caminho: str) -> str | None:
    achado = _filho(el, *caminho)
    return achado.text.strip() if achado is not None and achado.text and achado.text.strip() else None


def _doc(el) -> str | None:
    if el is None:
        return None
    return _txt(el, "CNPJ") or _txt(el, "CPF") or _txt(el, "idEstrangeiro")


def _dec(v: str | None) -> Decimal | None:
    try:
        return Decimal(v) if v else None
    except InvalidOperation:
        return None


def _data(v: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(v) if v else None
    except ValueError:
        return None


@dataclass
class NotaEntrada:
    chave: str
    completa: bool  # True: procNFe (XML completo); False: resNFe (resumo)
    emitente_doc: str | None
    emitente_nome: str | None
    emitente_ie: str | None = None
    emitente_uf: str | None = None
    destinatario_doc: str | None = None
    destinatario_nome: str | None = None
    numero: str | None = None
    serie: str | None = None
    modelo: str | None = None
    natureza: str | None = None
    tipo_operacao: str | None = None  # 0 entrada, 1 saída (do ponto de vista do emitente)
    data_emissao: datetime | None = None
    valor_total: Decimal | None = None
    valor_produtos: Decimal | None = None
    valor_icms: Decimal | None = None
    valor_icms_st: Decimal | None = None
    valor_ipi: Decimal | None = None
    valor_frete: Decimal | None = None
    valor_desconto: Decimal | None = None
    valor_ibs: Decimal | None = None
    valor_cbs: Decimal | None = None
    protocolo: str | None = None
    autorizada_em: datetime | None = None
    situacao_resumo: str | None = None  # cSitNFe do resumo: 1, 2 ou 3


@dataclass
class EventoEntrada:
    chave: str
    codigo: str
    descricao: str
    sequencia: int
    data_evento: datetime | None
    autor_doc: str | None
    protocolo: str | None


def ler(xml: bytes) -> NotaEntrada | EventoEntrada:
    try:
        raiz = etree.fromstring(xml, parser=_PARSER)
    except etree.XMLSyntaxError as e:
        raise XmlNfeInvalido(f"XML ilegível: {e}") from None
    nome = _local(raiz)
    if nome == "resNFe":
        return _resumo(raiz)
    if nome in ("nfeProc", "NFe"):
        return _completa(raiz)
    if nome == "resEvento":
        return _res_evento(raiz)
    if nome in ("procEventoNFe", "evento"):
        return _proc_evento(raiz)
    raise XmlNfeInvalido(f"Documento não reconhecido: {nome}")


def _resumo(r) -> NotaEntrada:
    chave = _txt(r, "chNFe")
    if not chave:
        raise XmlNfeInvalido("Resumo sem chave.")
    return NotaEntrada(
        chave=chave, completa=False, emitente_doc=_doc(r), emitente_nome=_txt(r, "xNome"),
        emitente_ie=_txt(r, "IE"), tipo_operacao=_txt(r, "tpNF"), data_emissao=_data(_txt(r, "dhEmi")),
        valor_total=_dec(_txt(r, "vNF")), protocolo=_txt(r, "nProt"), autorizada_em=_data(_txt(r, "dhRecbto")),
        situacao_resumo=_txt(r, "cSitNFe"), modelo=chave[20:22], serie=str(int(chave[22:25])),
        numero=str(int(chave[25:34])),
    )


def _completa(r) -> NotaEntrada:
    nfe = r if _local(r) == "NFe" else _filho(r, "NFe")
    inf = _filho(nfe, "infNFe")
    if inf is None:
        raise XmlNfeInvalido("NF-e sem infNFe.")
    chave = (inf.get("Id") or "").removeprefix("NFe") or _txt(r, "protNFe", "infProt", "chNFe")
    ide, emit, dest = _filho(inf, "ide"), _filho(inf, "emit"), _filho(inf, "dest")
    tot = _filho(inf, "total", "ICMSTot")
    ibscbs = _filho(inf, "total", "IBSCBSTot")
    prot = _filho(r, "protNFe", "infProt")
    return NotaEntrada(
        chave=chave, completa=True,
        emitente_doc=_doc(emit), emitente_nome=_txt(emit, "xNome"), emitente_ie=_txt(emit, "IE"),
        emitente_uf=_txt(emit, "enderEmit", "UF"),
        destinatario_doc=_doc(dest), destinatario_nome=_txt(dest, "xNome"),
        numero=_txt(ide, "nNF"), serie=_txt(ide, "serie"), modelo=_txt(ide, "mod"), natureza=_txt(ide, "natOp"),
        tipo_operacao=_txt(ide, "tpNF"), data_emissao=_data(_txt(ide, "dhEmi")),
        valor_total=_dec(_txt(tot, "vNF")), valor_produtos=_dec(_txt(tot, "vProd")),
        valor_icms=_dec(_txt(tot, "vICMS")), valor_icms_st=_dec(_txt(tot, "vST")), valor_ipi=_dec(_txt(tot, "vIPI")),
        valor_frete=_dec(_txt(tot, "vFrete")), valor_desconto=_dec(_txt(tot, "vDesc")),
        valor_ibs=_dec(_txt(ibscbs, "gIBS", "vIBS")), valor_cbs=_dec(_txt(ibscbs, "gCBS", "vCBS")),
        protocolo=_txt(prot, "nProt"), autorizada_em=_data(_txt(prot, "dhRecbto")),
    )


def _res_evento(r) -> EventoEntrada:
    codigo = _txt(r, "tpEvento") or ""
    return EventoEntrada(
        chave=_txt(r, "chNFe") or "", codigo=codigo, descricao=_txt(r, "xEvento") or DESCRICOES.get(codigo, codigo),
        sequencia=int(_txt(r, "nSeqEvento") or 1), data_evento=_data(_txt(r, "dhEvento")), autor_doc=_doc(r),
        protocolo=_txt(r, "nProt"),
    )


def _proc_evento(r) -> EventoEntrada:
    inf = _filho(_filho(r, "evento") if _local(r) == "procEventoNFe" else r, "infEvento")
    if inf is None:
        raise XmlNfeInvalido("Evento sem infEvento.")
    codigo = _txt(inf, "tpEvento") or ""
    ret = _filho(r, "retEvento", "infEvento")
    return EventoEntrada(
        chave=_txt(inf, "chNFe") or "", codigo=codigo,
        descricao=_txt(inf, "detEvento", "descEvento") or DESCRICOES.get(codigo, codigo),
        sequencia=int(_txt(inf, "nSeqEvento") or 1), data_evento=_data(_txt(inf, "dhEvento")), autor_doc=_doc(inf),
        protocolo=_txt(ret, "nProt"),
    )


def situacao(resumo: str | None, eventos: list[str]) -> str:
    """Situação pela chave, só pelos eventos (o cancelamento chega como evento 110111). A única exceção é a
    denegação, que não tem evento: vem do cSitNFe=2 do resumo."""
    if any(c in CANCELAMENTO for c in eventos):
        return "cancelada"
    if resumo == "2":
        return "denegada"
    return "autorizada"


def manifestacao(eventos: list[str]) -> str | None:
    """Última manifestação do destinatário em ordem de chegada (a conclusiva vale mais que a ciência)."""
    conclusivas = [c for c in eventos if c in CONCLUSIVAS]
    if conclusivas:
        return conclusivas[-1]
    return "210210" if "210210" in eventos else None
