"""Consultas de apoio (exigem login, sem empresa): tributação da reforma (IBS/CBS) e retenções de um serviço."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from app.consulta import retencoes, tributaria

router = APIRouter(prefix="/api/consulta", tags=["consulta"])


def _texto(q: str) -> str:
    q = " ".join((q or "").split())
    if len(q) < 2:
        raise HTTPException(422, "Digite o serviço, o item da LC 116, o código de tributação nacional ou a NBS.")
    return q[:120]


def _valor(v: str | None, nome: str) -> Decimal | None:
    if not v:
        return None
    try:
        d = Decimal(v.replace(".", "").replace(",", ".") if "," in v else v)
    except InvalidOperation:
        raise HTTPException(422, f"{nome} inválido.") from None
    if d < 0 or d > Decimal("999999999"):
        raise HTTPException(422, f"{nome} inválido.")
    return d


@router.get("/tributaria")
async def consulta_tributaria(q: str = Query("", max_length=200)):
    return await run_in_threadpool(tributaria.consultar, _texto(q), date.today())


@router.get("/retencoes")
async def consulta_retencoes(q: str = Query("", max_length=200), valor: str | None = Query(None, max_length=20),
                             simples: bool = False, aliquota_iss: str | None = Query(None, max_length=8)):
    aliq = _valor(aliquota_iss, "Alíquota do ISS")
    if aliq is not None and aliq > 5:
        raise HTTPException(422, "A alíquota do ISS vai de 2% a 5%.")
    return await run_in_threadpool(retencoes.consultar, _texto(q), _valor(valor, "Valor"), simples, date.today(), aliq)


@router.get("/sugestoes")
def sugestoes(q: str = Query("", max_length=120)):
    """Sugestões enquanto digita (itens da LC 116 pelo começo do código ou pelas palavras do serviço)."""
    return tributaria.sugerir(" ".join((q or "").split()) + (" " if q.endswith(" ") else ""))
