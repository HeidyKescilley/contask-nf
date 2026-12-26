"""Administração > Resultados: custo e retorno do Contask (funil, receita, custos, CAC, LTV) e as metas do mês.

Regras (também em docs/RESULTADOS.md):
- Conta = escritório fora da demonstração. Pagante desde o primeiro pagamento de mensalidade confirmado no Asaas.
  Em teste: situação "teste" ou que pagou depois (o uso antes do pagamento é custo do teste grátis). Cortesia: conta
  ativa que nunca pagou (contas antigas e internas).
- Custos medidos pelo sistema: IA separada por uso (app/custos_ia.py: assistente de emissão por conta, atendimento e
  comunicação com clientes, que vai para aquisição, e reforma por conta), certidões da FiscalAPI (por conta) e a taxa
  do Asaas por pagamento. A IA vale, nesta ordem: o gasto real informado pela equipe no mês (ia_assistente,
  ia_atendimento), o saldo real da DeepSeek quando as leituras cobrem o mês (rateado pelos tokens) e a estimativa pela
  tabela oficial. O resto (servidor, anúncios, equipe) é lançado em CustoLancamento.
- O custo de operação é rateado pelo número de contas do mês (pagantes, em teste e cortesia).
- CAC = (aquisição + IA do atendimento + custo do teste grátis) / novos pagantes. Janela de 3 meses para não oscilar.
- LTV = ARPA x margem bruta / churn mensal. Sem cancelamento no histórico, usa o churn estimado da configuração.
- Tudo é estimativa: com poucos pagantes os números mudam muito de um mês para o outro (aviso na tela).
"""
from __future__ import annotations

import calendar
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import custos_ia
from app.core import planos
from app.models import (
    Assinatura, AtContato, AtUso, BuscaJob, CndConsulta, Cobranca, CustoLancamento, Empresa, Escritorio, IaUso, Lead,
    MetaMensal, NotaEmitida, NotaRecorrente, ResultadoConfig, Usuario, Visita,
)

BRASILIA = timezone(timedelta(hours=-3))
PAGO = ("RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH")
CATEGORIAS = {"aquisicao": "Aquisição (anúncios, comissões, vendas)", "operacao": "Operação (servidor, ferramentas, APIs)",
              "equipe": "Equipe (pessoas, pró-labore)",
              "implantacao": "Implantação e gastos únicos (desenvolvimento, marca, domínio, cursos)",
              "ia_assistente": "IA do assistente de emissão (gasto real do mês, do painel do provedor)",
              "ia_atendimento": "IA do atendimento e comunicação (gasto real do mês, do painel do provedor)"}
FIXOS = ("aquisicao", "operacao", "equipe", "implantacao")  # as categorias de IA substituem a estimativa, não somam a ela
# indicador -> (rótulo, unidade, o que é)
INDICADORES_META = {
    "novos_testes": ("Novos testes grátis", "qtd", "Contas criadas no mês"),
    "ativacao": ("Ativação dos testes", "pct", "Testes do mês que emitiram nota, buscaram notas ou usaram a reforma"),
    "conversao": ("Conversão teste em pagante", "pct", "Testes do mês que já pagaram a primeira mensalidade"),
    "novos_pagantes": ("Novos clientes pagantes", "qtd", "Primeira mensalidade paga no mês"),
    "mrr": ("Receita recorrente (MRR)", "brl", "Soma das assinaturas ativas no fim do mês"),
    "recebido": ("Dinheiro recebido", "brl", "Mensalidades e avulsas pagas no mês"),
}
# Referências usadas na sugestão de metas (mercado de SaaS B2B pequeno, teste sem cartão)
CONVERSAO_ALVO = Decimal("15")   # % dos testes que viram pagantes
ATIVACAO_ALVO = Decimal("60")    # % dos testes que chegam a usar de verdade
CRESCIMENTO_TESTES = Decimal("0.20")  # +20% de testes por mês
CHURN_MINIMO_REAL = 3            # meses de histórico com pagantes antes de confiar no churn medido


def mes_de(d: date | datetime) -> date:
    return date(d.year, d.month, 1)


def proximo(m: date, n: int = 1) -> date:
    a, mm = divmod(m.month - 1 + n, 12)
    return date(m.year + a, mm + 1, 1)


def fim_do_mes(m: date) -> date:
    return date(m.year, m.month, calendar.monthrange(m.year, m.month)[1])


def janela(m: date) -> tuple[datetime, datetime]:
    """Início e fim do mês de Brasília, em UTC (o banco guarda UTC)."""
    ini = datetime(m.year, m.month, 1, tzinfo=BRASILIA).astimezone(timezone.utc)
    fim = datetime.combine(proximo(m), datetime.min.time(), tzinfo=BRASILIA).astimezone(timezone.utc)
    return ini, fim


def _local(dt: datetime | None) -> date | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(BRASILIA).date()


