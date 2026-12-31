"""Cliente SOAP 1.2 da SEFAZ para autorizar, consultar e cancelar NF-e/NFC-e."""
from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from lxml import etree

from app.adn.cliente import ssl_context
from app.emissor import assinatura
from app.nfe.endpoints import ACAO, NS_WSDL, url
from app.sefaz.distribuicao import UF_IBGE

log = logging.getLogger("contask.nfe")
NS = "http://www.portalfiscal.inf.br/nfe"
NS_SOAP12 = "http://www.w3.org/2003/05/soap-envelope"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
BRASILIA = timezone(timedelta(hours=-3))
# Os web services da SEFAZ usam certificado da ICP-Brasil, que não está na lista comum (certifi). As raízes v5, v10,
# v11 e v12 vêm do ITI (acraiz.icpbrasil.gov.br) e entram só para montar a cadeia: a verificação continua ligada.
CADEIA_ICP = Path(__file__).with_name("cadeia_icp_brasil.crt")


class ErroSefazNfe(Exception):
    def __init__(self, mensagem: str, c_stat: str | None = None, temporario: bool = False):
        super().__init__(mensagem)
        self.c_stat = c_stat
        self.temporario = temporario


@dataclass
class RetornoAutorizacao:
    c_stat: str
    motivo: str
    chave: str | None
    protocolo: str | None
    xml_prot: bytes | None
    xml_retorno: bytes

    @property
    def autorizada(self) -> bool:
        return self.c_stat in {"100", "150"}


@dataclass
class RetornoConsulta:
    c_stat: str
    motivo: str
    protocolo: str | None
    xml: bytes

    @property
    def autorizada(self) -> bool:
        return self.c_stat in {"100", "150"}

    @property
    def cancelada(self) -> bool:
        return self.c_stat in {"101", "151", "155"}


@dataclass
class RetornoEvento:
    c_stat: str
    motivo: str
    protocolo: str | None
    xml: bytes

    @property
    def ok(self) -> bool:
        return self.c_stat in {"135", "136", "155"}


def _local(el) -> str:
    return etree.QName(el).localname


def _texto(el, nome: str) -> str | None:
    if el is None:
        return None
    achado = next((e for e in el.iter() if isinstance(e.tag, str) and _local(e) == nome), None)
    return achado.text.strip() if achado is not None and achado.text else None


def _envelope(corpo: bytes) -> bytes:
    return (b'<?xml version="1.0" encoding="utf-8"?>'
            b'<Envelope xmlns="' + NS_SOAP12.encode() + b'"><Body>'
            + corpo + b"</Body></Envelope>")


def _dados_msg(servico: str, xml: bytes) -> bytes:
    ns = NS_WSDL[servico]
    return _envelope(f'<nfeDadosMsg xmlns="{ns}">'.encode() + xml + b"</nfeDadosMsg>")


