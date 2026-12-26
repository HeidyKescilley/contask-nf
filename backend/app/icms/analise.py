"""ICMS na entrada sobre as notas do banco: perfil da empresa, manifesto, ajustes por item, resumo do mês e guias."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import config
from app.fiscal import nfe_itens
from app.icms import calculo, regras
from app.icms.calculo import Ajuste, Perfil, ResultadoItem, centavos
from app.models import EmissorEmpresa, Empresa, IcmsAjuste, IcmsConfig, IcmsGuia, IcmsManifesto, NfeEntrada

ZERO = Decimal(0)
CEM = Decimal(100)
UF_ATENDIDA = "DF"  # a tabela de ST e as alíquotas internas são do DF


def _bruto(e: Empresa) -> dict:
    b = e.dados_brasilapi or {}
    return b.get("bruto", b)


def cnaes(e: Empresa) -> list[str]:
    b = _bruto(e)
    out = [re.sub(r"\D", "", str(b.get("cnae_fiscal") or ""))]
    out += [re.sub(r"\D", "", str(s.get("codigo") or "")) for s in (b.get("cnaes_secundarios") or []) if isinstance(s, dict)]
    return [c for c in out if c and c != "0"]


def simples_do_cadastro(db: Session, e: Empresa) -> bool:
    em = db.get(EmissorEmpresa, e.id)
    if em is not None and em.regime_tributario:
        return em.regime_tributario == "simples"
    b = _bruto(e)
    return bool(b.get("opcao_pelo_simples") or b.get("opcao_pelo_mei"))


def config_da(db: Session, e: Empresa) -> IcmsConfig:
    c = db.get(IcmsConfig, e.id)
    if c is None:
        c = IcmsConfig(empresa_id=e.id, antecipacao=False, credenciada=False)
    return c


def perfil(db: Session, e: Empresa) -> Perfil:
    c = config_da(db, e)
    simples = c.simples if c.simples is not None else simples_do_cadastro(db, e)
    return Perfil(uf=(e.uf or "").upper(), cnaes=cnaes(e), simples=simples, antecipacao=bool(c.antecipacao))


def ler_nota(n: NfeEntrada) -> nfe_itens.Nota | None:
    if not n.xml_path:
        return None
    base = config().dados_dir.resolve()
    caminho = (base / n.xml_path).resolve()
    if not caminho.is_relative_to(base) or not caminho.is_file():
        return None
    return nfe_itens.ler(caminho.read_bytes())


def contribuinte_sugerido(db: Session, e: Empresa) -> dict:
    """Pistas para a pessoa confirmar: as notas recentes trazem inscrição estadual do destinatário?"""
    notas = db.scalars(select(NfeEntrada).where(NfeEntrada.empresa_id == e.id, NfeEntrada.completa.is_(True))
                       .order_by(NfeEntrada.data_emissao.desc()).limit(10)).all()
    com_ie = sem_ie = 0
    for n in notas:
        x = ler_nota(n)
        if x is None:
            continue
        if x.destinatario_ie and x.ind_ie_dest == "1":
            com_ie += 1
        else:
            sem_ie += 1
    if com_ie and not sem_ie:
        return {"sugestao": True, "texto": f"As {com_ie} notas mais recentes trazem a inscrição estadual da empresa."}
    if sem_ie and not com_ie:
        return {"sugestao": False, "texto": f"As {sem_ie} notas mais recentes vêm sem inscrição estadual da empresa."}
    if com_ie or sem_ie:
        return {"sugestao": None, "texto": f"{com_ie} notas com inscrição estadual e {sem_ie} sem."}
    return {"sugestao": None, "texto": "Ainda não há XML de entrada para conferir."}


def ajustes_da(db: Session, nota_id: int) -> dict[int, IcmsAjuste]:
    return {a.n_item: a for a in db.scalars(select(IcmsAjuste).where(IcmsAjuste.nfe_entrada_id == nota_id))}


def para_ajuste(a: IcmsAjuste | None) -> Ajuste | None:
    if a is None:
        return None
    return Ajuste(destinacao=a.destinacao, tratamento=a.tratamento or "auto", regra_id=a.regra_id,
                  aliquota_interna=a.aliquota_interna / CEM if a.aliquota_interna is not None else None,
                  mva=a.mva / CEM if a.mva is not None else None)


@dataclass
class NotaAnalisada:
    nota: NfeEntrada
    xml: nfe_itens.Nota | None
    manifesto: IcmsManifesto | None
    itens: list[ResultadoItem]


def analisar(db: Session, n: NfeEntrada, p: Perfil) -> NotaAnalisada:
    x = ler_nota(n)
    man = db.get(IcmsManifesto, n.id)
    if x is None:
        return NotaAnalisada(n, None, man, [])
    aj = ajustes_da(db, n.id)
    itens = [calculo.analisar_item(x, i, p, man.destinacao if man else None, para_ajuste(aj.get(i.n_item)))
             for i in x.itens if not i.servico]
    return NotaAnalisada(n, x, man, itens)


def _f(v) -> float | None:
    return None if v is None else float(v)


def _decisao(d: calculo.Decisao) -> dict:
    calc = None
    if d.calculo:
        calc = {k: float(v) if isinstance(v, Decimal) else v for k, v in d.calculo.items()}
    return {"resposta": d.resposta, "valor": float(d.valor), "fcp": float(d.fcp), "motivo": d.motivo, "calculo": calc}


def _regra(r: regras.Regra | None) -> dict | None:
    if r is None:
        return None
    return {"id": r.id, "item": r.item, "linha": r.linha, "grupo": r.grupo, "descricao": r.descricao,
            "titulo_item": r.titulo_item, "tipo_base": r.tipo_base, "base_legal": r.base_legal,
            "mva_original": _f(r.mva_original), "origem": r.origem_texto}


def item_json(r: ResultadoItem, aj: IcmsAjuste | None) -> dict:
    i = r.item
    return {
        "n_item": i.n_item, "codigo": i.codigo, "descricao": i.descricao, "ncm": i.ncm, "cest": i.cest, "cfop": i.cfop,
        "cst": i.cst, "orig": i.orig, "valor_operacao": float(i.valor_operacao), "v_ipi": float(i.v_ipi),
        "v_icms": float(i.v_icms), "st_na_nota": {**r.st_na_nota, "valor": float(r.st_na_nota["valor"]),
                                                   "fcp": float(r.st_na_nota["fcp"])},
        "destinacao": r.destinacao, "destinacao_origem": r.destinacao_origem,
        "sugestao": r.sugestao, "motivo_sugestao": r.motivo_sugestao,
        "regra": _regra(r.regra), "achou_por": r.achou_por, "regras_possiveis": [_regra(x) for x in r.possiveis],
        "ajuste": None if aj is None else {
            "destinacao": aj.destinacao, "tratamento": aj.tratamento, "regra_id": aj.regra_id,
            "aliquota_interna": _f(aj.aliquota_interna), "mva": _f(aj.mva)},
        "st": _decisao(r.st), "difal": _decisao(r.difal), "antecipacao": _decisao(r.antecipacao), "avisos": r.avisos,
    }


def totais(itens: list[ResultadoItem]) -> dict:
    t = {"st": ZERO, "difal": ZERO, "antecipacao": ZERO, "conferir": 0, "sim": 0, "st_destacada": 0}
    for r in itens:
        for campo in ("st", "difal", "antecipacao"):
            d = getattr(r, campo)
            if d.resposta == "sim":
                t[campo] += d.valor
        if any(getattr(r, c).resposta == "conferir" for c in ("st", "difal", "antecipacao")):
            t["conferir"] += 1
        if any(getattr(r, c).resposta == "sim" for c in ("st", "difal", "antecipacao")):
            t["sim"] += 1
        if r.st_na_nota["tipo"] != "nenhuma":
            t["st_destacada"] += 1
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in t.items()}


# ---------------------------------------------------------------------------------------------------------------
# Guias (DAR Avulso). O portal pede captcha: a pessoa emite; aqui só se preparam os campos e se registra o emitido.
# ---------------------------------------------------------------------------------------------------------------

TITULO_GUIA = {"st": "ICMS-ST", "fcp": "FCP ICMS-ST", "difal": "ICMS DIFAL", "fcp_difal": "FCP DIFAL",
               "antecipacao": "ICMS antecipação"}


def observacao(tipo: str, notas: list[str]) -> str:
    limite = regras.guias()["limiteObservacao"]
    for k in range(len(notas), 0, -1):
        t = f"{TITULO_GUIA[tipo]} NF {', '.join(notas[:k])}" + (f" e mais {len(notas) - k}" if k < len(notas) else "")
        if len(t) <= limite:
            return t
    return TITULO_GUIA[tipo]


def _prazo_quinzena(d: date) -> str:
    if d.day <= 15:
        return f"20/{d.month:02d}/{d.year}"
    return f"05/01/{d.year + 1}" if d.month == 12 else f"05/{d.month + 1:02d}/{d.year}"


def preparar_guias(analisadas: list[NotaAnalisada], emitidas: list[IcmsGuia], credenciada: bool) -> list[dict]:
    """Só itens com resposta "sim" que ainda não estão em guia emitida. ST e FCP: uma por nota (credenciada: por
    quinzena da chegada). DIFAL e antecipação: uma por mês de chegada."""
    cfg = regras.guias()
    pagos: dict[str, set[str]] = defaultdict(set)
    for g in emitidas:
        pagos[g.tipo].update(g.itens or [])
    saida = []
    for tipo in ("st", "fcp", "difal", "fcp_difal", "antecipacao"):
        do_mes = tipo in ("difal", "fcp_difal", "antecipacao")
        grupos: dict[str, list[tuple[NotaAnalisada, ResultadoItem, Decimal]]] = defaultdict(list)
        for a in analisadas:
            if a.manifesto is None:
                continue
            chegada = a.manifesto.data_chegada
            for r in a.itens:
                d = r.st if tipo in ("st", "fcp") else r.antecipacao if tipo == "antecipacao" else r.difal
                if d.resposta != "sim":
                    continue
                valor = d.fcp if tipo in ("fcp", "fcp_difal") else d.valor - (ZERO if tipo == "antecipacao" else d.fcp)
                chave_item = f"{a.nota.id}-{r.item.n_item}"
                if valor <= 0 or chave_item in pagos[tipo]:
                    continue
                g = chegada.strftime("%Y-%m") + ("" if do_mes else (f"-q{1 if chegada.day <= 15 else 2}" if credenciada else f"-{a.nota.id}"))
                grupos[g].append((a, r, valor))
        for g, lista in grupos.items():
            notas = list(dict.fromkeys(a.nota.numero or "?" for a, _, _ in lista))
            chegada = lista[0][0].manifesto.data_chegada
            info = cfg.get(tipo) or {}
            saida.append({
                "id": f"{tipo}-{g}", "tipo": tipo, "titulo": TITULO_GUIA[tipo],
                "codigo": info.get("codigo"), "receita": info.get("receita"),
                "mes": chegada.strftime("%Y-%m"),
                "prazo": ("Junto com a apuração do mês" if tipo in ("difal", "fcp_difal")
                          else "Confira o prazo e o código no regime da empresa" if tipo == "antecipacao"
                          else _prazo_quinzena(chegada) if credenciada else "Na entrada da mercadoria no DF"),
                "valor": float(centavos(sum((v for _, _, v in lista), ZERO))), "notas": notas,
                "observacao": observacao(tipo, notas), "itens": [f"{a.nota.id}-{r.item.n_item}" for a, r, _ in lista],
            })
    return saida
