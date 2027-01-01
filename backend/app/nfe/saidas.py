"""NF-e de saída importadas: as notas que a empresa emitiu fora do Contask (XML enviado pela pessoa).

Ficam em `nfe_saida`, separadas das notas de entrada: não entram no manifesto, no cálculo do ICMS nem na captura.
Servem para a lista de saídas, para a exportação (prestados/NF-e) e de base para duplicar no emissor (`copia`).
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import config
from app.models import Empresa, NfeSaida
from app.nfe.operacoes import OPERACOES

NS = {"n": "http://www.portalfiscal.inf.br/nfe"}
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
CANCELAMENTO = "110111"


def pasta(empresa: Empresa) -> Path:
    return config().dados_dir / "empresas" / empresa.cnpj / "nfe_saida"


def _gravar(caminho: Path, dados: bytes) -> str:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    tmp.write_bytes(dados)
    tmp.replace(caminho)
    return caminho.relative_to(config().dados_dir).as_posix()


def _raiz(xml: bytes):
    return etree.fromstring(xml, parser=_PARSER)


def _t(el, caminho: str) -> str:
    if el is None:
        return ""
    achado = el.find(caminho, NS)
    return (achado.text or "").strip() if achado is not None and achado.text else ""


def _d(el, caminho: str) -> Decimal | None:
    v = _t(el, caminho)
    try:
        return Decimal(v) if v else None
    except InvalidOperation:
        return None


def gravar(db: Session, empresa: Empresa, lido, dados: bytes) -> str:
    """Guarda a NF-e emitida pela empresa. Devolve "nova", "completada" (já existia sem arquivo) ou "duplicada"."""
    n = db.scalar(select(NfeSaida).where(NfeSaida.empresa_id == empresa.id, NfeSaida.chave == lido.chave))
    if n is not None and n.xml_path:
        return "duplicada"
    estado = "completada" if n is not None else "nova"
    if n is None:
        n = NfeSaida(empresa_id=empresa.id, chave=lido.chave, situacao="autorizada", origem="importada")
        db.add(n)
    for campo in ("destinatario_doc", "numero", "serie", "modelo", "natureza", "tipo_operacao", "data_emissao",
                  "valor_total", "valor_produtos", "valor_icms", "valor_icms_st", "valor_ipi", "valor_frete",
                  "valor_desconto", "protocolo", "autorizada_em"):
        valor = getattr(lido, campo, None)
        if valor is not None:
            setattr(n, campo, valor)
    try:
        inf = _raiz(dados).find(".//n:infNFe", NS)
        dest = inf.find("n:dest", NS) if inf is not None else None
        n.destinatario_nome = (_t(dest, "n:xNome") or None) and _t(dest, "n:xNome")[:200]
        n.destinatario_uf = _t(dest, "n:enderDest/n:UF") or None
        n.finalidade = _t(inf, "n:ide/n:finNFe") or None
    except etree.XMLSyntaxError:
        pass
    n.xml_path = _gravar(pasta(empresa) / f"{lido.chave}.xml", dados)
    db.flush()
    return estado


def aplicar_evento(db: Session, empresas: list[int], ev, dados: bytes) -> bool:
    """Cancelamento (e outros eventos) de NF-e de saída que a empresa já tem. Devolve se achou a nota."""
    notas = db.scalars(select(NfeSaida).where(NfeSaida.chave == ev.chave, NfeSaida.empresa_id.in_(empresas))).all()
    for n in notas:
        empresa = db.get(Empresa, n.empresa_id)
        caminho = _gravar(pasta(empresa) / "eventos" / f"{ev.chave}_{ev.codigo or 'evento'}.xml", dados)
        if ev.codigo == CANCELAMENTO:
            n.situacao = "cancelada"
            n.xml_cancelamento_path = caminho
    return bool(notas)


def _operacao(cfop: str, tipo: str, finalidade: str) -> str | None:
    """Tipo de operação da tela pelo CFOP do primeiro item (a versão interestadual conta igual)."""
    if not cfop:
        return None
    interno = ("5" if cfop[0] in "56" else "1") + cfop[1:]
    for op in OPERACOES:
        if op.cfop == interno or (interno == "5404" and op.cfop == "5405"):
            return op.id
    return None


def copia(xml: bytes) -> dict:
    """Pedido de nota no formato do emissor (o mesmo de `NotaMercadoria`), tirado do XML: destinatário, itens,
    transporte, pagamento e informações. Serve para duplicar a nota; não leva número, chave nem protocolo."""
    inf = _raiz(xml).find(".//n:infNFe", NS)
    if inf is None:
        raise ValueError("O XML não é de NF-e.")
    dest_el = inf.find("n:dest", NS)
    destinatario = None
    if dest_el is not None:
        end = dest_el.find("n:enderDest", NS)
        destinatario = {
            "documento": _t(dest_el, "n:CNPJ") or _t(dest_el, "n:CPF"), "nome": _t(dest_el, "n:xNome"),
            "inscricao_estadual": _t(dest_el, "n:IE") or None, "indicador_ie": _t(dest_el, "n:indIEDest") or None,
            "email": _t(dest_el, "n:email") or None,
            "endereco": None if end is None else {
                "logradouro": _t(end, "n:xLgr"), "numero": _t(end, "n:nro"), "complemento": _t(end, "n:xCpl") or None,
                "bairro": _t(end, "n:xBairro"), "cod_municipio": _t(end, "n:cMun"), "municipio": _t(end, "n:xMun"),
                "uf": _t(end, "n:UF"), "cep": _t(end, "n:CEP")},
        }
    itens = []
    for det in inf.findall("n:det", NS):
        prod = det.find("n:prod", NS)
        icms = det.find("n:imposto/n:ICMS", NS)
        grupo = icms[0] if icms is not None and len(icms) else None
        csosn = _t(grupo, "n:CSOSN")
        ean = _t(prod, "n:cEAN")
        itens.append({
            "codigo": _t(prod, "n:cProd"), "descricao": _t(prod, "n:xProd"), "ncm": _t(prod, "n:NCM"),
            "cest": _t(prod, "n:CEST") or None, "ean": ean if ean and ean != "SEM GTIN" else None,
            "cfop": _t(prod, "n:CFOP"), "unidade": _t(prod, "n:uCom"),
            "quantidade": float(_d(prod, "n:qCom") or 0), "valor_unitario": float(_d(prod, "n:vUnCom") or 0),
            "desconto": float(_d(prod, "n:vDesc") or 0), "origem": _t(grupo, "n:orig") or "0",
            "csosn": csosn if csosn in ("101", "102", "400", "500") else "102",
        })
    transp = inf.find("n:transp", NS)
    transporte = None
    if transp is not None:
        t = transp.find("n:transporta", NS)
        v = transp.find("n:veicTransp", NS)
        vol = transp.find("n:vol", NS)
        transporte = {
            "modalidade": _t(transp, "n:modFrete") or "9",
            "valor_frete": float(_d(inf, "n:total/n:ICMSTot/n:vFrete") or 0) or None,
            "valor_seguro": float(_d(inf, "n:total/n:ICMSTot/n:vSeg") or 0) or None,
            "transportadora": None if t is None else {
                "documento": _t(t, "n:CNPJ") or _t(t, "n:CPF"), "nome": _t(t, "n:xNome"),
                "inscricao_estadual": _t(t, "n:IE") or None, "endereco": _t(t, "n:xEnder") or None,
                "municipio": _t(t, "n:xMun") or None, "uf": _t(t, "n:UF") or None},
            "veiculo": None if v is None else {"placa": _t(v, "n:placa"), "uf": _t(v, "n:UF")},
            "volumes": [] if vol is None else [{
                "quantidade": float(_d(vol, "n:qVol") or 0) or None, "especie": _t(vol, "n:esp") or None,
                "marca": _t(vol, "n:marca") or None, "numeracao": _t(vol, "n:nVol") or None,
                "peso_liquido": float(_d(vol, "n:pesoL") or 0) or None,
                "peso_bruto": float(_d(vol, "n:pesoB") or 0) or None}],
        }
    tipo, finalidade = _t(inf, "n:ide/n:tpNF"), _t(inf, "n:ide/n:finNFe")
    return {
        "natureza": _t(inf, "n:ide/n:natOp") or None,
        "operacao": _operacao(itens[0]["cfop"] if itens else "", tipo, finalidade),
        "destinatario": destinatario,
        "itens": itens,
        "transporte": transporte,
        "pagamento": {"forma": _t(inf, "n:pag/n:detPag/n:tPag") or "01"},
        "informacoes": _t(inf, "n:infAdic/n:infCpl") or None,
        "nfe_referenciada": _t(inf, "n:ide/n:NFref/n:refNFe") or None,
        "finalidade": int(finalidade) if finalidade.isdigit() else None,
        "tipo_operacao": int(tipo) if tipo.isdigit() else None,
    }
