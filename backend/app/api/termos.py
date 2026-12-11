"""Termos de Uso e contrato: leitura da versão vigente, aceite do usuário e gestão pela administração."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.admin import _utc, exigir_admin
from app.api.auth import ip_cliente
from app.core import termos as regras
from app.core.db import sessao
from app.models import AceiteTermo, Escritorio, TermoVersao, Usuario, agora

router = APIRouter(prefix="/api/termos", tags=["termos"])
admin = APIRouter(prefix="/api/admin/termos", tags=["admin"])


@router.get("/vigente")
def vigente(db: Session = Depends(sessao)):
    """Pública: a tela de cadastro e a página /termos mostram o texto antes do login."""
    return regras.versao_json(regras.vigente(db))


class Aceite(BaseModel):
    versao: int  # número da versão lida na tela (evita aceitar uma versão diferente da mostrada)


@router.post("/aceitar")
def aceitar(d: Aceite, request: Request, db: Session = Depends(sessao)):
    u: Usuario = request.state.usuario
    v = regras.vigente(db)
    if v is None:
        raise HTTPException(404, "Não há termos para aceitar.")
    if d.versao != v.numero:
        raise HTTPException(409, "Os termos foram atualizados. Leia a versão nova para aceitar.")
    a = regras.aceitar(db, db.get(Usuario, u.id), v, ip_cliente(request), request.headers.get("user-agent"))
    db.commit()
    return {"versao": v.numero, "aceito_em": _utc(a.aceito_em)}


# --- administração -------------------------------------------------------------

class Texto(BaseModel):
    titulo: str = Field(min_length=3, max_length=200)
    resumo: str | None = Field(None, max_length=2000)
    termos: str = Field(min_length=20, max_length=200_000)
    contrato: str = Field(min_length=20, max_length=200_000)


def _contagem(db: Session) -> tuple[dict[int, int], int]:
    por_versao = dict(db.execute(select(AceiteTermo.versao_id, func.count()).group_by(AceiteTermo.versao_id)).all())
    usuarios = db.scalar(select(func.count()).select_from(Usuario).where(Usuario.escritorio_id.is_not(None),
                                                                           Usuario.ativo)) or 0
    return por_versao, int(usuarios)


def _out(v: TermoVersao, aceites: int, usuarios: int, vig_id: int | None) -> dict:
    d = regras.versao_json(v)
    d |= {"publicado_em": _utc(v.publicado_em), "criado_em": _utc(v.criado_em), "aceites": aceites,
          "usuarios": usuarios, "vigente": v.id == vig_id, "campos_pendentes": regras.campos_pendentes(v.termos, v.contrato)}
    return d


@admin.get("")
def listar(db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    por_versao, usuarios = _contagem(db)
    vig = regras.vigente(db)
    versoes = [_out(v, por_versao.get(v.id, 0), usuarios, vig.id if vig else None)
               for v in db.scalars(select(TermoVersao).order_by(TermoVersao.numero.desc()))]
    ultima = versoes[0] if versoes else None
    modelo = ({k: ultima[k] for k in ("titulo", "termos", "contrato")} | {"resumo": ""}) if ultima \
        else regras.rascunho_do_repositorio()
    return {"versoes": versoes, "modelo": modelo}


def _rascunho(db: Session, versao_id: int) -> TermoVersao:
    v = db.get(TermoVersao, versao_id)
    if v is None:
        raise HTTPException(404, "Versão não encontrada.")
    if v.publicado_em is not None:
        raise HTTPException(409, "Versão publicada não muda. Crie uma versão nova.")
    return v


@admin.post("", status_code=201)
def criar(d: Texto, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    if db.scalar(select(TermoVersao.id).where(TermoVersao.publicado_em.is_(None))) is not None:
        raise HTTPException(409, "Já existe um rascunho. Edite ou apague o rascunho antes de criar outro.")
    numero = (db.scalar(select(func.max(TermoVersao.numero))) or 0) + 1
    v = TermoVersao(numero=numero, titulo=d.titulo.strip(), resumo=(d.resumo or "").strip() or None,
                    termos=d.termos, contrato=d.contrato)
    db.add(v)
    db.commit()
    return _out(v, 0, _contagem(db)[1], None)


@admin.put("/{versao_id}")
def editar(versao_id: int, d: Texto, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    v = _rascunho(db, versao_id)
    v.titulo, v.resumo = d.titulo.strip(), (d.resumo or "").strip() or None
    v.termos, v.contrato = d.termos, d.contrato
    db.commit()
    return _out(v, 0, _contagem(db)[1], None)


@admin.delete("/{versao_id}", status_code=204)
def apagar(versao_id: int, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    db.delete(_rascunho(db, versao_id))
    db.commit()


@admin.post("/{versao_id}/publicar")
def publicar(versao_id: int, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    v = _rascunho(db, versao_id)
    faltam = regras.campos_pendentes(v.termos, v.contrato)
    if faltam:
        raise HTTPException(422, "Preencha os campos entre colchetes antes de publicar: " + ", ".join(faltam[:8])
                            + (" e outros." if len(faltam) > 8 else "."))
    v.hash = regras.calcular_hash(v.termos, v.contrato)
    v.publicado_em = agora()
    v.publicado_por_id = adm.id
    db.commit()
    regras.limpar_cache()
    por_versao, usuarios = _contagem(db)
    return _out(v, por_versao.get(v.id, 0), usuarios, v.id)


@admin.get("/{versao_id}/aceites")
def aceites(versao_id: int, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    if db.get(TermoVersao, versao_id) is None:
        raise HTTPException(404, "Versão não encontrada.")
    nomes = dict(db.execute(select(Escritorio.id, Escritorio.nome)).all())
    return [{"id": a.id, "nome": a.nome, "email": a.email, "escritorio": nomes.get(a.escritorio_id),
             "escritorio_id": a.escritorio_id, "aceito_em": _utc(a.aceito_em), "ip": a.ip, "origem": a.origem}
            for a in db.scalars(select(AceiteTermo).where(AceiteTermo.versao_id == versao_id)
                                .order_by(AceiteTermo.aceito_em.desc()))]


def aceites_dos_usuarios(db: Session) -> tuple[int | None, dict[int, dict]]:
    """Para a lista de clientes: número da versão vigente e o aceite dela de cada usuário."""
    v = regras.vigente(db)
    if v is None:
        return None, {}
    return v.numero, {a.usuario_id: {"aceito_em": _utc(a.aceito_em), "ip": a.ip, "origem": a.origem}
                      for a in db.scalars(select(AceiteTermo).where(AceiteTermo.versao_id == v.id))}
