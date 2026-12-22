"""Conta de demonstração (`escritorio.demonstracao`): dados fictícios para apresentar o sistema.

Nada dela sai do servidor: sem buscas no ADN, na SEFAZ e no ISSNet; a emissão e o cancelamento usam a Sefin
simulada (emissor/simulada.py); sem e-mail a tomadores, sem certidão paga e sem cobrança no Asaas.
A marca só é ligada pelo script `ferramentas/demos/conta_demonstracao.py`.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Empresa, Escritorio

AVISO = "Conta de demonstração: {acao} fica desligado aqui. Os dados são fictícios e nada sai para o governo."


def eh_demonstracao(db: Session, escritorio_id: int | None) -> bool:
    if not escritorio_id:
        return False
    return bool(db.scalar(select(Escritorio.demonstracao).where(Escritorio.id == escritorio_id)))


def empresa_demonstracao(db: Session, empresa_id: int | None) -> bool:
    if not empresa_id:
        return False
    return bool(db.scalar(select(Escritorio.demonstracao).join(Empresa, Empresa.escritorio_id == Escritorio.id)
                          .where(Empresa.id == empresa_id)))


def ids_demonstracao(db: Session) -> set[int]:
    return set(db.scalars(select(Escritorio.id).where(Escritorio.demonstracao.is_(True))))


def exigir_conta_real(db: Session, escritorio_id: int | None, acao: str) -> None:
    if eh_demonstracao(db, escritorio_id):
        raise HTTPException(403, AVISO.format(acao=acao))
