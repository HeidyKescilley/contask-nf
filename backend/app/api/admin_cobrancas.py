"""Administração > Cobranças: mensalidades e cobranças avulsas do Asaas de todos os clientes.

O suporte gera a assinatura (vencimento todo dia 15) ou um boleto avulso, reenvia o boleto por e-mail,
cancela cobrança em aberto e confere tudo no Asaas. Os e-mails saem pelo e-mail do Contask.
"""
from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.admin import exigir_admin
from app.core import email, planos
from app.core import escritorios as regras
from app.core.config import config
from app.core.db import sessao
from app.models import Assinatura, Cobranca, DescontoAssinatura, Empresa, Escritorio, Usuario
from app.pagamento import asaas, cobranca, desconto

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/cobrancas", tags=["admin"])


class NovaAssinatura(BaseModel):
    escritorio_id: int
    plano: str
    cpf_cnpj: str
    forma: str = "BOLETO"


class DadosAssinatura(BaseModel):
    plano: str
    cpf_cnpj: str
    forma: str = "BOLETO"
    nome_cobranca: str = Field(default="", max_length=200)
    email_cobranca: str = Field(default="", max_length=200)


class NovoDesconto(BaseModel):
    tipo: str = Field(pattern="^(percentual|valor)$")
    valor: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    meses: int = Field(ge=1, le=desconto.MAX_MESES)
    motivo: str = Field(default="", max_length=200)


class NovaAvulsa(BaseModel):
    escritorio_id: int
    valor: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    vencimento: date
    descricao: str = Field(default="", max_length=200)
    cpf_cnpj: str
    forma: str = "BOLETO"


def _enviar(para: list[str], assunto: str, texto: str) -> None:
    if not email.configurado():
        return
    try:
        email.enviar(para, assunto, texto)
    except email.ErroEmail as e:
        log.warning("E-mail de cobrança não enviado: %s", e)


def _esc(db: Session, escritorio_id: int) -> Escritorio:
    e = db.get(Escritorio, escritorio_id)
    if e is None:
        raise HTTPException(404, "Cliente não encontrado.")
    return e


def _mandar_abertas(db: Session, esc_id: int, tarefas: BackgroundTasks) -> int:
    """Boleto por e-mail das cobranças em aberto que ainda não foram enviadas."""
    if not email.configurado():
        return 0
    n = 0
    for c in db.scalars(select(Cobranca).where(Cobranca.escritorio_id == esc_id, Cobranca.situacao.in_(cobranca.EM_ABERTO))):
        av = cobranca.aviso_da_cobranca_nova(db, c)
        if av is not None:
            tarefas.add_task(_enviar, *av)
            n += 1
    db.commit()
    return n


