"""Administração > Atendimento: a Luiza (IA própria), conversas, follow-ups, listas, comunicados e o gestor.

Só a sessão da administração passa (exigir_admin). O webhook da Evolution (/api/publico/whatsapp) é público e
autenticado pelo token da URL, cifrado no banco.
"""
from __future__ import annotations

import hmac
import logging
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.admin import exigir_admin
from app.assistente import provedores
from app.atendimento import (
    agenda, base, configuracao, contatos, envio, gestor, luiza, memoria, prompt, recebimento, sugestoes,
)
from app.core import cripto, whatsapp
from app.core.config import config
from app import custos_ia
from app.core.db import sessao
from app.models import (
    AtAcao, AtComunicado, AtContato, AtEnvio, AtFollowup, AtLista, AtListaItem, AtMensagem, AtProvedor, AtRelatorio,
    AtUso, Escritorio, Usuario, agora,
)

router = APIRouter(prefix="/api/admin/atendimento", tags=["admin"], dependencies=[Depends(exigir_admin)])
publico = APIRouter(tags=["whatsapp"])
log = logging.getLogger("contask.atendimento")


def _utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


# --- webhook da Evolution -------------------------------------------------------------------------

@publico.post("/api/publico/whatsapp")
async def webhook(request: Request, token: str = Query("", max_length=200), db: Session = Depends(sessao)):
    esperado = configuracao.token_webhook(db)
    db.commit()
    if not hmac.compare_digest(token.encode(), esperado.encode()):
        return JSONResponse({"detail": "Token inválido."}, status_code=401)
    try:
        corpo = await request.json()
    except ValueError:
        return {"ok": False}
    try:
        feito = recebimento.processar(db, corpo if isinstance(corpo, dict) else {})
    except Exception:  # noqa: BLE001 - a Evolution não deve ficar repetindo por causa de um erro nosso
        log.exception("Falha ao tratar aviso do WhatsApp")
        db.rollback()
        feito = "erro"
    return {"ok": True, "feito": feito}


def url_webhook(db: Session) -> str:
    c = config()
    base = c.evolution_webhook_url.strip() or (c.app_url.rstrip("/") + "/api/publico/whatsapp" if c.app_url else "")
    if not base:
        raise HTTPException(409, "Defina CONTASK_EVOLUTION_WEBHOOK_URL (ou CONTASK_APP_URL) no servidor.")
    return f"{base}?token={configuracao.token_webhook(db)}"


# --- configuração e IA ----------------------------------------------------------------------------

def _provedor_out(pid: str, p: AtProvedor | None) -> dict:
    meta = provedores.PROVEDORES[pid]
    return {"id": pid, "nome": meta["nome"], "aviso": meta.get("aviso"), "tem_chave": bool(p and p.chave_cifrada),
            "final_chave": p.final_chave if p else None, "teste_ok": p.teste_ok if p else None,
            "teste_msg": p.teste_msg if p else None, "testado_em": _utc(p.testado_em) if p else None}


def _config_out(db: Session) -> dict:
    c = configuracao.obter(db)
    provs = {p.id: p for p in db.scalars(select(AtProvedor))}
    whats = {"configurado": whatsapp.configurado(), "conectado": whatsapp.ligado(), "webhook": None}
    if whats["configurado"]:
        try:
            w = whatsapp.webhook_atual()
            # o token da URL não sai na resposta: só o endereço e se aponta para nós
            url = (w or {}).get("url") or ""
            whats["webhook"] = {"ligado": bool((w or {}).get("ligado")), "url": url.split("?")[0] or None,
                                "nosso": "/api/publico/whatsapp" in url}
        except whatsapp.ErroWhatsapp:
            pass
    return {
        "ligado": c.ligado, "provedor": c.provedor, "modelo": c.modelo, "esforco": c.esforco,
        "provedor_reserva": c.provedor_reserva, "modelo_reserva": c.modelo_reserva,
        "nome_agente": c.nome_agente, "playbook": c.playbook or "", "playbook_padrao": prompt.PLAYBOOK_PADRAO,
        "base_extra": c.base_extra or "", "base_arquivo": prompt.base_conhecimento(),
        "link_agenda": c.link_agenda or "", "equipe_whatsapp": c.equipe_whatsapp or [],
        "pausa_humano_min": c.pausa_humano_min, "followup_dias": c.followup_dias, "followup_max": c.followup_max,
        "followup_automatico": c.followup_automatico, "prospeccao_ligada": c.prospeccao_ligada,
        "prospeccao_dia": c.prospeccao_dia, "hora_inicio": c.hora_inicio, "hora_fim": c.hora_fim,
        "so_dias_uteis": c.so_dias_uteis, "cobranca_whatsapp": c.cobranca_whatsapp, "respostas_hora": c.respostas_hora,
        "tokens_mes": c.tokens_mes, "escritorio_grande": c.escritorio_grande, "precos": c.precos or {}, "ultimo_gestor_em": _utc(c.ultimo_gestor_em),
        "provedores": [_provedor_out(pid, provs.get(pid)) for pid in provedores.PROVEDORES],
        "esforcos": list(configuracao.ESFORCOS), "whatsapp": whats, "versao_instrucao": prompt.VERSAO,
        "ia_pronta": configuracao.ia_pronta(db, c),
    }


@router.get("/config")
def obter_config(db: Session = Depends(sessao)):
    r = _config_out(db)
    db.commit()
    return r


