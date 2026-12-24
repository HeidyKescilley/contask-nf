"""Administração > Resultados: funil, receita, custos (IA separada por uso), CAC, LTV e metas do mês.

Só a sessão da administração (exigir_admin). Lê o banco; a única chamada de fora é a leitura do saldo da DeepSeek
(só leitura), que roda sozinha a cada 6 horas ou pelo botão "Ler saldo agora".
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import custos_ia, resultados
from app.api.admin import exigir_admin
from app.core.db import sessao
from app.models import CustoLancamento, IaGastoDia, IaImportacao

router = APIRouter(prefix="/api/admin/resultados", tags=["admin"], dependencies=[Depends(exigir_admin)])


def _mes(texto: str | None) -> date:
    if not texto:
        return resultados.mes_de(datetime.now(resultados.BRASILIA).date())
    try:
        a, m = texto.split("-")
        return date(int(a), int(m), 1)
    except (ValueError, TypeError):
        raise HTTPException(422, "Mês no formato AAAA-MM.") from None


@router.get("")
def painel(mes: str | None = Query(None), db: Session = Depends(sessao)):
    m = _mes(mes)
    dados = resultados.calcular(db, m)
    dados["serie"] = resultados.serie(db, m, 6)
    return dados


# --- configuração ---------------------------------------------------------------------------------------------

class Config(BaseModel):
    dolar: Decimal = Field(gt=0, le=100)
    cnd: Decimal | None = Field(default=None, ge=0, le=1000)
    taxa_cobranca: Decimal | None = Field(default=None, ge=0, le=100)
    churn_estimado: Decimal = Field(gt=0, le=100)
    chaves_ia: dict[str, str] = Field(default_factory=dict, max_length=30)


def _config_json(db: Session) -> dict:
    c = resultados.config(db)
    return {"dolar": float(c.dolar), "cnd": float(c.cnd) if c.cnd is not None else None,
            "taxa_cobranca": float(c.taxa_cobranca) if c.taxa_cobranca is not None else None,
            "churn_estimado": float(c.churn_estimado),
            "chaves_ia": {n: custos_ia.uso_da_chave(n, c.chaves_ia) for n in _nomes_de_chave(db)},
            "tabela_ia": [{"provedor": p, "modelo": m, "cache": v[0], "entrada": v[1], "saida": v[2]}
                          for (p, m), v in custos_ia.TABELA.items()],
            "tabela_conferida_em": custos_ia.TABELA_CONFERIDA_EM}


def _nomes_de_chave(db: Session) -> list[str]:
    return sorted(set(db.scalars(select(IaGastoDia.chave_nome).distinct())))


@router.get("/config")
def ler_config(db: Session = Depends(sessao)):
    return _config_json(db)


@router.put("/config")
def salvar_config(d: Config, db: Session = Depends(sessao)):
    c = resultados.config(db)
    c.dolar, c.cnd, c.taxa_cobranca, c.churn_estimado = d.dolar, d.cnd, d.taxa_cobranca, d.churn_estimado
    c.chaves_ia = {k[:80]: v for k, v in d.chaves_ia.items() if v in ("assistente", "atendimento", "reforma")}
    db.commit()
    return _config_json(db)


# --- custos lançados ------------------------------------------------------------------------------------------

class NovoCusto(BaseModel):
    categoria: str
    descricao: str = Field(min_length=1, max_length=200)
    valor: Decimal = Field(gt=0, le=1_000_000)
    inicio: str  # AAAA-MM
    fim: str | None = None
    recorrente: bool = False


def _custo_json(c: CustoLancamento) -> dict:
    return {"id": c.id, "categoria": c.categoria, "descricao": c.descricao, "valor": float(c.valor),
            "inicio": c.inicio.isoformat()[:7], "fim": c.fim.isoformat()[:7] if c.fim else None,
            "recorrente": c.recorrente}


@router.get("/custos")
def custos(db: Session = Depends(sessao)):
    return {"categorias": resultados.CATEGORIAS, "resumo": resultados.resumo_custos(db),
            "itens": [_custo_json(c) for c in db.scalars(select(CustoLancamento)
                                                         .order_by(CustoLancamento.inicio.desc(), CustoLancamento.id.desc()))]}


@router.post("/custos")
def lancar(d: NovoCusto, db: Session = Depends(sessao)):
    if d.categoria not in resultados.CATEGORIAS:
        raise HTTPException(422, "Categoria desconhecida.")
    ini = _mes(d.inicio)
    fim = _mes(d.fim) if (d.fim and d.recorrente) else None
    if fim and fim < ini:
        raise HTTPException(422, "O último mês vem depois do primeiro.")
    recorrente = d.recorrente and not d.categoria.startswith("ia_")  # gasto real da IA é sempre do mês
    c = CustoLancamento(categoria=d.categoria, descricao=d.descricao.strip(), valor=d.valor, inicio=ini,
                        fim=fim if recorrente else None, recorrente=recorrente)
    db.add(c)
    db.commit()
    return _custo_json(c)


class EdicaoCusto(BaseModel):
    descricao: str | None = Field(default=None, min_length=1, max_length=200)
    valor: Decimal | None = Field(default=None, gt=0, le=1_000_000)
    fim: str | None = None  # AAAA-MM; "" tira o fim
    encerrar: bool = False  # True grava o fim (o recorrente deixa de valer depois dele)


def _achar(db: Session, cid: int) -> CustoLancamento:
    c = db.get(CustoLancamento, cid)
    if c is None:
        raise HTTPException(404, "Custo não encontrado.")
    return c


@router.put("/custos/{cid}")
def editar(cid: int, d: EdicaoCusto, db: Session = Depends(sessao)):
    c = _achar(db, cid)
    if d.descricao is not None:
        c.descricao = d.descricao.strip()
    if d.valor is not None:
        c.valor = d.valor
    if d.encerrar and c.recorrente:
        fim = _mes(d.fim) if d.fim else None
        if fim and fim < c.inicio:
            raise HTTPException(422, "O último mês vem depois do primeiro.")
        c.fim = fim
    db.commit()
    return _custo_json(c)


class Reajuste(BaseModel):
    valor: Decimal = Field(gt=0, le=1_000_000)
    a_partir: str  # AAAA-MM


@router.post("/custos/{cid}/reajuste")
def reajustar(cid: int, d: Reajuste, db: Session = Depends(sessao)):
    """Muda o valor de um custo recorrente a partir de um mês, sem mexer nos meses anteriores (troca de plano, reajuste)."""
    c = _achar(db, cid)
    if not c.recorrente:
        raise HTTPException(422, "Só custo que repete todo mês tem reajuste; no pontual, edite o valor.")
    ini = _mes(d.a_partir)
    if c.fim and ini > c.fim:
        raise HTTPException(422, "Esse custo já terminou antes desse mês.")
    if ini <= c.inicio:
        c.valor = d.valor
        db.commit()
        return _custo_json(c)
    novo = CustoLancamento(categoria=c.categoria, descricao=c.descricao, valor=d.valor, inicio=ini, fim=c.fim,
                           recorrente=True)
    c.fim = resultados.proximo(ini, -1)
    db.add(novo)
    db.commit()
    return _custo_json(novo)


@router.delete("/custos/{cid}")
def apagar(cid: int, db: Session = Depends(sessao)):
    c = db.get(CustoLancamento, cid)
    if c is None:
        raise HTTPException(404, "Custo não encontrado.")
    db.delete(c)
    db.commit()
    return {"ok": True}


# --- metas ----------------------------------------------------------------------------------------------------

class Meta(BaseModel):
    mes: str
    indicador: str
    valor: Decimal | None = Field(default=None, ge=0, le=100_000_000)


class Metas(BaseModel):
    itens: list[Meta] = Field(max_length=200)


@router.get("/metas")
def ler_metas(inicio: str | None = Query(None), meses: int = Query(6, ge=1, le=24), db: Session = Depends(sessao)):
    ini = _mes(inicio)
    return {"indicadores": {k: {"rotulo": v[0], "unidade": v[1], "explica": v[2]}
                            for k, v in resultados.INDICADORES_META.items()},
            "itens": resultados.metas(db, ini, meses)}


@router.put("/metas")
def salvar_metas(d: Metas, db: Session = Depends(sessao)):
    try:
        resultados.salvar_metas(db, [(_mes(x.mes), x.indicador, x.valor) for x in d.itens])
    except ValueError as ex:
        raise HTTPException(422, str(ex)) from None
    return {"ok": True}


@router.get("/metas/sugestao")
def sugestao(inicio: str | None = Query(None), meses: int = Query(6, ge=1, le=12), db: Session = Depends(sessao)):
    """Metas sugeridas (não grava): a equipe ajusta e salva."""
    return {"itens": resultados.sugerir_metas(db, _mes(inicio), meses)}


# --- saldo da IA ----------------------------------------------------------------------------------------------

@router.post("/saldo-ia")
def ler_saldo(db: Session = Depends(sessao)):
    """Lê agora o saldo das chaves DeepSeek configuradas (só leitura na DeepSeek)."""
    if not custos_ia.chaves_deepseek(db):
        raise HTTPException(409, "Nenhuma chave da DeepSeek configurada no assistente ou no atendimento.")
    n = custos_ia.ler_saldos(db)
    if not n:
        raise HTTPException(502, "A DeepSeek não respondeu o saldo agora. Tente de novo em alguns minutos.")
    hoje = datetime.now(resultados.BRASILIA).date()
    m = resultados.mes_de(hoje)
    ini = datetime(m.year, m.month, 1, tzinfo=resultados.BRASILIA)
    return {"lidos": n, "real": custos_ia.gasto_real(db, ini, datetime.now(resultados.BRASILIA))}


@router.post("/planilha-ia")
async def importar_planilha(arquivo: UploadFile = File(...), db: Session = Depends(sessao)):
    """Planilha de uso exportada do painel da DeepSeek (o .zip ou o amount-....csv): o gasto exato por dia e chave."""
    conteudo = await arquivo.read(custos_ia.LIMITE_ARQUIVO + 1)
    try:
        return custos_ia.importar_planilha(db, conteudo, arquivo.filename or "")
    except custos_ia.PlanilhaInvalida as ex:
        db.rollback()
        raise HTTPException(422, str(ex)) from None


@router.get("/planilha-ia")
def importacoes(db: Session = Depends(sessao)):
    return {"itens": [{"id": i.id, "inicio": i.inicio.isoformat(), "fim": i.fim.isoformat(),
                       "custo_usd": float(i.custo_usd), "criado_em": i.criado_em.isoformat()}
                      for i in db.scalars(select(IaImportacao).order_by(IaImportacao.id.desc()).limit(20))]}
