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
            "mva_original": _f(r.mva_original), "origem": r.origem_texto,
            "mva_inter_4": _f(r.mva_inter_4), "mva_inter_7": _f(r.mva_inter_7), "mva_inter_12": _f(r.mva_inter_12),
            "mva_int_atac": _f(r.mva_int_atac), "mva_int_ind": _f(r.mva_int_ind)}


def item_json(r: ResultadoItem, aj: IcmsAjuste | None) -> dict:
    i = r.item
    return {
        "n_item": i.n_item, "codigo": i.codigo, "descricao": i.descricao, "ncm": i.ncm, "cest": i.cest, "cfop": i.cfop,
        "cst": i.cst, "orig": i.orig, "valor_operacao": float(i.valor_operacao), "v_ipi": float(i.v_ipi),
        "v_prod": float(i.v_prod), "v_desc": float(i.v_desc), "v_seg": float(i.v_seg), "v_outro": float(i.v_outro),
        "quantidade": float(i.quantidade), "unidade": i.unidade,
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


# ---------------------------------------------------------------------------------------------------------------
# Análise do item: as tributações possíveis, cada uma com o valor que daria (mesmo motor do cálculo)
# ---------------------------------------------------------------------------------------------------------------

MAX_REGRAS = 15
TIPO_OPCAO = {"st": "ICMS-ST", "difal": "DIFAL", "antecipacao": "Antecipação parcial", "nenhum": "Sem incidência"}


def candidatas(i: nfe_itens.Item) -> list[regras.Regra]:
    """Linhas da tabela de ST do DF que podem valer para o item: pelo CEST, pelo NCM e pelas do mesmo grupo (4 dígitos)."""
    ncm = regras.digitos(i.ncm)
    cest = regras.digitos(i.cest).zfill(7) if regras.digitos(i.cest) else ""
    pontos: list[tuple[int, regras.Regra]] = []
    for r in regras.tabela():
        nota_r = 100 if cest and cest in r.cest else 0
        cobre = max((len(p) for p in r.ncm if ncm.startswith(p)), default=0)
        perto = 1 if len(ncm) >= 4 and any(p[:4] == ncm[:4] for p in r.ncm) else 0
        if nota_r or cobre or perto:
            pontos.append((nota_r + cobre * 2 + perto, r))
    pontos.sort(key=lambda t: -t[0])
    return [r for _, r in pontos[:MAX_REGRAS]]


def _aliq_da_regra(i: nfe_itens.Item, r: regras.Regra) -> Decimal:
    if r.tipo_base == "AGREGACAO":
        return Decimal(str(regras.parametros()["agregacao"]["aliquotaInterna"]))
    return r.aliquota_interna if r.aliquota_interna is not None else calculo.aliquota_interna(i.ncm)[0]


def _indicadas(dest: str, perfil: Perfil) -> set[str]:
    if dest == "revenda":
        return {"st", "nenhum"} | ({"antecipacao"} if perfil.antecipacao else set())
    if dest in calculo.PARA_DIFAL:
        return {"difal", "nenhum"}
    return {"nenhum"}


def _escolha(tipo: str, regra_id: str | None = None, mva: Decimal | None = None) -> Ajuste:
    return Ajuste(tratamento=tipo, regra_id=regra_id, mva=mva)


def _valor(r: ResultadoItem, tipo: str) -> calculo.Decisao:
    if tipo == "nenhum":
        return calculo.Decisao("nao", motivo="Sem incidência de ICMS-ST, antecipação, DIFAL e FCP")
    return getattr(r, tipo)


def opcoes_item(x: nfe_itens.Nota, i: nfe_itens.Item, perfil: Perfil, dest: str) -> list[dict]:
    """Cada opção traz o ajuste que ela grava (tratamento, regra e MVA em %) e o valor que o motor calcula com ele."""
    dest = dest or "outros"
    indicadas = _indicadas(dest, perfil)
    saida: list[dict] = []

    def junta(oid: str, tipo: str, aj: Ajuste, extra: dict):
        r = calculo.analisar_item(x, i, perfil, dest, aj)
        d = _valor(r, tipo)
        saida.append({"id": oid, "tipo": tipo, "titulo": TIPO_OPCAO[tipo], "indicada": tipo in indicadas,
                      "valor": float(d.valor), "fcp": float(d.fcp), "resposta": d.resposta, "motivo": d.motivo,
                      "calculo": _decisao(d)["calculo"], "tratamento": tipo, "regra_id": aj.regra_id,
                      "mva_pct": float(aj.mva * CEM) if aj.mva is not None else None, **extra})

    inter = calculo.aliquota_interestadual(x.emitente_uf, i.orig)
    for rg in candidatas(i):
        intra = _aliq_da_regra(i, rg)
        info = {"regra": _regra(rg), "obs": rg.obs, "aliquota_interna": float(intra * CEM)}
        if rg.tipo_base == "MVA" and rg.mva_original is not None:
            info["mvas"] = {"original": float(rg.mva_original * CEM), **{
                f"ajustada_{int(a * CEM)}": float(calculo.mva_ajustada(rg.mva_original, a, intra) * CEM)
                for a in (Decimal("0.04"), Decimal("0.07"), Decimal("0.12"))}}
        if rg.tipo_base == "MVA" and rg.mva_original is not None:
            ajustada = calculo.mva_ajustada(rg.mva_original, inter, intra)
            if ajustada != rg.mva_original:
                junta(f"st:{rg.id}:a", "st", _escolha("st", rg.id, ajustada), {**info, "mva_tipo": "Ajustada"})
            junta(f"st:{rg.id}:o", "st", _escolha("st", rg.id, rg.mva_original), {**info, "mva_tipo": "Original"})
        else:
            junta(f"st:{rg.id}:t", "st", _escolha("st", rg.id), {**info, "mva_tipo": "Tabela"})
    junta("difal", "difal", _escolha("difal"), {})
    if perfil.antecipacao or dest == "revenda":
        junta("antecipacao", "antecipacao", _escolha("antecipacao"), {})
    junta("nenhum", "nenhum", _escolha("nenhum"), {})
    return saida


def sugestao_item(r: ResultadoItem, opcoes: list[dict]) -> dict:
    """O que o cálculo automático indica, como uma das opções (vazio quando o automático pede conferência)."""
    oid = None
    if r.regra and r.st.calculo is not None and r.st.resposta in ("sim", "nao"):
        mva = r.st.calculo.get("mva")
        das = [o for o in opcoes if o["tipo"] == "st" and o["regra_id"] == r.regra.id]
        perto = [o for o in das if o["mva_pct"] is not None and mva is not None and abs(o["mva_pct"] - float(mva * CEM)) < 0.01]
        oid = (perto or das or [{"id": None}])[0]["id"]
        d = r.st
    elif r.difal.resposta == "sim":
        oid, d = "difal", r.difal
    elif r.antecipacao.resposta == "sim":
        oid, d = "antecipacao", r.antecipacao
    elif all(getattr(r, c).resposta == "nao" for c in ("st", "difal", "antecipacao")):
        oid, d = "nenhum", calculo.Decisao("nao", motivo=r.st.motivo if r.regra else r.difal.motivo)
    else:
        d = next(getattr(r, c) for c in ("st", "difal", "antecipacao") if getattr(r, c).resposta == "conferir")
    return {"opcao": oid, "valor": float(d.valor) if oid else 0.0, "motivo": d.motivo}


def opcao_escolhida(aj: IcmsAjuste | None) -> str | None:
    return aj.opcao if aj is not None and aj.opcao else None


def imposto_do_item(r: ResultadoItem, aj: IcmsAjuste | None) -> tuple[str, Decimal, Decimal]:
    """(tipo, valor, fcp) que vale para o item com a escolha feita (sem escolha: o que o automático manda recolher)."""
    t = (aj.tratamento if aj is not None and aj.opcao else None) or ""
    if t in ("st", "difal", "antecipacao"):
        d = getattr(r, t)
        return t, d.valor, d.fcp
    if t == "nenhum":
        return "nenhum", ZERO, ZERO
    for c in ("st", "difal", "antecipacao"):
        d = getattr(r, c)
        if d.resposta == "sim":
            return c, d.valor, d.fcp
    return "nenhum", ZERO, ZERO


SITUACOES = {
    "sem_xml": "Aguardando XML",
    "aguardando_manifesto": "Aguardando manifesto",
    "aguardando_analise": "Aguardando análise",
    "aguardando_guia": "Aguardando guia",
    "analisada": "Analisada",
}


def situacao(completa: bool, manifesto, analise_feita, pagos: dict[str, set[str]]) -> str:
    if not completa:
        return "sem_xml"
    if manifesto is None:
        return "aguardando_manifesto"
    if analise_feita is None:
        return "aguardando_analise"
    for it in analise_feita.itens or []:
        if Decimal(str(it.get("valor") or 0)) > 0 and it.get("tipo") in ("st", "difal", "antecipacao"):
            if f"{analise_feita.nfe_entrada_id}-{it['n_item']}" not in pagos.get(it["tipo"], set()):
                return "aguardando_guia"
    return "analisada"


def pagos_de(emitidas: list[IcmsGuia]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for g in emitidas:
        out[g.tipo].update(g.itens or [])
    return out


def preparar_guias_analisadas(analisadas: list[tuple[NfeEntrada, IcmsManifesto, object]], emitidas: list[IcmsGuia],
                              credenciada: bool) -> list[dict]:
    """Guias só das notas analisadas, com o valor guardado na análise (nunca um recálculo). ST e FCP: uma por nota
    (credenciada: por quinzena da chegada). DIFAL e antecipação: uma por mês da chegada."""
    cfg = regras.guias()
    pagos = pagos_de(emitidas)
    partes = {"st": ("st", "fcp"), "difal": ("difal", "fcp_difal"), "antecipacao": ("antecipacao",)}
    grupos: dict[tuple[str, str], list[tuple[NfeEntrada, date, int, Decimal]]] = defaultdict(list)
    for n, man, an in analisadas:
        chegada = man.data_chegada
        for it in an.itens or []:
            tipo = it.get("tipo")
            if tipo not in partes:
                continue
            valor, fcp = Decimal(str(it.get("valor") or 0)), Decimal(str(it.get("fcp") or 0))
            for guia in partes[tipo]:
                v = fcp if guia in ("fcp", "fcp_difal") else (valor if guia == "antecipacao" else valor - fcp)
                chave_item = f"{n.id}-{it['n_item']}"
                if v <= 0 or chave_item in pagos[guia]:
                    continue
                do_mes = guia in ("difal", "fcp_difal", "antecipacao")
                g = chegada.strftime("%Y-%m") + ("" if do_mes else (f"-q{1 if chegada.day <= 15 else 2}" if credenciada else f"-{n.id}"))
                grupos[(guia, g)].append((n, chegada, it["n_item"], v))
    saida = []
    for tipo in ("st", "fcp", "difal", "fcp_difal", "antecipacao"):
        for (t, g), lista in grupos.items():
            if t != tipo:
                continue
            notas = list(dict.fromkeys(n.numero or "?" for n, _, _, _ in lista))
            chegada = lista[0][1]
            info = cfg.get(tipo) or {}
            saida.append({
                "id": f"{tipo}-{g}", "tipo": tipo, "titulo": TITULO_GUIA[tipo],
                "codigo": info.get("codigo"), "receita": info.get("receita"), "mes": chegada.strftime("%Y-%m"),
                "prazo": ("Junto com a apuração do mês" if tipo in ("difal", "fcp_difal")
                          else "Confira o prazo e o código no regime da empresa" if tipo == "antecipacao"
                          else _prazo_quinzena(chegada) if credenciada else "Na entrada da mercadoria no DF"),
                "valor": float(centavos(sum((v for _, _, _, v in lista), ZERO))), "notas": notas,
                "observacao": observacao(tipo, notas), "itens": [f"{n.id}-{ni}" for n, _, ni, _ in lista],
            })
    return saida
