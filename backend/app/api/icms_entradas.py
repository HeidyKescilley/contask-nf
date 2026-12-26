"""ICMS na entrada (DF): manifesto das notas, ST, DIFAL e antecipação item a item, resumo do mês e guias (DAR).

Só calcula para empresa contribuinte do ICMS confirmada pelo escritório. Nada sai do servidor: o DAR é emitido pela
pessoa no portal da Receita do DF (captcha), e o sistema só registra o que foi emitido.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.escopo import escritorio_atual, obter_empresa
from app.core.db import sessao
from app.icms import analise, calculo, regras
from app.models import Empresa, IcmsAjuste, IcmsConfig, IcmsGuia, IcmsManifesto, NfeEntrada

router = APIRouter(prefix="/api", tags=["icms-entrada"])
MAX_NOTAS_MES = 400


def _usuario_id(request: Request) -> int | None:
    u = getattr(request.state, "usuario", None)
    return u.id if u is not None else None


def _liberado(db: Session, e: Empresa) -> tuple[bool, str]:
    c = db.get(IcmsConfig, e.id)
    if c is None or c.contribuinte is None:
        return False, "Confirme se a empresa é contribuinte do ICMS para calcular."
    if not c.contribuinte:
        return False, "A empresa não é contribuinte do ICMS: não há ST, DIFAL nem antecipação na entrada."
    if (e.uf or "").upper() != analise.UF_ATENDIDA:
        return False, "Por enquanto o cálculo vale só para empresas do Distrito Federal (a tabela de ST é a do DF)."
    return True, ""


def _exigir_liberado(db: Session, e: Empresa) -> None:
    ok, motivo = _liberado(db, e)
    if not ok:
        raise HTTPException(409, motivo)


def _config_json(db: Session, e: Empresa) -> dict:
    c = analise.config_da(db, e)
    ok, motivo = _liberado(db, e)
    return {
        "contribuinte": c.contribuinte, "simples": c.simples, "simples_cadastro": analise.simples_do_cadastro(db, e),
        "antecipacao": bool(c.antecipacao), "credenciada": bool(c.credenciada), "destinacao_padrao": c.destinacao_padrao,
        "uf": e.uf, "uf_atendida": analise.UF_ATENDIDA, "liberado": ok, "motivo": motivo,
        "cnaes": analise.cnaes(e), "sugestao_contribuinte": analise.contribuinte_sugerido(db, e),
        "destinacoes": [{"id": k, "rotulo": v} for k, v in calculo.DESTINACOES.items()],
        "tratamentos": [{"id": k, "rotulo": v} for k, v in calculo.TRATAMENTOS.items()],
        "portal_dar": regras.guias()["portal"],
    }


@router.get("/empresas/{empresa_id}/icms/config")
def ver_config(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    return _config_json(db, obter_empresa(db, empresa_id, esc))


class PedidoConfig(BaseModel):
    contribuinte: bool | None = None
    simples: bool | None = None
    antecipacao: bool = False
    credenciada: bool = False
    destinacao_padrao: str | None = None


@router.put("/empresas/{empresa_id}/icms/config")
def salvar_config(empresa_id: int, p: PedidoConfig, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    if p.destinacao_padrao and p.destinacao_padrao not in calculo.DESTINACOES:
        raise HTTPException(422, "Destinação inválida.")
    c = db.get(IcmsConfig, e.id)
    if c is None:
        c = IcmsConfig(empresa_id=e.id)
        db.add(c)
    c.contribuinte, c.simples, c.antecipacao, c.credenciada = p.contribuinte, p.simples, p.antecipacao, p.credenciada
    c.destinacao_padrao = p.destinacao_padrao or None
    db.commit()
    return _config_json(db, e)


def _mes(v: str | None) -> tuple[date, date]:
    if not v:
        hoje = date.today()
        v = f"{hoje.year}-{hoje.month:02d}"
    try:
        ini = date.fromisoformat(f"{v}-01")
    except ValueError:
        raise HTTPException(422, "Mês inválido: use AAAA-MM.") from None
    fim = (ini.replace(day=28) + timedelta(days=4)).replace(day=1)
    return ini, fim


def _notas_do_mes(db: Session, e: Empresa, ini: date, fim: date) -> list[NfeEntrada]:
    """Com manifesto, pelo mês da chegada (fato gerador); sem manifesto, pelo mês da emissão."""
    dt_ini, dt_fim = datetime.combine(ini, datetime.min.time()), datetime.combine(fim, datetime.min.time())
    q = (select(NfeEntrada).outerjoin(IcmsManifesto, IcmsManifesto.nfe_entrada_id == NfeEntrada.id)
         .where(NfeEntrada.empresa_id == e.id, NfeEntrada.situacao == "autorizada",
                or_(NfeEntrada.modelo.is_(None), NfeEntrada.modelo != "65"),
                or_(and_(IcmsManifesto.nfe_entrada_id.is_not(None), IcmsManifesto.data_chegada >= ini, IcmsManifesto.data_chegada < fim),
                    and_(IcmsManifesto.nfe_entrada_id.is_(None), NfeEntrada.data_emissao >= dt_ini, NfeEntrada.data_emissao < dt_fim)))
         .order_by(NfeEntrada.data_emissao, NfeEntrada.id).limit(MAX_NOTAS_MES))
    return list(db.scalars(q))


def _nota_json(a: analise.NotaAnalisada) -> dict:
    n = a.nota
    return {
        "id": n.id, "chave": n.chave, "numero": n.numero, "serie": n.serie, "emitente_nome": n.emitente_nome,
        "emitente_doc": n.emitente_doc, "emitente_uf": n.emitente_uf, "data_emissao": n.data_emissao,
        "valor_total": n.valor_total, "completa": a.xml is not None,
        "manifesto": None if a.manifesto is None else {
            "destinacao": a.manifesto.destinacao, "data_chegada": a.manifesto.data_chegada},
        "itens": len(a.itens), "totais": analise.totais(a.itens),
    }


@router.get("/empresas/{empresa_id}/icms/notas")
def listar(empresa_id: int, mes: str | None = None, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    _exigir_liberado(db, e)
    ini, fim = _mes(mes)
    p = analise.perfil(db, e)
    analisadas = [analise.analisar(db, n, p) for n in _notas_do_mes(db, e, ini, fim)]
    emitidas = list(db.scalars(select(IcmsGuia).where(IcmsGuia.empresa_id == e.id)))
    no_mes = [a for a in analisadas if a.manifesto is not None]
    tot = analise.totais([r for a in no_mes for r in a.itens])
    return {
        "mes": ini.strftime("%Y-%m"), "limite": MAX_NOTAS_MES, "notas": [_nota_json(a) for a in analisadas],
        "resumo": {**tot, "sem_manifesto": sum(1 for a in analisadas if a.manifesto is None),
                   "sem_xml": sum(1 for a in analisadas if a.xml is None)},
        "guias": analise.preparar_guias(no_mes, emitidas, bool(analise.config_da(db, e).credenciada)),
        "emitidas": [{"id": g.id, "tipo": g.tipo, "mes": g.mes, "valor": g.valor, "itens": len(g.itens or []),
                      "criado_em": g.criado_em} for g in emitidas if g.mes == ini.strftime("%Y-%m")],
    }


def _nota(db: Session, nota_id: int, esc: int) -> tuple[NfeEntrada, Empresa]:
    n = db.get(NfeEntrada, nota_id)
    e = db.get(Empresa, n.empresa_id) if n else None
    if n is None or e is None or e.escritorio_id != esc:
        raise HTTPException(404, "Nota não encontrada.")
    return n, e


class PedidoManifesto(BaseModel):
    notas: list[int] = Field(min_length=1, max_length=MAX_NOTAS_MES)
    destinacao: str | None = None  # vazio = tira o manifesto
    data_chegada: date | None = None  # vazio = a data de emissão de cada nota


@router.put("/empresas/{empresa_id}/icms/manifesto")
def manifestar(empresa_id: int, p: PedidoManifesto, request: Request, db: Session = Depends(sessao),
               esc: int = Depends(escritorio_atual)):
    """Manifesto em lote: a mesma destinação (e, se informada, a mesma data de chegada) para várias notas."""
    e = obter_empresa(db, empresa_id, esc)
    _exigir_liberado(db, e)
    if p.destinacao is not None and p.destinacao not in calculo.DESTINACOES:
        raise HTTPException(422, "Destinação inválida.")
    notas = list(db.scalars(select(NfeEntrada).where(NfeEntrada.empresa_id == e.id, NfeEntrada.id.in_(set(p.notas)))))
    if len(notas) != len(set(p.notas)):
        raise HTTPException(404, "Nota não encontrada.")
    uid = _usuario_id(request)
    for n in notas:
        m = db.get(IcmsManifesto, n.id)
        if p.destinacao is None:
            if m is not None:
                db.delete(m)
            continue
        emissao = n.data_emissao.date() if n.data_emissao else date.today()
        chegada = p.data_chegada or (m.data_chegada if m else emissao)
        if chegada < emissao:
            raise HTTPException(422, f"A chegada da nota {n.numero} não pode ser antes da emissão "
                                     f"({emissao.strftime('%d/%m/%Y')}).")
        if m is None:
            m = IcmsManifesto(nfe_entrada_id=n.id, empresa_id=e.id)
            db.add(m)
        m.destinacao, m.data_chegada, m.usuario_id = p.destinacao, chegada, uid
    db.commit()
    return {"notas": len(notas)}


@router.get("/icms/notas/{nota_id}")
def detalhe(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n, e = _nota(db, nota_id, esc)
    _exigir_liberado(db, e)
    a = analise.analisar(db, n, analise.perfil(db, e))
    if a.xml is None:
        raise HTTPException(409, "O XML completo desta nota ainda não chegou: sem ele não há itens para calcular.")
    aj = analise.ajustes_da(db, n.id)
    return {**_nota_json(a), "finalidade_nota": a.xml.finalidade, "ind_ie_dest": a.xml.ind_ie_dest,
            "fornecedor_simples": a.xml.emitente_simples,
            "itens_detalhe": [analise.item_json(r, aj.get(r.item.n_item)) for r in a.itens]}


class PedidoAjuste(BaseModel):
    destinacao: str | None = None
    tratamento: str = "auto"
    regra_id: str | None = Field(default=None, max_length=40)
    aliquota_interna: Decimal | None = Field(default=None, ge=0, le=60)  # %
    mva: Decimal | None = Field(default=None, ge=0, le=1000)  # %
    mesmo_ncm: bool = False  # replica para os itens desta nota com o mesmo NCM


@router.put("/icms/notas/{nota_id}/itens/{n_item}")
def ajustar_item(nota_id: int, n_item: int, p: PedidoAjuste, request: Request, db: Session = Depends(sessao),
                 esc: int = Depends(escritorio_atual)):
    n, e = _nota(db, nota_id, esc)
    _exigir_liberado(db, e)
    if p.destinacao is not None and p.destinacao not in calculo.DESTINACOES:
        raise HTTPException(422, "Destinação inválida.")
    if p.tratamento not in calculo.TRATAMENTOS:
        raise HTTPException(422, "Tributação inválida.")
    if p.regra_id and regras.por_id(p.regra_id) is None:
        raise HTTPException(422, "Regra de ST não encontrada na tabela.")
    x = analise.ler_nota(n)
    if x is None:
        raise HTTPException(409, "O XML completo desta nota ainda não chegou.")
    alvo = next((i for i in x.itens if i.n_item == n_item), None)
    if alvo is None:
        raise HTTPException(404, "Item não encontrado na nota.")
    itens = [i for i in x.itens if i.ncm == alvo.ncm] if p.mesmo_ncm else [alvo]
    existentes = analise.ajustes_da(db, n.id)
    uid = _usuario_id(request)
    for i in itens:
        a = existentes.get(i.n_item)
        if a is None:
            a = IcmsAjuste(nfe_entrada_id=n.id, n_item=i.n_item)
            db.add(a)
        a.destinacao, a.tratamento, a.regra_id = p.destinacao, p.tratamento, p.regra_id
        a.aliquota_interna, a.mva, a.usuario_id = p.aliquota_interna, p.mva, uid
    db.commit()
    return {"itens": [i.n_item for i in itens]}


@router.delete("/icms/notas/{nota_id}/itens/{n_item}")
def desfazer_ajuste(nota_id: int, n_item: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n, e = _nota(db, nota_id, esc)
    _exigir_liberado(db, e)
    a = analise.ajustes_da(db, n.id).get(n_item)
    if a is not None:
        db.delete(a)
        db.commit()
    return {"ok": True}


class PedidoGuia(BaseModel):
    tipo: str
    mes: str = Field(pattern=r"^\d{4}-\d{2}$")
    valor: Decimal = Field(gt=0)
    itens: list[str] = Field(min_length=1, max_length=5000)


@router.post("/empresas/{empresa_id}/icms/guias", status_code=201)
def registrar_guia(empresa_id: int, p: PedidoGuia, request: Request, db: Session = Depends(sessao),
                   esc: int = Depends(escritorio_atual)):
    """Registra o DAR que a pessoa emitiu no portal: os itens saem das próximas guias preparadas."""
    e = obter_empresa(db, empresa_id, esc)
    _exigir_liberado(db, e)
    if p.tipo not in analise.TITULO_GUIA:
        raise HTTPException(422, "Tipo de guia inválido.")
    ids = {int(x.split("-")[0]) for x in p.itens if x.split("-")[0].isdigit()}
    donas = set(db.scalars(select(NfeEntrada.id).where(NfeEntrada.empresa_id == e.id, NfeEntrada.id.in_(ids))))
    if not ids or ids != donas:
        raise HTTPException(404, "Item de nota não encontrado.")
    g = IcmsGuia(empresa_id=e.id, tipo=p.tipo, mes=p.mes, valor=p.valor, itens=p.itens, usuario_id=_usuario_id(request))
    db.add(g)
    db.commit()
    return {"id": g.id}


@router.delete("/icms/guias/{guia_id}")
def apagar_guia(guia_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    g = db.get(IcmsGuia, guia_id)
    e = db.get(Empresa, g.empresa_id) if g else None
    if g is None or e is None or e.escritorio_id != esc:
        raise HTTPException(404, "Guia não encontrada.")
    db.delete(g)
    db.commit()
    return {"ok": True}


@router.get("/icms/regras")
def buscar_regras(q: str = Query("", max_length=60), esc: int = Depends(escritorio_atual)):
    """Linhas da tabela de ST do DF por NCM, CEST ou descrição, para escolher a regra de um item."""
    t = q.strip().lower()
    dig = regras.digitos(t)
    out = []
    for r in regras.tabela():
        if (dig and (any(c.startswith(dig) for c in r.cest) or any(dig.startswith(p) or p.startswith(dig) for p in r.ncm))) \
                or (not dig and t and t in r.descricao.lower()):
            out.append(analise._regra(r))
        if len(out) >= 30:
            break
    return {"regras": out}
