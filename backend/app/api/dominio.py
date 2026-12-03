"""Rotas do escritório para ligar uma empresa à API do Domínio."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.empresas import _obter
from app.api.escopo import escritorio_atual
from app.core import cripto
from app.core.db import sessao
from app.dominio.cliente import DominioErro, ativar as ativar_chave, consultar_ativacao
from app.dominio.entrada import considerar_notas
from app.dominio.token import cliente_de_teste, emissor_configurado, obter, obter_detalhe
from app.fiscal.documentos import limpar_cnpj
from app.jobs import acordar_dominio
from app.models import DominioEmpresa, DominioEnvio, agora

router = APIRouter(prefix="/api", tags=["dominio"])

class ChaveIn(BaseModel):
    chave: str = Field(min_length=1, max_length=500)


class AtivarIn(ChaveIn):
    boxe: bool = False


class ConferenciaOut(BaseModel):
    nome_contabilidade: str
    nome_cliente: str
    cnpj: str


class DominioOut(BaseModel):
    ligada: bool
    nome_contabilidade: str | None = None
    nome_cliente: str | None = None
    cnpj_confirmado: str | None = None
    boxe: bool = False
    ativada_em: datetime | None = None
    contagens: dict[str, int]
    ultima_mensagem: str | None = None


def _http(e: DominioErro) -> HTTPException:
    if "não está configurada" in str(e):
        return HTTPException(503, "A integração com o Domínio não está configurada.")
    return HTTPException(502, str(e))


def _conferir(chave: str, cnpj_empresa: str) -> tuple[str, str, str]:
    try:
        nomes = consultar_ativacao(obter(), chave.strip(), cliente_de_teste())
    except DominioErro as e:
        raise _http(e) from None
    cnpj = limpar_cnpj(nomes[2])
    if cnpj != limpar_cnpj(cnpj_empresa):
        raise HTTPException(422, "O CNPJ desta chave é de outra empresa.")
    return nomes[0], nomes[1], cnpj


@router.get("/dominio/token")
def token_do_dia():
    """Só o processo que guarda o client_secret. A chave interna é exigida pelo middleware."""
    if not emissor_configurado():
        raise HTTPException(404, "Não encontrado.")
    try:
        acesso, expira = obter_detalhe()
    except DominioErro:
        raise HTTPException(503, "token do Domínio indisponível") from None
    return {"access_token": acesso, "expires_in": expira}


@router.post("/empresas/{empresa_id}/dominio/conferir", response_model=ConferenciaOut)
def conferir(empresa_id: int, dados: ChaveIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    empresa = _obter(db, empresa_id, esc)
    contabilidade, cliente, cnpj = _conferir(dados.chave, empresa.cnpj)
    return ConferenciaOut(nome_contabilidade=contabilidade, nome_cliente=cliente, cnpj=cnpj)


@router.post("/empresas/{empresa_id}/dominio/ativar", response_model=DominioOut)
def ativar(empresa_id: int, dados: AtivarIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    empresa = _obter(db, empresa_id, esc)
    contabilidade, cliente, cnpj = _conferir(dados.chave, empresa.cnpj)
    try:
        integration = ativar_chave(obter(), dados.chave.strip(), cliente_de_teste())
    except DominioErro as e:
        raise _http(e) from None
    lig = db.get(DominioEmpresa, empresa.id) or DominioEmpresa(empresa_id=empresa.id)
    lig.chave_contador_cifrada = cripto.cifrar_texto(dados.chave.strip())
    lig.integration_key_cifrada = cripto.cifrar_texto(integration)
    lig.boxe = dados.boxe
    lig.ativada_em = agora()
    lig.nome_contabilidade = contabilidade
    lig.nome_cliente = cliente
    lig.cnpj_confirmado = cnpj
    db.add(lig)
    db.flush()
    considerar_notas(db, empresa.id)
    db.commit()
    acordar_dominio()
    return _painel(db, lig)


@router.get("/empresas/{empresa_id}/dominio", response_model=DominioOut)
def painel(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    empresa = _obter(db, empresa_id, esc)
    return _painel(db, db.get(DominioEmpresa, empresa.id))


@router.post("/empresas/{empresa_id}/dominio/desligar", response_model=DominioOut)
def desligar(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    empresa = _obter(db, empresa_id, esc)
    lig = db.get(DominioEmpresa, empresa.id)
    if lig is not None:
        lig.chave_contador_cifrada = None
        lig.integration_key_cifrada = None
        lig.ativada_em = None
        lig.nome_contabilidade = None
        lig.nome_cliente = None
        lig.cnpj_confirmado = None
        lig.boxe = False
        db.commit()
    return _painel(db, lig)


def _painel(db: Session, lig: DominioEmpresa | None) -> DominioOut:
    ligada = lig is not None and lig.ativada_em is not None and bool(lig.integration_key_cifrada)
    contagens = {s: 0 for s in ("pendente", "enviado", "armazenado", "erro")}
    ultima = None
    if lig is not None:
        linhas = db.execute(
            select(DominioEnvio.status, func.count()).where(DominioEnvio.empresa_id == lig.empresa_id)
            .group_by(DominioEnvio.status)
        ).all()
        for status, n in linhas:
            if status in contagens:
                contagens[status] = n
        ultima = db.scalar(
            select(DominioEnvio.mensagem)
            .where(DominioEnvio.empresa_id == lig.empresa_id, DominioEnvio.status == "erro", DominioEnvio.mensagem.is_not(None))
            .order_by(DominioEnvio.atualizado_em.desc(), DominioEnvio.id.desc())
            .limit(1)
        )
    return DominioOut(
        ligada=ligada,
        nome_contabilidade=lig.nome_contabilidade if lig else None,
        nome_cliente=lig.nome_cliente if lig else None,
        cnpj_confirmado=lig.cnpj_confirmado if lig else None,
        boxe=bool(lig.boxe) if lig else False,
        ativada_em=lig.ativada_em if ligada else None,
        contagens=contagens,
        ultima_mensagem=ultima,
    )