def _r(v) -> float:
    return float(Decimal(v or 0).quantize(Decimal("0.01"), ROUND_HALF_UP))


def config(db: Session) -> ResultadoConfig:
    c = db.get(ResultadoConfig, 1)
    if c is None:
        # Pontos de partida para conferir: dólar, tarifa padrão do Asaas por Pix ou boleto e churn de SaaS pequeno.
        # Certidão sem preço até alguém informar o da FiscalAPI. A IA usa a tabela oficial (custos_ia.TABELA).
        c = ResultadoConfig(id=1, dolar=Decimal("5.50"), cnd=None, taxa_cobranca=Decimal("1.99"),
                            churn_estimado=Decimal("5"))
        db.add(c)
        db.commit()
    return c


# ---------------------------------------------------------------------------
# Contas: pagante, teste ou cortesia
# ---------------------------------------------------------------------------

@dataclass
class Conta:
    id: int
    nome: str
    situacao: str
    criada: date | None
    pagou_em: date | None   # primeira mensalidade paga

    def classe(self, dia: date) -> str:
        if self.pagou_em and self.pagou_em <= dia:
            return "pagante"
        if self.situacao == "teste" or self.pagou_em:
            return "teste"
        return "cortesia"


def contas(db: Session) -> dict[int, Conta]:
    primeira = dict(db.execute(select(Cobranca.escritorio_id, func.min(Cobranca.pago_em))
                               .where(Cobranca.situacao.in_(PAGO), Cobranca.tipo == "mensalidade",
                                      Cobranca.pago_em.is_not(None))
                               .group_by(Cobranca.escritorio_id)).all())
    saida = {}
    for e in db.scalars(select(Escritorio).where(Escritorio.demonstracao.is_(False), Escritorio.uso_livre.is_(False))):
        saida[e.id] = Conta(e.id, e.nome, e.situacao, _local(e.criado_em), primeira.get(e.id))
    return saida


def _ativadas(db: Session, ids: set[int]) -> set[int]:
    """Contas que usaram de verdade: emitiram nota, criaram recorrência, terminaram uma busca ou tiraram certidão."""
    if not ids:
        return set()
    feitas = set(db.scalars(select(NotaEmitida.escritorio_id).where(NotaEmitida.escritorio_id.in_(ids))))
    feitas |= set(db.scalars(select(NotaRecorrente.escritorio_id).where(NotaRecorrente.escritorio_id.in_(ids))))
    feitas |= set(db.scalars(select(Empresa.escritorio_id).join(BuscaJob, BuscaJob.empresa_id == Empresa.id)
                             .where(Empresa.escritorio_id.in_(ids), BuscaJob.status == "concluido")))
    feitas |= set(db.scalars(select(CndConsulta.escritorio_id).where(CndConsulta.escritorio_id.in_(ids),
                                                                       CndConsulta.situacao == "ok")))
    return feitas


# ---------------------------------------------------------------------------
# Receita
# ---------------------------------------------------------------------------

def _valor_assinatura(a: Assinatura) -> Decimal:
    """Valor por mês (o plano anual entra dividido por 12)."""
    v = Decimal(a.valor_asaas if a.valor_asaas is not None else a.valor)
    return (v / 12).quantize(Decimal("0.01")) if a.ciclo == "anual" else v


def mrr_atual(db: Session, cs: dict[int, Conta]) -> tuple[Decimal, int]:
    ativas = [a for a in db.scalars(select(Assinatura).where(Assinatura.situacao.in_(("ativa", "atrasada"))))
              if a.escritorio_id in cs and cs[a.escritorio_id].pagou_em]
    return sum((_valor_assinatura(a) for a in ativas), Decimal("0")), len(ativas)


def _cancelados(db: Session, cs: dict[int, Conta], m: date) -> int:
    ini, fim = m, fim_do_mes(m)
    n = 0
    for a in db.scalars(select(Assinatura).where(Assinatura.situacao == "cancelada")):
        d = _local(a.atualizado_em)
        if a.escritorio_id in cs and cs[a.escritorio_id].pagou_em and d and ini <= d <= fim:
            n += 1
    return n


def _pagantes_no_fim(cs: dict[int, Conta], db: Session, m: date) -> int:
    """Contas que já tinham pago até o fim do mês e não estavam canceladas antes dele (aproximação histórica)."""
    fim = fim_do_mes(m)
    canceladas = {a.escritorio_id: _local(a.atualizado_em)
                  for a in db.scalars(select(Assinatura).where(Assinatura.situacao == "cancelada"))}
    return sum(1 for c in cs.values() if c.pagou_em and c.pagou_em <= fim
               and not (canceladas.get(c.id) and canceladas[c.id] <= fim))


