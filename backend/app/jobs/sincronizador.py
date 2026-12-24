"""Executa um job de busca: percorre a distribuição do ADN a partir do último NSU salvo.

Garantias:
- NSU exclusivo: a próxima chamada usa o maior NSU recebido (nunca +1).
- Em cada página: grava os arquivos, depois banco + NSU numa única transação. Se algo falhar, o NSU
  não avança e a página é refeita na próxima vez (unicidade de (empresa, nsu) e (empresa, chave)).
- Status da nota vem só dos eventos, recalculado por chave a cada página.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adn.cliente import (
    ClienteADN, DocDFe, ErroADN, ErroCertificadoADN, ErroProcuracao, ErroTemporario, RespostaDFe,
)
from app.core.certificados import carregar_pfx, situacao_validade
from app.core import procuracao
from app.core.config import config
from app.core.uso import limite_atingido
from app.fiscal.parser import XmlInvalido, parse_evento, parse_nfse
from app.fiscal.status import DESCRICOES, EventoStatus, calcular_status
from app.models import BuscaJob, BuscaLog, Certificado, DocumentoDfe, Empresa, EventoNota, Nota, SyncEstado
from .barramento import barramento

log = logging.getLogger("contask.busca")

FabricaCliente = Callable[[bytes, str], ClienteADN]


def agora() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Contexto:
    fabrica: FabricaCliente
    pausa: float = 1.5
    dormir: Callable[[float], None] = lambda s: threading.Event().wait(s)
    deve_parar: Callable[[], bool] = lambda: False  # desligamento do sistema
    publicar: Callable[[dict], None] = field(default=barramento.publicar)


# ---------------------------------------------------------------------------
# Auxiliares
# ---------------------------------------------------------------------------

def certificado_da_empresa(db: Session, e: Empresa) -> Certificado | None:
    if procuracao.por_procuracao(e):
        return procuracao.certificado_procurador(db, e)
    return db.get(Certificado, e.certificado_id) if e.certificado_id else None


def certificados_da_busca(db: Session, e: Empresa) -> list[Certificado]:
    """Por procuração: os certificados da contabilidade, o padrão da empresa primeiro. Senão, o próprio."""
    if procuracao.por_procuracao(e):
        return procuracao.candidatos(db, e)
    c = certificado_da_empresa(db, e)
    return [c] if c else []


def _gravar(caminho: Path, dados: bytes) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(caminho.name + ".tmp")
    tmp.write_bytes(dados)
    os.replace(tmp, caminho)


def _rel(p: Path) -> str:
    return p.relative_to(config().dados_dir).as_posix()


def registrar(db: Session, job: BuscaJob, mensagem: str, nivel: str = "info") -> None:
    db.add(BuscaLog(job_id=job.id, momento=agora(), nivel=nivel, mensagem=mensagem))


def resumo_job(db: Session, job: BuscaJob) -> dict:
    sync = db.get(SyncEstado, job.empresa_id)
    empresa = db.get(Empresa, job.empresa_id)
    return {
        "tipo": "job", "id": job.id, "empresa_id": job.empresa_id, "status": job.status, "tipo_job": job.tipo,
        "paginas": job.paginas, "docs_recebidos": job.docs_recebidos, "notas_ok": job.notas_ok,
        "eventos_ok": job.eventos_ok, "docs_com_erro": job.docs_com_erro, "eventos_sem_nota": job.eventos_sem_nota,
        "ultimo_nsu": job.ultimo_nsu, "mensagem": job.mensagem,
        "situacao_empresa": sync.situacao if sync else None,
        "escritorio_id": empresa.escritorio_id if empresa else None,
    }


def recalcular_status(db: Session, empresa_id: int, chaves: set[str]) -> None:
    if not chaves:
        return
    notas = {n.chave: n for n in db.scalars(select(Nota).where(Nota.empresa_id == empresa_id, Nota.chave.in_(chaves)))}
    eventos: dict[str, list[EventoStatus]] = {}
    for ev in db.scalars(select(EventoNota).where(EventoNota.empresa_id == empresa_id, EventoNota.chave.in_(chaves))):
        eventos.setdefault(ev.chave, []).append(EventoStatus(ev.codigo, ev.data_evento, ev.nsu))
    for chave, nota in notas.items():
        s = calcular_status(eventos.get(chave, []))
        nota.status, nota.status_detalhe = s.status, s.detalhe
        nota.em_analise_fiscal, nota.bloqueada = s.em_analise_fiscal, s.bloqueada
    # nota emitida pelo Contask e cancelada fora dele (portal nacional, ofício): o emissor acompanha o ADN
    from app.emissor.situacao import conciliar_com_adn
    db.flush()
    conciliar_com_adn(db, empresa_id, chaves)


def contar_eventos_sem_nota(db: Session, empresa_id: int) -> int:
    return db.scalar(
        select(func.count(func.distinct(EventoNota.chave))).where(
            EventoNota.empresa_id == empresa_id,
            ~select(Nota.id).where(Nota.empresa_id == empresa_id, Nota.chave == EventoNota.chave).exists(),
        )) or 0


# ---------------------------------------------------------------------------
# Processamento de uma página
# ---------------------------------------------------------------------------

@dataclass
class ResultadoPagina:
    recebidos: int = 0
    novos: int = 0
    notas: int = 0
    eventos: int = 0
    erros: int = 0


def processar_documento(db: Session, empresa: Empresa, doc: DocDFe, chaves: set[str], r: ResultadoPagina) -> None:
    base = config().dados_dir / "empresas" / empresa.cnpj
    existente = db.scalar(select(DocumentoDfe).where(DocumentoDfe.empresa_id == empresa.id, DocumentoDfe.nsu == doc.nsu))
    if existente is not None and existente.processado:
        return  # já veio antes (retomada ou "refazer"): nada a fazer
    reg = existente or DocumentoDfe(empresa_id=empresa.id, nsu=doc.nsu)
    reg.chave, reg.tipo_documento, reg.tipo_evento, reg.gerado_em = doc.chave, doc.tipo_documento, doc.tipo_evento, doc.gerado_em
    reg.processado, reg.erro_processamento = False, None
    if existente is None:
        db.add(reg)
    r.novos += 1

    if doc.xml is None:
        reg.erro_processamento = doc.erro or "Documento sem XML."
        r.erros += 1
        return
    reg.sha256 = hashlib.sha256(doc.xml).hexdigest()

    try:
        if doc.tipo_documento == "NFSE":
            d = parse_nfse(doc.xml)
            caminho = base / "xml" / d.mes_arquivo / f"{d.chave}.xml"
            _gravar(caminho, doc.xml)
            reg.xml_path, reg.chave = _rel(caminho), d.chave
            nota = db.scalar(select(Nota).where(Nota.empresa_id == empresa.id, Nota.chave == d.chave))
            if nota is None:
                nota = Nota(empresa_id=empresa.id, chave=d.chave, status="autorizada")
                db.add(nota)
            nota.papel = d.papel(empresa.cnpj)
            nota.numero, nota.serie, nota.n_dps = d.numero, d.serie, d.n_dps
            nota.emitente_doc, nota.emitente_nome, nota.emitente_uf = d.emitente_doc, d.emitente_nome, d.emitente_uf
            nota.prestador_doc, nota.tomador_doc, nota.tomador_nome = d.prestador_doc, d.tomador_doc, d.tomador_nome
            nota.valor_servico, nota.valor_liquido, nota.valor_iss = d.valor_servico, d.valor_liquido, d.valor_iss
            nota.data_emissao, nota.competencia, nota.municipio = d.data_emissao, d.competencia, d.municipio
            nota.c_stat, nota.xml_path, nota.nsu = d.c_stat, _rel(caminho), doc.nsu
            for k, val in (d.retencoes or {}).items():
                setattr(nota, k, val)
            nota.origem = None  # chegou pelo ADN (mesmo que antes tenha sido importada)
            chaves.add(d.chave)
            r.notas += 1
        elif doc.tipo_documento == "EVENTO":
            ev = parse_evento(doc.xml)
            caminho = base / "eventos" / ev.mes_arquivo / f"{ev.chave}_{ev.codigo or 'desconhecido'}_{doc.nsu}.xml"
            _gravar(caminho, doc.xml)
            reg.xml_path, reg.chave = _rel(caminho), ev.chave
            ja = db.scalar(select(EventoNota).where(EventoNota.empresa_id == empresa.id, EventoNota.nsu == doc.nsu))
            # Evento gravado na hora pelo emissor (cancelamento pelo Contask): o do ADN só completa o NSU
            sem_nsu = None if ja is not None else db.scalar(select(EventoNota).where(
                EventoNota.empresa_id == empresa.id, EventoNota.chave == ev.chave, EventoNota.codigo == ev.codigo,
                EventoNota.nsu.is_(None)))
            if sem_nsu is not None:
                db.flush()
                sem_nsu.nsu, sem_nsu.documento_id = doc.nsu, reg.id
                sem_nsu.data_evento = ev.data_evento or sem_nsu.data_evento
                sem_nsu.descricao = ev.descricao or sem_nsu.descricao
            elif ja is None:
                db.flush()  # garante reg.id
                db.add(EventoNota(empresa_id=empresa.id, chave=ev.chave, codigo=ev.codigo,
                                  descricao=ev.descricao or DESCRICOES.get(ev.codigo or "") or doc.tipo_evento,
                                  data_evento=ev.data_evento, nsu=doc.nsu, documento_id=reg.id))
            chaves.add(ev.chave)
            r.eventos += 1
        else:
            caminho = base / "outros" / f"{doc.nsu}_{doc.tipo_documento or 'desconhecido'}.xml"
            _gravar(caminho, doc.xml)
            reg.xml_path = _rel(caminho)
            reg.erro_processamento = f"Tipo de documento não tratado: {doc.tipo_documento or '(vazio)'}"
            r.erros += 1
            return
        reg.processado = True
    except XmlInvalido as e:
        caminho = base / "com_erro" / f"{doc.nsu}.xml"
        _gravar(caminho, doc.xml)
        reg.xml_path, reg.erro_processamento = _rel(caminho), str(e)
        r.erros += 1


def processar_pagina(db: Session, empresa: Empresa, resp: RespostaDFe) -> ResultadoPagina:
    r = ResultadoPagina(recebidos=len(resp.documentos))
    chaves: set[str] = set()
    for doc in sorted(resp.documentos, key=lambda d: d.nsu):
        processar_documento(db, empresa, doc, chaves, r)
    db.flush()
    recalcular_status(db, empresa.id, chaves)
    if chaves:
        _conciliar_sao_paulo(db, empresa.id, chaves)
    return r


def _conciliar_sao_paulo(db: Session, empresa_id: int, chaves: set[str]) -> None:
    """Notas emitidas pela Prefeitura de São Paulo que esperavam o XML nacional: usa o que a busca trouxe."""
    from app.emissor.saopaulo import envio as sp_envio
    from app.models import NotaEmitida
    for n in db.scalars(select(NotaEmitida).where(NotaEmitida.empresa_id == empresa_id, NotaEmitida.canal == "sao_paulo",
                                                  NotaEmitida.xml_nfse_path.is_(None), NotaEmitida.chave.in_(chaves))):
        sp_envio.conciliar(db, n)


# ---------------------------------------------------------------------------
# Execução do job
# ---------------------------------------------------------------------------

def executar_job(job_id: int, sessao_factory: Callable[[], Session], ctx: Contexto) -> str:
    """Devolve o status final do job."""
    with sessao_factory() as db:
        job = db.get(BuscaJob, job_id)
        if job is None or job.status not in ("fila", "rodando"):
            return job.status if job else "inexistente"
        empresa = db.get(Empresa, job.empresa_id)
        sync = db.get(SyncEstado, empresa.id) or SyncEstado(empresa_id=empresa.id, ultimo_nsu=0)
        db.add(sync)

        primeira_vez = job.ultimo_nsu is None
        if job.tipo == "refazer" and primeira_vez:
            sync.ultimo_nsu = 0
            registrar(db, job, "Refazer do zero: a busca recomeça do NSU 0 (documentos já salvos não são duplicados).")
        if job.tipo == "incremental" and sync.ultima_busca_em is None:
            job.tipo = "inicial"  # histórico ainda não terminou (nunca chegou ao fim da fila): não conta no limite
        job.status, job.iniciado_em = "rodando", job.iniciado_em or agora()
        job.ultimo_nsu = sync.ultimo_nsu
        sync.situacao, sync.ultimo_erro = "buscando", None

        lista = certificados_da_busca(db, empresa)
        validos = [c for c in lista if situacao_validade(c.validade) != "vencido"]
        if not validos:
            msg = "Sem certificado para a busca." if not lista else                 f"Certificado de {lista[0].titular_nome} vencido em {lista[0].validade:%d/%m/%Y}."
            return _finalizar_erro(db, job, sync, "erro_certificado", msg, ctx)
        cert = validos[0]
        tentados = [cert]

        registrar(db, job, f"Início ({job.tipo}) a partir do NSU {sync.ultimo_nsu}, com o certificado de {cert.titular_nome}.")
        db.commit()
        ctx.publicar(resumo_job(db, job))

        def abrir(c: Certificado):
            pfx, senha = carregar_pfx(c)
            try:
                return ctx.fabrica(pfx, senha)
            finally:
                del senha

        try:
            cliente = abrir(cert)
        except Exception as e:  # noqa: BLE001
            log.exception("Falha ao carregar o certificado")
            return _finalizar_erro(db, job, sync, "erro_certificado", f"Não foi possível carregar o certificado: {type(e).__name__}.", ctx)

        try:
            nsu = sync.ultimo_nsu
            while True:
                db.refresh(job)
                if job.status in ("pausado", "cancelado"):
                    sync.situacao = "em_dia" if sync.ultima_busca_em else "nunca_buscada"
                    registrar(db, job, "Busca pausada." if job.status == "pausado" else "Busca cancelada.")
                    db.commit()
                    ctx.publicar(resumo_job(db, job))
                    return job.status
                if ctx.deve_parar():
                    job.status = "fila"  # retoma do NSU salvo na próxima abertura
                    registrar(db, job, "Sistema encerrado: a busca continua de onde parou na próxima abertura.")
                    db.commit()
                    return job.status

                if job.tipo == "incremental" and limite_atingido(db, empresa.escritorio_id):
                    return _finalizar_erro(db, job, sync, "limite_mes",
                                           "Limite mensal de XMLs do plano atingido. As buscas voltam no próximo mês "
                                           "ou após ampliar o plano.", ctx)

                def _esperando(msg: str):
                    with sessao_factory() as db2:
                        db2.add(BuscaLog(job_id=job.id, momento=agora(), nivel="aviso", mensagem=msg))
                        db2.commit()
                    ctx.publicar({"tipo": "log", "id": job.id, "empresa_id": empresa.id,
                                  "escritorio_id": empresa.escritorio_id, "nivel": "aviso", "mensagem": msg})

                db.commit()  # devolve a conexão ao pool enquanto espera o ADN (a chamada pode levar minutos)
                try:
                    resp = cliente.distribuicao(nsu, cnpj=empresa.cnpj, ao_esperar=_esperando)
                except (ErroProcuracao, ErroCertificadoADN) as e:
                    sem_procuracao = isinstance(e, ErroProcuracao)
                    proximo = next((c for c in validos if c not in tentados), None)
                    if proximo is None:
                        if not sem_procuracao:
                            _erro_certificado_em_todas(db, cert.id, job.id)
                        if sem_procuracao and len(tentados) > 1:
                            nomes = " e ".join(c.titular_nome for c in tentados)
                            msg = f"Nenhum dos certificados da contabilidade ({nomes}) tem procuração desta empresa. {e}"
                        else:
                            msg = str(e)
                        return _finalizar_erro(db, job, sync, "sem_procuracao" if sem_procuracao else "erro_certificado", msg, ctx)
                    motivo = "não tem procuração desta empresa" if sem_procuracao else "foi recusado pelo ADN"
                    registrar(db, job, f"O certificado de {cert.titular_nome} {motivo}. Tentando o de {proximo.titular_nome}.", "aviso")
                    db.commit()
                    cliente.close()
                    cert = proximo
                    tentados.append(cert)
                    try:
                        cliente = abrir(cert)
                    except Exception as ex:  # noqa: BLE001
                        log.exception("Falha ao carregar o certificado")
                        return _finalizar_erro(db, job, sync, "erro_certificado",
                                               f"Não foi possível carregar o certificado: {type(ex).__name__}.", ctx)
                    continue
                except (ErroTemporario, ErroADN) as e:
                    return _finalizar_erro(db, job, sync, "erro", str(e), ctx)

                if procuracao.por_procuracao(empresa) and procuracao.definir_padrao(empresa, cert) and len(validos) > 1:
                    registrar(db, job, f"Procuração confirmada no certificado de {cert.titular_nome}: ele fica como padrão desta empresa.")

                if resp.tipo_consulta:
                    sync.tipo_consulta = resp.tipo_consulta
                if resp.fim:
                    job.eventos_sem_nota = contar_eventos_sem_nota(db, empresa.id)
                    job.status, job.finalizado_em = "concluido", agora()
                    sync.situacao, sync.ultima_busca_em = "em_dia", agora()
                    registrar(db, job, f"Fim da fila no NSU {nsu}. {job.notas_ok} nota(s) e {job.eventos_ok} evento(s) novos.")
                    db.commit()
                    ctx.publicar(resumo_job(db, job))
                    return job.status

                maior = resp.maior_nsu
                if maior is None or maior <= nsu:
                    return _finalizar_erro(db, job, sync, "erro", f"O ADN devolveu NSU {maior} a partir de {nsu}: resposta inconsistente.", ctx)
                try:
                    r = processar_pagina(db, empresa, resp)
                    sync.ultimo_nsu = maior  # NSU exclusivo: sem +1
                    job.ultimo_nsu = maior
                    job.paginas += 1
                    job.docs_recebidos += r.recebidos
                    job.notas_ok += r.notas
                    job.eventos_ok += r.eventos
                    job.docs_com_erro += r.erros
                    job.eventos_sem_nota = contar_eventos_sem_nota(db, empresa.id)
                    registrar(db, job, f"NSU {nsu + 1}–{maior}: {r.recebidos} documento(s), {r.notas} nota(s), "
                                       f"{r.eventos} evento(s){f', {r.erros} com erro' if r.erros else ''}.")
                    db.commit()
                except Exception as e:  # noqa: BLE001 - a página inteira volta; o NSU não avança
                    db.rollback()
                    log.exception("Falha ao gravar a página")
                    return _finalizar_erro(db, db.get(BuscaJob, job_id), db.get(SyncEstado, empresa.id), "erro",
                                           f"Falha ao gravar a página a partir do NSU {nsu}: {type(e).__name__}: {e}", ctx)
                nsu = maior
                ctx.publicar(resumo_job(db, job))
                db.commit()  # sem conexão presa durante a pausa entre páginas
                ctx.dormir(ctx.pausa)
        finally:
            cliente.close()


def _finalizar_erro(db: Session, job: BuscaJob, sync: SyncEstado, situacao: str, msg: str, ctx: Contexto) -> str:
    job.status, job.finalizado_em, job.mensagem = "erro", agora(), msg
    sync.situacao, sync.ultimo_erro = situacao, msg
    registrar(db, job, msg, "erro")
    db.commit()
    ctx.publicar(resumo_job(db, job))
    return job.status


def _erro_certificado_em_todas(db: Session, cert_id: int, job_atual: int) -> None:
    """Certificado recusado: os demais jobs na fila com o mesmo certificado não devem tentar."""
    for j in db.scalars(select(BuscaJob).where(BuscaJob.status == "fila", BuscaJob.id != job_atual)):
        e = db.get(Empresa, j.empresa_id)
        lista = certificados_da_busca(db, e) if e else []
        if len(lista) == 1 and lista[0].id == cert_id:  # com outro certificado, a busca dela ainda tenta o outro
            j.status, j.mensagem, j.finalizado_em = "erro", "Certificado recusado pelo ADN em outra busca.", agora()
            s = db.get(SyncEstado, j.empresa_id)
            if s:
                s.situacao, s.ultimo_erro = "erro_certificado", j.mensagem
