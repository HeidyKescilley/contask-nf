"""Cliente SOAP do Ambiente Nacional da NF-e: NFeDistribuicaoDFe (NT 2014.002) e Ciência da Operação.

Regras do serviço (NT 2014.002 e regras de uso indevido):
- NSU é exclusivo, como no ADN: a próxima chamada usa o ultNSU devolvido. Fim da fila: ultNSU == maxNSU.
- cStat 137 (nenhum documento): esperar 1 hora antes de consultar de novo o mesmo CNPJ.
- cStat 656 (consumo indevido): o CNPJ fica bloqueado por 1 hora; consultar antes zera a contagem.
- Só os últimos 3 meses (90 dias) ficam disponíveis.
- O certificado tem que ter a mesma raiz de CNPJ do interessado (procuração não vale).
- Para o destinatário vem só o resumo (resNFe); o XML completo (procNFe) chega depois da
  Ciência da Operação (evento 210210, não conclusivo), registrada no Ambiente Nacional (cOrgao 91).
"""
from __future__ import annotations

import base64
from xml.sax.saxutils import escape
import gzip
import logging
from pathlib import Path
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import httpx
from lxml import etree

from app.adn.cliente import ssl_context
from app.emissor import assinatura

log = logging.getLogger("contask.sefaz")
CADEIA_EXTRA = Path(__file__).with_name("cadeia_letsencrypt.pem")

NS_NFE = "http://www.portalfiscal.inf.br/nfe"
NS_SOAP12 = "http://www.w3.org/2003/05/soap-envelope"
NS_WS_DIST = "http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe"
NS_WS_EVENTO = "http://www.portalfiscal.inf.br/nfe/wsdl/NFeRecepcaoEvento4"

URLS_DIST = {
    1: "https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx",
    2: "https://hom1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx",
}
URLS_EVENTO = {
    1: "https://www.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
    2: "https://hom1.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
}

# Código IBGE da UF (cUFAutor)
UF_IBGE = {
    "RO": 11, "AC": 12, "AM": 13, "RR": 14, "PA": 15, "AP": 16, "TO": 17, "MA": 21, "PI": 22, "CE": 23,
    "RN": 24, "PB": 25, "PE": 26, "AL": 27, "SE": 28, "BA": 29, "MG": 31, "ES": 32, "RJ": 33, "SP": 35,
    "PR": 41, "SC": 42, "RS": 43, "MS": 50, "MT": 51, "GO": 52, "DF": 53,
}

CIENCIA = "210210"
NAO_REALIZADA = "210240"  # exige a justificativa (xJust, 15 a 255 caracteres)
CONCLUSIVOS = ("210200", "210220", "210240")
DESCRICOES_EVENTO = {
    "210200": "Confirmacao da Operacao",
    "210210": "Ciencia da Operacao",
    "210220": "Desconhecimento da Operacao",
    "210240": "Operacao nao Realizada",
}
# Evento já registrado antes (por nós ou por outro sistema): o efeito desejado já existe
EVENTO_OK = {"135", "136", "573"}

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
ESPERA_SEM_DOCUMENTOS = timedelta(hours=1)


class ErroSefaz(Exception):
    def __init__(self, mensagem: str, c_stat: str | None = None):
        super().__init__(mensagem)
        self.c_stat = c_stat


class ErroCertificadoSefaz(ErroSefaz):
    """TLS recusado ou certificado sem relação com o CNPJ consultado."""


class ConsumoIndevido(ErroSefaz):
    """cStat 656: o CNPJ ficou bloqueado por 1 hora. `ult_nsu` vem na rejeição desde a NT 1.14."""

    def __init__(self, mensagem: str, ult_nsu: int | None):
        super().__init__(mensagem, "656")
        self.ult_nsu = ult_nsu


class ErroTemporarioSefaz(ErroSefaz):
    """Rede ou 5xx: tentar de novo mais tarde, do mesmo NSU."""


