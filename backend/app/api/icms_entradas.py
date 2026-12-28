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
import re

from app.models import Empresa, IcmsAjuste, IcmsAnalise, IcmsConfig, IcmsGuia, IcmsManifesto, NfeEntrada, Usuario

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


def _nota_json(a: analise.NotaAnalisada, an: IcmsAnalise | None = None, situacao: str = "") -> dict:
    n = a.nota
    previsto = sum((analise.imposto_do_item(r, None)[1] for r in a.itens), Decimal(0))
    return {
        "id": n.id, "chave": n.chave, "numero": n.numero, "serie": n.serie, "emitente_nome": n.emitente_nome,
        "emitente_doc": n.emitente_doc, "emitente_uf": n.emitente_uf, "data_emissao": n.data_emissao,
        "valor_total": n.valor_total, "completa": a.xml is not None,
        "manifesto": None if a.manifesto is None else {
            "destinacao": a.manifesto.destinacao, "data_chegada": a.manifesto.data_chegada},
        "itens": len(a.itens), "totais": analise.totais(a.itens),
        "situacao": situacao, "analisada": an is not None,
        "imposto": float(an.total) if an is not None else float(previsto),
    }


def _bate(a: analise.NotaAnalisada, q: str) -> bool:
    if not q:
        return True
    n, t, dig = a.nota, q.lower(), re.sub(r"\D", "", q)
    textos = [n.emitente_nome or "", *(i.item.descricao for i in a.itens)]
    numeros = [n.chave or "", n.numero or "", n.emitente_doc or "", f"{n.valor_total or 0:.2f}".replace(".", ",")]
    return any(t in x.lower() for x in textos) or (bool(dig) and any(dig in re.sub(r"\D", "", x) for x in numeros))


