"""RPS da Prefeitura de São Paulo, leiaute versão 2 (Reforma Tributária 2026), manual 3.3.9 seção 4.3.2.

A Prefeitura transforma o RPS em NFS-e na hora (EnvioLoteRPS síncrono, um RPS por lote). Duas assinaturas:
a do RPS (texto de posições fixas, RSA-SHA1, na tag Assinatura) e a da mensagem inteira (soap.assinar).
O número do RPS é do contribuinte (série e número do Contask); a Prefeitura recusa RPS repetido.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

from .mensagens import MUNICIPIO
from .soap import NS

VERSAO = 2
TIPO_RPS = "RPS"
# Tributação do RPS (a partir de 23/02/2015)
TRIBUTADO_SP, TRIBUTADO_FORA, EXPORTACAO = "T", "F", "P"


class RpsInvalido(ValueError):
    """Mensagem para o usuário: nada foi enviado."""


@dataclass
class TomadorSP:
    documento: str | None = None          # CPF ou CNPJ, só dígitos
    nome: str | None = None
    inscricao_municipal: str | None = None  # só de tomador estabelecido em São Paulo (CCM)
    email: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cod_municipio: str | None = None
    uf: str | None = None
    cep: str | None = None
    nif: str | None = None               # tomador no exterior
    nao_nif: str | None = None


@dataclass
class RpsSP:
    inscricao_prestador: str
    serie: str
    numero: int
    emissao: date
    codigo_servico: str                   # código de serviço da lista de São Paulo (até 5 dígitos)
    aliquota: Decimal                     # em %, ex.: 5 ou 2.9
    valor: Decimal
    discriminacao: str
    nbs: str
    tributacao: str = TRIBUTADO_SP
    deducoes: Decimal = Decimal("0")
    iss_retido: bool = False
    pis: Decimal = Decimal("0")
    cofins: Decimal = Decimal("0")
    inss: Decimal = Decimal("0")
    ir: Decimal = Decimal("0")
    csll: Decimal = Decimal("0")
    tomador: TomadorSP | None = None
    cod_municipio_prestacao: str = MUNICIPIO
    pais_prestacao: str | None = None     # serviço prestado fora do país
    # IBS/CBS (obrigatório na versão 2, conferido na produção): cIndOp e cClassTrib; indFinal 0/1
    cindop: str | None = None
    cclasstrib: str | None = None
    ind_final: str = "0"
    extras: dict = field(default_factory=dict)


def _digitos(v: str | None) -> str:
    return "".join(c for c in (v or "") if c.isdigit())


def _valor(v: Decimal) -> str:
    """tpValor: ponto decimal, sem zeros à direita desnecessários (ex.: 20500, 10.5, 0)."""
    q = Decimal(v).quantize(Decimal("0.01"), ROUND_HALF_UP)
    s = format(q.normalize(), "f")
    return "0" if s in ("-0", "") else s


def _aliquota(pct: Decimal) -> str:
    """Fração com até 4 casas (2,9% -> 0.029). A Prefeitura adota a alíquota vigente do código se for outra."""
    s = format((Decimal(pct) / 100).quantize(Decimal("0.0001"), ROUND_HALF_UP).normalize(), "f")
    return "0" if Decimal(s) == 0 else s


def _centavos15(v: Decimal) -> str:
    return str(int((Decimal(v) * 100).quantize(Decimal("1"), ROUND_HALF_UP))).zfill(15)


def texto_assinatura(r: RpsSP) -> str:
    """Cadeia de posições fixas da assinatura do RPS, versão 2 (manual 4.3.2, sem intermediário)."""
    t = r.tomador
    doc = _digitos(t.documento) if t else ""
    if t and (t.nif or t.nao_nif):
        ind, num = "4", "0" * 14
    elif len(doc) == 11:
        ind, num = "1", doc.zfill(14)
    elif len(doc) == 14:
        ind, num = "2", doc
    else:
        ind, num = "3", "0" * 14
    s = (_digitos(r.inscricao_prestador).zfill(12) + r.serie.ljust(5)[:5] + str(r.numero).zfill(12)
         + r.emissao.strftime("%Y%m%d") + r.tributacao + "N" + ("S" if r.iss_retido else "N")
         + _centavos15(r.valor) + _centavos15(r.deducoes) + _digitos(r.codigo_servico).zfill(5) + ind + num)
    if ind == "4":
        s += (t.nif or t.nao_nif or "").strip()
    return s


def assinar_rps(r: RpsSP, chave) -> str:
    return base64.b64encode(chave.sign(texto_assinatura(r).encode("ascii"), padding.PKCS1v15(),
                                       hashes.SHA1())).decode()


def validar(r: RpsSP) -> None:
    if not _digitos(r.inscricao_prestador):
        raise RpsInvalido("Informe a inscrição municipal (CCM) da empresa nos dados do prestador.")
    cod = _digitos(r.codigo_servico)
    if not cod or len(cod) > 5:
        raise RpsInvalido("Informe o código de serviço da Prefeitura de São Paulo (até 5 dígitos) no serviço.")
    if not (Decimal("0") <= r.aliquota <= Decimal("5")):
        raise RpsInvalido("A alíquota do ISS em São Paulo vai de 0% a 5%.")
    if r.valor <= 0:
        raise RpsInvalido("Informe o valor do serviço.")
    if not _digitos(r.nbs):
        raise RpsInvalido("Informe o código NBS do serviço: a Prefeitura de São Paulo exige no leiaute novo.")
    if not (r.discriminacao or "").strip():
        raise RpsInvalido("Informe a descrição do serviço.")
    if len(r.discriminacao) > 2000:
        raise RpsInvalido("A descrição do serviço passa de 2.000 caracteres, o limite da Prefeitura de São Paulo.")
    if not (r.cindop and r.cclasstrib):
        raise RpsInvalido("Informe o cIndOp e o cClassTrib do serviço: o grupo IBS/CBS é obrigatório no leiaute novo da "
                          "Prefeitura de São Paulo.")
    if r.serie != r.serie.strip() or not r.serie or len(r.serie) > 5:
        raise RpsInvalido("A série do RPS tem de ter de 1 a 5 caracteres, sem espaços.")


def _sub(pai, nome: str, texto) -> None:
    if texto is not None and str(texto) != "":
        etree.SubElement(pai, nome).text = str(texto)


def _cpfcnpj(pai, nome: str, numero: str) -> None:
    g = etree.SubElement(pai, nome)
    etree.SubElement(g, "CNPJ" if len(numero) == 14 else "CPF").text = numero


def _tomador(rps, t: TomadorSP) -> None:
    doc = _digitos(t.documento)
    if t.nif or t.nao_nif:
        g = etree.SubElement(rps, "CPFCNPJTomador")
        if t.nif:
            etree.SubElement(g, "NIF").text = t.nif.strip()
        else:
            etree.SubElement(g, "NaoNIF").text = t.nao_nif
    elif doc:
        _cpfcnpj(rps, "CPFCNPJTomador", doc)
    if t.inscricao_municipal and doc and t.cod_municipio == MUNICIPIO:
        _sub(rps, "InscricaoMunicipalTomador", _digitos(t.inscricao_municipal))
    _sub(rps, "RazaoSocialTomador", (t.nome or "").strip()[:75] or None)
    if any((t.logradouro, t.cep, t.cod_municipio)):
        end = etree.SubElement(rps, "EnderecoTomador")
        _sub(end, "Logradouro", (t.logradouro or "").strip()[:50] or None)
        _sub(end, "NumeroEndereco", (t.numero or "").strip()[:10] or None)
        _sub(end, "ComplementoEndereco", (t.complemento or "").strip()[:30] or None)
        _sub(end, "Bairro", (t.bairro or "").strip()[:30] or None)
        _sub(end, "Cidade", _digitos(t.cod_municipio) or None)
        _sub(end, "UF", (t.uf or "").upper() or None)
        _sub(end, "CEP", _digitos(t.cep) or None)
    _sub(rps, "EmailTomador", (t.email or "").strip()[:75] or None)


def montar_rps(r: RpsSP, chave=None):
    """Elemento <RPS> (sem namespace, como o leiaute pede). Com `chave`, já leva a assinatura do RPS."""
    validar(r)
    rps = etree.Element("RPS")
    etree.SubElement(rps, "Assinatura").text = assinar_rps(r, chave) if chave is not None else ""
    ch = etree.SubElement(rps, "ChaveRPS")
    _sub(ch, "InscricaoPrestador", _digitos(r.inscricao_prestador))
    _sub(ch, "SerieRPS", r.serie)
    _sub(ch, "NumeroRPS", r.numero)
    _sub(rps, "TipoRPS", TIPO_RPS)
    _sub(rps, "DataEmissao", r.emissao.isoformat())
    _sub(rps, "StatusRPS", "N")
    _sub(rps, "TributacaoRPS", r.tributacao)
    _sub(rps, "ValorDeducoes", _valor(r.deducoes))
    _sub(rps, "ValorPIS", _valor(r.pis))
    _sub(rps, "ValorCOFINS", _valor(r.cofins))
    _sub(rps, "ValorINSS", _valor(r.inss))
    _sub(rps, "ValorIR", _valor(r.ir))
    _sub(rps, "ValorCSLL", _valor(r.csll))
    _sub(rps, "CodigoServico", int(_digitos(r.codigo_servico)))
    _sub(rps, "AliquotaServicos", _aliquota(r.aliquota))
    _sub(rps, "ISSRetido", "true" if r.iss_retido else "false")
    if r.tomador is not None:
        _tomador(rps, r.tomador)
    _sub(rps, "Discriminacao", " ".join(r.discriminacao.split()))
    # Complemento da versão 2.0
    _sub(rps, "ValorFinalCobrado", _valor(r.valor))  # a Prefeitura recusa o ValorInicialCobrado (erro 640)
    _sub(rps, "ValorIPI", "0")
    _sub(rps, "ExigibilidadeSuspensa", "0")
    _sub(rps, "NBS", _digitos(r.nbs))
    if r.pais_prestacao:
        _sub(rps, "cPaisPrestacao", r.pais_prestacao)
    else:
        _sub(rps, "cLocPrestacao", _digitos(r.cod_municipio_prestacao) or MUNICIPIO)
    if r.cindop and r.cclasstrib:  # obrigatório na versão 2 (validar)
        ib = etree.SubElement(rps, "IBSCBS")
        _sub(ib, "finNFSe", "0")
        _sub(ib, "indFinal", r.ind_final or "0")
        _sub(ib, "cIndOp", r.cindop)
        _sub(ib, "indDest", "0")  # 0: o destinatário é o próprio tomador
        val = etree.SubElement(ib, "valores")
        trib = etree.SubElement(val, "trib")
        g = etree.SubElement(trib, "gIBSCBS")
        _sub(g, "cClassTrib", r.cclasstrib)
    return rps


def pedido_lote(remetente: str, r: RpsSP, chave=None):
    """PedidoEnvioLoteRPS com um RPS só (transação: tudo ou nada)."""
    raiz = etree.Element(f"{{{NS}}}PedidoEnvioLoteRPS", nsmap={"p1": NS})
    cab = etree.SubElement(raiz, "Cabecalho", Versao=str(VERSAO))
    _cpfcnpj(cab, "CPFCNPJRemetente", _digitos(remetente))
    _sub(cab, "transacao", "true")
    _sub(cab, "dtInicio", r.emissao.isoformat())
    _sub(cab, "dtFim", r.emissao.isoformat())
    _sub(cab, "QtdRPS", 1)
    raiz.append(montar_rps(r, chave))
    return raiz


def pedido_cancelamento(remetente: str, inscricao: str, numero: int, chave):
    """PedidoCancelamentoNFe: assinatura do cancelamento = CCM (8 ou 12 posições) + número da NF-e (12)."""
    raiz = etree.Element(f"{{{NS}}}PedidoCancelamentoNFe", nsmap={"p1": NS})
    cab = etree.SubElement(raiz, "Cabecalho", Versao="1")
    _cpfcnpj(cab, "CPFCNPJRemetente", _digitos(remetente))
    _sub(cab, "transacao", "true")
    det = etree.SubElement(raiz, "Detalhe")
    ch = etree.SubElement(det, "ChaveNFe")
    _sub(ch, "InscricaoPrestador", _digitos(inscricao))
    _sub(ch, "NumeroNFe", numero)
    texto = _digitos(inscricao).zfill(8) + str(numero).zfill(12)
    etree.SubElement(det, "AssinaturaCancelamento").text = base64.b64encode(
        chave.sign(texto.encode("ascii"), padding.PKCS1v15(), hashes.SHA1())).decode()
    return raiz


def chaves_geradas(ret) -> list[dict]:
    """[{inscricao, numero, codigo_verificacao, chave_nacional, serie_rps, numero_rps}] do retorno do lote."""
    from .soap import local, texto
    saida = []
    for g in ret.xml:
        if local(g) != "ChaveNFeRPS":
            continue
        nfe = next((e for e in g if local(e) == "ChaveNFe"), None)
        rps = next((e for e in g if local(e) == "ChaveRPS"), None)
        if nfe is None:
            continue
        saida.append({
            "inscricao": texto(nfe, "InscricaoPrestador"), "numero": int(texto(nfe, "NumeroNFe") or 0),
            "codigo_verificacao": texto(nfe, "CodigoVerificacao"), "chave_nacional": texto(nfe, "ChaveNotaNacional"),
            "serie_rps": texto(rps, "SerieRPS") if rps is not None else None,
            "numero_rps": int(texto(rps, "NumeroRPS") or 0) if rps is not None else None,
        })
    return saida
