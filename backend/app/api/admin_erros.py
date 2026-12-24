"""Administração: erros de emissão agrupados por código, com escritório e empresa prestadora (sem dados do tomador)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.admin import exigir_admin
from app.core.db import sessao
from app.emissor.catalogo_erros import QUEM, ajuda
from app.models import AcompanhamentoErro, Empresa, Escritorio, FalhaEmissao, VigiaLeiaute, agora

router = APIRouter(prefix="/api/admin/erros", tags=["admin"], dependencies=[Depends(exigir_admin)])

SITUACOES = ("novo", "analise", "resolvido")
DIAS_TENDENCIA = 14


def _utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _catalogo(codigo: str) -> dict | None:
    a = ajuda(codigo)
    if not a:
        return None
    return {**a, "quem_rotulo": QUEM.get(a["quem"], a["quem"])}


@router.get("")
def listar(dias: int = Query(30, ge=1, le=365), db: Session = Depends(sessao)):
    desde = agora() - timedelta(days=dias)
    falhas = list(db.scalars(select(FalhaEmissao).where(FalhaEmissao.criado_em >= desde)))
    grupos: dict[str, list[FalhaEmissao]] = defaultdict(list)
    for f in falhas:
        grupos[f.codigo].append(f)
    acomp = {a.codigo: a for a in db.scalars(select(AcompanhamentoErro))}
    hoje = agora().date()
    saida = []
    for cod, lista in grupos.items():
        dias_cont = Counter(_utc(f.criado_em).date() for f in lista)
        a = acomp.get(cod)
        ultimo = max(lista, key=lambda f: f.id)
        saida.append({
            "codigo": cod, "total": len(lista),
            "escritorios": len({f.escritorio_id for f in lista}), "empresas": len({f.empresa_id for f in lista}),
            "resolvidas": sum(1 for f in lista if f.resolvida_em), "ultimo": _utc(ultimo.criado_em),
            "ultima_mensagem": ultimo.mensagem,
            "canais": sorted({f.canal for f in lista}),
            "tendencia": [dias_cont.get(hoje - timedelta(days=i), 0) for i in range(DIAS_TENDENCIA - 1, -1, -1)],
            "situacao": a.situacao if a else "novo", "anotacao": a.anotacao if a else None,
            "catalogo": _catalogo(cod),
        })
    saida.sort(key=lambda g: (g["catalogo"] is not None, g["situacao"] == "resolvido", -g["total"]))
    return {"dias": dias, "total": len(falhas), "grupos": saida}


def _leitura(v: VigiaLeiaute) -> dict:
    return {"id": v.id, "verificado_em": _utc(v.verificado_em), "situacao": v.situacao, "resumo": v.resumo,
            "mudancas": v.mudancas or [], "avisados": v.avisados}


@router.get("/leiaute")
def leiaute_historico(db: Session = Depends(sessao)):
    """Checagem diária da documentação técnica da NFS-e (gov.br/nfse): as últimas 60 leituras."""
    lista = list(db.scalars(select(VigiaLeiaute).order_by(VigiaLeiaute.id.desc()).limit(60)))
    return {"leituras": [_leitura(v) for v in lista]}


@router.post("/leiaute/conferir")
def leiaute_conferir(db: Session = Depends(sessao)):
    """Confere agora (só leitura de páginas públicas). Avisa a equipe se achar mudança, como a checagem diária."""
    from app.jobs import leiaute_nfse
    return _leitura(leiaute_nfse.conferir(db))


@router.get("/{codigo}")
def detalhe(codigo: str, dias: int = Query(30, ge=1, le=365), db: Session = Depends(sessao)):
    desde = agora() - timedelta(days=dias)
    lista = list(db.scalars(select(FalhaEmissao).where(FalhaEmissao.codigo == codigo, FalhaEmissao.criado_em >= desde)
                            .order_by(FalhaEmissao.id.desc()).limit(300)))
    escs = {e.id: e for e in db.scalars(select(Escritorio).where(Escritorio.id.in_({f.escritorio_id for f in lista})))}
    emps = {e.id: e for e in db.scalars(select(Empresa).where(Empresa.id.in_({f.empresa_id for f in lista})))}
    a = db.get(AcompanhamentoErro, codigo)
    return {
        "codigo": codigo, "catalogo": _catalogo(codigo),
        "situacao": a.situacao if a else "novo", "anotacao": a.anotacao if a else None,
        "ocorrencias": [{
            "id": f.id, "em": _utc(f.criado_em), "escritorio": escs[f.escritorio_id].nome if f.escritorio_id in escs else "-",
            "empresa": (emps[f.empresa_id].razao_social if f.empresa_id in emps else "-"),
            "empresa_cnpj": emps[f.empresa_id].cnpj if f.empresa_id in emps else None,
            "canal": f.canal, "ambiente": f.ambiente, "origem": f.origem, "mensagem": f.mensagem,
            "resolvida_em": _utc(f.resolvida_em),
        } for f in lista],
    }


class AcompanhamentoIn(BaseModel):
    situacao: str = Field(pattern="^(novo|analise|resolvido)$")
    anotacao: str | None = Field(None, max_length=2000)


@router.put("/{codigo}")
def acompanhar(codigo: str, d: AcompanhamentoIn, db: Session = Depends(sessao)):
    codigo = codigo.strip().upper()[:20]
    a = db.get(AcompanhamentoErro, codigo)
    if a is None:
        if not db.scalar(select(FalhaEmissao.id).where(FalhaEmissao.codigo == codigo).limit(1)):
            raise HTTPException(404, "Código de erro não encontrado.")
        a = AcompanhamentoErro(codigo=codigo)
        db.add(a)
    a.situacao, a.anotacao = d.situacao, (d.anotacao or "").strip() or None
    db.commit()
    return {"codigo": codigo, "situacao": a.situacao, "anotacao": a.anotacao}


@router.post("/{codigo}/diagnostico")
def diagnostico(codigo: str, db: Session = Depends(sessao)):
    """Sugestão da LLM para um erro (sem dados do tomador). Usa a configuração do assistente."""
    from app.assistente import diagnostico as diag
    f = db.scalar(select(FalhaEmissao).where(FalhaEmissao.codigo == codigo).order_by(FalhaEmissao.id.desc()))
    if f is None:
        raise HTTPException(404, "Código de erro não encontrado.")
    try:
        texto = diag.diagnosticar(db, f)
    except diag.ErroDiagnostico as ex:
        raise HTTPException(409, str(ex)) from None
    return {"codigo": codigo, "texto": texto}