@router.get("/empresas/{empresa_id}/icms/notas")
def listar(empresa_id: int, mes: str | None = None, situacao: str = "", q: str = Query("", max_length=80),
           db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Notas de outros estados do mês da chegada, com a situação de cada uma. A compra dentro do DF fica fora:
    não há ST, antecipação nem DIFAL na entrada."""
    e = obter_empresa(db, empresa_id, esc)
    _exigir_liberado(db, e)
    if situacao and situacao not in analise.SITUACOES:
        raise HTTPException(422, "Situação inválida.")
    ini, fim = _mes(mes)
    p = analise.perfil(db, e)
    todas = _notas_do_mes(db, e, ini, fim)
    de_fora = [n for n in todas if (n.emitente_uf or "").upper() != analise.UF_ATENDIDA]
    analisadas = [analise.analisar(db, n, p) for n in de_fora]
    emitidas = list(db.scalars(select(IcmsGuia).where(IcmsGuia.empresa_id == e.id)))
    pagos = analise.pagos_de(emitidas)
    feitas = {x.nfe_entrada_id: x for x in db.scalars(select(IcmsAnalise).where(
        IcmsAnalise.nfe_entrada_id.in_([n.id for n in de_fora])))} if de_fora else {}
    linhas = []
    contagem = {k: 0 for k in analise.SITUACOES}
    a_recolher = previsto = Decimal(0)
    for a in analisadas:
        an = feitas.get(a.nota.id)
        sit = analise.situacao(a.xml is not None, a.manifesto, an, pagos)
        contagem[sit] += 1
        j = _nota_json(a, an, sit)
        if an is not None:
            a_recolher += an.total
        else:
            previsto += Decimal(str(j["imposto"]))
        if (not situacao or situacao == sit) and _bate(a, q.strip()):
            linhas.append(j)
    com_analise = [(a.nota, a.manifesto, feitas[a.nota.id]) for a in analisadas
                   if a.nota.id in feitas and a.manifesto is not None]
    return {
        "mes": ini.strftime("%Y-%m"), "limite": MAX_NOTAS_MES, "notas": linhas,
        "resumo": {"a_recolher": float(a_recolher), "previsto": float(previsto), "situacoes": contagem,
                   "total": len(analisadas), "internas": len(todas) - len(de_fora),
                   "sem_manifesto": contagem["aguardando_manifesto"], "sem_xml": contagem["sem_xml"]},
        "guias": analise.preparar_guias_analisadas(com_analise, emitidas, bool(analise.config_da(db, e).credenciada)),
        "emitidas": [{"id": g.id, "tipo": g.tipo, "mes": g.mes, "valor": g.valor, "itens": len(g.itens or []),
                      "criado_em": g.criado_em} for g in emitidas if g.mes == ini.strftime("%Y-%m")],
    }


def _nota(db: Session, nota_id: int, esc: int) -> tuple[NfeEntrada, Empresa]:
    n = db.get(NfeEntrada, nota_id)
    e = db.get(Empresa, n.empresa_id) if n else None
    if n is None or e is None or e.escritorio_id != esc:
        raise HTTPException(404, "Nota não encontrada.")
    return n, e


def _sem_analise(db: Session, ids: list[int]) -> None:
    """Nota analisada fica travada: o valor guardado é o que vai para a guia."""
    feitas = list(db.scalars(select(NfeEntrada.numero).join(IcmsAnalise, IcmsAnalise.nfe_entrada_id == NfeEntrada.id)
                             .where(NfeEntrada.id.in_(ids))))
    if feitas:
        raise HTTPException(409, f"A nota {', '.join(x or '?' for x in feitas[:5])} já foi analisada. "
                                 "Cancele a análise para mudar o manifesto ou a tributação.")


def _nome(db: Session, uid: int | None) -> str | None:
    u = db.get(Usuario, uid) if uid else None
    return u.nome if u else None


class PedidoManifesto(BaseModel):
    notas: list[int] = Field(min_length=1, max_length=MAX_NOTAS_MES)
    destinacao: str | None = None  # vazio = tira o manifesto
    data_chegada: date | None = None  # vazio = a data de emissão de cada nota


@router.put("/empresas/{empresa_id}/icms/manifesto")
def manifestar(empresa_id: int, p: PedidoManifesto, request: Request, db: Session = Depends(sessao),
               esc: int = Depends(escritorio_atual)):
    """Manifesto em lote: a mesma destinação (e, se informada, a mesma data de chegada) para várias notas.
    Vale para qualquer empresa (a destinação também separa as pastas da exportação), não só para quem calcula o ICMS."""
    e = obter_empresa(db, empresa_id, esc)
    if p.destinacao is not None and p.destinacao not in calculo.DESTINACOES:
        raise HTTPException(422, "Destinação inválida.")
    notas = list(db.scalars(select(NfeEntrada).where(NfeEntrada.empresa_id == e.id, NfeEntrada.id.in_(set(p.notas)))))
    if len(notas) != len(set(p.notas)):
        raise HTTPException(404, "Nota não encontrada.")
    _sem_analise(db, [n.id for n in notas])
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
    p = analise.perfil(db, e)
    an = db.get(IcmsAnalise, n.id)
    emitidas = list(db.scalars(select(IcmsGuia).where(IcmsGuia.empresa_id == e.id)))
    itens = []
    for r in a.itens:
        x = aj.get(r.item.n_item)
        dest_item = (x.destinacao if x else None) or (a.manifesto.destinacao if a.manifesto else "")
        auto = calculo.analisar_item(a.xml, r.item, p, a.manifesto.destinacao if a.manifesto else None,
                                     calculo.Ajuste(destinacao=x.destinacao if x else None))
        opcoes = analise.opcoes_item(a.xml, r.item, p, dest_item)
        tipo, valor, fcp = analise.imposto_do_item(r, x)
        itens.append({**analise.item_json(r, x), "v_frete": float(r.item.v_frete), "p_icms": float(r.item.p_icms),
                      "opcoes": opcoes, "sugerida": analise.sugestao_item(auto, opcoes),
                      "escolha": analise.opcao_escolhida(x), "imposto": {"tipo": tipo, "valor": float(valor), "fcp": float(fcp)}})
    m = a.manifesto
    return {**_nota_json(a, an, analise.situacao(True, m, an, analise.pagos_de(emitidas))),
            "finalidade_nota": a.xml.finalidade, "ind_ie_dest": a.xml.ind_ie_dest,
            "fornecedor_simples": a.xml.emitente_simples,
            "regime_fornecedor": "Simples Nacional" if a.xml.emitente_simples else "Regime normal",
            "manifesto_por": None if m is None else {"nome": _nome(db, m.usuario_id), "em": m.atualizado_em},
            "analise": None if an is None else {
                "nome": _nome(db, an.usuario_id), "em": an.analisado_em, "observacao": an.observacao,
                "sem_incidencia": an.sem_incidencia, "total": float(an.total), "itens": an.itens},
            "itens_detalhe": itens}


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
    _sem_analise(db, [n.id])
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
        # ajuste à mão (MVA ou alíquota de pauta, protocolo...) também conta como escolha na análise
        a.aliquota_interna, a.mva, a.usuario_id = p.aliquota_interna, p.mva, uid
        a.opcao = "manual" if p.tratamento != "auto" else None
    db.commit()
    return {"itens": [i.n_item for i in itens]}


@router.delete("/icms/notas/{nota_id}/itens/{n_item}")
def desfazer_ajuste(nota_id: int, n_item: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n, e = _nota(db, nota_id, esc)
    _exigir_liberado(db, e)
    _sem_analise(db, [n.id])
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


# ---------------------------------------------------------------------------------------------------------------
# Manifesto da nota item a item: a sugestão do sistema ao lado da destinação escolhida pela pessoa
# ---------------------------------------------------------------------------------------------------------------

def _sugestao_destinacao(p: calculo.Perfil, padrao: str | None, i) -> tuple[str, str]:
    achado = regras.achar(i.ncm, i.cest)
    sug, motivo = calculo.finalidade_sugerida(p, achado.regra.item if achado else None, i.cfop, i.ncm)
    if padrao and not sug:  # a comparação do NCM com o ramo da empresa vale mais que a destinação padrão
        return padrao, "Destinação padrão da empresa"
    return sug, motivo


@router.get("/icms/notas/{nota_id}/manifesto")
def ver_manifesto(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Vale para qualquer empresa: a destinação também separa as pastas da exportação."""
    n, e = _nota(db, nota_id, esc)
    x = analise.ler_nota(n)
    if x is None:
        raise HTTPException(409, "O XML completo desta nota ainda não chegou: sem ele não há itens para manifestar.")
    p = analise.perfil(db, e)
    padrao = analise.config_da(db, e).destinacao_padrao
    m = db.get(IcmsManifesto, n.id)
    aj = analise.ajustes_da(db, n.id)
    itens = []
    for i in x.itens:
        if i.servico:
            continue
        sug, motivo = _sugestao_destinacao(p, padrao, i)
        a = aj.get(i.n_item)
        itens.append({"n_item": i.n_item, "descricao": i.descricao, "ncm": i.ncm, "cest": i.cest, "cfop": i.cfop,
                      "valor": float(i.valor_operacao), "v_icms": float(i.v_icms), "p_icms": float(i.p_icms),
                      "v_ipi": float(i.v_ipi), "v_frete": float(i.v_frete),
                      "sugestao": sug or None, "motivo_sugestao": motivo, "segmento": (regras.segmento_do_ncm(i.ncm) or {}).get("nome"),
                      "destinacao": (a.destinacao if a and a.destinacao else None) or (m.destinacao if m else None)})
    emissao = n.data_emissao.date() if n.data_emissao else None
    return {"id": n.id, "chave": n.chave, "numero": n.numero, "serie": n.serie, "emitente_nome": n.emitente_nome,
            "emitente_doc": n.emitente_doc, "emitente_uf": n.emitente_uf, "valor_total": n.valor_total,
            "data_emissao": n.data_emissao, "interna": (n.emitente_uf or "").upper() == (e.uf or "").upper(),
            "manifesto": None if m is None else {"destinacao": m.destinacao, "data_chegada": m.data_chegada,
                                                 "nome": _nome(db, m.usuario_id), "em": m.atualizado_em},
            "data_chegada": m.data_chegada if m else emissao,
            "analisada": db.get(IcmsAnalise, n.id) is not None, "situacao": n.situacao,
            "manifestacao": n.manifestacao, "itens": itens}


class ItemManifesto(BaseModel):
    n_item: int
    destinacao: str


class PedidoManifestoNota(BaseModel):
    data_chegada: date | None = None
    itens: list[ItemManifesto] = Field(min_length=1, max_length=990)


def _ajuste_vazio(a: IcmsAjuste) -> bool:
    return not a.destinacao and (a.tratamento or "auto") == "auto" and not a.regra_id and a.mva is None \
        and a.aliquota_interna is None and not a.opcao


@router.put("/icms/notas/{nota_id}/manifesto")
def salvar_manifesto(nota_id: int, p: PedidoManifestoNota, request: Request, db: Session = Depends(sessao),
                     esc: int = Depends(escritorio_atual)):
    """A destinação da nota é a mais comum entre os itens; o item diferente fica guardado como ajuste dele."""
    n, e = _nota(db, nota_id, esc)
    _sem_analise(db, [n.id])
    x = analise.ler_nota(n)
    if x is None:
        raise HTTPException(409, "O XML completo desta nota ainda não chegou.")
    validos = {i.n_item for i in x.itens if not i.servico}
    escolhas = {it.n_item: it.destinacao for it in p.itens}
    if set(escolhas) != validos:
        raise HTTPException(422, "Indique a destinação de todos os itens da nota.")
    if any(d not in calculo.DESTINACOES for d in escolhas.values()):
        raise HTTPException(422, "Destinação inválida.")
    contagem: dict[str, int] = {}
    for d in escolhas.values():
        contagem[d] = contagem.get(d, 0) + 1
    da_nota = max(contagem, key=lambda d: (contagem[d], d == "revenda"))
    emissao = n.data_emissao.date() if n.data_emissao else date.today()
    m = db.get(IcmsManifesto, n.id)
    chegada = p.data_chegada or (m.data_chegada if m else emissao)
    if chegada < emissao:
        raise HTTPException(422, f"A chegada não pode ser antes da emissão ({emissao.strftime('%d/%m/%Y')}).")
    uid = _usuario_id(request)
    if m is None:
        m = IcmsManifesto(nfe_entrada_id=n.id, empresa_id=e.id)
        db.add(m)
    m.destinacao, m.data_chegada, m.usuario_id = da_nota, chegada, uid
    aj = analise.ajustes_da(db, n.id)
    for n_item, d in escolhas.items():
        a = aj.get(n_item)
        propria = d if d != da_nota else None
        if a is None:
            if propria is None:
                continue
            a = IcmsAjuste(nfe_entrada_id=n.id, n_item=n_item, tratamento="auto")
            db.add(a)
        if a.destinacao != propria:
            a.destinacao, a.opcao = propria, None  # a destinação mudou: a tributação escolhida antes não vale mais
            if (a.tratamento or "auto") != "auto":
                a.tratamento, a.regra_id, a.mva = "auto", None, None
        a.usuario_id = uid
        if _ajuste_vazio(a):
            db.delete(a)
    db.commit()
    return {"destinacao": da_nota, "data_chegada": chegada}


# ---------------------------------------------------------------------------------------------------------------
# Análise: a tributação de cada item escolhida entre as opções, e a conclusão que guarda os valores
# ---------------------------------------------------------------------------------------------------------------

OPCAO = re.compile(r"^(difal|antecipacao|nenhum|st:[^:]{1,60}:[aot])$")


class PedidoOpcao(BaseModel):
    opcao: str = Field(max_length=80)
    mesmo_ncm: bool = False


@router.put("/icms/notas/{nota_id}/itens/{n_item}/opcao")
def escolher_opcao(nota_id: int, n_item: int, p: PedidoOpcao, request: Request, db: Session = Depends(sessao),
                   esc: int = Depends(escritorio_atual)):
    """Grava a opção escolhida na janela do item. O ajuste (regra e MVA) vem do servidor, não da tela."""
    n, e = _nota(db, nota_id, esc)
    _exigir_liberado(db, e)
    _sem_analise(db, [n.id])
    if not OPCAO.match(p.opcao):
        raise HTTPException(422, "Opção inválida.")
    x = analise.ler_nota(n)
    if x is None:
        raise HTTPException(409, "O XML completo desta nota ainda não chegou.")
    alvo = next((i for i in x.itens if i.n_item == n_item and not i.servico), None)
    if alvo is None:
        raise HTTPException(404, "Item não encontrado na nota.")
    m = db.get(IcmsManifesto, n.id)
    if m is None:
        raise HTTPException(409, "Faça o manifesto da nota antes da análise.")
    perfil = analise.perfil(db, e)
    existentes = analise.ajustes_da(db, n.id)
    itens = [i for i in x.itens if i.ncm == alvo.ncm and not i.servico] if p.mesmo_ncm else [alvo]
    uid = _usuario_id(request)
    feitos = []
    for i in itens:
        a = existentes.get(i.n_item)
        dest = (a.destinacao if a and a.destinacao else None) or m.destinacao
        op = next((o for o in analise.opcoes_item(x, i, perfil, dest) if o["id"] == p.opcao), None)
        if op is None:
            if i.n_item == n_item:
                raise HTTPException(422, "Esta opção não vale para o item.")
            continue
        if a is None:
            a = IcmsAjuste(nfe_entrada_id=n.id, n_item=i.n_item)
            db.add(a)
        a.tratamento, a.regra_id, a.opcao = op["tratamento"], op["regra_id"], op["id"]
        a.mva = Decimal(str(op["mva_pct"])) if op["mva_pct"] is not None else None
        a.aliquota_interna, a.usuario_id = None, uid
        feitos.append(i.n_item)
    db.commit()
    return {"itens": feitos}


class PedidoAnalise(BaseModel):
    observacao: str | None = Field(default=None, max_length=2000)
    sem_incidencia: bool = False


@router.post("/icms/notas/{nota_id}/analise", status_code=201)
def concluir_analise(nota_id: int, p: PedidoAnalise, request: Request, db: Session = Depends(sessao),
                     esc: int = Depends(escritorio_atual)):
    """Quem conclui declara que escolheu a tributação de cada item. O valor de cada item fica guardado e é ele que
    vai para a guia; a nota trava até a análise ser cancelada."""
    n, e = _nota(db, nota_id, esc)
    _exigir_liberado(db, e)
    _sem_analise(db, [n.id])
    m = db.get(IcmsManifesto, n.id)
    if m is None:
        raise HTTPException(409, "Faça o manifesto da nota antes da análise.")
    x = analise.ler_nota(n)
    if x is None:
        raise HTTPException(409, "O XML completo desta nota ainda não chegou.")
    uid = _usuario_id(request)
    itens_xml = [i for i in x.itens if not i.servico]
    aj = analise.ajustes_da(db, n.id)
    if p.sem_incidencia:
        for i in itens_xml:
            a = aj.get(i.n_item)
            if a is None:
                a = IcmsAjuste(nfe_entrada_id=n.id, n_item=i.n_item)
                db.add(a)
                aj[i.n_item] = a
            a.tratamento, a.regra_id, a.mva, a.aliquota_interna, a.opcao, a.usuario_id = "nenhum", None, None, None, "nenhum", uid
        db.flush()
    faltam = [i.n_item for i in itens_xml if not analise.opcao_escolhida(aj.get(i.n_item))]
    if faltam:
        raise HTTPException(422, f"Falta escolher a tributação do{'s' if len(faltam) > 1 else ''} "
                                 f"ite{'ns' if len(faltam) > 1 else 'm'} {', '.join(map(str, faltam))}.")
    a_nota = analise.analisar(db, n, analise.perfil(db, e))
    guardados, total = [], Decimal(0)
    for r in a_nota.itens:
        tipo, valor, fcp = analise.imposto_do_item(r, aj.get(r.item.n_item))
        guardados.append({"n_item": r.item.n_item, "tipo": tipo, "valor": float(valor), "fcp": float(fcp),
                          "opcao": aj[r.item.n_item].opcao})
        total += valor
    db.add(IcmsAnalise(nfe_entrada_id=n.id, empresa_id=e.id, sem_incidencia=p.sem_incidencia,
                       observacao=(p.observacao or "").strip() or None, itens=guardados, total=total, usuario_id=uid))
    db.commit()
    return {"total": float(total)}


@router.delete("/icms/notas/{nota_id}/analise")
def cancelar_analise(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n, e = _nota(db, nota_id, esc)
    an = db.get(IcmsAnalise, n.id)
    if an is None:
        return {"ok": True}
    chaves = {f"{n.id}-{it['n_item']}" for it in an.itens or []}
    if any(chaves & set(g.itens or []) for g in db.scalars(select(IcmsGuia).where(IcmsGuia.empresa_id == e.id))):
        raise HTTPException(409, "Há guia emitida com itens desta nota. Apague o registro da guia antes de cancelar a análise.")
    db.delete(an)
    db.commit()
    return {"ok": True}
