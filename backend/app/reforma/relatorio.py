"""PDF do Simulador 2027, no visual dos relatórios do Contask (app/relatorios/estilo.py)."""
from __future__ import annotations

from datetime import datetime, timezone

from reportlab.platypus import KeepTogether, Spacer

from app.relatorios import estilo as e
from app.reforma.simulador import CLASSES, MESES

TOM = {"economia": "ok", "oportunidade": "marca", "atencao": "alerta", "decisao": "marca", "dados": "alerta"}
ROTULO = {"economia": "Economia", "oportunidade": "Oportunidade", "atencao": "Atenção", "decisao": "Decisão",
          "dados": "Dados"}


def _pct(v: float) -> str:
    return f"{v:.2f}%".replace(".", ",")


def pdf(sim, res: dict, grupos: list[dict], quem: str) -> bytes:
    t, a = res["totais"], res["aliquotas"]
    dif = t["diferenca"]
    corpo = [
        e.Cartoes([
            ("Receita do ano (com nota)", e.moeda(t["receita"]), f"{e.inteiro(res['notas'])} notas, {e.inteiro(res['itens'])} itens", "marca"),
            ("Hoje: PIS e COFINS" if sim.regime != "simples" else "Hoje: PIS e COFINS no DAS", e.moeda(t["atual"]),
             f"carga de {_pct(t['carga_atual_pct'])} da receita", "marca"),
            ("Com a reforma: CBS e IBS", e.moeda(t["reforma"]), f"carga de {_pct(t['carga_reforma_pct'])} da receita",
             "alerta" if dif > 0 else "ok"),
            ("Diferença no ano", ("+ " if dif > 0 else "") + e.moeda(dif), "a mais com a reforma" if dif > 0 else "a menos com a reforma",
             "erro" if dif > 0 else "ok"),
            ("Projeção 2027", e.moeda(res["projecao_2027"]["reforma"]),
             f"crescimento de {res['projecao_2027']['crescimento']:g}% sobre {sim.ano}".replace(".", ","), "marca"),
        ]),
        Spacer(1, 4),
        e.ficha([("Empresa", f"{sim.nome} · {e.documento(sim.cnpj)}"), ("Regime hoje", res["regime_nome"]),
                 ("Atividade", sim.atividade or "Não informada"),
                 ("Alíquotas usadas", f"CBS {_pct(a['cbs'])} + IBS {_pct(a['ibs'])} = {_pct(a['total'])} (projeção de 2027)"),
                 ("Créditos da reforma", e.moeda(t["reforma_credito"])), ("Débitos da reforma", e.moeda(t["reforma_debito"]))]),
        Spacer(1, 8),
        e.p("Mês a mês", e.TITULO),
        e.tabela(["Mês", "Receita", "Hoje", "Débito CBS/IBS", "Crédito CBS/IBS", "Com a reforma", "Crédito acumulado"],
                 [[MESES[m["mes"] - 1].capitalize(), e.moeda(m["receita"]), e.moeda(m["atual"]), e.moeda(m["reforma_debito"]),
                   e.moeda(m["reforma_credito"]), e.moeda(m["reforma"]), e.moeda(m["saldo_credor"] or None)] for m in res["meses"]],
                 [2.2, 2.6, 2.4, 2.6, 2.6, 2.6, 2.6], direita={1, 2, 3, 4, 5, 6},
                 total=["Ano", e.moeda(t["receita"]), e.moeda(t["atual"]), e.moeda(t["reforma_debito"]),
                        e.moeda(t["reforma_credito"]), e.moeda(t["reforma"]), e.moeda(t["saldo_credor_final"] or None)]),
    ]
    if res.get("simples"):
        s = res["simples"]
        corpo += [Spacer(1, 8), e.p("Simples Nacional: no DAS ou por fora", e.TITULO), e.tabela(
            ["Escolha", "CBS e IBS a pagar no ano", "Crédito que os clientes aproveitam"],
            [["Continuar com tudo no DAS", e.moeda(s["no_das"]), e.moeda(s["credito_para_clientes_no_das"])],
             ["Recolher CBS e IBS por fora (regime regular)", e.moeda(s["por_fora"]), e.moeda(s["credito_para_clientes_por_fora"])]],
            [6, 3, 3], direita={1, 2}),
            e.p(f"O DAS foi estimado com alíquota efetiva de {_pct(res['das']['aliquota_efetiva'])} (anexo {res['das']['anexo']}), "
                f"dos quais {res['das']['parte_pis_cofins']:g}% correspondem ao PIS e à COFINS.".replace(".", ",", 1), e.APOIO)]
    if res.get("pontos"):
        corpo += [Spacer(1, 8), e.p("Pontos de atenção", e.TITULO)]
        corpo += [KeepTogether([e.Selo(ROTULO.get(pt["tipo"], "Ponto"), TOM.get(pt["tipo"], "marca")), Spacer(1, 2),
                                e.p(pt["titulo"], e.FORTE), e.p(pt["texto"]), Spacer(1, 5)]) for pt in res["pontos"]]
    if res.get("comentario_ia"):
        corpo += [Spacer(1, 4), e.p("Leitura da simulação (gerada por IA, confira)", e.TITULO), e.p(res["comentario_ia"]),
                  Spacer(1, 4)]
    compras = t["compras"]
    corpo += [Spacer(1, 8), e.p("Compras por uso", e.TITULO), e.tabela(
        ["Uso", "Valor no ano", "Gera crédito hoje", "Gera crédito na reforma"],
        [[CLASSES[k], e.moeda(compras.get(k)), "Só no Lucro Real" if k in ("revenda", "insumo", "ativo") else "Não",
          "Não" if k == "uso_pessoal" else "Sim"] for k in ("revenda", "insumo", "ativo", "uso_consumo", "uso_pessoal")],
        [4, 3, 3, 3], direita={1})]
    principais = [g for g in grupos if g["classe"] != "ignorar"][:40]
    if principais:
        corpo += [Spacer(1, 8), e.p("Principais itens e como foram classificados", e.TITULO), e.tabela(
            ["Item", "Código", "Tipo", "Classificação", "Quem classificou", "Redução", "Valor"],
            [[g["descricao"], g["codigo_formatado"] or "—", "Venda" if g["papel"] == "venda" else "Compra", CLASSES[g["classe"]],
              {"cfop": "CFOP", "regra": "Regra do setor", "ia": "IA", "pessoa": "Revisado"}.get(g["classe_origem"], "—"),
              f"{g['reducao']:g}%" if g["reducao"] else "—", e.moeda(g["valor"])] for g in principais],
            [7, 2.2, 1.6, 3, 2.2, 1.6, 2.4], direita={6})]
    corpo += [Spacer(1, 10), e.p("Importante", e.TITULO), e.p(res["aviso"], e.APOIO),
              e.p(a["fonte"], e.APOIO),
              e.p("Fonte das classificações: calculadora oficial de tributos da Receita Federal (CBS e IBS) e anexos da "
                  "LC 214/2025.", e.APOIO)]
    return e.montar(corpo, titulo="Simulação da reforma tributária", quem=f"{sim.nome} · {quem}",
                    periodo=f"Movimento de {sim.ano} · projeção 2027", gerado_em=datetime.now(timezone.utc))
