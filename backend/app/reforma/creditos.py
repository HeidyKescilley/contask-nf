"""Monitor de créditos (prévia): CBS e IBS destacados nas compras, por fornecedor.

Na apuração assistida (a partir de 2027), o crédito de quem compra só é liberado quando o fornecedor paga o
débito daquela nota. A Receita está liberando as APIs da CBS (débitos, créditos, pagamentos) em produção
restrita; quando estiverem estáveis, este monitor passa a mostrar o crédito apropriado e o parado por nota.
Até lá, mostra o que já dá para saber pelas notas que o Contask tem:
- quanto de CBS e IBS cada fornecedor destacou (o crédito que depende dele);
- quem ainda não destaca o IBS/CBS nas notas de 2026 (sinal de que pode não estar pronto para 2027);
- a nota do Check-up de fornecedor, quando já foi feito.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import config
from app.models import Empresa, FornecedorCheckup, NfeEntrada, Nota
from app.reforma.fornecedor import situacao_atual

ESTADO_API = ("As APIs da apuração assistida da CBS estão em produção restrita na Receita. Quando forem liberadas, "
              "o monitor mostra aqui o crédito já liberado e o parado por fornecedor.")
MAX_XML_NFSE = 600
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def _valor_tag(xml: bytes, nome: str) -> Decimal:
    try:
        raiz = etree.fromstring(xml, _PARSER)
    except etree.XMLSyntaxError:
        return Decimal("0")
    for el in raiz.iter():
        if isinstance(el.tag, str) and etree.QName(el).localname == nome and (el.text or "").strip():
            try:
                return Decimal(el.text.strip())
            except ArithmeticError:
                return Decimal("0")
    return Decimal("0")


def resumo(db: Session, escritorio_id: int, empresa_id: int | None, inicio: date, fim: date) -> dict:
    empresas = list(db.scalars(select(Empresa).where(Empresa.escritorio_id == escritorio_id, Empresa.ativa.is_(True))))
    if empresa_id:
        empresas = [e for e in empresas if e.id == empresa_id]
    ids = [e.id for e in empresas]
    por: dict[str, dict] = defaultdict(lambda: {"notas": 0, "valor": 0.0, "cbs": 0.0, "ibs": 0.0, "sem_destaque": 0,
                                                 "nome": None})
    total_notas = 0
    for n in db.scalars(select(NfeEntrada).where(NfeEntrada.empresa_id.in_(ids), NfeEntrada.situacao == "autorizada")):
        if n.data_emissao is None or not inicio <= n.data_emissao.date() <= fim or not n.emitente_doc:
            continue
        x = por[n.emitente_doc]
        x["nome"] = x["nome"] or n.emitente_nome
        x["notas"] += 1
        total_notas += 1
        x["valor"] += float(n.valor_total or 0)
        x["cbs"] += float(n.valor_cbs or 0)
        x["ibs"] += float(n.valor_ibs or 0)
        if n.completa and not (n.valor_cbs or n.valor_ibs):
            x["sem_destaque"] += 1
    lidas = 0
    for n in db.scalars(select(Nota).where(Nota.empresa_id.in_(ids), Nota.papel == "tomada", Nota.status == "autorizada")):
        dia = n.competencia or (n.data_emissao.date() if n.data_emissao else None)
        if dia is None or not inicio <= dia <= fim or not n.prestador_doc:
            continue
        x = por[n.prestador_doc]
        x["nome"] = x["nome"] or n.emitente_nome
        x["notas"] += 1
        total_notas += 1
        x["valor"] += float(n.valor_servico or 0)
        if n.xml_path and lidas < MAX_XML_NFSE:
            p = config().dados_dir / n.xml_path
            if p.is_file():
                lidas += 1
                xml = p.read_bytes()
                cbs, ibs = _valor_tag(xml, "vCBS"), _valor_tag(xml, "vIBSTot") or _valor_tag(xml, "vIBS")
                x["cbs"] += float(cbs)
                x["ibs"] += float(ibs)
                if not (cbs or ibs):
                    x["sem_destaque"] += 1
    checkups = {c.cnpj: c for c in db.scalars(select(FornecedorCheckup).where(
        FornecedorCheckup.escritorio_id == escritorio_id, FornecedorCheckup.cnpj.in_(list(por))))}
    fornecedores = []
    for doc, x in por.items():
        c = checkups.get(doc)
        nota, letra = situacao_atual(c) if c else (None, None)
        fornecedores.append({"cnpj": doc, "nome": x["nome"], "notas": x["notas"], "valor": round(x["valor"], 2),
                             "cbs": round(x["cbs"], 2), "ibs": round(x["ibs"], 2), "sem_destaque": x["sem_destaque"],
                             "faixa": letra, "nota": nota,
                             "checkup_id": c.id if c else None})
    fornecedores.sort(key=lambda f: (-(f["cbs"] + f["ibs"]), -f["valor"]))
    credito = sum(f["cbs"] + f["ibs"] for f in fornecedores)
    risco = sum(f["cbs"] + f["ibs"] for f in fornecedores if f["faixa"] in ("D", "E"))
    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()}, "estado_api": ESTADO_API,
        "totais": {"notas": total_notas, "fornecedores": len(fornecedores), "credito_destacado": round(credito, 2),
                   "cbs": round(sum(f["cbs"] for f in fornecedores), 2), "ibs": round(sum(f["ibs"] for f in fornecedores), 2),
                   "credito_em_risco": round(risco, 2),
                   "fornecedores_sem_destaque": sum(1 for f in fornecedores if f["sem_destaque"] and f["sem_destaque"] == f["notas"]),
                   "sem_checkup": sum(1 for f in fornecedores if f["faixa"] is None)},
        "fornecedores": fornecedores[:300],
    }
