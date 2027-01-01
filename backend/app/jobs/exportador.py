"""Exportação: ZIP com XMLs (notas e, opcionalmente, eventos) + relatório XLSX ou PDF.

Estrutura do ZIP (a mesma para uma empresa ou várias; a pasta da empresa é "<número>-<nome>", ex.: 1001-Contelb):
    prestados/NFS-e/<empresa>/<chave>.xml
    prestados/NFS-e/<empresa>/PDF/<chave>.pdf    (opcional: DANFSe gerado do XML)
    tomados/NFS-e/<empresa>/<chave>.xml
    tomados/NFS-e/<empresa>/PDF/<chave>.pdf
    tomados/NF-e/<empresa>/<chave>.xml          (NF-e de entrada capturadas na SEFAZ)
    tomados/NF-e/<empresa>/<destinação>/<chave>.xml   (exportação de NF-e separada por destinação:
                                                 Revenda, Uso e consumo... e "Sem destinação" sem manifesto)
    prestados/NF-e/<empresa>/<chave>.xml        (NF-e de saída importadas: emitidas pela empresa fora do Contask)
    eventos/NF-e/<empresa>/<chave>_110111.xml   (cancelamento da NF-e de saída, quando importado)
    eventos/NFS-e/<empresa>/<chave>_<codigo>_<nsu>.xml   (opcional)
    relatorio.xlsx | relatorio.pdf              (uma empresa)
    relatorios/<empresa>.xlsx + resumo_empresas.xlsx   (várias empresas)

A prévia e o ZIP usam a MESMA seleção (selecionar_notas), então a quantidade bate por construção;
um XML ausente no disco (ou um PDF que não pôde ser gerado) é listado no relatório em vez de sumir em silêncio.
"""
from __future__ import annotations

import io
import logging
import os
import re
import threading
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, model_validator
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.notas import filtros_notas
from app.core.config import config
from app.fiscal.status import DESCRICOES
from app.models import DocumentoDfe, Empresa, EventoNota, Exportacao, IcmsManifesto, NfeEntrada, NfeSaida, Nota
from app.relatorios.estilo import BRASILIA
from .barramento import barramento
from .conferencia_issnet import ConferenciaIssnet
from .conferencia_issnet import conferir as conferir_issnet

log = logging.getLogger("contask.exportacao")

PAPEIS = {"prestados": ["prestada"], "tomados": ["tomada"], "ambos": ["prestada", "tomada"]}
PASTA = {"prestada": "prestados", "tomada": "tomados"}
ROTULO_STATUS = {"autorizada": "Autorizada", "cancelada": "Cancelada", "rejeitada": "Rejeitada"}


SEM_DESTINACAO = "Sem destinação"


class Filtros(BaseModel):
    # "nfse": só NFS-e; "nfe": só NF-e de entrada; "ambos": as exportações antigas, com as duas
    documento: Literal["nfse", "nfe", "ambos"] = "ambos"
    por_destinacao: bool = False  # NF-e em uma pasta por destinação (do manifesto da nota)
    tipo: Literal["prestados", "tomados", "ambos"] = "ambos"
    inicio: date | None = None
    fim: date | None = None
    campo_data: Literal["competencia", "emissao"] = "competencia"
    status: Literal["todas", "autorizada", "cancelada", "rejeitada"] = "autorizada"
    relatorio: Literal["xlsx", "pdf"] = "xlsx"
    incluir_xml: bool = True
    incluir_eventos: bool = False
    incluir_pdf: bool = False  # DANFSe de cada nota (o mesmo do botão PDF da nota)
    incluir_nfe: bool = True  # NF-e de entrada capturadas (vão em tomados/NF-e)
    # "todas": todas as empresas ativas; "selecionadas": as de `empresas` (ids); "empresa": só a da rota
    escopo: Literal["empresa", "todas", "selecionadas"] = "empresa"
    empresas: list[int] | None = None

    @model_validator(mode="after")
    def _periodo(self):
        if self.inicio and self.fim and self.inicio > self.fim:
            raise ValueError("A data inicial é maior que a final.")
        if self.escopo == "selecionadas" and not self.empresas:
            raise ValueError("Escolha ao menos uma empresa.")
        return self

    @property
    def varias(self) -> bool:
        return self.escopo != "empresa"

    @property
    def com_nfe(self) -> bool:
        if self.documento == "nfse":
            return False
        if self.documento == "nfe":
            return self.status != "rejeitada"
        return self.incluir_nfe and self.incluir_xml and self.tipo != "prestados" and self.status != "rejeitada"

    @property
    def com_nfe_saida(self) -> bool:
        """NF-e emitidas pela empresa (importadas): vão em prestados/NF-e."""
        if self.documento == "nfse" or self.status == "rejeitada" or self.tipo == "tomados":
            return False
        return self.documento == "nfe" or (self.incluir_nfe and self.incluir_xml)

    @property
    def com_nfse(self) -> bool:
        return self.documento != "nfe"

    def descricao(self) -> list[tuple[str, str]]:
        f = lambda d: d.strftime("%d/%m/%Y") if d else "—"  # noqa: E731
        empresas = {"todas": [("Empresas", "Todas as empresas ativas (uma pasta por empresa)")],
                    "selecionadas": [("Empresas", f"{len(self.empresas or [])} empresa(s) escolhida(s) (uma pasta por empresa)")]}
        if self.documento == "nfe":
            return empresas.get(self.escopo, []) + [
                ("Documento", {"tomados": "NF-e de entrada", "prestados": "NF-e de saída"}.get(self.tipo, "NF-e de entrada e de saída")),
                ("Período", f"{f(self.inicio)} a {f(self.fim)} (emissão)" if (self.inicio or self.fim) else "Todo o período"),
                ("Status", {"todas": "Todas (inclui canceladas)", "autorizada": "Autorizadas", "cancelada": "Canceladas",
                            "rejeitada": "Rejeitadas"}[self.status]),
                ("Pastas", "Uma pasta por destinação (Revenda, Uso e consumo...)" if self.por_destinacao else "Todas juntas"),
            ]
        doc = [("Documento", "NFS-e")] if self.documento == "nfse" else []
        return empresas.get(self.escopo, []) + doc + [
            ("Tipo", {"prestados": "Prestados (saídas)", "tomados": "Tomados (entradas)", "ambos": "Prestados e tomados"}[self.tipo]),
            ("Período", f"{f(self.inicio)} a {f(self.fim)}" if (self.inicio or self.fim) else "Todo o período"),
            ("Data usada", "Competência" if self.campo_data == "competencia" else "Emissão"),
            ("Status", {"todas": "Todas (inclui canceladas e rejeitadas)", "autorizada": "Autorizadas",
                        "cancelada": "Canceladas", "rejeitada": "Rejeitadas"}[self.status]),
            ("Conteúdo", ", ".join(x for x in ("XMLs das notas" if self.incluir_xml else "",
                                              "XMLs das NF-e de entrada" if self.com_nfe else "",
                                              "PDFs das notas (DANFSe)" if self.incluir_pdf else "",
                                              "XMLs dos eventos" if self.incluir_eventos else "") if x) or "Só o relatório"),
        ]


