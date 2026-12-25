"""Pesquisa do teste grátis: opinião, dificuldades, melhorias e funções novas, com 20% nas 3 primeiras mensalidades.

Regras (decididas em 25/12/2026):
- Aparece no sistema a partir do 7º dia da conta de teste (contado da criação) para quem nunca pagou, inclusive
  depois do fim do teste (até `DIAS_DEPOIS` dias). Conta de demonstração e conta sem teste ficam de fora.
- Uma resposta por conta vale o desconto. "Responder depois" volta a mostrar em `DIAS_ADIADA` dias.
- Quem responde ganha `PERCENTUAL`% nas `MESES` primeiras mensalidades (DescontoAssinatura, o mesmo do botão
  Desconto da administração). Substitui a oferta de 30% do fim do teste, que só vale para quem não tem desconto.
  Não soma com outro desconto já dado nem com o plano anual (que já tem 2 meses grátis): fica registrado o porquê.
- No 7º dia sai também um e-mail com o convite (jobs/alertas.convidar_pesquisa_teste), uma vez por conta.
"""
from __future__ import annotations

import html as h
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import escritorios as regras
from app.models import Assinatura, DescontoAssinatura, Escritorio, PesquisaTeste, Usuario

log = logging.getLogger(__name__)

DIA = 7  # a partir de quantos dias de conta
DIAS_DEPOIS = 30  # até quantos dias depois do fim do teste ainda aparece
DIAS_ADIADA = 2
PERCENTUAL = Decimal("20")
MESES = 3
MOTIVO = "Pesquisa do teste grátis (20% nas 3 primeiras mensalidades)"

# Funções que a pessoa pode marcar como as que mais ajudaram (o texto aparece igual na tela)
FUNCOES = {
    "buscas": "Busca automática das notas",
    "emissor": "Emissor de NFS-e",
    "recorrentes": "Notas recorrentes",
    "whatsapp": "Notas pelo WhatsApp",
    "assistente": "Assistente de emissão (IA)",
    "entradas": "NF-e de entrada",
    "relatorios": "Relatórios e planilhas",
    "fechamento": "Fechamento do mês",
    "reforma": "Reforma tributária",
    "api": "API e integrações",
}
MOTIVOS = {
    "preco": "Preço",
    "falta_funcao": "Falta uma função que eu preciso",
    "dificil": "Achei difícil de usar",
    "sem_tempo": "Não tive tempo de testar",
    "outro_sistema": "Já uso outro sistema",
    "nao_preciso": "Não preciso agora",
    "outro": "Outro motivo",
}
PRETENDE = {"sim": "Sim", "talvez": "Talvez", "nao": "Não"}


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def inicio_do_teste(esc: Escritorio) -> date | None:
    c = _utc(esc.criado_em)
    return c.astimezone(regras.BRASILIA).date() if c else None


def respondida(db: Session, esc_id: int) -> PesquisaTeste | None:
    return db.scalar(select(PesquisaTeste).where(PesquisaTeste.escritorio_id == esc_id,
                                                 PesquisaTeste.adiada.is_(False)).limit(1))


def no_prazo(db: Session, esc: Escritorio | None, hoje: date | None = None) -> bool:
    """A conta está na janela da pesquisa (sem olhar quem já respondeu ou adiou)."""
    from app.pagamento.oferta import ja_pagou
    if esc is None or esc.demonstracao or esc.teste_ate is None or esc.situacao not in ("teste", "ativo"):
        return False
    hoje = hoje or regras.hoje()
    ini = inicio_do_teste(esc)
    if ini is None or hoje < ini + timedelta(days=DIA) or hoje > esc.teste_ate + timedelta(days=DIAS_DEPOIS):
        return False
    return not ja_pagou(db, esc.id)


def pendente(db: Session, u: Usuario, hoje: date | None = None) -> dict:
    """{"mostrar": bool, ...} para a tela. Quem é só da administração nunca vê."""
    if u.admin_sistema or not u.escritorio_id:
        return {"mostrar": False}
    esc = db.get(Escritorio, u.escritorio_id)
    if not no_prazo(db, esc, hoje) or respondida(db, esc.id) is not None:
        return {"mostrar": False}
    ultima = db.scalar(select(PesquisaTeste).where(PesquisaTeste.usuario_id == u.id)
                       .order_by(PesquisaTeste.momento.desc()).limit(1))
    if ultima is not None and datetime.now(timezone.utc) - _utc(ultima.momento) < timedelta(days=DIAS_ADIADA):
        return {"mostrar": False}
    return {"mostrar": True, "percentual": int(PERCENTUAL), "meses": MESES, "funcoes": FUNCOES,
            "motivos": MOTIVOS}


