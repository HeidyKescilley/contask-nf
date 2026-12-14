"""Relatório do fechamento do mês (PDF e planilha), com todas as empresas do escritório."""
from __future__ import annotations

import io
from datetime import datetime, timezone

from reportlab.platypus import Spacer

from app.relatorios import estilo as e

SITUACAO = {"pendente": ("Com pendência", "erro"), "conferir": ("Conferir", "alerta"), "pronta": ("Pronta", "marca"),
            "concluida": ("Concluída", "ok"), "mudou": ("Mudou depois", "alerta")}


def _mes(d: dict) -> str:
    return f"{d['mes'][5:]}/{d['mes'][:4]}"


def _falta(i: dict) -> str:
    textos = [x["texto"] for x in i["pendencias"] if x["nivel"] != "info"]
    if i["fechamento"] and i["fechamento"]["mudancas"]:
        textos.insert(0, f"Depois de concluída: {', '.join(i['fechamento']['mudancas'])}.")
    return " ".join(textos)


def pdf(d: dict, escritorio: str) -> bytes:
    t, c = d["totais"], d["contagem"]
    linhas = []
    for i in d["empresas"]:
        r = i["tomadas"]["retencoes"]
        linhas.append([
            e.duas_linhas(i["razao_social"], e.documento(i["cnpj"])),
            e.duas_linhas(e.moeda(i["prestadas"]["valor"] or None), f"{i['prestadas']['quantidade']} nota(s)"),
            e.duas_linhas(e.moeda(i["tomadas"]["valor"] or None), f"{i['tomadas']['quantidade']} nota(s)"),
            *[e.moeda(r[k] or None) for k in ("iss", "irrf", "crf", "inss")],
            e.Selo(*SITUACAO[i["situacao"]]), _falta(i) or "—"])
    r = t["tomadas"]["retencoes"]
    total = [f"{c['total']} empresa(s)", e.moeda(t["prestadas"]["valor"]), e.moeda(t["tomadas"]["valor"]),
             *[e.moeda(r[k]) for k in ("iss", "irrf", "crf", "inss")], "", ""]
    corpo = [
        e.Cartoes([
            ("Concluídas", f"{c['concluida']} de {c['total']}", f"{c['mudou']} mudaram depois", "ok"),
            ("Com pendência", str(c["pendente"]), f"mais {c['conferir']} para conferir", "erro"),
            ("Serviços prestados", e.moeda(t["prestadas"]["valor"]),
             f"{e.inteiro(t['prestadas']['quantidade'])} notas autorizadas", "marca"),
            ("Serviços tomados", e.moeda(t["tomadas"]["valor"]), f"{e.inteiro(t['tomadas']['quantidade'])} notas autorizadas", "marca"),
            ("Retido nos tomados", e.moeda(sum(r.values())), "ISS e retenções federais", "alerta")]),
        Spacer(1, 6),
        e.tabela(["Empresa", "Prestados", "Tomados", "ISS retido", "IRRF", "PIS, COFINS e CSLL", "INSS", "Situação", "O que falta"],
                 linhas, [5.2, 2.4, 2.4, 1.9, 1.9, 2.1, 1.9, 2.2, 6.2], direita={3, 4, 5, 6}, total=total),
        Spacer(1, 6),
        e.p("Retenções dos serviços tomados, como destacadas nas notas com competência no mês. O IRRF e a retenção de PIS, "
            "COFINS e CSLL dependem também da data do pagamento: confira antes de gerar as guias.", e.APOIO)]
    return e.montar(corpo, titulo="Fechamento do mês", quem=escritorio, periodo=f"Competência {_mes(d)}",
                    gerado_em=datetime.now(timezone.utc))


CABECALHO = [
    ("Empresa", 42), ("CNPJ", 19), ("Situação", 15),
    ("Prestadas (qtd.)", 11), ("Prestadas (valor)", 16), ("Prestadas canceladas", 12), ("ISS das prestadas", 15),
    ("ISS retido (sofrido)", 15), ("IRRF (sofrido)", 14), ("PIS/COFINS/CSLL (sofrido)", 17), ("INSS (sofrido)", 14),
    ("Tomadas (qtd.)", 11), ("Tomadas (valor)", 16), ("Tomadas canceladas", 12), ("ISS retido nas tomadas", 15),
    ("IRRF nas tomadas", 14), ("PIS/COFINS/CSLL nas tomadas", 17), ("INSS nas tomadas", 14),
    ("NF-e de entrada (qtd.)", 11), ("NF-e de entrada (valor)", 16),
    ("O que falta", 70), ("Concluída em", 17), ("Por", 22), ("Observação", 40),
]
COLUNAS_VALOR = (5, 7, 8, 9, 10, 11, 13, 15, 16, 17, 18, 20)


def _numeros(x: dict) -> list:
    p, t, n = x["prestadas"], x["tomadas"], x["entradas"]
    rs, rt = p["retencoes"], t["retencoes"]
    return [p["quantidade"], p["valor"], p["canceladas"], p["iss"], rs["iss"], rs["irrf"], rs["crf"], rs["inss"],
            t["quantidade"], t["valor"], t["canceladas"], rt["iss"], rt["irrf"], rt["crf"], rt["inss"],
            n["quantidade"], n["valor"]]


def xlsx(d: dict, escritorio: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Fechamento"
    ws.append([f"Fechamento de {_mes(d)} · {escritorio}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Valores das notas autorizadas com competência no mês. NF-e de entrada pela data de emissão."])
    ws.append([])
    ws.append([c for c, _ in CABECALHO])
    for c in ws[4]:
        c.font, c.fill = Font(bold=True), PatternFill("solid", start_color="FFE8EEFD")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for i in d["empresas"]:
        f = i["fechamento"] or {}
        quando = f.get("concluido_em")
        ws.append([i["razao_social"], e.documento(i["cnpj"]), SITUACAO[i["situacao"]][0], *_numeros(i), _falta(i),
                   quando.astimezone(e.BRASILIA).replace(tzinfo=None) if quando else None, f.get("por"), f.get("observacao")])
        for col in (1, 23, 24):  # nome e observação são texto, mesmo que comecem com "="
            c = ws.cell(ws.max_row, col)
            if isinstance(c.value, str):
                c.data_type = "s"
        ws.cell(ws.max_row, 21).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(ws.max_row, 22).number_format = "dd/mm/yyyy hh:mm"
    ultima = ws.max_row
    ws.append([f"Total ({len(d['empresas'])})", None, None, *_numeros(d["totais"])])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for linha in range(5, ws.max_row + 1):
        for col in COLUNAS_VALOR:
            ws.cell(linha, col).number_format = '"R$" #,##0.00'
    for n, (_, w) in enumerate(CABECALHO, start=1):
        ws.column_dimensions[get_column_letter(n)].width = w
    ws.freeze_panes = "B5"
    ws.auto_filter.ref = f"A4:{get_column_letter(len(CABECALHO))}{max(ultima, 4)}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
