"""Telas de emissão de NF-e e NFC-e. Sessão do escritório; o motor é o mesmo da API pública."""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.escopo import escritorio_atual, obter_empresa
from app.api.publica_nfe import CadastroNfeIn, CancelamentoNfeIn, NotaMercadoriaIn, _entrada
from app.core.certificados import situacao_validade
from app.core.config import config
from app.core.db import sessao
from app.jobs.entradas import certificado_para
from app.models import EmissorNfe, Empresa, NotaMercadoria, ProdutoNfe
from app.nfe import motor

router = APIRouter(tags=["emissor-mercadoria"])


class EmissaoIn(BaseModel):
    empresa_ids: list[int]
    emite: bool


class CadastroTelaIn(CadastroNfeIn):
    emite: bool | None = None
    ambiente: Literal["producao", "homologacao"] | None = None


class ProdutoIn(BaseModel):
    codigo: str = Field(min_length=1, max_length=60)
    descricao: str = Field(min_length=1, max_length=120)
    ncm: str
    cest: str | None = None
    gtin: str | None = None
    unidade: str = Field("UN", min_length=1, max_length=6)
    valor_unitario: Decimal | None = Field(None, ge=0)
    csosn: str = Field("102", pattern="^(101|102|400|500)$")
    cfop: str | None = None
    origem: str = Field("0", pattern="^[0-8]$")
    ativo: bool = True


def _dig(v) -> str:
    return "".join(c for c in str(v or "") if c.isdigit())


def produto_out(p: ProdutoNfe) -> dict:
    return {"id": p.id, "empresa_id": p.empresa_id, "codigo": p.codigo, "descricao": p.descricao, "ncm": p.ncm,
            "cest": p.cest, "gtin": p.gtin, "unidade": p.unidade,
            "valor_unitario": float(p.valor_unitario) if p.valor_unitario is not None else None,
            "csosn": p.csosn, "cfop": p.cfop, "origem": p.origem, "ativo": p.ativo}


def campos_produto(d: ProdutoIn) -> dict:
    ncm, cest, gtin, cfop = _dig(d.ncm), _dig(d.cest), _dig(d.gtin), _dig(d.cfop)
    if len(ncm) != 8:
        raise HTTPException(422, "O NCM tem 8 dígitos.")
    if cest and len(cest) != 7:
        raise HTTPException(422, "O CEST tem 7 dígitos.")
    if gtin and len(gtin) not in (8, 12, 13, 14):
        raise HTTPException(422, "O código de barras (GTIN) tem 8, 12, 13 ou 14 dígitos.")
    if cfop and len(cfop) != 4:
        raise HTTPException(422, "O CFOP tem 4 dígitos.")
    return {"codigo": d.codigo.strip(), "descricao": d.descricao.strip(), "ncm": ncm, "cest": cest or None,
            "gtin": gtin or None, "unidade": d.unidade.strip().upper(), "valor_unitario": d.valor_unitario,
            "csosn": d.csosn, "cfop": cfop or None, "origem": d.origem, "ativo": d.ativo}


def listar_produtos(db: Session, e: Empresa, q: str = "", limite: int = 200, so_ativos: bool = False) -> list[ProdutoNfe]:
    stmt = select(ProdutoNfe).where(ProdutoNfe.empresa_id == e.id)
    if so_ativos:
        stmt = stmt.where(ProdutoNfe.ativo.is_(True))
    if q.strip():
        termo = f"%{q.strip()}%"
        stmt = stmt.where(or_(ProdutoNfe.descricao.ilike(termo), ProdutoNfe.codigo.ilike(termo),
                              ProdutoNfe.ncm.like(f"%{_dig(q) or q.strip()}%"), ProdutoNfe.gtin == _dig(q)))
    return list(db.scalars(stmt.order_by(ProdutoNfe.descricao).limit(limite)))


