"""Consulta tributária de produtos (IBS/CBS) pelo NCM ou pela descrição.

Base: a calculadora oficial da Receita (`rtc_produtos.json`, gerado por `consulta/gerar_rtc.py`):
- NCM: a tabela completa com descrição; a do item é lida junto com a dos níveis de cima (capítulo, posição...),
  porque muitas folhas se chamam só "Outros".
- NCM_APLICAVEL: os NCMs (por prefixo) de cada anexo da LC 214/2025 e o cClassTrib, com as exceções.
- Imposto Seletivo por NCM (a partir de 2027).

Um NCM pode estar em mais de uma classificação (ex.: cesta básica com alíquota zero e redução de 60%) e quase
sempre depende de uma condição escrita no anexo. Por isso a consulta mostra todas e a tributação integral
(000001) como alternativa: quem decide se o produto cumpre a condição é quem emite a nota.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path

from app.consulta import condicoes, tributaria

ARQUIVO = Path(__file__).resolve().parent.parent / "consulta" / "rtc_produtos.json"
INTEGRAL = "000001"
MAX_RESULTADOS = 12

_VAZIAS = {"de", "da", "do", "das", "dos", "e", "em", "para", "por", "com", "a", "o", "as", "os", "ou", "no", "na",
           "nos", "nas", "outros", "outras", "mesmo", "mesmos", "exceto", "tipo", "tipos", "produto", "produtos"}
# Nome do dia a dia x palavra da NCM
SINONIMOS = {
    "bolo": ["bolos", "pastelaria", "padaria"], "bolos": ["pastelaria", "padaria"], "pao": ["paes", "padaria"],
    "paes": ["padaria"], "biscoito": ["bolachas", "biscoitos"], "bolacha": ["bolachas"], "refrigerante": ["bebidas", "aguas"],
    "cerveja": ["cervejas", "malte"], "vinho": ["vinhos", "uvas"], "cachaca": ["aguardentes", "cana"],
    "celular": ["telefones", "redes", "celulares"], "notebook": ["portateis", "processamento", "dados"],
    "computador": ["processamento", "dados"], "remedio": ["medicamentos"], "remedios": ["medicamentos"],
    "carro": ["automoveis", "veiculos"], "moto": ["motocicletas"], "gasolina": ["gasolinas", "petroleo"],
    "diesel": ["gasoleo"], "racao": ["preparacoes", "alimentacao", "animais"], "fralda": ["fraldas"],
    "absorvente": ["absorventes", "higienicos"], "sabao": ["saboes"], "pasta": ["dentifricios"],
    "queijo": ["queijos"], "carne": ["carnes"], "frango": ["galos", "galinhas"], "peixe": ["peixes"],
    "ovo": ["ovos"], "arroz": ["arroz"], "feijao": ["feijoes"], "cafe": ["cafe"], "acucar": ["acucares"],
    "leite": ["leite"], "manteiga": ["manteiga"], "farinha": ["farinhas"], "macarrao": ["massas"],
    "oleo": ["oleos"], "fruta": ["frutas"], "frutas": ["frutas"], "verdura": ["produtos", "horticolas"],
    "legume": ["horticolas"], "cigarro": ["cigarros", "tabaco"], "roupa": ["vestuario"], "camiseta": ["camisetas"],
    "sapato": ["calcados"], "tenis": ["calcados"], "livro": ["livros"], "caderno": ["cadernos"],
    "agua": ["aguas"], "sorvete": ["sorvetes"], "chocolate": ["chocolate", "cacau"], "doce": ["confeitaria"],
    "salgado": ["preparacoes", "alimenticias"],
}


# Onde procurar primeiro (começo do NCM) quando a pessoa usa o nome do dia a dia
DICAS_NCM = {
    "refrigerante": ["2202"], "refrigerantes": ["2202"], "suco": ["2009", "2202"], "cerveja": ["2203"],
    "vinho": ["2204"], "cachaca": ["2208"], "whisky": ["2208"], "vodka": ["2208"], "bolo": ["1905"], "bolos": ["1905"],
    "pao": ["1905", "1901"], "paes": ["1905"], "biscoito": ["1905"], "bolacha": ["1905"], "torrada": ["1905"],
    "celular": ["8517"], "notebook": ["8471"], "computador": ["8471"], "impressora": ["8443"], "remedio": ["3004"],
    "remedios": ["3004"], "medicamento": ["3004"], "carro": ["8703"], "moto": ["8711"], "gasolina": ["2710"],
    "diesel": ["2710"], "racao": ["2309"], "fralda": ["9619"], "absorvente": ["9619"], "cigarro": ["2402"],
    "sorvete": ["2105"], "chocolate": ["1806"], "queijo": ["0406"], "leite": ["0401", "0402"], "cafe": ["0901"],
    "acucar": ["1701"], "feijao": ["0713"], "macarrao": ["1902"], "agua": ["2201"], "livro": ["4901"],
    "sapato": ["6403", "6402"], "tenis": ["6404"], "camiseta": ["6109"], "ovo": ["0407"], "ovos": ["0407"],
    "frango": ["0207"], "carne": ["0201", "0202"], "peixe": ["0302", "0303"], "manteiga": ["0405"],
    "farinha": ["1101", "1106"], "oleo": ["1507", "1512"], "arroz": ["1006"], "sabao": ["3401"], "sabonete": ["3401"],
    "shampoo": ["3305"], "perfume": ["3303"], "pasta": ["3306"], "salgado": ["1905", "2106"], "doce": ["1704", "2007"],
    "pizza": ["1905", "2106"], "frances": ["19059090"], "francesinho": ["19059090"], "cimento": ["2523"], "tijolo": ["6904"], "tinta": ["3208", "3209"], "pneu": ["4011"],
}


@lru_cache(maxsize=1)
def base() -> dict:
    d = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    ncm: dict[str, str] = d["ncm"]
    folhas = sorted(cd for cd in ncm if len(cd) == 8)
    d["folhas"] = folhas
    # índice: raízes das palavras do item (peso 3) e dos níveis de cima (peso 1)
    idx: dict[str, dict[str, float]] = {}
    for cd in folhas:
        alvo: dict[str, float] = {}
        for nivel in _niveis(cd):
            peso = 3.0 if nivel == cd else (2.0 if len(nivel) >= 6 else 1.0)
            for t in _tokens(ncm.get(nivel, "")):
                r = _raiz(t)
                alvo[r] = max(alvo.get(r, 0.0), peso)
        idx[cd] = alvo
    d["indice"] = idx
    return d


def _norm(v: str) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]", " ", s)


def _tokens(v: str) -> list[str]:
    return [t for t in _norm(v).split() if len(t) > 2 and t not in _VAZIAS]


def _raiz(t: str) -> str:
    return t[:6] if len(t) > 6 else t


def _niveis(cd: str) -> list[str]:
    """Do capítulo ao item: 19059090 -> 19, 1905, 19059, 190590, 1905909, 19059090 (só os que existem na tabela)."""
    return [cd[:n] for n in (2, 4, 5, 6, 7, 8) if n <= len(cd)]


def ncm_fmt(cd: str) -> str:
    cd = re.sub(r"\D", "", cd or "")
    if len(cd) == 8:
        return f"{cd[:4]}.{cd[4:6]}.{cd[6:]}"
    if len(cd) == 6:
        return f"{cd[:4]}.{cd[4:]}"
    return cd


def interpretar(q: str) -> tuple[str, str]:
    q = (q or "").strip()
    if re.fullmatch(r"[\d.\- ]+", q):
        return "ncm", re.sub(r"\D", "", q)
    return "texto", q


def buscar(q: str, limite: int = MAX_RESULTADOS) -> list[str]:
    """NCMs de 8 dígitos para a consulta: pelo começo do código ou pelas palavras da descrição."""
    d = base()
    tipo, v = interpretar(q)
    if tipo == "ncm":
        if len(v) < 2:
            return []
        return [cd for cd in d["folhas"] if cd.startswith(v)][:limite]
    toks = _tokens(v)
    termos = [[_raiz(a) for a in [t, *SINONIMOS.get(t, [])]] for t in toks]
    if not termos:
        return []
    dicas = tuple(p for t in toks for p in DICAS_NCM.get(t, []))
    pontos = []
    for cd, pesos in d["indice"].items():
        acertos = [max((p for r, p in pesos.items() for a in alias if r == a or (len(a) >= 4 and r.startswith(a))),
                       default=0.0) for alias in termos]
        n = sum(1 for a in acertos if a)
        dica = max((len(x) for x in dicas if cd.startswith(x)), default=0)
        if dica:  # o nome do dia a dia leva ao código certo (o mais específico primeiro)
            n = len(termos)
        if n:
            pontos.append((n, dica, sum(acertos), cd))
    if not pontos:
        return []
    melhor = max(p[0] for p in pontos)
    return [cd for *_, cd in sorted((p for p in pontos if p[0] == melhor), key=lambda x: (-x[1], -x[2], x[3]))[:limite]]


def classificacoes_do_ncm(cd: str, dia: date | None = None) -> list[dict]:
    """[{cclasstrib, anexo, condicao}] dos anexos da LC 214 em que o NCM entra (por prefixo, menos as exceções)."""
    d = base()
    dia_iso = (dia or date.today()).isoformat()
    saida, vistos = [], set()
    for prefixo, cls, ref, excecoes, ini in d["aplicaveis"]:
        if not cd.startswith(prefixo) or any(cd.startswith(e) for e in excecoes):
            continue
        if ini and ini > dia_iso and ini[:4] > str((dia or date.today()).year + 1):
            continue
        chave = (cls, ref)
        if chave in vistos:
            continue
        vistos.add(chave)
        anexo, item = (ref.split("-", 1) + [None])[:2] if ref else (None, None)
        saida.append({"cclasstrib": cls, "anexo": anexo, "item_anexo": item,
                      "condicao": d["anexos"].get(ref) if ref else None, "vigencia_inicio": ini})
    return saida


def reducao_provavel(cd: str) -> dict | None:
    """A classificação com redução mais comum para o NCM (para o simulador), ou None se o NCM não tem regime
    diferenciado para o público geral. Não decide pela pessoa: o simulador mostra como "pode ter redução" para ela confirmar."""
    t = tributaria.base()
    cls = classificacoes_do_ncm(cd)
    cls += [{"cclasstrib": x, "anexo": None, "item_anexo": None, "condicao": None} for x in condicoes.por_requisito(cd)]
    # o que só alcança um tipo de comprador ou de operação (governo, taxista, diferimento) não é "provável"
    cls = [c for c in cls if condicoes.CONDICOES.get(c["cclasstrib"], {}).get("nivel") != "restrita"]
    if not cls:
        return None
    melhor = None
    for c in cls:
        info = t["cclasstrib"].get(c["cclasstrib"]) or {}
        red = (info.get("reducao") or {}).get("cbs")
        zero = info.get("cst") in tributaria.CSTS_SEM_TRIBUTO or red == 100
        pct = 100.0 if zero else float(red or 0)
        if melhor is None or pct > melhor["reducao_cbs"]:
            melhor = {**c, "reducao_cbs": pct, "descricao": info.get("descricao")}
    return melhor


def descricao_completa(cd: str) -> list[dict]:
    d = base()
    return [{"codigo": n, "codigo_formatado": ncm_fmt(n), "descricao": d["ncm"][n]} for n in _niveis(cd) if n in d["ncm"]]


def consultar(q: str, dia: date | None = None) -> dict:
    d, t = base(), tributaria.base()
    dia = dia or date.today()
    anos = [tributaria.aliquotas(t, dia.year), tributaria.aliquotas(t, dia.year + 1)]
    tipo, valor = interpretar(q)
    codigos = buscar(q)
    itens = []
    for cd in codigos:
        aplicaveis = classificacoes_do_ncm(cd, dia)
        ja = {a["cclasstrib"] for a in aplicaveis}
        aplicaveis += [{"cclasstrib": x, "anexo": None, "item_anexo": None, "condicao": None}
                       for x in condicoes.por_requisito(cd) if x not in ja]
        classes = []
        for a in aplicaveis:
            c = tributaria._classificacao(t, a["cclasstrib"], anos)
            if c:
                classes.append({**c, "anexo": a["anexo"], "item_anexo": a["item_anexo"], "condicao": a["condicao"]})
        classes.sort(key=condicoes.ordem)
        integral = tributaria._classificacao(t, INTEGRAL, anos)
        if integral:
            classes.append({**integral, "anexo": None, "item_anexo": None, "alternativa": bool(aplicaveis),
                            "condicao": ("Quando o produto ou a venda não cumpre as condições acima." if aplicaveis else None)})
        sel = imposto_seletivo(cd)
        itens.append({"ncm": cd, "ncm_formatado": ncm_fmt(cd), "descricao": d["ncm"].get(cd),
                      "hierarquia": descricao_completa(cd)[:-1], "regime_diferenciado": bool(aplicaveis),
                      "classificacoes": classes,
                      "imposto_seletivo": sel})
    return {"consulta": q, "interpretado_como": tipo, "data": dia.isoformat(), "anos": anos, "itens": itens,
            "fonte": d["fonte"]}


def _pct(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "%"


def _anos(ini: str, fim: str | None) -> str:
    a, b = ini[:4], (fim or "")[:4]
    if not b:
        return f"a partir de {a}"
    return f"em {a}" if a == b else f"de {a} a {b}"


def imposto_seletivo(cd: str) -> dict | None:
    """Imposto Seletivo do NCM pela tabela oficial da Receita: as alíquotas por período (ad valorem), a parte por
    unidade (ad rem) e, quando o NCM está sujeito ao IS mas ainda não tem alíquota na tabela, só o aviso.
    Nunca inventa alíquota. `texto` é a frase pronta, a mesma na tela do sistema e no site."""
    d = base()
    sujeito = next(((p, ini) for p, ini, exc in d.get("seletivo_ncm", [])
                    if cd.startswith(p) and not any(cd.startswith(e) for e in exc)), None)
    periodos = [{"aliquota": a, "inicio": i, "fim": f} for a, i, f in d["seletivo"].get(cd, [])]
    ad_rem = [{"valor": v, "unidade": u, "inicio": i, "fim": f} for v, u, i, f in d.get("seletivo_ad_rem", {}).get(cd, [])]
    if not (sujeito or periodos or ad_rem):
        return None
    inicio = (periodos[0]["inicio"] if periodos else ad_rem[0]["inicio"] if ad_rem else sujeito[1])
    partes = [f"{_pct(x['aliquota'])} {_anos(x['inicio'], x['fim'])}" for x in periodos]
    partes += [f"R$ {x['valor']:.2f}".replace(".", ",") + f" por {x['unidade']} {_anos(x['inicio'], x['fim'])}" for x in ad_rem]
    if partes:
        texto = "Imposto Seletivo, além da CBS e do IBS: " + "; ".join(partes) + "."
    else:
        texto = (f"Sujeito ao Imposto Seletivo a partir de {inicio[:4]} (LC 214/2025, art. 409 e Anexo XVII), além da "
                 "CBS e do IBS. A alíquota deste NCM ainda não está na tabela oficial da Receita.")
    texto += (" Ele é cobrado uma vez só, no primeiro fornecimento (do fabricante ou do importador): na revenda não há "
              "IS destacado, mas ele já vem no custo.")
    return {"aliquota": periodos[0]["aliquota"] if periodos else None, "inicio": inicio, "periodos": periodos,
            "ad_rem": ad_rem, "sem_aliquota": not (periodos or ad_rem), "texto": texto}


def sugerir(q: str, limite: int = 8) -> list[dict]:
    d = base()
    if len((q or "").strip()) < 2:
        return []
    return [{"ncm": cd, "ncm_formatado": ncm_fmt(cd), "descricao": d["ncm"].get(cd),
             "contexto": d["ncm"].get(cd[:4])} for cd in buscar(q, limite)]
