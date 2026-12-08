"""Área do desenvolvedor (com login): chaves da API pública, padrões da API por empresa, envio mensal dos XMLs
e o registro das chamadas."""
from __future__ import annotations

from datetime import timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.emissor import _empresa, certificado_emissor, emite_por_procuracao
from app.api.escopo import escritorio_atual
from app.core import chaves_api
from app.core.db import sessao
from app.emissor import envio_mensal
from app.emissor.envio_email import ErroEnvio, destinatarios
from app.models import (
    ApiEmpresa, ApiRequisicao, ChaveApi, Empresa, EnvioMensal, EnvioMensalLog, ServicoEmissor, Usuario, agora,
)

router = APIRouter(prefix="/api/desenvolvedor", tags=["desenvolvedor"])


def _utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _nome_empresa(e: Empresa | None) -> str | None:
    return (e.apelido or e.nome_fantasia or e.razao_social) if e else None


# ---------------------------------------------------------------------------
# Chaves
# ---------------------------------------------------------------------------

class ChaveIn(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    ambiente: str = Field("producao", pattern="^(producao|homologacao)$")
    empresa_id: int | None = None


def _chave_out(db: Session, c: ChaveApi) -> dict:
    u = db.get(Usuario, c.criado_por_id) if c.criado_por_id else None
    e = db.get(Empresa, c.empresa_id) if c.empresa_id else None
    return {"id": c.id, "nome": c.nome, "prefixo": c.prefixo, "ambiente": c.ambiente,
            "empresa": {"id": e.id, "nome": _nome_empresa(e), "cnpj": e.cnpj} if e else None,
            "criado_por": (u.nome or u.email) if u else None, "criado_em": _utc(c.criado_em),
            "ultimo_uso_em": _utc(c.ultimo_uso_em), "revogada_em": _utc(c.revogada_em)}


@router.get("/chaves")
def listar_chaves(db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    chaves = db.scalars(select(ChaveApi).where(ChaveApi.escritorio_id == esc)
                        .order_by(ChaveApi.revogada_em.is_not(None), ChaveApi.id.desc()))
    return [_chave_out(db, c) for c in chaves]


@router.post("/chaves", status_code=201)
def criar_chave(d: ChaveIn, request: Request, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    ativas = db.scalar(select(func.count()).select_from(ChaveApi)
                       .where(ChaveApi.escritorio_id == esc, ChaveApi.revogada_em.is_(None)))
    if ativas >= chaves_api.MAX_CHAVES_ATIVAS:
        raise HTTPException(409, f"Limite de {chaves_api.MAX_CHAVES_ATIVAS} chaves ativas. Revogue as que não usa mais.")
    if d.empresa_id is not None:
        _empresa(db, d.empresa_id, esc)
    nome = " ".join(d.nome.split())
    if not nome:
        raise HTTPException(422, "Dê um nome à chave (ex.: Sistema de vendas).")
    chave, prefixo, h = chaves_api.gerar(d.ambiente)
    c = ChaveApi(escritorio_id=esc, nome=nome, prefixo=prefixo, hash=h, ambiente=d.ambiente, empresa_id=d.empresa_id,
                 criado_por_id=request.state.usuario.id)
    db.add(c)
    db.commit()
    # A chave inteira só aparece aqui: no banco fica só o hash
    return {**_chave_out(db, c), "chave": chave}


@router.delete("/chaves/{chave_id}")
def revogar_chave(chave_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    c = db.get(ChaveApi, chave_id)
    if c is None or c.escritorio_id != esc:
        raise HTTPException(404, "Chave não encontrada.")
    if c.revogada_em is None:
        c.revogada_em = agora()
        db.commit()
    return _chave_out(db, c)


# ---------------------------------------------------------------------------
# Empresas: padrões da API e envio mensal
# ---------------------------------------------------------------------------

def _envio_out(db: Session, e: Empresa) -> dict:
    cfg = db.get(EnvioMensal, e.id)
    hist = db.scalars(select(EnvioMensalLog).where(EnvioMensalLog.empresa_id == e.id)
                      .order_by(EnvioMensalLog.id.desc()).limit(6))
    pendente = None
    if cfg and cfg.ativo:
        alvo = envio_mensal.mes_anterior(envio_mensal.hoje())
        if cfg.ultimo_mes is None or cfg.ultimo_mes < alvo:
            pendente = alvo
    return {
        "ativo": bool(cfg and cfg.ativo), "para": cfg.para if cfg else "",
        "ultimo_mes": cfg.ultimo_mes if cfg else None, "ultimo_erro": cfg.ultimo_erro if cfg else None,
        "proximo": _proximo_envio(cfg), "mes_pendente": pendente,
        "historico": [{"id": h.id, "mes": h.mes, "para": h.para, "notas": h.notas, "situacao": h.situacao,
                       "erro": h.erro, "automatico": h.automatico, "criado_em": _utc(h.criado_em)} for h in hist],
    }


def _proximo_envio(cfg: EnvioMensal | None) -> dict | None:
    """Data do próximo envio automático e o mês que ele leva."""
    if cfg is None or not cfg.ativo:
        return None
    hoje = envio_mensal.hoje()
    alvo = envio_mensal.mes_anterior(hoje)
    if cfg.ultimo_mes is None or cfg.ultimo_mes < alvo:
        return {"data": hoje, "mes": alvo}  # sai na próxima verificação (a partir das 7h)
    ano, mes = (hoje.year + 1, 1) if hoje.month == 12 else (hoje.year, hoje.month + 1)
    from datetime import date
    return {"data": date(ano, mes, 1), "mes": f"{hoje.year:04d}-{hoje.month:02d}"}


def _padroes_out(db: Session, e: Empresa) -> dict:
    p = db.get(ApiEmpresa, e.id)
    s = db.get(ServicoEmissor, p.servico_id) if p and p.servico_id else None
    return {"servico_id": s.id if s and s.ativo else None, "enviar_email": bool(p and p.enviar_email)}


@router.get("/empresas")
def empresas(db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Empresas que emitem NFS-e, com os padrões da API e o envio mensal de cada uma."""
    lista = db.scalars(select(Empresa).where(Empresa.escritorio_id == esc, Empresa.emite_nfse.is_(True))
                       .order_by(Empresa.razao_social))
    return [{"id": e.id, "nome": _nome_empresa(e), "razao_social": e.razao_social, "cnpj": e.cnpj, "ativa": e.ativa,
             "certificado": _certificado_out(db, e), "padroes": _padroes_out(db, e), "envio_mensal": _envio_out(db, e)}
            for e in lista]


def _certificado_out(db: Session, e: Empresa) -> dict | None:
    """Certificado que a API usa: o e-CNPJ da própria empresa ou, por procuração, o da contabilidade."""
    from app.core.certificados import situacao_validade
    c = certificado_emissor(db, e)
    if c is None:
        return None
    return {"titular_nome": c.titular_nome, "titular_doc": c.titular_doc, "validade": c.validade,
            "situacao": situacao_validade(c.validade), "procuracao": emite_por_procuracao(db, e)}


@router.put("/empresas/{empresa_id}/certificado")
async def enviar_certificado(empresa_id: int, arquivo: UploadFile | None = File(None), senha: str | None = Form(None),
                             db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Certificado A1 da própria empresa (e-CNPJ do mesmo CNPJ). Sem ele, a API usa a procuração da contabilidade."""
    from app.api import empresas as rotas_empresas
    from app.core.certificados import salvar_certificado
    from app.core.escritorios import conta_empresa
    from app.fiscal.documentos import raiz_cnpj
    from app.jobs import acordar_fila
    e = _empresa(db, empresa_id, esc)
    pfx, senha_ok, info = await rotas_empresas._ler_certificado(arquivo, senha)
    if info.tipo != "e-CNPJ" or raiz_cnpj(info.titular_doc) != raiz_cnpj(e.cnpj):
        raise HTTPException(422, f"Envie o e-CNPJ A1 da própria empresa (CNPJ {e.cnpj}). O certificado da contabilidade "
                                 "vale por procuração e fica no cadastro da contabilidade, em Empresas.")
    if e.is_contabilidade and not conta_empresa(db, esc):
        raise HTTPException(409, "Este é o certificado da contabilidade: troque pelo cadastro da contabilidade, em Empresas.")
    antigo = e.certificado_id
    e.certificado_id = salvar_certificado(db, pfx, senha_ok, info, escritorio_id=esc).id
    if not e.is_contabilidade:
        e.modo_certificado = "proprio"
    db.flush()
    if antigo != e.certificado_id:
        rotas_empresas._remover_cert_orfao(db, antigo)
    from app.models import SyncEstado
    sync = db.get(SyncEstado, e.id)
    if sync and sync.situacao in ("erro_certificado", "sem_procuracao"):
        sync.situacao, sync.ultimo_erro = "nunca_buscada" if not sync.ultimo_nsu else "em_dia", None
    if e.ativa:  # certificado novo: a busca no ADN tenta de novo com ele
        rotas_empresas._agendar_busca_inicial(db, e)
    db.commit()
    acordar_fila()
    return _certificado_out(db, e)


class PadroesIn(BaseModel):
    servico_id: int | None = None
    enviar_email: bool = False


@router.put("/empresas/{empresa_id}/padroes")
def salvar_padroes(empresa_id: int, d: PadroesIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = _empresa(db, empresa_id, esc)
    if d.servico_id is not None:
        s = db.get(ServicoEmissor, d.servico_id)
        if s is None or s.empresa_id != e.id or not s.ativo:
            raise HTTPException(404, "Serviço não encontrado nesta empresa.")
    p = db.get(ApiEmpresa, e.id) or ApiEmpresa(empresa_id=e.id)
    p.servico_id, p.enviar_email = d.servico_id, d.enviar_email
    db.add(p)
    db.commit()
    return _padroes_out(db, e)


class EnvioMensalIn(BaseModel):
    ativo: bool
    para: str = Field("", max_length=1200)


@router.put("/empresas/{empresa_id}/envio-mensal")
def salvar_envio_mensal(empresa_id: int, d: EnvioMensalIn, db: Session = Depends(sessao),
                        esc: int = Depends(escritorio_atual)):
    e = _empresa(db, empresa_id, esc)
    cfg = db.get(EnvioMensal, e.id)
    para = ""
    if d.ativo or d.para.strip():
        try:
            para = ", ".join(destinatarios(d.para))
        except ErroEnvio as ex:
            raise HTTPException(422, str(ex)) from None
    if cfg is None:
        # Ligado agora: o mês anterior conta como coberto; o primeiro envio automático é o do mês corrente
        cfg = EnvioMensal(empresa_id=e.id, ultimo_mes=envio_mensal.mes_anterior(envio_mensal.hoje()), tentativas=0)
        db.add(cfg)
    elif d.ativo and not cfg.ativo:
        cfg.ultimo_mes = max(cfg.ultimo_mes or "", envio_mensal.mes_anterior(envio_mensal.hoje()))
    cfg.ativo, cfg.para = d.ativo, para
    if d.ativo:
        cfg.ultimo_erro, cfg.tentativas = None, 0
    db.commit()
    return _envio_out(db, e)


class EnviarAgoraIn(BaseModel):
    mes: str = Field(pattern=r"^\d{4}-\d{2}$")
    para: str | None = Field(None, max_length=1200)


@router.post("/empresas/{empresa_id}/envio-mensal/enviar")
def enviar_agora(empresa_id: int, d: EnviarAgoraIn, request: Request, db: Session = Depends(sessao),
                 esc: int = Depends(escritorio_atual)):
    """Envia agora os XMLs de um mês (o atual até hoje ou um mês passado)."""
    from app.core.escritorios import CONTRATE, exigir_plano
    e = _empresa(db, empresa_id, esc)
    exigir_plano(db, esc, f"O envio dos XMLs por e-mail não faz parte do teste grátis. {CONTRATE}")
    cfg = db.get(EnvioMensal, e.id)
    para = (d.para or "").strip() or (cfg.para if cfg else "")
    try:
        reg = envio_mensal.enviar_mes(db, e, para, d.mes, automatico=False, usuario_id=request.state.usuario.id)
    except ErroEnvio as ex:
        raise HTTPException(ex.status, str(ex)) from None
    if cfg is not None and cfg.ativo and d.mes == envio_mensal.mes_anterior(envio_mensal.hoje()):
        cfg.ultimo_mes, cfg.tentativas, cfg.ultimo_erro = max(cfg.ultimo_mes or "", d.mes), 0, None
        db.commit()
    return {"mes": reg.mes, "para": reg.para, "notas": reg.notas, "situacao": reg.situacao}


# ---------------------------------------------------------------------------
# Registro das chamadas
# ---------------------------------------------------------------------------

@router.get("/requisicoes")
def requisicoes(chave_id: int | None = None, erros: bool = False, limite: int = Query(100, ge=1, le=500),
                db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    stmt = select(ApiRequisicao).where(ApiRequisicao.escritorio_id == esc)
    if chave_id:
        stmt = stmt.where(ApiRequisicao.chave_id == chave_id)
    if erros:
        stmt = stmt.where(ApiRequisicao.status >= 400)
    nomes = {c.id: c.nome for c in db.scalars(select(ChaveApi).where(ChaveApi.escritorio_id == esc))}
    return [{"id": r.id, "chave": nomes.get(r.chave_id), "metodo": r.metodo, "caminho": r.caminho, "status": r.status,
             "duracao_ms": r.duracao_ms, "nota_id": r.nota_id, "erro": r.erro, "criado_em": _utc(r.criado_em)}
            for r in db.scalars(stmt.order_by(ApiRequisicao.id.desc()).limit(limite))]
