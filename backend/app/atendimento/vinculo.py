"""Conectar o WhatsApp da pessoa à conta dela, pelo próprio sistema.

Quem está logado pede um código em Configurações > WhatsApp. O botão abre o WhatsApp com a mensagem
"CONECTAR 123456" pronta para o número do Contask. Quando a mensagem chega, o número fica ligado ao
usuário: estar logado prova a conta e mandar do próprio celular prova o número. É a forma principal;
a verificação por código no e-mail, pela Luiza, continua valendo.

- O código vale 10 minutos, serve uma vez e fica só o hash.
- Um número por usuário: conectar outro desliga o anterior.
- Cada número tem 5 tentativas erradas por hora (CONECTAR com código que não existe).
- A pessoa recebe um e-mail avisando que o número foi conectado.
- A emissão continua com as travas do assistente: resumo escrito pelo servidor e o "sim" numa mensagem nova.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import whatsapp
from app.models import AtContato, AtVinculo, Usuario, agora

log = logging.getLogger(__name__)

VALIDADE_MIN = 10
TENTATIVAS_HORA = 5
PADRAO = re.compile(r"^\s*\*?conectar\*?\s*:?\s*(\d{6})\s*$", re.IGNORECASE)
_numero_cache: tuple[float, str | None] = (0.0, None)


class ErroVinculo(Exception):
    pass


def _hash(codigo: str) -> str:
    return hashlib.sha256(f"contask-vinculo:{codigo}".encode()).hexdigest()


def _utc(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def numero_contask() -> str | None:
    """Número do WhatsApp do Contask (o conectado na Evolution), guardado por 10 minutos."""
    global _numero_cache
    if time.monotonic() - _numero_cache[0] < 600 and _numero_cache[1]:
        return _numero_cache[1]
    try:
        n = whatsapp.perfil().get("numero") if whatsapp.ligado() else None
    except whatsapp.ErroWhatsapp:
        n = None
    _numero_cache = (time.monotonic(), n)
    return n


def contato_do_usuario(db: Session, u: Usuario) -> AtContato | None:
    return db.scalar(select(AtContato).where(AtContato.usuario_id == u.id).order_by(AtContato.id.desc()))


def situacao(db: Session, u: Usuario) -> dict:
    from app.assistente import configuracao as cfg_assist
    from app.core.demonstracao import eh_demonstracao
    c = contato_do_usuario(db, u)
    demo = eh_demonstracao(db, u.escritorio_id)
    ligado = whatsapp.ligado() and not demo
    numero = numero_contask() if ligado else None
    return {
        "disponivel": bool(numero),
        "motivo": "Na conta de demonstração nada sai pelo WhatsApp." if demo else
        None if numero else "O WhatsApp do Contask está desconectado agora. Tente de novo mais tarde.",
        "numero_contask": numero,
        "conectado": None if c is None else {"telefone": c.telefone, "desde": _utc(c.vinculado_em).isoformat() if c.vinculado_em else None},
        "notas": cfg_assist.motivo_chat(db, u),  # None = pode emitir pelo WhatsApp
    }


def gerar(db: Session, u: Usuario) -> dict:
    """Código novo (o anterior deixa de valer) e o link que abre o WhatsApp com a mensagem pronta."""
    from app.core.demonstracao import eh_demonstracao
    if not u.escritorio_id:
        raise ErroVinculo("Só usuários de uma conta podem conectar o WhatsApp.")
    if eh_demonstracao(db, u.escritorio_id):
        raise ErroVinculo("Na conta de demonstração nada sai pelo WhatsApp.")
    numero = numero_contask()
    if not numero:
        raise ErroVinculo("O WhatsApp do Contask está desconectado agora. Tente de novo mais tarde.")
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    v = db.get(AtVinculo, u.id) or AtVinculo(usuario_id=u.id)
    v.hash, v.expira_em, v.criado_em = _hash(codigo), agora() + timedelta(minutes=VALIDADE_MIN), agora()
    db.add(v)
    db.flush()
    return {"codigo": codigo, "mensagem": f"CONECTAR {codigo}", "numero_contask": numero,
            "link": f"https://wa.me/{numero}?text=CONECTAR%20{codigo}", "expira_em": v.expira_em.isoformat()}


def desconectar(db: Session, u: Usuario) -> int:
    n = 0
    for c in db.scalars(select(AtContato).where(AtContato.usuario_id == u.id)):
        c.usuario_id, c.ia_conversa_id, c.vinculado_em = None, None, None
        n += 1
    db.execute(AtVinculo.__table__.delete().where(AtVinculo.usuario_id == u.id))
    return n


def pedido(texto: str | None) -> str | None:
    m = PADRAO.match(texto or "")
    return m.group(1) if m else None


def confirmar(db: Session, c: AtContato, codigo: str, mensagem_id: int | None) -> tuple[bool, str]:
    """Liga o número ao usuário dono do código. Devolve (ligou, resposta para mandar no WhatsApp)."""
    p = dict(c.pendente or {})
    hora = agora().strftime("%Y%m%d%H")
    falhas = p.get("conectar_falhas") or {}
    if falhas.get("hora") == hora and falhas.get("n", 0) >= TENTATIVAS_HORA:
        return False, "Muitas tentativas com código errado. Espere uma hora e gere um código novo em Configurações > WhatsApp."
    h = _hash(codigo)
    v = next((x for x in db.scalars(select(AtVinculo).where(AtVinculo.expira_em >= agora()))
              if hmac.compare_digest(x.hash, h)), None)
    u = db.get(Usuario, v.usuario_id) if v else None
    if v is None or u is None or not u.ativo or not u.escritorio_id:
        n = (falhas.get("n", 0) + 1) if falhas.get("hora") == hora else 1
        c.pendente = {**p, "conectar_falhas": {"hora": hora, "n": n}}
        return False, ("Esse código não vale mais (ele dura 10 minutos e serve uma vez). Gere outro no Contask NF, "
                       "em Configurações > WhatsApp, e toque em Abrir o WhatsApp.")
    db.delete(v)
    # um número por usuário: o anterior deixa de valer
    for outro in db.scalars(select(AtContato).where(AtContato.usuario_id == u.id, AtContato.id != c.id)):
        outro.usuario_id, outro.ia_conversa_id, outro.vinculado_em = None, None, None
    if c.usuario_id != u.id:
        c.ia_conversa_id = None
    c.escritorio_id, c.email, c.usuario_id, c.vinculado_em = u.escritorio_id, u.email, u.id, agora()
    c.nome = c.nome or u.nome
    p.pop("conectar_falhas", None)
    p.pop("verificacao", None)
    p["notas_desde"] = mensagem_id  # a conversa de notas começa depois desta mensagem
    c.pendente = p
    from app.atendimento import contatos
    if contatos.tipo(db, c) == "cliente":
        c.etapa = "cliente"
    _avisar_email(u, c.telefone)
    log.info("WhatsApp conectado ao usuário %s pelo código do sistema", u.id)
    from app.assistente import configuracao as cfg_assist
    motivo = cfg_assist.motivo_chat(db, u)
    primeiro = (u.nome or "").split(" ")[0]
    if motivo:
        return True, (f"Pronto{', ' + primeiro if primeiro else ''}! Seu WhatsApp está conectado ao Contask NF. "
                      f"Por aqui você tira dúvidas e vê sua conta. A emissão de notas pelo WhatsApp não está liberada "
                      f"agora: {motivo}")
    return True, (f"Pronto{', ' + primeiro if primeiro else ''}! Seu WhatsApp está conectado ao Contask NF. "
                  "Agora é só pedir: \"emite uma nota de R$ 1.500,00 para a Clínica Modelo\". Eu mostro o resumo e a nota "
                  "só sai depois do seu \"sim\". Também dá para consultar e cancelar notas e configurar empresas.")


def _avisar_email(u: Usuario, telefone: str) -> None:
    from app.core import email
    if not email.configurado() or not u.email:
        return
    fim = telefone[-4:]
    try:
        email.enviar(u.email, "Seu WhatsApp foi conectado ao Contask NF",
                     f"Olá{', ' + u.nome.split(' ')[0] if u.nome else ''}!\n\n"
                     f"O WhatsApp de final {fim} foi conectado à sua conta do Contask NF. Por ele você pode pedir, "
                     "consultar e cancelar notas, sempre confirmando o resumo antes.\n\n"
                     "Se não foi você, desconecte agora em Configurações > WhatsApp e troque a sua senha.\n\nContask NF")
    except Exception:  # noqa: BLE001 (o aviso não pode impedir a conexão)
        log.warning("Aviso de WhatsApp conectado não enviado ao usuário %s", u.id)