def salvar_produto(db: Session, e: Empresa, d: ProdutoIn, p: ProdutoNfe | None = None) -> ProdutoNfe:
    campos = campos_produto(d)
    outro = db.scalar(select(ProdutoNfe).where(ProdutoNfe.empresa_id == e.id, ProdutoNfe.codigo == campos["codigo"]))
    if outro is not None and (p is None or outro.id != p.id):
        raise HTTPException(409, f"Já existe um produto com o código {campos['codigo']} nesta empresa.")
    if p is None:
        p = ProdutoNfe(escritorio_id=e.escritorio_id, empresa_id=e.id)
        db.add(p)
    for k, v in campos.items():
        setattr(p, k, v)
    db.commit()
    return p


def _campo(modelo: int) -> str:
    return "emite_nfce" if modelo == 65 else "emite_nfe"


def _prefixo(modelo: int) -> str:
    return "emissor-nfce" if modelo == 65 else "emissor-nfe"


def _nome(modelo: int) -> str:
    return "NFC-e" if modelo == 65 else "NF-e"


def _ligada(cfg: EmissorNfe, modelo: int) -> bool:
    return bool(getattr(cfg, _campo(modelo)))


def _saida(n: NotaMercadoria) -> dict:
    corpo = motor.saida(n)
    corpo["empresa_id"] = n.empresa_id
    corpo["links"] = {"xml": f"/api/{_prefixo(n.modelo)}/notas/{n.id}/xml"}
    if n.modelo == 55:
        corpo["links"]["danfe"] = f"/api/{_prefixo(n.modelo)}/notas/{n.id}/danfe"
    return corpo


def _empresa_item(db: Session, e: Empresa, modelo: int) -> dict:
    cfg = motor.config_nfe(db, e)
    faltas = motor.pendencias(db, e, cfg)
    cert = certificado_para(db, e)
    ligada = _ligada(cfg, modelo)
    return {
        "id": e.id, "cnpj": e.cnpj, "razao_social": e.razao_social, "nome_fantasia": e.nome_fantasia,
        "apelido": e.apelido, "ativa": e.ativa, "emite": ligada,
        "inscricao_estadual": cfg.inscricao_estadual, "crt": cfg.crt,
        "endereco": {
            "logradouro": cfg.logradouro, "numero": cfg.numero, "complemento": cfg.complemento,
            "bairro": cfg.bairro, "cep": cfg.cep, "codigo_municipio": cfg.cod_municipio,
            "municipio": cfg.municipio, "uf": cfg.uf,
        },
        "serie": cfg.serie_nfce if modelo == 65 else cfg.serie_nfe,
        "proximo_numero": cfg.proximo_nfce if modelo == 65 else cfg.proximo_nfe,
        "serie_nfe": cfg.serie_nfe, "serie_nfce": cfg.serie_nfce,
        "proximo_nfe": cfg.proximo_nfe, "proximo_nfce": cfg.proximo_nfce,
        "p_cred_sn": float(cfg.p_cred_sn) if cfg.p_cred_sn is not None else None,
        "ambiente": "producao" if motor.ambiente(cfg) == motor.PRODUCAO else "homologacao",
        "producao_disponivel": motor.producao_disponivel(),
        "logo": bool(cfg.logo_path),
        "certificado": None if cert is None else {
            "titular_nome": cert.titular_nome, "validade": cert.validade.isoformat(),
            "situacao": situacao_validade(cert.validade),
        },
        "pendencias": faltas,
        "pronta": ligada and e.ativa and not faltas,
    }


def _ligar(cfg: EmissorNfe, modelo: int, emite: bool, mudar_ambiente: bool = True) -> None:
    """Liga ou desliga a emissão. A primeira vez que a empresa passa a emitir, começa em produção quando o servidor
    permite (como na NFS-e, decisão de 12/11/2026); a homologação é escolhida empresa por empresa."""
    primeira = emite and not (cfg.emite_nfe or cfg.emite_nfce)
    setattr(cfg, _campo(modelo), emite)
    if primeira and mudar_ambiente and motor.producao_disponivel():
        cfg.producao_liberada = True


def _nota(db: Session, esc: int, nota_id: int, modelo: int) -> NotaMercadoria:
    n = db.get(NotaMercadoria, nota_id)
    if n is None or n.escritorio_id != esc or n.modelo != modelo:
        raise HTTPException(404, "Nota não encontrada.")
    return n