class ConfigIn(BaseModel):
    ligado: bool
    provedor: str | None = None
    modelo: str | None = Field(None, max_length=120)
    esforco: str | None = Field(None, pattern="^(low|medium|high)$")
    provedor_reserva: str | None = None
    modelo_reserva: str | None = Field(None, max_length=120)
    nome_agente: str = Field("Luiza", min_length=2, max_length=40)
    playbook: str = Field("", max_length=30000)
    base_extra: str = Field("", max_length=20000)
    link_agenda: str = Field("", max_length=300)
    equipe_whatsapp: list[str] = Field(default_factory=list, max_length=10)
    pausa_humano_min: int = Field(120, ge=10, le=24 * 60)
    followup_dias: int = Field(1, ge=1, le=30)
    escritorio_grande: int = Field(50, ge=0, le=100000)
    followup_max: int = Field(3, ge=1, le=10)
    followup_automatico: bool = False
    prospeccao_ligada: bool = False
    prospeccao_dia: int = Field(20, ge=0, le=200)
    hora_inicio: int = Field(9, ge=0, le=23)
    hora_fim: int = Field(18, ge=1, le=24)
    so_dias_uteis: bool = True
    cobranca_whatsapp: bool = False
    respostas_hora: int = Field(30, ge=5, le=200)
    tokens_mes: int = Field(20_000_000, ge=10_000, le=2_000_000_000)
    precos: dict[str, list[float]] = Field(default_factory=dict)


def _prov(v: str | None) -> str | None:
    v = (v or "").strip() or None
    if v is not None and v not in provedores.PROVEDORES:
        raise HTTPException(422, "Provedor desconhecido.")
    return v


