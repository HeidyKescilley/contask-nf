"""Notas buscadas direto no ISSNet do DF: situação por empresa e inscrição (CF/DF) que falta."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.escopo import escritorio_atual, obter_empresa
from app.core.db import sessao
from app.jobs import issnet
from app.models import Empresa, IssnetSync

router = APIRouter(prefix="/api", tags=["issnet"])


class Inscricao(BaseModel):
    inscricao: str


def _item(db: Session, e: Empresa, s: IssnetSync | None) -> dict:
    df = issnet.eh_do_df(e, db)
    return {
        "empresa_id": e.id, "nome": e.apelido or e.razao_social, "cnpj": e.cnpj, "do_df": df,
        "situacao": s.situacao if s else "nunca", "pendente": bool(s and s.pendente),
        "inscricao": s.inscricao if s else None,
        # No Simples a emissão saiu do ISSNet em 11/2026: a falta da inscrição só esconde as notas de 10/2026
        "falta_inscricao": bool(df and s and s.falta_inscricao), "simples": issnet.eh_simples(e),
        "ultima_busca_em": s.ultima_busca_em if s else None, "notas_novas": s.notas_novas if s else 0,
        "ultimo_erro": s.ultimo_erro if s else None,
        "proxima_em": s.proxima_em if s else None, "numeros_faltando": s.numeros_faltando if s else None,
        "recebidas_falha_desde": s.recebidas_falha_desde if s else None,
    }


@router.get("/issnet")
def painel(db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    itens = [_item(db, e, s) for e, s in db.execute(
        select(Empresa, IssnetSync).outerjoin(IssnetSync, IssnetSync.empresa_id == Empresa.id)
        .where(Empresa.escritorio_id == esc, Empresa.ativa).order_by(Empresa.razao_social)).all()]

    def conta(f) -> int:
        return sum(1 for i in itens if f(i))
    return {
        "desde": issnet.INICIO, "empresas": len(itens), "notas_novas": sum(i["notas_novas"] for i in itens),
        "em_dia": conta(lambda i: i["situacao"] == "em_dia"), "buscando": conta(lambda i: i["situacao"] == "buscando"),
        "na_fila": conta(lambda i: i["pendente"] and i["situacao"] != "buscando"),
        # Pendências só das empresas do DF: nas outras, o ISSNet é um complemento e nem sempre as reconhece
        "sem_inscricao": [i for i in itens if i["falta_inscricao"] and not i["simples"]],
        "sem_autorizacao": [i for i in itens if i["do_df"] and i["situacao"] == "sem_autorizacao"],
        "com_erro": [i for i in itens if i["do_df"] and i["situacao"] == "erro" and not i["recebidas_falha_desde"]],
        "com_numeros_faltando": [i for i in itens if i["numeros_faltando"]],
        "recebidas_sem_resposta": [i for i in itens if i["recebidas_falha_desde"]],
    }


@router.get("/empresas/{empresa_id}/issnet")
def da_empresa(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    return _item(db, e, db.get(IssnetSync, e.id))


@router.put("/empresas/{empresa_id}/issnet")
def informar_inscricao(empresa_id: int, dados: Inscricao, db: Session = Depends(sessao),
                       esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    if not issnet.eh_do_df(e, db):
        raise HTTPException(409, "A inscrição no CF/DF só vale para empresa do Distrito Federal.")
    im = issnet.normalizar_inscricao(dados.inscricao)
    if im is None:
        raise HTTPException(422, "Confira a inscrição: o CF/DF tem 13 dígitos e começa com 07 ou 08.")
    s = issnet.marcar(db, e.id, prioridade=1)
    if im != s.inscricao:
        s.inscricao, s.ultimo_numero = im, None  # numeração de outra inscrição: relê desde 10/2026
    s.falta_inscricao = False
    db.commit()
    return _item(db, e, s)
