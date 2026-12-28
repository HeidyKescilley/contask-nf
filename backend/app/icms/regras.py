"""Tabela de ST do DF (Anexo IV, Caderno I, do RICMS-DF), lida e conferida uma vez.

`regras_st_df.json` veio do arquivo do escritório (Econet, 23/12/2026), conferido com o texto compilado do portal da
Receita do DF em 24/12/2026. Uma regra lida errado vira valor de imposto errado: a leitura recusa o arquivo inteiro se
algo estiver fora do esperado.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

PASTA = Path(__file__).parent
UFS = set("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split())
TIPOS_BASE = {"MVA", "TABELA", "AGREGACAO", "PAUTA", "PROTOCOLO", "ESPECIFICO", "VALOR_OPERACAO"}
_MVAS = ("mva_original", "mva_int_ind", "mva_int_atac", "mva_inter_12", "mva_inter_7", "mva_inter_4")
CEM = Decimal(100)


@lru_cache
def parametros() -> dict:
    return json.loads((PASTA / "parametros_st_df.json").read_text(encoding="utf-8"))


@lru_cache
def comercio_por_item() -> dict:
    return json.loads((PASTA / "comercio_por_item.json").read_text(encoding="utf-8"))


@lru_cache
def segmentos_ncm() -> dict:
    return json.loads((PASTA / "segmentos_ncm.json").read_text(encoding="utf-8"))


def segmento_do_ncm(ncm: str) -> dict | None:
    """Segmento da mercadoria pelo NCM: vale o prefixo mais longo da tabela."""
    n = re.sub(r"\D", "", ncm or "")
    if not n:
        return None
    melhor, tam = None, 0
    for s in segmentos_ncm()["segmentos"]:
        for p in s["ncm"]:
            if len(p) > tam and n.startswith(p):
                melhor, tam = s, len(p)
    return melhor


@lru_cache
def guias() -> dict:
    return json.loads((PASTA / "guias.json").read_text(encoding="utf-8"))


def digitos(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


@dataclass(frozen=True)
class Origem:
    so: tuple[str, ...] = ()
    exceto: tuple[str, ...] = ()
    ilegivel: bool = False


@dataclass
class Regra:
    id: str  # item-linha, estável entre leituras (o ajuste por item guarda este id)
    item: str
    grupo: str
    linha: str
    cest: list[str]
    ncm: list[str]
    descricao: str
    tipo_base: str
    mva_original: Decimal | None
    mva_int_ind: Decimal | None
    mva_int_atac: Decimal | None
    mva_inter_12: Decimal | None
    mva_inter_7: Decimal | None
    mva_inter_4: Decimal | None
    origem: Origem | None
    origem_texto: str
    aliquota_interna: Decimal | None
    fcp: Decimal
    obs: str
    titulo_item: str
    base_legal: str
    avisos: list[str] = field(default_factory=list)


def ler_origem(v) -> Origem | None:
    t = str(v or "").strip().upper()
    if not t:
        return None
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    palavras = [p for p in re.split(r"[^A-Z]+", t) if p]
    excecao = palavras[:1] == ["EXCETO"]
    ufs = [p for p in (palavras[1:] if excecao else palavras) if p != "E"]
    if not ufs or not all(u in UFS for u in ufs):
        return Origem(ilegivel=True)
    return Origem(exceto=tuple(ufs)) if excecao else Origem(so=tuple(ufs))


def _pct(v, campo: str, n: int) -> Decimal | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        d = Decimal(str(v).replace("%", "").replace(",", ".").strip())
    except Exception:
        raise ValueError(f"Regra {n}: o valor de {campo} não é um número.") from None
    if d < 0:
        raise ValueError(f"Regra {n}: o valor de {campo} é negativo.")
    return d / CEM  # o arquivo traz percentuais (71,78 = 71,78%)


def ler_regras(lista: list[dict]) -> list[Regra]:
    if not isinstance(lista, list) or not lista:
        raise ValueError("A tabela de ST não tem regras.")
    regras = []
    for n, r in enumerate(lista, 1):
        tipo = str(r.get("tipo_base") or "").strip().upper()
        if tipo not in TIPOS_BASE:
            raise ValueError(f"Regra {n}: forma da base desconhecida ({tipo!r}).")
        item = str(r.get("item") or "").strip().removesuffix(".0")
        if not item.isdigit():
            raise ValueError(f"Regra {n}: falta o número do item.")
        ncm = [digitos(x) for x in re.split(r"[\s,;/]+", str(r.get("ncm") or "")) if len(digitos(x)) >= 2]
        cest = [digitos(x).zfill(7) for x in str(r.get("cest") or "").split() if digitos(x)]
        obs = str(r.get("obs") or "").strip()
        # A exceção de 28.19 só vem na observação; em 40.16 e 41.14 também está na coluna de UF.
        m = re.search(r"Não se aplica quando a origem é ([A-Z]{2})\b", obs)
        mvas = [_pct(r.get(c), c, n) for c in _MVAS]
        linha = str(r.get("linha") or "").strip()
        grupo = str(r.get("grupo") or "").strip()
        regras.append(Regra(
            id=f"{item}-{grupo}-{linha}".replace(" ", ""), item=item, grupo=grupo, linha=linha, cest=cest, ncm=ncm,
            descricao=str(r.get("descricao") or "").strip(), tipo_base=tipo,
            mva_original=mvas[0], mva_int_ind=mvas[1], mva_int_atac=mvas[2],
            mva_inter_12=mvas[3], mva_inter_7=mvas[4], mva_inter_4=mvas[5],
            origem=ler_origem(r.get("uf_origem")) or (Origem(exceto=(m.group(1),)) if m else None),
            origem_texto=str(r.get("uf_origem") or "").strip(),
            aliquota_interna=_pct(r.get("aliq_interna"), "aliq_interna", n), fcp=_pct(r.get("fcp"), "fcp", n) or Decimal(0),
            obs=obs, titulo_item=str(r.get("titulo_item") or "").strip(), base_legal=str(r.get("base_legal") or "").strip(),
        ))
    ids = [r.id for r in regras]
    if len(set(ids)) != len(ids):
        raise ValueError("A tabela de ST tem linhas repetidas (mesmo item, grupo e linha).")
    return regras


@lru_cache
def tabela() -> list[Regra]:
    return ler_regras(json.loads((PASTA / "regras_st_df.json").read_text(encoding="utf-8")))


def por_id(regra_id: str) -> Regra | None:
    return next((r for r in tabela() if r.id == regra_id), None)


@dataclass
class Achado:
    regra: Regra
    por: str
    avisos: list[str]
    possiveis: list[Regra]


def _prefixo(r: Regra, ncm: str) -> int:
    return max([len(p) for p in r.ncm if ncm.startswith(p)], default=0)


def achar(ncm_nota: str, cest_nota: str, regras: list[Regra] | None = None) -> Achado | None:
    """Primeiro pelo CEST; sem ele, pelo NCM, valendo o prefixo mais longo. O item 12 fica fora (falso positivo)."""
    regras = regras if regras is not None else tabela()
    ncm = digitos(ncm_nota)
    cest = digitos(cest_nota).zfill(7) if digitos(cest_nota) else ""
    uteis = [r for r in regras if r.item not in parametros()["itensForaDaBuscaAutomatica"]]

    def mais_longo(lista: list[Regra]) -> list[Regra]:
        maior = max([_prefixo(r, ncm) for r in lista], default=0)
        return [r for r in lista if _prefixo(r, ncm) == maior] if maior else []

    def varias(lista: list[Regra]) -> list[str]:
        return [f"{len(lista)} regras possíveis: confira se a descrição é a desta mercadoria."] if len(lista) > 1 else []

    do_cest = [r for r in uteis if cest and cest in r.cest]
    if do_cest:
        certas = mais_longo(do_cest)
        if certas:
            return Achado(certas[0], "CEST", varias(certas), certas)
        return Achado(do_cest[0], "CEST (NCM não confere)", ["O NCM da nota não está na regra deste CEST.", *varias(do_cest)], do_cest)
    do_ncm = mais_longo(uteis) if ncm else []
    if not do_ncm:
        return None
    avisos = [f"O CEST {cest} da nota não está na lista de ST do DF."] if cest else []
    return Achado(do_ncm[0], "NCM", avisos + varias(do_ncm), do_ncm)
