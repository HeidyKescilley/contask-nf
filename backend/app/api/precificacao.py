"""Precificação para a reforma: produtos vendidos, compras ligadas, cálculo e cálculos salvos, por empresa.

As vendas vêm das NF-e de venda que a pessoa envia (só os números do item ficam guardados, nunca o arquivo); as compras
vêm das NF-e de entrada que o sistema já tem. Regras: docs/reforma/PRECIFICACAO.md.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.escopo import escritorio_atual, obter_empresa
from app.core.db import sessao
from app.fiscal import importacao, nfe_itens
from app.icms import analise as icms_analise
from app.models import EmissorEmpresa, Empresa, NfeEntrada, PrecoCalculo, PrecoConfig, PrecoItem, PrecoVinculo
from app.reforma import precificacao as motor

router = APIRouter(prefix="/api", tags=["precificacao"])
D = Decimal
CEM = D(100)
MAX_NOTAS_COMPRA = 300
MAX_ENVIO = 20 * 1024 * 1024
SEM_PIS = {"04", "05", "06", "07", "08", "09"}


def _usuario(request: Request):
    u = getattr(request.state, "usuario", None)
    if u is None or u.escritorio_id is None:
        raise HTTPException(401, "Entre com seu e-mail e senha.")
    return u


def normalizar(s: str | None) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").upper()
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


_PECA = re.compile(r"^(U|UN|UND|UNI|UNID|UNIDADE|PC|PCA|PCS|PECA|PECAS)$")


def mesma_unidade(a: str | None, b: str | None) -> bool:
    x, y = normalizar(a), normalizar(b)
    return x == y or bool(_PECA.match(x) and _PECA.match(y))


def chave_venda(codigo: str | None, descricao: str) -> str:
    return f"|{codigo or ''}|{normalizar(descricao)}"[:300]


def chave_compra(fornecedor: str | None, codigo: str | None, descricao: str) -> str:
    """O fornecedor entra na chave porque dois fornecedores podem usar o mesmo código."""
    return f"{normalizar(fornecedor)}|{codigo or ''}|{normalizar(descricao)}"[:300]


# ---------------------------------------------------------------------------------------------------------------
# Configuração da empresa
# ---------------------------------------------------------------------------------------------------------------

def _regime_cadastro(db: Session, e: Empresa) -> str | None:
    em = db.get(EmissorEmpresa, e.id)
    if em is not None and em.regime_tributario:
        return em.regime_tributario
    return "simples" if icms_analise.simples_do_cadastro(db, e) else None


def _atividade_cadastro(e: Empresa) -> str | None:
    c = (icms_analise.cnaes(e) or [""])[0]
    if not c:
        return None
    div = int(c[:2]) if c[:2].isdigit() else 0
    if 10 <= div <= 33:
        return "industria"
    if 45 <= div <= 47:
        return "comercio"
    return "servico"


def _config(db: Session, e: Empresa) -> dict:
    c = db.get(PrecoConfig, e.id)
    regime = (c.regime if c and c.regime else None) or _regime_cadastro(db, e)
    atividade = (c.atividade if c and c.atividade else None) or _atividade_cadastro(e)
    padrao_red = D(str(motor.parametros()["reducao_fornecedor"]["presumido"])) * CEM
    v = motor.vigente()
    return {
        "regime": regime, "regime_do_cadastro": not (c and c.regime), "atividade": atividade,
        "aproveita_icms": c.aproveita_icms if c else True,
        "aliquota_padrao": float(c.aliquota_padrao) if c and c.aliquota_padrao is not None else None,
        "cclasstrib_padrao": c.cclasstrib_padrao if c else None,
        "reducao_fornecedor": float(c.reducao_fornecedor if c and c.reducao_fornecedor is not None else padrao_red),
        "parametros": {"inicio": v["inicio"], "cbs": float(v["cbs"] * CEM), "ibs": float(v["ibs"] * CEM),
                       "fonte": v["fonte"], "fonte_inicio": motor.parametros()["fonte_inicio"],
                       "versao": motor.parametros()["versao"]},
    }


@router.get("/empresas/{empresa_id}/precificacao/config")
def ver_config(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    return _config(db, obter_empresa(db, empresa_id, esc))


class PedidoConfig(BaseModel):
    regime: str | None = Field(default=None, pattern="^(presumido|real|simples)$")
    atividade: str | None = Field(default=None, pattern="^(comercio|industria|servico)$")
    aproveita_icms: bool = True
    aliquota_padrao: Decimal | None = Field(default=None, ge=0, le=60)
    cclasstrib_padrao: str | None = Field(default=None, pattern=r"^\d{6}$")
    reducao_fornecedor: Decimal | None = Field(default=None, ge=0, le=30)


@router.put("/empresas/{empresa_id}/precificacao/config")
def salvar_config(empresa_id: int, p: PedidoConfig, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    if p.cclasstrib_padrao and motor.reducao(p.cclasstrib_padrao) is None:
        raise HTTPException(422, "Esta classificação tem regra especial (isenção, suspensão, monofásico...) e não serve de padrão.")
    c = db.get(PrecoConfig, e.id)
    if c is None:
        c = PrecoConfig(empresa_id=e.id)
        db.add(c)
    c.regime, c.atividade, c.aproveita_icms = p.regime, p.atividade, p.aproveita_icms
    c.aliquota_padrao, c.cclasstrib_padrao, c.reducao_fornecedor = p.aliquota_padrao, p.cclasstrib_padrao, p.reducao_fornecedor
    db.commit()
    return _config(db, e)


@router.get("/precificacao/classes")
def classes(esc: int = Depends(escritorio_atual)):
    """Classificações (cClassTrib) que a ferramenta sabe calcular, pela tabela oficial da Receita."""
    return {"classes": motor.classes_calculaveis()}


# ---------------------------------------------------------------------------------------------------------------
# Vendas (NF-e enviadas) e compras (NF-e de entrada do sistema)
# ---------------------------------------------------------------------------------------------------------------

@router.post("/empresas/{empresa_id}/precificacao/vendas")
async def enviar_vendas(empresa_id: int, arquivos: list[UploadFile] = File(...), db: Session = Depends(sessao),
                        esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    total, novos, ignoradas, outras = 0, 0, 0, 0
    existentes = {(c, n) for c, n in db.execute(select(PrecoItem.chave, PrecoItem.n_item).where(PrecoItem.empresa_id == e.id))}
    for arq in arquivos[:20]:
        dados = await arq.read(MAX_ENVIO + 1)
        if len(dados) > MAX_ENVIO:
            raise HTTPException(413, f"{arq.filename}: passa de 20 MB. Divida em arquivos menores.")
        try:
            xmls = list(importacao.extrair(arq.filename or "arquivo", dados))
        except importacao.ErroArquivo as ex:
            raise HTTPException(422, str(ex)) from None
        for _, xml in xmls:
            total += 1
            nota = nfe_itens.ler(xml)
            if nota is None or nota.data is None:
                ignoradas += 1
                continue
            if nota.tipo != "1" or nota.emitente_doc != e.cnpj or nota.finalidade != "1":
                outras += 1  # não é venda desta empresa (compra, devolução, outra empresa)
                continue
            for i in nota.itens:
                if (nota.chave, i.n_item) in existentes or i.quantidade <= 0 or i.v_prod <= 0:
                    continue
                existentes.add((nota.chave, i.n_item))
                db.add(PrecoItem(
                    empresa_id=e.id, chave=nota.chave, numero=nota.numero, n_item=i.n_item, data=nota.data,
                    parceiro=nota.destinatario_nome[:200] or None, codigo=i.codigo[:60] or None, ean=i.ean[:14] or None,
                    descricao=i.descricao[:200], ncm=i.ncm[:8] or None, unidade=i.unidade[:6] or None,
                    preco=(i.v_prod / i.quantidade).quantize(D("0.000001")),
                    aliquota=(i.v_icms / i.v_prod).quantize(D("0.000001")),
                    sem_pis_cofins=i.cst_pis in SEM_PIS, cclasstrib=i.cclasstrib or None))
                novos += 1
    db.commit()
    return {"arquivos_xml": total, "itens_novos": novos, "ignorados": ignoradas, "outras_notas": outras}


def _venda_json(i: PrecoItem, notas: int) -> dict:
    return {"id": i.id, "chave_produto": chave_venda(i.codigo, i.descricao), "codigo": i.codigo, "descricao": i.descricao,
            "ean": i.ean, "ncm": i.ncm, "unidade": i.unidade, "preco": float(i.preco), "aliquota": float(i.aliquota * CEM),
            "sem_pis_cofins": i.sem_pis_cofins, "cclasstrib": i.cclasstrib, "data": i.data, "numero": i.numero,
            "chave": i.chave, "notas": notas}


@router.get("/empresas/{empresa_id}/precificacao/vendas")
def produtos_vendidos(empresa_id: int, q: str = Query("", max_length=80), db: Session = Depends(sessao),
                      esc: int = Depends(escritorio_atual)):
    """Produtos vendidos nos 12 meses antes da venda mais recente, com o último preço."""
    e = obter_empresa(db, empresa_id, esc)
    itens = list(db.scalars(select(PrecoItem).where(PrecoItem.empresa_id == e.id).order_by(PrecoItem.data.desc(), PrecoItem.id.desc())))
    if not itens:
        return {"produtos": [], "total_itens": 0}
    corte = itens[0].data - timedelta(days=365)
    grupos: dict[str, list[PrecoItem]] = {}
    for i in itens:
        if i.data >= corte:
            grupos.setdefault(chave_venda(i.codigo, i.descricao), []).append(i)
    termo = normalizar(q)
    produtos = [_venda_json(lst[0], len(lst)) for lst in grupos.values()
                if not termo or termo in normalizar(lst[0].descricao) or termo == (lst[0].codigo or "").upper()]
    return {"produtos": produtos[:200], "total_itens": len(itens)}


def _compras(db: Session, e: Empresa) -> list[dict]:
    """Itens das NF-e de entrada com XML (12 meses), do mais recente para o mais antigo, por unidade da nota."""
    limite = datetime.now() - timedelta(days=400)
    notas = db.scalars(select(NfeEntrada).where(NfeEntrada.empresa_id == e.id, NfeEntrada.completa.is_(True),
                                                NfeEntrada.situacao == "autorizada", NfeEntrada.data_emissao >= limite)
                       .order_by(NfeEntrada.data_emissao.desc()).limit(MAX_NOTAS_COMPRA)).all()
    out = []
    for n in notas:
        x = icms_analise.ler_nota(n)
        if x is None or x.finalidade != "1":
            continue
        for i in x.itens:
            if i.quantidade <= 0 or i.v_prod <= 0:
                continue
            q = i.quantidade
            out.append({
                "nota_id": n.id, "numero": x.numero, "data": x.data, "n_item": i.n_item, "fornecedor": x.emitente_nome,
                "chave_produto": chave_compra(x.emitente_nome, i.codigo, i.descricao), "codigo": i.codigo,
                "descricao": i.descricao, "ean": i.ean, "ncm": i.ncm, "unidade": i.unidade, "tipo": "servico" if i.servico else "mercadoria",
                "preco": float(i.v_prod / q), "frete": float((i.v_frete + i.v_seg + i.v_outro - i.v_desc) / q),
                "ipi": float(i.v_ipi / q), "st": float(i.v_st / q), "icms": float(i.v_icms / q),
                "simples": x.emitente_simples, "cclasstrib": i.cclasstrib or None,
            })
    return out


def _agrupar(compras: list[dict]) -> list[dict]:
    vistos: dict[str, dict] = {}
    for c in compras:  # já vem do mais recente para o mais antigo: o primeiro de cada produto é a última compra
        if c["chave_produto"] not in vistos:
            vistos[c["chave_produto"]] = {**c, "notas": 1}
        else:
            vistos[c["chave_produto"]]["notas"] += 1
    return list(vistos.values())


def _parecidas(descricao: str, ncm: str | None, produtos: list[dict]) -> list[dict]:
    alvo = {p for p in normalizar(descricao).split() if len(p) > 1}

    def nota(c: dict) -> float:
        b = {p for p in normalizar(c["descricao"]).split() if len(p) > 1}
        comuns = len(alvo & b)
        return comuns / max(1, min(len(alvo), len(b))) + (0.5 if ncm and ncm == c["ncm"] else 0)

    melhores = sorted(((nota(c), c) for c in produtos), key=lambda x: -x[0])
    return sorted([c for n, c in melhores if n >= 0.3][:5], key=lambda c: c["data"] or date.min, reverse=True)


@router.get("/empresas/{empresa_id}/precificacao/compras")
def compras(empresa_id: int, q: str = Query("", max_length=80), venda: int | None = None, db: Session = Depends(sessao),
            esc: int = Depends(escritorio_atual)):
    """Com `venda`: a compra ligada (código de barras ou de-para salvo) e até 5 parecidas. Sem: busca por nome."""
    e = obter_empresa(db, empresa_id, esc)
    produtos = _agrupar(_compras(db, e))
    if venda is None:
        termo = normalizar(q)
        lista = [c for c in produtos if not termo or termo in normalizar(c["descricao"]) or termo in normalizar(c["fornecedor"])]
        return {"compras": lista[:100], "ligada": None, "parecidas": []}
    v = db.get(PrecoItem, venda)
    if v is None or v.empresa_id != e.id:
        raise HTTPException(404, "Produto não encontrado.")
    vinc = db.scalar(select(PrecoVinculo).where(PrecoVinculo.empresa_id == e.id,
                                                PrecoVinculo.produto_venda == chave_venda(v.codigo, v.descricao)))
    ligada = None
    if v.ean:
        c = next((c for c in produtos if c["ean"] == v.ean), None)
        if c:
            fator = float(vinc.fator) if vinc and vinc.produto_compra == c["chave_produto"] else (1.0 if mesma_unidade(c["unidade"], v.unidade) else None)
            ligada = {"compra": c, "fator": fator, "por": "ean"}
    if ligada is None and vinc:
        c = next((c for c in produtos if c["chave_produto"] == vinc.produto_compra), None)
        if c:
            ligada = {"compra": c, "fator": float(vinc.fator), "por": "vinculo"}
    return {"compras": [], "ligada": ligada, "parecidas": [] if ligada else _parecidas(v.descricao, v.ncm, produtos)}


class PedidoVinculo(BaseModel):
    venda: int
    produto_compra: str = Field(min_length=1, max_length=300)
    fator: Decimal = Field(default=D(1), gt=0, le=100000)


@router.put("/empresas/{empresa_id}/precificacao/vinculo")
def salvar_vinculo(empresa_id: int, p: PedidoVinculo, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = obter_empresa(db, empresa_id, esc)
    v = db.get(PrecoItem, p.venda)
    if v is None or v.empresa_id != e.id:
        raise HTTPException(404, "Produto não encontrado.")
    chave = chave_venda(v.codigo, v.descricao)
    x = db.scalar(select(PrecoVinculo).where(PrecoVinculo.empresa_id == e.id, PrecoVinculo.produto_venda == chave))
    if x is None:
        x = PrecoVinculo(empresa_id=e.id, produto_venda=chave)
        db.add(x)
    x.produto_compra, x.fator = p.produto_compra, p.fator
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------------------------------------------
# Cálculo
# ---------------------------------------------------------------------------------------------------------------

class VendaIn(BaseModel):
    preco: Decimal | None = Field(default=None, ge=0)
    aliquota: Decimal | None = Field(default=None, ge=0, le=89)  # %; vazio = padrão da empresa
    tipo: str = Field(default="mercadoria", pattern="^(mercadoria|servico)$")
    sem_pis_cofins: bool = False
    cclasstrib: str | None = Field(default=None, pattern=r"^\d{6}$")


class CompraIn(BaseModel):
    preco: Decimal = Field(ge=0)
    frete: Decimal = D(0)
    ipi: Decimal = Field(default=D(0), ge=0)
    st: Decimal = Field(default=D(0), ge=0)
    icms: Decimal = Field(default=D(0), ge=0)
    tipo: str = Field(default="mercadoria", pattern="^(mercadoria|servico)$")
    simples: bool = False
    credito_simples: Decimal = Field(default=D(0), ge=0, le=30)  # %
    cclasstrib: str | None = Field(default=None, pattern=r"^\d{6}$")


class MargemIn(BaseModel):
    percentual: Decimal = Field(ge=0, le=95)  # %
    sobre: str = Field(default="preco", pattern="^(preco|custo)$")
    despesas: Decimal = Field(default=D(0), ge=0, le=95)  # %


class PedidoCalculo(BaseModel):
    produto: str = Field(min_length=1, max_length=200)
    venda: VendaIn
    compra: CompraIn | None = None
    margem: MargemIn | None = None
    origem: dict | None = None  # notas de origem (venda e compra), guardadas com o cálculo
    salvar: bool = False


@router.post("/empresas/{empresa_id}/precificacao/calcular")
def calcular(empresa_id: int, p: PedidoCalculo, request: Request, db: Session = Depends(sessao),
             esc: int = Depends(escritorio_atual)):
    u = _usuario(request)
    e = obter_empresa(db, empresa_id, esc)
    cfg = _config(db, e)
    avisos = []
    if cfg["regime"] not in ("presumido", "real"):
        raise HTTPException(422, "Para empresas do Simples, o cálculo é diferente. Fale com o seu contador."
                            if cfg["regime"] == "simples" else
                            "Informe o regime da empresa (Lucro Presumido ou Real) nos ajustes da precificação.")
    aliquota = p.venda.aliquota if p.venda.aliquota is not None else (D(str(cfg["aliquota_padrao"])) if cfg["aliquota_padrao"] is not None else None)
    if aliquota is None:
        raise HTTPException(422, "Informe o ICMS (ou ISS) da venda: a empresa não tem um padrão cadastrado.")
    cclass = p.venda.cclasstrib or cfg["cclasstrib_padrao"]
    if not cclass:
        cclass = "000001"
        avisos.append("A nota não traz a classificação (cClassTrib) e a empresa não tem padrão: usamos a tributação cheia.")
    if p.compra is None:
        avisos.append("Sem o custo: o cálculo considera que o fornecedor mantém o preço.")
    if p.compra and p.compra.simples:
        avisos.append("Fornecedor do Simples: até as notas de 2027 mostrarem CBS e IBS, tratamos como dentro do DAS (sem imposto por fora).")
    v = motor.Venda(preco=p.venda.preco or D(0), aliquota=aliquota / CEM, tipo=p.venda.tipo,
                    sem_pis_cofins=p.venda.sem_pis_cofins, cclasstrib=cclass)
    c = None
    if p.compra is not None:
        c = motor.Compra(preco=p.compra.preco, frete=p.compra.frete, ipi=p.compra.ipi, st=p.compra.st, icms=p.compra.icms,
                         tipo=p.compra.tipo, simples=p.compra.simples, credito_simples=p.compra.credito_simples / CEM,
                         cclasstrib=p.compra.cclasstrib or "000001")
    o = motor.Opcoes(regime=cfg["regime"], aproveita_icms=bool(cfg["aproveita_icms"]),
                     reducao_fornecedor=D(str(cfg["reducao_fornecedor"])) / CEM)
    m = motor.Margem(p.margem.percentual / CEM, p.margem.sobre, p.margem.despesas / CEM) if p.margem else None
    try:
        r = motor.serializar(motor.calcular(v, c, o, m))
    except motor.Recusa as ex:
        raise HTTPException(422, ex.mensagem) from None
    r["avisos"] = avisos
    r["classe"] = {"codigo": cclass, "descricao": (motor.classe(cclass) or {}).get("descricao")}
    r["regime"] = cfg["regime"]
    if p.salvar:
        x = PrecoCalculo(escritorio_id=esc, empresa_id=e.id, usuario_id=u.id, produto=p.produto,
                         entrada=motor.serializar({**p.model_dump(exclude={"salvar"}), "config": cfg}),
                         resultado=r, versao=motor.parametros()["versao"])
        db.add(x)
        db.commit()
        r["id"] = x.id
    return r


def _calculo_json(x: PrecoCalculo, nome: str | None) -> dict:
    res = x.resultado or {}
    return {"id": x.id, "produto": x.produto, "criado_em": x.criado_em, "usuario": nome,
            "preco_hoje": res.get("preco_hoje"), "preco_2027": (res.get("mantem") or {}).get("nota"), "versao": x.versao}


@router.get("/empresas/{empresa_id}/precificacao/historico")
def historico(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.models import Usuario
    e = obter_empresa(db, empresa_id, esc)
    linhas = db.execute(select(PrecoCalculo, Usuario.nome).outerjoin(Usuario, Usuario.id == PrecoCalculo.usuario_id)
                        .where(PrecoCalculo.empresa_id == e.id).order_by(PrecoCalculo.criado_em.desc()).limit(200)).all()
    return {"calculos": [_calculo_json(x, nome) for x, nome in linhas]}


@router.get("/precificacao/calculos/{calculo_id}")
def ver_calculo(calculo_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    x = db.get(PrecoCalculo, calculo_id)
    if x is None or x.escritorio_id != esc:
        raise HTTPException(404, "Cálculo não encontrado.")
    return {**_calculo_json(x, None), "entrada": x.entrada, "resultado": x.resultado}