def selecionar_notas(db: Session, empresa_id: int, f: Filtros) -> list[Nota]:
    notas: list[Nota] = []
    if not f.com_nfse:
        return notas
    for papel in PAPEIS[f.tipo]:
        conds = filtros_notas(empresa_id, papel, None, f.inicio.isoformat() if f.inicio else None,
                              f.fim.isoformat() if f.fim else None, f.campo_data, None if f.status == "todas" else f.status)
        notas += db.scalars(select(Nota).where(and_(*conds)).order_by(Nota.data_emissao, Nota.id)).all()
    return notas


def selecionar_nfe(db: Session, empresa_id: int, f: Filtros) -> list[NfeEntrada]:
    """NF-e de entrada da empresa no período (pela data de emissão; NF-e não tem competência)."""
    if not f.com_nfe or (f.documento == "nfe" and f.tipo == "prestados"):
        return []
    conds = [NfeEntrada.empresa_id == empresa_id]
    if f.inicio:
        conds.append(NfeEntrada.data_emissao >= datetime.combine(f.inicio, datetime.min.time()))
    if f.fim:
        conds.append(NfeEntrada.data_emissao < datetime.combine(f.fim + timedelta(days=1), datetime.min.time()))
    if f.status in ("autorizada", "cancelada"):
        conds.append(NfeEntrada.situacao == f.status)
    return list(db.scalars(select(NfeEntrada).where(*conds).order_by(NfeEntrada.data_emissao, NfeEntrada.id)))


def selecionar_saidas(db: Session, empresa_id: int, f: Filtros) -> list[NfeSaida]:
    """NF-e de saída importadas da empresa no período (pela data de emissão)."""
    if not f.com_nfe_saida:
        return []
    conds = [NfeSaida.empresa_id == empresa_id]
    if f.inicio:
        conds.append(NfeSaida.data_emissao >= datetime.combine(f.inicio, datetime.min.time()))
    if f.fim:
        conds.append(NfeSaida.data_emissao < datetime.combine(f.fim + timedelta(days=1), datetime.min.time()))
    if f.status in ("autorizada", "cancelada"):
        conds.append(NfeSaida.situacao == f.status)
    return list(db.scalars(select(NfeSaida).where(*conds).order_by(NfeSaida.data_emissao, NfeSaida.id)))


def pasta_destinacao(rotulo: str) -> str:
    """Nome da pasta da destinação, sem acento (abre igual em qualquer descompactador)."""
    t = unicodedata.normalize("NFKD", rotulo).encode("ascii", "ignore").decode()
    return _PROIBIDOS.sub(" ", t).strip() or "Outros"


