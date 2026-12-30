"""QR Code versão 3 da NFC-e em emissão online (NT 2025.001): chave|3|tpAmb, sem CSC."""
from __future__ import annotations

# URLs de consulta por QR Code. Homologação e produção podem ser o mesmo endereço: o tpAmb distingue.
# AM e MA ficam de fora até a URL oficial trazer o esquema (http/https) confirmado.
QR = {
    "SP": {1: "https://www.nfce.fazenda.sp.gov.br/qrcode",
           2: "https://www.homologacao.nfce.fazenda.sp.gov.br/qrcode"},
    "PR": {1: "http://www.fazenda.pr.gov.br/nfce/qrcode",
           2: "http://www.fazenda.pr.gov.br/nfce/qrcode"},
    "RS": {1: "https://www.sefaz.rs.gov.br/NFCE/NFCE-COM.aspx",
           2: "https://www.sefaz.rs.gov.br/NFCE/NFCE-COM.aspx"},
    "MG": {1: "https://portalsped.fazenda.mg.gov.br/portalnfce/sistema/qrcode.xhtml",
           2: "https://portalsped.fazenda.mg.gov.br/portalnfce/sistema/qrcode.xhtml"},
    "GO": {1: "https://nfe.sefaz.go.gov.br/nfeweb/sites/nfce/danfeNFCe",
           2: "https://nfe.sefaz.go.gov.br/nfeweb/sites/nfce/danfeNFCe"},
    "MS": {1: "http://www.dfe.ms.gov.br/nfce/qrcode",
           2: "http://www.dfe.ms.gov.br/nfce/qrcode"},
    "MT": {1: "http://www.sefaz.mt.gov.br/nfce/consultanfce",
           2: "http://homologacao.sefaz.mt.gov.br/nfce/consultanfce"},
    "DF": {1: "http://www.fazenda.df.gov.br/nfce/qrcode",
           2: "http://www.fazenda.df.gov.br/nfce/qrcode"},
    "RJ": {1: "http://www4.fazenda.rj.gov.br/consultaNFCe/QRCode",
           2: "http://www4.fazenda.rj.gov.br/consultaNFCe/QRCode"},
    "SC": {1: "https://sat.sef.sc.gov.br/nfce/consulta",
           2: "https://hom.sat.sef.sc.gov.br/nfce/consulta"},
    "BA": {1: "http://nfe.sefaz.ba.gov.br/servicos/nfce/qrcode.aspx",
           2: "http://hnfe.sefaz.ba.gov.br/servicos/nfce/qrcode.aspx"},
    "CE": {1: "http://nfce.sefaz.ce.gov.br/pages/ShowNFCe.html",
           2: "http://nfceh.sefaz.ce.gov.br/pages/ShowNFCe.html"},
    "PE": {1: "http://nfce.sefaz.pe.gov.br/nfce-web/consultarNFCe",
           2: "http://nfcehomolog.sefaz.pe.gov.br/nfce-web/consultarNFCe"},
    "ES": {1: "http://app.sefaz.es.gov.br/ConsultaNFCe/qrcode.aspx",
           2: "http://homologacao.sefaz.es.gov.br/ConsultaNFCe/qrcode.aspx"},
}

# Consulta pela chave (urlChave do infNFeSupl)
URL_CHAVE = {
    "SP": {1: "https://www.nfce.fazenda.sp.gov.br/consulta",
           2: "https://www.homologacao.nfce.fazenda.sp.gov.br/consulta"},
    "PR": {1: "http://www.fazenda.pr.gov.br/nfce/consulta",
           2: "http://www.fazenda.pr.gov.br/nfce/consulta"},
    "RS": {1: "https://www.sefaz.rs.gov.br/NFCE/NFCE-COM.aspx",
           2: "https://www.sefaz.rs.gov.br/NFCE/NFCE-COM.aspx"},
}


class QrIndisponivel(ValueError):
    pass


def url_qr(uf: str, ambiente: int) -> str:
    uf = uf.upper()
    if uf not in QR:
        raise QrIndisponivel(f"A NFC-e ainda não tem URL de QR Code cadastrada para {uf}.")
    return QR[uf][ambiente]


def url_chave(uf: str, ambiente: int) -> str:
    uf = uf.upper()
    if uf in URL_CHAVE:
        return URL_CHAVE[uf][ambiente]
    return url_qr(uf, ambiente)


def montar(chave: str, ambiente: int, uf: str) -> str:
    base = url_qr(uf, ambiente)
    sep = "&" if "?" in base else "?"
    if not base.endswith("?") and not base.endswith("&"):
        base = base + sep
    return f"{base}p={chave}|3|{ambiente}"
