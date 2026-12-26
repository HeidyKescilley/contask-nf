"""Painel do administrador do sistema (suporte do Contask): escritórios e usuários de todos os clientes.

Só quem tem `usuario.admin_sistema` entra aqui, e só pelo login da administração (/admin/entrar),
que cria uma sessão separada da do sistema. O papel vem do servidor, por SSH
(`contask.sh usuario admin EMAIL`), ou da própria administração, que cria usuários só dela (sem
escritório: nunca entram no sistema). O painel não mostra dados fiscais dos escritórios
(empresas, notas, certificados): só contas e contagens.
"""
from __future__ import annotations

from datetime import date, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import autenticacao as auth
from app.core import escritorios as regras
from app.core import planos as catalogo_planos
from app.core.config import config
from app.core.db import sessao
from app.core.uso import inicio_do_mes, xmls_no_mes
from app.pagamento import cobranca
from app.api.auth import TrocaSenha
from app.reforma import cnd
from app.models import (
    Assinatura,
    BuscaJob, DocumentoDfe, Empresa, Escritorio, EscritorioEvento, NotaEmitida, SessaoUsuario, Usuario,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


def exigir_admin(request: Request) -> Usuario:
    """Só a sessão da administração (cookie próprio) passa; a sessão do sistema nunca."""
    u = getattr(request.state, "usuario", None)
    if u is None or not u.admin_sistema or getattr(request.state, "area", None) != "admin":
        raise HTTPException(403, "Área restrita ao administrador do sistema.")
    return u


# --- login da administração (separado do login do sistema) ---------------------

class EntradaAdmin(BaseModel):
    email: str
    senha: str


def _adm_json(u: Usuario | None) -> dict:
    return {"usuario": None if u is None else {"id": u.id, "email": u.email, "nome": u.nome,
                                                "trocar_senha": u.trocar_senha}}


@router.get("/auth/eu")
def eu_admin(request: Request, db: Session = Depends(sessao)):
    return _adm_json(auth.usuario_da_sessao(db, request.cookies.get(auth.COOKIE_ADMIN), "admin"))


@router.post("/auth/entrar")
def entrar_admin(d: EntradaAdmin, request: Request, response: Response, db: Session = Depends(sessao)):
    from app.api.auth import ip_cliente
    try:
        u, token = auth.entrar(db, d.email, d.senha, ip_cliente(request), area="admin")
    except auth.ErroLogin as e:
        raise HTTPException(401, str(e)) from None
    cfg = config()
    response.set_cookie(auth.COOKIE_ADMIN, token, max_age=int(auth.DURACAO_ADMIN.total_seconds()), httponly=True,
                        secure=cfg.cookie_secure, samesite="strict", path="/")
    return _adm_json(u)


@router.post("/auth/senha")
def senha_admin(d: TrocaSenha, request: Request, db: Session = Depends(sessao)):
    """Troca a própria senha (também a senha inicial, logo depois do primeiro login)."""
    from app.api.auth import aplicar_troca
    token = request.cookies.get(auth.COOKIE_ADMIN)
    u = auth.usuario_da_sessao(db, token, "admin")
    if u is None:
        raise HTTPException(401, "Entre de novo para trocar a senha.")
    aplicar_troca(db, u, d, request, token)
    return _adm_json(u)


@router.post("/auth/sair", status_code=204)
def sair_admin(request: Request, response: Response, db: Session = Depends(sessao)):
    auth.sair(db, request.cookies.get(auth.COOKIE_ADMIN))
    response.delete_cookie(auth.COOKIE_ADMIN, path="/")
    response.status_code = 204
    return response


def _utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _usuario_out(u: Usuario) -> dict:
    return {"id": u.id, "escritorio_id": u.escritorio_id, "email": u.email, "nome": u.nome, "ativo": u.ativo,
            "trocar_senha": u.trocar_senha, "admin_sistema": u.admin_sistema,
            "criado_em": _utc(u.criado_em), "ultimo_acesso_em": _utc(u.ultimo_acesso_em)}


class Plano(BaseModel):
    situacao: str = "ativo"
    plano: str | None = None  # código de core/planos.py; vazio = sem plano escolhido
    teste_ate: date | None = None
    limite_xmls_mes: int | None = Field(None, ge=0)
    mensalidade: Decimal | None = Field(None, ge=0)
    dia_vencimento: int | None = Field(None, ge=1, le=31)
    proximo_vencimento: date | None = None
    observacoes: str | None = Field(None, max_length=2000)
    uso_livre: bool | None = None  # gratuito e sem limites (criadores e sócios); vazio = não muda


class NovoEscritorio(Plano):
    nome: str = Field(min_length=2, max_length=200)
    tipo: str = "contador"
    produto: Literal["completo", "reforma"] = "completo"
    email: str
    nome_usuario: str = ""


class EdicaoEscritorio(Plano):
    nome: str = Field(min_length=2, max_length=200)
    tipo: str | None = None  # vazio = não muda
    produto: Literal["completo", "reforma"] | None = None  # vazio = não muda


class Pagamento(BaseModel):
    valor: Decimal | None = Field(None, ge=0)
    data: date | None = None
    observacao: str | None = Field(None, max_length=300)


class NovoUsuario(BaseModel):
    email: str
    nome: str = ""


class Ativo(BaseModel):
    ativo: bool


def _passos(db: Session, e) -> dict | None:
    from app import primeiros_passos
    s = primeiros_passos.situacao(db, e)
    return None if s is None else {"feitos": s["feitos"], "total": s["total"],
                                   "falta": next((p["titulo"] for p in s["passos"] if not p["feito"] and not p["opcional"]), None)}


@router.get("/escritorios")
def listar(db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    n_emp = dict(db.execute(select(Empresa.escritorio_id, func.count()).group_by(Empresa.escritorio_id)).all())
    from app.api.termos import aceites_dos_usuarios
    versao, aceites = aceites_dos_usuarios(db)
    usuarios: dict[int, list] = {}
    for u in db.scalars(select(Usuario).order_by(Usuario.email)):
        usuarios.setdefault(u.escritorio_id, []).append(_usuario_out(u) | _termos_out(u, versao, aceites))
    return [_escritorio_out(db, e, n_emp.get(e.id, 0), usuarios.get(e.id, []))
            for e in db.scalars(select(Escritorio).order_by(Escritorio.nome))]


ROTULOS = {"teste": "Em teste", "ativo": "Ativo", "suspenso": "Suspenso"}


def _f(v):
    return float(v) if v is not None else None


def _escritorio_out(db: Session, e: Escritorio, n_emp: int, usuarios: list) -> dict:
    hoje = regras.hoje()
    venc = e.proximo_vencimento
    atraso = (hoje - venc).days if venc is not None and venc < hoje and e.situacao == "ativo" else 0
    return {
        "id": e.id, "nome": e.nome, "tipo": e.tipo, "produto": e.produto, "uso_livre": bool(e.uso_livre),
        "cnds": {"limite": catalogo_planos.limite_cnds(e), "usadas": cnd.usadas(db, e)}, "empresas": n_emp, "usuarios": usuarios,
        "situacao": e.situacao, "teste_ate": e.teste_ate, "bloqueio": regras.motivo_bloqueio(e),
        "passos": _passos(db, e),
        "plano": e.plano, "cnpjs_ativos": catalogo_planos.cnpjs_em_uso(db, e.id),
        "limite_xmls_mes": e.limite_xmls_mes, "limite_efetivo": regras.limite_xmls(db, e.id),
        "xmls_no_mes": xmls_no_mes(db, e.id),
        "mensalidade": _f(e.mensalidade), "dia_vencimento": e.dia_vencimento, "proximo_vencimento": venc,
        "dias_atraso": atraso, "observacoes": e.observacoes, "criado_em": _utc(e.criado_em),
        # Mensalidade pelo Asaas (vazio: controle manual)
        "assinatura": cobranca.resumo(db.get(Assinatura, e.id)),
    }


def _termos_out(u: Usuario, versao: int | None, aceites: dict[int, dict]) -> dict:
    """Aceite da versão vigente dos termos (versao vazia: nenhuma publicada ainda)."""
    return {"termos": {"versao": versao, "aceite": aceites.get(u.id)} if versao is not None else None}


def _detalhe(db: Session, e: Escritorio) -> dict:
    from app.api.termos import aceites_dos_usuarios
    versao, aceites = aceites_dos_usuarios(db)
    n = db.scalar(select(func.count()).select_from(Empresa).where(Empresa.escritorio_id == e.id)) or 0
    us = [_usuario_out(u) | _termos_out(u, versao, aceites) for u in db.scalars(select(Usuario).where(Usuario.escritorio_id == e.id).order_by(Usuario.email))]
    return _escritorio_out(db, e, n, us)


def _evento(db: Session, esc_id: int, adm: Usuario, tipo: str, descricao: str, valor=None) -> None:
    db.add(EscritorioEvento(escritorio_id=esc_id, usuario_id=adm.id, tipo=tipo, descricao=descricao, valor=valor))


def _aplicar_plano(db: Session, e: Escritorio, d: Plano, adm: Usuario) -> None:
    if d.situacao not in regras.SITUACOES:
        raise HTTPException(422, "Situação inválida: use teste, ativo ou suspenso.")
    if d.situacao == "suspenso":
        admins = db.scalar(select(func.count()).select_from(Usuario).where(
            Usuario.escritorio_id == e.id, Usuario.admin_sistema)) or 0
        if admins:
            raise HTTPException(409, "Este escritório tem um administrador do sistema: ele não pode ser suspenso.")
    if d.uso_livre is not None and d.uso_livre != bool(e.uso_livre):
        if d.uso_livre:
            a = db.get(Assinatura, e.id) if e.id else None
            if a is not None and a.situacao != "cancelada":
                raise HTTPException(409, "Cancele a assinatura do Asaas antes de passar a conta para uso livre.")
        e.uso_livre = d.uso_livre
        if e.id:
            _evento(db, e.id, adm, "plano", "Uso livre ligado: gratuito e sem limites" if d.uso_livre else "Uso livre desligado")
    if e.uso_livre:
        # Sem plano, teste, mensalidade nem vencimento: nada disso vale no uso livre
        d.plano, d.teste_ate, d.mensalidade, d.dia_vencimento, d.proximo_vencimento, d.limite_xmls_mes = None, None, None, None, None, None
        if d.situacao == "teste":
            d.situacao = "ativo"
    antes = e.situacao
    mudancas = []
    codigo = (d.plano or "").strip() or None
    if codigo is not None:
        p = catalogo_planos.PLANOS.get(codigo)
        if p is None:
            raise HTTPException(422, "Plano inválido.")
        if p.produto != e.produto:
            raise HTTPException(422, f"O plano {p.nome} não é do produto desta conta "
                                     f"({regras.PRODUTO_ROTULO[e.produto]}).")
        if not catalogo_planos.serve(p, e):
            raise HTTPException(422, f"O plano {p.nome} é de conta de {regras.TIPO_ROTULO[p.tipo].lower()}; "
                                     f"esta conta é de {regras.TIPO_ROTULO[e.tipo].lower()}.")
        n = catalogo_planos.cnpjs_em_uso(db, e.id) if e.id else 0
        if n > p.max_cnpjs:
            raise HTTPException(409, f"A conta tem {n} CNPJs ativos e o plano {p.nome} vai até {p.max_cnpjs}. "
                                     "Desative empresas ou escolha um plano maior.")
        if d.mensalidade is None and e.mensalidade is None and not e.uso_livre:
            d.mensalidade = p.preco
    if codigo != e.plano:
        nomes = {k: v.nome for k, v in catalogo_planos.PLANOS.items()}
        _evento(db, e.id, adm, "plano", f"Plano: {nomes.get(e.plano, 'sem plano')} para {nomes.get(codigo, 'sem plano')}") if e.id else None
        e.plano = codigo
    for campo in ("teste_ate", "limite_xmls_mes", "mensalidade", "dia_vencimento", "proximo_vencimento", "observacoes"):
        novo = getattr(d, campo)
        if campo == "observacoes":
            novo = (novo or "").strip() or None
        atual = getattr(e, campo)
        if campo == "mensalidade" and _f(atual) == _f(novo):
            continue
        if atual != novo:
            setattr(e, campo, novo)
            if campo != "observacoes":
                mudancas.append(campo.replace("_", " "))
    if e.dia_vencimento and e.proximo_vencimento is None:
        h = regras.hoje()
        v = regras.no_dia(h.year, h.month, e.dia_vencimento)
        e.proximo_vencimento = v if v >= h else regras.mes_seguinte(v, e.dia_vencimento)
    e.situacao = d.situacao
    if antes != d.situacao:
        _evento(db, e.id, adm, "situacao", f"Situação: {ROTULOS.get(antes, antes)} para {ROTULOS[d.situacao]}")
    if mudancas:
        _evento(db, e.id, adm, "plano", "Alterado: " + ", ".join(mudancas))


def _esc(db: Session, escritorio_id: int) -> Escritorio:
    e = db.get(Escritorio, escritorio_id)
    if e is None:
        raise HTTPException(404, "Escritório não encontrado.")
    return e


@router.put("/escritorios/{escritorio_id}")
def editar_escritorio(escritorio_id: int, d: EdicaoEscritorio, db: Session = Depends(sessao),
                      adm: Usuario = Depends(exigir_admin)):
    e = _esc(db, escritorio_id)
    if e.nome != d.nome.strip():
        _evento(db, e.id, adm, "plano", f"Nome: {e.nome} para {d.nome.strip()}")
        e.nome = d.nome.strip()
    if d.produto is not None and d.produto != e.produto:
        if d.produto == "reforma" and (db.scalar(select(func.count()).select_from(Empresa).where(
                Empresa.escritorio_id == e.id)) or 0):
            raise HTTPException(409, "Esta conta tem empresas cadastradas: a conta só da reforma não tem empresas.")
        a = db.get(Assinatura, e.id)
        if a is not None and a.situacao != "cancelada":
            raise HTTPException(409, "Cancele a assinatura atual antes de trocar o produto: os planos são outros.")
        _evento(db, e.id, adm, "plano", f"Produto: {regras.PRODUTO_ROTULO[e.produto]} para {regras.PRODUTO_ROTULO[d.produto]}")
        e.produto = d.produto
    if d.tipo is not None and d.tipo != e.tipo:
        if d.tipo not in regras.TIPOS:
            raise HTTPException(422, "Tipo de conta inválido: use contador ou empresa.")
        n = db.scalar(select(func.count()).select_from(Empresa).where(Empresa.escritorio_id == e.id)) or 0
        p_novo = catalogo_planos.PLANOS.get((d.plano or "").strip())
        if d.tipo == "empresa" and n > (p_novo.max_cnpjs if p_novo and p_novo.tipo == "empresa" else 1):
            raise HTTPException(409, f"Esta conta tem {n} empresas. A conta de empresa tem um CNPJ só: "
                                     "exclua as outras antes de mudar o tipo.")
        _evento(db, e.id, adm, "plano", f"Tipo de conta: {regras.TIPO_ROTULO[e.tipo]} para {regras.TIPO_ROTULO[d.tipo]}")
        e.tipo = d.tipo
    _aplicar_plano(db, e, d, adm)
    db.commit()
    return _detalhe(db, e)


@router.post("/escritorios/{escritorio_id}/pagamento")
def registrar_pagamento(escritorio_id: int, d: Pagamento, db: Session = Depends(sessao),
                        adm: Usuario = Depends(exigir_admin)):
    """Registra o pagamento e empurra o vencimento um mês (a cobrança é feita fora do sistema)."""
    e = _esc(db, escritorio_id)
    valor = d.valor if d.valor is not None else e.mensalidade
    referente = e.proximo_vencimento
    if referente is not None:
        e.proximo_vencimento = regras.mes_seguinte(referente, e.dia_vencimento)
    texto = f"Pagamento recebido em {(d.data or regras.hoje()):%d/%m/%Y}"
    if referente:
        texto += f", referente ao vencimento de {referente:%d/%m/%Y}"
    if (d.observacao or "").strip():
        texto += f". {d.observacao.strip()}"
    _evento(db, e.id, adm, "pagamento", texto, valor)
    db.commit()
    return _detalhe(db, e)


@router.get("/escritorios/{escritorio_id}/historico")
def historico(escritorio_id: int, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    _esc(db, escritorio_id)
    nomes = {u.id: u.nome or u.email for u in db.scalars(select(Usuario))}
    return [{"id": ev.id, "momento": _utc(ev.momento), "tipo": ev.tipo, "descricao": ev.descricao,
             "valor": _f(ev.valor), "por": nomes.get(ev.usuario_id)}
            for ev in db.scalars(select(EscritorioEvento).where(EscritorioEvento.escritorio_id == escritorio_id)
                                 .order_by(EscritorioEvento.momento.desc(), EscritorioEvento.id.desc()).limit(200))]


def _criar(db: Session, email: str, nome: str, **kw) -> dict:
    senha = auth.senha_aleatoria()
    try:
        u = auth.criar_usuario(db, email, nome, senha, trocar_senha=True, **kw)
    except auth.ErroLogin as e:
        db.rollback()
        raise HTTPException(409 if "Já existe" in str(e) else 422, str(e)) from None
    db.commit()
    # A senha inicial só aparece nesta resposta (não é gravada nem vai para log)
    return {"usuario": _usuario_out(u), "senha_inicial": senha}


@router.post("/escritorios", status_code=201)
def criar_escritorio(d: NovoEscritorio, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    senha = auth.senha_aleatoria()
    try:
        u = auth.criar_usuario(db, d.email, d.nome_usuario, senha, trocar_senha=True, novo_escritorio=d.nome,
                               tipo=d.tipo)
    except auth.ErroLogin as ex:
        db.rollback()
        raise HTTPException(409 if "Já existe" in str(ex) else 422, str(ex)) from None
    e = db.get(Escritorio, u.escritorio_id)
    e.produto = d.produto
    e.situacao = d.situacao if d.situacao in regras.SITUACOES else "ativo"  # sem evento de "mudança" na criação
    _aplicar_plano(db, e, d, adm)
    _evento(db, e.id, adm, "criado", f"Conta de {regras.TIPO_ROTULO[e.tipo].lower()} criada ({ROTULOS[e.situacao]}), "
                                     f"primeiro usuário {u.email}")
    db.commit()
    # A senha inicial só aparece nesta resposta (não é gravada nem vai para log)
    return {"usuario": _usuario_out(u), "senha_inicial": senha}


@router.post("/escritorios/{escritorio_id}/usuarios", status_code=201)
def criar_usuario(escritorio_id: int, d: NovoUsuario, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    if db.get(Escritorio, escritorio_id) is None:
        raise HTTPException(404, "Escritório não encontrado.")
    return _criar(db, d.email, d.nome, escritorio_id=escritorio_id)


def _usuario(db: Session, usuario_id: int) -> Usuario:
    u = db.get(Usuario, usuario_id)
    if u is None:
        raise HTTPException(404, "Usuário não encontrado.")
    return u


@router.post("/usuarios/{usuario_id}/senha")
def nova_senha(usuario_id: int, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    u = _usuario(db, usuario_id)
    if u.id == adm.id:
        raise HTTPException(409, "Para a sua própria senha, use Trocar senha no menu do usuário.")
    senha = auth.senha_aleatoria()
    u.senha_hash, u.trocar_senha, u.ativo = auth.gerar_hash(senha), True, True
    auth.encerrar_sessoes(db, u.id)
    db.commit()
    return {"usuario": _usuario_out(u), "senha_inicial": senha}


@router.put("/usuarios/{usuario_id}/ativo")
def definir_ativo(usuario_id: int, d: Ativo, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    u = _usuario(db, usuario_id)
    if u.id == adm.id and not d.ativo:
        raise HTTPException(409, "Você não pode desativar o próprio acesso.")
    u.ativo = d.ativo
    if not d.ativo:
        auth.encerrar_sessoes(db, u.id)
    db.commit()
    return _usuario_out(u)


# --- usuários da administração --------------------------------------------------

def _administrador_out(db: Session, u: Usuario, nomes_esc: dict[int, str]) -> dict:
    return {**_usuario_out(u), "so_administracao": u.escritorio_id is None,
            "escritorio": nomes_esc.get(u.escritorio_id) if u.escritorio_id else None}


@router.get("/administradores")
def listar_administradores(db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    nomes = dict(db.execute(select(Escritorio.id, Escritorio.nome)).all())
    return [_administrador_out(db, u, nomes)
            for u in db.scalars(select(Usuario).where(Usuario.admin_sistema).order_by(Usuario.nome, Usuario.email))]


@router.post("/administradores", status_code=201)
def criar_administrador(d: NovoUsuario, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    """Usuário só da administração: sem escritório, nunca entra no sistema. Troca a senha no primeiro login."""
    r = _criar(db, d.email, d.nome, so_administracao=True)
    r["usuario"] = _administrador_out(db, db.get(Usuario, r["usuario"]["id"]), {})
    return r


@router.delete("/administradores/{usuario_id}")
def remover_administrador(usuario_id: int, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    """Tira o acesso à administração de quem também usa o sistema (o acesso ao sistema continua).
    Usuário só da administração não perde o papel: é desativado (Desativar)."""
    u = _usuario(db, usuario_id)
    if not u.admin_sistema:
        raise HTTPException(409, "Esta pessoa não tem acesso à administração.")
    if u.id == adm.id:
        raise HTTPException(409, "Você não pode tirar o próprio acesso à administração.")
    if u.escritorio_id is None:
        raise HTTPException(409, "Este usuário é só da administração: use Desativar.")
    u.admin_sistema = False
    db.execute(delete(SessaoUsuario).where(SessaoUsuario.usuario_id == u.id, SessaoUsuario.area == "admin"))
    db.commit()
    return _usuario_out(u)


# --- Volume: XMLs capturados do ADN e notas emitidas pelo Contask NF ----------------------------

EMITIDAS = ("autorizada", "cancelada", "substituida")  # passaram pela Sefin/ISSNet e viraram NFS-e


@router.get("/volume")
def volume(db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    """Contadores no total e por escritório (sem a lista de empresas: são clientes dos
    nossos clientes). XMLs = documentos recebidos do ADN (notas e eventos);
    no mês = recebidos nas buscas do mês (o que conta para o plano). Emitidas = NFS-e geradas pelo
    Contask NF em produção (autorizadas, depois canceladas ou substituídas); homologação à parte."""
    ini = inicio_do_mes()

    def por_empresa(consulta) -> dict[int, int]:
        return {k: int(v or 0) for k, v in db.execute(consulta).all()}

    xmls = por_empresa(select(DocumentoDfe.empresa_id, func.count()).group_by(DocumentoDfe.empresa_id))
    xmls_mes = por_empresa(select(BuscaJob.empresa_id, func.sum(BuscaJob.docs_recebidos))
                           .where(BuscaJob.tipo == "incremental", BuscaJob.iniciado_em >= ini).group_by(BuscaJob.empresa_id))
    emitida = NotaEmitida.situacao.in_(EMITIDAS)
    emitidas = por_empresa(select(NotaEmitida.empresa_id, func.count())
                           .where(emitida, NotaEmitida.ambiente == 1).group_by(NotaEmitida.empresa_id))
    emitidas_mes = por_empresa(select(NotaEmitida.empresa_id, func.count())
                               .where(emitida, NotaEmitida.ambiente == 1, NotaEmitida.autorizado_em >= ini)
                               .group_by(NotaEmitida.empresa_id))
    homologacao = por_empresa(select(NotaEmitida.empresa_id, func.count())
                              .where(emitida, NotaEmitida.ambiente != 1).group_by(NotaEmitida.empresa_id))
    campos = {"xmls": xmls, "xmls_mes": xmls_mes, "emitidas": emitidas, "emitidas_mes": emitidas_mes,
              "homologacao": homologacao}

    # só o total por escritório: nome e CNPJ das empresas (clientes dos nossos clientes) não saem daqui
    empresas: dict[int, list[int]] = {}
    for emp_id, esc_id in db.execute(select(Empresa.id, Empresa.escritorio_id)).all():
        empresas.setdefault(esc_id, []).append(emp_id)

    def somar(linhas: list[dict]) -> dict:
        return {k: sum(x[k] for x in linhas) for k in campos}

    escritorios = []
    for e in db.scalars(select(Escritorio).order_by(Escritorio.nome)):
        ids = empresas.get(e.id, [])
        conta = {k: sum(v.get(i, 0) for i in ids) for k, v in campos.items()}
        escritorios.append({"id": e.id, "nome": e.nome, "tipo": e.tipo, "situacao": e.situacao, "empresas": len(ids), **conta})
    escritorios.sort(key=lambda x: (-x["xmls"] - x["emitidas"], x["nome"]))
    return {"totais": somar(escritorios), "inicio_mes": ini, "escritorios": escritorios}


@router.get("/planos")
def listar_planos(adm: Usuario = Depends(exigir_admin)):
    """Planos à venda: o que a administração escolhe no plano de cada cliente."""
    return catalogo_planos.catalogo()