def destinacoes_nfe(db: Session, nfes: list[NfeEntrada]) -> dict[int, str]:
    """Rótulo da destinação de cada NF-e (pelo manifesto interno da nota); sem manifesto, "Sem destinação"."""
    from app.icms.calculo import DESTINACOES
    ids = [n.id for n in nfes]
    achadas: dict[int, str] = {}
    for i in range(0, len(ids), 900):
        for m in db.scalars(select(IcmsManifesto).where(IcmsManifesto.nfe_entrada_id.in_(ids[i:i + 900]))):
            achadas[m.nfe_entrada_id] = DESTINACOES.get(m.destinacao, "Outros")
    return {n.id: achadas.get(n.id, SEM_DESTINACAO) for n in nfes}


def contar_destinacoes(rotulos: dict[int, str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rotulos.values():
        out[r] = out.get(r, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (kv[0] == SEM_DESTINACAO, -kv[1], kv[0])))


def selecionar_eventos(db: Session, empresa_id: int, chaves: set[str]) -> list[EventoNota]:
    if not chaves:
        return []
    saida = []
    lista = list(chaves)
    for i in range(0, len(lista), 900):  # limite de parâmetros do SQLite
        saida += db.scalars(select(EventoNota).where(EventoNota.empresa_id == empresa_id,
                                                     EventoNota.chave.in_(lista[i:i + 900]))).all()
    return sorted(saida, key=lambda e: (e.chave, e.nsu or 0))


def empresas_do_escopo(db: Session, empresa_id: int, f: Filtros) -> list[Empresa]:
    e = db.get(Empresa, empresa_id)
    if e is None:
        return []
    if f.escopo == "todas":
        return list(db.scalars(select(Empresa).where(Empresa.ativa, Empresa.escritorio_id == e.escritorio_id)
                               .order_by(Empresa.razao_social)))
    if f.escopo == "selecionadas":  # só as do mesmo escritório (a rota também confere)
        return list(db.scalars(select(Empresa).where(Empresa.id.in_(f.empresas or []), Empresa.escritorio_id == e.escritorio_id)
                               .order_by(Empresa.razao_social)))
    return [e]


def tem_danfse(n: Nota) -> bool:
    """O DANFSe nacional não se aplica às notas municipais importadas do padrão ABRASF."""
    return n.origem != "importada_abrasf"


def _previa_empresa(db: Session, empresa_id: int, f: Filtros) -> dict:
    notas = selecionar_notas(db, empresa_id, f)
    por_status = {s: {"quantidade": 0, "valor": Decimal("0.00")} for s in ROTULO_STATUS}
    for n in notas:
        por_status[n.status]["quantidade"] += 1
        por_status[n.status]["valor"] += n.valor_servico or Decimal(0)
    eventos = len(selecionar_eventos(db, empresa_id, {n.chave for n in notas})) if f.incluir_eventos else 0
    nfes = selecionar_nfe(db, empresa_id, f)
    saidas = len(selecionar_saidas(db, empresa_id, f))
    nfe = len(nfes) + saidas
    return {
        "nfe_saidas": saidas,
        "destinacoes": contar_destinacoes(destinacoes_nfe(db, nfes)) if f.documento == "nfe" else {},
        "total": len(notas),
        "nfe": nfe,
        "prestadas": sum(1 for n in notas if n.papel == "prestada"),
        "tomadas": sum(1 for n in notas if n.papel == "tomada"),
        "por_status": por_status,
        "eventos": eventos,
        "arquivos_xml": (len(notas) if f.incluir_xml else 0) + eventos + nfe,  # NF-e sempre leva o XML
        "arquivos_pdf": sum(1 for n in notas if tem_danfse(n)) if f.incluir_pdf else 0,
    }


def previa(db: Session, empresa_id: int, f: Filtros) -> dict:
    """Prévia da empresa ou, no escopo "todas", a soma de todas + o detalhe por empresa."""
    if not f.varias:
        return _previa_empresa(db, empresa_id, f)
    total = {"total": 0, "nfe": 0, "nfe_saidas": 0, "prestadas": 0, "tomadas": 0, "eventos": 0, "arquivos_xml": 0, "arquivos_pdf": 0,
             "por_status": {s: {"quantidade": 0, "valor": Decimal("0.00")} for s in ROTULO_STATUS}, "empresas": [],
             "destinacoes": {}}
    for e in empresas_do_escopo(db, empresa_id, f):
        p = _previa_empresa(db, e.id, f)
        for k in ("total", "nfe", "nfe_saidas", "prestadas", "tomadas", "eventos", "arquivos_xml", "arquivos_pdf"):
            total[k] += p[k]
        for d, q in p["destinacoes"].items():
            total["destinacoes"][d] = total["destinacoes"].get(d, 0) + q
        for st, v in p["por_status"].items():
            total["por_status"][st]["quantidade"] += v["quantidade"]
            total["por_status"][st]["valor"] += v["valor"]
        total["empresas"].append({"id": e.id, "cnpj": e.cnpj, "numero": e.numero, "nome": e.apelido or e.razao_social,
                                  "pasta": pasta_empresa(e), "total": p["total"], "nfe": p["nfe"], "arquivos_xml": p["arquivos_xml"], "arquivos_pdf": p["arquivos_pdf"],
                                  "valor_autorizado": p["por_status"]["autorizada"]["valor"]})
    total["empresas_com_notas"] = sum(1 for x in total["empresas"] if x["total"] or x["nfe"])
    total["destinacoes"] = dict(sorted(total["destinacoes"].items(), key=lambda kv: (kv[0] == SEM_DESTINACAO, -kv[1], kv[0])))
    return total


_PROIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def pasta_empresa(e: Empresa) -> str:
    """Pasta da empresa no ZIP: "<número>-<nome>" (ex.: 1001-Contelb); sem número, só o nome. Válida no Windows."""
    nome = _PROIBIDOS.sub(" ", e.apelido or e.nome_fantasia or e.razao_social or "")
    nome = re.sub(r"\s+", " ", nome).strip().rstrip(".")[:80].rstrip(" .") or e.cnpj
    numero = _PROIBIDOS.sub("", e.numero or "").strip()
    return f"{numero}-{nome}" if numero else nome


def pastas_unicas(empresas: list[Empresa]) -> dict[int, str]:
    """Duas empresas com a mesma pasta (mesmo nome, sem número) ganham o CNPJ no fim."""
    base = {e.id: pasta_empresa(e) for e in empresas}
    vistas: dict[str, int] = {}
    for p in base.values():
        vistas[p.lower()] = vistas.get(p.lower(), 0) + 1
    return {e.id: (f"{base[e.id]} {e.cnpj}" if vistas[base[e.id].lower()] > 1 else base[e.id]) for e in empresas}


def _slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:40] or "empresa"


