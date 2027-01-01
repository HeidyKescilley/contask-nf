"""NF-e de saída importadas (XML das notas que a empresa emitiu fora do Contask): lista, XML, DANFE e cópia para o
emissor. Ficam separadas das entradas (app.nfe.saidas)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.entradas import SITUACOES, _data, _utc
from app.api.escopo import escritorio_atual, obter_empresa
from app.api.notas import interpretar_valor
from app.core.config import config
from app.core.db import sessao
from app.models import Empresa, NfeSaida

router = APIRouter(prefix="/api", tags=["saidas"])
POR_PAGINA = 50


def _busca(q: str):
    q = q.strip()
    digitos = re.sub(r"\D", "", q)
    if len(digitos) == 44 and digitos == q.replace(" ", ""):
        return NfeSaida.chave == digitos
    conds = []
    valor = interpretar_valor(q)
    if valor is not None:
        conds.append(NfeSaida.valor_total == valor)
    if q.isdigit() and len(q) <= 9:
        conds.append(NfeSaida.numero == (q.lstrip("0") or "0"))
    if len(digitos) >= 8 and digitos == re.sub(r"[.\-/\s]", "", q):
        conds.append(NfeSaida.destinatario_doc.like(f"%{digitos}%"))
    if not q.replace(",", "").replace(".", "").isdigit():
        conds.append(NfeSaida.destinatario_nome.ilike(f"%{q}%"))
    return or_(*conds) if conds else NfeSaida.id == -1


def item(n: NfeSaida) -> dict:
    return {
        "id": n.id, "empresa_id": n.empresa_id, "chave": n.chave, "numero": n.numero, "serie": n.serie,
        "modelo": n.modelo, "destinatario_doc": n.destinatario_doc, "destinatario_nome": n.destinatario_nome,
        "destinatario_uf": n.destinatario_uf, "natureza": n.natureza, "tipo_operacao": n.tipo_operacao,
        "finalidade": n.finalidade, "data_emissao": _utc(n.data_emissao), "valor_total": n.valor_total,
        "valor_icms": n.valor_icms, "valor_ipi": n.valor_ipi, "situacao": n.situacao, "origem": n.origem,
        "protocolo": n.protocolo,
    }


@router.get("/empresas/{empresa_id}/saidas")
def listar(empresa_id: int, q: str = "", inicio: str | None = None, fim: str | None = None, situacao: str = "",
           page: int = Query(1, ge=1), db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    filtros = [NfeSaida.empresa_id == e.id]
    d_ini, d_fim = _data(inicio, "inicio"), _data(fim, "fim")
    if d_ini:
        filtros.append(NfeSaida.data_emissao >= datetime.combine(d_ini, datetime.min.time()))
    if d_fim:
        filtros.append(NfeSaida.data_emissao < datetime.combine(d_fim + timedelta(days=1), datetime.min.time()))
    if situacao:
        if situacao not in SITUACOES:
            raise HTTPException(422, "Situação inválida.")
        filtros.append(NfeSaida.situacao == situacao)
    if q.strip():
        filtros.append(_busca(q))
    total = db.scalar(select(func.count()).select_from(NfeSaida).where(*filtros)) or 0
    valor = db.scalar(select(func.coalesce(func.sum(NfeSaida.valor_total), 0))
                      .where(*filtros, NfeSaida.situacao == "autorizada"))
    canceladas = db.scalar(select(func.count()).select_from(NfeSaida)
                           .where(*filtros, NfeSaida.situacao == "cancelada")) or 0
    linhas = db.scalars(select(NfeSaida).where(*filtros)
                        .order_by(NfeSaida.data_emissao.desc(), NfeSaida.id.desc())
                        .offset((page - 1) * POR_PAGINA).limit(POR_PAGINA)).all()
    return {"total": total, "pagina": page, "por_pagina": POR_PAGINA,
            "totais": {"valor_autorizado": valor or 0, "canceladas": canceladas},
            "itens": [item(n) for n in linhas]}


def obter(db: Session, nota_id: int, esc: int) -> NfeSaida:
    n = db.get(NfeSaida, nota_id)
    e = db.get(Empresa, n.empresa_id) if n else None
    if n is None or e is None or e.escritorio_id != esc:
        raise HTTPException(404, "Nota não encontrada.")
    return n


def arquivo(n: NfeSaida) -> Path:
    if not n.xml_path:
        raise HTTPException(404, "XML não disponível.")
    caminho = (config().dados_dir / n.xml_path).resolve()
    if not caminho.is_relative_to(config().dados_dir.resolve()) or not caminho.is_file():
        raise HTTPException(404, "XML não disponível.")
    return caminho


@router.get("/saidas/{nota_id}")
def detalhe(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n = obter(db, nota_id, esc)
    return {**item(n), "valor_produtos": n.valor_produtos, "valor_icms_st": n.valor_icms_st,
            "valor_frete": n.valor_frete, "valor_desconto": n.valor_desconto}


@router.get("/saidas/{nota_id}/xml")
def baixar_xml(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.core.escritorios import exigir_plano
    exigir_plano(db, esc)
    n = obter(db, nota_id, esc)
    return FileResponse(arquivo(n), media_type="application/xml", filename=f"{n.chave}.xml")


@router.get("/saidas/{nota_id}/danfe")
def danfe(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.nfe import danfe as gerador
    from app.nfe.motor import logo_da_empresa
    n = obter(db, nota_id, esc)
    pdf = gerador.gerar(arquivo(n).read_bytes(), cancelada=n.situacao == "cancelada",
                        logo=logo_da_empresa(n.empresa_id))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="NFe_{n.numero or n.id}.pdf"'})


@router.get("/saidas/{nota_id}/copia")
def copia(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Os dados da nota no formato do emissor, para duplicar: nova nota, com novo número."""
    from app.nfe import saidas
    n = obter(db, nota_id, esc)
    try:
        return {**saidas.copia(arquivo(n).read_bytes()), "empresa_id": n.empresa_id, "origem_numero": n.numero}
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