@dataclass
class DocZip:
    nsu: int | None  # a consulta pela chave (consChNFe) devolve o documento sem NSU
    schema: str  # resNFe_v1.01.xsd, procNFe_v4.00.xsd, resEvento_v1.01.xsd, procEventoNFe_v1.00.xsd...
    xml: bytes

    @property
    def tipo(self) -> str:
        return self.schema.split("_")[0]


@dataclass
class RetornoDist:
    c_stat: str
    motivo: str
    ult_nsu: int
    max_nsu: int
    documentos: list[DocZip] = field(default_factory=list)

    @property
    def fim(self) -> bool:
        return self.c_stat == "137" or self.ult_nsu >= self.max_nsu


@dataclass
class RetornoEvento:
    c_stat: str
    motivo: str
    protocolo: str | None
    xml: bytes  # retEvento inteiro, para guardar

    @property
    def ok(self) -> bool:
        return self.c_stat in EVENTO_OK


def local(el) -> str:
    return etree.QName(el).localname


def _texto(el, nome: str) -> str | None:
    achado = next((e for e in el.iter() if isinstance(e.tag, str) and local(e) == nome), None)
    return achado.text.strip() if achado is not None and achado.text else None


def _envelope(corpo: bytes) -> bytes:
    # Envelope sem prefixo (namespace padrão): a assinatura do evento usa C14N inclusiva, que leva junto os
    # namespaces dos ancestrais. Com um prefixo soap12 no envelope, o infEvento canonizado dentro do envelope
    # ficaria diferente do assinado e a SEFAZ devolve 297 (assinatura difere do calculado).
    return (b'<?xml version="1.0" encoding="utf-8"?>'
            b'<Envelope xmlns="' + NS_SOAP12.encode() + b'"><Body>'
            + corpo + b"</Body></Envelope>")


def _doc_interessado(doc: str) -> str:
    return f"<CPF>{doc}</CPF>" if len(doc) == 11 else f"<CNPJ>{doc}</CNPJ>"


def pedido_distribuicao(*, ambiente: int, uf: str, doc: str, ult_nsu: int | None = None,
                        chave: str | None = None) -> bytes:
    if chave:
        consulta = f"<consChNFe><chNFe>{chave}</chNFe></consChNFe>"
    else:
        consulta = f"<distNSU><ultNSU>{int(ult_nsu or 0):015d}</ultNSU></distNSU>"
    dist = (f'<distDFeInt xmlns="{NS_NFE}" versao="1.01"><tpAmb>{ambiente}</tpAmb>'
            f"<cUFAutor>{UF_IBGE[uf.upper()]}</cUFAutor>{_doc_interessado(doc)}{consulta}</distDFeInt>")
    return _envelope(f'<nfeDistDFeInteresse xmlns="{NS_WS_DIST}"><nfeDadosMsg>{dist}</nfeDadosMsg>'
                     f"</nfeDistDFeInteresse>".encode())


def ler_distribuicao(conteudo: bytes) -> RetornoDist:
    raiz = etree.fromstring(conteudo, parser=_PARSER)
    ret = next((e for e in raiz.iter() if isinstance(e.tag, str) and local(e) == "retDistDFeInt"), None)
    if ret is None:
        falha = _texto(raiz, "Text") or _texto(raiz, "faultstring")
        raise ErroSefaz(f"A SEFAZ devolveu uma resposta sem retorno de distribuição{': ' + falha if falha else ''}.")
    c_stat = _texto(ret, "cStat") or ""
    motivo = _texto(ret, "xMotivo") or ""
    ult = int(_texto(ret, "ultNSU") or 0)
    if c_stat == "656":
        raise ConsumoIndevido(f"Consumo indevido: {motivo}", ult or None)
    if c_stat not in ("137", "138"):
        raise ErroSefaz(f"{c_stat} - {motivo}", c_stat)
    docs = []
    for dz in (e for e in ret.iter() if isinstance(e.tag, str) and local(e) == "docZip"):
        bruto = base64.b64decode(dz.text or "")
        nsu = dz.get("NSU")
        docs.append(DocZip(nsu=int(nsu) if nsu else None, schema=dz.get("schema") or "", xml=gzip.decompress(bruto)))
    return RetornoDist(c_stat=c_stat, motivo=motivo, ult_nsu=ult, max_nsu=int(_texto(ret, "maxNSU") or 0),
                       documentos=docs)


