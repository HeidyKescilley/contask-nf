"""API pública de NF-e (55) e NFC-e (65). Mesma chave da API de NFS-e."""
from __future__ import annotations

import re
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.publica import Contexto, _empresa, contexto
from app.core.config import config
from app.core.db import sessao
from app.models import EmissorNfe, Empresa, NotaMercadoria
from app.nfe import motor

PREFIXO = "/api/v1"
router = APIRouter(prefix=PREFIXO, tags=["API pública NF-e"])


class EnderecoNfeIn(BaseModel):
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cep: str | None = None
    codigo_municipio: str | None = None
    municipio: str | None = None
    uf: str | None = None


class DestinatarioNfeIn(BaseModel):
    documento: str | None = None
    nome: str | None = None
    inscricao_estadual: str | None = None
    indicador_ie: str | None = Field(None, pattern="^[129]$")
    email: str | None = None
    endereco: EnderecoNfeIn | None = None


class ItemNfeIn(BaseModel):
    codigo: str
    descricao: str
    ncm: str
    cfop: str
    unidade: str = "UN"
    quantidade: Decimal = Field(gt=0)
    valor_unitario: Decimal = Field(ge=0)
    csosn: str
    origem: str = "0"
    desconto: Decimal = Field(Decimal("0"), ge=0)
    p_cred_sn: Decimal | None = None
    cest: str | None = None
    ean: str | None = None


class PagamentoNfeIn(BaseModel):
    forma: str = "01"
    valor: Decimal | None = None


class TransportadoraNfeIn(BaseModel):
    documento: str | None = None
    nome: str | None = Field(None, max_length=60)
    inscricao_estadual: str | None = None
    endereco: str | None = Field(None, max_length=60)
    municipio: str | None = Field(None, max_length=60)
    uf: str | None = Field(None, min_length=2, max_length=2)


class VeiculoNfeIn(BaseModel):
    placa: str | None = Field(None, max_length=8)
    uf: str | None = Field(None, min_length=2, max_length=2)


class VolumeNfeIn(BaseModel):
    quantidade: int | None = Field(None, ge=0)
    especie: str | None = Field(None, max_length=60)
    marca: str | None = Field(None, max_length=60)
    numeracao: str | None = Field(None, max_length=60)
    peso_liquido: Decimal | None = Field(None, ge=0)
    peso_bruto: Decimal | None = Field(None, ge=0)


class TransporteNfeIn(BaseModel):
    """Frete da NF-e. Modalidade: 0 emitente (CIF), 1 destinatário (FOB), 2 terceiros, 3 próprio remetente,
    4 próprio destinatário, 9 sem frete. Na NFC-e vale sempre 9."""
    modalidade: str = Field("9", pattern="^[012349]$")
    valor_frete: Decimal | None = Field(None, ge=0)
    valor_seguro: Decimal | None = Field(None, ge=0)
    transportadora: TransportadoraNfeIn | None = None
    veiculo: VeiculoNfeIn | None = None
    volumes: list[VolumeNfeIn] | None = None


class NotaMercadoriaIn(BaseModel):
    referencia: str | None = Field(None, min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._:/\-]+$")
    emitente_cnpj: str | None = None
    natureza: str | None = Field(None, max_length=60)
    destinatario: DestinatarioNfeIn | None = None
    itens: list[ItemNfeIn] = Field(min_length=1)
    pagamento: PagamentoNfeIn | None = None
    informacoes: str | None = Field(None, max_length=5000)
    consumidor_final: int | None = Field(None, ge=0, le=1)
    presenca: int | None = Field(None, ge=0, le=9)
    transporte: TransporteNfeIn | None = None
    tipo_operacao: int | None = Field(None, ge=0, le=1)  # 0 entrada, 1 saída (padrão)
    finalidade: int | None = Field(None, ge=1, le=4)  # 1 normal, 4 devolução (exige nfe_referenciada)
    nfe_referenciada: str | None = Field(None, max_length=60)
    operacao: str | None = Field(None, max_length=40)  # rótulo da operação escolhida na tela


class CadastroNfeIn(BaseModel):
    inscricao_estadual: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cep: str | None = None
    codigo_municipio: str | None = None
    municipio: str | None = None
    uf: str | None = None
    serie_nfe: int | None = Field(None, ge=1, le=999)
    serie_nfce: int | None = Field(None, ge=1, le=999)
    p_cred_sn: Decimal | None = None


