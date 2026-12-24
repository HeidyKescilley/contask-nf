"""Cliente SOAP (mTLS) do web service LoteNFe da Prefeitura de São Paulo.

Manual de utilização 3.3.9 e WSDL de produção (conferido em 24/12/2026, só abre com certificado):
- SOAP 1.1, namespace http://www.prefeitura.sp.gov.br/nfe; cada método recebe <VersaoSchema> (1 ou 2) e
  <MensagemXML> (o XML do pedido como texto) e devolve <RetornoXML> (texto).
- Não há homologação: o TesteEnvioLoteRPS valida tudo e não gera nota.
- O pedido é assinado inteiro (Reference URI=""), XMLDSig envelopada com C14N inclusiva e RSA-SHA1.
- Emissão e cancelamento: só o certificado da própria empresa. Consultas de emitidas, recebidas e lote: também o
  contador cadastrado no perfil da empresa na Prefeitura. O CPF/CNPJ do certificado é o CPFCNPJRemetente.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

from app.adn.cliente import ssl_context
from app.emissor.assinatura import C14N, DS, ENVELOPED, ISSNET, RSA_SHA1, SHA1, carregar_chave

URL = "https://nfews.prefeitura.sp.gov.br/lotenfe.asmx"
NS = "http://www.prefeitura.sp.gov.br/nfe"
NS_SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
# método -> SOAPAction (o do teste não segue o padrão)
ACOES = {
    "EnvioRPS": "envioRPS", "EnvioLoteRPS": "envioLoteRPS", "TesteEnvioLoteRPS": "testeenvio",
    "ConsultaNFe": "consultaNFe", "ConsultaNFeRecebidas": "consultaNFeRecebidas",
    "ConsultaNFeEmitidas": "consultaNFeEmitidas", "ConsultaLote": "consultaLote",
    "ConsultaInformacoesLote": "consultaInformacoesLote", "CancelamentoNFe": "cancelamentoNFe",
    "ConsultaCNPJ": "consultaCNPJ",
}
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True)


class ErroSaoPaulo(Exception):
    """Falha de comunicação (rede, TLS, 5xx, SOAP Fault). O resultado de uma emissão é desconhecido."""


@dataclass
class Retorno:
    xml: etree._Element
    sucesso: bool
    erros: list[dict] = field(default_factory=list)     # [{codigo, descricao}]
    alertas: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.sucesso and not self.erros


def local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def filhos(el) -> list:
    return [c for c in el if isinstance(c.tag, str)]


def texto(el, nome: str) -> str | None:
    """Texto do primeiro descendente com esse nome local (os filhos vêm sem namespace)."""
    for e in el.iter():
        if local(e) == nome:
            return (e.text or "").strip() or None
    return None


def doc(el, nome: str) -> str | None:
    """CPF ou CNPJ dentro de um tpCPFCNPJ."""
    for e in el:
        if local(e) == nome:
            return texto(e, "CNPJ") or texto(e, "CPF")
    return None


def assinar(raiz, chave, cert) -> None:
    """Assinatura envelopada do pedido inteiro (Reference URI=""), C14N inclusiva e RSA-SHA1 (manual 3.2.3)."""
    digest = ISSNET.resumo(etree.tostring(raiz, method="c14n"))
    sig = etree.SubElement(raiz, f"{{{DS}}}Signature", nsmap={None: DS})
    si = etree.SubElement(sig, f"{{{DS}}}SignedInfo")
    etree.SubElement(si, f"{{{DS}}}CanonicalizationMethod", Algorithm=C14N)
    etree.SubElement(si, f"{{{DS}}}SignatureMethod", Algorithm=RSA_SHA1)
    ref = etree.SubElement(si, f"{{{DS}}}Reference", URI="")
    tr = etree.SubElement(ref, f"{{{DS}}}Transforms")
    etree.SubElement(tr, f"{{{DS}}}Transform", Algorithm=ENVELOPED)
    etree.SubElement(tr, f"{{{DS}}}Transform", Algorithm=C14N)
    etree.SubElement(ref, f"{{{DS}}}DigestMethod", Algorithm=SHA1)
    etree.SubElement(ref, f"{{{DS}}}DigestValue").text = digest
    si_c14n = etree.tostring(etree.fromstring(etree.tostring(si)), method="c14n")
    valor = chave.sign(si_c14n, padding.PKCS1v15(), ISSNET.hash())
    etree.SubElement(sig, f"{{{DS}}}SignatureValue").text = base64.b64encode(valor).decode()
    xd = etree.SubElement(etree.SubElement(sig, f"{{{DS}}}KeyInfo"), f"{{{DS}}}X509Data")
    etree.SubElement(xd, f"{{{DS}}}X509Certificate").text = base64.b64encode(
        cert.public_bytes(serialization.Encoding.DER)).decode()


def conferir(raiz) -> bool:
    """Confere a assinatura com a chave pública do próprio XML (usado em testes)."""
    from cryptography import x509
    copia = etree.fromstring(etree.tostring(raiz))
    sig = copia.find(f"{{{DS}}}Signature")
    si = sig.find(f"{{{DS}}}SignedInfo")
    # C14N inclusiva: o SignedInfo leva os namespaces herdados do pedido (lido antes de tirar a assinatura)
    si_c14n = etree.tostring(etree.fromstring(etree.tostring(si)), method="c14n")
    copia.remove(sig)
    if ISSNET.resumo(etree.tostring(copia, method="c14n")) != si.find(f".//{{{DS}}}DigestValue").text:
        return False
    cert = x509.load_der_x509_certificate(base64.b64decode(sig.find(f".//{{{DS}}}X509Certificate").text))
    try:
        cert.public_key().verify(base64.b64decode(sig.find(f"{{{DS}}}SignatureValue").text),
                                 si_c14n, padding.PKCS1v15(), ISSNET.hash())
    except Exception:  # noqa: BLE001
        return False
    return True


def envelope(metodo: str, mensagem: str, versao: int) -> bytes:
    if metodo not in ACOES:
        raise ValueError(f"Método desconhecido da Prefeitura de São Paulo: {metodo}")
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<soap:Envelope xmlns:soap="{NS_SOAP}"><soap:Body>'
        f'<{metodo}Request xmlns="{NS}"><VersaoSchema>{versao}</VersaoSchema>'
        f'<MensagemXML>{escape(mensagem)}</MensagemXML></{metodo}Request>'
        '</soap:Body></soap:Envelope>'
    ).encode("utf-8")


def _eventos(raiz, nome: str) -> list[dict]:
    saida = []
    for g in raiz:
        if local(g) == nome:
            saida.append({"codigo": texto(g, "Codigo"), "descricao": texto(g, "Descricao")})
    return saida


def ler_resposta(corpo: bytes) -> Retorno:
    try:
        env = etree.fromstring(corpo, parser=_PARSER)
    except etree.XMLSyntaxError:
        raise ErroSaoPaulo("Resposta inesperada da Prefeitura de São Paulo (não é XML).") from None
    falha = next((e for e in env.iter() if local(e) == "Fault"), None)
    if falha is not None:
        msg = next((e.text for e in falha.iter() if local(e) in ("faultstring", "Text") and e.text), "SOAP Fault")
        raise ErroSaoPaulo(f"A Prefeitura de São Paulo recusou a chamada: {msg.strip()[:300]}")
    ret = next((e for e in env.iter() if local(e) == "RetornoXML"), None)
    if ret is None or not (ret.text or "").strip():
        raise ErroSaoPaulo("Resposta da Prefeitura de São Paulo sem conteúdo.")
    try:
        dados = etree.fromstring(ret.text.strip().encode("utf-8"), parser=_PARSER)
    except etree.XMLSyntaxError:
        raise ErroSaoPaulo("Resposta da Prefeitura de São Paulo com XML inválido.") from None
    cab = next((e for e in dados if local(e) == "Cabecalho"), None)
    sucesso = (texto(cab, "Sucesso") or "").lower() == "true" if cab is not None else False
    return Retorno(xml=dados, sucesso=sucesso, erros=_eventos(dados, "Erro"), alertas=_eventos(dados, "Alerta"))


class ClienteSaoPaulo:
    """`pfx` e `senha` do certificado de quem transmite (CPFCNPJRemetente)."""

    def __init__(self, *, pfx: bytes | None = None, senha: str | None = None,
                 transport: httpx.BaseTransport | None = None, timeout: float = 90.0, chave=None, cert=None):
        kwargs: dict = {"timeout": timeout, "headers": {"User-Agent": "ContaskNF/1.0"}}
        if transport is not None:
            kwargs["transport"] = transport
        else:
            kwargs["verify"] = ssl_context(pfx, senha)
        self._http = httpx.Client(**kwargs)
        if chave is None and pfx is not None:
            chave, cert = carregar_chave(pfx, senha)
        self._chave, self._cert = chave, cert
        self.ultimo_envio: bytes | None = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._http.close()

    def chamar(self, metodo: str, pedido, *, versao: int = 1) -> Retorno:
        """`pedido` é o elemento raiz do pedido, ainda sem assinatura: é assinado aqui."""
        if self._chave is not None:
            assinar(pedido, self._chave, self._cert)
        mensagem = etree.tostring(pedido, encoding="unicode")
        corpo = envelope(metodo, mensagem, versao)
        self.ultimo_envio = corpo
        headers = {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{NS}/ws/{ACOES[metodo]}"'}
        try:
            r = self._http.post(URL, content=corpo, headers=headers)
        except httpx.TransportError as e:
            raise ErroSaoPaulo(f"Sem resposta da Prefeitura de São Paulo ({type(e).__name__}).") from None
        if r.status_code in (401, 403):
            raise ErroSaoPaulo("A Prefeitura de São Paulo recusou o certificado (HTTP 403). Confira se o "
                               "certificado é ICP-Brasil do tipo A e está dentro da validade.")
        if r.status_code == 429 or (r.status_code >= 500 and b"Fault" not in r.content):
            raise ErroSaoPaulo(f"A Prefeitura de São Paulo respondeu com erro temporário (HTTP {r.status_code}).")
        return ler_resposta(r.content)