def nome_arquivo(e: Empresa | None, f: Filtros) -> str:
    ini = f.inicio.isoformat() if f.inicio else "inicio"
    fim = f.fim.isoformat() if f.fim else "hoje"
    quem = ("Todas_as_empresas" if f.escopo == "todas" or e is None else
            "Empresas_escolhidas" if f.escopo == "selecionadas" else _slug(e.apelido or e.nome_fantasia or e.razao_social))
    doc = {"nfe": "NF-e_", "nfse": "NFS-e_"}.get(f.documento, "")
    return f"Contask_NF_{doc}{quem}_{ini}_a_{fim}.zip"


# --- Relatórios ---------------------------------------------------------------------------------

COLUNAS = ["Papel", "Número", "Série", "Chave de acesso", "Emissão", "Competência", "Emitente (CNPJ/CPF)", "Emitente",
           "Tomador (CNPJ/CPF)", "Tomador", "Valor do serviço", "Valor líquido", "ISSQN", "Status", "Detalhe do status",
           "Fonte"]
FONTE = {"issnet": "Só no ISSNet (não está no Portal Nacional)", "emitida": "Emitida pelo Contask",
         "importada": "Importada (XML enviado)", "importada_abrasf": "Importada (XML municipal)"}


def _linha(n: Nota) -> list:
    return ["Prestada" if n.papel == "prestada" else "Tomada", n.numero, n.serie, n.chave,
            n.data_emissao.replace(tzinfo=None) if n.data_emissao else None, n.competencia,
            n.emitente_doc, n.emitente_nome, n.tomador_doc, n.tomador_nome,
            n.valor_servico, n.valor_liquido, n.valor_iss, ROTULO_STATUS.get(n.status, n.status), n.status_detalhe,
            FONTE.get(n.origem or "", n.origem or "Portal Nacional")]


@dataclass
class Resumo:
    empresa: Empresa
    filtros: Filtros
    gerado_em: datetime
    notas: list[Nota]
    eventos: list[EventoNota]
    xml_no_zip: int
    ausentes: list[str] = field(default_factory=list)
    pdf_no_zip: int = 0
    pdf_ausentes: list[str] = field(default_factory=list)
    nfe: list[NfeEntrada] = field(default_factory=list)
    saidas: list[NfeSaida] = field(default_factory=list)  # NF-e emitidas pela empresa (importadas)
    destinacao: dict[int, str] = field(default_factory=dict)  # id da NF-e -> rótulo da destinação
    # NF-e só com o resumo: o XML completo ainda não existe (a SEFAZ entrega depois da Ciência da Operação)
    aguardando: list[str] = field(default_factory=list)
    # Eventos que não têm XML próprio pela origem (ex.: substituição no ISSNet): não é falta, vai com o motivo
    sem_xml_proprio: list[str] = field(default_factory=list)
    # Conferência do ISSNet do DF: notas só de lá e o que pode estar faltando (None: não se aplica)
    issnet: ConferenciaIssnet | None = None

    def por_status(self) -> list[tuple[str, int, Decimal]]:
        out = []
        for s, rot in ROTULO_STATUS.items():
            sel = [n for n in self.notas if n.status == s]
            out.append((rot, len(sel), sum((n.valor_servico or Decimal(0) for n in sel), Decimal("0.00"))))
        return out


