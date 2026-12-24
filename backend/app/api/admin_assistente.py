"""Administração: aba "Assistente IA" (provedores, chaves cifradas, modelos, liberação, limites e uso).

A chave de cada provedor é cifrada com a chave-mestra e nunca volta inteira: a tela mostra só o final.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.admin import exigir_admin
from app.assistente import configuracao, instrucao, provedores
from app.core import cripto
from app import custos_ia
from app.core.db import sessao
from app.models import Escritorio, IaAuditoria, IaConfig, IaProvedor, IaUso, agora

router = APIRouter(prefix="/api/admin/assistente", tags=["admin"], dependencies=[Depends(exigir_admin)])


def _utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _provedor_out(pid: str, p: IaProvedor | None) -> dict:
    meta = provedores.PROVEDORES[pid]
    return {"id": pid, "nome": meta["nome"], "aviso": meta.get("aviso"),
            "tem_chave": bool(p and p.chave_cifrada), "final_chave": p.final_chave if p else None,
            "teste_ok": p.teste_ok if p else None, "teste_msg": p.teste_msg if p else None,
            "testado_em": _utc(p.testado_em) if p else None}


def _config_out(db: Session, c: IaConfig) -> dict:
    provs = {p.id: p for p in db.scalars(select(IaProvedor))}
    ids = c.escritorios or []
    escs = {e.id: e.nome for e in db.scalars(select(Escritorio).where(Escritorio.id.in_(ids)))} if ids else {}
    return {
        "ligado": c.ligado, "provedor": c.provedor, "modelo": c.modelo, "esforco": c.esforco,
        "provedor_reserva": c.provedor_reserva, "modelo_reserva": c.modelo_reserva,
        "liberar_todos": c.liberar_todos, "liberar_teste": c.liberar_teste,
        "escritorios": [{"id": i, "nome": escs.get(i, f"#{i}")} for i in ids],
        "limites": configuracao.limites(c), "precos": c.precos or {},
        "provedores": [_provedor_out(pid, provs.get(pid)) for pid in provedores.PROVEDORES],
        "instrucao": {"versao": instrucao.VERSAO, "texto": instrucao.SISTEMA},
        "esforcos": list(configuracao.ESFORCOS),
    }


@router.get("")
def obter(db: Session = Depends(sessao)):
    c = configuracao.obter(db)
    db.commit()
    return _config_out(db, c)


class LimitesIn(BaseModel):
    mensagens_minuto: int = Field(ge=1, le=120)
    mensagens_dia: int = Field(ge=1, le=10000)
    tokens_mes_escritorio: int = Field(ge=1000, le=1_000_000_000)
    caracteres_mensagem: int = Field(ge=100, le=10000)
    ferramentas_mensagem: int = Field(ge=1, le=30)


class ConfigIn(BaseModel):
    ligado: bool
    provedor: str | None = None
    modelo: str | None = Field(None, max_length=120)
    esforco: str | None = Field(None, pattern="^(low|medium|high)$")
    provedor_reserva: str | None = None
    modelo_reserva: str | None = Field(None, max_length=120)
    liberar_todos: bool = False
    liberar_teste: bool = False
    escritorios: list[int] = Field(default_factory=list, max_length=500)
    limites: LimitesIn
    precos: dict[str, list[float]] = Field(default_factory=dict)


def _prov(v: str | None) -> str | None:
    v = (v or "").strip() or None
    if v is not None and v not in provedores.PROVEDORES:
        raise HTTPException(422, "Provedor desconhecido.")
    return v


@router.put("")
def salvar(d: ConfigIn, db: Session = Depends(sessao)):
    c = configuracao.obter(db)
    prov, reserva = _prov(d.provedor), _prov(d.provedor_reserva)
    modelo, modelo_res = (d.modelo or "").strip() or None, (d.modelo_reserva or "").strip() or None
    if d.ligado:
        if not (prov and modelo):
            raise HTTPException(422, "Para ligar, escolha o provedor e o modelo principal.")
        if not configuracao.chave(db, prov):
            raise HTTPException(422, "Cadastre a chave do provedor principal antes de ligar.")
    if reserva and not modelo_res:
        raise HTTPException(422, "Informe o modelo reserva.")
    for pr in d.precos.values():
        if len(pr) != 2 or any(x < 0 for x in pr):
            raise HTTPException(422, "Preço: informe entrada e saída por milhão de tokens.")
    existentes = set(db.scalars(select(Escritorio.id).where(Escritorio.id.in_(d.escritorios))))
    c.ligado, c.provedor, c.modelo, c.esforco = d.ligado, prov, modelo, d.esforco
    c.provedor_reserva, c.modelo_reserva = reserva, modelo_res if reserva else None
    c.liberar_todos, c.liberar_teste = d.liberar_todos, d.liberar_teste
    c.escritorios = [i for i in dict.fromkeys(d.escritorios) if i in existentes]
    c.limites, c.precos = d.limites.model_dump(), {k[:120]: v for k, v in d.precos.items()}
    db.commit()
    return _config_out(db, c)


class ChaveIn(BaseModel):
    chave: str = Field(min_length=10, max_length=400)


def _provedor(db: Session, pid: str) -> IaProvedor:
    if pid not in provedores.PROVEDORES:
        raise HTTPException(404, "Provedor desconhecido.")
    p = db.get(IaProvedor, pid)
    if p is None:
        p = IaProvedor(id=pid)
        db.add(p)
    return p


@router.put("/provedores/{pid}/chave")
def salvar_chave(pid: str, d: ChaveIn, db: Session = Depends(sessao)):
    p = _provedor(db, pid)
    chave = d.chave.strip()
    p.chave_cifrada, p.final_chave = cripto.cifrar_texto(chave), chave[-4:]
    p.teste_ok = p.teste_msg = p.testado_em = None
    db.commit()
    return _provedor_out(pid, p)


@router.delete("/provedores/{pid}/chave")
def apagar_chave(pid: str, db: Session = Depends(sessao)):
    p = _provedor(db, pid)
    c = configuracao.obter(db)
    if c.ligado and c.provedor == pid:
        raise HTTPException(409, "Este é o provedor principal do assistente ligado. Desligue ou troque antes.")
    p.chave_cifrada = p.final_chave = None
    p.teste_ok = p.teste_msg = p.testado_em = None
    if c.provedor_reserva == pid:
        c.provedor_reserva = c.modelo_reserva = None
    db.commit()
    return _provedor_out(pid, p)


@router.post("/provedores/{pid}/testar")
def testar(pid: str, db: Session = Depends(sessao)):
    """Lista os modelos com a chave (não gasta tokens) e guarda o resultado."""
    p = _provedor(db, pid)
    chave = configuracao.chave(db, pid)
    if not chave:
        raise HTTPException(409, "Cadastre a chave primeiro.")
    try:
        modelos = provedores.fabrica_modelos(pid, chave)
        p.teste_ok, p.teste_msg = True, f"Conexão ok: {len(modelos)} modelos disponíveis."
    except provedores.ErroProvedor as ex:
        modelos, p.teste_ok, p.teste_msg = [], False, str(ex)
    p.testado_em = agora()
    db.commit()
    return {**_provedor_out(pid, p), "modelos": modelos}


@router.get("/provedores/{pid}/modelos")
def modelos(pid: str, db: Session = Depends(sessao)):
    _provedor(db, pid)
    db.rollback()
    chave = configuracao.chave(db, pid)
    if not chave:
        raise HTTPException(409, "Cadastre a chave primeiro.")
    try:
        return {"modelos": provedores.fabrica_modelos(pid, chave)}
    except provedores.ErroProvedor as ex:
        raise HTTPException(502, str(ex)) from None


@router.get("/escritorios")
def escritorios(db: Session = Depends(sessao)):
    """Lista curta para escolher quem tem o assistente liberado."""
    return [{"id": e.id, "nome": e.nome, "situacao": e.situacao}
            for e in db.scalars(select(Escritorio).order_by(Escritorio.nome))]


@router.get("/uso")
def uso(dias: int = Query(30, ge=1, le=365), db: Session = Depends(sessao)):
    c = configuracao.obter(db)
    db.rollback()
    precos = c.precos or {}
    desde = agora() - timedelta(days=dias)
    linhas = list(db.scalars(select(IaUso).where(IaUso.criado_em >= desde)))
    notas = list(db.scalars(select(IaAuditoria).where(IaAuditoria.criado_em >= desde,
                                                      IaAuditoria.ferramenta == "emitir_nota",
                                                      IaAuditoria.nota_id.is_not(None))))

    prop = custos_ia.proporcao_cache(linhas)

    def custo(u: IaUso) -> float:  # tabela oficial (cache e fora do pico) ou o preço informado
        v = custos_ia.custo_linha(u.provedor, u.modelo, u.criado_em, u.tokens_entrada, u.tokens_cache, u.tokens_saida,
                                  precos, prop)
        return v or 0.0

    por_dia: dict[str, dict] = defaultdict(lambda: {"mensagens": 0, "tokens": 0, "custo": 0.0, "erros": 0})
    por_esc: dict[int, dict] = defaultdict(lambda: {"mensagens": 0, "tokens": 0, "custo": 0.0, "notas": 0})
    for u in linhas:
        dia = _utc(u.criado_em).astimezone(timezone(timedelta(hours=-3))).date().isoformat()
        for alvo in (por_dia[dia], por_esc[u.escritorio_id]):
            alvo["mensagens"] += 1
            alvo["tokens"] += u.tokens_entrada + u.tokens_saida
            alvo["custo"] += custo(u)
        if u.erro:
            por_dia[dia]["erros"] += 1
    for a in notas:
        por_esc[a.escritorio_id]["notas"] += 1
    nomes = {e.id: e.nome for e in db.scalars(select(Escritorio).where(Escritorio.id.in_(list(por_esc))))}
    return {
        "dias": dias,
        "totais": {"mensagens": len(linhas), "tokens": sum(u.tokens_entrada + u.tokens_saida for u in linhas),
                   "custo": round(sum(custo(u) for u in linhas), 4), "erros": sum(1 for u in linhas if u.erro),
                   "notas": len(notas),
                   "sem_preco": sorted({u.modelo for u in linhas if u.modelo and u.modelo not in precos
                                        and not custos_ia.oficial(u.provedor, u.modelo)}),
                   "cache": sum(u.tokens_cache or 0 for u in linhas),
                   "oficiais": sorted({u.modelo for u in linhas if custos_ia.oficial(u.provedor, u.modelo)})},
        "por_dia": [{"dia": k, **{**v, "custo": round(v["custo"], 4)}} for k, v in sorted(por_dia.items())],
        "por_escritorio": sorted([{"id": k, "nome": nomes.get(k, f"#{k}"), **{**v, "custo": round(v["custo"], 4)}}
                                  for k, v in por_esc.items()], key=lambda x: -x["mensagens"]),
    }
