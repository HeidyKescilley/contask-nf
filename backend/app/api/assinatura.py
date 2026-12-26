"""Plano e pagamento da própria conta (tela /assinatura) e o webhook do Asaas.

As rotas /api/assinatura continuam abertas quando o teste venceu ou a mensalidade está em aberto
(core/seguranca.ROTAS_COM_PAGAMENTO_PENDENTE): é por elas que a pessoa volta a ter acesso.
"""
from __future__ import annotations

import hmac
import logging

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import email, planos
from app.core.config import config
from app.core.db import sessao
from app.core.escritorios import motivo_bloqueio
from app.models import Assinatura, DescontoAssinatura, Empresa, Escritorio
from app.reforma import cnd
from app.pagamento import asaas, cobranca, desconto, oferta

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/assinatura", tags=["assinatura"])
publico = APIRouter(tags=["assinatura"])


class Contratar(BaseModel):
    plano: str
    forma: str = "PIX"
    cpf_cnpj: str
    ciclo: str = "mensal"  # mensal | anual (anual: 10 mensalidades por 12 meses)


def _conta(request: Request, db: Session) -> Escritorio:
    return db.get(Escritorio, request.state.usuario.escritorio_id)


def _estado(db: Session, esc: Escritorio) -> dict:
    a = db.get(Assinatura, esc.id)
    sugerido = a.cpf_cnpj if a else db.scalar(select(Empresa.cnpj).where(
        Empresa.escritorio_id == esc.id, Empresa.is_contabilidade.is_(True)))
    disponivel = asaas.configurado()
    return {
        "disponivel": disponivel,
        "ambiente_testes": disponivel and config().asaas_ambiente != "producao",
        "conta": {"tipo": esc.tipo, "produto": esc.produto, "situacao": esc.situacao, "teste_ate": esc.teste_ate,
                  "plano": esc.plano, "uso_livre": bool(esc.uso_livre), "pago_ate": esc.proximo_vencimento if esc.situacao == "ativo" else None,
                  "cnpjs": planos.cnpjs_em_uso(db, esc.id)},
        "bloqueio": motivo_bloqueio(esc),
        "assinatura": cobranca.resumo(a),
        "certidoes_ativas": cnd.ligada(),
        "planos": [p for p in planos.catalogo() if planos.serve(planos.PLANOS[p["codigo"]], esc)],
        "formas": [{"codigo": k, "nome": v} for k, v in asaas.FORMAS.items()],
        "cpf_cnpj_sugerido": sugerido or "",
        "desconto": _desconto(db, esc),
        "oferta": oferta.vigente(db, esc),
        "meses_cobrados_no_anual": cobranca.MESES_COBRADOS_NO_ANUAL,
    }


def _desconto(db: Session, esc: Escritorio) -> dict | None:
    """Desconto dado pela administração, enquanto vale (o que já acabou não aparece para o cliente)."""
    d = desconto.json(db.get(DescontoAssinatura, esc.id), None, cobranca.DIA_VENCIMENTO)
    return None if d is None or d["encerrado"] else d


@router.get("")
def ver(request: Request, db: Session = Depends(sessao)):
    return _estado(db, _conta(request, db))


@router.post("")
def contratar(d: Contratar, request: Request, db: Session = Depends(sessao)):
    esc = _conta(request, db)
    from app.core.demonstracao import exigir_conta_real
    exigir_conta_real(db, esc.id, "a contratação de plano")
    u = request.state.usuario
    cobranca.contratar(db, esc, u, d.plano, d.forma, d.cpf_cnpj, u.email, ciclo=d.ciclo)
    return _estado(db, esc)


@router.post("/atualizar")
def atualizar(request: Request, db: Session = Depends(sessao)):
    """Botão "Já paguei": confere no Asaas sem esperar o aviso automático."""
    esc = _conta(request, db)
    a = db.get(Assinatura, esc.id)
    if a is not None and a.situacao != "cancelada" and asaas.configurado():
        try:
            cobranca.sincronizar(db, a)
            db.commit()
        except asaas.ErroAsaas as e:
            return JSONResponse({"detail": str(e)}, status_code=502)
    db.refresh(esc)
    return _estado(db, esc)


@router.post("/cancelar")
def cancelar(request: Request, db: Session = Depends(sessao)):
    esc = _conta(request, db)
    cobranca.cancelar(db, esc, request.state.usuario)
    return _estado(db, esc)


def _enviar(para: list[str], assunto: str, texto: str) -> None:
    if not email.configurado():
        return
    try:
        email.enviar(para, assunto, texto)
    except email.ErroEmail as e:
        log.warning("Aviso de pagamento não enviado: %s", e)


def _whatsapp(para: list[str], assunto: str, texto: str) -> None:
    """Se ligado em Administração > Atendimento, o aviso também entra na fila do WhatsApp."""
    from app.atendimento import gestor as atendimento
    from app.core.db import nova_sessao
    try:
        with nova_sessao() as db:
            atendimento.avisar_cobranca_por_emails(db, para, assunto, texto)
    except Exception:  # noqa: BLE001
        log.exception("Aviso de cobrança pelo WhatsApp não entrou na fila")


@publico.post("/api/publico/asaas")
def webhook(request: Request, tarefas: BackgroundTasks, corpo: dict = Body(...), db: Session = Depends(sessao)):
    """Avisos do Asaas (cobrança criada, paga, vencida, assinatura removida). Responde 200 depressa: o Asaas
    pausa a fila depois de 15 falhas seguidas. Os e-mails saem depois da resposta."""
    token = config().asaas_webhook_token
    recebido = request.headers.get("asaas-access-token", "")
    if token is None or not token.get_secret_value().strip() or not hmac.compare_digest(
            recebido.encode(), token.get_secret_value().strip().encode()):
        return JSONResponse({"detail": "Token inválido."}, status_code=401)
    for para, assunto, texto in cobranca.aplicar_evento(db, corpo):
        tarefas.add_task(_enviar, para, assunto, texto)
        tarefas.add_task(_whatsapp, para, assunto, texto)
    return {"ok": True}