def relatorio_xlsx(r: Resumo) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    negrito = Font(bold=True)
    ws.append(["Contask NF · Exportação de NFS-e"]); ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"{r.empresa.razao_social} · CNPJ {r.empresa.cnpj}"])
    ws.append([f"Gerado em {r.gerado_em.astimezone(BRASILIA).strftime('%d/%m/%Y %H:%M:%S')}"])
    ws.append([])
    ws.append(["Filtros usados"]); ws.cell(ws.max_row, 1).font = negrito
    for k, v in r.filtros.descricao():
        ws.append([k, v])
    ws.append([])
    ws.append(["Totais por status", "Quantidade", "Valor do serviço"])
    for c in ws[ws.max_row]:
        c.font = negrito
    for rot, q, v in r.por_status():
        ws.append([rot, q, v]); ws.cell(ws.max_row, 3).number_format = '"R$" #,##0.00'
    ws.append(["Total", len(r.notas), sum((v for _, _, v in r.por_status()), Decimal("0.00"))])
    ws.cell(ws.max_row, 1).font = negrito; ws.cell(ws.max_row, 3).number_format = '"R$" #,##0.00'
    ws.append([])
    ws.append(["Arquivos XML no ZIP", r.xml_no_zip])
    if r.filtros.incluir_pdf:
        ws.append(["PDFs (DANFSe) no ZIP", r.pdf_no_zip])
    ws.append(["Eventos incluídos", len(r.eventos) if r.filtros.incluir_eventos else 0])
    if r.ausentes:
        ws.append(["XMLs não encontrados no computador", len(r.ausentes)])
        for ch in r.ausentes:
            ws.append(["", ch])
    if r.aguardando:
        ws.append(["NF-e aguardando o XML completo da SEFAZ", len(r.aguardando)])
        for ch in r.aguardando:
            ws.append(["", ch])
    if r.sem_xml_proprio:
        ws.append(["Eventos sem XML próprio (não é falta)", len(r.sem_xml_proprio)])
        for ch in r.sem_xml_proprio:
            ws.append(["", ch])
    if r.pdf_ausentes:
        ws.append(["PDFs que não puderam ser gerados", len(r.pdf_ausentes)])
        for ch in r.pdf_ausentes:
            ws.append(["", ch])
    if r.issnet is not None:
        ws.append([])
        ws.append(["Conferência do ISSNet (DF)"]); ws.cell(ws.max_row, 1).font = negrito
        ws.append(["Notas só no ISSNet (fora do Portal Nacional)", len(r.issnet.so_issnet)])
        ws.append(["Pode haver nota faltando?", "Sim, veja abaixo" if r.issnet.tem_risco else "Não"])
        for linha in r.issnet.linhas():
            ws.append(["", linha])
    ws.column_dimensions["A"].width = 34; ws.column_dimensions["B"].width = 44; ws.column_dimensions["C"].width = 20

    wn = wb.create_sheet("Notas")
    wn.append(COLUNAS)
    cinza = PatternFill("solid", start_color="FFF2F2F2")
    for c in wn[1]:
        c.font, c.fill, c.alignment = negrito, cinza, Alignment(vertical="center")
    for n in r.notas:
        wn.append(_linha(n))
    larguras = [10, 10, 8, 54, 17, 12, 20, 40, 20, 40, 15, 15, 12, 12, 34, 30]
    for i, w in enumerate(larguras, start=1):
        wn.column_dimensions[get_column_letter(i)].width = w
    for row in wn.iter_rows(min_row=2):
        row[4].number_format = "dd/mm/yyyy hh:mm"
        row[5].number_format = "dd/mm/yyyy"
        for c in row[10:13]:
            c.number_format = '"R$" #,##0.00'
    wn.freeze_panes = "A2"
    wn.auto_filter.ref = f"A1:{get_column_letter(len(COLUNAS))}{max(wn.max_row, 1)}"

    if r.issnet is not None and r.issnet.so_issnet:
        wi = wb.create_sheet("Só no ISSNet")
        wi.append(["Notas que o ISSNet do DF entregou e que não estão no Portal Nacional nem na API nacional"])
        wi["A1"].font = negrito
        wi.append(COLUNAS[:-1])
        for c in wi[2]:
            c.font, c.fill = negrito, cinza
        for n in r.issnet.so_issnet:
            wi.append(_linha(n)[:-1])
            wi.cell(wi.max_row, 5).number_format = "dd/mm/yyyy hh:mm"
            wi.cell(wi.max_row, 6).number_format = "dd/mm/yyyy"
            for col in (11, 12, 13):
                wi.cell(wi.max_row, col).number_format = '"R$" #,##0.00'
        for i, w in enumerate(larguras[:-1], start=1):
            wi.column_dimensions[get_column_letter(i)].width = w
        wi.freeze_panes = "A3"

    if r.nfe:
        wf = wb.create_sheet("NF-e de entrada")
        wf.append(["Chave de acesso", "Número", "Série", "Emissão", "Emitente (CNPJ)", "Emitente", "UF", "Valor total",
                   "ICMS", "IPI", "Situação", "XML completo", "Destinação", "Origem"])
        for c in wf[1]:
            c.font, c.fill = negrito, cinza
        for n in r.nfe:
            wf.append([n.chave, n.numero, n.serie, n.data_emissao.replace(tzinfo=None) if n.data_emissao else None,
                       n.emitente_doc, n.emitente_nome, n.emitente_uf, n.valor_total, n.valor_icms, n.valor_ipi,
                       n.situacao, "Sim" if n.completa else "Não (só o resumo)", r.destinacao.get(n.id, SEM_DESTINACAO),
                       "Importada (XML enviado)" if n.origem == "importada" else "SEFAZ"])
            wf.cell(wf.max_row, 4).number_format = "dd/mm/yyyy hh:mm"
            for col in (8, 9, 10):
                wf.cell(wf.max_row, col).number_format = '"R$" #,##0.00'
        for col, w in zip("ABCDEFGHIJKLMN", (54, 10, 7, 17, 18, 40, 5, 15, 13, 13, 12, 18, 24, 22)):
            wf.column_dimensions[col].width = w
        wf.freeze_panes = "A2"

    if r.saidas:
        ws2 = wb.create_sheet("NF-e de saída")
        ws2.append(["Chave de acesso", "Número", "Série", "Emissão", "Destinatário (CNPJ/CPF)", "Destinatário", "UF",
                    "Natureza", "Valor total", "ICMS", "IPI", "Situação"])
        for c in ws2[1]:
            c.font, c.fill = negrito, cinza
        for n in r.saidas:
            ws2.append([n.chave, n.numero, n.serie, n.data_emissao.replace(tzinfo=None) if n.data_emissao else None,
                        n.destinatario_doc, n.destinatario_nome, n.destinatario_uf, n.natureza, n.valor_total,
                        n.valor_icms, n.valor_ipi, n.situacao])
            ws2.cell(ws2.max_row, 4).number_format = "dd/mm/yyyy hh:mm"
            for col in (9, 10, 11):
                ws2.cell(ws2.max_row, col).number_format = '"R$" #,##0.00'
        for col, w in zip("ABCDEFGHIJKL", (54, 10, 7, 17, 20, 40, 5, 30, 15, 13, 13, 12)):
            ws2.column_dimensions[col].width = w
        ws2.freeze_panes = "A2"

    if r.filtros.incluir_eventos and r.eventos:
        we = wb.create_sheet("Eventos")
        we.append(["Chave de acesso", "Código", "Evento", "Data", "NSU"])
        for c in we[1]:
            c.font, c.fill = negrito, cinza
        for e in r.eventos:
            we.append([e.chave, e.codigo, DESCRICOES.get(e.codigo or "") or e.descricao,
                       e.data_evento.replace(tzinfo=None) if e.data_evento else None, e.nsu])
            we.cell(we.max_row, 4).number_format = "dd/mm/yyyy hh:mm"
        for col, w in zip("ABCDE", (54, 9, 46, 17, 10)):
            we.column_dimensions[col].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def relatorio_pdf(r: Resumo) -> bytes:
    from app.relatorios.exportacao import relatorio
    return relatorio(r)


