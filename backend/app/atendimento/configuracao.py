"""Configuração do atendimento e acesso à IA própria dele."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import cripto
from app.core import escritorios as regras
from app.models import AtConfig, AtProvedor, AtUso

ESFORCOS = ("low", "medium", "high")


def obter(db: Session) -> AtConfig:
    c = db.get(AtConfig, 1)
    if c is None:
        c = AtConfig(id=1, ligado=False, nome_agente="Luiza", equipe_whatsapp=[], precos={}, pausa_humano_min=120,
                     followup_dias=1, followup_max=3, followup_automatico=False, prospeccao_ligada=False,
                     prospeccao_dia=20, hora_inicio=9, hora_fim=18, so_dias_uteis=True, cobranca_whatsapp=False,
                     respostas_hora=30, tokens_mes=20_000_000)
        db.add(c)
        db.flush()
    return c


def chave(db: Session, provedor: str | None) -> str | None:
    """Chave decifrada, só em memória. Nunca vai para log nem resposta."""
    if not provedor:
        return None
    p = db.get(AtProvedor, provedor)
    if p is None or not p.chave_cifrada:
        return None
    return cripto.decifrar_texto(p.chave_cifrada)


def ia_pronta(db: Session, c: AtConfig | None = None) -> bool:
    c = c or obter(db)
    return bool(c.provedor and c.modelo and chave(db, c.provedor))


def tokens_do_mes(db: Session) -> int:
    from app.core.uso import inicio_do_mes
    return db.scalar(select(func.coalesce(func.sum(AtUso.tokens_entrada + AtUso.tokens_saida), 0))
                     .where(AtUso.criado_em >= inicio_do_mes())) or 0


def no_horario(c: AtConfig, momento: datetime | None = None) -> bool:
    """Envios ativos (prospecção, follow-up, comunicado) só no horário de Brasília configurado."""
    m = (momento or datetime.now(regras.BRASILIA)).astimezone(regras.BRASILIA)
    if c.so_dias_uteis and m.weekday() >= 5:
        return False
    return c.hora_inicio <= m.hour < c.hora_fim


def proximo_horario(c: AtConfig, momento: datetime | None = None) -> datetime:
    """Quando a fila volta a andar: agora, se já está no horário; senão o próximo início do horário."""
    m = (momento or datetime.now(regras.BRASILIA)).astimezone(regras.BRASILIA)
    if no_horario(c, m):
        return m
    d = m.replace(hour=c.hora_inicio, minute=0, second=0, microsecond=0)
    if m.hour >= c.hora_inicio:
        d += timedelta(days=1)
    while c.so_dias_uteis and d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def token_agenda(db: Session, novo: bool = False) -> str:
    """Segredo do link .ics da agenda. `novo` troca o link (o antigo para de funcionar)."""
    c = obter(db)
    if c.agenda_token_cifrado and not novo:
        return cripto.decifrar_texto(c.agenda_token_cifrado)
    t = secrets.token_urlsafe(32)
    c.agenda_token_cifrado = cripto.cifrar_texto(t)
    db.flush()
    return t


def token_webhook(db: Session) -> str:
    """Segredo da URL que a Evolution chama. Criado na primeira vez, guardado cifrado."""
    c = obter(db)
    if c.webhook_token_cifrado:
        return cripto.decifrar_texto(c.webhook_token_cifrado)
    t = secrets.token_urlsafe(32)
    c.webhook_token_cifrado = cripto.cifrar_texto(t)
    db.flush()
    return t
