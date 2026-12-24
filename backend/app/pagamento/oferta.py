"""Oferta do fim do teste grátis: 30% na primeira mensalidade para quem assinar perto do fim do teste.

- Vale dos 3 últimos dias do teste até 10 dias depois de vencer (os e-mails saem 3 dias antes, 1 e 7 dias depois).
- Só no plano mensal, só para quem nunca pagou e não tem outro desconto (não soma com nada).
- Aplicada ao contratar (cobranca.contratar): vira um DescontoAssinatura de 1 mensalidade, como o da administração.
- Conta de demonstração fica de fora.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import escritorios as regras
from app.models import Assinatura, Cobranca, DescontoAssinatura, Escritorio

PERCENTUAL = Decimal("30")
DIAS_ANTES = 3  # a oferta aparece quando faltam 3 dias (o último dia conta)
DIAS_DEPOIS = 10  # e continua até 10 dias depois do teste vencido
MOTIVO = "Oferta do fim do teste: 30% na primeira mensalidade"
PAGO = ("RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH")


def janela(esc: Escritorio) -> tuple[date, date] | None:
    if esc.teste_ate is None:
        return None
    return esc.teste_ate - timedelta(days=DIAS_ANTES - 1), esc.teste_ate + timedelta(days=DIAS_DEPOIS)


def ja_pagou(db: Session, esc_id: int) -> bool:
    return bool(db.scalar(select(Cobranca.id).where(Cobranca.escritorio_id == esc_id, Cobranca.situacao.in_(PAGO))
                          .limit(1)))


def vigente(db: Session, esc: Escritorio | None, hoje: date | None = None) -> dict | None:
    """A oferta que vale hoje para a conta, ou None."""
    if esc is None or esc.demonstracao or esc.situacao != "teste":
        return None
    j = janela(esc)
    hoje = hoje or regras.hoje()
    if j is None or not j[0] <= hoje <= j[1]:
        return None
    a = db.get(Assinatura, esc.id)
    if a is not None and a.assinatura_asaas and a.situacao != "cancelada":
        return None  # já assinou
    if db.get(DescontoAssinatura, esc.id) is not None or ja_pagou(db, esc.id):
        return None
    return {"percentual": float(PERCENTUAL), "ate": j[1].isoformat(), "teste_ate": esc.teste_ate.isoformat()}


def aplicar(db: Session, esc: Escritorio, ciclo: str) -> bool:
    """Ao contratar o plano mensal com a oferta valendo: grava o desconto de 1 mensalidade. Devolve se aplicou."""
    if ciclo != "mensal" or vigente(db, esc) is None:
        return False
    db.add(DescontoAssinatura(escritorio_id=esc.id, tipo="percentual", valor=PERCENTUAL, meses=1,
                              primeiro_vencimento=None, motivo=MOTIVO))
    db.flush()
    return True


# ---------------------------------------------------------------------------
# E-mails do fim do teste (jobs/alertas.py): 3 dias antes, 1 e 7 dias depois de vencer
# ---------------------------------------------------------------------------

MARCOS_EMAIL = (("faltam3", -2), ("vencido1", 1), ("vencido7", 7))  # dias em relação a teste_ate
HORA = 9


def mensagem(esc: Escritorio, marco: str, ate: date, base: str) -> tuple[str, str, str]:
    """(assunto, texto, html) de cada marco, com a oferta de 30% e o link para assinar."""
    import html as h
    link = f"{base}/assinatura" if base else ""
    data = f"{ate:%d/%m/%Y}"
    if marco == "faltam3":
        assunto = "Contask NF: seu teste termina em 3 dias (e tem 30% de desconto para você)"
        abre = "Seu teste grátis do Contask NF termina em 3 dias."
    elif marco == "vencido1":
        assunto = "Contask NF: seu teste terminou, e seus dados continuam guardados"
        abre = "Seu teste grátis do Contask NF terminou. As empresas, as notas e as configurações continuam guardadas."
    else:
        assunto = "Contask NF: últimos dias com 30% na primeira mensalidade"
        abre = "Passando para lembrar que a oferta do fim do teste ainda vale, mas por pouco tempo."
    oferta = (f"Assinando até {data}, a primeira mensalidade sai com {int(PERCENTUAL)}% de desconto "
              "(plano mensal, em qualquer plano). O acesso volta assim que o pagamento é confirmado.")
    texto = "\n".join(["Olá!", "", abre, "", oferta, ""] + ([f"Assinar: {link}", ""] if link else [])
                      + ["Dúvidas? É só responder este e-mail ou chamar a gente no WhatsApp.", "", "Equipe Contask NF"])
    botao = (f'<p><a href="{h.escape(link)}" style="display:inline-block;background:#4338ca;color:#fff;padding:10px 18px;'
             f'border-radius:10px;text-decoration:none">Escolher o plano</a></p>') if link else ""
    corpo = (f'<div style="font-family:DM Sans,Arial,sans-serif;font-size:14px;line-height:1.5;color:#1e1b4b;max-width:640px">'
             f'<p>Olá!</p><p>{h.escape(abre)}</p><p><strong>{h.escape(oferta)}</strong></p>{botao}'
             '<p style="color:#5b5b76;font-size:12px">Dúvidas? É só responder este e-mail ou chamar a gente no WhatsApp.'
             '</p><p>Equipe Contask NF</p></div>')
    return assunto, texto, corpo


def avisos_do_teste(db: Session, hoje: date | None = None) -> list[tuple[list[str], str, str, str, str]]:
    """(para, assunto, texto, html, chave) de quem chegou a um marco hoje (ou ontem, se o servidor estava parado).
    A chave vai em `aviso_enviado` depois do envio: o mesmo marco nunca sai duas vezes."""
    from app.models import AvisoEnviado
    from app.pagamento.cobranca import emails_da_conta
    hoje = hoje or regras.hoje()
    saida = []
    for esc in db.scalars(select(Escritorio).where(Escritorio.situacao == "teste", Escritorio.teste_ate.is_not(None),
                                                   Escritorio.demonstracao.is_(False))):
        of = vigente(db, esc, hoje)
        if of is None:
            continue
        for marco, delta in MARCOS_EMAIL:
            dia = esc.teste_ate + timedelta(days=delta)
            chave = f"teste:{esc.id}:{marco}"
            if not dia <= hoje <= dia + timedelta(days=1) or db.get(AvisoEnviado, chave) is not None:
                continue
            para = emails_da_conta(db, esc.id)
            if para:
                saida.append((para, *mensagem(esc, marco, date.fromisoformat(of["ate"]), regras.url_do_sistema(esc)),
                              chave))
            break  # um marco por conta por rodada
    return saida