@router.put("/config")
def salvar_config(d: ConfigIn, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    c = configuracao.obter(db)
    prov, reserva = _prov(d.provedor), _prov(d.provedor_reserva)
    modelo, modelo_res = (d.modelo or "").strip() or None, (d.modelo_reserva or "").strip() or None
    if d.ligado and not (prov and modelo and configuracao.chave(db, prov)):
        raise HTTPException(422, "Para ligar a Luiza, cadastre a chave e escolha o provedor e o modelo.")
    if d.hora_fim <= d.hora_inicio:
        raise HTTPException(422, "O horário final precisa ser depois do inicial.")
    equipe = []
    for t in d.equipe_whatsapp:
        tel = contatos.telefone(t)
        if tel is None:
            raise HTTPException(422, f"Número da equipe inválido: {t}. Use DDD, por exemplo (61) 99999-9999.")
        if tel not in equipe:
            equipe.append(tel)
    link = d.link_agenda.strip()
    if link and not link.startswith("https://"):
        raise HTTPException(422, "O link da agenda precisa começar com https://")
    c.ligado, c.provedor, c.modelo, c.esforco = d.ligado, prov, modelo, d.esforco
    c.provedor_reserva, c.modelo_reserva = reserva, modelo_res if reserva else None
    c.nome_agente, c.playbook, c.link_agenda = d.nome_agente.strip(), d.playbook.strip() or None, link or None
    c.base_extra = d.base_extra.strip() or None
    c.equipe_whatsapp = equipe
    for campo in ("pausa_humano_min", "followup_dias", "followup_max", "followup_automatico", "prospeccao_ligada",
                  "prospeccao_dia", "hora_inicio", "hora_fim", "so_dias_uteis", "cobranca_whatsapp", "respostas_hora",
                  "tokens_mes", "escritorio_grande"):
        setattr(c, campo, getattr(d, campo))
    c.precos = {k[:120]: v for k, v in d.precos.items() if len(v) == 2 and all(x >= 0 for x in v)}
    db.commit()
    log.info("Atendimento: configuração salva pela administração (usuário %s, Luiza %s)", adm.id,
             "ligada" if c.ligado else "desligada")
    return _config_out(db)


class ChaveIn(BaseModel):
    chave: str = Field(min_length=10, max_length=400)


def _provedor(db: Session, pid: str) -> AtProvedor:
    if pid not in provedores.PROVEDORES:
        raise HTTPException(404, "Provedor desconhecido.")
    p = db.get(AtProvedor, pid)
    if p is None:
        p = AtProvedor(id=pid)
        db.add(p)
    return p


@router.put("/provedores/{pid}/chave")
def salvar_chave(pid: str, d: ChaveIn, db: Session = Depends(sessao)):
    p = _provedor(db, pid)
    chave = d.chave.strip()
    p.chave_cifrada, p.final_chave = cripto.cifrar_texto(chave), chave[-4:]
    p.teste_ok = p.teste_msg = p.testado_em = None
    db.commit()
    return _provedor_out(pid, p)


@router.delete("/provedores/{pid}/chave")
def apagar_chave(pid: str, db: Session = Depends(sessao)):
    p = _provedor(db, pid)
    c = configuracao.obter(db)
    if c.ligado and c.provedor == pid:
        raise HTTPException(409, "É o provedor da Luiza ligada. Desligue ou troque antes.")
    p.chave_cifrada = p.final_chave = p.teste_ok = p.teste_msg = p.testado_em = None
    if c.provedor_reserva == pid:
        c.provedor_reserva = c.modelo_reserva = None
    db.commit()
    return _provedor_out(pid, p)


@router.post("/provedores/{pid}/testar")
def testar_chave(pid: str, db: Session = Depends(sessao)):
    p = _provedor(db, pid)
    chave = configuracao.chave(db, pid)
    if not chave:
        raise HTTPException(409, "Cadastre a chave primeiro.")
    try:
        modelos = provedores.fabrica_modelos(pid, chave)
        p.teste_ok, p.teste_msg = True, f"Conexão ok: {len(modelos)} modelos disponíveis."
    except provedores.ErroProvedor as ex:
        modelos, p.teste_ok, p.teste_msg = [], False, str(ex)
    p.testado_em = agora()
    db.commit()
    return {**_provedor_out(pid, p), "modelos": modelos}


@router.get("/provedores/{pid}/modelos")
def modelos(pid: str, db: Session = Depends(sessao)):
    _provedor(db, pid)
    db.rollback()
    chave = configuracao.chave(db, pid)
    if not chave:
        raise HTTPException(409, "Cadastre a chave primeiro.")
    try:
        return {"modelos": provedores.fabrica_modelos(pid, chave)}
    except provedores.ErroProvedor as ex:
        raise HTTPException(502, str(ex)) from None


@router.post("/webhook")
def ligar_webhook(db: Session = Depends(sessao)):
    """Aponta a Evolution para o sistema: a partir daí as mensagens recebidas chegam à Luiza e ao histórico."""
    url = url_webhook(db)
    db.commit()
    try:
        whatsapp.ligar_webhook(url)
    except whatsapp.ErroWhatsapp as e:
        raise HTTPException(502, str(e)) from None
    return _config_out(db)


class SimulacaoIn(BaseModel):
    mensagens: list[dict] = Field(..., min_length=1, max_length=40)
    perfil: Literal["lead", "teste", "cliente"] = "lead"
    escritorio_id: int | None = None


@router.post("/testar")
def testar_luiza(d: SimulacaoIn, db: Session = Depends(sessao)):
    """Conversa de teste com a Luiza (playbook, testes semanais): nada é gravado nem enviado."""
    if d.perfil != "lead" and d.escritorio_id and db.get(Escritorio, d.escritorio_id) is None:
        raise HTTPException(404, "Conta não encontrada.")
    try:
        return luiza.simular(db, d.mensagens, d.perfil, d.escritorio_id if d.perfil != "lead" else None)
    except provedores.ErroProvedor as e:
        raise HTTPException(502, str(e)) from None


# --- painel e conversas ---------------------------------------------------------------------------

@router.get("/painel")
def painel(db: Session = Depends(sessao)):
    return gestor.painel(db)


QUALIFICACAO = ("perfil", "porte", "rotina", "volume_mes", "dor", "municipio", "como_conheceu")


def _contato_out(db: Session, c: AtContato, esc: Escritorio | None = None, ultima: AtMensagem | None = None) -> dict:
    esc = esc if esc is not None else contatos.conta(db, c)
    return {
        "id": c.id, "telefone": c.telefone, "nome": c.nome, "nome_whatsapp": c.nome_whatsapp, "empresa": c.empresa,
        "email": c.email, "segmento": c.segmento, "tipo": contatos.tipo(db, c), "etapa": c.etapa, "origem": c.origem,
        "interesse": c.interesse, "resumo": c.resumo, "observacoes": c.observacoes, "optout": c.optout,
        "memoria": c.memoria, "memoria_em": _utc(c.memoria_em),
        "pausada_ate": _utc(c.pausada_ate) if luiza.pausada(c) else None, "precisa_humano": c.precisa_humano,
        "motivo_humano": c.motivo_humano, "ultima_entrada_em": _utc(c.ultima_entrada_em),
        "ultima_saida_em": _utc(c.ultima_saida_em), "criado_em": _utc(c.criado_em),
        "qualificacao": {k: getattr(c, k) for k in QUALIFICACAO}, "motivo_perda": c.motivo_perda,
        "conta": None if esc is None else {"id": esc.id, "nome": esc.nome, "situacao": esc.situacao, "plano": esc.plano,
                                           "teste_ate": esc.teste_ate},
        "ultima": None if ultima is None else {"texto": ultima.texto[:160], "direcao": ultima.direcao,
                                               "autor": ultima.autor, "em": _utc(ultima.criado_em)},
    }


def _msg_out(m: AtMensagem) -> dict:
    return {"id": m.id, "direcao": m.direcao, "autor": m.autor, "texto": m.texto, "tipo": m.tipo, "origem": m.origem,
            "erro": m.erro, "criado_em": _utc(m.criado_em)}


@router.get("/contatos")
def listar_contatos(filtro: str = Query("todos", pattern="^(todos|clientes|leads|teste|humano|optout)$"),
                    busca: str = Query("", max_length=100), limite: int = Query(200, ge=1, le=1000),
                    db: Session = Depends(sessao)):
    q = select(AtContato)
    if busca.strip():
        t = f"%{busca.strip()}%"
        digitos = "".join(ch for ch in busca if ch.isdigit())
        conds = [AtContato.nome.ilike(t), AtContato.nome_whatsapp.ilike(t), AtContato.empresa.ilike(t), AtContato.email.ilike(t)]
        if digitos:
            conds.append(AtContato.telefone.like(f"%{digitos}%"))
        q = q.where(or_(*conds))
    if filtro == "humano":
        q = q.where(AtContato.precisa_humano.is_(True))
    elif filtro == "optout":
        q = q.where(AtContato.optout.is_(True))
    ultimo = func.coalesce(AtContato.ultima_entrada_em, AtContato.ultima_saida_em, AtContato.criado_em)
    lista = list(db.scalars(q.order_by(AtContato.precisa_humano.desc(), ultimo.desc()).limit(limite * 2)))
    escs = {e.id: e for e in db.scalars(select(Escritorio).where(Escritorio.id.in_({c.escritorio_id for c in lista if c.escritorio_id})))}
    saida = []
    for c in lista:
        tipo = contatos.tipo(db, c)
        if filtro in ("clientes", "leads", "teste") and tipo != {"clientes": "cliente", "leads": "lead", "teste": "teste"}[filtro]:
            continue
        ultima = db.scalar(select(AtMensagem).where(AtMensagem.contato_id == c.id).order_by(AtMensagem.id.desc()).limit(1))
        saida.append(_contato_out(db, c, escs.get(c.escritorio_id), ultima))
        if len(saida) >= limite:
            break
    return {"contatos": saida, "etapas": contatos.ETAPAS}


def _contato(db: Session, cid: int) -> AtContato:
    c = db.get(AtContato, cid)
    if c is None:
        raise HTTPException(404, "Contato não encontrado.")
    return c


@router.get("/contatos/{cid}")
def ver_contato(cid: int, db: Session = Depends(sessao)):
    c = _contato(db, cid)
    msgs = list(db.scalars(select(AtMensagem).where(AtMensagem.contato_id == c.id).order_by(AtMensagem.id.desc()).limit(300)))
    follow = list(db.scalars(select(AtFollowup).where(AtFollowup.contato_id == c.id).order_by(AtFollowup.quando.desc()).limit(20)))
    acoes = list(db.scalars(select(AtAcao).where(AtAcao.contato_id == c.id).order_by(AtAcao.id.desc()).limit(30)))
    esc = contatos.conta(db, c)
    uso = base.uso_da_conta(db, esc.id) if esc is not None and not esc.demonstracao else None
    return {"contato": _contato_out(db, c, esc),
            "uso": None if uso is None else {**uso, "resumo": base.texto_uso(uso), "proximo_passo": base.proximo_passo(uso)},
            "mensagens": [_msg_out(m) for m in reversed(msgs)],
            "followups": [_followup_out(f, c) for f in follow],
            "acoes": [{"ferramenta": a.ferramenta, "resultado": a.resultado, "em": _utc(a.criado_em)} for a in acoes]}


class ContatoIn(BaseModel):
    telefone: str | None = Field(None, max_length=30)
    nome: str | None = Field(None, max_length=200)
    empresa: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=200)
    etapa: str | None = None
    observacoes: str | None = Field(None, max_length=4000)
    resumo: str | None = Field(None, max_length=4000)
    memoria: str | None = Field(None, max_length=4000)
    optout: bool | None = None
    escritorio_id: int | None = None
    perfil: str | None = None
    porte: str | None = Field(None, max_length=120)
    rotina: str | None = Field(None, max_length=300)
    volume_mes: int | None = Field(None, ge=0, le=1_000_000)
    dor: str | None = Field(None, max_length=300)
    municipio: str | None = Field(None, max_length=120)
    como_conheceu: str | None = Field(None, max_length=120)
    motivo_perda: str | None = Field(None, max_length=200)


