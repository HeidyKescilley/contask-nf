"""Leitura de XML de NFS-e e de evento (padrão nacional), com caminhos explícitos (lxml)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from lxml import etree

NS = "http://www.sped.fazenda.gov.br/nfse"
N = {"n": NS}
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_blank_text=False)


class XmlInvalido(ValueError):
    pass


def _raiz(xml: bytes):
    try:
        return etree.fromstring(xml, _PARSER)
    except etree.XMLSyntaxError as e:
        raise XmlInvalido(f"XML malformado: {e}") from None


def _t(el, caminho: str) -> str | None:
    if el is None:
        return None
    r = el.find(caminho, N)
    if r is None or r.text is None:
        return None
    v = r.text.strip()
    return v or None


def _doc(el, grupo: str) -> str | None:
    """CNPJ ou CPF dentro de um grupo (prest, toma, interm, emit)."""
    g = el.find(grupo, N) if el is not None else None
    if g is None:
        return None
    return _t(g, "n:CNPJ") or _t(g, "n:CPF") or _t(g, "n:NIF")


def _dec(v: str | None) -> Decimal | None:
    if v is None:
        return None
    try:
        return Decimal(v)
    except InvalidOperation:
        return None


def _dt(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def _d(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


@dataclass
class DadosNfse:
    chave: str
    numero: str | None
    serie: str | None
    n_dps: str | None
    data_emissao: datetime | None
    competencia: date | None
    data_processamento: datetime | None
    emitente_doc: str | None
    emitente_nome: str | None
    emitente_uf: str | None
    prestador_doc: str | None
    tomador_doc: str | None
    tomador_nome: str | None
    intermediario_doc: str | None
    valor_servico: Decimal | None
    valor_liquido: Decimal | None
    valor_iss: Decimal | None
    municipio: str | None
    c_stat: str | None
    retencoes: dict | None = None  # ret_pis, ret_cofins, ret_csll, ret_irrf, ret_cp, ret_iss (Decimal, 0 se não retido)

    def papel(self, doc_empresa: str) -> str:
        if (self.prestador_doc or self.emitente_doc) == doc_empresa:
            return "prestada"
        if self.tomador_doc == doc_empresa:
            return "tomada"
        if self.intermediario_doc == doc_empresa:
            return "intermediada"
        return "outra"

    @property
    def mes_arquivo(self) -> str:
        ref = self.competencia or (self.data_emissao.date() if self.data_emissao else None) or \
            (self.data_processamento.date() if self.data_processamento else None)
        return ref.strftime("%Y-%m") if ref else "sem-data"


def parse_nfse(xml: bytes) -> DadosNfse:
    raiz = _raiz(xml)
    if etree.QName(raiz).localname != "NFSe":
        raise XmlInvalido(f"Raiz inesperada para NFS-e: {etree.QName(raiz).localname}")
    inf = raiz.find("n:infNFSe", N)
    if inf is None:
        raise XmlInvalido("NFS-e sem infNFSe.")
    chave = re.sub(r"^NFS", "", inf.get("Id") or "")
    if not re.fullmatch(r"\d{50}", chave):
        raise XmlInvalido("Chave de acesso ausente ou inválida em infNFSe/@Id.")
    dps = inf.find("n:DPS/n:infDPS", N)
    emit = inf.find("n:emit", N)
    toma = dps.find("n:toma", N) if dps is not None else None
    return DadosNfse(
        chave=chave,
        numero=_t(inf, "n:nNFSe"),
        serie=_t(dps, "n:serie"),
        n_dps=_t(dps, "n:nDPS"),
        data_emissao=_dt(_t(dps, "n:dhEmi")),
        competencia=_d(_t(dps, "n:dCompet")),
        data_processamento=_dt(_t(inf, "n:dhProc")),
        emitente_doc=_t(emit, "n:CNPJ") or _t(emit, "n:CPF"),
        emitente_nome=_t(emit, "n:xNome"),
        emitente_uf=_t(emit, "n:enderNac/n:UF"),
        prestador_doc=_doc(dps, "n:prest"),
        tomador_doc=_doc(dps, "n:toma"),
        tomador_nome=_t(toma, "n:xNome"),
        intermediario_doc=_doc(dps, "n:interm"),
        valor_servico=_dec(_t(dps, "n:valores/n:vServPrest/n:vServ")),
        valor_liquido=_dec(_t(inf, "n:valores/n:vLiq")),
        valor_iss=_dec(_t(inf, "n:valores/n:vISSQN")),
        municipio=_t(inf, "n:xLocPrestacao"),
        c_stat=_t(inf, "n:cStat"),
        retencoes=retencoes(inf, dps),
    )


# tpRetPisCofins a partir da NT 004: quais contribuições foram retidas (vRetCSLL traz a soma delas)
_RETIDAS = {"3": ("pis", "cofins", "csll"), "4": ("pis", "cofins"), "5": ("pis",), "6": ("cofins",),
            "7": ("cofins", "csll"), "8": ("csll",), "9": ("pis", "csll")}
_PADRAO = {"pis": Decimal("0.65"), "cofins": Decimal("3"), "csll": Decimal("1")}
_ZERO = Decimal("0.00")


def retencoes(inf, dps) -> dict:
    """Valores retidos da nota. Dois leiautes de tpRetPisCofins:
    - v1.00: 1 = PIS/COFINS retidos (vPis, vCofins), 2 = não retidos; vRetCSLL é só a CSLL retida.
    - NT 004: 0 = nada retido; 3 a 9 dizem quais foram retidas e vRetCSLL é a soma de PIS, COFINS e CSLL retidos.
    ISS retido = vISSQN quando tpRetISSQN é 2 (tomador) ou 3 (intermediário)."""
    trib = dps.find("n:valores/n:trib", N) if dps is not None else None
    fed = trib.find("n:tribFed", N) if trib is not None else None
    v = lambda el, c: _dec(_t(el, c)) or _ZERO  # noqa: E731
    tp = _t(fed, "n:piscofins/n:tpRetPisCofins")
    vpis, vcof, vcsll = v(fed, "n:piscofins/n:vPis"), v(fed, "n:piscofins/n:vCofins"), v(fed, "n:vRetCSLL")
    pis = cof = csll = _ZERO
    if tp == "1":
        pis, cof, csll = vpis, vcof, vcsll
    elif tp in _RETIDAS:
        quais = _RETIDAS[tp]
        if (vpis or vcof) and vcsll:
            pis = vpis if "pis" in quais else _ZERO
            cof = vcof if "cofins" in quais else _ZERO
            if "csll" in quais and vcsll < pis + cof:
                csll = vcsll  # emissor (ISSNet e outros) pôs só a CSLL em vRetCSLL, não a soma
            else:
                csll = max(vcsll - pis - cof, _ZERO) if "csll" in quais else _ZERO
            if "csll" not in quais and pis + cof != vcsll:  # soma informada diferente: vale o total retido
                pis, cof = (vcsll, _ZERO) if quais == ("pis",) else (_ZERO, vcsll) if quais == ("cofins",) else (pis, vcsll - pis)
        elif vcsll:  # só a soma: reparte pelas alíquotas padrão (0,65 / 3 / 1)
            peso, acum, partes = sum(_PADRAO[k] for k in quais), _ZERO, {}
            for i, k in enumerate(quais):
                x = vcsll - acum if i == len(quais) - 1 else (vcsll * _PADRAO[k] / peso).quantize(Decimal("0.01"))
                partes[k], acum = x, acum + x
            pis, cof, csll = partes.get("pis", _ZERO), partes.get("cofins", _ZERO), partes.get("csll", _ZERO)
    elif tp != "0":  # "2" (v1.00) ou ausente: só a CSLL retida
        csll = vcsll
    iss = v(inf, "n:valores/n:vISSQN") if _t(trib, "n:tribMun/n:tpRetISSQN") in ("2", "3") else _ZERO
    return {"ret_pis": pis, "ret_cofins": cof, "ret_csll": csll, "ret_irrf": v(fed, "n:vRetIRRF"),
            "ret_cp": v(fed, "n:vRetCP"), "ret_iss": iss}


def email_tomador(xml: bytes) -> str | None:
    """E-mail do tomador informado na DPS (sugestão de destinatário ao enviar a nota)."""
    try:
        raiz = _raiz(xml)
    except XmlInvalido:
        return None
    return _t(raiz, "n:infNFSe/n:DPS/n:infDPS/n:toma/n:email")


@dataclass
class DadosEvento:
    chave: str
    codigo: str | None
    descricao: str | None
    data_evento: datetime | None
    n_seq: str | None

    @property
    def mes_arquivo(self) -> str:
        return self.data_evento.strftime("%Y-%m") if self.data_evento else "sem-data"


def parse_evento(xml: bytes) -> DadosEvento:
    raiz = _raiz(xml)
    if etree.QName(raiz).localname != "evento":
        raise XmlInvalido(f"Raiz inesperada para evento: {etree.QName(raiz).localname}")
    inf = raiz.find("n:infEvento", N)
    ped = inf.find("n:pedRegEvento/n:infPedReg", N) if inf is not None else None
    if ped is None:
        raise XmlInvalido("Evento sem infPedReg.")
    chave = _t(ped, "n:chNFSe")
    if not chave or not re.fullmatch(r"\d{50}", chave):
        raise XmlInvalido("Evento sem chave de acesso (chNFSe).")
    codigo = descricao = None
    for filho in ped:
        nome = etree.QName(filho).localname
        if re.fullmatch(r"e\d{6}", nome):
            codigo, descricao = nome[1:], _t(filho, "n:xDesc")
            break
    if codigo is None:  # reserva: fim do Id (EVT + chave(50) + código(6) + seq(3))
        m = re.fullmatch(r"EVT\d{50}(\d{6})\d{3}", inf.get("Id") or "")
        codigo = m.group(1) if m else None
    return DadosEvento(
        chave=chave, codigo=codigo, descricao=descricao,
        data_evento=_dt(_t(ped, "n:dhEvento")) or _dt(_t(inf, "n:dhProc")),
        n_seq=_t(inf, "n:nSeqEvento"),
    )
