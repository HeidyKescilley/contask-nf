"""Notas de entrada (NF-e): lista, XML e liga/desliga da captura com Ciência da Operação automática."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.escopo import escritorio_atual, obter_empresa
from app.api.notas import interpretar_valor
from app.core.config import config
from app.core.db import sessao
from app.jobs.entradas import certificado_para, importar_xmls
from app.models import Empresa, NfeEntrada, NfeEvento, NfeSync
from app.sefaz.nfe import DESCRICOES

router = APIRouter(prefix="/api", tags=["entradas"])

POR_PAGINA = 50
PRAZO_MANIFESTACAO = 90  # dias da autorização (Ajuste SINIEF 14/2026)
SITUACOES = {"autorizada", "cancelada", "denegada"}


def _utc(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _captura(db: Session, e: Empresa) -> dict:
    s = db.get(NfeSync, e.id)
    cert = certificado_para(db, e)
    return {
        "ligada": bool(e.captura_nfe),
        "situacao": s.situacao if s else "nunca",
        "ultima_consulta_em": _utc(s.ultima_consulta_em) if s else None,
        "proxima_consulta_em": _utc(s.proxima_consulta_em) if s else None,
        "ultimo_erro": s.ultimo_erro if s else None,
        "certificado": {"ok": cert is not None, "titular": cert.titular_nome if cert else None,
                        "validade": _utc(cert.validade) if cert else None},
    }


@router.get("/empresas/{empresa_id}/entradas/captura")
def ver_captura(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    return _captura(db, obter_empresa(db, empresa_id, esc))


class PedidoCaptura(BaseModel):
    ligar: bool


@router.put("/empresas/{empresa_id}/entradas/captura")
def mudar_captura(empresa_id: int, p: PedidoCaptura, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    if p.ligar and certificado_para(db, e) is None:
        raise HTTPException(422, "Para capturar as NF-e, a SEFAZ exige o certificado e-CNPJ da própria empresa "
                                 "(mesma raiz de CNPJ). Procuração não vale para esse serviço. Envie o certificado da "
                                 "empresa e tente de novo.")
    e.captura_nfe = p.ligar
    if p.ligar and db.get(NfeSync, e.id) is None:
        db.add(NfeSync(empresa_id=e.id, ultimo_nsu=0, situacao="nunca"))
    db.commit()
    return _captura(db, e)


def _data(v: str | None, nome: str) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(422, f"Data inválida em {nome}: use AAAA-MM-DD.") from None


def _busca(q: str):
    q = q.strip()
    digitos = re.sub(r"\D", "", q)
    if len(digitos) == 44 and digitos == q.replace(" ", ""):
        return NfeEntrada.chave == digitos
    conds = []
    valor = interpretar_valor(q)
    if valor is not None:
        conds.append(NfeEntrada.valor_total == valor)
    if q.isdigit() and len(q) <= 9:
        conds.append(NfeEntrada.numero == (q.lstrip("0") or "0"))
    if len(digitos) >= 8 and digitos == re.sub(r"[.\-/\s]", "", q):
        conds.append(NfeEntrada.emitente_doc.like(f"%{digitos}%"))
    if not q.replace(",", "").replace(".", "").isdigit():
        conds.append(NfeEntrada.emitente_nome.ilike(f"%{q}%"))
    return or_(*conds) if conds else NfeEntrada.id == -1


def _item(n: NfeEntrada, hoje: datetime) -> dict:
    autorizada = _utc(n.autorizada_em or n.data_emissao)
    prazo = autorizada + timedelta(days=PRAZO_MANIFESTACAO) if autorizada else None
    return {
        "id": n.id, "chave": n.chave, "numero": n.numero, "serie": n.serie, "modelo": n.modelo,
        "emitente_doc": n.emitente_doc, "emitente_nome": n.emitente_nome, "emitente_uf": n.emitente_uf,
        "natureza": n.natureza, "data_emissao": _utc(n.data_emissao),
        "valor_total": n.valor_total, "valor_icms": n.valor_icms, "valor_ipi": n.valor_ipi,
        "situacao": n.situacao, "completa": n.completa,
        "manifestacao": n.manifestacao, "manifestacao_descricao": DESCRICOES.get(n.manifestacao or ""),
        "ciencia_em": _utc(n.ciencia_em), "ciencia_erro": n.ciencia_erro,
        "prazo_manifestacao": prazo,
        "dias_para_prazo": (prazo - hoje).days if prazo else None,
    }


@router.get("/empresas/{empresa_id}/entradas")
def listar(empresa_id: int, q: str = "", inicio: str | None = None, fim: str | None = None, situacao: str = "",
           page: int = Query(1, ge=1), db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    filtros = [NfeEntrada.empresa_id == e.id]
    d_ini, d_fim = _data(inicio, "inicio"), _data(fim, "fim")
    if d_ini:
        filtros.append(NfeEntrada.data_emissao >= datetime.combine(d_ini, datetime.min.time()))
    if d_fim:
        filtros.append(NfeEntrada.data_emissao < datetime.combine(d_fim + timedelta(days=1), datetime.min.time()))
    if situacao:
        if situacao not in SITUACOES:
            raise HTTPException(422, "Situação inválida.")
        filtros.append(NfeEntrada.situacao == situacao)
    if q.strip():
        filtros.append(_busca(q))
    total = db.scalar(select(func.count()).select_from(NfeEntrada).where(*filtros)) or 0
    valor = db.scalar(select(func.coalesce(func.sum(NfeEntrada.valor_total), 0))
                      .where(*filtros, NfeEntrada.situacao == "autorizada"))
    sem_xml = db.scalar(select(func.count()).select_from(NfeEntrada).where(*filtros, NfeEntrada.completa.is_(False))) or 0
    canceladas = db.scalar(select(func.count()).select_from(NfeEntrada)
                           .where(*filtros, NfeEntrada.situacao == "cancelada")) or 0
    linhas = db.scalars(select(NfeEntrada).where(*filtros)
                        .order_by(NfeEntrada.data_emissao.desc(), NfeEntrada.id.desc())
                        .offset((page - 1) * POR_PAGINA).limit(POR_PAGINA)).all()
    hoje = datetime.now(timezone.utc)
    return {
        "total": total, "pagina": page, "por_pagina": POR_PAGINA,
        "totais": {"valor_autorizado": valor or 0, "sem_xml": sem_xml, "canceladas": canceladas},
        "itens": [_item(n, hoje) for n in linhas],
    }


def _obter(db: Session, nota_id: int, esc: int) -> NfeEntrada:
    n = db.get(NfeEntrada, nota_id)
    e = db.get(Empresa, n.empresa_id) if n else None
    if n is None or e is None or e.escritorio_id != esc:
        raise HTTPException(404, "Nota não encontrada.")
    return n


@router.get("/entradas/{nota_id}")
def detalhe(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n = _obter(db, nota_id, esc)
    eventos = db.scalars(select(NfeEvento).where(NfeEvento.empresa_id == n.empresa_id, NfeEvento.chave == n.chave)
                         .order_by(NfeEvento.data_evento, NfeEvento.id)).all()
    item = _item(n, datetime.now(timezone.utc))
    item.update({
        "valor_produtos": n.valor_produtos, "valor_icms_st": n.valor_icms_st, "valor_frete": n.valor_frete,
        "valor_desconto": n.valor_desconto, "valor_ibs": n.valor_ibs, "valor_cbs": n.valor_cbs,
        "protocolo": n.protocolo, "emitente_ie": n.emitente_ie,
        "eventos": [{"codigo": ev.codigo, "descricao": DESCRICOES.get(ev.codigo, ev.descricao), "origem": ev.origem,
                     "data_evento": _utc(ev.data_evento), "protocolo": ev.protocolo} for ev in eventos],
    })
    return item


@router.get("/entradas/{nota_id}/xml")
def baixar_xml(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.core.escritorios import exigir_plano
    exigir_plano(db, esc)
    n = _obter(db, nota_id, esc)
    rel = n.xml_path or n.resumo_path
    if not rel:
        raise HTTPException(404, "XML ainda não disponível.")
    caminho = (config().dados_dir / rel).resolve()
    if not caminho.is_relative_to(config().dados_dir.resolve()) or not Path(caminho).is_file():
        raise HTTPException(404, "XML ainda não disponível.")
    nome = f"{n.chave}.xml" if n.xml_path else f"{n.chave}-resumo.xml"
    return FileResponse(caminho, media_type="application/xml", filename=nome)


@router.post("/empresas/{empresa_id}/entradas/importar")
async def importar(empresa_id: int, arquivos: list[UploadFile] = File(...), esc: int = Depends(escritorio_atual)):
    """XMLs de NF-e (soltos, ZIP ou RAR) em que a empresa é a destinatária. Serve para as notas anteriores à
    captura: a SEFAZ não entrega pela fila o que veio antes do primeiro uso da distribuição."""
    from starlette.concurrency import run_in_threadpool

    from app.api.importacao_xml import MAX_ARQUIVOS_ENVIO, _ler
    from app.core.db import nova_sessao
    from app.fiscal.importacao import ErroArquivo

    if not arquivos:
        raise HTTPException(422, "Envie ao menos um arquivo.")
    if len(arquivos) > MAX_ARQUIVOS_ENVIO:
        raise HTTPException(422, f"Envie até {MAX_ARQUIVOS_ENVIO} arquivos por vez (ou junte em um ZIP).")
    with nova_sessao() as db:
        obter_empresa(db, empresa_id, esc)  # 404 se não for do escritório
    lidos = []
    for a in arquivos:
        nome = (a.filename or "arquivo").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        if not nome.lower().endswith((".xml", ".zip", ".rar")):
            raise HTTPException(422, f"{nome}: envie XML, ZIP ou RAR.")
        lidos.append((nome, await _ler(a)))

    def processar() -> dict:
        with nova_sessao() as db:
            e = obter_empresa(db, empresa_id, esc)
            try:
                r = importar_xmls(db, e, lidos)
            except ErroArquivo as ex:
                db.rollback()
                raise HTTPException(422, str(ex)) from None
            db.commit()
        return {k: getattr(r, k) for k in ("arquivos_xml", "notas_novas", "completadas", "duplicadas", "eventos_novos",
                                           "outro_destinatario", "sem_autorizacao", "nao_nfe", "avisos")}

    return await run_in_threadpool(processar)
