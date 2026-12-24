"""Contatos do atendimento: achar ou criar pelo telefone, identificar conta e lead, e dizer se é cliente."""
from __future__ import annotations

import re
import unicodedata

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


def nome_perfil(bruto: str | None) -> str | None:
    """Nome do perfil do WhatsApp que dá para usar na conversa, ou None.

    Tira emojis, símbolos e sinais soltos ("🌸 Maria ✨" vira "Maria") e descarta o que não é nome: traços, pontos,
    só símbolos, número de telefone, uma letra só. Sem nome válido, a Luiza pergunta como a pessoa quer ser chamada.
    """
    if not bruto:
        return None
    letras = []
    for ch in unicodedata.normalize("NFC", bruto):
        cat = unicodedata.category(ch)
        if cat[0] in "LM" or ch in " '’-.":
            letras.append(ch)
        else:
            letras.append(" ")  # emoji, símbolo, número ou caractere invisível
    # palavra feita só de sinais sai; traço e apóstrofo nas pontas também ("-Lucas-"), o ponto de "Dra." fica
    palavras = [p.strip("-'’").lstrip(".") for p in "".join(letras).split()]
    limpo = " ".join(p for p in palavras if any(ch.isalpha() for ch in p))
    if sum(ch.isalpha() for ch in limpo) < 2:
        return None
    return limpo[:200]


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
        c = AtContato(telefone=tel, nome_whatsapp=nome_perfil(nome_whatsapp), origem=origem, etapa="novo",
                      optout=False, precisa_humano=False, followups_seguidos=0)
        db.add(c)
        db.flush()
        identificar(db, c)
    elif nome_perfil(nome_whatsapp) and not nome_perfil(c.nome_whatsapp):
        c.nome_whatsapp = nome_perfil(nome_whatsapp)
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


def da_equipe(db: Session, c_ou_tel: AtContato | str) -> bool:
    """Número da equipe (Configuração > números que recebem os avisos). A conversa é gravada e respondida como qualquer
    outra (a equipe também testa e emite notas pelo WhatsApp), mas fica fora de follow-up, cadência e prospecção."""
    from app.atendimento import configuracao
    tel = c_ou_tel if isinstance(c_ou_tel, str) else c_ou_tel.telefone
    equipe = {telefone(t) for t in (configuracao.obter(db).equipe_whatsapp or [])}
    return bool(equipe & _variantes(tel))


def nome(c: AtContato) -> str:
    return c.nome or nome_perfil(c.nome_whatsapp) or c.telefone


def primeiro_nome(c: AtContato) -> str:
    """Primeiro nome para chamar a pessoa; vazio quando não sabemos (nunca o telefone)."""
    return (c.nome or nome_perfil(c.nome_whatsapp) or "").split(" ")[0]
