"""SEFAZ simulada da NF-e/NFC-e: testes e conta de demonstração. Nada sai do servidor."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from lxml import etree

from app.nfe.soap import ClienteNfe

NS = "http://www.portalfiscal.inf.br/nfe"
NS_SOAP = "http://www.w3.org/2003/05/soap-envelope"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True)
BRASILIA = timezone(timedelta(hours=-3))


def _local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _texto(el, nome: str) -> str | None:
    achado = next((e for e in el.iter() if _local(e) == nome), None)
    return achado.text.strip() if achado is not None and achado.text else None


class SefazSimulada:
    def __init__(self):
        self.recebidas: list[bytes] = []
        self.notas: dict[str, dict] = {}  # chave -> {protocolo, xml, cancelada}

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._responder)

    def _responder(self, request: httpx.Request) -> httpx.Response:
        self.recebidas.append(request.content)
        raiz = etree.fromstring(request.content, parser=_PARSER)
        if any(_local(e) == "enviNFe" for e in raiz.iter()):
            return httpx.Response(200, content=self._autorizar(raiz))
        if any(_local(e) == "consSitNFe" for e in raiz.iter()):
            return httpx.Response(200, content=self._consultar(raiz))
        if any(_local(e) == "envEvento" for e in raiz.iter()):
            return httpx.Response(200, content=self._evento(raiz))
        if any(_local(e) == "consStatServ" for e in raiz.iter()):
            xml = (f'<retConsStatServ xmlns="{NS}" versao="4.00"><tpAmb>2</tpAmb><cStat>107</cStat>'
                   f"<xMotivo>Servico em Operacao</xMotivo><cUF>35</cUF></retConsStatServ>")
            return httpx.Response(200, content=self._soap(xml))
        return httpx.Response(500, content=b"servico desconhecido")

    def _soap(self, corpo: str) -> bytes:
        return (f'<?xml version="1.0" encoding="utf-8"?>'
                f'<Envelope xmlns="{NS_SOAP}"><Body>{corpo}</Body></Envelope>').encode()

    def _autorizar(self, raiz) -> bytes:
        inf = next(e for e in raiz.iter() if _local(e) == "infNFe")
        chave = (inf.get("Id") or "")[3:]
        ncm = _texto(inf, "NCM") or ""
        agora = datetime.now(BRASILIA).replace(microsecond=0).isoformat()
        if ncm == "00000000":
            prot = (f'<protNFe versao="4.00"><infProt><tpAmb>2</tpAmb><verAplic>SIM</verAplic>'
                    f"<chNFe>{chave}</chNFe><dhRecbto>{agora}</dhRecbto><cStat>778</cStat>"
                    f"<xMotivo>Rejeicao: NCM inexistente</xMotivo></infProt></protNFe>")
            xml = (f'<retEnviNFe xmlns="{NS}" versao="4.00"><tpAmb>2</tpAmb><cStat>104</cStat>'
                   f"<xMotivo>Lote processado</xMotivo>{prot}</retEnviNFe>")
            return self._soap(xml)
        prot_n = f"{datetime.now(BRASILIA).strftime('%y%m%d')}{len(self.notas)+1:09d}"
        nfe = next(e for e in raiz.iter() if _local(e) == "NFe")
        self.notas[chave] = {"protocolo": prot_n, "xml": etree.tostring(nfe), "cancelada": False}
        prot = (f'<protNFe versao="4.00"><infProt><tpAmb>2</tpAmb><verAplic>SIM</verAplic>'
                f"<chNFe>{chave}</chNFe><dhRecbto>{agora}</dhRecbto><nProt>{prot_n}</nProt>"
                f"<cStat>100</cStat><xMotivo>Autorizado o uso da NF-e</xMotivo></infProt></protNFe>")
        xml = (f'<retEnviNFe xmlns="{NS}" versao="4.00"><tpAmb>2</tpAmb><cStat>104</cStat>'
               f"<xMotivo>Lote processado</xMotivo>{prot}</retEnviNFe>")
        return self._soap(xml)

    def _consultar(self, raiz) -> bytes:
        chave = _texto(raiz, "chNFe") or ""
        nota = self.notas.get(chave)
        if nota is None:
            xml = (f'<retConsSitNFe xmlns="{NS}" versao="4.00"><tpAmb>2</tpAmb><cStat>217</cStat>'
                   f"<xMotivo>NF-e nao consta na base</xMotivo><chNFe>{chave}</chNFe></retConsSitNFe>")
            return self._soap(xml)
        cstat = "101" if nota["cancelada"] else "100"
        motivo = "Cancelamento homologado" if nota["cancelada"] else "Autorizado o uso da NF-e"
        xml = (f'<retConsSitNFe xmlns="{NS}" versao="4.00"><tpAmb>2</tpAmb><cStat>{cstat}</cStat>'
               f"<xMotivo>{motivo}</xMotivo><chNFe>{chave}</chNFe>"
               f"<protNFe><infProt><nProt>{nota['protocolo']}</nProt><cStat>{cstat}</cStat>"
               f"</infProt></protNFe></retConsSitNFe>")
        return self._soap(xml)

    def _evento(self, raiz) -> bytes:
        chave = _texto(raiz, "chNFe") or ""
        nota = self.notas.get(chave)
        agora = datetime.now(BRASILIA).replace(microsecond=0).isoformat()
        if nota is None:
            cstat, motivo = "217", "NF-e nao consta na base"
        else:
            nota["cancelada"] = True
            cstat, motivo = "135", "Evento registrado e vinculado a NF-e"
        xml = (f'<retEnvEvento xmlns="{NS}" versao="1.00"><idLote>1</idLote><tpAmb>2</tpAmb>'
               f"<cStat>128</cStat><xMotivo>Lote de evento processado</xMotivo>"
               f'<retEvento versao="1.00"><infEvento><tpAmb>2</tpAmb><cStat>{cstat}</cStat>'
               f"<xMotivo>{motivo}</xMotivo><chNFe>{chave}</chNFe><tpEvento>110111</tpEvento>"
               f"<nSeqEvento>1</nSeqEvento><dhRegEvento>{agora}</dhRegEvento>"
               f"<nProt>135{chave[-8:]}</nProt></infEvento></retEvento></retEnvEvento>")
        return self._soap(xml)


def cliente(ambiente: int, modelo: int, uf: str, sefaz: SefazSimulada | None = None,
            pfx: bytes | None = None, senha: str | None = None) -> ClienteNfe:
    s = sefaz or SefazSimulada()
    return ClienteNfe(ambiente=ambiente, modelo=modelo, uf=uf, pfx=pfx, senha=senha, transport=s.transporte())
