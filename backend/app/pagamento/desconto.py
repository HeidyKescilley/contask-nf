"""Desconto na mensalidade por cliente, dado na Administração > Cobranças.

O desconto é percentual ou em reais e vale por um número de mensalidades seguidas, a partir da próxima em
aberto ou a vencer (ou da primeira, se o cliente ainda não contratou). Depois volta o preço cheio do plano.

O Asaas não tem desconto por período na assinatura, então o valor é acertado aqui: cada mensalidade em aberto
recebe o valor do mês dela, e a assinatura fica com o valor da próxima que o Asaas vai gerar. É chamado ao dar
ou tirar o desconto, ao contratar, ao conferir no Asaas e quando o Asaas avisa uma mensalidade nova. Mensalidade
paga nunca muda. `Assinatura.valor` continua sendo o preço cheio do plano.
"""
from __future__ import annotations

import logging
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import escritorios as regras
from app.models import Assinatura, Cobranca, DescontoAssinatura, Escritorio
from app.pagamento import asaas

log = logging.getLogger(__name__)

MINIMO = Decimal("5.00")  # menor cobrança aceita pelo Asaas
MAX_MESES = 36
EM_ABERTO = {"PENDING", "OVERDUE"}
CENTAVO = Decimal("0.01")


def _brl(v) -> str:
    return f"R$ {Decimal(str(v)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def somar_meses(d: date, n: int, dia: int) -> date:
    for _ in range(n):
        d = regras.mes_seguinte(d, dia)
    return d


def ultimo_vencimento(d: DescontoAssinatura, dia: int = 15) -> date | None:
    if d.primeiro_vencimento is None:
        return None
    return somar_meses(d.primeiro_vencimento, d.meses - 1, dia)


def preco_com_desconto(preco: Decimal, tipo: str, valor: Decimal) -> Decimal:
    preco = Decimal(preco)
    if tipo == "percentual":
        novo = preco * (Decimal(100) - Decimal(valor)) / Decimal(100)
    else:
        novo = preco - Decimal(valor)
    return max(MINIMO, novo.quantize(CENTAVO, rounding=ROUND_HALF_UP))


def vale_em(d: DescontoAssinatura | None, vencimento: date, dia: int = 15) -> bool:
    if d is None or d.primeiro_vencimento is None:
        return False
    return d.primeiro_vencimento <= vencimento <= ultimo_vencimento(d, dia)


def valor_em(d: DescontoAssinatura | None, preco: Decimal, vencimento: date, dia: int = 15) -> Decimal:
    preco = Decimal(preco)
    return preco_com_desconto(preco, d.tipo, d.valor) if vale_em(d, vencimento, dia) else preco


def descricao(d: DescontoAssinatura) -> str:
    quanto = f"{Decimal(d.valor).normalize():f}".replace(".", ",") + "%" if d.tipo == "percentual" else _brl(d.valor)
    meses = "1 mensalidade" if d.meses == 1 else f"{d.meses} mensalidades"
    return f"{quanto} de desconto por {meses}"


def proximo_vencimento_aberto(db: Session, esc: Escritorio, a: Assinatura | None, dia: int = 15) -> date | None:
    """Onde o desconto começa: a mensalidade em aberto mais antiga; senão a próxima que o Asaas vai gerar
    (o dia até onde a conta está paga); sem assinatura, fica para a primeira mensalidade (None)."""
    if a is None or not a.assinatura_asaas or a.situacao == "cancelada":
        return None
    aberta = db.scalar(select(Cobranca.vencimento).where(
        Cobranca.escritorio_id == esc.id, Cobranca.tipo == "mensalidade", Cobranca.situacao.in_(EM_ABERTO))
        .order_by(Cobranca.vencimento).limit(1))
    if aberta is not None:
        return aberta
    hoje = regras.hoje()
    if esc.proximo_vencimento is not None and esc.proximo_vencimento >= hoje:
        return esc.proximo_vencimento
    return hoje.replace(day=dia) if hoje.day <= dia else regras.mes_seguinte(hoje.replace(day=1), dia)


def _proxima_a_gerar(db: Session, a: Assinatura, dia: int) -> date | None:
    """Vencimento da próxima mensalidade que o Asaas ainda vai gerar: o mês depois da última já gerada."""
    ultima = db.scalar(select(Cobranca.vencimento).where(
        Cobranca.escritorio_id == a.escritorio_id, Cobranca.tipo == "mensalidade", Cobranca.situacao != "DELETED")
        .order_by(Cobranca.vencimento.desc()).limit(1))
    return regras.mes_seguinte(ultima, dia) if ultima is not None else None


def acertar(db: Session, a: Assinatura | None, dia: int = 15) -> list[str]:
    """Deixa no Asaas o valor certo de cada mensalidade em aberto e o da próxima a gerar. Devolve o que mudou
    (para o histórico). Pode levantar asaas.ErroAsaas."""
    if a is None or not a.assinatura_asaas or a.situacao == "cancelada":
        return []
    d = None if a.ciclo == "anual" else db.get(DescontoAssinatura, a.escritorio_id)  # o anual não soma desconto
    preco = Decimal(a.valor)
    mudou: list[str] = []
    for c in db.scalars(select(Cobranca).where(Cobranca.escritorio_id == a.escritorio_id,
                                               Cobranca.tipo == "mensalidade", Cobranca.situacao.in_(EM_ABERTO))):
        certo = valor_em(d, preco, c.vencimento, dia)
        if Decimal(c.valor) != certo:
            asaas.mudar_valor_cobranca(c.id, float(certo))
            c.valor = certo
            mudou.append(f"mensalidade de {c.vencimento:%d/%m/%Y} para {_brl(certo)}")
    proxima = _proxima_a_gerar(db, a, dia)
    if proxima is not None:
        alvo = valor_em(d, preco, proxima, dia)
        if Decimal(a.valor_asaas if a.valor_asaas is not None else preco) != alvo:
            asaas.mudar_valor_assinatura(a.assinatura_asaas, float(alvo))
            a.valor_asaas = alvo
    db.flush()
    return mudou


def acertar_sem_falhar(db: Session, a: Assinatura | None, dia: int = 15) -> None:
    """Para o webhook e a conferência: um erro do Asaas aqui não pode travar o resto."""
    try:
        acertar(db, a, dia)
    except asaas.ErroAsaas as e:
        log.warning("Desconto da conta %s não acertado no Asaas: %s", a.escritorio_id if a else "?", e)


def json(d: DescontoAssinatura | None, preco: Decimal | None = None, dia: int = 15) -> dict | None:
    if d is None:
        return None
    ultimo = ultimo_vencimento(d, dia)
    acabou = ultimo is not None and ultimo < regras.hoje()
    return {
        "tipo": d.tipo, "valor": float(d.valor), "meses": d.meses, "motivo": d.motivo,
        "primeiro_vencimento": d.primeiro_vencimento.isoformat() if d.primeiro_vencimento else None,
        "ultimo_vencimento": ultimo.isoformat() if ultimo else None,
        "descricao": descricao(d), "encerrado": acabou,
        "valor_com_desconto": float(preco_com_desconto(preco, d.tipo, d.valor)) if preco is not None else None,
        "criado_em": d.criado_em.isoformat() if d.criado_em else None,
    }