# --- Geração -------------------------------------------------------------------------------------

def _escrever_empresa(z: zipfile.ZipFile, db: Session, empresa: Empresa, f: Filtros, pasta: str,
                      gerado_em: datetime, relatorio: str) -> Resumo:
    """Escreve no ZIP os arquivos de uma empresa (pasta "<número>-<nome>" dentro de prestados|tomados/<tipo>/) e o
    relatório dela em `relatorio` (sem a extensão)."""
    dados = config().dados_dir
    notas = selecionar_notas(db, empresa.id, f)
    nfes = selecionar_nfe(db, empresa.id, f)
    saidas = selecionar_saidas(db, empresa.id, f)
    eventos = selecionar_eventos(db, empresa.id, {n.chave for n in notas}) if f.incluir_eventos else []
    destinacao = destinacoes_nfe(db, nfes)
    ausentes: list[str] = []
    aguardando: list[str] = []
    no_zip = 0
    if f.incluir_xml or f.documento == "nfe":
        for n in notas:
            p = dados / n.xml_path if n.xml_path else None
            if p is None or not p.is_file():
                ausentes.append(n.chave)
                continue
            z.write(p, f"{PASTA.get(n.papel, 'outras')}/NFS-e/{pasta}/{n.chave}.xml")
            no_zip += 1
        for n in nfes:
            if not n.completa:
                aguardando.append(n.chave)
                continue
            p = dados / n.xml_path if n.xml_path else None
            if p is None or not p.is_file():
                ausentes.append(f"{n.chave} (NF-e)")
                continue
            sub = f"{pasta_destinacao(destinacao[n.id])}/" if f.por_destinacao else ""
            z.write(p, f"tomados/NF-e/{pasta}/{sub}{n.chave}.xml")
            no_zip += 1
        for n in saidas:
            p = dados / n.xml_path if n.xml_path else None
            if p is None or not p.is_file():
                ausentes.append(f"{n.chave} (NF-e de saída)")
                continue
            z.write(p, f"prestados/NF-e/{pasta}/{n.chave}.xml")
            no_zip += 1
            if n.xml_cancelamento_path and (dados / n.xml_cancelamento_path).is_file():
                z.write(dados / n.xml_cancelamento_path, f"eventos/NF-e/{pasta}/{n.chave}_110111.xml")
                no_zip += 1
    pdf_no_zip, pdf_ausentes = 0, []
    if f.incluir_pdf:
        from fastapi import HTTPException

        from app.api.notas import pdf_da_nota
        for n in notas:
            if not tem_danfse(n):
                pdf_ausentes.append(f"{n.chave} (nota municipal ABRASF: sem DANFSe nacional)")
                continue
            try:
                conteudo = pdf_da_nota(db, n)  # reaproveita o PDF já guardado; gera e guarda se faltar
            except HTTPException as ex:
                pdf_ausentes.append(f"{n.chave} ({ex.detail})")
                continue
            except Exception as ex:  # noqa: BLE001 - uma nota com problema não derruba a exportação
                log.warning("DANFSe da nota %s não gerado na exportação: %s", n.id, type(ex).__name__)
                pdf_ausentes.append(f"{n.chave} (não foi possível gerar o PDF)")
                continue
            z.writestr(f"{PASTA.get(n.papel, 'outras')}/NFS-e/{pasta}/PDF/{n.chave}.pdf", conteudo)
            pdf_no_zip += 1
    from .xml_evento import arquivo_do_evento, sem_xml_proprio
    sem_proprio: list[str] = []
    for e in eventos:
        p = arquivo_do_evento(db, e)  # ADN, ISSNet, cancelamento pelo Contask ou consulta à Sefin
        if p is None:
            motivo = sem_xml_proprio(db, e)
            if motivo:
                sem_proprio.append(f"{e.chave} (evento {e.codigo}: {motivo})")
                continue
            ausentes.append(f"{e.chave} (evento {e.codigo or ''}{f' NSU {e.nsu}' if e.nsu else ''})")
            continue
        z.write(p, f"eventos/NFS-e/{pasta}/{e.chave}_{e.codigo or 'evento'}{f'_{e.nsu}' if e.nsu else ''}.xml")
        no_zip += 1
    conf = None
    if f.com_nfse:
        conf = conferir_issnet(db, empresa, notas, prestados=f.tipo != "tomados", tomados=f.tipo != "prestados")
        conf = conf if conf.aplica else None
    r = Resumo(empresa=empresa, filtros=f, gerado_em=gerado_em, notas=notas, eventos=eventos,
               xml_no_zip=no_zip, ausentes=ausentes, aguardando=aguardando, pdf_no_zip=pdf_no_zip, pdf_ausentes=pdf_ausentes, nfe=nfes, saidas=saidas,
               destinacao=destinacao, sem_xml_proprio=sem_proprio, issnet=conf)
    if f.relatorio == "xlsx":
        z.writestr(f"{relatorio}.xlsx", relatorio_xlsx(r))
    else:
        z.writestr(f"{relatorio}.pdf", relatorio_pdf(r))
    return r


