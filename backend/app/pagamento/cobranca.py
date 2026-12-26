"""Cobrança do Contask NF pelo Asaas: assinatura (mensalidade), cobrança avulsa e o que o Asaas avisa.

- Vencimento sempre no dia 15 (DIA_VENCIMENTO). A primeira mensalidade vence no dia 15 seguinte ao fim do
  teste (ou de hoje, quando o teste já acabou); dá para pagar antes, e o acesso volta assim que o pagamento
  é confirmado. Cada mensalidade paga cobre até o dia 15 do mês seguinte ao do vencimento dela.
- Quem libera o acesso é o pagamento confirmado: o escritório passa a "ativo", com o plano da assinatura.
  Sem pagamento até o vencimento mais a tolerância (CONTASK_PAGAMENTO_TOLERANCIA_DIAS), o acesso trava na
  tela de pagamento (core/escritorios.motivo_bloqueio). Cobrança avulsa não mexe no acesso.
- E-mails ao cliente: cobrança nova (com o boleto), lembrete no dia do vencimento se não pagou, vencida e
  pagamento confirmado. Os avisos de cobrança do próprio Asaas ficam desligados (são cobrados à parte).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.core import escritorios as regras
from app.core import planos
from app.fiscal.documentos import cnpj_valido, cpf_valido
from app.models import (
    Assinatura, AvisoEnviado, Cobranca, DescontoAssinatura, Escritorio, EscritorioEvento, PagamentoRegistro, Usuario,
)
from app.pagamento import asaas, desconto, oferta

log = logging.getLogger(__name__)

DIA_VENCIMENTO = 15
PAGO = {"RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH"}
EM_ABERTO = {"PENDING", "OVERDUE"}
SITUACOES = {"aguardando": "Aguardando o primeiro pagamento", "ativa": "Em dia", "atrasada": "Em atraso",
             "cancelada": "Cancelada"}
SITUACOES_COBRANCA = {
    "PENDING": "Em aberto", "OVERDUE": "Vencida", "RECEIVED": "Paga", "CONFIRMED": "Paga",
    "RECEIVED_IN_CASH": "Paga", "REFUNDED": "Estornada", "REFUND_REQUESTED": "Estorno pedido",
    "REFUND_IN_PROGRESS": "Estorno em andamento", "CHARGEBACK_REQUESTED": "Contestada",
    "CHARGEBACK_DISPUTE": "Contestada", "AWAITING_CHARGEBACK_REVERSAL": "Contestada",
    "DUNNING_REQUESTED": "Em negativação", "DUNNING_RECEIVED": "Paga", "AWAITING_RISK_ANALYSIS": "Em análise",
    "DELETED": "Cancelada",
}
Aviso = tuple[list[str], str, str]  # destinatários, assunto, texto


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _brl(v) -> str:
    return f"R$ {Decimal(str(v)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _data(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _evento(db: Session, esc_id: int, descricao: str, valor=None, usuario: Usuario | None = None,
            tipo: str = "pagamento") -> None:
    db.add(EscritorioEvento(escritorio_id=esc_id, usuario_id=usuario.id if usuario else None, tipo=tipo,
                            descricao=descricao, valor=valor))


def limpar_documento(v: str) -> str:
    return "".join(ch for ch in (v or "") if ch.isalnum()).upper()


def _exigir_documento(documento: str) -> str:
    doc = limpar_documento(documento)
    if not ((len(doc) == 11 and cpf_valido(doc)) or (len(doc) == 14 and cnpj_valido(doc))):
        raise HTTPException(422, "Informe um CPF ou CNPJ válido para a cobrança.")
    return doc


def dia_15(base: date) -> date:
    """O dia 15 na data ou depois dela."""
    if base.day <= DIA_VENCIMENTO:
        return base.replace(day=DIA_VENCIMENTO)
    return regras.mes_seguinte(base.replace(day=1), DIA_VENCIMENTO)


def primeiro_vencimento(esc: Escritorio) -> date:
    """Dia 15 depois do fim do teste; com mensalidade já paga até uma data futura, o dia 15 a partir dela;
    nos outros casos, o próximo dia 15."""
    hoje = regras.hoje()
    if esc.situacao == "teste" and esc.teste_ate is not None and esc.teste_ate >= hoje:
        return dia_15(esc.teste_ate + timedelta(days=1))
    if esc.proximo_vencimento is not None and esc.proximo_vencimento > hoje:
        return dia_15(esc.proximo_vencimento)
    return dia_15(hoje)


CICLOS = ("mensal", "anual")
MESES_COBRADOS_NO_ANUAL = 10  # anual: 12 meses pelo preço de 10 (2 meses grátis)


def preco_do_ciclo(p: planos.Plano, ciclo: str) -> Decimal:
    return (p.preco * MESES_COBRADOS_NO_ANUAL).quantize(Decimal("0.01")) if ciclo == "anual" else p.preco


def por_mes(a: Assinatura) -> Decimal:
    """Quanto a assinatura vale por mês (o anual dividido por 12), para a mensalidade da conta e o MRR."""
    v = Decimal(a.valor_asaas if a.valor_asaas is not None else a.valor)
    return (v / 12).quantize(Decimal("0.01")) if a.ciclo == "anual" else v


def _descricao(p: planos.Plano, ciclo: str = "mensal") -> str:
    return f"Contask NF - plano {p.nome} ({ciclo})"


def _periodo(ciclo: str) -> str:
    return "por ano" if ciclo == "anual" else "por mês"


def emails_da_conta(db: Session, esc_id: int) -> list[str]:
    """Para onde vão boletos e avisos: o e-mail de cobrança, se o suporte definiu um; senão os usuários da conta."""
    a = db.get(Assinatura, esc_id)
    if a is not None and a.email_cobranca:
        return [a.email_cobranca]
    return [u.email for u in db.scalars(select(Usuario).where(Usuario.escritorio_id == esc_id, Usuario.ativo.is_(True))
                                        .order_by(Usuario.id))]


def _cliente_existente(db: Session, esc_id: int) -> str | None:
    a = db.get(Assinatura, esc_id)
    if a is not None and a.cliente_asaas:
        return a.cliente_asaas
    return db.scalar(select(Cobranca.cliente_asaas).where(Cobranca.escritorio_id == esc_id,
                                                          Cobranca.cliente_asaas.is_not(None)).limit(1))


# ---------------------------------------------------------------------------
# Assinatura
# ---------------------------------------------------------------------------

def contratar(db: Session, esc: Escritorio, autor: Usuario | None, codigo: str, forma: str, documento: str,
              email_cliente: str | None = None, nome_cobranca: str | None = None,
              email_cobranca: str | None = None, ciclo: str = "mensal") -> Assinatura:
    """Cria ou muda a assinatura. `autor` é quem pediu (a própria conta ou o suporte, no histórico).
    `email_cliente` vai no cadastro do Asaas (padrão: o primeiro usuário da conta). O suporte pode mudar
    `nome_cobranca` (nome no boleto) e `email_cobranca` (para onde vão boletos e avisos); "" volta ao padrão."""
    if esc.uso_livre:
        raise HTTPException(409, "Esta conta é de uso livre: não tem mensalidade nem assinatura.")
    p = planos.PLANOS.get(codigo or "")
    if p is None or not planos.serve(p, esc):
        raise HTTPException(422, "Escolha um dos planos da conta.")
    if forma not in asaas.FORMAS:
        raise HTTPException(422, "Escolha Pix, boleto ou cartão de crédito.")
    if ciclo not in CICLOS:
        raise HTTPException(422, "Escolha o plano mensal ou anual.")
    preco = preco_do_ciclo(p, ciclo)
    doc = _exigir_documento(documento)
    em_uso = planos.cnpjs_em_uso(db, esc.id)
    if em_uso > p.max_cnpjs:
        raise HTTPException(409, f"A conta tem {em_uso} CNPJs ativos e o plano {p.nome} vai até {p.max_cnpjs}. "
                                 "Escolha um plano maior ou desative empresas que não usa mais.")
    if not asaas.configurado():
        raise HTTPException(503, "O pagamento online ainda não está disponível. Fale com o suporte do Contask NF.")
    a = db.get(Assinatura, esc.id)
    dados_mudaram = False
    if a is not None and (nome_cobranca is not None or email_cobranca is not None):
        novo = ((nome_cobranca.strip() or None) if nome_cobranca is not None else a.nome_cobranca,
                (email_cobranca.strip().lower() or None) if email_cobranca is not None else a.email_cobranca)
        dados_mudaram = novo != (a.nome_cobranca, a.email_cobranca)
        if dados_mudaram:
            _evento(db, esc.id, f"Dados de cobrança alterados: nome {novo[0] or esc.nome}, e-mail "
                                f"{novo[1] or 'dos usuários da conta'}", None, autor, "plano")
        a.nome_cobranca, a.email_cobranca = novo
    nome = (a.nome_cobranca if a is not None else None) or (nome_cobranca or "").strip() or esc.nome
    email_cliente = (a.email_cobranca if a is not None else None) or (email_cobranca or "").strip().lower() \
        or email_cliente or next(iter(emails_da_conta(db, esc.id)), None)
    if not email_cliente:
        raise HTTPException(422, "A conta não tem usuário ativo para receber as cobranças.")
    try:
        if a is not None and a.assinatura_asaas and a.situacao != "cancelada":
            if a.cpf_cnpj != doc or dados_mudaram:
                asaas.atualizar_cliente(a.cliente_asaas, nome, doc, email_cliente)
            if (a.plano, a.forma, Decimal(a.valor), a.ciclo) != (p.codigo, forma, preco, ciclo):
                asaas.atualizar_assinatura(a.assinatura_asaas, forma, float(preco), _descricao(p, ciclo), ciclo)
                a.valor_asaas = None  # preço cheio em tudo; o desconto, se houver, é acertado logo abaixo
                antigo = planos.PLANOS.get(a.plano)
                _evento(db, esc.id, f"Assinatura alterada: plano {antigo.nome if antigo else a.plano} para {p.nome} "
                                    f"({ciclo}), {asaas.FORMAS[forma]}, {_brl(preco)} {_periodo(ciclo)}", preco, autor,
                        "plano")
                a.ciclo = ciclo
                # Já pagante: o plano novo vale na hora (o número de CNPJs foi conferido acima)
                if a.situacao in ("ativa", "atrasada") and esc.situacao == "ativo":
                    esc.plano, esc.mensalidade = p.codigo, p.preco
        else:
            cliente = (a.cliente_asaas if a is not None and a.cliente_asaas else None) or _cliente_existente(db, esc.id)
            if cliente:
                asaas.atualizar_cliente(cliente, nome, doc, email_cliente)
            else:
                cliente = asaas.criar_cliente(nome, doc, email_cliente, f"escritorio:{esc.id}")
            venc = primeiro_vencimento(esc)
            if a is None:
                a = Assinatura(escritorio_id=esc.id, cliente_asaas=cliente,
                               nome_cobranca=(nome_cobranca or "").strip() or None,
                               email_cobranca=(email_cobranca or "").strip().lower() or None)
                db.add(a)
            a.cliente_asaas, a.situacao, a.ciclo = cliente, "aguardando", ciclo
            a.cobranca_id = a.link_pagamento = a.vencimento = None
            a.criado_em = _agora()
            a.plano, a.forma, a.valor, a.cpf_cnpj = p.codigo, forma, preco, doc
            db.flush()  # guarda o cliente antes de criar a assinatura (se ela falhar, não cria outro cliente)
            if oferta.aplicar(db, esc, ciclo):
                _evento(db, esc.id, oferta.MOTIVO, None, autor, "plano")
            desc = db.get(DescontoAssinatura, esc.id) if ciclo == "mensal" else None  # o anual não soma desconto
            if desc is not None and desc.primeiro_vencimento is None:
                desc.primeiro_vencimento = venc  # desconto dado antes de contratar: começa na primeira mensalidade
            primeiro_valor = desconto.valor_em(desc, preco, venc, DIA_VENCIMENTO)
            a.assinatura_asaas = asaas.criar_assinatura(cliente, forma, float(primeiro_valor), venc.isoformat(),
                                                        _descricao(p, ciclo), f"escritorio:{esc.id}", ciclo)
            a.valor_asaas = primeiro_valor if primeiro_valor != preco else None
            _evento(db, esc.id, f"Assinatura criada no Asaas: plano {p.nome} ({ciclo}), {asaas.FORMAS[forma]}, "
                                f"{_brl(preco)} {_periodo(ciclo)}, vencimento no dia {DIA_VENCIMENTO} "
                                f"(primeiro em {venc:%d/%m/%Y})", preco, autor, "plano")
        a.plano, a.forma, a.valor, a.cpf_cnpj, a.ciclo = p.codigo, forma, preco, doc, ciclo
        db.flush()
        sincronizar(db, a)
    except asaas.ErroAsaas as e:
        db.commit()  # guarda o que o Asaas já criou (cliente, assinatura) para não duplicar na próxima tentativa
        raise HTTPException(502, str(e)) from None
    db.commit()
    return a


def cancelar(db: Session, esc: Escritorio, autor: Usuario | None) -> None:
    a = db.get(Assinatura, esc.id)
    if a is None or not a.assinatura_asaas or a.situacao == "cancelada":
        raise HTTPException(409, "Não há assinatura ativa para cancelar.")
    try:
        asaas.cancelar_assinatura(a.assinatura_asaas)
    except asaas.ErroAsaas as e:
        raise HTTPException(502, str(e)) from None
    a.situacao = "cancelada"
    a.cobranca_id = a.link_pagamento = a.vencimento = None
    # O Asaas apaga as mensalidades em aberto ao remover a assinatura
    for c in db.scalars(select(Cobranca).where(Cobranca.escritorio_id == esc.id, Cobranca.tipo == "mensalidade",
                                               Cobranca.situacao.in_(EM_ABERTO))):
        c.situacao = "DELETED"
    ate = f" O acesso continua até {esc.proximo_vencimento:%d/%m/%Y}." if esc.situacao == "ativo" and esc.proximo_vencimento else ""
    _evento(db, esc.id, f"Assinatura cancelada{' pelo suporte' if autor and autor.admin_sistema else ' pela própria conta'}.{ate}",
            None, autor, "plano")
    db.commit()


# ---------------------------------------------------------------------------
# Desconto por cliente (Administração > Cobranças)
# ---------------------------------------------------------------------------

def dar_desconto(db: Session, esc: Escritorio, autor: Usuario, tipo: str, valor: Decimal, meses: int,
                 motivo: str = "") -> DescontoAssinatura:
    """Dá (ou troca) o desconto da conta. Começa na próxima mensalidade em aberto ou a vencer; sem assinatura,
    na primeira. As mensalidades em aberto e a assinatura do Asaas ficam com o valor novo na hora."""
    if tipo not in ("percentual", "valor"):
        raise HTTPException(422, "Escolha desconto em porcentagem ou em reais.")
    valor = Decimal(valor).quantize(Decimal("0.01"))
    if valor <= 0 or (tipo == "percentual" and valor >= 100):
        raise HTTPException(422, "A porcentagem do desconto vai de 0,01% a 99,99%." if tipo == "percentual"
                            else "Informe o valor do desconto em reais.")
    if not 1 <= meses <= desconto.MAX_MESES:
        raise HTTPException(422, f"O desconto vale de 1 a {desconto.MAX_MESES} meses.")
    a = db.get(Assinatura, esc.id)
    if a is not None and a.situacao != "cancelada" and a.ciclo == "anual":
        raise HTTPException(409, "O plano anual já tem 2 meses grátis e não soma desconto.")
    preco = a.valor if a is not None and a.situacao != "cancelada" else None
    if preco is None and esc.plano in planos.PLANOS:
        preco = planos.PLANOS[esc.plano].preco
    if preco is not None:
        bruto = (Decimal(preco) * (100 - valor) / 100) if tipo == "percentual" else Decimal(preco) - valor
        if bruto < desconto.MINIMO:
            raise HTTPException(422, f"Com esse desconto a mensalidade de {_brl(preco)} fica abaixo de R$ 5,00, "
                                     "o menor valor que o Asaas cobra.")
    d = db.get(DescontoAssinatura, esc.id)
    if d is None:
        d = DescontoAssinatura(escritorio_id=esc.id)
        db.add(d)
    d.tipo, d.valor, d.meses = tipo, valor, meses
    d.motivo = (motivo or "").strip()[:200] or None
    d.criado_por, d.criado_em = autor.id, _agora()
    d.primeiro_vencimento = desconto.proximo_vencimento_aberto(db, esc, a, DIA_VENCIMENTO)
    inicio = f"a partir da mensalidade de {d.primeiro_vencimento:%d/%m/%Y}" if d.primeiro_vencimento \
        else "a partir da primeira mensalidade"
    _evento(db, esc.id, f"Desconto dado pela administração: {desconto.descricao(d)}, {inicio}"
                        f"{f' ({d.motivo})' if d.motivo else ''}", None, autor, "plano")
    db.flush()
    try:
        desconto.acertar(db, a, DIA_VENCIMENTO)
    except asaas.ErroAsaas as e:
        db.rollback()
        raise HTTPException(502, str(e)) from None
    db.commit()
    return d


def tirar_desconto(db: Session, esc: Escritorio, autor: Usuario) -> None:
    """Remove o desconto: as mensalidades em aberto e as próximas voltam ao preço do plano."""
    d = db.get(DescontoAssinatura, esc.id)
    if d is None:
        raise HTTPException(404, "A conta não tem desconto.")
    _evento(db, esc.id, f"Desconto removido pela administração ({desconto.descricao(d)}).", None, autor, "plano")
    db.delete(d)
    db.flush()
    try:
        desconto.acertar(db, db.get(Assinatura, esc.id), DIA_VENCIMENTO)
    except asaas.ErroAsaas as e:
        db.rollback()
        raise HTTPException(502, str(e)) from None
    db.commit()


# ---------------------------------------------------------------------------
# Cobranças (registro local do que está no Asaas)
# ---------------------------------------------------------------------------

def registrar(db: Session, esc_id: int, p: dict, tipo: str | None = None) -> Cobranca | None:
    """Cria ou atualiza a cobrança local a partir do objeto do Asaas."""
    pid = str(p.get("id") or "")
    venc = _data(p.get("dueDate"))
    if not pid or venc is None:
        return None
    c = db.get(Cobranca, pid)
    if c is None:
        c = Cobranca(id=pid, escritorio_id=esc_id, tipo=tipo or ("mensalidade" if p.get("subscription") else "avulsa"),
                     valor=Decimal(str(p.get("value") or 0)), vencimento=venc, situacao="PENDING")
        db.add(c)
    elif tipo:
        c.tipo = tipo
    c.cliente_asaas = p.get("customer") or c.cliente_asaas
    c.descricao = (p.get("description") or c.descricao or "")[:300] or None
    if p.get("value") is not None:
        c.valor = Decimal(str(p["value"]))
    c.vencimento = venc
    c.forma = p.get("billingType") or c.forma
    c.situacao = "DELETED" if p.get("deleted") else (p.get("status") or c.situacao)
    c.link = p.get("invoiceUrl") or c.link
    c.boleto = p.get("bankSlipUrl") or c.boleto
    if c.situacao in PAGO:
        c.pago_em = _data(p.get("clientPaymentDate") or p.get("paymentDate") or p.get("confirmedDate")) or c.pago_em or regras.hoje()
    else:
        c.pago_em = None
    db.flush()
    return c


def criar_avulsa(db: Session, esc: Escritorio, autor: Usuario, valor: Decimal, vencimento: date, descricao: str,
                 documento: str, forma: str = "BOLETO") -> Cobranca:
    if not asaas.configurado():
        raise HTTPException(503, "O Asaas não está configurado no servidor.")
    if valor < Decimal("5.00"):
        raise HTTPException(422, "O valor mínimo de uma cobrança no Asaas é R$ 5,00.")
    if vencimento < regras.hoje():
        raise HTTPException(422, "O vencimento não pode ser no passado.")
    if forma not in asaas.FORMAS:
        raise HTTPException(422, "Forma de pagamento inválida.")
    doc = _exigir_documento(documento)
    email_cliente = next(iter(emails_da_conta(db, esc.id)), None)
    if not email_cliente:
        raise HTTPException(422, "A conta não tem usuário ativo para receber a cobrança.")
    descricao = (descricao or "").strip() or "Contask NF"
    a = db.get(Assinatura, esc.id)
    nome = (a.nome_cobranca if a is not None else None) or esc.nome
    try:
        cliente = _cliente_existente(db, esc.id)
        if cliente:
            asaas.atualizar_cliente(cliente, nome, doc, email_cliente)
        else:
            cliente = asaas.criar_cliente(nome, doc, email_cliente, f"escritorio:{esc.id}")
        p = asaas.criar_cobranca(cliente, forma, float(valor), vencimento.isoformat(), descricao,
                                 f"escritorio:{esc.id}:avulsa")
    except asaas.ErroAsaas as e:
        raise HTTPException(502, str(e)) from None
    c = registrar(db, esc.id, dict(p, customer=p.get("customer") or cliente), "avulsa")
    _evento(db, esc.id, f"Cobrança avulsa gerada pelo suporte: {descricao}, {_brl(valor)}, vence em {vencimento:%d/%m/%Y}",
            valor, autor)
    db.commit()
    return c


def cancelar_cobranca(db: Session, c: Cobranca, autor: Usuario) -> None:
    if c.situacao not in EM_ABERTO:
        raise HTTPException(409, "Só dá para cancelar cobrança em aberto ou vencida.")
    try:
        asaas.cancelar_cobranca(c.id)
    except asaas.ErroAsaas as e:
        raise HTTPException(502, str(e)) from None
    c.situacao = "DELETED"
    a = db.get(Assinatura, c.escritorio_id)
    if a is not None and a.cobranca_id == c.id:
        a.cobranca_id = a.link_pagamento = a.vencimento = None
    _evento(db, c.escritorio_id, f"Cobrança de {_brl(c.valor)} com vencimento em {c.vencimento:%d/%m/%Y} cancelada pelo suporte.",
            None, autor)
    db.commit()


def aviso_da_cobranca(db: Session, c: Cobranca, motivo: str = "nova") -> Aviso | None:
    """E-mail ao cliente com o link do boleto. motivo: nova | vence_hoje | vencida."""
    esc = db.get(Escritorio, c.escritorio_id)
    para = emails_da_conta(db, c.escritorio_id)
    if esc is None or not para or not (c.link or c.boleto):
        return None
    oque = "mensalidade do Contask NF" if c.tipo == "mensalidade" else f"cobrança do Contask NF ({c.descricao or 'avulsa'})"
    pagar = "\n".join(x for x in [f"Pagar (boleto, Pix ou cartão): {c.link}" if c.link else "",
                                  f"Boleto em PDF: {c.boleto}" if c.boleto else ""] if x)
    if motivo == "vence_hoje":
        assunto = "Sua mensalidade do Contask NF vence hoje" if c.tipo == "mensalidade" else "Cobrança do Contask NF vence hoje"
        abertura = f"A {oque} de {_brl(c.valor)} ({esc.nome}) vence hoje, {c.vencimento:%d/%m/%Y}, e ainda não identificamos o pagamento."
    elif motivo == "vencida":
        assunto = "Mensalidade do Contask NF em aberto" if c.tipo == "mensalidade" else "Cobrança do Contask NF em aberto"
        abertura = f"A {oque} de {_brl(c.valor)} ({esc.nome}) venceu em {c.vencimento:%d/%m/%Y} e ainda não identificamos o pagamento."
    else:
        assunto = "Boleto da mensalidade do Contask NF" if c.tipo == "mensalidade" else "Boleto do Contask NF"
        abertura = f"Segue a {oque} de {_brl(c.valor)} ({esc.nome}), com vencimento em {c.vencimento:%d/%m/%Y}."
    fim = "Se já pagou, desconsidere este aviso." if motivo != "nova" else "O pagamento é confirmado sozinho no sistema."
    return (para, assunto, f"{abertura}\n\n{pagar}\n\n{fim}\n\nDúvidas: responda este e-mail ou chame o suporte pelo WhatsApp.")


def aviso_da_cobranca_nova(db: Session, c: Cobranca) -> Aviso | None:
    """Uma vez por cobrança em aberto (o Asaas e o suporte podem pedir o mesmo envio)."""
    from app.core import email
    if c.email_enviado_em is not None or c.situacao not in EM_ABERTO or not email.configurado():
        return None
    av = aviso_da_cobranca(db, c, "nova")
    if av is not None:
        c.email_enviado_em = _agora()
    return av


def lembrar_vencimentos(db: Session) -> list[Aviso]:
    """No dia do vencimento, a partir das 8h de Brasília: lembrete de quem ainda não pagou. Uma vez por cobrança."""
    agora_br = datetime.now(regras.BRASILIA)
    if agora_br.hour < 8:
        return []
    avisos: list[Aviso] = []
    for c in db.scalars(select(Cobranca).where(Cobranca.vencimento == agora_br.date(), Cobranca.situacao == "PENDING")):
        chave = f"cobranca:{c.id}:vence_hoje"
        if db.get(AvisoEnviado, chave) is not None:
            continue
        av = aviso_da_cobranca(db, c, "vence_hoje")
        if av is not None:
            db.add(AvisoEnviado(chave=chave))
            avisos.append(av)
    db.commit()
    return avisos


# ---------------------------------------------------------------------------
# Pagamento confirmado e sincronização
# ---------------------------------------------------------------------------

def _abrir(a: Assinatura, c: Cobranca) -> None:
    """Guarda a mensalidade em aberto mais antiga: é a que a tela manda pagar."""
    if a.cobranca_id and a.cobranca_id != c.id and a.vencimento and a.vencimento < c.vencimento:
        return
    a.cobranca_id, a.link_pagamento, a.vencimento = c.id, c.link, c.vencimento


def confirmar(db: Session, a: Assinatura, p: dict) -> bool:
    """Mensalidade paga: libera o acesso até o dia 15 do mês seguinte ao vencimento. Só uma vez por cobrança."""
    pid = str(p.get("id") or "")
    if not pid or db.get(PagamentoRegistro, f"pago:{pid}"[:80]) is not None:
        return False
    db.add(PagamentoRegistro(chave=f"pago:{pid}"[:80]))
    esc = db.get(Escritorio, a.escritorio_id)
    venc = _data(p.get("dueDate")) or regras.hoje()
    valor = Decimal(str(p.get("value"))) if p.get("value") is not None else a.valor
    if esc.situacao != "suspenso":  # suspensão é decisão da administração
        esc.situacao = "ativo"
    esc.plano, esc.mensalidade = a.plano, (Decimal(a.valor) / 12).quantize(Decimal("0.01")) if a.ciclo == "anual" else a.valor
    esc.dia_vencimento = DIA_VENCIMENTO
    # o anual cobre 12 meses: até o dia 15 do mesmo mês no ano seguinte
    novo = desconto.somar_meses(venc, 12, DIA_VENCIMENTO) if a.ciclo == "anual" else regras.mes_seguinte(venc, DIA_VENCIMENTO)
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
    """Confere as mensalidades no Asaas (para quando o aviso automático atrasa): registra todas, aplica as pagas
    e guarda o link da que está em aberto."""
    if not a.assinatura_asaas:
        return
    lista = sorted(asaas.cobrancas(a.assinatura_asaas), key=lambda p: str(p.get("dueDate") or ""))
    a.cobranca_id = a.link_pagamento = a.vencimento = None
    for p in lista:
        c = registrar(db, a.escritorio_id, p, "mensalidade")
        if c is None:
            continue
        if c.situacao in PAGO:
            confirmar(db, a, p)
        elif c.situacao in EM_ABERTO:
            _abrir(a, c)
    if a.situacao != "cancelada" and any(p.get("status") == "OVERDUE" and not p.get("deleted") for p in lista):
        a.situacao = "atrasada"
    desconto.acertar_sem_falhar(db, a, DIA_VENCIMENTO)


def sincronizar_tudo(db: Session) -> int:
    """Botão "Atualizar do Asaas" da administração: assinaturas e cobranças avulsas em aberto."""
    n = 0
    for a in db.scalars(select(Assinatura).where(Assinatura.assinatura_asaas.is_not(None))):
        sincronizar(db, a)
        n += 1
    for c in db.scalars(select(Cobranca).where(Cobranca.tipo == "avulsa", Cobranca.situacao.in_(EM_ABERTO))):
        registrar(db, c.escritorio_id, asaas.cobranca(c.id))
        n += 1
    db.commit()
    return n


def _por_assinatura(db: Session, sid: str | None) -> Assinatura | None:
    return db.scalar(select(Assinatura).where(Assinatura.assinatura_asaas == sid)) if sid else None


def aplicar_evento(db: Session, corpo: dict) -> list[Aviso]:
    """Aviso do webhook do Asaas. Devolve os e-mails a mandar. Evento repetido (mesmo id) é ignorado;
    cobrança que não é do Contask (nem de assinatura conhecida, nem registrada aqui) só é anotada."""
    ev_id = str(corpo.get("id") or "")
    if ev_id:
        chave = f"evento:{ev_id}"[:80]
        if db.get(PagamentoRegistro, chave) is not None:
            return []
        db.add(PagamentoRegistro(chave=chave))
    evento = str(corpo.get("event") or "")
    avisos: list[Aviso | None] = []
    if evento == "SUBSCRIPTION_DELETED":
        a = _por_assinatura(db, (corpo.get("subscription") or {}).get("id"))
        if a is not None and a.situacao != "cancelada":
            a.situacao = "cancelada"
            a.cobranca_id = a.link_pagamento = a.vencimento = None
            _evento(db, a.escritorio_id, "Assinatura cancelada no Asaas.", tipo="plano")
    elif evento.startswith("PAYMENT_"):
        p = corpo.get("payment") or {}
        a = _por_assinatura(db, p.get("subscription"))
        existente = db.get(Cobranca, str(p.get("id") or ""))
        esc_id = a.escritorio_id if a is not None else (existente.escritorio_id if existente else None)
        if esc_id is not None:
            c = registrar(db, esc_id, p)
            if c is not None:
                if evento in ("PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"):
                    if a is not None and c.tipo == "mensalidade":
                        novo = confirmar(db, a, p)
                    else:  # avulsa: só registra (não mexe no acesso)
                        chave = f"pago:{c.id}"[:80]
                        novo = db.get(PagamentoRegistro, chave) is None
                        if novo:
                            db.add(PagamentoRegistro(chave=chave))
                            _evento(db, esc_id, f"Pagamento avulso recebido pelo Asaas: {c.descricao or 'cobrança avulsa'} "
                                                f"(vencimento {c.vencimento:%d/%m/%Y})", c.valor)
                    if novo:
                        esc = db.get(Escritorio, esc_id)
                        prox = f"\n\nO próximo vencimento é em {esc.proximo_vencimento:%d/%m/%Y}." \
                            if c.tipo == "mensalidade" and esc.proximo_vencimento else ""
                        avisos.append((emails_da_conta(db, esc_id), "Pagamento confirmado - Contask NF",
                                       f"Recebemos o pagamento de {_brl(c.valor)} do Contask NF ({esc.nome}). "
                                       f"Obrigado!{prox}"))
                elif evento in ("PAYMENT_CREATED", "PAYMENT_UPDATED", "PAYMENT_RESTORED"):
                    if c.situacao in EM_ABERTO:
                        if a is not None and c.tipo == "mensalidade":
                            _abrir(a, c)
                            if evento == "PAYMENT_CREATED":  # valor certo antes do e-mail com o boleto
                                desconto.acertar_sem_falhar(db, a, DIA_VENCIMENTO)
                        if evento == "PAYMENT_CREATED":
                            avisos.append(aviso_da_cobranca_nova(db, c))
                elif evento == "PAYMENT_OVERDUE":
                    if a is not None and c.tipo == "mensalidade":
                        _abrir(a, c)
                        if a.situacao != "cancelada":
                            a.situacao = "atrasada"
                    _evento(db, esc_id, f"Cobrança de {_brl(c.valor)} vencida em {c.vencimento:%d/%m/%Y} ainda não paga.")
                    avisos.append(aviso_da_cobranca(db, c, "vencida"))
                elif evento in ("PAYMENT_DELETED", "PAYMENT_BANK_SLIP_CANCELLED"):
                    c.situacao = "DELETED" if evento == "PAYMENT_DELETED" else c.situacao
                    if a is not None and a.cobranca_id == c.id:
                        a.cobranca_id = a.link_pagamento = a.vencimento = None
                elif evento in ("PAYMENT_REFUNDED", "PAYMENT_PARTIALLY_REFUNDED", "PAYMENT_CHARGEBACK_REQUESTED",
                                "PAYMENT_CHARGEBACK_DISPUTE"):
                    _evento(db, esc_id, f"Asaas avisou {evento.removeprefix('PAYMENT_').lower().replace('_', ' ')} "
                                        f"da cobrança de {_brl(c.valor)}. Confira no Asaas.", c.valor)
    db.commit()
    return [x for x in avisos if x is not None and x[0] and x[2]]


def resumo(a: Assinatura | None) -> dict | None:
    if a is None:
        return None
    p = planos.PLANOS.get(a.plano)
    db = object_session(a)
    aberta = db.get(Cobranca, a.cobranca_id) if db is not None and a.cobranca_id else None
    return {"plano": a.plano, "plano_nome": p.nome if p else a.plano, "valor": float(a.valor), "ciclo": a.ciclo,
            "forma": a.forma,
            "forma_nome": asaas.FORMAS.get(a.forma, a.forma), "situacao": a.situacao,
            "situacao_nome": SITUACOES.get(a.situacao, a.situacao), "cpf_cnpj": a.cpf_cnpj,
            "link_pagamento": a.link_pagamento, "vencimento": a.vencimento.isoformat() if a.vencimento else None,
            "ultimo_pagamento_em": a.ultimo_pagamento_em.isoformat() if a.ultimo_pagamento_em else None,
            "nome_cobranca": a.nome_cobranca, "email_cobranca": a.email_cobranca,
            "valor_proxima": float(a.valor_asaas if a.valor_asaas is not None else a.valor),
            "valor_aberto": float(aberta.valor) if aberta is not None else None}


def cobranca_json(c: Cobranca, nome: str | None = None) -> dict:
    return {"id": c.id, "escritorio_id": c.escritorio_id, "escritorio": nome, "tipo": c.tipo, "descricao": c.descricao,
            "valor": float(c.valor), "vencimento": c.vencimento.isoformat(), "forma": c.forma,
            "forma_nome": asaas.FORMAS.get(c.forma or "", c.forma), "situacao": c.situacao,
            "situacao_nome": SITUACOES_COBRANCA.get(c.situacao, c.situacao), "link": c.link, "boleto": c.boleto,
            "pago_em": c.pago_em.isoformat() if c.pago_em else None,
            "email_enviado_em": c.email_enviado_em.isoformat() if c.email_enviado_em else None,
            "vencida": c.situacao == "OVERDUE" or (c.situacao == "PENDING" and c.vencimento < regras.hoje())}
