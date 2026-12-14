"""Fechamento do mês: painel de todas as empresas, conclusão em lote, relatório e resumo por e-mail."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import fechamento
from app.api.escopo import escritorio_atual
from app.core import email
from app.core.db import sessao
from app.models import Empresa, Escritorio, Fechamento, Usuario

router = APIRouter(prefix="/api/fechamento", tags=["fechamento"])

MES = r"^20\d{2}-(0[1-9]|1[0-2])$"


def _mes(mes: str | None) -> str:
    """Sem mês: o último que terminou. Mês futuro não existe."""
    m = mes or fechamento.mes_anterior(fechamento.hoje())
    if m > fechamento.hoje().strftime("%Y-%m"):
        raise HTTPException(422, "Esse mês ainda não começou.")
    return m


def _resumo(u: Usuario) -> dict:
    return {"frequencia": u.resumo_email, "email": u.email, "disponivel": email.configurado()}


@router.get("")
def painel(request: Request, mes: str | None = Query(None, pattern=MES), db: Session = Depends(sessao),
           esc: int = Depends(escritorio_atual)):
    d = fechamento.montar(db, esc, _mes(mes))
    d["resumo_email"] = _resumo(db.get(Usuario, request.state.usuario.id))
    return d


class Selecao(BaseModel):
    mes: str = Field(pattern=MES)
    empresas: list[int] = Field(min_length=1, max_length=2000)


class Conclusao(Selecao):
    observacao: str | None = Field(None, max_length=500)


def _do_escritorio(db: Session, ids: list[int], esc: int) -> set[int]:
    validas = set(db.scalars(select(Empresa.id).where(Empresa.escritorio_id == esc, Empresa.ativa.is_(True))))
    if not set(ids) <= validas:
        raise HTTPException(404, "Empresa não encontrada.")
    return set(ids)


@router.post("/concluir")
def concluir(c: Conclusao, request: Request, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    ids = _do_escritorio(db, c.empresas, esc)
    mes = _mes(c.mes)
    if fechamento.em_andamento(mes):
        raise HTTPException(409, "O mês ainda não terminou: conclua a partir do dia 1º do mês seguinte.")
    itens = {i["empresa_id"]: i for i in fechamento.montar(db, esc, mes)["empresas"]}
    for eid in ids:
        f = db.get(Fechamento, (eid, mes))
        if f is None:
            f = Fechamento(empresa_id=eid, mes=mes)
            db.add(f)
        f.foto = fechamento.foto(itens[eid])
        f.concluido_em, f.usuario_id = datetime.now(timezone.utc), request.state.usuario.id
        if c.observacao is not None:
            f.observacao = c.observacao.strip() or None
    db.commit()
    return {"concluidas": len(ids)}


@router.post("/reabrir")
def reabrir(r: Selecao, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n = 0
    for eid in _do_escritorio(db, r.empresas, esc):
        f = db.get(Fechamento, (eid, r.mes))
        if f is not None:
            db.delete(f)
            n += 1
    db.commit()
    return {"reabertas": n}


class ResumoEmail(BaseModel):
    frequencia: Literal["diario", "semanal"] | None = None


@router.put("/resumo-email")
def mudar_resumo(r: ResumoEmail, request: Request, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    u = db.get(Usuario, request.state.usuario.id)
    u.resumo_email = r.frequencia
    db.commit()
    return _resumo(u)


@router.get("/relatorio")
def relatorio(mes: str | None = Query(None, pattern=MES), formato: Literal["xlsx", "pdf"] = "xlsx",
              db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.relatorios import fechamento as rel
    m = _mes(mes)
    d = fechamento.montar(db, esc, m)
    nome = db.get(Escritorio, esc).nome
    if formato == "pdf":
        conteudo, tipo = rel.pdf(d, nome), "application/pdf"
    else:
        conteudo, tipo = rel.xlsx(d, nome), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(conteudo, media_type=tipo, headers={
        "Content-Disposition": f'attachment; filename="Fechamento_{m}.{formato}"', "Cache-Control": "no-store"})
