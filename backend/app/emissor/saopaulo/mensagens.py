"""Pedidos e leitura das respostas do web service da Prefeitura de São Paulo (manual 3.3.9)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from lxml import etree

from .soap import NS, doc, filhos, local, texto

MUNICIPIO = "3550308"
POR_PAGINA = 50
MAX_DIAS = 31


def _cpfcnpj(pai, nome: str, numero: str) -> None:
    g = etree.SubElement(pai, nome)
    etree.SubElement(g, "CNPJ" if len(numero) == 14 else "CPF").text = numero


def pedido_cnpj(remetente: str, cnpj: str):
    raiz = etree.Element(f"{{{NS}}}PedidoConsultaCNPJ", nsmap={"p1": NS})
    cab = etree.SubElement(raiz, "Cabecalho", Versao="1")
    _cpfcnpj(cab, "CPFCNPJRemetente", remetente)
    _cpfcnpj(raiz, "CNPJContribuinte", cnpj)
    return raiz


def pedido_periodo(remetente: str, cnpj: str, inscricao: str | None, inicio: date, fim: date, pagina: int = 1,
                   versao: int = 1):
    """Mesmo pedido para emitidas (cnpj e CCM do prestador) e recebidas (cnpj do tomador; CCM só se for de SP)."""
    if (fim - inicio).days >= MAX_DIAS:
        raise ValueError("A Prefeitura de São Paulo aceita no máximo 31 dias por consulta.")
    raiz = etree.Element(f"{{{NS}}}PedidoConsultaNFePeriodo", nsmap={"p1": NS})
    cab = etree.SubElement(raiz, "Cabecalho", Versao=str(versao))
    _cpfcnpj(cab, "CPFCNPJRemetente", remetente)
    _cpfcnpj(cab, "CPFCNPJ", cnpj)
    if inscricao:
        etree.SubElement(cab, "Inscricao").text = inscricao
    etree.SubElement(cab, "dtInicio").text = inicio.isoformat()
    etree.SubElement(cab, "dtFim").text = fim.isoformat()
    etree.SubElement(cab, "NumeroPagina").text = str(pagina)
    return raiz


def pedido_nfe(remetente: str, inscricao: str, numero: int, versao: int = 1):
    raiz = etree.Element(f"{{{NS}}}PedidoConsultaNFe", nsmap={"p1": NS})
    cab = etree.SubElement(raiz, "Cabecalho", Versao=str(versao))
    _cpfcnpj(cab, "CPFCNPJRemetente", remetente)
    det = etree.SubElement(raiz, "Detalhe")
    ch = etree.SubElement(det, "ChaveNFe")
    etree.SubElement(ch, "InscricaoPrestador").text = inscricao
    etree.SubElement(ch, "NumeroNFe").text = str(numero)
    return raiz


def pedido_por_rps(remetente: str, inscricao: str, serie: str, numero: int):
    """ConsultaNFe pela chave do RPS: confere se um RPS já virou nota (recuperação depois de falha de rede)."""
    raiz = etree.Element(f"{{{NS}}}PedidoConsultaNFe", nsmap={"p1": NS})
    cab = etree.SubElement(raiz, "Cabecalho", Versao="1")
    _cpfcnpj(cab, "CPFCNPJRemetente", remetente)
    det = etree.SubElement(raiz, "Detalhe")
    ch = etree.SubElement(det, "ChaveRPS")
    etree.SubElement(ch, "InscricaoPrestador").text = "".join(c for c in inscricao if c.isdigit())
    etree.SubElement(ch, "SerieRPS").text = serie
    etree.SubElement(ch, "NumeroRPS").text = str(numero)
    return raiz


def inscricoes(ret) -> list[tuple[str, bool]]:
    """[(CCM, emite NF-e)] do retorno da ConsultaCNPJ."""
    return [(texto(d, "InscricaoMunicipal"), (texto(d, "EmiteNFe") or "").lower() == "true")
            for d in ret.xml if local(d) == "Detalhe"]


@dataclass
class NotaSP:
    inscricao_prestador: str
    numero: int
    codigo_verificacao: str | None
    chave_nacional: str | None
    emissao: datetime
    fato_gerador: datetime | None
    prestador_doc: str | None
    prestador_nome: str | None
    tomador_doc: str | None
    tomador_nome: str | None
    status: str                 # N normal, C cancelada, E extraviada
    cancelamento: str | None
    valor_servicos: Decimal
    valor_iss: Decimal
    iss_retido: bool
    codigo_servico: str | None
    aliquota: Decimal | None
    discriminacao: str | None
    xml: bytes

    @property
    def cancelada(self) -> bool:
        return self.status == "C"


def _dec(v: str | None) -> Decimal:
    try:
        return Decimal(v) if v else Decimal("0")
    except Exception:  # noqa: BLE001
        return Decimal("0")


def _data(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def nota(el) -> NotaSP:
    ch = next(e for e in el if local(e) == "ChaveNFe")
    return NotaSP(
        inscricao_prestador=texto(ch, "InscricaoPrestador") or "",
        numero=int(texto(ch, "NumeroNFe") or texto(ch, "Numero") or 0),
        codigo_verificacao=texto(ch, "CodigoVerificacao"),
        chave_nacional=texto(ch, "ChaveNotaNacional"),
        emissao=_data(texto(el, "DataEmissaoNFe")) or datetime.min,
        fato_gerador=_data(texto(el, "DataFatoGeradorNFe")),
        prestador_doc=doc(el, "CPFCNPJPrestador"),
        prestador_nome=texto(el, "RazaoSocialPrestador"),
        tomador_doc=doc(el, "CPFCNPJTomador"),
        tomador_nome=texto(el, "RazaoSocialTomador"),
        status=texto(el, "StatusNFe") or "N",
        cancelamento=texto(el, "DataCancelamento"),
        valor_servicos=_dec(texto(el, "ValorServicos")),
        valor_iss=_dec(texto(el, "ValorISS")),
        iss_retido=(texto(el, "ISSRetido") or "").lower() == "true",
        codigo_servico=texto(el, "CodigoServico"),
        aliquota=_dec(texto(el, "AliquotaServicos")) if texto(el, "AliquotaServicos") else None,
        discriminacao=texto(el, "Discriminacao"),
        xml=etree.tostring(el, encoding="utf-8"),
    )


def notas(ret) -> list[NotaSP]:
    return [nota(e) for e in filhos(ret.xml) if local(e) == "NFe"]