@router.post("/contatos", status_code=201)
def criar_contato(d: ContatoIn, db: Session = Depends(sessao)):
    tel = contatos.telefone(d.telefone)
    if tel is None:
        raise HTTPException(422, "Informe o WhatsApp com DDD.")
    if contatos.achar(db, tel):
        raise HTTPException(409, "Esse número já está nos contatos.")
    c = contatos.obter_ou_criar(db, tel, origem="manual")
    _editar(db, c, d)
    db.commit()
    return _contato_out(db, c)


def _editar(db: Session, c: AtContato, d: ContatoIn) -> None:
    campos = d.model_fields_set
    for k in ("nome", "empresa", "email", "observacoes", "resumo", "porte", "rotina", "dor", "municipio",
              "como_conheceu", "motivo_perda"):
        if k in campos:
            setattr(c, k, (getattr(d, k) or "").strip() or None)
    if "memoria" in campos:  # a equipe corrige ou apaga a memória; as mensagens já lidas não voltam
        texto = memoria.limpar(d.memoria or "")
        if texto != (c.memoria or ""):
            c.memoria, c.memoria_em = texto or None, agora()
    if "perfil" in campos:
        if d.perfil not in (None, *contatos.PERFIS):
            raise HTTPException(422, "Perfil inválido.")
        c.perfil = d.perfil
    if "volume_mes" in campos:
        c.volume_mes = d.volume_mes
    if "etapa" in campos:
        if d.etapa not in contatos.ETAPAS:
            raise HTTPException(422, "Etapa inválida.")
        c.etapa = d.etapa
    if "optout" in campos and d.optout is not None:
        c.optout = d.optout
    if "escritorio_id" in campos:
        if d.escritorio_id is not None and db.get(Escritorio, d.escritorio_id) is None:
            raise HTTPException(404, "Conta não encontrada.")
        c.escritorio_id = d.escritorio_id


@router.put("/contatos/{cid}")
def editar_contato(cid: int, d: ContatoIn, db: Session = Depends(sessao)):
    c = _contato(db, cid)
    _editar(db, c, d)
    db.commit()
    return _contato_out(db, c)


@router.post("/contatos/{cid}/memoria")
def atualizar_memoria(cid: int, refazer: bool = False, db: Session = Depends(sessao)):
    """Atualiza a memória agora com as mensagens novas; `refazer` relê a conversa do começo (as últimas 200)."""
    c = _contato(db, cid)
    if not configuracao.ia_pronta(db, configuracao.obter(db)):
        raise HTTPException(409, "A IA do atendimento não está configurada.")
    if refazer:
        c.memoria, c.memoria_ate_id = None, None
    try:
        mudou = memoria.atualizar(db, c)
    except provedores.ErroProvedor as e:
        db.rollback()
        raise HTTPException(502, f"A IA não respondeu: {e}") from e
    db.commit()
    return {"atualizada": mudou, "contato": _contato_out(db, c)}


class MensagemIn(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)


