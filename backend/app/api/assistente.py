"""Chat do assistente (/api/assistente) e aba "Assistente e MCP" do perfil (/api/perfil).

Tudo exige a sessão do sistema (middleware). Cada usuário só vê as próprias conversas e os próprios tokens.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.assistente import anexos as anexos_mod, configuracao
from app.assistente.conversa import Bloqueio, mensagem_out, responder
from app.core.db import sessao
from app.models import IaConversa, IaMensagem, IaUsuario, TokenMcp, Usuario, agora

router = APIRouter(prefix="/api/assistente", tags=["assistente"])
perfil = APIRouter(prefix="/api/perfil", tags=["perfil"])

PREFIXO_TOKEN = "cnf_mcp_"
MAX_TOKENS_ATIVOS = 10


def _usuario(request: Request) -> Usuario:
    u = getattr(request.state, "usuario", None)
    if u is None or u.escritorio_id is None:
        raise HTTPException(401, "Entre com seu e-mail e senha.")
    return u


def _utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _conversa(db: Session, u: Usuario, cid: int) -> IaConversa:
    c = db.get(IaConversa, cid)
    if c is None or c.usuario_id != u.id or c.escritorio_id != u.escritorio_id:
        raise HTTPException(404, "Conversa não encontrada.")
    return c


def _conversa_out(c: IaConversa) -> dict:
    return {"id": c.id, "titulo": c.titulo or "Nova conversa", "atualizado_em": _utc(c.atualizado_em)}


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

@router.get("/estado")
def estado(request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    motivo = configuracao.motivo_chat(db, u)
    db.commit()
    return {"disponivel": motivo is None, "motivo": motivo,
            "arquivos": {"audio": anexos_mod.audio_disponivel(), "ocr": anexos_mod.ocr_disponivel(),
                         "max_arquivos": anexos_mod.MAX_ARQUIVOS, "tamanho_mb": anexos_mod.TAMANHO_MAX // (1024 * 1024),
                         "audio_segundos": anexos_mod.AUDIO_SEGUNDOS_MAX, "aceitos": anexos_mod.ACEITOS}}


@router.get("/conversas")
def conversas(request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    lista = db.scalars(select(IaConversa).where(IaConversa.usuario_id == u.id, IaConversa.canal == "chat")
                       .order_by(IaConversa.atualizado_em.desc()).limit(50))
    return [_conversa_out(c) for c in lista]


@router.post("/conversas", status_code=201)
def nova(request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    motivo = configuracao.motivo_chat(db, u)
    if motivo:
        raise HTTPException(403, motivo)
    c = IaConversa(escritorio_id=u.escritorio_id, usuario_id=u.id, canal="chat")
    db.add(c)
    db.commit()
    return _conversa_out(c)


@router.get("/conversas/{cid}")
def obter(cid: int, request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    c = _conversa(db, u, cid)
    msgs = db.scalars(select(IaMensagem).where(IaMensagem.conversa_id == c.id).order_by(IaMensagem.id))
    return {**_conversa_out(c), "mensagens": [mensagem_out(m) for m in msgs]}


class MensagemIn(BaseModel):
    texto: str = Field(min_length=1, max_length=10000)


@router.post("/conversas/{cid}/mensagens")
def enviar(cid: int, d: MensagemIn, request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    c = _conversa(db, u, cid)
    try:
        novas = responder(db, u, c, d.texto)
    except Bloqueio as ex:
        raise HTTPException(ex.status, str(ex)) from None
    return {"mensagens": [mensagem_out(m) for m in novas], "conversa": _conversa_out(c)}


@router.post("/conversas/{cid}/arquivos")
def enviar_arquivos(cid: int, request: Request, texto: str = Form(""), arquivos: list[UploadFile] = File(...),
                    db: Session = Depends(sessao)):
    """Mensagem com PDF, imagem ou áudio. Os arquivos são lidos na memória e descartados; fica só o texto lido."""
    u = _usuario(request)
    c = _conversa(db, u, cid)
    motivo = configuracao.motivo_chat(db, u)
    if motivo:
        raise HTTPException(403, motivo)
    if len(texto) > 10000:
        raise HTTPException(422, "Mensagem longa demais.")
    if not arquivos:
        raise HTTPException(422, "Envie pelo menos um arquivo.")
    if len(arquivos) > anexos_mod.MAX_ARQUIVOS:
        raise HTTPException(422, f"Envie no máximo {anexos_mod.MAX_ARQUIVOS} arquivos por mensagem.")
    lidos = []
    for arq in arquivos:
        dados = arq.file.read(anexos_mod.TAMANHO_MAX + 1)
        try:
            lidos.append(anexos_mod.ler(arq.filename, dados))
        except anexos_mod.ErroAnexo as ex:
            raise HTTPException(422, str(ex)) from None
        finally:
            del dados
    try:
        novas = responder(db, u, c, texto, lidos)
    except Bloqueio as ex:
        raise HTTPException(ex.status, str(ex)) from None
    return {"mensagens": [mensagem_out(m) for m in novas], "conversa": _conversa_out(c)}


@router.delete("/conversas/{cid}", status_code=204)
def apagar(cid: int, request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    db.delete(_conversa(db, u, cid))
    db.commit()


# ---------------------------------------------------------------------------
# Perfil: assistente e MCP
# ---------------------------------------------------------------------------

def _token_out(t: TokenMcp) -> dict:
    return {"id": t.id, "nome": t.nome, "prefixo": t.prefixo, "emitir": t.emitir, "configurar": bool(t.configurar), "limite_dia": t.limite_dia,
            "valor_maximo": float(t.valor_maximo), "criado_em": _utc(t.criado_em),
            "ultimo_uso_em": _utc(t.ultimo_uso_em)}


@perfil.get("/assistente")
def perfil_assistente(request: Request, db: Session = Depends(sessao)):
    from app.core.config import config
    u = _usuario(request)
    motivo_mcp = configuracao.motivo_mcp(db, u)
    motivo_chat = configuracao.motivo_chat(db, u)
    tokens = db.scalars(select(TokenMcp).where(TokenMcp.usuario_id == u.id, TokenMcp.revogado_em.is_(None))
                        .order_by(TokenMcp.id.desc()))
    n_conv = db.scalar(select(func.count()).select_from(IaConversa).where(IaConversa.usuario_id == u.id)) or 0
    base = (config().app_url or str(request.base_url)).rstrip("/")
    db.commit()
    return {
        "ligado": configuracao.ligado_para_usuario(db, u.id),
        "chat": {"disponivel": motivo_chat is None, "motivo": motivo_chat},
        "mcp": {"disponivel": motivo_mcp is None, "motivo": motivo_mcp, "url": f"{base}/mcp"},
        "tokens": [_token_out(t) for t in tokens], "conversas": n_conv,
    }


class PreferenciaIn(BaseModel):
    ligado: bool


@perfil.put("/assistente")
def preferencia(d: PreferenciaIn, request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    p = db.get(IaUsuario, u.id) or IaUsuario(usuario_id=u.id)
    p.ligado = d.ligado
    db.add(p)
    db.commit()
    return {"ligado": p.ligado}


@perfil.delete("/conversas", status_code=204)
def apagar_conversas(request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    db.execute(delete(IaConversa).where(IaConversa.usuario_id == u.id))
    db.commit()


class TokenIn(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    emitir: bool = False
    configurar: bool = False
    limite_dia: int = Field(10, ge=1, le=500)
    valor_maximo: Decimal = Field(Decimal("5000"), gt=0, le=Decimal("10000000"))


class TokenEdicao(BaseModel):
    emitir: bool
    configurar: bool = False
    limite_dia: int = Field(ge=1, le=500)
    valor_maximo: Decimal = Field(gt=0, le=Decimal("10000000"))


def hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


@perfil.post("/mcp/tokens", status_code=201)
def criar_token(d: TokenIn, request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    motivo = configuracao.motivo_mcp(db, u)
    if motivo:
        raise HTTPException(403, motivo)
    ativos = db.scalar(select(func.count()).select_from(TokenMcp).where(TokenMcp.usuario_id == u.id,
                                                                       TokenMcp.revogado_em.is_(None))) or 0
    if ativos >= MAX_TOKENS_ATIVOS:
        raise HTTPException(409, f"Limite de {MAX_TOKENS_ATIVOS} tokens ativos. Revogue um antes.")
    bruto = PREFIXO_TOKEN + secrets.token_urlsafe(30)[:40]
    t = TokenMcp(usuario_id=u.id, escritorio_id=u.escritorio_id, nome=d.nome.strip(), prefixo=bruto[:12],
                 hash=hash_token(bruto), emitir=d.emitir, configurar=d.configurar, limite_dia=d.limite_dia, valor_maximo=d.valor_maximo)
    db.add(t)
    db.commit()
    return {**_token_out(t), "token": bruto}


def _token(db: Session, u: Usuario, tid: int) -> TokenMcp:
    t = db.get(TokenMcp, tid)
    if t is None or t.usuario_id != u.id or t.revogado_em is not None:
        raise HTTPException(404, "Token não encontrado.")
    return t


@perfil.put("/mcp/tokens/{tid}")
def editar_token(tid: int, d: TokenEdicao, request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    t = _token(db, u, tid)
    t.emitir, t.configurar, t.limite_dia, t.valor_maximo = d.emitir, d.configurar, d.limite_dia, d.valor_maximo
    db.commit()
    return _token_out(t)


@perfil.delete("/mcp/tokens/{tid}", status_code=204)
def revogar_token(tid: int, request: Request, db: Session = Depends(sessao)):
    u = _usuario(request)
    t = _token(db, u, tid)
    t.revogado_em = agora()
    db.commit()


# --- WhatsApp conectado (Configurações > WhatsApp) -------------------------------------------------------

@perfil.get("/whatsapp")
def whatsapp_situacao(request: Request, db: Session = Depends(sessao)):
    from app.atendimento import vinculo
    return vinculo.situacao(db, db.get(Usuario, _usuario(request).id))


@perfil.post("/whatsapp/codigo")
def whatsapp_codigo(request: Request, db: Session = Depends(sessao)):
    """Código de uso único (10 minutos) e o link que abre o WhatsApp com "CONECTAR 123456" pronto."""
    from app.atendimento import vinculo
    try:
        r = vinculo.gerar(db, db.get(Usuario, _usuario(request).id))
    except vinculo.ErroVinculo as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    return r


@perfil.delete("/whatsapp", status_code=204)
def whatsapp_desconectar(request: Request, db: Session = Depends(sessao)):
    from app.atendimento import vinculo
    vinculo.desconectar(db, db.get(Usuario, _usuario(request).id))
    db.commit()
