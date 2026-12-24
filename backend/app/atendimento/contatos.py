"""Contatos do atendimento: achar ou criar pelo telefone, identificar conta e lead, e dizer se é cliente."""
from __future__ import annotations

import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import escritorios as regras
from app.models import AtContato, Escritorio, Lead

# Estágios do playbook comercial (docs/agente/PLAYBOOK_COMERCIAL.md)
ETAPAS = {"novo": "Novo", "conversando": "Qualificando", "qualificado": "Qualificado", "convidado": "Convidado",
          "teste": "Em teste", "ativado": "Ativado", "cliente": "Cliente", "frio": "Frio", "perdido": "Perdido"}
PERFIS = {"pf": "Pessoa física", "mei": "MEI", "pj": "Empresa (PJ)", "escritorio": "Escritório contábil/BPO"}
# leads que recebem a cadência de retomada (D+1, D+3, D+7)
ETAPAS_LEAD = ("conversando", "qualificado", "convidado")


def telefone(texto: str | None) -> str | None:
    """Só dígitos, com DDI (Brasil quando faltar). None se não parece telefone."""
    d = re.sub(r"\D", "", texto or "")
    if len(d) in (10, 11):
        d = "55" + d
    return d if 12 <= len(d) <= 15 else None


def _variantes(tel: str) -> set[str]:
    """O WhatsApp às vezes tira o 9 do celular brasileiro: 55 61 9xxxx-xxxx e 55 61 xxxx-xxxx são a mesma pessoa."""
    v = {tel}
    if tel.startswith("55") and len(tel) == 13 and tel[4] == "9":
        v.add(tel[:4] + tel[5:])
    if tel.startswith("55") and len(tel) == 12:
        v.add(tel[:4] + "9" + tel[4:])
    return v


def achar(db: Session, tel: str) -> AtContato | None:
    return db.scalar(select(AtContato).where(AtContato.telefone.in_(_variantes(tel))))


def obter_ou_criar(db: Session, tel: str, nome_whatsapp: str | None = None, origem: str = "whatsapp") -> AtContato:
    c = achar(db, tel)
    if c is None:
        c = AtContato(telefone=tel, nome_whatsapp=(nome_whatsapp or "")[:200] or None, origem=origem, etapa="novo",
                      optout=False, precisa_humano=False, followups_seguidos=0)
        db.add(c)
        db.flush()
        identificar(db, c)
    elif nome_whatsapp and not c.nome_whatsapp:
        c.nome_whatsapp = nome_whatsapp[:200]
    return c


def identificar(db: Session, c: AtContato) -> None:
    """Liga o contato ao lead do site (mesmo telefone) e à conta criada por ele."""
    if c.lead_id and c.escritorio_id:
        return
    locais = {t[2:] if t.startswith("55") else t for t in _variantes(c.telefone)}
    lead = db.scalar(select(Lead).where(or_(Lead.telefone.in_(locais), Lead.telefone.in_(_variantes(c.telefone))))
                     .order_by(Lead.escritorio_id.is_(None), Lead.criado_em.desc()))
    if lead is None:
        return
    c.lead_id = c.lead_id or lead.id
    c.nome = c.nome or lead.contato or lead.nome
    c.empresa = c.empresa or lead.nome
    c.email = c.email or lead.email
    c.segmento = c.segmento or lead.segmento
    if lead.escritorio_id and not c.escritorio_id:
        c.escritorio_id = lead.escritorio_id
    if c.origem == "whatsapp":
        c.origem = "site"


def conta(db: Session, c: AtContato) -> Escritorio | None:
    return db.get(Escritorio, c.escritorio_id) if c.escritorio_id else None


def tipo(db: Session, c: AtContato) -> str:
    """cliente (conta pagante) | teste (conta em teste grátis) | lead (sem conta ou conta encerrada)."""
    esc = conta(db, c)
    if esc is None:
        return "lead"
    if esc.situacao == "ativo":
        return "cliente"
    if esc.situacao == "teste" and not regras.motivo_bloqueio(esc):
        return "teste"
    return "lead" if esc.situacao == "teste" else "cliente"


def nome(c: AtContato) -> str:
    return c.nome or c.nome_whatsapp or c.telefone
