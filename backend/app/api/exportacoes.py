"""Exportações: prévia ao vivo, geração em segundo plano, histórico e download."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
import zipfile

from fastapi.responses import FileResponse, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.escopo import escritorio_atual, obter_empresa, obter_exportacao
from app.core.config import config
from app.core.db import sessao
from app.jobs import exportador_ativo
from app.jobs.exportador import Filtros, gerar, nome_arquivo, previa
from app.models import Empresa, Exportacao

router = APIRouter(prefix="/api", tags=["exportacoes"])


def _empresa(db: Session, empresa_id: int, escritorio_id: int) -> Empresa:
    return obter_empresa(db, empresa_id, escritorio_id)


def _filtros(dados: dict, db: Session | None = None, esc: int | None = None) -> Filtros:
    try:
        f = Filtros.model_validate(dados)
    except ValidationError as ex:
        msg = ex.errors()[0].get("msg", "Filtros inválidos.").replace("Value error, ", "")
        raise HTTPException(422, msg) from None
    if f.escopo == "selecionadas" and db is not None:
        ids = set(f.empresas or [])
        if len(ids) > 2000:
            raise HTTPException(422, "No máximo 2.000 empresas por exportação.")
        validas = set(db.scalars(select(Empresa.id).where(Empresa.escritorio_id == esc, Empresa.id.in_(ids))))
        if validas != ids:
            raise HTTPException(404, "Empresa não encontrada.")
        f.empresas = sorted(ids)
    return f


REFERENCIA = {"prestados": "Saída", "tomados": "Entrada", "ambos": "Entrada e saída"}
STATUS_FILTRO = {"autorizada": "Autorizada", "cancelada": "Cancelada", "rejeitada": "Rejeitada", "todas": "Todas"}


def _out(db: Session, x: Exportacao) -> dict:
    e = db.get(Empresa, x.empresa_id)
    f = Filtros.model_validate(x.filtros)
    documento = {"nfe": "NF-e", "nfse": "NFS-e"}.get(f.documento, "NFS-e e NF-e")
    pronta = x.status == "concluido" and bool(x.zip_path)
    return {"id": x.id, "empresa_id": x.empresa_id, "empresa": (e.apelido or e.razao_social) if e else None,
            "status": x.status, "filtros": x.filtros,
            "descricao": f.descricao(), "total_notas": x.total_notas, "erro": x.erro, "criado_em": x.criado_em,
            "escopo": f.escopo, "arquivo": nome_arquivo(e, f), "disponivel": pronta,
            "documento": documento, "referencia": "Entrada" if f.documento == "nfe" else REFERENCIA[f.tipo],
            "inicio": f.inicio, "fim": f.fim, "status_notas": STATUS_FILTRO[f.status],
            "resumo": x.resumo, "relatorio": pronta and bool((x.resumo or {}).get("relatorio") or x.zip_path)}


@router.post("/empresas/{empresa_id}/exportacoes/previa")
def previa_exportacao(empresa_id: int, dados: dict, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    _empresa(db, empresa_id, esc)
    return previa(db, empresa_id, _filtros(dados, db, esc))


def _regra_teste(db: Session, esc: int, f: Filtros) -> None:
    """Teste grátis: uma exportação, com período definido de até 30 dias."""
    from app.core.escritorios import CONTRATE, em_teste, exportacoes_do_escritorio
    if not em_teste(db, esc):
        return
    cfg = config()
    if exportacoes_do_escritorio(db, esc) >= cfg.teste_max_exportacoes:
        raise HTTPException(402, f"O teste grátis permite uma exportação, e ela já foi feita. {CONTRATE}")
    if f.incluir_pdf:  # como o download do PDF da nota, que no teste só abre para ver
        raise HTTPException(402, f"No teste grátis, os PDFs das notas só abrem para ver; a exportação leva os XMLs. {CONTRATE}")
    if not f.inicio or not f.fim or (f.fim - f.inicio).days + 1 > cfg.teste_max_dias_exportacao:
        raise HTTPException(422, f"No teste grátis, a exportação vale para um período de até "
                                 f"{cfg.teste_max_dias_exportacao} dias. Informe as datas inicial e final.")


@router.post("/empresas/{empresa_id}/exportacoes", status_code=201)
def criar_exportacao(empresa_id: int, dados: dict, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    _empresa(db, empresa_id, esc)
    f = _filtros(dados, db, esc)
    _regra_teste(db, esc, f)
    p = previa(db, empresa_id, f)
    if not p["total"] and not p.get("nfe"):
        raise HTTPException(422, "Nenhuma nota com esses filtros: não há o que exportar.")
    x = Exportacao(empresa_id=empresa_id, filtros=f.model_dump(mode="json"), status="fila")
    db.add(x)
    db.commit()
    ex = exportador_ativo()
    if ex is not None:
        ex.enfileirar(x.id)
    else:  # sem o motor em segundo plano (testes): gera agora
        x.status = "gerando"
        gerar(db, x)
        db.commit()
    return _out(db, x)


ESCOPO = func.coalesce(func.json_extract(Exportacao.filtros, "$.escopo"), "empresa")


@router.get("/empresas/{empresa_id}/exportacoes")
def historico(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Só as exportações desta empresa. As de várias empresas ficam no histórico do escritório."""
    _empresa(db, empresa_id, esc)
    itens = db.scalars(select(Exportacao).where(Exportacao.empresa_id == empresa_id, ESCOPO == "empresa")
                       .order_by(Exportacao.criado_em.desc(), Exportacao.id.desc()).limit(100)).all()
    return [_out(db, x) for x in itens]


