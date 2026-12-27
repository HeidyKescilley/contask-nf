"""Onde está o XML de um evento de NFS-e, venha ele de onde vier.

O evento chega por quatro caminhos: pela busca no ADN (`documento_dfe`), pela busca no ISSNet do DF, pelo
cancelamento feito no Contask e pela substituição emitida no Contask. Só o primeiro ligava o arquivo ao evento;
os outros gravavam o evento (o status vinha certo) sem dizer onde estava o XML, e a exportação o dava como
"não encontrado" (exportação #34, 37 eventos). Aqui o arquivo é procurado em todos os lugares, na ordem, e o
caminho achado fica gravado no evento. Se não existe no servidor, consulta a Sefin Nacional (só leitura) com o
certificado do emissor da empresa e guarda o XML.
"""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import config
from app.fiscal.parser import XmlInvalido, parse_evento
from app.models import DocumentoDfe, Empresa, EventoNota, NotaEmitida

log = logging.getLogger(__name__)

PRODUCAO = 1


def _arquivo(rel: str | None) -> Path | None:
    if not rel:
        return None
    p = config().dados_dir / rel
    return p if p.is_file() else None


def _codigo_do_xml(p: Path) -> str | None:
    try:
        return parse_evento(p.read_bytes()).codigo
    except (OSError, XmlInvalido):
        return None


def _rel(p: Path) -> str:
    return p.relative_to(config().dados_dir).as_posix()


def arquivo_do_evento(db: Session, ev: EventoNota, *, sefin: bool = True) -> Path | None:
    """Caminho do XML do evento, ou None se não existe em lugar nenhum. Grava no evento o caminho achado
    (sem commit)."""
    if ev.documento_id:
        doc = db.get(DocumentoDfe, ev.documento_id)
        p = _arquivo(doc.xml_path if doc else None)
        if p:
            return p
    p = _arquivo(ev.xml_path)
    if p:
        return p
    achado = _no_servidor(db, ev) or (_na_sefin(db, ev) if sefin else None)
    if achado:
        ev.xml_path = _rel(achado)
    return achado


def sem_xml_proprio(db: Session, ev: EventoNota) -> str | None:
    """Evento que, pela origem, não tem XML próprio (não é falta): devolve o motivo para o relatório.
    Substituição feita no ISSNet do DF: o ISSNet cancela a original sem gerar um XML de evento; a substituição
    fica registrada na nota substituta (que sai na exportação como nota)."""
    if ev.codigo != "105102":
        return None
    orig = db.scalar(select(NotaEmitida).where(NotaEmitida.chave == ev.chave))
    if orig is None or orig.canal != "issnet_df":
        return None
    nova = db.scalar(select(NotaEmitida).where(NotaEmitida.subst_chave == ev.chave))
    num = f" nº {nova.numero}" if nova is not None and nova.numero else ""
    return f"substituição no ISSNet: o ISSNet não gera XML do evento; ela está na nota substituta{num}"


def _no_servidor(db: Session, ev: EventoNota) -> Path | None:
    # Cancelamento feito pelo Contask: o XML devolvido pela Sefin/ISSNet fica na nota emitida
    for ne in db.scalars(select(NotaEmitida).where(NotaEmitida.chave == ev.chave,
                                                   NotaEmitida.xml_cancelamento_path.is_not(None))):
        p = _arquivo(ne.xml_cancelamento_path)
        if p and _codigo_do_xml(p) in (None, ev.codigo):
            return p
    # ISSNet, ADN ou consulta anterior: <dados>/empresas/<cnpj>/eventos/<mês>/<chave>_<código>_*.xml
    e = db.get(Empresa, ev.empresa_id)
    if e is None or not ev.codigo:
        return None
    pasta = config().dados_dir / "empresas" / e.cnpj / "eventos"
    if pasta.is_dir():
        for p in sorted(pasta.glob(f"*/{ev.chave}_{ev.codigo}_*.xml")):
            if p.is_file():
                return p
    return None


def _na_sefin(db: Session, ev: EventoNota) -> Path | None:
    """Consulta de leitura à Sefin Nacional (GET /nfse/{chave}/eventos/{tipo}/1). Nunca falha a exportação."""
    if not ev.codigo or len(ev.chave or "") != 50 or not ev.chave.isdigit():
        return None  # nota municipal (ISSNet) não está na Sefin
    e = db.get(Empresa, ev.empresa_id)
    if e is None:
        return None
    from app.core.demonstracao import eh_demonstracao
    if eh_demonstracao(db, e.escritorio_id):
        return None
    try:
        from app.api.emissor import certificado_emissor
        from app.core.certificados import carregar_pfx
        from app.emissor.motor import _sefin
        cert = certificado_emissor(db, e)
        if cert is None:
            return None
        pfx, senha = carregar_pfx(cert)
        with _sefin(db, e, PRODUCAO, pfx, senha) as cli:
            xml = cli.consultar_evento(ev.chave, ev.codigo)
        pfx = senha = None  # noqa: F841
        if not xml:
            return None
        d = parse_evento(xml)
        destino = (config().dados_dir / "empresas" / e.cnpj / "eventos" / d.mes_arquivo /
                   f"{ev.chave}_{ev.codigo}_sefin.xml")
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        tmp.write_bytes(xml)
        tmp.replace(destino)
        return destino
    except Exception as ex:  # noqa: BLE001 - sem o XML, o evento sai na lista de ausentes do relatório
        log.warning("Evento %s (%s) não obtido na Sefin: %s", ev.id, ev.codigo, type(ex).__name__)
        return None
