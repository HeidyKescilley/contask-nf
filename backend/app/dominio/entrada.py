"""Decide quais notas entram na fila do Domínio. Não fala com a API."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DominioEmpresa, DominioEnvio, Nota, agora

# Brasília não tem horário de verão desde 2019. Offset fixo evita depender do pacote tzdata.
_FUSO = timezone(timedelta(hours=-3))
_ENVIAVEIS = ("autorizada", "cancelada")


def _dia(quando: datetime) -> date:
    if quando.tzinfo is None:
        quando = quando.replace(tzinfo=timezone.utc)
    return quando.astimezone(_FUSO).date()


def considerar_notas(db: Session, empresa_id: int, chaves: set[str] | None = None) -> int:
    """Cria ou reabre o envio das notas com competência a partir da ativação.

    chaves=None percorre a empresa (usado ao ativar). Um conjunto vazio não faz nada.
    Nota rejeitada, sem competência ou anterior à ativação fica de fora.
    """
    lig = db.get(DominioEmpresa, empresa_id)
    if lig is None or lig.ativada_em is None:
        return 0
    if chaves is not None and not chaves:
        return 0
    dia = _dia(lig.ativada_em)
    q = select(Nota).where(
        Nota.empresa_id == empresa_id,
        Nota.status.in_(_ENVIAVEIS),
        Nota.competencia.is_not(None),
        Nota.competencia >= dia,
    )
    if chaves is not None:
        q = q.where(Nota.chave.in_(chaves))
    n = 0
    for nota in db.scalars(q):
        envio = db.scalar(select(DominioEnvio).where(DominioEnvio.nota_id == nota.id))
        if envio is None:
            db.add(DominioEnvio(empresa_id=empresa_id, nota_id=nota.id, status="pendente", atualizado_em=agora()))
            n += 1
        elif envio.status == "armazenado" and envio.status_nota != nota.status:
            envio.status = "pendente"
            envio.mensagem = None
            envio.atualizado_em = agora()
            n += 1
    return n