@router.get("")
def listar(situacao: str = Query("abertas", pattern="^(abertas|vencidas|pagas|todas)$"),
           db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    nomes = {e.id: e.nome for e in db.scalars(select(Escritorio))}
    todas = list(db.scalars(select(Cobranca).order_by(Cobranca.vencimento.desc(), Cobranca.criado_em.desc())))
    js = [cobranca.cobranca_json(c, nomes.get(c.escritorio_id)) for c in todas]
    hoje = regras.hoje()
    abertas = [c for c in js if c["situacao"] in cobranca.EM_ABERTO]
    vencidas = [c for c in abertas if c["vencida"]]
    pagas_mes = [c for c in js if c["situacao"] in cobranca.PAGO and c["pago_em"] and c["pago_em"][:7] == hoje.isoformat()[:7]]
    filtro = {"abertas": abertas, "vencidas": vencidas, "todas": js,
              "pagas": [c for c in js if c["situacao"] in cobranca.PAGO]}[situacao]
    # Contas para o formulário de nova cobrança
    cnpj = {e.escritorio_id: e.cnpj for e in db.scalars(select(Empresa).where(Empresa.is_contabilidade.is_(True)))}
    assin = {a.escritorio_id: a for a in db.scalars(select(Assinatura))}
    descontos = {x.escritorio_id: x for x in db.scalars(select(DescontoAssinatura))}
    contas = []
    for e in db.scalars(select(Escritorio).order_by(Escritorio.nome)):
        a = assin.get(e.id)
        contas.append({"id": e.id, "nome": e.nome, "tipo": e.tipo, "produto": e.produto, "situacao": e.situacao, "plano": e.plano,
                       "cnpjs": planos.cnpjs_em_uso(db, e.id), "cpf_cnpj": (a.cpf_cnpj if a else None) or cnpj.get(e.id) or "",
                       "email": next(iter(cobranca.emails_da_conta(db, e.id)), None),
                       "assinatura": cobranca.resumo(a), "desconto": _desconto_json(descontos.get(e.id), e, a)})
    soma = lambda xs: round(sum(c["valor"] for c in xs), 2)  # noqa: E731
    return {
        "disponivel": asaas.configurado(), "ambiente_testes": asaas.configurado() and config().asaas_ambiente != "producao",
        "email_configurado": email.configurado(), "dia_vencimento": cobranca.DIA_VENCIMENTO,
        "resumo": {"abertas": len(abertas), "valor_aberto": soma(abertas), "vencidas": len(vencidas),
                   "valor_vencido": soma(vencidas), "pagas_mes": len(pagas_mes), "valor_pago_mes": soma(pagas_mes)},
        "cobrancas": filtro, "contas": contas, "planos": planos.catalogo(),
    }


@router.post("/assinatura")
def gerar_assinatura(d: NovaAssinatura, tarefas: BackgroundTasks, db: Session = Depends(sessao),
                     adm: Usuario = Depends(exigir_admin)):
    """Assinatura mensal com vencimento todo dia 15; o boleto em aberto vai por e-mail na hora."""
    e = _esc(db, d.escritorio_id)
    cobranca.contratar(db, e, adm, d.plano, d.forma, d.cpf_cnpj)
    return {"enviados": _mandar_abertas(db, e.id, tarefas)}


@router.put("/assinatura/{escritorio_id}")
def alterar_assinatura(escritorio_id: int, d: DadosAssinatura, tarefas: BackgroundTasks, db: Session = Depends(sessao),
                       adm: Usuario = Depends(exigir_admin)):
    """Suporte muda o plano, a forma de pagamento e os dados de cobrança (cria a assinatura se não houver).
    Mudança de valor vale também para a mensalidade em aberto (o Asaas atualiza o boleto)."""
    e = _esc(db, escritorio_id)
    em = d.email_cobranca.strip()
    if em and ("@" not in em or "." not in em.split("@")[-1]):
        raise HTTPException(422, "E-mail de cobrança inválido.")
    cobranca.contratar(db, e, adm, d.plano, d.forma, d.cpf_cnpj, nome_cobranca=d.nome_cobranca, email_cobranca=em)
    return {"enviados": _mandar_abertas(db, e.id, tarefas), "assinatura": cobranca.resumo(db.get(Assinatura, e.id))}


def _desconto_json(d: DescontoAssinatura | None, e: Escritorio, a: Assinatura | None) -> dict | None:
    preco = a.valor if a is not None and a.situacao != "cancelada" else (
        planos.PLANOS[e.plano].preco if e.plano in planos.PLANOS else None)
    return desconto.json(d, preco, cobranca.DIA_VENCIMENTO)


@router.put("/desconto/{escritorio_id}")
def dar_desconto(escritorio_id: int, d: NovoDesconto, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    """Desconto na mensalidade por um número de meses (porcentagem ou reais). Troca o que houver."""
    e = _esc(db, escritorio_id)
    x = cobranca.dar_desconto(db, e, adm, d.tipo, d.valor, d.meses, d.motivo)
    return {"desconto": _desconto_json(x, e, db.get(Assinatura, e.id)),
            "assinatura": cobranca.resumo(db.get(Assinatura, e.id))}


@router.delete("/desconto/{escritorio_id}")
def tirar_desconto(escritorio_id: int, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    cobranca.tirar_desconto(db, _esc(db, escritorio_id), adm)
    return {"ok": True}


@router.post("/avulsa")
def gerar_avulsa(d: NovaAvulsa, tarefas: BackgroundTasks, db: Session = Depends(sessao),
                 adm: Usuario = Depends(exigir_admin)):
    e = _esc(db, d.escritorio_id)
    c = cobranca.criar_avulsa(db, e, adm, d.valor, d.vencimento, d.descricao, d.cpf_cnpj, d.forma)
    av = cobranca.aviso_da_cobranca_nova(db, c) if email.configurado() else None
    db.commit()
    if av is not None:
        tarefas.add_task(_enviar, *av)
    return cobranca.cobranca_json(c, e.nome)


@router.post("/atualizar")
def atualizar(db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    if not asaas.configurado():
        raise HTTPException(503, "O Asaas não está configurado no servidor.")
    try:
        return {"conferidas": cobranca.sincronizar_tudo(db)}
    except asaas.ErroAsaas as e:
        raise HTTPException(502, str(e)) from None


@router.post("/{cobranca_id}/reenviar")
def reenviar(cobranca_id: str, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    c = db.get(Cobranca, cobranca_id)
    if c is None:
        raise HTTPException(404, "Cobrança não encontrada.")
    if c.situacao not in cobranca.EM_ABERTO:
        raise HTTPException(409, "Só dá para reenviar cobrança em aberto ou vencida.")
    if not email.configurado():
        raise HTTPException(503, "O e-mail do sistema não está configurado.")
    av = cobranca.aviso_da_cobranca(db, c, "vencida" if c.vencimento < regras.hoje() else "nova")
    if av is None:
        raise HTTPException(422, "A conta não tem e-mail ativo ou a cobrança não tem link.")
    try:
        email.enviar(*av)
    except email.ErroEmail as e:
        raise HTTPException(502, str(e)) from None
    c.email_enviado_em = cobranca._agora()
    db.commit()
    return {"para": av[0]}


@router.post("/{cobranca_id}/cancelar")
def cancelar(cobranca_id: str, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    c = db.get(Cobranca, cobranca_id)
    if c is None:
        raise HTTPException(404, "Cobrança não encontrada.")
    cobranca.cancelar_cobranca(db, c, adm)
    return cobranca.cobranca_json(c)


@router.post("/assinatura/{escritorio_id}/cancelar")
def cancelar_assinatura(escritorio_id: int, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    cobranca.cancelar(db, _esc(db, escritorio_id), adm)
    return {"ok": True}