class ClienteNfe:
    def __init__(self, *, ambiente: int, modelo: int, uf: str, pfx: bytes | None = None,
                 senha: str | None = None, transport: httpx.BaseTransport | None = None,
                 timeout: float = 60.0):
        self.ambiente = ambiente
        self.modelo = modelo
        self.uf = uf.upper()
        kwargs: dict = {"timeout": timeout, "headers": {"User-Agent": "ContaskNF/1.0"}}
        if transport is not None:
            kwargs["transport"] = transport
        else:
            ctx = ssl_context(pfx, senha)
            ctx.load_verify_locations(cafile=str(CADEIA_ICP))
            kwargs["verify"] = ctx
        self._http = httpx.Client(**kwargs)
        self._pfx, self._senha = pfx, senha

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._http.close()

    def _post(self, servico: str, xml: bytes) -> bytes:
        destino = url(self.modelo, self.uf, self.ambiente, servico)
        acao = f"{NS_WSDL[servico]}/{ACAO[servico]}"
        headers = {"Content-Type": f'application/soap+xml; charset=utf-8; action="{acao}"'}
        try:
            r = self._http.post(destino, content=_dados_msg(servico, xml), headers=headers)
        except httpx.ConnectError as e:
            texto = repr(e).upper()
            if any(s in texto for s in ("SSL", "TLS", "CERTIFICATE", "HANDSHAKE")):
                raise ErroSefazNfe("A SEFAZ recusou a conexão com o certificado (TLS).") from None
            raise ErroSefazNfe(f"Sem resposta da SEFAZ ({type(e).__name__}).", temporario=True) from None
        except httpx.TransportError as e:
            raise ErroSefazNfe(f"Sem resposta da SEFAZ ({type(e).__name__}).", temporario=True) from None
        if r.status_code in (401, 403):
            raise ErroSefazNfe(f"A SEFAZ recusou o certificado (HTTP {r.status_code}).")
        if r.status_code >= 500:
            raise ErroSefazNfe(f"A SEFAZ respondeu com erro temporário (HTTP {r.status_code}).", temporario=True)
        return r.content

    def autorizar(self, envi_nfe: bytes) -> RetornoAutorizacao:
        bruto = self._post("autorizacao", envi_nfe)
        raiz = etree.fromstring(bruto, parser=_PARSER)
        ret = next((e for e in raiz.iter() if isinstance(e.tag, str) and _local(e) == "retEnviNFe"), None)
        if ret is None:
            raise ErroSefazNfe("A SEFAZ devolveu uma resposta sem retorno de autorização.", temporario=True)
        lote = _texto(ret, "cStat") or ""
        prot = next((e for e in ret.iter() if isinstance(e.tag, str) and _local(e) == "protNFe"), None)
        inf = next((e for e in (prot.iter() if prot is not None else [])
                    if isinstance(e.tag, str) and _local(e) == "infProt"), None)
        c_stat = _texto(inf, "cStat") or lote
        motivo = _texto(inf, "xMotivo") or _texto(ret, "xMotivo") or ""
        xml_prot = etree.tostring(prot, encoding="utf-8") if prot is not None else None
        return RetornoAutorizacao(c_stat=c_stat, motivo=motivo, chave=_texto(inf, "chNFe"),
                                  protocolo=_texto(inf, "nProt"), xml_prot=xml_prot, xml_retorno=bruto)

    def consultar(self, chave: str) -> RetornoConsulta:
        xml = (f'<consSitNFe xmlns="{NS}" versao="4.00"><tpAmb>{self.ambiente}</tpAmb>'
               f"<xServ>CONSULTAR</xServ><chNFe>{chave}</chNFe></consSitNFe>").encode()
        bruto = self._post("consulta", xml)
        raiz = etree.fromstring(bruto, parser=_PARSER)
        ret = next((e for e in raiz.iter() if isinstance(e.tag, str) and _local(e) == "retConsSitNFe"), None)
        if ret is None:
            raise ErroSefazNfe("A SEFAZ devolveu uma resposta sem retorno de consulta.", temporario=True)
        return RetornoConsulta(c_stat=_texto(ret, "cStat") or "", motivo=_texto(ret, "xMotivo") or "",
                               protocolo=_texto(ret, "nProt"), xml=bruto)

    def cancelar(self, *, chave: str, protocolo: str, justificativa: str, cnpj: str) -> RetornoEvento:
        just = " ".join((justificativa or "").split())
        if not 15 <= len(just) <= 255:
            raise ErroSefazNfe("A justificativa do cancelamento precisa ter de 15 a 255 caracteres.")
        agora = datetime.now(BRASILIA).replace(microsecond=0).isoformat()
        seq = 1
        id_evento = f"ID110111{chave}{seq:02d}"
        xml = (
            f'<envEvento xmlns="{NS}" versao="1.00"><idLote>{secrets.randbelow(10**15)}</idLote>'
            f'<evento versao="1.00"><infEvento Id="{id_evento}">'
            f"<cOrgao>{UF_IBGE[self.uf]}</cOrgao><tpAmb>{self.ambiente}</tpAmb><CNPJ>{cnpj}</CNPJ>"
            f"<chNFe>{chave}</chNFe><dhEvento>{agora}</dhEvento><tpEvento>110111</tpEvento>"
            f"<nSeqEvento>{seq}</nSeqEvento><verEvento>1.00</verEvento>"
            f'<detEvento versao="1.00"><descEvento>Cancelamento</descEvento>'
            f"<nProt>{protocolo}</nProt><xJust>{just}</xJust></detEvento>"
            f"</infEvento></evento></envEvento>"
        )
        env = etree.fromstring(xml.encode(), parser=_PARSER)
        evento = env.find(f"{{{NS}}}evento")
        chave_privada, cert = assinatura.carregar_chave(self._pfx, self._senha)
        assinatura.assinar(evento, evento.find(f"{{{NS}}}infEvento"), chave_privada, cert, assinatura.ISSNET)
        corpo = etree.tostring(env, encoding="utf-8", xml_declaration=False)
        bruto = self._post("evento", corpo)
        raiz = etree.fromstring(bruto, parser=_PARSER)
        ret_env = next((e for e in raiz.iter() if isinstance(e.tag, str) and _local(e) == "retEnvEvento"), None)
        if ret_env is None:
            raise ErroSefazNfe("A SEFAZ devolveu uma resposta sem retorno de evento.", temporario=True)
        ret = next((e for e in ret_env.iter() if isinstance(e.tag, str) and _local(e) == "retEvento"), None)
        inf = next((e for e in (ret.iter() if ret is not None else [])
                    if isinstance(e.tag, str) and _local(e) == "infEvento"), None)
        return RetornoEvento(c_stat=_texto(inf, "cStat") or _texto(ret_env, "cStat") or "",
                             motivo=_texto(inf, "xMotivo") or _texto(ret_env, "xMotivo") or "",
                             protocolo=_texto(inf, "nProt"), xml=bruto)

    def status(self) -> tuple[str, str]:
        xml = (f'<consStatServ xmlns="{NS}" versao="4.00"><tpAmb>{self.ambiente}</tpAmb>'
               f"<cUF>{UF_IBGE[self.uf]}</cUF><xServ>STATUS</xServ></consStatServ>").encode()
        bruto = self._post("status", xml)
        raiz = etree.fromstring(bruto, parser=_PARSER)
        return _texto(raiz, "cStat") or "", _texto(raiz, "xMotivo") or ""