def dar_desconto(db: Session, esc: Escritorio) -> str:
    """Grava os 20% por 3 meses. Devolve dado | ja_tinha | anual."""
    from app.pagamento import desconto
    from app.pagamento.cobranca import DIA_VENCIMENTO
    a = db.get(Assinatura, esc.id)
    if a is not None and a.situacao != "cancelada" and a.ciclo == "anual":
        return "anual"
    if db.get(DescontoAssinatura, esc.id) is not None:
        return "ja_tinha"
    d = DescontoAssinatura(escritorio_id=esc.id, tipo="percentual", valor=PERCENTUAL, meses=MESES, motivo=MOTIVO)
    d.primeiro_vencimento = desconto.proximo_vencimento_aberto(db, esc, a, DIA_VENCIMENTO)
    db.add(d)
    db.flush()
    desconto.acertar_sem_falhar(db, a, DIA_VENCIMENTO)  # quem já assinou: as mensalidades em aberto mudam na hora
    return "dado"


def texto_desconto(situacao: str | None) -> str:
    return {"dado": f"Pronto! Você ganhou {int(PERCENTUAL)}% de desconto nas {MESES} primeiras mensalidades. "
                    "Ele entra sozinho quando você assinar um plano mensal.",
            "ja_tinha": "Obrigado! A sua conta já tem um desconto, que continua valendo (os descontos não somam).",
            "anual": "Obrigado! O plano anual já tem 2 meses grátis e não soma outro desconto."}.get(situacao or "",
                                                                                                "Obrigado!")


def resumo(r: PesquisaTeste) -> str:
    """Uma linha para a Luiza, o painel e o follow-up."""
    partes = []
    if r.nps is not None:
        partes.append(f"nota {r.nps}/10")
    if r.facilidade:
        partes.append(f"facilidade {r.facilidade}/5")
    if r.gostou:
        partes.append("gostou de " + ", ".join(FUNCOES.get(f, f) for f in r.gostou))
    if r.pretende:
        partes.append(f"pretende assinar: {PRETENDE.get(r.pretende, r.pretende)}"
                      + (f" ({MOTIVOS.get(r.motivo, r.motivo)})" if r.motivo else ""))
    for rot, v in (("travou em", r.dificuldade), ("melhorias", r.melhorias), ("quer", r.nova_funcao)):
        if v:
            partes.append(f"{rot}: {v[:200]}")
    return "; ".join(partes)


def convites(db: Session, hoje: date | None = None) -> list[tuple[list[str], str, str, str, str]]:
    """(para, assunto, texto, html, chave) das contas que chegaram ao 7º dia hoje (ou ontem) sem responder."""
    from app.models import AvisoEnviado
    from app.pagamento.cobranca import emails_da_conta
    hoje = hoje or regras.hoje()
    saida = []
    for esc in db.scalars(select(Escritorio).where(Escritorio.situacao == "teste", Escritorio.teste_ate.is_not(None),
                                                   Escritorio.demonstracao.is_(False))):
        ini = inicio_do_teste(esc)
        chave = f"pesquisa_teste:{esc.id}"
        if ini is None or not ini + timedelta(days=DIA) <= hoje <= ini + timedelta(days=DIA + 1):
            continue
        if db.get(AvisoEnviado, chave) is not None or respondida(db, esc.id) or not no_prazo(db, esc, hoje):
            continue
        para = emails_da_conta(db, esc.id)
        if para:
            saida.append((para, *mensagem(regras.url_do_sistema(esc)), chave))
    return saida


def mensagem(base: str) -> tuple[str, str, str]:
    link = f"{base}/?pesquisa=teste" if base else ""
    assunto = f"Contask NF: 2 minutos da sua opinião valem {int(PERCENTUAL)}% de desconto"
    abre = ("Você já está há uma semana com o Contask NF. Queremos saber o que está funcionando, onde você travou "
            "e o que falta para o sistema ficar do seu jeito.")
    premio = (f"Respondendo a pesquisa (leva uns 2 minutos), você ganha {int(PERCENTUAL)}% de desconto nas "
              f"{MESES} primeiras mensalidades.")
    texto = "\n".join(["Olá!", "", abre, "", premio, ""] + ([f"Responder: {link}", ""] if link else [])
                      + ["A pesquisa também aparece no sistema, no próximo acesso.", "", "Equipe Contask NF"])
    botao = (f'<p><a href="{h.escape(link)}" style="display:inline-block;background:#4338ca;color:#fff;padding:10px 18px;'
             f'border-radius:10px;text-decoration:none">Responder a pesquisa</a></p>') if link else ""
    corpo = (f'<div style="font-family:DM Sans,Arial,sans-serif;font-size:14px;line-height:1.5;color:#1e1b4b;max-width:640px">'
             f'<p>Olá!</p><p>{h.escape(abre)}</p><p><strong>{h.escape(premio)}</strong></p>{botao}'
             '<p style="color:#5b5b76;font-size:12px">A pesquisa também aparece no sistema, no próximo acesso.</p>'
             '<p>Equipe Contask NF</p></div>')
    return assunto, texto, corpo


def linha_da_conta(db: Session, esc_id: int) -> str | None:
    """"Pesquisa do teste: ..." para a Luiza e as sugestões de follow-up (None se não respondeu)."""
    r = respondida(db, esc_id)
    if r is None:
        return None
    return (f"Respondeu a pesquisa do teste em {_utc(r.momento).astimezone(regras.BRASILIA):%d/%m/%Y}: {resumo(r)}"
            + ("; ganhou 20% nas 3 primeiras mensalidades" if r.desconto == "dado" else ""))