def _linha_resumo(r: Resumo) -> list:
    st = {rot: (q, v) for rot, q, v in r.por_status()}
    return [len(r.notas), sum(n.papel == "prestada" for n in r.notas), sum(n.papel == "tomada" for n in r.notas),
            st["Autorizada"][0], st["Autorizada"][1], st["Cancelada"][0], st["Rejeitada"][0], len(r.nfe), r.xml_no_zip,
            len(r.ausentes), len(r.issnet.so_issnet) if r.issnet else 0]


def _situacao_issnet(r: Resumo) -> str:
    if r.issnet is None:
        return "Não se aplica"
    return "Pode faltar nota (veja o relatório da empresa)" if r.issnet.tem_risco else "Sem faltas"


def resumo_empresas_xlsx(resumos: list[Resumo], f: Filtros, gerado_em: datetime) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Empresas"
    ws.append(["Contask NF · Exportação de todas as empresas"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Gerado em {gerado_em.astimezone(BRASILIA).strftime('%d/%m/%Y %H:%M:%S')}"])
    ws.append([])
    for k, v in f.descricao():
        ws.append([k, v])
    ws.append([])
    ws.append(["Pasta no ZIP", "CNPJ", "Razão social", "NFS-e", "Prestadas", "Tomadas", "Autorizadas", "Valor autorizado",
               "Canceladas", "Rejeitadas", "NF-e de entrada", "XMLs no ZIP", "XMLs ausentes", "Só no ISSNet",
               "Conferência do ISSNet"])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    tot = [0] * 11
    pastas = pastas_unicas([r.empresa for r in resumos])
    for r in resumos:
        linha = _linha_resumo(r)
        ws.append([pastas[r.empresa.id] if (r.notas or r.nfe or r.saidas) else "(sem notas no filtro)", r.empresa.cnpj, r.empresa.razao_social]
                  + linha + [_situacao_issnet(r)])
        ws.cell(ws.max_row, 8).number_format = '"R$" #,##0.00'
        tot = [a + b for a, b in zip(tot, linha)]
    ws.append(["Total", "", f"{len(resumos)} empresa(s)"] + tot)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    ws.cell(ws.max_row, 8).number_format = '"R$" #,##0.00'
    for col, w in zip("ABCDEFGHIJKLMNO", (40, 16, 46, 9, 10, 9, 11, 17, 11, 11, 14, 12, 13, 13, 44)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def resumo_empresas_pdf(resumos: list[Resumo], f: Filtros, gerado_em: datetime) -> bytes:
    from app.relatorios.exportacao import resumo_empresas
    return resumo_empresas(resumos, f, gerado_em)


def gerar(db: Session, exp: Exportacao) -> None:
    f = Filtros.model_validate(exp.filtros)
    dados = config().dados_dir
    destino = dados / "exportacoes" / f"{exp.id}.zip"
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    gerado_em = datetime.now(timezone.utc)
    resumos: list[Resumo] = []
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if f.varias:
            empresas = empresas_do_escopo(db, exp.empresa_id, f)
            pastas = pastas_unicas(empresas)
            for e in empresas:
                if not selecionar_notas(db, e.id, f) and not selecionar_nfe(db, e.id, f):
                    # empresa sem notas no filtro: sem pasta, mas listada no resumo
                    resumos.append(Resumo(empresa=e, filtros=f, gerado_em=gerado_em, notas=[], eventos=[], xml_no_zip=0))
                    continue
                resumos.append(_escrever_empresa(z, db, e, f, pastas[e.id], gerado_em, f"relatorios/{pastas[e.id]}"))
            if f.relatorio == "xlsx":
                z.writestr("resumo_empresas.xlsx", resumo_empresas_xlsx(resumos, f, gerado_em))
            else:
                z.writestr("resumo_empresas.pdf", resumo_empresas_pdf(resumos, f, gerado_em))
        else:
            e = db.get(Empresa, exp.empresa_id)
            resumos.append(_escrever_empresa(z, db, e, f, pasta_empresa(e), gerado_em, "relatorio"))
    os.replace(tmp, destino)
    ausentes = sum(len(r.ausentes) for r in resumos)
    sem_pdf = sum(len(r.pdf_ausentes) for r in resumos)
    aguardando = sum(len(r.aguardando) for r in resumos)
    exp.total_notas = sum(len(r.notas) + len(r.nfe) + len(r.saidas) for r in resumos)
    todas: dict[int, str] = {}
    for r in resumos:
        todas.update(r.destinacao)
    exp.resumo = {"nfse": sum(len(r.notas) for r in resumos), "nfe": sum(len(r.nfe) + len(r.saidas) for r in resumos), "nfe_saidas": sum(len(r.saidas) for r in resumos),
                  "destinacoes": contar_destinacoes(todas),
                  "relatorio": ("resumo_empresas" if f.varias else "relatorio") + "." + f.relatorio}
    exp.zip_path = destino.relative_to(dados).as_posix()
    exp.status = "concluido"
    avisos = ([f"{ausentes} XML(s) não encontrado(s) no computador"] if ausentes else []) + \
             ([f"{aguardando} NF-e ainda só com o resumo (a SEFAZ ainda não entregou o XML completo)"] if aguardando else []) + \
             ([f"{sem_pdf} PDF(s) não gerado(s)"] if sem_pdf else [])
    exp.erro = "; ".join(avisos) + "; listados no relatório." if avisos else None


class Exportador:
    """Uma geração por vez, em segundo plano."""

    def __init__(self, sessao_factory: Callable[[], Session]):
        self._sf = sessao_factory
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="exportacao")
        self._lock = threading.Lock()

    def retomar_pendentes(self) -> None:
        with self._sf() as db:
            ids = [e.id for e in db.scalars(select(Exportacao).where(Exportacao.status.in_(["fila", "gerando"])))]
        for i in ids:
            self.enfileirar(i)

    def enfileirar(self, exp_id: int):
        return self._pool.submit(self._rodar, exp_id)

    def parar(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _rodar(self, exp_id: int) -> None:
        with self._sf() as db:
            exp = db.get(Exportacao, exp_id)
            if exp is None or exp.status not in ("fila", "gerando"):
                return
            exp.status = "gerando"
            emp = db.get(Empresa, exp.empresa_id)
            evento = {"tipo": "exportacao", "id": exp.id, "status": exp.status, "empresa_id": exp.empresa_id,
                      "escritorio_id": emp.escritorio_id if emp else None}
            db.commit()
            barramento.publicar(evento)
            try:
                gerar(db, exp)
            except Exception as e:  # noqa: BLE001
                log.exception("Falha na exportação %s", exp_id)
                db.rollback()
                exp = db.get(Exportacao, exp_id)
                exp.status, exp.erro = "erro", f"{type(e).__name__}: {e}"
            emp = db.get(Empresa, exp.empresa_id)
            db.commit()
            barramento.publicar({"tipo": "exportacao", "id": exp.id, "status": exp.status, "empresa_id": exp.empresa_id,
                                 "escritorio_id": emp.escritorio_id if emp else None})