class CancelamentoNfeIn(BaseModel):
    justificativa: str = Field(min_length=15, max_length=255)


def _entrada(d: NotaMercadoriaIn) -> dict:
    dest = None
    if d.destinatario:
        dest = d.destinatario.model_dump(mode="json")
        if d.destinatario.endereco:
            dest["endereco"] = {
                "logradouro": d.destinatario.endereco.logradouro,
                "numero": d.destinatario.endereco.numero,
                "complemento": d.destinatario.endereco.complemento,
                "bairro": d.destinatario.endereco.bairro,
                "cep": d.destinatario.endereco.cep,
                "cod_municipio": d.destinatario.endereco.codigo_municipio,
                "municipio": d.destinatario.endereco.municipio,
                "uf": d.destinatario.endereco.uf,
            }
    return {
        "referencia": d.referencia, "natureza": d.natureza, "destinatario": dest,
        "itens": [i.model_dump(mode="json") for i in d.itens],
        "pagamento": d.pagamento.model_dump(mode="json") if d.pagamento else None,
        "informacoes": d.informacoes, "consumidor_final": d.consumidor_final, "presenca": d.presenca,
        "transporte": d.transporte.model_dump(mode="json", exclude_none=True) if d.transporte else None,
        "tipo_operacao": d.tipo_operacao, "finalidade": d.finalidade, "nfe_referenciada": d.nfe_referenciada, "operacao": d.operacao,
    }


def _cadastro_out(db: Session, e: Empresa) -> dict:
    cfg = motor.config_nfe(db, e)
    db.commit()
    faltas = motor.pendencias(db, e, cfg)
    return {
        "cnpj": e.cnpj, "inscricao_estadual": cfg.inscricao_estadual, "crt": cfg.crt,
        "endereco": {"logradouro": cfg.logradouro, "numero": cfg.numero, "complemento": cfg.complemento,
                     "bairro": cfg.bairro, "cep": cfg.cep, "codigo_municipio": cfg.cod_municipio,
                     "municipio": cfg.municipio, "uf": cfg.uf},
        "serie_nfe": cfg.serie_nfe, "serie_nfce": cfg.serie_nfce,
        "proximo_nfe": cfg.proximo_nfe, "proximo_nfce": cfg.proximo_nfce,
        "p_cred_sn": float(cfg.p_cred_sn) if cfg.p_cred_sn is not None else None,
        "producao_liberada": bool(cfg.producao_liberada),
        "producao_disponivel": motor.producao_disponivel(),
        "pronta": not faltas, "pendencias": faltas,
    }


def _nota(db: Session, ctx: Contexto, nota_id: int, modelo: int) -> NotaMercadoria:
    n = db.get(NotaMercadoria, nota_id)
    if (n is None or n.escritorio_id != ctx.escritorio_id or n.modelo != modelo
            or (ctx.empresa_id and n.empresa_id != ctx.empresa_id)
            or (ctx.ambiente == "homologacao" and n.ambiente != motor.HOMOLOGACAO)):
        raise HTTPException(404, "Nota não encontrada.")
    return n


def _emitir(modelo: int, d: NotaMercadoriaIn, request: Request, ctx: Contexto, db: Session):
    e = _empresa(db, ctx, d.emitente_cnpj)
    try:
        n = motor.emitir(db, e, modelo, _entrada(d), ambiente_chave=ctx.ambiente, chave_api_id=ctx.chave_id)
    except motor.ErroEmissao as ex:
        raise HTTPException(ex.status, str(ex)) from None
    corpo = motor.saida(n)
    if n.situacao == "rejeitada":
        return JSONResponse({"detail": f"A nota foi rejeitada: {n.c_stat} {n.mensagem}", "nota": corpo},
                            status_code=422)
    repetida = d.referencia and n.referencia == d.referencia and n.situacao == "autorizada"
    # 200 se a referência já existia autorizada; 201 se acabou de autorizar
    if n.situacao == "autorizada":
        return JSONResponse(corpo, status_code=201)
    return JSONResponse(corpo, status_code=202)