@router.get("/exportacoes")
def historico_escritorio(db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Exportações de todas as empresas ou de várias escolhidas, pedidas de qualquer empresa do escritório."""
    itens = db.scalars(select(Exportacao).join(Empresa, Empresa.id == Exportacao.empresa_id)
                       .where(Empresa.escritorio_id == esc, ESCOPO.in_(["todas", "selecionadas"]))
                       .order_by(Exportacao.criado_em.desc(), Exportacao.id.desc()).limit(100)).all()
    return [_out(db, x) for x in itens]


@router.get("/exportacoes/{exp_id}/arquivo")
def baixar(exp_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    x = obter_exportacao(db, exp_id, esc)
    if x.status != "concluido" or not x.zip_path:
        raise HTTPException(409, "A exportação ainda não terminou.")
    p = config().dados_dir / x.zip_path
    if not p.is_file():
        raise HTTPException(410, "O arquivo desta exportação não existe mais. Gere de novo.")
    e = db.get(Empresa, x.empresa_id)
    return FileResponse(p, media_type="application/zip", filename=nome_arquivo(e, Filtros.model_validate(x.filtros)))


@router.get("/exportacoes/{exp_id}/relatorio")
def baixar_relatorio(exp_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Só o relatório (XLSX ou PDF) que está dentro do ZIP da exportação."""
    x = obter_exportacao(db, exp_id, esc)
    if x.status != "concluido" or not x.zip_path:
        raise HTTPException(409, "A exportação ainda não terminou.")
    p = config().dados_dir / x.zip_path
    if not p.is_file():
        raise HTTPException(410, "O arquivo desta exportação não existe mais. Gere de novo.")
    f = Filtros.model_validate(x.filtros)
    nome = (x.resumo or {}).get("relatorio") or (("resumo_empresas" if f.varias else "relatorio") + "." + f.relatorio)
    with zipfile.ZipFile(p) as z:
        if nome not in z.namelist():
            raise HTTPException(404, "Esta exportação não tem relatório.")
        conteudo = z.read(nome)
    tipo = "application/pdf" if nome.endswith(".pdf") else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    base = nome_arquivo(db.get(Empresa, x.empresa_id), f).removesuffix(".zip")
    return Response(conteudo, media_type=tipo,
                    headers={"Content-Disposition": f'attachment; filename="{base}_relatorio.{nome.rsplit(".", 1)[-1]}"'})
