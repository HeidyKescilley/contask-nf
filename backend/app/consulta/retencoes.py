"""Consulta de retenções na fonte de um serviço (tomador pessoa jurídica), pelo item da LC 116.

Federais:
- IRRF 1,5%: serviços profissionais (RIR/2018, art. 714) e 1%: limpeza, conservação, segurança, vigilância e
  locação de mão de obra (RIR/2018, art. 716).
- PIS/COFINS/CSLL (CSRF) 4,65% (Lei 10.833/2003, art. 30): limpeza, conservação, manutenção, segurança,
  vigilância, transporte de valores, locação de mão de obra, assessoria creditícia, mercadológica, gestão de
  crédito, seleção de riscos, administração de contas a pagar e a receber e serviços profissionais. Retenção de
  até R$ 10,00 dispensada (art. 31, § 3º). A partir de 2027 PIS e COFINS deixam de existir (EC 132/2023,
  art. 126, II): fica só a CSLL de 1%.
- INSS 11% (Lei 8.212/1991, art. 31; IN RFB 2.110/2022, arts. 110 a 112): só quando o serviço é prestado por
  cessão de mão de obra ou empreitada.
- Optante do Simples Nacional não sofre IRRF nem CSRF; o INSS só é retido nas atividades do Anexo IV
  (LC 123/2006, art. 18, § 5º-C).

ISS (LC 116/2003): o tomador pessoa jurídica é o responsável nos subitens do art. 6º, § 2º, II, e o imposto é
devido no local da execução nos casos do art. 3º. A lei do município pode ampliar a retenção.

É orientação: a obrigação concreta depende do contrato, do município e da situação das partes.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.consulta import tributaria

# Serviços profissionais (RIR/2018, art. 714, § 1º): IRRF 1,5% e CSRF
PROFISSIONAIS = {
    "1.01": "programação e análise de sistemas", "1.02": "programação", "2.01": "pesquisa em geral",
    "4.01": "medicina (exceto hospitais e clínicas com internação)", "4.02": "análises clínicas, radiologia e radioterapia",
    "4.08": "fisioterapia, fonoaudiologia e terapia ocupacional", "4.10": "nutricionismo e dietética",
    "4.12": "odontologia", "4.14": "prótese", "4.15": "psicanálise", "4.16": "psicologia", "5.01": "veterinária",
    "7.01": "engenharia, arquitetura, geologia e urbanismo", "7.03": "elaboração de projetos",
    "8.01": "ensino e treinamento", "8.02": "ensino e treinamento", "17.01": "assessoria e consultoria",
    "17.03": "planejamento", "17.10": "organização de feiras, congressos, seminários e congêneres",
    "17.12": "administração de bens ou negócios", "17.13": "leilão", "17.14": "advocacia", "17.16": "auditoria",
    "17.18": "cálculo em geral", "17.19": "contabilidade", "17.20": "economia e consultoria",
    "17.21": "estatística", "27.01": "assistência social", "28.01": "avaliação e perícia",
    "30.01": "biologia, biomedicina e química", "32.01": "desenho técnico", "33.01": "serviço de despachante",
    "35.01": "relações públicas",
}
# IRRF 1% (RIR/2018, art. 716)
IR_UM = {"7.10": "limpeza e conservação", "11.02": "segurança e vigilância", "17.05": "locação de mão de obra"}
# CSRF além dos profissionais (Lei 10.833/2003, art. 30)
CSRF_OUTROS = {"7.05": "conservação e manutenção", "7.10": "limpeza e conservação", "11.02": "segurança e vigilância",
               "14.01": "manutenção", "17.05": "locação de mão de obra", "17.23": "assessoria creditícia e gestão de crédito"}
# INSS 11% quando há cessão de mão de obra ou empreitada (IN RFB 2.110/2022, arts. 111 e 112)
INSS = {"7.02": "construção civil (empreitada)", "7.04": "demolição", "7.05": "reparação e reforma de edificações",
        "7.09": "coleta de lixo", "7.10": "limpeza, conservação e zeladoria", "7.11": "jardinagem e conservação",
        "7.17": "escoramento e contenção de encostas", "7.19": "acompanhamento de obras", "8.02": "treinamento e ensino",
        "11.02": "vigilância e segurança", "14.01": "manutenção de máquinas e equipamentos",
        "14.06": "montagem", "17.02": "digitação, secretaria e expediente", "17.05": "locação de mão de obra",
        "17.22": "cobrança"}
# Anexo IV do Simples: as únicas atividades do Simples com retenção de INSS
INSS_SIMPLES = {"7.02", "7.04", "7.05", "7.10", "7.11", "7.17", "7.19", "11.02", "17.14"}
# ISS: responsabilidade do tomador PJ (LC 116/2003, art. 6º, § 2º, II)
ISS_TOMADOR = {"3.05", "7.02", "7.04", "7.05", "7.09", "7.10", "7.12", "7.16", "7.17", "7.19", "11.02", "17.05", "17.10"}
# ISS devido no local da execução / do tomador (LC 116/2003, art. 3º)
ISS_LOCAL = {
    "3.05": "da instalação das estruturas", "7.02": "da execução da obra", "7.19": "da execução da obra",
    "7.04": "da demolição", "7.05": "da obra", "7.09": "da execução da coleta", "7.10": "da execução da limpeza",
    "7.11": "da execução da decoração e jardinagem", "7.12": "do controle e tratamento do efluente",
    "7.16": "do florestamento e reflorestamento", "7.17": "da execução do escoramento", "7.18": "da limpeza e dragagem",
    "11.01": "onde o bem estiver guardado", "11.02": "dos bens ou pessoas vigiados", "11.04": "do armazenamento",
    "17.05": "do estabelecimento do tomador da mão de obra", "17.10": "da feira, exposição ou congresso",
    "4.22": "do domicílio do tomador", "4.23": "do domicílio do tomador", "5.09": "do domicílio do tomador",
    "15.01": "do domicílio do tomador", "10.04": "do domicílio do tomador", "15.09": "do domicílio do tomador",
}
DISPENSA_CSRF = Decimal("10.00")


def _local_iss(item: str) -> str | None:
    g = item.split(".")[0]
    if item in ISS_LOCAL:
        return ISS_LOCAL[item]
    if g == "12" and item != "12.13":
        return "da execução do evento ou diversão"
    if g == "16":
        return "onde o transporte é executado"
    if g == "20":
        return "do porto, aeroporto ou terminal"
    return None


def _r(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _linha(tributo: str, aliquota: Decimal | None, situacao: str, motivo: str, base_legal: str,
           valor: Decimal | None) -> dict:
    retido = _r(valor * aliquota / 100) if valor is not None and aliquota is not None and situacao != "nao" else None
    return {"tributo": tributo, "aliquota": float(aliquota) if aliquota is not None else None, "situacao": situacao,
            "motivo": motivo, "base_legal": base_legal, "valor": float(retido) if retido is not None else None}


def avaliar(item: str, valor: Decimal | None = None, simples: bool = False, ano: int | None = None,
            aliquota_iss: Decimal | None = None) -> dict:
    """Retenções de um item (formato 17.19). situacao: sim | depende | nao."""
    ano = ano or date.today().year
    linhas: list[dict] = []
    prof, ir1 = PROFISSIONAIS.get(item), IR_UM.get(item)
    # IRRF
    if simples and (prof or ir1):
        linhas.append(_linha("IRRF", Decimal("1.5") if prof else Decimal("1"), "nao",
                             "Prestador do Simples Nacional não sofre retenção de IRRF.", "IN RFB 765/2007", valor))
    elif prof:
        linhas.append(_linha("IRRF", Decimal("1.5"), "sim", f"Serviço profissional ({prof}).", "RIR/2018, art. 714", valor))
    elif ir1:
        linhas.append(_linha("IRRF", Decimal("1"), "sim", f"Serviço de {ir1}.", "RIR/2018, art. 716", valor))
    else:
        linhas.append(_linha("IRRF", None, "nao", "Serviço fora das listas de retenção de IRRF.", "RIR/2018, arts. 714 a 716", valor))
    # CSRF
    csrf = prof or CSRF_OUTROS.get(item)
    partes = [("PIS", Decimal("0.65")), ("COFINS", Decimal("3")), ("CSLL", Decimal("1"))] if ano < 2027 else [("CSLL", Decimal("1"))]
    nota_2027 = "" if ano < 2027 else " Desde 2027 PIS e COFINS deixaram de existir (EC 132/2023, art. 126): só a CSLL é retida."
    for nome, aliq in partes:
        if simples and csrf:
            linhas.append(_linha(nome, aliq, "nao", "Prestador do Simples Nacional não sofre esta retenção.",
                                 "IN SRF 459/2004, art. 3º", valor))
        elif csrf:
            linhas.append(_linha(nome, aliq, "sim", f"Serviço de {csrf}.{nota_2027}", "Lei 10.833/2003, art. 30", valor))
        else:
            linhas.append(_linha(nome, None, "nao", "Serviço fora da lista do art. 30.", "Lei 10.833/2003, art. 30", valor))
    total_csrf = sum((Decimal(str(x["valor"])) for x in linhas if x["tributo"] in ("PIS", "COFINS", "CSLL") and x["valor"]),
                     Decimal("0"))
    dispensa = csrf and not simples and valor is not None and 0 < total_csrf <= DISPENSA_CSRF
    if dispensa:
        for x in linhas:
            if x["tributo"] in ("PIS", "COFINS", "CSLL"):
                x["situacao"], x["valor"] = "nao", 0.0
                x["motivo"] = ("Retenção somada de até R$ 10,00 é dispensada (seria R$ " + f"{total_csrf:.2f}".replace(".", ",") + ").")
                x["base_legal"] = "Lei 10.833/2003, art. 31, § 3º"
    # INSS
    inss = INSS.get(item)
    if inss and simples and item not in INSS_SIMPLES:
        linhas.append(_linha("INSS", Decimal("11"), "nao", "No Simples, só as atividades do Anexo IV sofrem retenção de INSS.",
                             "LC 123/2006, art. 18, § 5º-C", valor))
    elif inss:
        linhas.append(_linha("INSS", Decimal("11"), "depende",
                             f"{inss[0].upper()}{inss[1:]}: retém 11% se o serviço for prestado por cessão de mão de obra "
                             "ou empreitada (a base pode ter dedução de materiais e equipamentos).",
                             "Lei 8.212/1991, art. 31; IN RFB 2.110/2022, arts. 110 a 112", valor))
    else:
        linhas.append(_linha("INSS", None, "nao", "Serviço fora das listas de cessão de mão de obra e empreitada.",
                             "IN RFB 2.110/2022, arts. 111 e 112", valor))
    # ISS
    local = _local_iss(item)
    if item in ISS_TOMADOR:
        iss = _linha("ISS", aliquota_iss, "sim", "O tomador pessoa jurídica é o responsável pelo ISS deste serviço"
                     + (" (no Simples, pela alíquota efetiva informada na nota)." if simples else "."),
                     "LC 116/2003, art. 6º, § 2º, II", valor)
    else:
        iss = _linha("ISS", aliquota_iss, "depende", "A LC 116 não obriga a retenção deste serviço, mas a lei do município "
                     "do tomador pode exigir (ex.: tomador de fora do município, órgão público, prestador sem cadastro).",
                     "LC 116/2003, art. 6º, caput", valor)
    linhas.append(iss)
    retido = sum((Decimal(str(x["valor"])) for x in linhas if x["situacao"] == "sim" and x["valor"]), Decimal("0"))
    return {
        "item": item, "ano": ano, "simples": simples, "linhas": linhas,
        "iss_local": (f"O ISS é devido no município {local} (LC 116/2003, art. 3º)." if local
                      else "O ISS é devido no município do estabelecimento do prestador (LC 116/2003, art. 3º, caput)."),
        "valor": float(valor) if valor is not None else None,
        "total_retido": float(_r(retido)) if valor is not None else None,
        "liquido": float(_r(valor - retido)) if valor is not None else None,
        "observacoes": [
            "Vale para tomador pessoa jurídica. Órgão público federal retém pela IN RFB 1.234/2012, com outras alíquotas.",
            "IRRF abaixo de R$ 10,00 não é recolhido no mês: acumula para o próximo DARF.",
        ],
    }


def consultar(q: str, valor: Decimal | None = None, simples: bool = False, dia: date | None = None,
              aliquota_iss: Decimal | None = None) -> dict:
    dia = dia or date.today()
    d = tributaria.base()
    itens = tributaria._buscar_itens(d, q)
    saida = []
    for item in itens:
        chave = ".".join(item.split(".")[:2])  # 99.03.01 -> 99.03 (sem retenção nas listas)
        saida.append({"item": tributaria._item_fmt(item), "descricao": d["lc116"].get(item),
                      "ano_atual": avaliar(chave, valor, simples, dia.year, aliquota_iss),
                      "ano_seguinte": avaliar(chave, valor, simples, dia.year + 1, aliquota_iss)})
    return {"consulta": q, "interpretado_como": tributaria.interpretar(q)[0], "data": dia.isoformat(), "itens": saida}