def _fuso_brasilia(momento: datetime) -> str:
    return momento.astimezone(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00")


def pedido_evento(*, ambiente: int, doc: str, chave: str, tipo: str, chave_privada, cert,
                  momento: datetime | None = None, seq: int = 1, justificativa: str | None = None) -> bytes:
    """envEvento assinado (C14N inclusiva + RSA-SHA1, padrão da NF-e) dentro do envelope SOAP 1.2."""
    id_evento = f"ID{tipo}{chave}{seq:02d}"
    xml = (f'<envEvento xmlns="{NS_NFE}" versao="1.00"><idLote>{secrets.randbelow(10**15)}</idLote>'
           f'<evento versao="1.00"><infEvento Id="{id_evento}"><cOrgao>91</cOrgao><tpAmb>{ambiente}</tpAmb>'
           f"{_doc_interessado(doc)}<chNFe>{chave}</chNFe>"
           f"<dhEvento>{_fuso_brasilia(momento or datetime.now(timezone.utc))}</dhEvento>"
           f"<tpEvento>{tipo}</tpEvento><nSeqEvento>{seq}</nSeqEvento><verEvento>1.00</verEvento>"
           f'<detEvento versao="1.00"><descEvento>{DESCRICOES_EVENTO[tipo]}</descEvento>'
           f"{_just(justificativa) if tipo == NAO_REALIZADA else ''}</detEvento>"
           f"</infEvento></evento></envEvento>")
    env = etree.fromstring(xml.encode(), parser=_PARSER)
    evento = env.find(f"{{{NS_NFE}}}evento")
    assinatura.assinar(evento, evento.find(f"{{{NS_NFE}}}infEvento"), chave_privada, cert, assinatura.ISSNET)
    corpo = etree.tostring(env, encoding="utf-8", xml_declaration=False)
    return _envelope(f'<nfeDadosMsg xmlns="{NS_WS_EVENTO}">'.encode() + corpo + b"</nfeDadosMsg>")


def _just(texto: str | None) -> str:
    t = " ".join((texto or "").split())
    if not 15 <= len(t) <= 255:
        raise ValueError("A justificativa da Operação não Realizada precisa ter de 15 a 255 caracteres.")
    return f"<xJust>{escape(t)}</xJust>"


def ler_evento(conteudo: bytes) -> RetornoEvento:
    raiz = etree.fromstring(conteudo, parser=_PARSER)
    ret_env = next((e for e in raiz.iter() if isinstance(e.tag, str) and local(e) == "retEnvEvento"), None)
    if ret_env is None:
        raise ErroSefaz("A SEFAZ devolveu uma resposta sem retorno de evento.")
    lote = _texto(ret_env, "cStat") or ""
    ret = next((e for e in ret_env.iter() if isinstance(e.tag, str) and local(e) == "retEvento"), None)
    if lote != "128" or ret is None:
        raise ErroSefaz(f"{lote} - {_texto(ret_env, 'xMotivo') or ''}", lote)
    return RetornoEvento(c_stat=_texto(ret, "cStat") or "", motivo=_texto(ret, "xMotivo") or "",
                         protocolo=_texto(ret, "nProt"), xml=etree.tostring(ret, encoding="utf-8"))


class ClienteSefaz:
    def __init__(self, *, ambiente: int, pfx: bytes | None = None, senha: str | None = None,
                 transport: httpx.BaseTransport | None = None, timeout: float = 60.0):
        self.ambiente = ambiente
        kwargs: dict = {"timeout": timeout, "headers": {"User-Agent": "ContaskNF/1.0"}}
        if transport is not None:
            kwargs["transport"] = transport
        else:
            ctx = ssl_context(pfx, senha)
            # O servidor de eventos usa Let's Encrypt e não envia os intermediários: eles vão junto, só para montar a
            # cadeia até a ISRG Root X1 (a verificação continua ligada).
            ctx.load_verify_locations(cafile=str(CADEIA_EXTRA))
            kwargs["verify"] = ctx
        self._http = httpx.Client(**kwargs)
        self._pfx, self._senha = pfx, senha

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._http.close()

    def _post(self, url: str, corpo: bytes, acao: str) -> bytes:
        headers = {"Content-Type": f'application/soap+xml; charset=utf-8; action="{acao}"'}
        try:
            r = self._http.post(url, content=corpo, headers=headers)
        except httpx.ConnectError as e:
            texto = repr(e).upper()
            if any(s in texto for s in ("SSL", "TLS", "CERTIFICATE", "HANDSHAKE")):
                raise ErroCertificadoSefaz("A SEFAZ recusou a conexão com o certificado (TLS).") from None
            raise ErroTemporarioSefaz(f"Sem resposta da SEFAZ ({type(e).__name__}).") from None
        except httpx.TransportError as e:
            raise ErroTemporarioSefaz(f"Sem resposta da SEFAZ ({type(e).__name__}).") from None
        if r.status_code in (401, 403):
            raise ErroCertificadoSefaz(f"A SEFAZ recusou o certificado (HTTP {r.status_code}).")
        if r.status_code >= 500 and b"retDistDFeInt" not in r.content and b"retEnvEvento" not in r.content:
            raise ErroTemporarioSefaz(f"A SEFAZ respondeu com erro temporário (HTTP {r.status_code}).")
        return r.content

    def distribuicao(self, *, uf: str, doc: str, ult_nsu: int | None = None, chave: str | None = None) -> RetornoDist:
        corpo = pedido_distribuicao(ambiente=self.ambiente, uf=uf, doc=doc, ult_nsu=ult_nsu, chave=chave)
        return ler_distribuicao(self._post(URLS_DIST[self.ambiente], corpo, f"{NS_WS_DIST}/nfeDistDFeInteresse"))

    def ciencia(self, *, doc: str, chave: str) -> RetornoEvento:
        """Registra a Ciência da Operação (210210, não conclusiva) para liberar o XML completo."""
        chave_privada, cert = assinatura.carregar_chave(self._pfx, self._senha)
        corpo = pedido_evento(ambiente=self.ambiente, doc=doc, chave=chave, tipo=CIENCIA,
                              chave_privada=chave_privada, cert=cert)
        return ler_evento(self._post(URLS_EVENTO[self.ambiente], corpo, f"{NS_WS_EVENTO}/nfeRecepcaoEvento"))

    def manifestar(self, *, doc: str, chave: str, tipo: str, justificativa: str | None = None) -> RetornoEvento:
        """Manifestação conclusiva do destinatário (confirmação, desconhecimento ou operação não realizada).
        Só a pedido da pessoa, confirmado na tela: nunca automática."""
        if tipo not in CONCLUSIVOS:
            raise ValueError("Manifestação desconhecida.")
        chave_privada, cert = assinatura.carregar_chave(self._pfx, self._senha)
        corpo = pedido_evento(ambiente=self.ambiente, doc=doc, chave=chave, tipo=tipo, chave_privada=chave_privada,
                              cert=cert, justificativa=justificativa)
        return ler_evento(self._post(URLS_EVENTO[self.ambiente], corpo, f"{NS_WS_EVENTO}/nfeRecepcaoEvento"))
