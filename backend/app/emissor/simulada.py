"""Sefin Nacional simulada, só para as contas de demonstração (`escritorio.demonstracao`).

A nota é montada, assinada e validada pelo caminho normal do emissor; só o envio para em um transporte
local (httpx.MockTransport), que devolve uma NFS-e fictícia com a própria DPS dentro. Nada sai do servidor.
"""
from __future__ import annotations

import base64
import gzip
import json
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
from lxml import etree

from .sefin import ClienteSefin

NS = "http://www.sped.fazenda.gov.br/nfse"
N = {"n": NS}
BRASILIA = timezone(timedelta(hours=-3))


def _dec(raiz, caminho: str) -> Decimal:
    t = raiz.findtext(caminho, namespaces=N)
    try:
        return Decimal(t) if t else Decimal("0")
    except Exception:  # noqa: BLE001
        return Decimal("0")


def _nfse(chave: str, numero: int, dps: etree._Element) -> bytes:
    inf = dps[0]
    prest = inf.findtext("n:prest/n:CNPJ", namespaces=N) or inf.findtext("n:prest/n:CPF", namespaces=N) or ""
    nome = inf.findtext("n:prest/n:xNome", namespaces=N) or "PRESTADOR DE DEMONSTRACAO"
    v = _dec(inf, ".//n:vServPrest/n:vServ")
    ret = sum((_dec(inf, f".//n:{t}") for t in ("vRetIRRF", "vRetCSLL", "vRetCP")), Decimal("0"))
    if (inf.findtext(".//n:tpRetPisCofins", namespaces=N) or "2") != "2":
        ret += _dec(inf, ".//n:vPis") + _dec(inf, ".//n:vCofins")
    iss_retido = inf.findtext(".//n:tpRetISSQN", namespaces=N) == "2"
    aliq = _dec(inf, ".//n:pAliq")
    # Materiais da obra (vDR ou vAjusteBCISSQN, ou a soma dos documentos) saem só da base do ISS
    ded = (_dec(inf, ".//n:vDedRed/n:vDR") + _dec(inf, ".//n:vAjusteBCISSQN")
           + sum((Decimal(t) for t in inf.xpath(".//n:vDeducaoReducao/text() | .//n:vAjusteAplic/text()", namespaces=N)),
                 Decimal("0")))
    bc = v - _dec(inf, ".//n:vDescIncond") - ded
    iss = (bc * aliq / 100).quantize(Decimal("0.01")) if aliq else Decimal("0.00")
    liq = v - _dec(inf, ".//n:vDescIncond") - ret - (iss if iss_retido else Decimal("0"))
    dh = datetime.now(BRASILIA).replace(microsecond=0).isoformat()
    corpo = etree.tostring(dps, encoding="unicode")
    xml = (f'<?xml version="1.0" encoding="utf-8"?><NFSe versao="1.01" xmlns="{NS}"><infNFSe Id="NFS{chave}">'
           f"<xLocEmi>Demonstração</xLocEmi><xLocPrestacao>Demonstração</xLocPrestacao><nNFSe>{numero}</nNFSe>"
           f"<cLocIncid>5300108</cLocIncid><xLocIncid>Brasília</xLocIncid><xTribNac>Serviço de demonstração</xTribNac>"
           f"<verAplic>Contask-Demonstracao</verAplic><ambGer>2</ambGer><tpEmis>1</tpEmis><procEmi>1</procEmi>"
           f"<cStat>100</cStat><dhProc>{dh}</dhProc><nDFSe>{numero}</nDFSe>"
           f"<emit><CNPJ>{prest}</CNPJ><xNome>{nome}</xNome></emit>"
           f"<valores>{f'<vCalcDR>{ded:.2f}</vCalcDR>' if ded else ''}<vBC>{bc:.2f}</vBC><pAliqAplic>{aliq:.2f}</pAliqAplic><vISSQN>{iss:.2f}</vISSQN>"
           f"<vTotalRet>{ret:.2f}</vTotalRet><vLiq>{liq:.2f}</vLiq></valores>{corpo}</infNFSe></NFSe>")
    return xml.encode("utf-8")


def _evento(chave: str, codigo: str = "101101") -> bytes:
    dh = datetime.now(BRASILIA).replace(microsecond=0).isoformat()
    return (f'<?xml version="1.0" encoding="utf-8"?><evento versao="1.01" xmlns="{NS}"><infEvento Id="EVT{chave}{codigo}001">'
            f"<nSeqEvento>1</nSeqEvento><dhProc>{dh}</dhProc><pedRegEvento versao=\"1.01\"><infPedReg Id=\"PRE{chave}{codigo}\">"
            f"<dhEvento>{dh}</dhEvento><chNFSe>{chave}</chNFSe><e{codigo}><xDesc>Cancelamento de NFS-e</xDesc></e{codigo}>"
            f"</infPedReg></pedRegEvento></infEvento></evento>").encode("utf-8")


def _gz(b: bytes) -> str:
    return base64.b64encode(gzip.compress(b)).decode()


class SefinDemonstracao:
    """Responde como a Sefin: emite, devolve a nota, registra o cancelamento. Guarda as notas em memória."""

    def __init__(self) -> None:
        self.por_dps: dict[str, str] = {}
        self.notas: dict[str, bytes] = {}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        caminho = req.url.path
        if req.method == "POST" and caminho.endswith("/nfse"):
            dps = etree.fromstring(gzip.decompress(base64.b64decode(json.loads(req.content)["dpsXmlGZipB64"])))
            inf = dps[0]
            id_dps = inf.get("Id") or secrets.token_hex(8)
            if id_dps in self.por_dps:
                return httpx.Response(400, json={"erros": [{"Codigo": "E0014", "Descricao": "DPS já gerou NFS-e."}]})
            prest = (inf.findtext("n:prest/n:CNPJ", namespaces=N) or "").rjust(14, "0")[:14]
            numero = int(inf.findtext("n:nDPS", namespaces=N) or "1")
            chave = f"530010822{prest}{secrets.randbelow(10**12):012d}{numero:015d}"[:50]
            self.por_dps[id_dps] = chave
            self.notas[chave] = _nfse(chave, numero, dps)
            return httpx.Response(201, json={"chaveAcesso": chave, "nfseXmlGZipB64": _gz(self.notas[chave])})
        if req.method == "GET" and "/dps/" in caminho:
            chave = self.por_dps.get(caminho.rsplit("/", 1)[1])
            return httpx.Response(200, json={"chaveAcesso": chave}) if chave else httpx.Response(404, json={"erro": {"codigo": "E404"}})
        if req.method == "GET" and "/eventos/" in caminho:
            return httpx.Response(404, json={"erro": {"codigo": "E404"}})
        if req.method == "GET" and "/nfse/" in caminho:
            xml = self.notas.get(caminho.rsplit("/", 1)[1])
            return httpx.Response(200, json={"nfseXmlGZipB64": _gz(xml)}) if xml else httpx.Response(404, json={"erro": {"codigo": "E404"}})
        if req.method == "POST" and caminho.endswith("/eventos"):
            return httpx.Response(201, json={"eventoXmlGZipB64": _gz(_evento(caminho.split("/")[-2]))})
        return httpx.Response(404, json={"erro": {"codigo": "E404"}})


_SEFIN = SefinDemonstracao()


def cliente(ambiente: int) -> ClienteSefin:
    return ClienteSefin(ambiente=ambiente, transport=httpx.MockTransport(_SEFIN))