def _recebido(db: Session, cs: dict[int, Conta], m: date) -> tuple[Decimal, int]:
    linhas = db.execute(select(Cobranca.valor).where(Cobranca.situacao.in_(PAGO), Cobranca.pago_em >= m,
                                                     Cobranca.pago_em <= fim_do_mes(m),
                                                     Cobranca.escritorio_id.in_(cs.keys()))).scalars().all()
    return sum((Decimal(v) for v in linhas), Decimal("0")), len(linhas)


# ---------------------------------------------------------------------------
# Custos
# ---------------------------------------------------------------------------

def lancados(db: Session, m: date) -> dict[str, Decimal]:
    total: dict[str, Decimal] = defaultdict(Decimal)
    for c in db.scalars(select(CustoLancamento)):
        if custo_vale(c, m):
            total[c.categoria] += Decimal(c.valor)
    return total


def custo_vale(c: CustoLancamento, m: date) -> bool:
    if c.recorrente:
        return c.inicio <= m and (c.fim is None or m <= c.fim)
    return mes_de(c.inicio) == m


def resumo_custos(db: Session, hoje: date | None = None) -> dict:
    """Custo fixo que está valendo neste mês e tudo o que já foi gasto até aqui (lançamentos, sem a IA estimada)."""
    atual = mes_de(hoje or datetime.now(BRASILIA).date())
    fixo: dict[str, Decimal] = defaultdict(Decimal)
    investido: dict[str, Decimal] = defaultdict(Decimal)
    for c in db.scalars(select(CustoLancamento)):
        if c.recorrente and custo_vale(c, atual):
            fixo[c.categoria] += Decimal(c.valor)
        m, ate = mes_de(c.inicio), (min(c.fim, atual) if c.fim else atual) if c.recorrente else mes_de(c.inicio)
        ate = min(ate, atual)
        while m <= ate:
            investido[c.categoria] += Decimal(c.valor)
            m = proximo(m)
    return {"mes": atual.isoformat()[:7],
            "fixo_mensal": _r(sum(fixo.values(), Decimal("0"))), "fixo_por_categoria": {k: _r(v) for k, v in fixo.items()},
            "gasto_total": _r(sum(investido.values(), Decimal("0"))),
            "gasto_por_categoria": {k: _r(v) for k, v in investido.items()}}


def _escritorio_do_contato(db: Session) -> dict[int, int]:
    """Contato do WhatsApp -> escritório de quem conectou o número (para a emissão pelo WhatsApp)."""
    return dict(db.execute(select(AtContato.id, Usuario.escritorio_id).join(Usuario, Usuario.id == AtContato.usuario_id)
                           .where(Usuario.escritorio_id.is_not(None))).all())