def _exigir_ligada(db: Session, e: Empresa, modelo: int) -> EmissorNfe:
    cfg = motor.config_nfe(db, e)
    if not e.ativa:
        raise HTTPException(422, "A empresa está inativa.")
    if not _ligada(cfg, modelo):
        raise HTTPException(422, f"Ligue a emissão de {_nome(modelo)} desta empresa antes de emitir.")
    return cfg


def _texto_nota(n: NotaMercadoria) -> str:
    dest = n.destinatario or {}
    partes = [dest.get("nome") or "", dest.get("documento") or "", n.chave or "", str(n.numero)]
    for item in n.itens or []:
        partes.append(str(item.get("descricao") or ""))
        partes.append(str(item.get("codigo") or ""))
    return " ".join(partes).lower()


def _montar(modelo: int) -> APIRouter:
    r = APIRouter(prefix=f"/api/{_prefixo(modelo)}")

    @r.get("/empresas")
    def listar_empresas(request: Request, db: Session = Depends(sessao)):
        esc = escritorio_atual(request)
        empresas = db.scalars(select(Empresa).where(
            Empresa.escritorio_id == esc, Empresa.is_contabilidade.is_(False)).order_by(Empresa.razao_social))
        saida = [_empresa_item(db, e, modelo) for e in empresas]
        db.commit()
        return saida

    @r.put("/empresas/emissao")
    def ligar(d: EmissaoIn, request: Request, db: Session = Depends(sessao)):
        esc = escritorio_atual(request)
        for empresa_id in d.empresa_ids:
            e = obter_empresa(db, empresa_id, esc)
            if e.is_contabilidade:
                raise HTTPException(422, "A contabilidade não emite nota de mercadoria.")
            cfg = motor.config_nfe(db, e)
            _ligar(cfg, modelo, d.emite)
        db.commit()
        return {"ok": True}

    @r.get("/empresas/{empresa_id}")
    def obter_empresa_nfe(empresa_id: int, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        item = _empresa_item(db, e, modelo)
        db.commit()
        return item

    @r.put("/empresas/{empresa_id}")
    def gravar(empresa_id: int, d: CadastroTelaIn, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        cfg = motor.config_nfe(db, e)
        dados = d.model_dump(exclude_unset=True)
        emite = dados.pop("emite", None)
        amb = dados.pop("ambiente", None)
        if amb == "producao" and not motor.producao_disponivel():
            raise HTTPException(422, "A emissão em produção ainda não está liberada neste servidor.")
        if amb is not None:
            cfg.producao_liberada = amb == "producao"
        mapa = {"codigo_municipio": "cod_municipio"}
        for k, v in dados.items():
            if k in ("serie_nfe", "serie_nfce") or hasattr(cfg, mapa.get(k, k)):
                setattr(cfg, mapa.get(k, k), v)
        if emite is not None:
            _ligar(cfg, modelo, emite, mudar_ambiente=amb is None)
        db.commit()
        return _empresa_item(db, e, modelo)

    @r.get("/empresas/{empresa_id}/notas")
    def listar_notas(empresa_id: int, request: Request, db: Session = Depends(sessao),
                     inicio: date | None = None, fim: date | None = None, q: str = "",
                     numero: str = "", situacao: str = "",
                     pagina: int = Query(1, ge=1), por_pagina: int = Query(50, ge=1, le=200)):
        esc = escritorio_atual(request)
        e = obter_empresa(db, empresa_id, esc)
        stmt = select(NotaMercadoria).where(
            NotaMercadoria.escritorio_id == esc, NotaMercadoria.empresa_id == e.id,
            NotaMercadoria.modelo == modelo)
        if inicio:
            stmt = stmt.where(NotaMercadoria.criado_em >= datetime.combine(inicio, time.min, tzinfo=timezone.utc))
        if fim:
            stmt = stmt.where(NotaMercadoria.criado_em <= datetime.combine(fim, time.max, tzinfo=timezone.utc))
        if situacao:
            stmt = stmt.where(NotaMercadoria.situacao == situacao)
        if numero.strip().isdigit():
            stmt = stmt.where(NotaMercadoria.numero == int(numero.strip()))
        notas = list(db.scalars(stmt.order_by(NotaMercadoria.id.desc())))
        busca = q.strip().lower()
        if busca:
            notas = [n for n in notas if busca in _texto_nota(n)]
        autorizadas = [n for n in notas if n.situacao == "autorizada"]
        total = len(notas)
        fatia = notas[(pagina - 1) * por_pagina: pagina * por_pagina]
        return {
            "dados": [_saida(n) for n in fatia],
            "pagina": pagina, "por_pagina": por_pagina, "total": total,
            "totais": {"autorizadas": len(autorizadas), "valor_autorizado": float(sum(n.valor for n in autorizadas))},
        }

    @r.post("/empresas/{empresa_id}/notas/validar")
    def validar(empresa_id: int, d: NotaMercadoriaIn, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        _exigir_ligada(db, e, modelo)
        try:
            resultado = motor.validar(db, e, modelo, _entrada(d), ambiente_chave=None)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        resultado.pop("xml", None)
        db.commit()
        return resultado

    @r.post("/empresas/{empresa_id}/notas")
    def emitir(empresa_id: int, d: NotaMercadoriaIn, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        _exigir_ligada(db, e, modelo)
        try:
            n = motor.emitir(db, e, modelo, _entrada(d), ambiente_chave=None)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        corpo = _saida(n)
        if n.situacao == "rejeitada":
            return JSONResponse({"detail": f"A nota foi rejeitada: {n.c_stat} {n.mensagem}", "nota": corpo}, status_code=422)
        if n.situacao == "autorizada":
            return JSONResponse(corpo, status_code=201)
        return JSONResponse(corpo, status_code=202)

    @r.post("/empresas/{empresa_id}/logo")
    async def enviar_logo(empresa_id: int, request: Request, arquivo: UploadFile = File(...),
                          db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        conteudo = await arquivo.read(2 * 1024 * 1024 + 1)
        try:
            motor.gravar_logo(db, e, conteudo)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        return _empresa_item(db, e, modelo)

    @r.get("/empresas/{empresa_id}/logo")
    def ver_logo(empresa_id: int, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        logo = motor.logo_da_empresa(e.id)
        if logo is None:
            raise HTTPException(404, "A empresa não tem logo.")
        return Response(logo, media_type="image/png", headers={"Cache-Control": "no-store"})

    @r.delete("/empresas/{empresa_id}/logo")
    def tirar_logo(empresa_id: int, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        cfg = motor.config_nfe(db, e)
        if cfg.logo_path:
            (config().dados_dir / cfg.logo_path).unlink(missing_ok=True)
        cfg.logo_path = None
        db.commit()
        return _empresa_item(db, e, modelo)

    @r.get("/empresas/{empresa_id}/produtos")
    def produtos(empresa_id: int, request: Request, q: str = "", ativos: bool = False, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        return [produto_out(p) for p in listar_produtos(db, e, q, so_ativos=ativos)]

    @r.post("/empresas/{empresa_id}/produtos", status_code=201)
    def criar_produto(empresa_id: int, d: ProdutoIn, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        return produto_out(salvar_produto(db, e, d))

    def _produto(db: Session, request: Request, produto_id: int) -> ProdutoNfe:
        p = db.get(ProdutoNfe, produto_id)
        if p is None or p.escritorio_id != escritorio_atual(request):
            raise HTTPException(404, "Produto não encontrado.")
        return p

    @r.put("/produtos/{produto_id}")
    def editar_produto(produto_id: int, d: ProdutoIn, request: Request, db: Session = Depends(sessao)):
        p = _produto(db, request, produto_id)
        return produto_out(salvar_produto(db, db.get(Empresa, p.empresa_id), d, p))

    @r.delete("/produtos/{produto_id}")
    def apagar_produto(produto_id: int, request: Request, db: Session = Depends(sessao)):
        db.delete(_produto(db, request, produto_id))
        db.commit()
        return {"ok": True}

    @r.get("/ncm")
    def ncm(q: str = ""):
        """NCM pelo código ou pelas palavras do produto (tabela oficial da Receita)."""
        from app.reforma import produtos
        return produtos.sugerir(q, 12)

    @r.post("/empresas/{empresa_id}/rascunhos", status_code=201)
    def criar_rascunho(empresa_id: int, d: NotaMercadoriaIn, request: Request, db: Session = Depends(sessao)):
        e = obter_empresa(db, empresa_id, escritorio_atual(request))
        _exigir_ligada(db, e, modelo)
        return _saida(motor.salvar_rascunho(db, e, modelo, _entrada(d)))

    @r.put("/notas/{nota_id}")
    def editar(nota_id: int, d: NotaMercadoriaIn, request: Request, db: Session = Depends(sessao)):
        n = _nota(db, escritorio_atual(request), nota_id, modelo)
        try:
            return _saida(motor.salvar_rascunho(db, db.get(Empresa, n.empresa_id), modelo, _entrada(d), n))
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None

    @r.delete("/notas/{nota_id}")
    def apagar_rascunho(nota_id: int, request: Request, db: Session = Depends(sessao)):
        n = _nota(db, escritorio_atual(request), nota_id, modelo)
        if n.situacao != "rascunho":
            raise HTTPException(409, "Só o rascunho pode ser apagado.")
        db.delete(n)
        db.commit()
        return {"ok": True}

    @r.post("/notas/{nota_id}/emitir")
    def emitir_salva(nota_id: int, request: Request, db: Session = Depends(sessao)):
        """Envia o rascunho (ganha o número agora) ou reenvia a rejeitada corrigida (mesmo número)."""
        n = _nota(db, escritorio_atual(request), nota_id, modelo)
        e = db.get(Empresa, n.empresa_id)
        _exigir_ligada(db, e, modelo)
        try:
            n = motor.emitir(db, e, modelo, motor.entrada_da_nota(n), ambiente_chave=None, nota=n)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        corpo = _saida(n)
        if n.situacao == "rejeitada":
            return JSONResponse({"detail": f"A nota foi rejeitada: {n.c_stat or ''} {n.mensagem or ''}".strip(),
                                 "nota": corpo}, status_code=422)
        return JSONResponse(corpo, status_code=201 if n.situacao == "autorizada" else 202)

    @r.get("/notas/{nota_id}")
    def obter_nota(nota_id: int, request: Request, db: Session = Depends(sessao)):
        return _saida(_nota(db, escritorio_atual(request), nota_id, modelo))

    @r.get("/notas/{nota_id}/xml")
    def xml(nota_id: int, request: Request, db: Session = Depends(sessao)):
        n = _nota(db, escritorio_atual(request), nota_id, modelo)
        if not n.xml_path or not (config().dados_dir / n.xml_path).is_file():
            raise HTTPException(409, "A nota ainda não foi autorizada.")
        arq = config().dados_dir / n.xml_path
        return Response(arq.read_bytes(), media_type="application/xml",
                        headers={"Content-Disposition": f'attachment; filename="{arq.name}"'})

    @r.get("/notas/{nota_id}/danfe")
    def danfe(nota_id: int, request: Request, db: Session = Depends(sessao)):
        n = _nota(db, escritorio_atual(request), nota_id, modelo)
        try:
            nome, pdf = motor.danfe_pdf(n)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{nome}"'})

    @r.post("/notas/{nota_id}/cancelamento")
    def cancelar(nota_id: int, d: CancelamentoNfeIn, request: Request, db: Session = Depends(sessao)):
        n = _nota(db, escritorio_atual(request), nota_id, modelo)
        e = db.get(Empresa, n.empresa_id)
        try:
            n = motor.cancelar(db, e, n, d.justificativa)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        return _saida(n)

    @r.post("/notas/{nota_id}/consulta")
    def consulta(nota_id: int, request: Request, db: Session = Depends(sessao)):
        n = _nota(db, escritorio_atual(request), nota_id, modelo)
        e = db.get(Empresa, n.empresa_id)
        try:
            n = motor.consultar(db, e, n)
        except motor.ErroEmissao as ex:
            raise HTTPException(ex.status, str(ex)) from None
        return _saida(n)

    return r


router.include_router(_montar(55))
router.include_router(_montar(65))
