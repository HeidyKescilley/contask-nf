"""Administração > Cobranças: mensalidades e cobranças avulsas do Asaas de todos os clientes.

O suporte gera a assinatura (vencimento todo dia 15) ou um boleto avulso, reenvia o boleto por e-mail,
cancela cobrança em aberto e confere tudo no Asaas. Os e-mails saem pelo e-mail do Contask.
"""
from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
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
    ciclo: str = "mensal"


class DadosAssinatura(BaseModel):
    plano: str
    cpf_cnpj: str
    forma: str = "BOLETO"
    nome_cobranca: str = Field(default="", max_length=200)
    email_cobranca: str = Field(default="", max_length=200)
    ciclo: str = "mensal"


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


ESTORNO = {"REFUNDED", "REFUND_REQUESTED", "REFUND_IN_PROGRESS", "CHARGEBACK_REQUESTED", "CHARGEBACK_DISPUTE",
           "AWAITING_CHARGEBACK_REVERSAL"}
PAGO_TODO = cobranca.PAGO | {"DUNNING_RECEIVED"}


def _mes(d: date) -> str:
    return d.isoformat()[:7]


def historico_dados(db: Session, de: date, ate: date, escritorio_id: int | None = None) -> dict:
    """Histórico de cobrança e recebimento no período: cobrado pelo vencimento, recebido pela data do pagamento.

    Uma cobrança entra se venceu ou foi paga no período. Cancelada não conta como cobrada; estornada conta
    como cobrada e aparece à parte (o dinheiro voltou)."""
    from sqlalchemy import and_, or_
    if ate < de:
        raise HTTPException(422, "A data final é antes da inicial.")
    if (ate - de).days > 366 * 5:
        raise HTTPException(422, "Escolha um período de até 5 anos.")
    q = select(Cobranca).where(or_(and_(Cobranca.vencimento >= de, Cobranca.vencimento <= ate),
                                   and_(Cobranca.pago_em >= de, Cobranca.pago_em <= ate)))
    if escritorio_id is not None:
        _esc(db, escritorio_id)
        q = q.where(Cobranca.escritorio_id == escritorio_id)
    itens = list(db.scalars(q.order_by(Cobranca.vencimento.desc(), Cobranca.criado_em.desc())))
    nomes = {e.id: e.nome for e in db.scalars(select(Escritorio))}
    hoje = regras.hoje()
    zero = lambda: {"cobrado": 0.0, "recebido": 0.0, "aberto": 0.0, "vencido": 0.0, "estornado": 0.0, "cancelado": 0.0,  # noqa: E731
                    "cobrancas": 0, "pagamentos": 0}
    total, meses, clientes = zero(), {}, {}

    def somar(mes: str, esc: int, campo: str, v: float, conta: str | None = None):
        for alvo in (total, meses.setdefault(mes, zero()), clientes.setdefault(esc, zero())):
            alvo[campo] = round(alvo[campo] + v, 2)
            if conta:
                alvo[conta] += 1

    for c in itens:
        v = float(c.valor)
        no_periodo = de <= c.vencimento <= ate
        if no_periodo:
            mes = _mes(c.vencimento)
            if c.situacao == "DELETED":
                somar(mes, c.escritorio_id, "cancelado", v)
            else:
                somar(mes, c.escritorio_id, "cobrado", v, "cobrancas")
                if c.situacao in cobranca.EM_ABERTO:
                    somar(mes, c.escritorio_id, "aberto", v)
                    if c.situacao == "OVERDUE" or c.vencimento < hoje:
                        somar(mes, c.escritorio_id, "vencido", v)
                elif c.situacao in ESTORNO:
                    somar(mes, c.escritorio_id, "estornado", v)
        if c.situacao in PAGO_TODO and c.pago_em and de <= c.pago_em <= ate:
            somar(_mes(c.pago_em), c.escritorio_id, "recebido", v, "pagamentos")
    # todos os meses do período, mesmo os vazios (o gráfico e a tabela não pulam mês)
    lista_meses, m = [], date(de.year, de.month, 1)
    while m <= ate:
        lista_meses.append({"mes": _mes(m), **meses.get(_mes(m), zero())})
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    por_cliente = sorted(({"escritorio_id": k, "escritorio": nomes.get(k), **v} for k, v in clientes.items()),
                         key=lambda x: (-x["recebido"], -x["cobrado"], x["escritorio"] or ""))
    pagas = [c for c in itens if c.situacao in PAGO_TODO and c.pago_em and c.vencimento and de <= c.pago_em <= ate]
    em_dia = sum(1 for c in pagas if c.pago_em <= c.vencimento)
    return {
        "de": de.isoformat(), "ate": ate.isoformat(), "escritorio_id": escritorio_id,
        "escritorio": nomes.get(escritorio_id) if escritorio_id else None,
        "total": {**total, "inadimplencia": round(100 * total["vencido"] / total["cobrado"], 1) if total["cobrado"] else None,
                  "pagos_em_dia": round(100 * em_dia / len(pagas), 1) if pagas else None},
        "meses": lista_meses, "clientes": por_cliente,
        "lancamentos": [cobranca.cobranca_json(c, nomes.get(c.escritorio_id)) for c in itens],
    }


@router.get("/historico")
def historico(de: date, ate: date, escritorio_id: int | None = None,
              formato: str = Query("json", pattern="^(json|csv)$"),
              db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    h = historico_dados(db, de, ate, escritorio_id)
    if formato == "json":
        return h
    import csv
    import io
    br = lambda v: f"{v:.2f}".replace(".", ",")  # noqa: E731
    dbr = lambda iso: "/".join(reversed(iso.split("-"))) if iso else ""  # noqa: E731
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Cliente", "Tipo", "Descrição", "Valor (R$)", "Vencimento", "Pago em", "Situação", "Forma", "Cobrança Asaas"])
    for c in h["lancamentos"]:
        w.writerow([c["escritorio"] or f"Conta {c['escritorio_id']}", "Mensalidade" if c["tipo"] == "mensalidade" else "Avulsa",
                    c["descricao"] or "", br(c["valor"]), dbr(c["vencimento"]), dbr(c["pago_em"]), c["situacao_nome"],
                    c["forma_nome"] or "", c["id"]])
    nome = f"cobrancas_{de.isoformat()}_{ate.isoformat()}{f'_conta{escritorio_id}' if escritorio_id else ''}.csv"
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.post("/assinatura")
def gerar_assinatura(d: NovaAssinatura, tarefas: BackgroundTasks, db: Session = Depends(sessao),
                     adm: Usuario = Depends(exigir_admin)):
    """Assinatura mensal ou anual com vencimento no dia 15; o boleto em aberto vai por e-mail na hora."""
    e = _esc(db, d.escritorio_id)
    cobranca.contratar(db, e, adm, d.plano, d.forma, d.cpf_cnpj, ciclo=d.ciclo)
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
    cobranca.contratar(db, e, adm, d.plano, d.forma, d.cpf_cnpj, nome_cobranca=d.nome_cobranca, email_cobranca=em,
                       ciclo=d.ciclo)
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