def ia_do_mes(db: Session, cs: dict[int, Conta], cfg: ResultadoConfig, m: date, lan: dict[str, Decimal]) -> dict:
    """IA do mês em R$, separada por uso, com a fonte de cada valor e a parte de cada classe de conta.

    Dia a dia: dia coberto pela planilha da DeepSeek vale o custo exato de cada chave (a chave do atendimento é
    dividida entre atendimento e emissão pelo WhatsApp pela proporção dos tokens do dia); dia sem planilha vale a
    estimativa pelos tokens. Sem planilha no mês, o saldo da conta (quando as leituras cobrem o mês) corrige o total.
    O gasto informado pela equipe no mês vale mais que tudo.
    """
    from app.models import IaGastoDia
    ini, fim = janela(m)
    dolar = Decimal(cfg.dolar or 0)
    manual = custos_ia.precos_manuais(db)
    contato_esc = _escritorio_do_contato(db)
    usos = list(custos_ia.USOS)
    grupos: dict[str, list] = {k: [] for k in usos}
    for u in db.scalars(select(IaUso).where(IaUso.criado_em >= ini, IaUso.criado_em < fim)):
        grupos[custos_ia.uso_de(u)].append((u, u.escritorio_id))
    for u in db.scalars(select(AtUso).where(AtUso.criado_em >= ini, AtUso.criado_em < fim)):
        grupos[custos_ia.uso_de(u)].append((u, contato_esc.get(u.contato_id) if u.agente == "notas" else None))
    # estimativa por uso, por dia, separando o que foi pela chave do atendimento (AtUso) e o resto
    est_dia: dict[tuple[str, date, bool], Decimal] = defaultdict(Decimal)
    classe_dia: dict[tuple[str, date], dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    detalhe: dict[str, dict] = {}
    for uso, itens in grupos.items():
        soma = custos_ia.somar([u for u, _ in itens], manual)
        prop = custos_ia.proporcao_cache([u for u, _ in itens])
        for u, esc in itens:
            v = custos_ia.custo_linha(u.provedor, u.modelo, u.criado_em, u.tokens_entrada, u.tokens_cache,
                                      u.tokens_saida, manual, prop)
            if v is None:
                continue
            brl = Decimal(str(v)) * dolar
            dia = _local(u.criado_em)
            est_dia[(uso, dia, isinstance(u, AtUso))] += brl
            if esc in cs:
                classe_dia[(uso, dia)][cs[esc].classe(dia)] += brl
        detalhe[uso] = {"chamadas": soma.chamadas, "entrada": soma.entrada, "cache": soma.cache, "saida": soma.saida,
                        "usd": round(soma.usd, 4), "sem_preco": sorted(soma.sem_preco), "cache_estimado": soma.estimado}
    estimado = {k: sum((v for (u, _, _), v in est_dia.items() if u == k), Decimal("0")) for k in usos}

    # planilha importada: custo exato por dia e por chave
    cobertos = custos_ia.dias_cobertos(db, m, fim_do_mes(m))
    real_dia: dict[tuple[str, date], Decimal] = defaultdict(Decimal)
    chaves_vistas: dict[str, str] = {}
    for g in db.scalars(select(IaGastoDia).where(IaGastoDia.dia >= m, IaGastoDia.dia <= fim_do_mes(m))):
        uso_chave = custos_ia.uso_da_chave(g.chave_nome, cfg.chaves_ia)
        chaves_vistas[g.chave_nome] = uso_chave
        brl = Decimal(g.custo_usd) * dolar
        if uso_chave == "atendimento":
            # a chave do atendimento também paga a emissão pelo WhatsApp (agente "notas")
            a = est_dia.get(("atendimento", g.dia, True), Decimal("0"))
            n = est_dia.get(("assistente", g.dia, True), Decimal("0"))
            parte_notas = brl * n / (a + n) if (a + n) else Decimal("0")
            real_dia[("assistente", g.dia)] += parte_notas
            real_dia[("atendimento", g.dia)] += brl - parte_notas
        else:
            # a chave do sistema paga o assistente e a reforma: divide pela estimativa do dia
            a = est_dia.get(("assistente", g.dia, False), Decimal("0"))
            r = est_dia.get(("reforma", g.dia, False), Decimal("0"))
            parte_ref = brl * r / (a + r) if (a + r) else Decimal("0")
            real_dia[("reforma", g.dia)] += parte_ref
            real_dia[(uso_chave if uso_chave != "atendimento" else "assistente", g.dia)] += brl - parte_ref

    final, fonte, por_classe_uso = {}, {}, {}
    dias_mes = {k[1] for k in est_dia} | {k[1] for k in real_dia}
    for uso in usos:
        tot, por = Decimal("0"), defaultdict(Decimal)
        for dia in dias_mes:
            est = est_dia.get((uso, dia, False), Decimal("0")) + est_dia.get((uso, dia, True), Decimal("0"))
            valor = real_dia.get((uso, dia), Decimal("0")) if dia in cobertos else est
            tot += valor
            fator = valor / est if est else Decimal("0")
            for k, v in classe_dia.get((uso, dia), {}).items():
                por[k] += v * fator
        final[uso], por_classe_uso[uso] = tot, por
        if not cobertos:
            fonte[uso] = "tokens"
        elif all(d in cobertos for d in dias_mes if est_dia.get((uso, d, False)) or est_dia.get((uso, d, True))
                 or real_dia.get((uso, d))):
            fonte[uso] = "planilha"
        else:
            fonte[uso] = "planilha_parcial"

    real = custos_ia.gasto_real(db, ini, fim)
    cobre = False
    if not cobertos and real and real.get("valor") is not None and real.get("moeda") == "USD":
        primeira = db.scalar(select(func.min(custos_ia.IaSaldo.lido_em)))
        cobre = primeira is not None and custos_ia._aware(primeira) <= ini + timedelta(hours=12)
        tot = sum(final.values(), Decimal("0"))
        if cobre and tot > 0:
            real_brl = Decimal(str(real["valor"])) * dolar
            for k in usos:
                fator = real_brl / tot
                final[k] *= fator
                por_classe_uso[k] = defaultdict(Decimal, {c: v * fator for c, v in por_classe_uso[k].items()})
                fonte[k] = "saldo"
    for uso, cat in (("assistente", "ia_assistente"), ("atendimento", "ia_atendimento")):
        if cat in lan:
            antes = final[uso]
            final[uso], fonte[uso] = lan[cat], "informado"
            fator = lan[cat] / antes if antes else Decimal("0")
            por_classe_uso[uso] = defaultdict(Decimal, {c: v * fator for c, v in por_classe_uso[uso].items()})
    # parte de cada classe de conta; o que não tem conta ligada é rateado depois com a operação
    por_classe: dict[str, Decimal] = defaultdict(Decimal)
    sem_conta = Decimal("0")
    for uso in ("assistente", "reforma"):
        atribuido = sum(por_classe_uso[uso].values(), Decimal("0"))
        for k, v in por_classe_uso[uso].items():
            por_classe[k] += v
        sem_conta += max(Decimal("0"), final[uso] - atribuido)
    planilha = None
    if cobertos:
        planilha = {"de": min(cobertos).isoformat(), "ate": max(cobertos).isoformat(), "dias": len(cobertos),
                    "chaves": [{"nome": k, "uso": v} for k, v in sorted(chaves_vistas.items())]}
    return {"final": final, "fonte": fonte, "estimado": estimado, "detalhe": detalhe, "por_classe": por_classe,
            "sem_conta": sem_conta, "real": real, "real_cobre_mes": cobre, "planilha": planilha}


def custos_medidos(db: Session, cs: dict[int, Conta], cfg: ResultadoConfig, m: date,
                   lan: dict[str, Decimal] | None = None) -> dict:
    """Custos que o sistema mede, separados por classe de conta no momento do uso."""
    ini, fim = janela(m)
    lan = lancados(db, m) if lan is None else lan
    ia = ia_do_mes(db, cs, cfg, m, lan)
    por_classe: dict[str, Decimal] = defaultdict(Decimal, ia["por_classe"])
    n_cnd = 0
    for esc, criado in db.execute(select(CndConsulta.escritorio_id, CndConsulta.criado_em)
                                  .where(CndConsulta.situacao == "ok", CndConsulta.criado_em >= ini,
                                         CndConsulta.criado_em < fim)):
        if esc not in cs:
            continue
        n_cnd += 1
        if cfg.cnd is not None:
            por_classe[cs[esc].classe(_local(criado))] += Decimal(cfg.cnd)
    _, n_pag = _recebido(db, cs, m)
    taxas = Decimal(cfg.taxa_cobranca) * n_pag if cfg.taxa_cobranca is not None else None
    return {"por_classe": por_classe, "ia": ia, "ia_atendimento": ia["final"]["atendimento"],
            "ia_sem_conta": ia["sem_conta"], "certidoes": n_cnd,
            "cnd": Decimal(cfg.cnd) * n_cnd if cfg.cnd is not None else None, "pagamentos": n_pag, "taxas": taxas}


def _contas_do_mes(cs: dict[int, Conta], m: date) -> dict[str, int]:
    """Contas existentes no mês por classe (no fim do mês), para ratear a operação."""
    fim = fim_do_mes(m)
    n: dict[str, int] = defaultdict(int)
    for c in cs.values():
        if c.criada and c.criada > fim:
            continue
        n[c.classe(fim)] += 1
    return n


# ---------------------------------------------------------------------------
# O mês
# ---------------------------------------------------------------------------

def _funil(db: Session, cs: dict[int, Conta], m: date) -> dict:
    fim = fim_do_mes(m)
    visitantes = db.scalar(select(func.count()).select_from(
        select(Visita.dia, Visita.visitante).where(Visita.dia >= m, Visita.dia <= fim).distinct().subquery())) or 0
    ini_dt, fim_dt = janela(m)
    leads = db.scalar(select(func.count(Lead.id)).where(Lead.criado_em >= ini_dt, Lead.criado_em < fim_dt,
                                                         Lead.resultado != "email_existente")) or 0
    testes = {c.id for c in cs.values() if c.criada and m <= c.criada <= fim}
    ativados = _ativadas(db, testes)
    pagaram = {i for i in testes if cs[i].pagou_em and cs[i].pagou_em >= cs[i].criada}
    novos = [c for c in cs.values() if c.pagou_em and m <= c.pagou_em <= fim]
    return {"visitantes": visitantes, "leads": leads, "testes": len(testes), "ativados": len(ativados),
            "pagaram": len(pagaram), "novos_pagantes": len(novos), "novos": novos}


def _pct(a, b) -> float | None:
    return round(100 * a / b, 1) if b else None


def _div(a: Decimal | None, b) -> Decimal | None:
    if a is None or not b:
        return None
    return Decimal(a) / Decimal(b)


def calcular(db: Session, m: date, hoje: date | None = None) -> dict:
    hoje = hoje or datetime.now(BRASILIA).date()
    cfg = config(db)
    cs = contas(db)
    f = _funil(db, cs, m)
    lan = lancados(db, m)
    med = custos_medidos(db, cs, cfg, m, lan)
    n_contas = _contas_do_mes(cs, m)
    total_contas = sum(n_contas.values())
    # operação, equipe e a IA do assistente que não tem conta ligada: rateadas pelas contas do mês
    operacao = lan.get("operacao", Decimal("0")) + lan.get("equipe", Decimal("0")) + med["ia_sem_conta"]
    rateio = {k: operacao * v / total_contas if total_contas else Decimal("0") for k, v in n_contas.items()}

    recebido, _ = _recebido(db, cs, m)
    if m == mes_de(hoje):
        mrr, pagantes = mrr_atual(db, cs)
    else:  # mês passado: aproximação pelo que entrou de mensalidade
        pagantes = _pagantes_no_fim(cs, db, m)
        anuais = set(db.scalars(select(Assinatura.escritorio_id).where(Assinatura.ciclo == "anual")))
        mrr = sum((Decimal(v) / 12 if e in anuais else Decimal(v) for e, v in db.execute(
            select(Cobranca.escritorio_id, Cobranca.valor).where(
                Cobranca.situacao.in_(PAGO), Cobranca.tipo == "mensalidade", Cobranca.vencimento >= m,
                Cobranca.vencimento <= fim_do_mes(m)))), Decimal("0"))
    arpa = _div(mrr, pagantes)
    cancelados = _cancelados(db, cs, m)

    # Custo do teste grátis e das contas de cortesia: medido + rateio da operação
    teste_medido = med["por_classe"].get("teste", Decimal("0"))
    custo_teste = teste_medido + rateio.get("teste", Decimal("0"))
    custo_cortesia = med["por_classe"].get("cortesia", Decimal("0")) + rateio.get("cortesia", Decimal("0"))
    custo_servir = (med["por_classe"].get("pagante", Decimal("0")) + rateio.get("pagante", Decimal("0"))
                    + (med["taxas"] or Decimal("0")))
    aquisicao = lan.get("aquisicao", Decimal("0")) + (med["ia_atendimento"] or Decimal("0"))

    total_custos = (sum(med["por_classe"].values(), Decimal("0")) + med["ia_sem_conta"] + med["ia_atendimento"]
                    + (med["taxas"] or Decimal("0")) + sum((lan.get(k, Decimal("0")) for k in FIXOS), Decimal("0")))

    # CAC na janela de 3 meses (este e os 2 anteriores)
    janela = [proximo(m, -i) for i in range(3)]
    cac_custo, cac_novos = Decimal("0"), 0
    for jm in janela:
        if jm == m:
            cac_custo += aquisicao + custo_teste
            cac_novos += f["novos_pagantes"]
            continue
        jlan = lancados(db, jm)
        jmed = custos_medidos(db, cs, cfg, jm, jlan)
        jn = _contas_do_mes(cs, jm)
        jtot = sum(jn.values())
        jop = jlan.get("operacao", Decimal("0")) + jlan.get("equipe", Decimal("0")) + jmed["ia_sem_conta"]
        cac_custo += (jlan.get("aquisicao", Decimal("0")) + jmed["ia_atendimento"]
                      + jmed["por_classe"].get("teste", Decimal("0")) + (jop * jn.get("teste", 0) / jtot if jtot else 0))
        cac_novos += sum(1 for c in cs.values() if c.pagou_em and jm <= c.pagou_em <= fim_do_mes(jm))
    cac = _div(cac_custo, cac_novos)

    # Margem bruta por pagante e churn
    margem = None
    if mrr and pagantes:
        margem = max(Decimal("-1"), (mrr - custo_servir) / mrr)
    meses_com_pagantes = sum(1 for i in range(6) if _pagantes_no_fim(cs, db, proximo(m, -i)) > 0)
    canc_6 = sum(_cancelados(db, cs, proximo(m, -i)) for i in range(6))
    base_6 = sum(_pagantes_no_fim(cs, db, proximo(m, -i - 1)) for i in range(6))
    churn_medido = Decimal(canc_6) / Decimal(base_6) * 100 if base_6 else None
    churn_real = churn_medido is not None and meses_com_pagantes >= CHURN_MINIMO_REAL and canc_6 > 0
    churn = churn_medido if churn_real else Decimal(cfg.churn_estimado)
    ltv = arpa * margem / (churn / 100) if (arpa and margem is not None and margem > 0 and churn) else None
    payback = cac / (arpa * margem) if (cac and arpa and margem and margem > 0) else None

    avisos = []
    if pagantes < 10:
        avisos.append(f"Amostra pequena: {pagantes} pagante(s). CAC, LTV e churn mudam muito a cada cliente novo; "
                      "use como direção, não como número fechado.")
    ia = med["ia"]
    sem_preco = sorted({x for d in ia["detalhe"].values() for x in d["sem_preco"]})
    if sem_preco:
        avisos.append(f"Modelo de IA sem preço: {', '.join(sem_preco)}. Informe o preço na tela do Assistente IA ou do "
                      "Atendimento, ou o gasto real do mês em Custos.")
    if any(ia["fonte"][k] in ("tokens", "planilha_parcial") for k in ("assistente", "atendimento")) \
            and ia["estimado"]["assistente"] + ia["estimado"]["atendimento"]:
        avisos.append("Parte da IA do mês está estimada pelos tokens. Para o valor exato, importe a planilha de uso do "
                      "painel da DeepSeek (Usage > Export) em Custos e preços.")
    plano_cnd = any(custo_vale(x, m) and "fiscal" in x.descricao.lower() for x in db.scalars(select(CustoLancamento)))
    if cfg.cnd is None and med["certidoes"] and not plano_cnd:
        avisos.append(f"Sem preço da certidão: {med['certidoes']} certidão(ões) da FiscalAPI no mês não entraram no custo. "
                      "Lance o plano da FiscalAPI como custo mensal ou informe o preço por certidão em Custos e preços.")
    if not any(lan.get(k) for k in FIXOS):
        avisos.append("Nenhum custo lançado neste mês (servidor, anúncios, equipe): o resultado mostra só os custos que o "
                      "sistema mede sozinho.")
    if not churn_real:
        avisos.append(f"Churn estimado em {_r(cfg.churn_estimado):g}% ao mês (ainda sem histórico de cancelamentos).")

    novos_mrr = Decimal("0")
    for c in f["novos"]:
        a = db.get(Assinatura, c.id)
        if a is not None:
            novos_mrr += _valor_assinatura(a)

    realizado = {"novos_testes": f["testes"], "ativacao": _pct(f["ativados"], f["testes"]),
                 "conversao": _pct(f["pagaram"], f["testes"]), "novos_pagantes": f["novos_pagantes"],
                 "mrr": _r(mrr), "recebido": _r(recebido)}
    return {
        "mes": m.isoformat()[:7], "atual": m == mes_de(hoje),
        "funil": {k: f[k] for k in ("visitantes", "leads", "testes", "ativados", "pagaram", "novos_pagantes")}
        | {"visita_lead": _pct(f["leads"], f["visitantes"]), "lead_teste": _pct(f["testes"], f["leads"]),
           "teste_ativado": _pct(f["ativados"], f["testes"]), "teste_pago": _pct(f["pagaram"], f["testes"])},
        "receita": {"mrr": _r(mrr), "arr": _r(mrr * 12), "recebido": _r(recebido), "pagantes": pagantes,
                    "arpa": _r(arpa) if arpa is not None else None, "novos_mrr": _r(novos_mrr), "cancelados": cancelados},
        "custos": {
            "ia": {uso: {"rotulo": custos_ia.USOS[uso], "valor": _r(ia["final"][uso]), "fonte": ia["fonte"][uso],
                         "estimado": _r(ia["estimado"][uso]), **ia["detalhe"][uso]} for uso in custos_ia.USOS},
            "ia_real": ia["real"], "ia_real_cobre_mes": ia["real_cobre_mes"], "ia_planilha": ia["planilha"],
            "dolar": float(cfg.dolar),
            "certidoes": med["certidoes"], "cnd": _r(med["cnd"]) if med["cnd"] is not None else None,
            "pagamentos": med["pagamentos"], "taxas": _r(med["taxas"]) if med["taxas"] is not None else None,
            "lancados": {k: _r(lan.get(k)) for k in CATEGORIAS}, "total": _r(total_custos),
        },
        "contas": {"pagantes": n_contas.get("pagante", 0), "teste": n_contas.get("teste", 0),
                   "cortesia": n_contas.get("cortesia", 0)},
        "unidade": {
            "custo_teste": _r(custo_teste), "custo_por_teste": _r(_div(custo_teste, n_contas.get("teste", 0)))
            if n_contas.get("teste") else None,
            "custo_cortesia": _r(custo_cortesia), "custo_servir": _r(custo_servir),
            "custo_por_pagante": _r(_div(custo_servir, pagantes)) if pagantes else None,
            "cac": _r(cac) if cac is not None else None, "cac_custo": _r(cac_custo), "cac_novos": cac_novos,
            "margem": round(float(margem) * 100, 1) if margem is not None else None,
            "churn": round(float(churn), 1), "churn_estimado": not churn_real,
            "ltv": _r(ltv) if ltv is not None else None,
            "ltv_cac": round(float(ltv / cac), 1) if (ltv and cac) else None,
            "payback": round(float(payback), 1) if payback is not None else None,
            "resultado": _r(recebido - total_custos),
        },
        "conversoes": [{"escritorio": c.nome, "pago_em": c.pagou_em.isoformat(),
                        "plano": _nome_plano(db, c.id), "valor": _r(_valor_assinatura(a)) if (a := db.get(Assinatura, c.id)) else None}
                       for c in sorted(f["novos"], key=lambda x: x.pagou_em, reverse=True)],
        "metas": metas_do_mes(db, m, realizado, hoje),
        "avisos": avisos,
    }


def _nome_plano(db: Session, esc: int) -> str | None:
    a = db.get(Assinatura, esc)
    p = planos.PLANOS.get(a.plano) if a else None
    return p.nome if p else (a.plano if a else None)


def serie(db: Session, m: date, meses: int = 6, hoje: date | None = None) -> list[dict]:
    """Evolução dos principais números, do mais antigo ao mês escolhido."""
    saida = []
    for i in range(meses - 1, -1, -1):
        x = calcular(db, proximo(m, -i), hoje)
        saida.append({"mes": x["mes"], "testes": x["funil"]["testes"], "novos_pagantes": x["funil"]["novos_pagantes"],
                      "mrr": x["receita"]["mrr"], "recebido": x["receita"]["recebido"],
                      "custos": x["custos"]["total"], "resultado": x["unidade"]["resultado"]})
    return saida


# ---------------------------------------------------------------------------
# Metas
# ---------------------------------------------------------------------------

def metas_do_mes(db: Session, m: date, realizado: dict, hoje: date) -> list[dict]:
    salvas = {x.indicador: Decimal(x.valor) for x in db.scalars(select(MetaMensal).where(MetaMensal.mes == m))}
    dias = calendar.monthrange(m.year, m.month)[1]
    if hoje < m:
        passados = 0
    elif hoje > fim_do_mes(m):
        passados = dias
    else:
        passados = hoje.day
    saida = []
    for ind, (rotulo, unidade, explica) in INDICADORES_META.items():
        meta = salvas.get(ind)
        feito = realizado.get(ind)
        item = {"indicador": ind, "rotulo": rotulo, "unidade": unidade, "explica": explica,
                "meta": float(meta) if meta is not None else None, "realizado": feito, "progresso": None,
                "situacao": "sem_meta", "falta": None, "ritmo": None}
        if meta is not None and meta > 0:
            feito_d = Decimal(str(feito or 0))
            item["progresso"] = round(float(feito_d / meta * 100), 1)
            item["falta"] = float(max(Decimal("0"), meta - feito_d))
            if feito_d >= meta:
                item["situacao"] = "batida"
            elif unidade == "pct":  # taxa: não tem ritmo de dias
                item["situacao"] = "abaixo" if passados >= dias else "andamento"
            else:
                esperado = meta * passados / dias
                if passados >= dias:
                    item["situacao"] = "nao_batida"
                else:
                    item["situacao"] = "no_ritmo" if feito_d >= esperado else "atras"
                    restantes = dias - passados + (1 if passados else 0)
                    if restantes > 0 and unidade == "qtd":
                        item["ritmo"] = f"{math.ceil(item['falta'])} em {restantes} dia(s)"
        saida.append(item)
    return saida


def sugerir_metas(db: Session, inicio: date, meses: int = 6, hoje: date | None = None) -> list[dict]:
    """Metas para começar: crescimento de 20% nos testes ao mês, 60% de ativação e 15% de conversão (referências de
    SaaS B2B com teste grátis sem cartão). O MRR soma os novos pagantes pelo ARPA de hoje (ou o plano mais vendido)
    e desconta o churn estimado."""
    hoje = hoje or datetime.now(BRASILIA).date()
    cfg = config(db)
    cs = contas(db)
    mrr, pagantes = mrr_atual(db, cs)
    arpa = (mrr / pagantes) if pagantes else planos.PLANOS["contador_plus"].preco
    base = calcular(db, mes_de(hoje), hoje)
    testes_hoje = max(base["funil"]["testes"], 10)
    churn = Decimal(cfg.churn_estimado) / 100
    saida, testes, mrr_meta = [], Decimal(testes_hoje), mrr
    for i in range(meses):
        m = proximo(inicio, i)
        testes = (testes * (1 + CRESCIMENTO_TESTES)).quantize(Decimal("1"), ROUND_HALF_UP)
        novos = max(Decimal("1"), (testes * CONVERSAO_ALVO / 100).quantize(Decimal("1"), ROUND_HALF_UP))
        mrr_meta = (mrr_meta * (1 - churn) + novos * arpa).quantize(Decimal("1"), ROUND_HALF_UP)
        for ind, v in (("novos_testes", testes), ("ativacao", ATIVACAO_ALVO), ("conversao", CONVERSAO_ALVO),
                       ("novos_pagantes", novos), ("mrr", mrr_meta), ("recebido", mrr_meta)):
            saida.append({"mes": m.isoformat()[:7], "indicador": ind, "valor": float(v)})
    return saida


def salvar_metas(db: Session, itens: list[tuple[date, str, Decimal | None]]) -> None:
    for m, ind, v in itens:
        if ind not in INDICADORES_META:
            raise ValueError(f"Indicador desconhecido: {ind}")
        atual = db.scalar(select(MetaMensal).where(MetaMensal.mes == m, MetaMensal.indicador == ind))
        if v is None:
            if atual is not None:
                db.delete(atual)
        elif atual is None:
            db.add(MetaMensal(mes=m, indicador=ind, valor=v))
        else:
            atual.valor = v
    db.commit()


def metas(db: Session, inicio: date, meses: int = 6) -> list[dict]:
    fim = proximo(inicio, meses)
    return [{"mes": x.mes.isoformat()[:7], "indicador": x.indicador, "valor": float(x.valor)}
            for x in db.scalars(select(MetaMensal).where(MetaMensal.mes >= inicio, MetaMensal.mes < fim)
                                .order_by(MetaMensal.mes))]
