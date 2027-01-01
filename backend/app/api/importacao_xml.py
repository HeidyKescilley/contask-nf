"""Envio único de XMLs (solto, ZIP ou RAR): NFS-e que não estão no ADN e NF-e de entrada anteriores à captura.
O sistema reconhece cada documento e grava no lugar certo."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.api.escopo import escritorio_atual
from app.core.db import nova_sessao
from app.fiscal import importacao

router = APIRouter(prefix="/api/notas", tags=["notas"])
log = logging.getLogger("contask.importacao")
MAX_ARQUIVOS_ENVIO = 50


async def _ler(arq: UploadFile) -> bytes:
    partes, total = [], 0
    while bloco := await arq.read(1024 * 1024):
        total += len(bloco)
        if total > importacao.MAX_UPLOAD:
            raise HTTPException(413, f"{arq.filename}: passa de 100 MB. Divida em arquivos menores.")
        partes.append(bloco)
    return b"".join(partes)


def nome_valido(nome: str | None) -> str:
    """Só o nome do arquivo (sem pastas); aceita XML, ZIP ou RAR."""
    n = (nome or "arquivo").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if not n.lower().endswith((".xml", ".zip", ".rar")):
        raise HTTPException(422, f"{n}: envie XML, ZIP ou RAR.")
    return n


def importar_na_sessao(db, esc: int, arquivos: list[tuple[str, bytes]], empresa_id: int | None) -> dict:
    """Importa e grava (commit). Usado pela tela, pela API pública e pelo MCP."""
    try:
        r = importacao.importar(db, esc, arquivos, empresa_id)
    except importacao.ErroArquivo as e:
        db.rollback()
        raise HTTPException(422, str(e)) from None
    db.commit()
    log.info("Importação de XML: escritório %s, %s notas novas, %s duplicadas", esc, r.notas_novas, r.duplicadas)
    return resumo_out(r)


def _processar(esc: int, arquivos: list[tuple[str, bytes]], empresa_id: int | None) -> dict:
    with nova_sessao() as db:
        return importar_na_sessao(db, esc, arquivos, empresa_id)


def resumo_out(r) -> dict:
    return {
        "arquivos_xml": r.arquivos_xml, "notas_novas": r.notas_novas, "duplicadas": r.duplicadas,
        "eventos_novos": r.eventos_novos, "sem_empresa": r.sem_empresa, "invalidos": r.invalidos, "nao_nfse": r.nao_nfse,
        "nfe_novas": r.nfe_novas, "nfe_completadas": r.nfe_completadas, "nfe_saidas": r.nfe_saidas,
        "empresas": [{"id": k, **v} for k, v in r.empresas.items()], "avisos": r.avisos,
    }


@router.post("/importar")
async def importar_xmls(arquivos: list[UploadFile] = File(...), empresa_id: int | None = None,
                        esc: int = Depends(escritorio_atual)):
    """Lê os XMLs (padrão nacional e ABRASF), ignora as notas que a empresa já tem e grava as novas.
    Cada nota vai para a empresa do escritório que é prestadora ou tomadora dela."""
    if not arquivos:
        raise HTTPException(422, "Envie ao menos um arquivo.")
    if len(arquivos) > MAX_ARQUIVOS_ENVIO:
        raise HTTPException(422, f"Envie até {MAX_ARQUIVOS_ENVIO} arquivos por vez (ou junte em um ZIP).")
    lidos = [(nome_valido(a.filename), await _ler(a)) for a in arquivos]
    if empresa_id is not None:
        from app.api.escopo import obter_empresa
        with nova_sessao() as db:
            obter_empresa(db, empresa_id, esc)  # 404 se não for do escritório
    return await run_in_threadpool(_processar, esc, lidos, empresa_id)