@router.post("/contatos/{cid}/mensagens", status_code=201)
def responder_como_humano(cid: int, d: MensagemIn, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    """A equipe responde pelo painel: a Luiza pausa nesta conversa pelo tempo configurado."""
    c = _contato(db, cid)
    cfg = configuracao.obter(db)
    m = envio.mandar(db, c, d.texto.strip(), "humano", usuario_id=adm.id)
    if m.erro:
        db.commit()
        raise HTTPException(502, m.erro)
    c.pausada_ate = agora() + timedelta(minutes=cfg.pausa_humano_min or 120)
    c.precisa_humano, c.responder_em = False, None
    db.commit()
    return _msg_out(m)


ARQUIVO_MAX = 16 * 1024 * 1024


@router.post("/contatos/{cid}/arquivos", status_code=201)
async def enviar_arquivo(cid: int, arquivo: UploadFile = File(...), legenda: str = Form(""),
                         db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    """A equipe manda PDF, imagem, documento ou áudio (gravado na tela ou arquivo). A Luiza pausa como numa resposta."""
    c = _contato(db, cid)
    conteudo = await arquivo.read(ARQUIVO_MAX + 1)
    if not conteudo:
        raise HTTPException(422, "O arquivo está vazio.")
    if len(conteudo) > ARQUIVO_MAX:
        raise HTTPException(413, "Arquivo grande demais: o limite é 16 MB.")
    nome = (arquivo.filename or "arquivo").replace("/", "_").replace("\\", "_")[-120:]
    mime = (arquivo.content_type or "application/octet-stream").split(";")[0].strip().lower()
    m = envio.mandar_arquivo(db, c, conteudo, nome, mime, legenda.strip()[:1000], "humano", usuario_id=adm.id)
    if m.erro:
        db.commit()
        raise HTTPException(502, m.erro)
    cfg = configuracao.obter(db)
    c.pausada_ate = agora() + timedelta(minutes=cfg.pausa_humano_min or 120)
    c.precisa_humano, c.responder_em = False, None
    db.commit()
    return _msg_out(m)


@router.post("/contatos/{cid}/assumir")
def assumir(cid: int, db: Session = Depends(sessao)):
    c = _contato(db, cid)
    c.pausada_ate = agora() + timedelta(minutes=configuracao.obter(db).pausa_humano_min or 120)
    c.precisa_humano, c.responder_em = False, None
    db.commit()
    return _contato_out(db, c)


@router.post("/contatos/{cid}/devolver")
def devolver(cid: int, responder_agora: bool = Query(False), db: Session = Depends(sessao)):
    """Devolve a conversa para a Luiza (sem esperar as 2 horas)."""
    c = _contato(db, cid)
    c.pausada_ate, c.precisa_humano, c.motivo_humano = None, False, None
    if responder_agora:
        c.responder_em = agora()
    db.commit()
    return _contato_out(db, c)


@router.post("/contatos/{cid}/historico")
def importar_historico(cid: int, db: Session = Depends(sessao)):
    c = _contato(db, cid)
    try:
        n = recebimento.importar_historico(db, c)
    except whatsapp.ErroWhatsapp as e:
        raise HTTPException(502, str(e)) from None
    return {"importadas": n}


# --- follow-ups e gestor --------------------------------------------------------------------------

def _followup_out(f: AtFollowup, c: AtContato | None) -> dict:
    return {"id": f.id, "contato_id": f.contato_id, "contato": contatos.nome(c) if c else None,
            "telefone": c.telefone if c else None, "quando": _utc(f.quando), "motivo": f.motivo, "texto": f.texto,
            "situacao": f.situacao, "origem": f.origem, "criado_em": _utc(f.criado_em), "enviado_em": _utc(f.enviado_em)}


@router.get("/followups")
def listar_followups(situacao: str = Query("abertos", pattern="^(abertos|enviados|todos)$"), db: Session = Depends(sessao)):
    q = select(AtFollowup)
    if situacao == "abertos":
        q = q.where(AtFollowup.situacao.in_(("sugerido", "agendado", "na_fila")))
    elif situacao == "enviados":
        q = q.where(AtFollowup.situacao == "enviado")
    lista = list(db.scalars(q.order_by(AtFollowup.quando).limit(500)))
    cs = {c.id: c for c in db.scalars(select(AtContato).where(AtContato.id.in_({f.contato_id for f in lista})))}
    return {"followups": [_followup_out(f, cs.get(f.contato_id)) for f in lista]}


class FollowupIn(BaseModel):
    contato_id: int | None = None
    texto: str = Field(min_length=1, max_length=2000)
    quando: datetime | None = None
    motivo: str | None = Field(None, max_length=300)


@router.post("/followups", status_code=201)
def criar_followup(d: FollowupIn, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    c = _contato(db, d.contato_id or 0)
    if c.optout:
        raise HTTPException(409, "Esse contato pediu para não receber mensagens.")
    f = AtFollowup(contato_id=c.id, quando=_utc(d.quando) or agora(), motivo=d.motivo, texto=d.texto.strip(),
                   origem="equipe", situacao="agendado", usuario_id=adm.id)
    db.add(f)
    db.commit()
    return _followup_out(f, c)


@router.put("/followups/{fid}")
def editar_followup(fid: int, d: FollowupIn, db: Session = Depends(sessao)):
    f = db.get(AtFollowup, fid)
    if f is None or f.situacao not in ("sugerido", "agendado"):
        raise HTTPException(404, "Follow-up não encontrado ou já enviado.")
    f.texto = d.texto.strip()
    if d.quando:
        f.quando = _utc(d.quando)
    if d.motivo is not None:
        f.motivo = d.motivo
    db.commit()
    return _followup_out(f, db.get(AtContato, f.contato_id))


class LoteIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    acao: Literal["aprovar", "descartar"]


@router.post("/followups/lote")
def followups_em_lote(d: LoteIn, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    """Aprova ou descarta várias sugestões de uma vez (as selecionadas na tela)."""
    feitos = 0
    for f in db.scalars(select(AtFollowup).where(AtFollowup.id.in_(set(d.ids)))):
        if d.acao == "aprovar" and f.situacao == "sugerido":
            f.situacao, f.usuario_id = "agendado", adm.id
            feitos += 1
        elif d.acao == "descartar" and f.situacao in ("sugerido", "agendado", "na_fila"):
            f.situacao = "descartado"
            for e in db.scalars(select(AtEnvio).where(AtEnvio.origem == "followup", AtEnvio.ref_id == f.id,
                                                      AtEnvio.situacao == "pendente")):
                e.situacao = "cancelado"
            feitos += 1
    db.commit()
    if d.acao == "aprovar" and feitos:
        gestor.followups_vencidos(db)
    return {"feitos": feitos, "ignorados": len(set(d.ids)) - feitos}


@router.post("/followups/sugestoes-ia", status_code=202)
def atualizar_sugestoes_ia(db: Session = Depends(sessao)):
    """Atualiza as sugestões com a IA e o uso de cada conta, em segundo plano (atendimento/sugestoes.py)."""
    if not configuracao.ia_pronta(db, configuracao.obter(db)):
        raise HTTPException(409, "Configure a IA do atendimento primeiro (aba Luiza).")
    if not sugestoes.iniciar():
        raise HTTPException(409, "A atualização das sugestões já está rodando.")
    return sugestoes.estado()


@router.get("/followups/sugestoes-ia")
def estado_sugestoes_ia():
    return sugestoes.estado()


@router.post("/followups/{fid}/aprovar")
def aprovar_followup(fid: int, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    f = db.get(AtFollowup, fid)
    if f is None or f.situacao != "sugerido":
        raise HTTPException(404, "Sugestão não encontrada.")
    f.situacao, f.usuario_id = "agendado", adm.id
    db.commit()
    gestor.followups_vencidos(db)
    return _followup_out(f, db.get(AtContato, f.contato_id))


@router.post("/followups/{fid}/descartar")
def descartar_followup(fid: int, db: Session = Depends(sessao)):
    f = db.get(AtFollowup, fid)
    if f is None or f.situacao not in ("sugerido", "agendado", "na_fila"):
        raise HTTPException(404, "Follow-up não encontrado.")
    f.situacao = "descartado"
    for e in db.scalars(select(AtEnvio).where(AtEnvio.origem == "followup", AtEnvio.ref_id == f.id,
                                              AtEnvio.situacao == "pendente")):
        e.situacao = "cancelado"
    db.commit()
    return _followup_out(f, db.get(AtContato, f.contato_id))


@router.post("/gestor")
def rodar_gestor(db: Session = Depends(sessao)):
    try:
        r = gestor.rodar_gestor(db)
    except provedores.ErroProvedor as e:
        raise HTTPException(502, str(e)) from None
    return _relatorio_out(r)


def _relatorio_out(r: AtRelatorio) -> dict:
    return {"id": r.id, "texto": r.texto, "sugeridos": r.sugeridos, "criado_em": _utc(r.criado_em)}


@router.get("/relatorios")
def relatorios(db: Session = Depends(sessao)):
    return {"relatorios": [_relatorio_out(r) for r in db.scalars(select(AtRelatorio).order_by(AtRelatorio.id.desc()).limit(20))]}


# --- listas ---------------------------------------------------------------------------------------

def _lista_out(db: Session, lst: AtLista) -> dict:
    cont = dict(db.execute(select(AtListaItem.situacao, func.count()).where(AtListaItem.lista_id == lst.id)
                           .group_by(AtListaItem.situacao)).all())
    return {"id": lst.id, "nome": lst.nome, "objetivo": lst.objetivo or "", "mensagem_base": lst.mensagem_base or "",
            "personalizar": lst.personalizar, "ativa": lst.ativa, "criado_em": _utc(lst.criado_em),
            "total": sum(cont.values()), "por_situacao": cont}


@router.get("/listas")
def listar_listas(db: Session = Depends(sessao)):
    return {"listas": [_lista_out(db, x) for x in db.scalars(select(AtLista).order_by(AtLista.id.desc()))]}


class ListaIn(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    objetivo: str = Field("", max_length=4000)
    mensagem_base: str = Field("", max_length=2000)
    personalizar: bool = True
    ativa: bool = False


@router.post("/listas", status_code=201)
def criar_lista(d: ListaIn, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    lst = AtLista(nome=d.nome.strip(), objetivo=d.objetivo.strip() or None, mensagem_base=d.mensagem_base.strip() or None,
                  personalizar=d.personalizar, ativa=d.ativa, criado_por=adm.id)
    db.add(lst)
    db.commit()
    return _lista_out(db, lst)


@router.put("/listas/{lid}")
def editar_lista(lid: int, d: ListaIn, db: Session = Depends(sessao)):
    lst = db.get(AtLista, lid)
    if lst is None:
        raise HTTPException(404, "Lista não encontrada.")
    lst.nome, lst.objetivo, lst.mensagem_base = d.nome.strip(), d.objetivo.strip() or None, d.mensagem_base.strip() or None
    lst.personalizar, lst.ativa = d.personalizar, d.ativa
    db.commit()
    return _lista_out(db, lst)


@router.delete("/listas/{lid}")
def apagar_lista(lid: int, db: Session = Depends(sessao)):
    lst = db.get(AtLista, lid)
    if lst is None:
        raise HTTPException(404, "Lista não encontrada.")
    for e in db.scalars(select(AtEnvio).join(AtListaItem, AtListaItem.id == AtEnvio.ref_id).where(
            AtEnvio.origem == "prospeccao", AtListaItem.lista_id == lid, AtEnvio.situacao == "pendente")):
        e.situacao = "cancelado"
    db.delete(lst)
    db.commit()
    return {"ok": True}


class ImportarIn(BaseModel):
    texto: str = Field(min_length=5, max_length=500_000)


@router.post("/listas/{lid}/contatos")
def importar_contatos(lid: int, d: ImportarIn, db: Session = Depends(sessao)):
    lst = db.get(AtLista, lid)
    if lst is None:
        raise HTTPException(404, "Lista não encontrada.")
    r = gestor.importar_lista(db, lst, d.texto)
    return {**r, "lista": _lista_out(db, lst)}


# --- comunicados ----------------------------------------------------------------------------------

def _comunicado_out(db: Session, com: AtComunicado) -> dict:
    cont = dict(db.execute(select(AtEnvio.situacao, func.count()).where(AtEnvio.origem == "comunicado",
                                                                        AtEnvio.ref_id == com.id).group_by(AtEnvio.situacao)).all())
    return {"id": com.id, "titulo": com.titulo, "texto": com.texto, "publico": com.publico, "lista_id": com.lista_id,
            "agendado_para": _utc(com.agendado_para), "situacao": com.situacao, "total": com.total,
            "enviados": cont.get("enviado", 0), "erros": cont.get("erro", 0), "pendentes": cont.get("pendente", 0),
            "criado_em": _utc(com.criado_em), "midia_nome": com.midia_nome, "midia_tipo": com.midia_tipo}


@router.get("/comunicados")
def listar_comunicados(db: Session = Depends(sessao)):
    return {"comunicados": [_comunicado_out(db, x) for x in db.scalars(select(AtComunicado).order_by(AtComunicado.id.desc()).limit(100))],
            "publicos": gestor.PUBLICOS}


class ComunicadoIn(BaseModel):
    titulo: str = Field(min_length=2, max_length=120)
    texto: str = Field(min_length=2, max_length=3500)
    publico: Literal["clientes", "teste", "contas", "leads", "todos", "lista"]
    lista_id: int | None = None
    agendado_para: datetime | None = None
    enviar: bool = False  # True: agenda (ou dispara agora, sem data)


@router.post("/comunicados", status_code=201)
def criar_comunicado(d: ComunicadoIn, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    if d.publico == "lista" and (not d.lista_id or db.get(AtLista, d.lista_id) is None):
        raise HTTPException(422, "Escolha a lista.")
    com = AtComunicado(titulo=d.titulo.strip(), texto=d.texto.strip(), publico=d.publico,
                       lista_id=d.lista_id if d.publico == "lista" else None, agendado_para=_utc(d.agendado_para),
                       situacao="rascunho", total=0, criado_por=adm.id)
    db.add(com)
    db.commit()
    if d.enviar:
        _enviar(db, com)
    return _comunicado_out(db, com)


def _enviar(db: Session, com: AtComunicado) -> None:
    if com.agendado_para and _utc(com.agendado_para) > agora():
        com.situacao = "agendado"
        db.commit()
    else:
        gestor.disparar(db, com)


@router.post("/comunicados/{cid}/enviar")
def enviar_comunicado(cid: int, db: Session = Depends(sessao)):
    com = db.get(AtComunicado, cid)
    if com is None or com.situacao not in ("rascunho", "agendado"):
        raise HTTPException(409, "Este comunicado já foi enviado ou cancelado.")
    _enviar(db, com)
    return _comunicado_out(db, com)


@router.post("/comunicados/{cid}/cancelar")
def cancelar_comunicado(cid: int, db: Session = Depends(sessao)):
    com = db.get(AtComunicado, cid)
    if com is None:
        raise HTTPException(404, "Comunicado não encontrado.")
    for e in db.scalars(select(AtEnvio).where(AtEnvio.origem == "comunicado", AtEnvio.ref_id == com.id,
                                              AtEnvio.situacao == "pendente")):
        e.situacao = "cancelado"
    com.situacao = "cancelado"
    db.commit()
    envio.apagar_midia(com.id)
    return _comunicado_out(db, com)


MIDIA_TIPOS = ("video/mp4", "video/3gpp", "image/jpeg", "image/png", "image/webp", "application/pdf")


async def _ler_midia(arquivo: UploadFile) -> tuple[bytes, str, str]:
    conteudo = await arquivo.read(ARQUIVO_MAX + 1)
    if not conteudo:
        raise HTTPException(422, "O arquivo está vazio.")
    if len(conteudo) > ARQUIVO_MAX:
        raise HTTPException(413, "Arquivo grande demais: o limite do WhatsApp para vídeo é 16 MB. Comprima o vídeo "
                                 "(720p costuma bastar) e tente de novo.")
    mime = (arquivo.content_type or "").split(";")[0].strip().lower()
    if mime not in MIDIA_TIPOS:
        raise HTTPException(422, "Use vídeo MP4, imagem (JPG, PNG ou WebP) ou PDF.")
    nome = (arquivo.filename or "arquivo").replace("/", "_").replace("\\", "_")[-150:]
    return conteudo, nome, mime


@router.post("/comunicados/{cid}/midia")
async def anexar_midia(cid: int, arquivo: UploadFile = File(...), db: Session = Depends(sessao)):
    """Vídeo (ou imagem/PDF) que sai antes do texto. Fica guardado só até o fim do envio."""
    com = db.get(AtComunicado, cid)
    if com is None or com.situacao not in ("rascunho", "agendado"):
        raise HTTPException(409, "Só dá para anexar em comunicado que ainda não começou a sair.")
    conteudo, nome, mime = await _ler_midia(arquivo)
    (envio.pasta_comunicados() / str(com.id)).write_bytes(conteudo)
    com.midia_nome, com.midia_tipo = nome, mime
    db.commit()
    return _comunicado_out(db, com)


@router.delete("/comunicados/{cid}/midia")
def tirar_midia(cid: int, db: Session = Depends(sessao)):
    com = db.get(AtComunicado, cid)
    if com is None or com.situacao not in ("rascunho", "agendado"):
        raise HTTPException(409, "Só dá para mudar comunicado que ainda não começou a sair.")
    envio.apagar_midia(com.id)
    com.midia_nome = com.midia_tipo = None
    db.commit()
    return _comunicado_out(db, com)


@router.post("/comunicados/teste")
async def testar_comunicado(texto: str = Form(..., min_length=2, max_length=3500), arquivo: UploadFile | None = File(None),
                            db: Session = Depends(sessao)):
    """Manda o encadeamento agora para os números da equipe (Configuração da Luiza), para conferir antes do disparo."""
    cfg = configuracao.obter(db)
    if not cfg.equipe_whatsapp:
        raise HTTPException(409, "Cadastre os números da equipe na aba Luiza primeiro.")
    midia = await _ler_midia(arquivo) if arquivo is not None and arquivo.filename else None
    erros, n = [], 0
    for tel in cfg.equipe_whatsapp:
        c = contatos.obter_ou_criar(db, tel, origem="equipe")
        if midia is not None:
            m = envio.mandar_arquivo(db, c, *midia, "", "sistema", "comunicado")
            if m.erro:
                erros.append(m.erro)
                continue
        m = envio.mandar(db, c, gestor.variaveis(texto, c), "sistema", "comunicado")
        if m.erro:
            erros.append(m.erro)
        else:
            n += 1
    db.commit()
    if erros and not n:
        raise HTTPException(502, erros[0])
    return {"enviados": n, "erros": len(erros)}


@router.get("/comunicados/publico")
def contar_publico(publico_: str = Query(..., alias="publico", pattern="^(clientes|teste|contas|leads|todos|lista)$"),
                   lista_id: int | None = None, db: Session = Depends(sessao)):
    """Quantas pessoas recebem (sem quem saiu da lista)."""
    n = len(gestor.publico(db, AtComunicado(titulo="", texto="", publico=publico_, lista_id=lista_id)))
    db.rollback()
    return {"total": n}


class EscreverIn(BaseModel):
    instrucao: str = Field(min_length=5, max_length=3000)
    texto_atual: str = Field("", max_length=3500)


@router.post("/escrever")
def escrever(d: EscreverIn, db: Session = Depends(sessao)):
    """A IA escreve (ou melhora) o texto de um comunicado ou follow-up."""
    try:
        texto = gestor.escrever(db, d.instrucao, d.texto_atual)
        db.commit()
    except provedores.ErroProvedor as e:
        raise HTTPException(502, str(e)) from None
    return {"texto": texto}


@router.get("/uso")
def uso(dias: int = Query(30, ge=1, le=365), db: Session = Depends(sessao)):
    c = configuracao.obter(db)
    precos = c.precos or {}
    linhas = list(db.scalars(select(AtUso).where(AtUso.criado_em >= agora() - timedelta(days=dias))))

    prop = custos_ia.proporcao_cache(linhas)

    def custo(u: AtUso) -> float:  # tabela oficial (cache e fora do pico) ou o preço informado
        v = custos_ia.custo_linha(u.provedor, u.modelo, u.criado_em, u.tokens_entrada, u.tokens_cache, u.tokens_saida,
                                  precos, prop)
        return v or 0.0

    por_agente: dict[str, dict] = {}
    for u in linhas:
        a = por_agente.setdefault(u.agente, {"chamadas": 0, "tokens": 0, "custo": 0.0, "erros": 0})
        a["chamadas"] += 1
        a["tokens"] += u.tokens_entrada + u.tokens_saida
        a["custo"] += custo(u)
        a["erros"] += 1 if u.erro else 0
    return {"dias": dias, "por_agente": {k: {**v, "custo": round(v["custo"], 4)} for k, v in por_agente.items()},
            "tokens": sum(u.tokens_entrada + u.tokens_saida for u in linhas),
            "custo": round(sum(custo(u) for u in linhas), 4)}


# --- agenda ---------------------------------------------------------------------------------------

def _painel_url() -> str:
    return f"{config().app_url.rstrip('/')}/admin/atendimento" if config().app_url else ""


def _link_agenda(token: str, request: Request | None = None) -> str:
    # o Google e o Outlook só assinam endereço completo: sem app_url, vale o endereço por onde a administração entrou
    raiz = (config().app_url or (str(request.base_url) if request else "")).rstrip("/")
    return f"{raiz}/api/publico/atendimento/agenda.ics?token={token}"


@router.get("/agenda")
def ver_agenda(de: datetime | None = None, dias: int = Query(14, ge=1, le=62), db: Session = Depends(sessao)):
    from app.core import escritorios as regras
    inicio = (de.astimezone(regras.BRASILIA) if de else datetime.now(regras.BRASILIA)).date()
    evs = agenda.eventos(db, inicio, inicio + timedelta(days=dias - 1))
    cfg = configuracao.obter(db)
    return {"de": inicio, "dias": dias, "eventos": evs, "link_criado": bool(cfg.agenda_token_cifrado)}


@router.post("/agenda/link")
def link_da_agenda(request: Request, novo: bool = False, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    """Mostra o link .ics para assinar no Google Agenda ou no Outlook (novo=true troca o link e desliga o antigo)."""
    t = configuracao.token_agenda(db, novo=novo)
    db.commit()
    log.info("Atendimento: link da agenda %s pela administração (usuário %s)", "trocado" if novo else "mostrado", adm.id)
    return {"url": _link_agenda(t, request)}


@publico.get("/api/publico/atendimento/agenda.ics")
def agenda_ics(token: str = Query("", max_length=200), db: Session = Depends(sessao)):
    cfg = configuracao.obter(db)
    if not token or not cfg.agenda_token_cifrado or \
            not hmac.compare_digest(token, cripto.decifrar_texto(cfg.agenda_token_cifrado)):
        raise HTTPException(404, "Não encontrado.")
    return Response(agenda.ics(db, _painel_url()), media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "no-store", "Content-Disposition": 'inline; filename="atendimento.ics"'})