@router.get("/empresas/{cnpj}/nfe")
def obter_cadastro(cnpj: str, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    return _cadastro_out(db, _empresa(db, ctx, cnpj))


@router.put("/empresas/{cnpj}/nfe")
def gravar_cadastro(cnpj: str, d: CadastroNfeIn, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    e = _empresa(db, ctx, cnpj)
    cfg = motor.config_nfe(db, e)
    dados = d.model_dump(exclude_unset=True)
    mapa = {"codigo_municipio": "cod_municipio"}
    for k, v in dados.items():
        setattr(cfg, mapa.get(k, k), v)
    db.commit()
    return _cadastro_out(db, e)


def _rotas(modelo: int, prefixo: str):
    @router.post(f"/{prefixo}/validar")
    def validar(d: NotaMercadoriaIn, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
        e = _empresa(db, ctx, d.emitente_cnpj)
        try:
            r = motor.validar(db, e, modelo, _entrada(d), ambiente_chave=ctx.ambiente)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        r.pop("xml", None)
        return r

    @router.post(f"/{prefixo}", status_code=201)
    def emitir(d: NotaMercadoriaIn, request: Request, ctx: Contexto = Depends(contexto),
               db: Session = Depends(sessao)):
        return _emitir(modelo, d, request, ctx, db)

    @router.get(f"/{prefixo}")
    def listar(referencia: str | None = None, situacao: str | None = None, emitente_cnpj: str | None = None,
               pagina: int = Query(1, ge=1), por_pagina: int = Query(50, ge=1, le=100),
               ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
        stmt = select(NotaMercadoria).where(NotaMercadoria.escritorio_id == ctx.escritorio_id,
                                            NotaMercadoria.modelo == modelo)
        if ctx.empresa_id:
            stmt = stmt.where(NotaMercadoria.empresa_id == ctx.empresa_id)
        if ctx.ambiente == "homologacao":
            stmt = stmt.where(NotaMercadoria.ambiente == motor.HOMOLOGACAO)
        if emitente_cnpj:
            stmt = stmt.where(NotaMercadoria.empresa_id == _empresa(db, ctx, emitente_cnpj).id)
        if referencia:
            stmt = stmt.where(NotaMercadoria.referencia == referencia)
        if situacao:
            stmt = stmt.where(NotaMercadoria.situacao == situacao)
        else:  # rascunho da tela só aparece quando pedido
            stmt = stmt.where(NotaMercadoria.situacao != "rascunho")
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        notas = db.scalars(stmt.order_by(NotaMercadoria.id.desc()).offset((pagina - 1) * por_pagina).limit(por_pagina))
        return {"dados": [motor.saida(n) for n in notas], "pagina": pagina, "por_pagina": por_pagina, "total": total}

    @router.get(f"/{prefixo}/{{nota_id}}")
    def obter(nota_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
        return motor.saida(_nota(db, ctx, nota_id, modelo))

    @router.get(f"/{prefixo}/{{nota_id}}/xml")
    def xml(nota_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
        n = _nota(db, ctx, nota_id, modelo)
        if not n.xml_path or not (config().dados_dir / n.xml_path).is_file():
            raise HTTPException(409, "A nota ainda não foi autorizada.")
        arq = config().dados_dir / n.xml_path
        return Response(arq.read_bytes(), media_type="application/xml",
                        headers={"Content-Disposition": f'attachment; filename="{arq.name}"'})

    @router.post(f"/{prefixo}/{{nota_id}}/cancelamento")
    def cancelar(nota_id: int, d: CancelamentoNfeIn, ctx: Contexto = Depends(contexto),
                 db: Session = Depends(sessao)):
        n = _nota(db, ctx, nota_id, modelo)
        e = db.get(Empresa, n.empresa_id)
        try:
            n = motor.cancelar(db, e, n, d.justificativa)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        return motor.saida(n)

    @router.post(f"/{prefixo}/{{nota_id}}/consulta")
    def consulta(nota_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
        n = _nota(db, ctx, nota_id, modelo)
        e = db.get(Empresa, n.empresa_id)
        n = motor.consultar(db, e, n)
        return motor.saida(n)


_rotas(55, "nfe")
_rotas(65, "nfce")


def rotas_documentadas() -> list[tuple[str, str]]:
    saida_ = []
    for r in router.routes:
        for m in sorted(getattr(r, "methods", []) or []):
            if m != "HEAD":
                saida_.append((m, re.sub(r"\{[^}]+\}", "{id}", r.path)))
    return saida_
