"""Fórmulas e decisões do ICMS na entrada (destino DF). Puro: não conhece banco, tela nem arquivo.

Portado de `contask-precificacao/src/st/calculo.ts` (auditado em 26/12/2026) com três mudanças:
- a destinação vem do manifesto da nota (e do ajuste do item), não só do CNAE: o CNAE vira sugestão;
- só empresa contribuinte do ICMS calcula (quem chama confere antes);
- antecipação parcial, para empresa marcada como sujeita a ela.
Regras: docs/entradas/ICMS_ENTRADA.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.fiscal.nfe_itens import Item, Nota
from app.icms.regras import Achado, Regra, achar, comercio_por_item, parametros, segmento_do_ncm, segmentos_ncm

D = Decimal
ZERO = D(0)
UM = D(1)


def centavos(v: Decimal) -> Decimal:
    return v.quantize(D("0.01"), ROUND_HALF_UP)


def reais(v: Decimal) -> str:
    s = f"{centavos(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


# Destinação da mercadoria, marcada no manifesto da nota (e, se preciso, no item)
DESTINACOES = {
    "revenda": "Revenda",
    "uso_consumo": "Uso e consumo",
    "insumo_servico": "Usado no serviço",
    "industrializacao": "Matéria-prima (produção)",
    "ativo": "Ativo imobilizado",
    "remessa": "Remessa",
    "transferencia": "Transferência",
    "devolucao": "Devolução",
    "outros": "Outros",
}
# Bonificação, brinde e amostra não são destinação: a mercadoria ainda é revenda, uso e consumo etc.
# (manifestos antigos com "bonificacao" foram passados para "outros" na migração a3c5e7f9b1d4)
# Destinações que pedem o DIFAL (uso, consumo ou ativo do destinatário contribuinte)
PARA_DIFAL = {"uso_consumo", "insumo_servico", "ativo"}
# Tributação escolhida para o item: automática pela destinação, ou fixada pela pessoa
TRATAMENTOS = {
    "auto": "Automática pela destinação",
    "st": "ICMS-ST",
    "difal": "DIFAL",
    "antecipacao": "Antecipação",
    "nenhum": "Nada a recolher",
}

SUBSTITUIDO = {"60", "500"}
MONOFASICO = {"02", "15", "53", "61"}
CST_COM_ST = {"10", "30", "70", "90", "201", "202", "203", "900"}
# Devolução, transferência, remessa, bonificação e outras: o CFOP do fornecedor não é de venda comum
CFOP_NAO_COMPRA = re.compile(r"^\d(15\d|2\d\d|40[89]|41\d|55[2-7]|9\d\d)$")
# Venda de produção do próprio emitente (x101, x401 e equivalentes)
CFOP_INDUSTRIA = re.compile(r"^\d(101|103|105|107|109|111|113|116|118|122|401|402)$")


@dataclass
class Perfil:
    uf: str
    cnaes: list[str]  # só dígitos; o primeiro é o principal
    simples: bool
    antecipacao: bool  # sujeita à antecipação parcial (regime ou ato da Receita do DF)


@dataclass
class Ajuste:
    """O que a pessoa escolheu para o item (vazio = segue a nota e a tabela)."""
    destinacao: str | None = None
    tratamento: str = "auto"
    regra_id: str | None = None
    aliquota_interna: Decimal | None = None  # fração
    mva: Decimal | None = None  # fração


@dataclass
class Decisao:
    resposta: str  # sim|nao|conferir
    valor: Decimal = ZERO
    fcp: Decimal = ZERO  # parte do valor que é FCP e vai em guia própria
    motivo: str = ""
    calculo: dict | None = None


def _nao(motivo: str, calculo: dict | None = None) -> Decisao:
    return Decisao("nao", motivo=motivo, calculo=calculo)


def _conferir(motivo: str, valor: Decimal = ZERO, fcp: Decimal = ZERO, calculo: dict | None = None) -> Decisao:
    return Decisao("conferir", valor, fcp, motivo, calculo)


def interna(nota: Nota, perfil: Perfil) -> bool:
    return nota.emitente_uf == perfil.uf


def aliquota_interestadual(uf_origem: str, orig: str) -> Decimal:
    p = parametros()["aliquotaInterestadual"]
    if orig in p["origensImportadas"]:
        return D(str(p["importado"]))
    return D(str(p["sulSudeste"] if uf_origem in p["ufsSulSudeste"] else p["demais"]))


def aliquota_interna(ncm: str) -> tuple[Decimal, Decimal, str]:
    """(alíquota sem FCP, FCEP, nome) do DF para o NCM."""
    a = parametros()["aliquotasInternas"]
    for e in a["excecoes"]:
        if any(ncm.startswith(p) for p in e["ncm"]) and not any(ncm.startswith(p) for p in e["exceto"]):
            return D(str(e["aliquota"])), D(str(e["fcep"])), e["nome"]
    return D(str(a["geral"])), ZERO, "regra geral"


def mva_ajustada(original: Decimal, inter: Decimal, intra: Decimal) -> Decimal:
    """[(1 + MVA) × (1 − inter) / (1 − intra)] − 1 (RICMS-DF, art. 321-H; Conv. ICMS 142/2018), só se intra > inter."""
    if intra <= inter:
        return original
    return ((UM + original) * (UM - inter) / (UM - intra) - UM).quantize(D("0.0001"), ROUND_HALF_UP)


def igual(a: Decimal, b: Decimal) -> bool:
    t = parametros()["tolerancia"]
    return abs(a - b) <= max(abs(a) * D(str(t["percentual"])), D(str(t["reais"])))


def calcular_st(nota: Nota, i: Item, r: Regra, perfil: Perfil, ajuste: Ajuste | None = None) -> dict | str:
    """ICMS-ST devida na entrada. Texto quando a regra não permite cálculo automático."""
    ajuste = ajuste or Ajuste()
    dentro = interna(nota, perfil)
    inter = aliquota_interestadual(nota.emitente_uf, i.orig)
    agr = parametros()["agregacao"]
    if ajuste.aliquota_interna is not None:
        intra = ajuste.aliquota_interna
    elif r.tipo_base == "AGREGACAO":
        intra = D(str(agr["aliquotaInterna"]))
    else:
        intra = r.aliquota_interna if r.aliquota_interna is not None else aliquota_interna(i.ncm)[0]

    def da_origem(a4, a7, a12):
        return a4 if inter == D("0.04") else a7 if inter == D("0.07") else a12

    # Fornecedor do Simples usa a MVA interna (RICMS-DF, art. 321-H, § 4º); a dedução segue interestadual.
    mva_interna = dentro or nota.emitente_simples
    mva: Decimal | None
    if ajuste.mva is not None:
        mva = ajuste.mva
    elif r.tipo_base == "MVA":
        mva = None if r.mva_original is None else (r.mva_original if mva_interna else mva_ajustada(r.mva_original, inter, intra))
    elif r.tipo_base == "TABELA":
        mva = ((r.mva_int_ind if CFOP_INDUSTRIA.match(i.cfop) else r.mva_int_atac) if mva_interna
               else da_origem(r.mva_inter_4, r.mva_inter_7, r.mva_inter_12))
    elif r.tipo_base == "AGREGACAO":
        mva = D(str(agr["interna"])) if mva_interna else D(str(da_origem(agr["inter4"], agr["inter7"], agr["inter12"])))
    elif r.tipo_base == "VALOR_OPERACAO":
        mva = ZERO
    elif r.tipo_base == "PAUTA":
        return "A base é por preço de pauta. Calcule à mão ou informe a MVA no item"
    elif r.tipo_base == "PROTOCOLO":
        return "A base vem de protocolo ou portaria. Calcule à mão ou informe a MVA no item"
    else:
        return "A base tem regra específica. Calcule à mão ou informe a MVA no item"
    if mva is None:
        return "A tabela não traz MVA para esta origem. Calcule à mão ou informe a MVA no item"

    operacao = i.valor_operacao
    base = (operacao + i.v_ipi) * (UM + mva)
    icms_proprio = (i.v_icms if i.v_icms > 0 else operacao * intra) if dentro else operacao * inter
    devida = centavos(max(ZERO, base * (intra + r.fcp) - icms_proprio))
    return {"mva": mva, "aliquota": intra, "fcp": r.fcp, "aliquota_origem": intra if dentro else inter,
            "base": centavos(base), "icms_proprio": centavos(icms_proprio), "devida": devida,
            "fcp_devido": min(devida, centavos(base * r.fcp)),
            # Só para a memória do cálculo na tela (não muda o valor)
            "operacao": centavos(operacao), "ipi": centavos(i.v_ipi), "base_credito": centavos(operacao),
            "debito": centavos(base * (intra + r.fcp)), "mva_interna": mva_interna, "tipo_base": r.tipo_base}


def calcular_difal(nota: Nota, i: Item, perfil: Perfil, ajuste: Ajuste | None = None) -> dict:
    """Base dupla: LC 87/1996, art. 13, §§ 6º e 7º (LC 190/2022); Solução de Consulta COTRI/SEF-DF 31/2024."""
    operacao = i.valor_operacao
    inter = aliquota_interestadual(nota.emitente_uf, i.orig)
    sem_fcp, fcep, _ = aliquota_interna(i.ncm)
    if ajuste and ajuste.aliquota_interna is not None:
        sem_fcp = ajuste.aliquota_interna
    aliq = sem_fcp + fcep
    icms_origem = i.v_icms if i.v_icms > 0 else operacao * inter
    base = (operacao + i.v_ipi - icms_origem) / (UM - aliq)
    return {"aliquota_origem": inter, "aliquota_df": aliq, "icms_origem": centavos(icms_origem), "base": centavos(base),
            "difal": centavos(max(ZERO, base * aliq - icms_origem)), "fcp_devido": centavos(base * fcep),
            "st_descontada": centavos(i.v_st),
            "operacao": centavos(operacao), "ipi": centavos(i.v_ipi), "fcp": fcep, "debito": centavos(base * aliq)}


def calcular_antecipacao(nota: Nota, i: Item, perfil: Perfil, ajuste: Ajuste | None = None) -> dict:
    """Antecipação parcial: (valor da operação + IPI) × alíquota interna − ICMS da origem (crédito da nota)."""
    operacao = i.valor_operacao
    inter = aliquota_interestadual(nota.emitente_uf, i.orig)
    sem_fcp, fcep, _ = aliquota_interna(i.ncm)
    if ajuste and ajuste.aliquota_interna is not None:
        sem_fcp = ajuste.aliquota_interna
    base = operacao + i.v_ipi
    credito = i.v_icms if i.v_icms > 0 else operacao * inter
    valor = centavos(max(ZERO, base * (sem_fcp + fcep) - credito))
    return {"aliquota_origem": inter, "aliquota_df": sem_fcp + fcep, "base": centavos(base),
            "credito": centavos(credito), "devida": valor, "fcp_devido": min(valor, centavos(base * fcep)),
            "operacao": centavos(operacao), "ipi": centavos(i.v_ipi), "fcp": fcep, "debito": centavos(base * (sem_fcp + fcep))}


# CFOP de saída do fornecedor que já diz a destinação (sem ele, vale o NCM do item contra a atividade da empresa)
CFOP_TRANSFERENCIA = re.compile(r"^[56](15\d|408|409|552|557)$")
CFOP_DEVOLUCAO = re.compile(r"^[56](20\d|210|41[0-3]|503|553|555|556|66[0-2])$")
CFOP_REMESSA = re.compile(r"^[56]9(0\d|1[2-9]|[23]\d|4[0-8])$")  # 5910/5911 (bonificação, amostra) e 5949 ficam de fora


def _pelo_segmento(cnaes: list[str], item_st: str | None, ncm: str) -> tuple[str, str] | None:
    """Compara o segmento da mercadoria (NCM) com os CNAEs da empresa. None quando o NCM não tem segmento na tabela."""
    seg = segmento_do_ncm(ncm)
    if seg is None:
        return None
    t = comercio_por_item()
    revende = [*seg["comercio"], *segmentos_ncm()["varejo_geral"],
               *((t["geral"] + (t["itens"].get(item_st) or [])) if item_st else [])]
    nome = seg["nome"]

    def bate(c: str, lista: list[str]) -> bool:
        return any(c.startswith(p) for p in lista)

    principal, secundarios = cnaes[0], cnaes[1:]
    fora = seg.get("fora") or "uso_consumo"
    # Equipamento (o que fica na empresa) usado no serviço é ativo; o resto é insumo do serviço
    no_servico = ("ativo", "usa como equipamento") if fora == "ativo" else ("insumo_servico", "usa no serviço")
    regras_ = ((revende, "revenda", "revende"), (seg["industria"], "industrializacao", "produz com"),
               (seg["servicos"], *no_servico))
    for lista, dest, como in regras_:
        if bate(principal, lista):
            return dest, f"NCM de {nome}: o CNAE principal {principal} {como} esse tipo de mercadoria"
    for lista, dest, como in regras_:
        sec = next((c for c in secundarios if bate(c, lista)), None)
        if sec:
            return dest, f"NCM de {nome}: o CNAE secundário {sec} {como} esse tipo de mercadoria (confira)"
    return fora, f"NCM de {nome}, fora do ramo da empresa (CNAE principal {principal}): {DESTINACOES[fora].lower()}"


def finalidade_sugerida(perfil: Perfil, item_st: str | None, cfop: str = "", ncm: str = "") -> tuple[str, str]:
    """Sugestão da destinação do item: pelo CFOP do fornecedor (transferência, devolução, remessa) e, nas compras,
    pelo segmento da mercadoria (NCM, `segmentos_ncm.json`) comparado com a atividade (CNAE) da empresa; sem segmento,
    pela lista de revenda do Anexo IV. Devolve '' quando não há como sugerir."""
    c = re.sub(r"\D", "", cfop or "")
    if CFOP_TRANSFERENCIA.match(c):
        return "transferencia", f"CFOP {c} do fornecedor é de transferência"
    if CFOP_DEVOLUCAO.match(c):
        return "devolucao", f"CFOP {c} do fornecedor é de devolução"
    if CFOP_REMESSA.match(c):
        return "remessa", f"CFOP {c} do fornecedor é de remessa"
    cnaes = perfil.cnaes
    if not cnaes:
        return "", "CNAEs da empresa não cadastrados"
    pelo_segmento = _pelo_segmento(cnaes, item_st, ncm)
    if pelo_segmento is not None:
        return pelo_segmento

    def comercio(c): return bool(re.match(r"^4[567]", c))

    def industria(c): return bool(re.match(r"^(1\d|2\d|3[0-3])", c))

    if item_st is None:
        if any(industria(c) for c in cnaes[:1]):
            return "industrializacao", "CNAE principal de indústria"
        if any(comercio(c) or industria(c) for c in cnaes):
            return "", "Empresa com CNAE de comércio ou indústria: pode ser revenda ou insumo"
        return "uso_consumo", "Empresa sem CNAE de comércio ou indústria"
    t = comercio_por_item()
    lista = [*t["geral"], *(t["itens"].get(item_st) or [])]

    def bate(c): return any(c.startswith(p) for p in lista)

    if bate(cnaes[0]):
        return "revenda", f"CNAE principal {cnaes[0]} é do comércio desta mercadoria"
    sec = next((c for c in cnaes[1:] if bate(c)), None)
    if sec:
        return "", f"Só o CNAE secundário {sec} é do comércio desta mercadoria"
    if item_st not in t["itens"] and any(comercio(c) for c in cnaes):
        return "", f"Não há lista de CNAEs para o item {item_st} do Anexo IV"
    return "uso_consumo", "Nenhum CNAE da empresa é do comércio desta mercadoria"


def _origem_prevista(nota: Nota, r: Regra, perfil: Perfil) -> bool | None:
    if interna(nota, perfil) or r.origem is None:
        return True
    if r.origem.ilegivel:
        return None
    return nota.emitente_uf in r.origem.so if r.origem.so else nota.emitente_uf not in r.origem.exceto


def _em_duvida(i: Item) -> bool:
    m = parametros()["mercadoriasEmDuvida"]
    return re.sub(r"\D", "", i.cest) in m["cest"] or i.ncm in m["ncm"]


def _parte_fcp(devido: Decimal, i: Item, valor: Decimal) -> Decimal:
    return min(valor, max(ZERO, centavos(devido - i.v_fcp_st)))


def _st_destacada(i: Item) -> dict:
    """Como a ST aparece no item: destacada nesta nota, recolhida antes (CST 60/CSOSN 500) ou nenhuma."""
    if i.v_st > 0:
        return {"tipo": "destacada", "valor": centavos(i.v_st), "fcp": centavos(i.v_fcp_st),
                "texto": f"ST destacada pelo fornecedor: {reais(i.v_st)}"}
    if i.cst in SUBSTITUIDO or i.v_st_retido > 0:
        return {"tipo": "retida_antes", "valor": centavos(i.v_st_retido), "fcp": ZERO,
                "texto": "ST recolhida antes (CST 60 / CSOSN 500)"}
    return {"tipo": "nenhuma", "valor": ZERO, "fcp": ZERO, "texto": "Sem ST na nota"}


def _nao_compra(nota: Nota, i: Item) -> bool:
    return nota.finalidade != "1" or bool(CFOP_NAO_COMPRA.match(i.cfop))


def decidir_st(nota: Nota, i: Item, achado: Achado | None, regra: Regra | None, dest: str, perfil: Perfil,
               ajuste: Ajuste, forcado: bool) -> Decisao:
    if nota.finalidade == "4" or dest == "devolucao":
        return _nao("Nota de devolução")
    if interna(nota, perfil) and not forcado:
        return _nao("Compra dentro do DF: a ST na entrada é só da mercadoria de outro estado")
    if regra is None and _em_duvida(i):
        return _conferir("O portal da Receita do DF ainda traz esta mercadoria na ST, mas a tabela não. Confira o Decreto 49.767/2026")
    if regra is None:
        if i.v_st > 0:
            return _conferir("Fora da lista de ST do DF, mas o fornecedor destacou ST. Pode ter saído pelo Decreto 49.767/2026")
        return _nao("A mercadoria não está na lista de ST do DF")
    if regra.item == "4" and i.cst in MONOFASICO:
        return _nao("Combustível monofásico")
    if i.cst in SUBSTITUIDO:
        return _nao("ST já recolhida antes (CST 60 / CSOSN 500): nada a recolher")
    prevista = _origem_prevista(nota, regra, perfil)
    if prevista is False and not forcado:
        return _nao(f"A regra não vale para mercadoria vinda de {nota.emitente_uf}")
    if not forcado:
        if dest in PARA_DIFAL:
            return _nao("Mercadoria para uso, consumo ou ativo: vai para o DIFAL")
        if dest == "industrializacao":
            return _nao("Matéria-prima ou insumo da produção: a ST não se aplica a mercadoria empregada na industrialização (Conv. ICMS 142/2018)")
        if dest in ("remessa", "transferencia", "outros"):
            return _conferir(f"{DESTINACOES[dest]}: confira se cabe ST nesta operação")
    if prevista is None:
        return _conferir(f"Não foi possível interpretar a origem prevista na regra (\"{regra.origem_texto}\")")

    c = calcular_st(nota, i, regra, perfil, ajuste)
    if isinstance(c, str):
        return _conferir(c)
    diferenca = centavos(c["devida"] - i.v_st)
    if igual(c["devida"], i.v_st):
        if i.v_st > 0:
            return _nao("ST destacada pelo fornecedor e o valor confere: não precisa recolher", c)
        return _nao("Sem diferença de ST", c)
    if diferenca < 0:
        return _conferir(f"O fornecedor destacou {reais(-diferenca)} de ST a mais que o calculado", calculo=c)
    fcp = _parte_fcp(c["fcp_devido"], i, diferenca)
    falta = "Fornecedor destacou ST a menos: falta o complemento" if i.v_st > 0 else "Fornecedor não destacou a ST"
    if _nao_compra(nota, i):
        return _conferir(f"{falta}, mas a nota não é de compra comum (CFOP {i.cfop})", diferenca, fcp, c)
    return Decisao("sim", diferenca, fcp, falta, c)


def decidir_difal(nota: Nota, i: Item, dest: str, perfil: Perfil, ajuste: Ajuste, forcado: bool) -> Decisao:
    if nota.finalidade == "4" or dest == "devolucao":
        return _nao("Nota de devolução")
    if interna(nota, perfil):
        return _nao("Compra dentro do DF")
    if nota.ind_ie_dest and nota.ind_ie_dest != "1":
        return _nao("Nota sem inscrição estadual do destinatário: o DIFAL é do remetente (EC 87/2015)")
    if not forcado:
        if dest == "revenda":
            return _nao("Mercadoria para revenda")
        if dest == "industrializacao":
            return _nao("Matéria-prima ou insumo da produção: não há DIFAL")
        if dest in ("remessa", "transferencia", "outros"):
            return _conferir(f"{DESTINACOES[dest]}: confira se cabe DIFAL nesta operação")
    if perfil.simples:
        return _conferir("Empresa do Simples Nacional tem regra própria de DIFAL (Lei 5.558/2015). Calcule à mão")
    if i.cst in MONOFASICO:
        return _conferir("Combustível monofásico: confirme se cabe DIFAL")

    c = calcular_difal(nota, i, perfil, ajuste)
    valor = centavos(c["difal"] - i.v_st)
    if c["difal"] > 0 and igual(c["difal"], i.v_st):
        return _nao("A ST destacada pelo fornecedor já cobre o DIFAL", c)
    if valor < 0:
        return _conferir(f"O fornecedor destacou {reais(-valor)} de ST acima do DIFAL calculado", calculo=c)
    if valor == 0:
        return _nao("Não há diferença de alíquota", c)
    fcp = _parte_fcp(c["fcp_devido"], i, valor)
    if i.cst in SUBSTITUIDO:
        return _conferir("Mercadoria com ST recolhida antes: confira se o DIFAL entrou nela", valor, fcp, c)
    if _nao_compra(nota, i):
        return _conferir(f"A nota não é de compra comum (CFOP {i.cfop})", valor, fcp, c)
    motivo = ("Uso, consumo ou ativo: falta a diferença além da ST já destacada" if i.v_st > 0
              else "Compra de outro estado para uso, consumo ou ativo")
    return Decisao("sim", valor, fcp, motivo, c)


def decidir_antecipacao(nota: Nota, i: Item, regra_aplicavel: bool, dest: str, perfil: Perfil, ajuste: Ajuste,
                        forcado: bool) -> Decisao:
    if nota.finalidade == "4" or dest == "devolucao":
        return _nao("Nota de devolução")
    if interna(nota, perfil):
        return _nao("Compra dentro do DF")
    if not forcado:
        if not perfil.antecipacao:
            return _nao("A empresa não está marcada como sujeita à antecipação parcial")
        if dest != "revenda":
            return _nao("Só a mercadoria para revenda tem antecipação parcial")
        if regra_aplicavel or i.v_st > 0 or i.cst in SUBSTITUIDO:
            return _nao("Mercadoria com ST: a antecipação parcial não se aplica")
    c = calcular_antecipacao(nota, i, perfil, ajuste)
    if c["devida"] == 0:
        return _nao("Não há diferença de alíquota", c)
    if perfil.simples:
        return _conferir("Empresa do Simples Nacional: confira a regra da antecipação", c["devida"], c["fcp_devido"], c)
    if _nao_compra(nota, i):
        return _conferir(f"A nota não é de compra comum (CFOP {i.cfop})", c["devida"], c["fcp_devido"], c)
    return Decisao("sim", c["devida"], c["fcp_devido"], "Compra de outro estado para revenda", c)


@dataclass
class ResultadoItem:
    item: Item
    destinacao: str
    destinacao_origem: str  # item|nota|''
    sugestao: str
    motivo_sugestao: str
    regra: Regra | None
    achou_por: str
    possiveis: list[Regra]
    st_na_nota: dict
    st: Decisao
    difal: Decisao
    antecipacao: Decisao
    avisos: list[str] = field(default_factory=list)


def analisar_item(nota: Nota, i: Item, perfil: Perfil, destinacao_nota: str | None, ajuste: Ajuste | None) -> ResultadoItem:
    ajuste = ajuste or Ajuste()
    achado = achar(i.ncm, i.cest)
    regra = achado.regra if achado else None
    if ajuste.regra_id and achado:
        regra = next((r for r in achado.possiveis if r.id == ajuste.regra_id), regra)
    if ajuste.regra_id and not achado:
        from app.icms.regras import por_id
        regra = por_id(ajuste.regra_id)
    sugestao, motivo_sug = finalidade_sugerida(perfil, regra.item if regra else None, i.cfop, i.ncm)
    dest = ajuste.destinacao or destinacao_nota or ""
    origem = "item" if ajuste.destinacao else "nota" if destinacao_nota else ""
    avisos = list(achado.avisos) if achado else []
    if regra and regra.item == "28":
        avisos.append("Autopeças: a regra só vale para peça de uso automotivo.")
    if regra and regra.obs:
        avisos.append(regra.obs)
    if nota.emitente_simples and regra and not interna(nota, perfil):
        avisos.append("Fornecedor do Simples Nacional: a ST usa a MVA das operações internas (RICMS-DF, art. 321-H, § 4º).")
    st_na_nota = _st_destacada(i)

    if not dest:
        pend = Decisao("conferir", motivo="Falta o manifesto: marque a destinação da mercadoria")
        return ResultadoItem(i, "", "", sugestao, motivo_sug, regra, achado.por if achado else "",
                             achado.possiveis if achado else [], st_na_nota, pend, pend, pend, avisos)

    t = ajuste.tratamento
    if t == "nenhum":
        n = _nao("Marcado como nada a recolher")
        st, difal, ant = n, n, n
    else:
        st = decidir_st(nota, i, achado, regra, dest, perfil, ajuste, forcado=t == "st") if t in ("auto", "st") else _nao("Tributação escolhida no item")
        difal = decidir_difal(nota, i, dest, perfil, ajuste, forcado=t == "difal") if t in ("auto", "difal") else _nao("Tributação escolhida no item")
        aplicavel = bool(regra) and _origem_prevista(nota, regra, perfil) is not False
        ant = (decidir_antecipacao(nota, i, aplicavel, dest, perfil, ajuste, forcado=t == "antecipacao")
               if t in ("auto", "antecipacao") else _nao("Tributação escolhida no item"))
        if t == "st" and regra is None:
            st = _conferir("Sem regra de ST na tabela para este NCM ou CEST: escolha a regra ou informe a MVA")
            if ajuste.mva is not None:
                livre = Regra(id="manual", item="0", grupo="", linha="", cest=[], ncm=[], descricao="MVA informada no item",
                              tipo_base="MVA", mva_original=ajuste.mva, mva_int_ind=None, mva_int_atac=None,
                              mva_inter_12=None, mva_inter_7=None, mva_inter_4=None, origem=None, origem_texto="",
                              aliquota_interna=None, fcp=ZERO, obs="", titulo_item="", base_legal="")
                st = decidir_st(nota, i, achado, livre, dest, perfil, ajuste, forcado=True)
    return ResultadoItem(i, dest, origem, sugestao, motivo_sug, regra, achado.por if achado else "",
                         achado.possiveis if achado else [], st_na_nota, st, difal, ant, avisos)
