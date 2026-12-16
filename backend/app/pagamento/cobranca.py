"""Assinatura do Contask NF pelo Asaas: contratar, mudar de plano, cancelar e aplicar o que o Asaas avisa.

Quem libera o acesso é o pagamento confirmado: o escritório passa a "ativo", com o plano da assinatura, e o
vencimento (escritorio.proximo_vencimento) anda um mês. Sem pagamento até o vencimento mais a tolerância
(CONTASK_PAGAMENTO_TOLERANCIA_DIAS), o acesso trava na tela de pagamento (core/escritorios.motivo_bloqueio).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import escritorios as regras
from app.core import planos
from app.fiscal.documentos import cnpj_valido, cpf_valido
from app.models import Assinatura, Escritorio, EscritorioEvento, PagamentoRegistro, Usuario
from app.pagamento import asaas

log = logging.getLogger(__name__)

PAGO = {"RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH"}
EM_ABERTO = {"PENDING", "OVERDUE"}
SITUACOES = {"aguardando": "Aguardando o primeiro pagamento", "ativa": "Em dia", "atrasada": "Em atraso",
             "cancelada": "Cancelada"}


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _brl(v) -> str:
    return f"R$ {Decimal(str(v)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _evento(db: Session, esc_id: int, descricao: str, valor=None, usuario: Usuario | None = None,
            tipo: str = "pagamento") -> None:
    db.add(EscritorioEvento(escritorio_id=esc_id, usuario_id=usuario.id if usuario else None, tipo=tipo,
                            descricao=descricao, valor=valor))


def limpar_documento(v: str) -> str:
    return "".join(ch for ch in (v or "") if ch.isalnum()).upper()


def primeiro_vencimento(esc: Escritorio) -> date:
    """No teste grátis, o dia seguinte ao fim do teste (dá para pagar antes); com mensalidade paga até uma data
    futura, essa data; nos outros casos, hoje."""
    hoje = regras.hoje()
    if esc.situacao == "teste" and esc.teste_ate is not None and esc.teste_ate >= hoje:
        return esc.teste_ate + timedelta(days=1)
    if esc.proximo_vencimento is not None and esc.proximo_vencimento > hoje:
        return esc.proximo_vencimento
    return hoje


def _descricao(p: planos.Plano) -> str:
    return f"Contask NF - plano {p.nome} (mensal)"


def contratar(db: Session, esc: Escritorio, usuario: Usuario, codigo: str, forma: str, documento: str) -> Assinatura:
    p = planos.PLANOS.get(codigo or "")
    if p is None or p.tipo != esc.tipo:
        raise HTTPException(422, "Escolha um dos planos da sua conta.")
    if forma not in asaas.FORMAS:
        raise HTTPException(422, "Escolha Pix, boleto ou cartão de crédito.")
    doc = limpar_documento(documento)
    if not ((len(doc) == 11 and cpf_valido(doc)) or (len(doc) == 14 and cnpj_valido(doc))):
        raise HTTPException(422, "Informe um CPF ou CNPJ válido para a cobrança.")
    em_uso = planos.cnpjs_em_uso(db, esc.id)
    if em_uso > p.max_cnpjs:
        raise HTTPException(409, f"A conta tem {em_uso} CNPJs ativos e o plano {p.nome} vai até {p.max_cnpjs}. "
                                 "Escolha um plano maior ou desative empresas que não usa mais.")
    if not asaas.configurado():
        raise HTTPException(503, "O pagamento online ainda não está disponível. Fale com o suporte do Contask NF.")
    a = db.get(Assinatura, esc.id)
    try:
        if a is not None and a.assinatura_asaas and a.situacao != "cancelada":
            if a.cpf_cnpj != doc:
                asaas.atualizar_cliente(a.cliente_asaas, esc.nome, doc, usuario.email)
            if (a.plano, a.forma, Decimal(a.valor)) != (p.codigo, forma, p.preco):
                asaas.atualizar_assinatura(a.assinatura_asaas, forma, float(p.preco), _descricao(p))
                antigo = planos.PLANOS.get(a.plano)
                _evento(db, esc.id, f"Assinatura alterada: plano {antigo.nome if antigo else a.plano} para {p.nome}, "
                                    f"{asaas.FORMAS[forma]}, {_brl(p.preco)} por mês", p.preco, usuario, "plano")
                # Já pagante: o plano novo vale na hora (o número de CNPJs foi conferido acima)
                if a.situacao in ("ativa", "atrasada") and esc.situacao == "ativo":
                    esc.plano, esc.mensalidade = p.codigo, p.preco
        else:
            if a is not None and a.cliente_asaas:
                cliente = a.cliente_asaas
                if a.cpf_cnpj != doc:
                    asaas.atualizar_cliente(cliente, esc.nome, doc, usuario.email)
            else:
                cliente = asaas.criar_cliente(esc.nome, doc, usuario.email, f"escritorio:{esc.id}")
            venc = primeiro_vencimento(esc)
            sid = asaas.criar_assinatura(cliente, forma, float(p.preco), venc.isoformat(), _descricao(p),
                                         f"escritorio:{esc.id}")
            if a is None:
                a = Assinatura(escritorio_id=esc.id, cliente_asaas=cliente)
                db.add(a)
            a.cliente_asaas, a.assinatura_asaas, a.situacao = cliente, sid, "aguardando"
            a.cobranca_id = a.link_pagamento = a.vencimento = None
            a.criado_em = _agora()
            _evento(db, esc.id, f"Assinatura criada no Asaas: plano {p.nome}, {asaas.FORMAS[forma]}, "
                                f"{_brl(p.preco)} por mês, primeiro vencimento em {venc:%d/%m/%Y}", p.preco, usuario, "plano")
        a.plano, a.forma, a.valor, a.cpf_cnpj = p.codigo, forma, p.preco, doc
        db.flush()
        sincronizar(db, a)
    except asaas.ErroAsaas as e:
        db.commit()  # guarda o que o Asaas já criou (cliente, assinatura) para não duplicar na próxima tentativa
        raise HTTPException(502, str(e)) from None
    db.commit()
    return a


def cancelar(db: Session, esc: Escritorio, usuario: Usuario) -> None:
    a = db.get(Assinatura, esc.id)
    if a is None or not a.assinatura_asaas or a.situacao == "cancelada":
        raise HTTPException(409, "Não há assinatura ativa para cancelar.")
    try:
        asaas.cancelar_assinatura(a.assinatura_asaas)
    except asaas.ErroAsaas as e:
        raise HTTPException(502, str(e)) from None
    a.situacao = "cancelada"
    a.cobranca_id = a.link_pagamento = a.vencimento = None
    ate = f" O acesso continua até {esc.proximo_vencimento:%d/%m/%Y}." if esc.situacao == "ativo" and esc.proximo_vencimento else ""
    _evento(db, esc.id, f"Assinatura cancelada pela própria conta.{ate}", None, usuario, "plano")
    db.commit()


def _abrir(a: Assinatura, p: dict) -> None:
    """Guarda a cobrança em aberto mais antiga: é a que a tela manda pagar."""
    try:
        venc = date.fromisoformat(str(p.get("dueDate"))[:10])
    except ValueError:
        venc = None
    if a.cobranca_id and a.cobranca_id != p.get("id") and a.vencimento and venc and a.vencimento < venc:
        return
    a.cobranca_id, a.link_pagamento, a.vencimento = p.get("id"), (p.get("invoiceUrl") or None), venc


def confirmar(db: Session, a: Assinatura, p: dict) -> bool:
    """Pagamento confirmado: libera o acesso e empurra o vencimento um mês. Só uma vez por cobrança."""
    pid = str(p.get("id") or "")
    if not pid or db.get(PagamentoRegistro, f"pago:{pid}"[:80]) is not None:
        return False
    db.add(PagamentoRegistro(chave=f"pago:{pid}"[:80]))
    esc = db.get(Escritorio, a.escritorio_id)
    try:
        venc = date.fromisoformat(str(p.get("dueDate"))[:10])
    except ValueError:
        venc = regras.hoje()
    valor = Decimal(str(p.get("value"))) if p.get("value") is not None else a.valor
    if esc.situacao != "suspenso":  # suspensão é decisão da administração
        esc.situacao = "ativo"
    esc.plano, esc.mensalidade = a.plano, a.valor
    esc.dia_vencimento = esc.dia_vencimento or venc.day
    novo = regras.mes_seguinte(venc, esc.dia_vencimento)
    if esc.proximo_vencimento is None or novo > esc.proximo_vencimento:
        esc.proximo_vencimento = novo
    if a.situacao != "cancelada":
        a.situacao = "ativa"
    a.ultimo_pagamento_em = _agora()
    if a.cobranca_id == pid:
        a.cobranca_id = a.link_pagamento = a.vencimento = None
    forma = asaas.FORMAS.get(str(p.get("billingType")), "Asaas")
    _evento(db, esc.id, f"Pagamento recebido pelo Asaas ({forma}), referente ao vencimento de {venc:%d/%m/%Y}", valor)
    return True


def sincronizar(db: Session, a: Assinatura) -> None:
    """Confere as cobranças no Asaas (para quando o aviso automático atrasa): aplica as pagas e guarda o link
    da que está em aberto."""
    if not a.assinatura_asaas:
        return
    lista = sorted(asaas.cobrancas(a.assinatura_asaas), key=lambda p: str(p.get("dueDate") or ""))
    for p in lista:
        if p.get("status") in PAGO and not p.get("deleted"):
            confirmar(db, a, p)
    abertas = [p for p in lista if p.get("status") in EM_ABERTO and not p.get("deleted")]
    a.cobranca_id = a.link_pagamento = a.vencimento = None
    for p in abertas[:1]:
        _abrir(a, p)
    if a.situacao != "cancelada" and any(p.get("status") == "OVERDUE" for p in abertas):
        a.situacao = "atrasada"


def _por_assinatura(db: Session, sid: str | None) -> Assinatura | None:
    return db.scalar(select(Assinatura).where(Assinatura.assinatura_asaas == sid)) if sid else None


def _emails(db: Session, esc_id: int) -> list[str]:
    return [u.email for u in db.scalars(select(Usuario).where(Usuario.escritorio_id == esc_id, Usuario.ativo.is_(True)))]


def aplicar_evento(db: Session, corpo: dict) -> list[tuple[list[str], str, str]]:
    """Aviso do webhook do Asaas. Devolve os e-mails a mandar (destinatários, assunto, texto).
    Evento repetido (mesmo id) é ignorado; evento desconhecido só é registrado."""
    ev_id = str(corpo.get("id") or "")
    if ev_id:
        chave = f"evento:{ev_id}"[:80]
        if db.get(PagamentoRegistro, chave) is not None:
            return []
        db.add(PagamentoRegistro(chave=chave))
    evento = str(corpo.get("event") or "")
    avisos: list[tuple[list[str], str, str]] = []
    if evento == "SUBSCRIPTION_DELETED":
        a = _por_assinatura(db, (corpo.get("subscription") or {}).get("id"))
        if a is not None and a.situacao != "cancelada":
            a.situacao = "cancelada"
            a.cobranca_id = a.link_pagamento = a.vencimento = None
            _evento(db, a.escritorio_id, "Assinatura cancelada no Asaas.", tipo="plano")
    elif evento.startswith("PAYMENT_"):
        p = corpo.get("payment") or {}
        a = _por_assinatura(db, p.get("subscription"))
        if a is not None:
            esc = db.get(Escritorio, a.escritorio_id)
            para = _emails(db, a.escritorio_id)
            link = p.get("invoiceUrl") or ""
            if evento in ("PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"):
                if confirmar(db, a, p):
                    avisos.append((para, "Pagamento confirmado - Contask NF",
                                   f"Recebemos o pagamento de {_brl(p.get('value') or a.valor)} da mensalidade do Contask NF "
                                   f"({esc.nome}). Obrigado!\n\nO próximo vencimento é em "
                                   f"{esc.proximo_vencimento:%d/%m/%Y}."))
            elif evento in ("PAYMENT_CREATED", "PAYMENT_UPDATED", "PAYMENT_RESTORED"):
                if p.get("status") in EM_ABERTO:
                    _abrir(a, p)
                    recente = a.criado_em and (_agora() - (a.criado_em if a.criado_em.tzinfo else
                                                           a.criado_em.replace(tzinfo=timezone.utc))) < timedelta(minutes=30)
                    if evento == "PAYMENT_CREATED" and not recente and link and a.vencimento:
                        avisos.append((para, "Mensalidade do Contask NF disponível",
                                       f"A mensalidade do Contask NF ({esc.nome}) de {_brl(p.get('value') or a.valor)} "
                                       f"vence em {a.vencimento:%d/%m/%Y}.\n\nPara pagar: {link}"))
            elif evento == "PAYMENT_OVERDUE":
                _abrir(a, p)
                if a.situacao != "cancelada":
                    a.situacao = "atrasada"
                _evento(db, a.escritorio_id, f"Mensalidade vencida em {a.vencimento:%d/%m/%Y} ainda não paga."
                        if a.vencimento else "Mensalidade vencida ainda não paga.")
                if link:
                    avisos.append((para, "Mensalidade do Contask NF em aberto",
                                   f"A mensalidade do Contask NF ({esc.nome}) venceu e ainda não identificamos o "
                                   f"pagamento. Para pagar: {link}\n\nSe já pagou, desconsidere este aviso."))
            elif evento in ("PAYMENT_DELETED", "PAYMENT_BANK_SLIP_CANCELLED"):
                if a.cobranca_id == p.get("id"):
                    a.cobranca_id = a.link_pagamento = a.vencimento = None
            elif evento in ("PAYMENT_REFUNDED", "PAYMENT_PARTIALLY_REFUNDED", "PAYMENT_CHARGEBACK_REQUESTED",
                            "PAYMENT_CHARGEBACK_DISPUTE"):
                _evento(db, a.escritorio_id, f"Asaas avisou {evento.removeprefix('PAYMENT_').lower().replace('_', ' ')} "
                                             f"da cobrança de {_brl(p.get('value') or 0)}. Confira no Asaas.",
                        p.get("value"))
    db.commit()
    return [x for x in avisos if x[0] and x[2]]


def resumo(a: Assinatura | None) -> dict | None:
    if a is None:
        return None
    p = planos.PLANOS.get(a.plano)
    return {"plano": a.plano, "plano_nome": p.nome if p else a.plano, "valor": float(a.valor), "forma": a.forma,
            "forma_nome": asaas.FORMAS.get(a.forma, a.forma), "situacao": a.situacao,
            "situacao_nome": SITUACOES.get(a.situacao, a.situacao), "cpf_cnpj": a.cpf_cnpj,
            "link_pagamento": a.link_pagamento, "vencimento": a.vencimento.isoformat() if a.vencimento else None,
            "ultimo_pagamento_em": a.ultimo_pagamento_em.isoformat() if a.ultimo_pagamento_em else None}
