"""Consulta tributária da reforma (IBS/CBS) para serviços.

A partir do texto do serviço, do item da LC 116 (ou do código de tributação nacional) ou da NBS, devolve
as combinações possíveis da tabela de correlação da NFS-e (Anexo VIII), na versão embarcada na calculadora
oficial da Receita (`rtc.json`, gerado por `gerar_rtc.py`): item da LC 116, NBS, indicador da operação
(cIndOp), cClassTrib, CST do IBS/CBS e as alíquotas de hoje e do ano que vem, já com a redução da
classificação.

Alíquotas:
- 2026: as de referência da calculadora (CBS 0,9%, IBS estadual 0,1%, IBS municipal 0%), ano de teste.
- 2027: CBS 10,4% (referência de 10,5% da Resolução do Senado 61/2026, menos 0,1 ponto, LC 214/2025, art. 347) e
  IBS 0,05% estadual + 0,05% municipal (art. 344). Já é a alíquota definida, não uma projeção.
- 2028: repete 2027 como projeção, até o Senado fixar a referência daquele ano.

Cada classificação leva as condições de uso (`condicoes.py`): prazo, requisitos e consequências.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path

from app.consulta import condicoes

ARQUIVO = Path(__file__).with_name("rtc.json")
MAX_ITENS = 8

# Anos que a calculadora da Receita ainda não traz
FIXADAS = {
    2027: {"cbs": 10.4, "ibs_uf": 0.05, "ibs_mun": 0.05, "projecao": False,
           "fonte": "CBS de 10,4%: referência de 10,5% fixada pela Resolução do Senado nº 61/2026, menos 0,1 ponto "
                    "(LC 214/2025, art. 347). IBS de 0,05% estadual e 0,05% municipal (art. 344)."},
    2028: {"cbs": 10.4, "ibs_uf": 0.05, "ibs_mun": 0.05, "projecao": True,
           "fonte": "Projeção com a CBS de 2027 (10,4%): o Senado ainda vai fixar a referência de 2028. "
                    "IBS de 0,05% estadual e 0,05% municipal (LC 214/2025, art. 344)."},
}
NOTA_2026 = ("2026 é o ano de teste: CBS de 0,9% e IBS de 0,1% destacados na nota, compensáveis com PIS/COFINS e "
             "dispensados de recolhimento para quem cumpre as obrigações acessórias (LC 214/2025).")
CSTS_SEM_TRIBUTO = {"400", "410", "510", "550", "620", "800", "810", "820", "830"}


@lru_cache(maxsize=1)
def base() -> dict:
    d = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    from app.emissor import tabelas
    ctrib: dict[str, list[dict]] = {}
    for s in tabelas._dados()["servicos"]:
        ctrib.setdefault(_item(s["item"]), []).append({"codigo": s["codigo"], "descricao": s["descricao"]})
    d["ctribnac"] = ctrib
    por_item: dict[str, list[list]] = {}
    for linha in d["correlacao"]:
        por_item.setdefault(linha[0], []).append(linha)
    d["por_item"] = por_item
    d["indice"] = _indice(d)
    return d


def _norm(v: str) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]", " ", s)


_VAZIAS = {"de", "da", "do", "das", "dos", "e", "em", "para", "por", "com", "a", "o", "as", "os", "ou", "no", "na",
           "nos", "nas", "servico", "servicos", "inclusive", "congeneres", "outros", "demais", "qualquer", "natureza"}


def _tokens(v: str) -> list[str]:
    return [t for t in _norm(v).split() if len(t) > 2 and t not in _VAZIAS]


# Como as pessoas descrevem o serviço x palavras das tabelas (LC 116 e NBS)
SINONIMOS = {
    "advogado": ["advocacia"], "advogados": ["advocacia"], "juridico": ["advocacia"],
    "medico": ["medicina"], "medicos": ["medicina"], "consulta": ["medicina", "consultoria"],
    "contador": ["contabilidade"], "contadores": ["contabilidade"], "contabil": ["contabilidade"],
    "contabeis": ["contabilidade"], "escrituracao": ["contabilidade"],
    "dentista": ["odontologia"], "dentistas": ["odontologia"], "psicologo": ["psicologia"],
    "nutricionista": ["nutricao"], "fisioterapeuta": ["fisioterapia"], "veterinario": ["veterinaria"],
    "engenheiro": ["engenharia"], "arquiteto": ["arquitetura"], "professor": ["ensino"], "aula": ["ensino"],
    "aulas": ["ensino"], "curso": ["ensino", "treinamento"], "cursos": ["ensino", "treinamento"],
    "software": ["programas", "sistemas", "informatica"], "sistema": ["sistemas"], "site": ["paginas"],
    "aluguel": ["locacao"], "alugueis": ["locacao"], "imovel": ["imoveis"], "frete": ["transporte"],
    "fretes": ["transporte"], "mudanca": ["transporte"], "motorista": ["transporte"], "taxi": ["transporte"],
    "obra": ["construcao", "obras"], "reforma": ["reparacao", "construcao"], "pedreiro": ["construcao"],
    "faxina": ["limpeza"], "diarista": ["limpeza"], "seguranca": ["vigilancia", "seguranca"],
    "marketing": ["propaganda", "publicidade"], "publicidade": ["propaganda", "publicidade"],
    "cabeleireiro": ["barbearia", "cabeleireiros"], "salao": ["cabeleireiros"], "estetica": ["estetica"],
    "hotel": ["hospedagem"], "pousada": ["hospedagem"], "festa": ["festas", "eventos"], "evento": ["eventos"],
    "manutencao": ["manutencao", "conservacao"], "conserto": ["reparacao", "conserto"], "mecanico": ["conserto", "manutencao"],
    "fotografia": ["fotografia"], "foto": ["fotografia"], "traducao": ["traducao"], "despachante": ["despachantes"],
    "consultor": ["consultoria"], "auditor": ["auditoria"], "corretor": ["corretagem"], "corretagem": ["corretagem"],
    "honorarios": ["contabilidade", "advocacia"], "honorario": ["contabilidade", "advocacia"],
    "desenvolvimento": ["programas", "sistemas"], "programador": ["programacao"], "ti": ["informatica"],
    "representante": ["representacao"], "representacao": ["representacao"], "academia": ["condicionamento"],
}


def _raiz(t: str) -> str:
    """Raiz simples para casar singular/plural e gênero (contabil, contabilidade -> contab)."""
    return t[:6] if len(t) > 6 else t


def _indice(d: dict) -> dict[str, dict[str, float]]:
    """Para cada item da LC 116, as raízes das palavras da descrição (peso 3), da tabela de códigos de
    tributação nacional (2) e das NBS ligadas a ele (1)."""
    idx: dict[str, dict[str, float]] = {}

    def somar(item: str, texto: str, peso: float) -> None:
        if "." not in item:  # grupos (ex.: 17) não entram: só itens e subitens
            return
        alvo = idx.setdefault(item, {})
        for t in _tokens(texto):
            r = _raiz(t)
            alvo[r] = max(alvo.get(r, 0), peso)

    for item, desc in d["lc116"].items():
        if "." in item:
            somar(item, desc, 3)
    for item, lista in d["ctribnac"].items():
        for s in lista:
            somar(item, s["descricao"], 2)
    for item, linhas in d["por_item"].items():
        for nbs in {l[1] for l in linhas}:
            somar(item, d["nbs"].get(nbs, ""), 1)
    return idx


def _item(v: str) -> str:
    """01.01 / 1.01 / 0101 -> 1.01 (formato da calculadora)."""
    m = re.fullmatch(r"0?(\d{1,2})\.?(\d{2})", str(v).strip())
    return f"{int(m.group(1))}.{m.group(2)}" if m else str(v).strip()


def _item_fmt(item: str) -> str:
    g, *resto = item.split(".")
    return ".".join([f"{int(g):02d}", *resto])


def _nbs_fmt(n: str) -> str:
    return f"{n[0]}.{n[1:5]}.{n[5:7]}.{n[7:9]}" if len(n) == 9 else n


def _vigente(ini: str | None, fim: str | None, dia: date) -> bool:
    d = dia.isoformat()
    return (not ini or ini <= d) and (not fim or fim >= d)


def interpretar(q: str) -> tuple[str, str]:
    """('nbs' | 'ctribnac' | 'item' | 'texto', valor normalizado)."""
    q = (q or "").strip()
    dig = re.sub(r"\D", "", q)
    so_codigo = bool(re.fullmatch(r"[\d.\-/ ]+", q))
    if so_codigo and len(dig) == 9:
        return "nbs", dig
    if so_codigo and len(dig) == 6:
        return "ctribnac", dig
    if so_codigo and re.fullmatch(r"\d{2}\.\d{2}\.\d{2}", q.replace(" ", "")):
        return "ctribnac", dig
    if so_codigo and re.fullmatch(r"\d{1,2}\.\d{2}", q.replace(" ", "")):
        return "item", _item(q.replace(" ", ""))
    if so_codigo and len(dig) in (3, 4):
        return "item", _item(dig.zfill(4))
    return "texto", q


def _buscar_itens(d: dict, q: str) -> list[str]:
    tipo, v = interpretar(q)
    if tipo == "nbs":
        return sorted({l[0] for l in d["correlacao"] if l[1] == v}, key=_ordem)
    if tipo == "ctribnac":
        sub = f"{v[:2]}.{v[2:4]}.{v[4:]}"  # 99.03.01 (operações sem ISS) é item próprio na tabela
        if sub in d["lc116"]:
            return [sub]
        return [_item(f"{v[:2]}.{v[2:4]}")] if _item(f"{v[:2]}.{v[2:4]}") in d["lc116"] else []
    if tipo == "item":
        return [v] if v in d["lc116"] else []
    termos = [[_raiz(a) for a in [t, *SINONIMOS.get(t, [])]] for t in _tokens(v)]
    if not termos:
        return []
    pontos = []
    for item, pesos in d["indice"].items():
        # cada palavra precisa aparecer (ela ou um sinônimo); a digitada pela metade vale como começo da palavra
        acertos = [max((p for r, p in pesos.items() for a in alias if r == a or (len(a) >= 4 and r.startswith(a))),
                       default=0) for alias in termos]
        n = sum(1 for a in acertos if a)
        if n:
            pontos.append((n, sum(acertos), item))
    if not pontos:
        return []
    # os que têm todas as palavras; se nenhum tiver, os que têm mais palavras
    melhor = max(p[0] for p in pontos)
    pontos = sorted((p for p in pontos if p[0] == melhor), key=lambda x: (-x[1], _ordem(x[2])))
    return [i for _, _, i in pontos[:MAX_ITENS]]


MAX_SUGESTOES = 8


def sugerir(q: str) -> list[dict]:
    """Sugestões enquanto a pessoa digita: itens da LC 116 pelo começo do código ou pelas palavras do serviço
    (a última palavra pode estar pela metade). Rápido: só o índice em memória."""
    d = base()
    q = (q or "").strip()
    if len(q) < 2:
        return []
    saida: list[dict] = []

    def add(item: str, extra: str | None = None) -> None:
        if len(saida) < MAX_SUGESTOES and all(x["item"] != _item_fmt(item) for x in saida):
            saida.append({"item": _item_fmt(item), "descricao": d["lc116"].get(item), "detalhe": extra})

    if re.fullmatch(r"[\d.\- ]+", q):
        dig = re.sub(r"\D", "", q)
        tipo, v = interpretar(q)
        if tipo != "texto":
            for i in _buscar_itens(d, q):
                add(i, {"nbs": f"NBS {_nbs_fmt(v)}", "ctribnac": f"Código nacional {v[:2]}.{v[2:4]}.{v[4:]}"}.get(tipo))
        # começo do item (17 -> 17.01, 17.02...; 1.13 -> NBS 1.13...)
        alvo = q.replace(" ", "")
        for i in sorted((i for i in d["lc116"] if "." in i), key=_ordem):
            if _item_fmt(i).startswith(alvo) or i.startswith(alvo):
                add(i)
        if len(dig) >= 4 and len(saida) < MAX_SUGESTOES:
            for nbs in sorted(n for n in {l[1] for l in d["correlacao"]} if n.startswith(dig)):
                for i in sorted({l[0] for l in d["por_item"].get("", [])} | {l[0] for l in d["correlacao"] if l[1] == nbs}, key=_ordem):
                    add(i, f"NBS {_nbs_fmt(nbs)} · {(d['nbs'].get(nbs) or '')[:60]}")
        return saida

    toks = _tokens(q)
    if not toks:
        return []
    # Cada palavra pode estar abreviada (honor cont): vale o começo dela e os sinônimos das palavras que
    # começam com ela (advog -> advogado -> advocacia). Começo de palavra pesa menos que a palavra inteira.
    termos = []
    for t in toks:
        exatos = {_raiz(x) for x in [t, *SINONIMOS.get(t, [])]}
        for chave, sins in SINONIMOS.items():
            if chave.startswith(t) and chave != t:
                exatos |= {_raiz(x) for x in [chave, *sins]}
        termos.append((exatos, _raiz(t)))
    pontos = []
    for item, pesos in d["indice"].items():
        acertos = []
        for exatos, prefixo in termos:
            melhor = 0.0
            for r, p in pesos.items():
                if r in exatos or any(len(a) >= 4 and r.startswith(a) for a in exatos):
                    melhor = max(melhor, p)
                elif len(prefixo) >= 3 and r.startswith(prefixo):
                    melhor = max(melhor, p * 0.5)
            acertos.append(melhor)
        n = sum(1 for x in acertos if x)
        if n:
            pontos.append((n, sum(acertos), item))
    if pontos:
        melhor = max(p[0] for p in pontos)  # todas as palavras; senão, as que têm mais
        for _, _, item in sorted((p for p in pontos if p[0] == melhor), key=lambda x: (-x[1], _ordem(x[2]))):
            add(item)
    return saida


def _ordem(item: str) -> tuple[int, ...]:
    return tuple(int(p) for p in item.split(".") if p.isdigit())


def aliquotas(d: dict, ano: int) -> dict:
    if ano in FIXADAS:
        p = FIXADAS[ano]
        return {"ano": ano, "cbs": p["cbs"], "ibs_uf": p["ibs_uf"], "ibs_mun": p["ibs_mun"], "projecao": p["projecao"],
                "fonte": p["fonte"]}
    ref = date(ano, 6, 30)
    a = {x["tributo"]: x["valor"] for x in d["aliquotas"] if _vigente(x["ini"], x["fim"], ref)}
    return {"ano": ano, "cbs": a.get("cbs", 0.0), "ibs_uf": a.get("ibs_uf", 0.0), "ibs_mun": a.get("ibs_mun", 0.0),
            "projecao": False, "fonte": NOTA_2026 if ano == 2026 else "Alíquotas de referência da calculadora da Receita."}


# Classificações de alíquota fixa cujo total está na lei, para os anos sem alíquota na calculadora
TOTAL_FIXO_LEI = {
    "221001": (3.65, "LC 214/2025, art. 487, § 2º: 3,65% da receita bruta recebida (IBS e CBS somados), só para contrato antigo"),
    "221002": (2.08, "LC 214/2025, art. 485, I: 2,08% da receita mensal recebida (IBS e CBS somados)"),
    "221003": (0.53, "LC 214/2025, art. 485, II: 0,53% da receita mensal recebida (IBS e CBS somados)"),
    "221004": (3.65, "LC 214/2025, art. 486, § 1º: 3,65% da receita bruta recebida (IBS e CBS somados)"),
    "010002": (10.85, "LC 214/2025, art. 233: 10,85% em 2027 e 2028 (IBS e CBS somados), menos 2 pontos quando há ISS"),
}


def _efetivas(c: dict, aliq: dict, cod: str = "") -> dict | None:
    """Alíquotas da classificação no ano.

    - Alíquota própria da classificação na calculadora (ex.: 221001): usa ela.
    - Alíquota fixa ou uniforme do setor sem valor na calculadora para o ano: o total da lei, quando houver;
      senão, nada (não usa a de referência, que não vale para elas).
    - Senão: a de referência menos o percentual de redução, vezes a redução da base de cálculo (ex.: 222001).
    """
    if c["cst"] in CSTS_SEM_TRIBUTO or c["tipo_aliquota"] == "Sem alíquota":
        return None
    ref = date(aliq["ano"], 6, 30)
    fixas = {x["tributo"]: x["valor"] for x in c.get("fixas") or [] if _vigente(x["ini"], x["fim"], ref)}
    if fixas:
        ef = {k: round(fixas.get(k, 0.0), 4) for k in ("cbs", "ibs_uf", "ibs_mun")}
        regra = "Alíquota fixa da classificação (calculadora da Receita)."
    elif c["tipo_aliquota"] in ("Fixa", "Uniforme setorial"):
        if cod not in TOTAL_FIXO_LEI or (cod == "010002" and aliq["ano"] not in (2027, 2028)):
            tipo = "fixa" if c["tipo_aliquota"] == "Fixa" else "uniforme do setor"
            return {"cbs": None, "ibs_uf": None, "ibs_mun": None, "ibs": None, "total": None,
                    "regra": f"Alíquota {tipo} definida em lei específica, ainda sem valor na calculadora para este ano."}
        total, fonte = TOTAL_FIXO_LEI[cod]
        return {"cbs": None, "ibs_uf": None, "ibs_mun": None, "ibs": None, "total": total,
                "regra": f"{fonte}. A divisão entre CBS e IBS deste ano ainda não está na calculadora."}
    else:
        r = c.get("reducao") or {}
        fator = (c.get("tratamento") or {}).get("fator_base") or 1
        ef = {k: round(aliq[k] * (1 - (r.get(k) or 0) / 100) * fator, 4) for k in ("cbs", "ibs_uf", "ibs_mun")}
        regra = f"Base de cálculo reduzida a {fator * 100:g}% do valor." if fator != 1 else None
    ef["ibs"] = round(ef["ibs_uf"] + ef["ibs_mun"], 4)
    ef["total"] = round(ef["cbs"] + ef["ibs"], 4)
    ef["regra"] = regra
    return ef


def _classificacao(d: dict, cod: str, anos: list[dict]) -> dict | None:
    c = d["cclasstrib"].get(cod)
    if c is None:
        return None
    return {"codigo": cod, "descricao": c["descricao"], "cst": c["cst"], "cst_descricao": c["cst_descricao"],
            "tipo_aliquota": c["tipo_aliquota"], "reducao": c.get("reducao") or {},
            "credito_adquirente": c["credito_adquirente"], "vigencia_inicio": c["ini"],
            "fundamento": c["fundamentos"][0] if c["fundamentos"] else None,
            "condicoes": condicoes.de(cod, c),
            "aliquotas": [{"ano": a["ano"], "projecao": a["projecao"], "efetivas": _efetivas(c, a, cod)} for a in anos]}


def _com_regra_geral(d: dict, anos: list[dict], classes: list[dict]) -> list[dict]:
    """Ordena (o que vale para a maioria primeiro). Se todas dependem de requisito, entra a tributação integral, que é
    o que vale para quem não cumpre: só o benefício na tela faria parecer que ele é automático."""
    if classes and all(c["condicoes"] and c["condicoes"]["nivel"] != "regra" for c in classes):
        integral = _classificacao(d, "000001", anos)
        classes = [*classes, {**integral, "alternativa": True}]
    return sorted(classes, key=condicoes.ordem)


def _cindop(d: dict, cod: str, dia: date) -> dict:
    regs = d["cindop"].get(cod) or []
    r = next((x for x in regs if _vigente(x["ini"], x["fim"], dia)), regs[-1] if regs else {})
    return {"codigo": cod, "tipo": r.get("tipo"), "local": r.get("local")}


def consultar(q: str, dia: date | None = None, ano_seguinte: int | None = None) -> dict:
    d = base()
    dia = dia or date.today()
    anos = [aliquotas(d, dia.year), aliquotas(d, ano_seguinte or dia.year + 1)]
    tipo, valor = interpretar(q)
    itens = _buscar_itens(d, q)
    resultado = []
    for item in itens:
        linhas = [l for l in d["por_item"].get(item, []) if _vigente(l[4], l[5], dia)]
        if tipo == "nbs":
            linhas = [l for l in linhas if l[1] == valor]
        por_nbs: dict[str, dict] = {}
        for _, nbs, ind, cls, _ini, _fim, onerosa, exterior in linhas:
            n = por_nbs.setdefault(nbs, {"codigo": nbs, "codigo_formatado": _nbs_fmt(nbs), "descricao": d["nbs"].get(nbs),
                                         "opcoes": []})
            op = {"cindop": _cindop(d, ind, dia), "cclasstrib": cls, "onerosa": bool(onerosa),
                  "adquirente_exterior": bool(exterior)}
            if op not in n["opcoes"]:
                n["opcoes"].append(op)
        classes = sorted({op["cclasstrib"] for n in por_nbs.values() for op in n["opcoes"]})
        for n in por_nbs.values():
            proprias = {o["cclasstrib"] for o in n["opcoes"]}
            n["outras_classificacoes"] = sorted({c for c in d["nbs_aplicaveis"].get(n["codigo"], []) if c not in proprias})
            for c in n["outras_classificacoes"]:
                if c not in classes:
                    classes.append(c)
        resultado.append({
            "item": _item_fmt(item), "descricao": d["lc116"].get(item),
            "grupo": d["lc116"].get(item.split(".")[0]),
            "ctribnac": [{**s, "codigo_formatado": f"{s['codigo'][:2]}.{s['codigo'][2:4]}.{s['codigo'][4:]}"}
                         for s in (d["ctribnac"].get(item) or ([{"codigo": item.replace(".", ""), "descricao": d["lc116"][item]}]
                                                               if item.count(".") == 2 else []))],
            "nbs": sorted(por_nbs.values(), key=lambda n: n["codigo"]),
            "classificacoes": _com_regra_geral(d, anos, [x for x in (_classificacao(d, c, anos) for c in classes) if x]),
        })
    return {"consulta": q, "interpretado_como": tipo, "data": dia.isoformat(), "anos": anos, "itens": resultado,
            "fonte": d["fonte"]}
