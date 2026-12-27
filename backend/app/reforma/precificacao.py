"""Precificação para a reforma: por quanto vender a partir do início da CBS e do IBS para ganhar o mesmo em reais.

Portado de `contask-precificacao/src/motor/calculo.ts` (auditado em 26/12/2026). Mudanças:
- reduções do cClassTrib pela tabela oficial da Receita (`consulta/rtc.json`), e não pela cópia da Econet;
- alíquotas de 2027 de `consulta.tributaria.FIXADAS` (as mesmas do simulador e da consulta);
- no Lucro Real o custo é obrigatório (a especificação pedia; o original calculava com custo zero).
Fórmulas: docs/reforma/PRECIFICACAO.md. Aritmética decimal, meio centavo para cima.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

D = Decimal
ZERO = D(0)
UM = D(1)
CEM = D(100)


@lru_cache
def parametros() -> dict:
    return json.loads((Path(__file__).parent / "precificacao.json").read_text(encoding="utf-8"))


@lru_cache
def vigente() -> dict:
    """Alíquotas do início da cobrança, em fração."""
    from app.consulta import tributaria
    a = tributaria.aliquotas(tributaria.base(), 2027)
    return {"inicio": parametros()["inicio_cobranca_cbs_ibs"], "cbs": D(str(a["cbs"])) / CEM,
            "ibs": (D(str(a["ibs_uf"])) + D(str(a["ibs_mun"]))) / CEM, "fonte": a["fonte"]}


def classe(codigo: str) -> dict | None:
    from app.consulta import tributaria
    return tributaria.base()["cclasstrib"].get((codigo or "").strip())


def reducao(codigo: str) -> tuple[Decimal, Decimal] | None:
    """(redução da CBS, do IBS) em fração. Só CST 000, 200 e 011 com redução seguem a conta normal:
    nos demais (isenção, imunidade, suspensão, monofásico), 0% na tabela NÃO é tributação integral."""
    c = classe(codigo)
    if not c:
        return None
    cst, r = c.get("cst"), c.get("reducao") or {}
    cbs, ibs = D(str(r.get("cbs", 0))) / CEM, D(str(r.get("ibs_uf", 0))) / CEM
    if cst in ("000", "200") or (cst == "011" and cbs > 0):
        return cbs, ibs
    return None


def classes_calculaveis() -> list[dict]:
    from app.consulta import tributaria
    out = []
    for cod, c in sorted(tributaria.base()["cclasstrib"].items()):
        red = reducao(cod)
        if red is not None and not c.get("fim"):
            out.append({"codigo": cod, "descricao": c.get("descricao"), "reducao_cbs": float(red[0] * CEM)})
    return out


def irpj_csll(regime: str, tipo: str) -> Decimal:
    if regime == "real":
        return ZERO
    p = parametros()["irpj_csll_presumido"]
    ir, cs = (p["presuncao_servicos"], p["csll_servicos"]) if tipo == "servico" else (p["presuncao_comercio"], p["csll_comercio"])
    return D(str(ir)) * D(str(p["irpj"])) + D(str(cs)) * D(str(p["csll"]))


def casas(preco: Decimal) -> int:
    """Abaixo de R$ 1, dois decimais distorcem o preço (parafuso de R$ 0,04): quatro casas."""
    return 4 if ZERO < preco < UM else 2


@dataclass
class Venda:
    preco: Decimal  # unitário de hoje, com ICMS ou ISS dentro
    aliquota: Decimal  # ICMS efetivo (vICMS / vProd) ou ISS, em fração
    tipo: str  # mercadoria|servico
    sem_pis_cofins: bool  # monofásico, alíquota zero, isento (CST 04 a 09)
    cclasstrib: str


@dataclass
class Compra:
    """Por unidade de venda."""
    preco: Decimal
    frete: Decimal  # frete + seguro + outras − desconto
    ipi: Decimal
    st: Decimal  # ICMS-ST + FCP-ST
    icms: Decimal  # ICMS (mercadoria) ou ISS (serviço) destacado
    tipo: str
    simples: bool
    credito_simples: Decimal  # fração informada pelo fornecedor do Simples
    cclasstrib: str


@dataclass
class Opcoes:
    regime: str  # presumido|real
    aproveita_icms: bool
    reducao_fornecedor: Decimal  # fração


@dataclass
class Margem:
    percentual: Decimal
    sobre: str  # preco|custo
    despesas: Decimal


def nota_base(tipo: str) -> str:
    """A regra adotada para a base do ICMS (ou do ISS), dita em todo resultado: um contador confere isso primeiro.
    Fundamentação e ressalvas: docs/reforma/PRECIFICACAO.md, "Base do ICMS e do ISS"."""
    imposto = "ISS" if tipo == "servico" else "ICMS"
    return (f"O {imposto} foi calculado sem a CBS e o IBS na base: eles vêm por fora, destacados na nota, e a "
            f"LC 214/2025 tira o {imposto} da base deles (art. 12, § 2º, V), mas não diz o contrário. "
            f"Se o {'município' if tipo == 'servico' else 'estado'} passar a incluir, o preço muda.")


class Recusa(Exception):
    def __init__(self, motivo: str, mensagem: str):
        super().__init__(mensagem)
        self.motivo, self.mensagem = motivo, mensagem


def calcular(v: Venda, c: Compra | None, o: Opcoes, m: Margem | None = None, exigir_custo: bool = True) -> dict:
    """Resultado com os dois cenários (fornecedor mantém o preço; fornecedor baixa). Recusa com a mensagem para a tela.
    `exigir_custo=False` só para conferir a planilha antiga (economia zero) nos testes."""
    if o.regime not in ("presumido", "real"):
        raise Recusa("simples", "Para empresas do Simples, o cálculo é diferente. Fale com o seu contador.")
    if m is not None:
        if m.percentual < 0 or m.despesas < 0 or c is None or c.preco <= 0:
            raise Recusa("invalido", "Confira os valores digitados.")
    elif v.preco <= 0:
        raise Recusa("invalido", "Confira os valores digitados.")
    if v.aliquota < 0 or v.aliquota >= D("0.9") or (c and (c.preco < 0 or c.icms < 0)):
        raise Recusa("invalido", "Confira os valores digitados.")
    if o.regime == "real" and c is None and exigir_custo:
        raise Recusa("sem_custo", "No Lucro Real o custo é obrigatório: informe quanto você paga ao fornecedor.")
    red = reducao(v.cclasstrib)
    if red is None:
        raise Recusa("regra_especial", "Este produto tem uma regra de imposto especial. Fale com o seu contador.")

    vig = vigente()
    pc = parametros()["pis_cofins"]
    t = v.aliquota
    pis = ZERO if v.sem_pis_cofins else D(str(pc[o.regime])) * (UM - t if v.tipo == "mercadoria" else UM)
    irc = irpj_csll(o.regime, v.tipo)

    icms = c.icms if c else ZERO
    cred_icms = icms if c and o.aproveita_icms and c.tipo == "mercadoria" else ZERO
    cred_pis = (D(str(pc["real"])) * (c.preco - (icms if c.tipo == "mercadoria" else ZERO))
                if c and o.regime == "real" and not v.sem_pis_cofins else ZERO)
    custo_hoje = (c.preco + c.frete + c.ipi + c.st - cred_icms - cred_pis) if c else ZERO

    def pela_margem(custo: Decimal, tributos: Decimal) -> Decimal | None:
        sobra = UM - tributos - m.despesas - (m.percentual if m.sobre == "preco" else ZERO)
        if sobra < D("0.01"):  # abaixo de 1% o preço dispara: é erro de digitação
            return None
        return custo * (UM + m.percentual if m.sobre == "custo" else UM) / sobra

    bruto = pela_margem(custo_hoje, t + pis + irc) if m else v.preco
    if bruto is None:
        raise Recusa("invalido", "A margem e as despesas, somadas aos impostos, passam do preço inteiro. Diminua um dos percentuais.")
    q = D(1).scaleb(-casas(bruto))

    def r(x: Decimal) -> Decimal:
        return x.quantize(q, ROUND_HALF_UP)

    P = r(bruto) if m else bruto
    if custo_hoje > P:
        raise Recusa("custo_maior", "O custo está maior que o preço de venda. Confira se os dois valores são da mesma unidade.")

    red_c = (reducao(c.cclasstrib) if c else None) or (ZERO, ZERO)
    aliq_compra = vig["cbs"] * (UM - red_c[0]) + vig["ibs"] * (UM - red_c[1])
    # Preço só com o PIS e a Cofins saindo (custo de hoje, sem crédito novo): separa as duas causas da variação,
    # para a tela não dizer que o crédito baixou o preço quando quem baixou foi o PIS e a Cofins.
    so_pis = pela_margem(custo_hoje, t + irc) if m else (P * (UM - t - pis - irc) / (UM - t - irc))
    so_pis = r(so_pis) if so_pis is not None else P

    def cenario(fator: Decimal) -> dict:
        preco27 = (c.preco if c else ZERO) * fator
        base_compra = preco27 - icms * fator
        # Simples dentro do DAS não cobra CBS e IBS por fora: o preço dele não sobe.
        imposto = ZERO if (c is None or c.simples) else base_compra * aliq_compra
        credito = base_compra * c.credito_simples if (c and c.simples) else imposto
        custo = (preco27 + c.frete + c.st + imposto - cred_icms * fator - credito) if c else ZERO
        economia = r(custo_hoje - custo)
        if m:
            ps_bruto = pela_margem(r(custo), t + irc)
            if ps_bruto is None:
                raise Recusa("invalido", "A margem e as despesas, somadas aos impostos, passam do preço inteiro.")
            ps = r(ps_bruto)
        else:
            ps = r((P * (UM - t - pis - irc) - economia) / (UM - t - irc))
        base = ps * (UM - t)
        cbs = r(base * vig["cbs"] * (UM - red[0]))
        ibs = r(base * vig["ibs"] * (UM - red[1]))
        nota = ps + cbs + ibs
        return {"preco_compra": r(preco27), "imposto_compra": r(imposto), "credito_compra": r(credito),
                "credito_icms": r(cred_icms * fator), "custo_2027": r(custo), "economia": economia, "ps": ps,
                "base": r(base), "cbs": cbs, "ibs": ibs, "nota": nota,
                "variacao_final": (nota / P - UM) if P else ZERO,
                # variacao_credito é a variação inteira do preço sem os tributos (nome antigo, guardado nos cálculos
                # salvos); ela é a soma da saída do PIS e da Cofins com o efeito da compra
                "variacao_credito": (ps / P - UM) if P else ZERO,
                "variacao_pis_cofins": (so_pis / P - UM) if P else ZERO,
                "variacao_compra": ((ps - so_pis) / P) if P else ZERO}

    mantem = cenario(UM)
    baixa = cenario(UM - o.reducao_fornecedor) if (c and c.preco > 0 and not c.simples and o.reducao_fornecedor > 0) else None
    if mantem["ps"] <= 0 or (baixa and baixa["ps"] <= 0):
        raise Recusa("invalido", "Com esses valores o preço ficaria zerado. Confira os números ou fale com o seu contador.")
    if baixa and baixa["nota"] == mantem["nota"]:
        baixa = None
    return {
        "parametros": {"versao": parametros()["versao"], "inicio": vig["inicio"], "cbs": vig["cbs"], "ibs": vig["ibs"]},
        "preco_hoje": P, "pis": pis, "irc": irc, "reducao_cbs": red[0], "reducao_ibs": red[1],
        "custo_hoje": r(custo_hoje), "credito_pis_compra": r(cred_pis), "credito_icms_hoje": r(cred_icms),
        "mantem": mantem, "baixa": baixa, "nota_base": nota_base(v.tipo),
    }


@dataclass
class Simples:
    das: Decimal  # alíquota efetiva do DAS de hoje, em fração (DAS do mês ÷ faturamento)
    anexo: str  # I a V (LC 123/2006)
    reducao_fornecedor: Decimal  # fração, como em Opcoes


def parte_cbs_no_das(anexo: str) -> Decimal:
    """Parte do DAS que era PIS e Cofins e vira CBS em 2027 (média das faixas 2 a 5 do anexo, como no simulador)."""
    from app.reforma.simulador import PARTE_PIS_COFINS_DAS
    return D(str(PARTE_PIS_COFINS_DAS[anexo])) / CEM


def calcular_simples(v: Venda, c: Compra | None, s: Simples) -> dict:
    """Empresa do Simples: compara o tradicional (CBS e IBS dentro do DAS) com o híbrido (por fora, LC 214, art. 41).

    Tradicional: o DAS continua igual (a CBS ocupa o lugar do PIS e da Cofins), o preço não muda e o cliente só
    aproveita como crédito a parte da CBS paga no DAS. Híbrido: o DAS perde a parte da CBS, a CBS e o IBS vêm
    destacados na nota e a empresa toma crédito da CBS e do IBS das compras; o preço sem os tributos é o que deixa o
    mesmo lucro em reais: ps = (P·(1 − a) − economia) ÷ (1 − a·(1 − parte)).
    """
    if s.anexo not in ("I", "II", "III", "IV", "V"):
        raise Recusa("invalido", "Escolha o anexo do Simples Nacional.")
    if v.preco <= 0 or not (ZERO < s.das < D("0.4")) or (c and (c.preco < 0 or c.icms < 0)):
        raise Recusa("invalido", "Confira os valores digitados.")
    red = reducao(v.cclasstrib)
    if red is None:
        raise Recusa("regra_especial", "Este produto tem uma regra de imposto especial. Fale com o seu contador.")
    vig = vigente()
    P, a = v.preco, s.das
    parte = ZERO if v.sem_pis_cofins else parte_cbs_no_das(s.anexo)
    q = D(1).scaleb(-casas(P))

    def r(x: Decimal) -> Decimal:
        return x.quantize(q, ROUND_HALF_UP)

    # No Simples não há crédito de ICMS nem de PIS e Cofins: a compra inteira é custo
    custo_hoje = (c.preco + c.frete + c.ipi + c.st) if c else ZERO
    if custo_hoje > P:
        raise Recusa("custo_maior", "O custo está maior que o preço de venda. Confira se os dois valores são da mesma unidade.")
    red_c = (reducao(c.cclasstrib) if c else None) or (ZERO, ZERO)
    aliq_compra = vig["cbs"] * (UM - red_c[0]) + vig["ibs"] * (UM - red_c[1])
    a_2027 = a * (UM - parte)

    def hibrido(fator: Decimal) -> dict:
        preco27 = (c.preco if c else ZERO) * fator
        base_compra = preco27 - (c.icms if c else ZERO) * fator
        imposto = ZERO if (c is None or c.simples) else base_compra * aliq_compra
        # no híbrido a empresa toma o crédito do que o fornecedor destacou (do Simples, o que ele informa)
        credito = base_compra * c.credito_simples if (c and c.simples) else imposto
        custo = (preco27 + c.frete + c.st + imposto - credito) if c else ZERO
        economia = r(custo_hoje - custo)
        ps = r((P * (UM - a) - economia) / (UM - a_2027))
        cbs = r(ps * vig["cbs"] * (UM - red[0]))
        ibs = r(ps * vig["ibs"] * (UM - red[1]))
        nota = ps + cbs + ibs
        return {"preco_compra": r(preco27), "imposto_compra": r(imposto), "credito_compra": r(credito),
                "custo_2027": r(custo), "economia": economia, "ps": ps, "das": r(ps * a_2027), "cbs": cbs, "ibs": ibs,
                "nota": nota, "credito_cliente": cbs + ibs, "variacao_final": nota / P - UM}

    mantem = hibrido(UM)
    baixa = hibrido(UM - s.reducao_fornecedor) if (c and c.preco > 0 and not c.simples and s.reducao_fornecedor > 0) else None
    if mantem["ps"] <= 0 or (baixa and baixa["ps"] <= 0):
        raise Recusa("invalido", "Com esses valores o preço ficaria zerado. Confira os números ou fale com o seu contador.")
    if baixa and baixa["nota"] == mantem["nota"]:
        baixa = None
    return {
        "parametros": {"versao": parametros()["versao"], "inicio": vig["inicio"], "cbs": vig["cbs"], "ibs": vig["ibs"]},
        "regime": "simples", "preco_hoje": P, "das": a, "anexo": s.anexo, "parte_cbs_das": parte, "das_hibrido": a_2027,
        "reducao_cbs": red[0], "reducao_ibs": red[1], "custo_hoje": r(custo_hoje),
        "tradicional": {"nota": P, "das": r(P * a), "credito_cliente": r(P * a * parte)},
        "hibrido": {"mantem": mantem, "baixa": baixa},
    }


def serializar(v):
    """Decimal → float em toda a estrutura (para JSON e para guardar o cálculo como foi feito)."""
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dict):
        return {k: serializar(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [serializar(x) for x in v]
    if hasattr(v, "__dataclass_fields__"):
        return serializar(asdict(v))
    return v
