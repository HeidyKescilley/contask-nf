"""Nota emitida pelo Contask entra nos Serviços Prestados na hora, sem esperar a busca no ADN.

As notas do ISSNet do DF (empresas fora do Simples) nem chegam pelo ADN, e as da Sefin Nacional chegam só na
próxima busca. Autorizada a nota em produção, a `Nota` da empresa é gravada a partir do XML da NFS-e (origem
"emitida"), e passa a contar nos prestados, no dashboard e nas exportações. Quando o ADN trouxer a mesma chave,
a busca completa a nota e ela passa a ser "do ADN" (origem vazia).

O status continua vindo só de eventos: o cancelamento feito pelo Contask grava o evento da nota (sem NSU) a
partir do XML devolvido pela Sefin/ISSNet; o mesmo evento vindo depois pelo ADN só ganha o NSU.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.config import config
from app.fiscal.parser import XmlInvalido, parse_evento, parse_nfse
from app.fiscal.status import CANCELAMENTOS, DESCRICOES
from app.models import Empresa, EventoNota, Nota, NotaEmitida

log = logging.getLogger(__name__)

PRODUCAO = 1
ORIGEM = "emitida"


def _ler(rel: str | None) -> bytes | None:
    if not rel:
        return None
    try:
        return (config().dados_dir / rel).read_bytes()
    except OSError:
        return None


def _evento(db: Session, empresa_id: int, chave: str, codigo: str, data: datetime | None,
            xml_path: str | None = None) -> bool:
    ja = db.scalar(select(EventoNota.id).where(EventoNota.empresa_id == empresa_id, EventoNota.chave == chave,
                                               EventoNota.codigo == codigo))
    if ja:
        return False
    db.add(EventoNota(empresa_id=empresa_id, chave=chave, codigo=codigo, descricao=DESCRICOES.get(codigo),
                      data_evento=data, xml_path=xml_path))
    return True


def _cancelamento(nota: NotaEmitida) -> tuple[str, datetime | None]:
    """Código e data do evento de cancelamento da nota emitida (do XML guardado ou da situação)."""
    xml = _ler(nota.xml_cancelamento_path)
    if xml:
        try:
            ev = parse_evento(xml)
            if ev.codigo:
                return ev.codigo, ev.data_evento or nota.cancelado_em
        except XmlInvalido:
            pass
    return ("105102" if nota.substituida_por_id else "101101"), nota.cancelado_em


def espelhar(db: Session, nota: NotaEmitida) -> bool:
    """Grava (ou atualiza o status de) a nota nos prestados da empresa. Só produção. Não faz commit.
    Nunca falha a emissão: problema aqui fica no log e a busca no ADN completa depois."""
    if nota.ambiente != PRODUCAO or not nota.chave or nota.situacao not in ("autorizada", "cancelada"):
        return False
    try:
        return _espelhar(db, nota)
    except Exception:  # noqa: BLE001
        log.exception("Nota emitida %s não entrou nos prestados", nota.id)
        return False


def _espelhar(db: Session, nota: NotaEmitida) -> bool:
    from app.jobs.sincronizador import recalcular_status
    e = db.get(Empresa, nota.empresa_id)
    n = db.scalar(select(Nota).where(Nota.empresa_id == e.id, Nota.chave == nota.chave))
    if n is None:
        xml = _ler(nota.xml_nfse_path)
        if not xml:
            return False
        d = parse_nfse(xml)
        n = Nota(empresa_id=e.id, chave=nota.chave, status="autorizada", origem=ORIGEM, papel=d.papel(e.cnpj),
                 numero=d.numero, serie=d.serie, n_dps=d.n_dps, emitente_doc=d.emitente_doc,
                 emitente_nome=d.emitente_nome, emitente_uf=d.emitente_uf, prestador_doc=d.prestador_doc,
                 tomador_doc=d.tomador_doc, tomador_nome=d.tomador_nome, valor_servico=d.valor_servico,
                 valor_liquido=d.valor_liquido, valor_iss=d.valor_iss, data_emissao=d.data_emissao,
                 competencia=d.competencia or nota.competencia, municipio=d.municipio, c_stat=d.c_stat,
                 xml_path=nota.xml_nfse_path)
        for k, v in (d.retencoes or {}).items():
            setattr(n, k, v)
        db.add(n)
    chaves = {nota.chave}
    if nota.situacao == "cancelada":
        codigo, data = _cancelamento(nota)
        if not any(db.scalars(select(EventoNota.id).where(EventoNota.empresa_id == e.id, EventoNota.chave == nota.chave,
                                                          EventoNota.codigo.in_(CANCELAMENTOS)))):
            _evento(db, e.id, nota.chave, codigo, data, nota.xml_cancelamento_path if _ler(nota.xml_cancelamento_path) else None)
    if nota.subst_chave:  # a substituta autorizada cancela a original, do Contask ou não
        if db.scalar(select(Nota.id).where(Nota.empresa_id == e.id, Nota.chave == nota.subst_chave)):
            _evento(db, e.id, nota.subst_chave, "105102", nota.autorizado_em)
            chaves.add(nota.subst_chave)
    db.flush()
    recalcular_status(db, e.id, chaves)
    return True


def espelhar_pendentes(db: Session) -> int:
    """Notas emitidas em produção que ainda não estão nos prestados (as anteriores a esta função). Faz commit."""
    faltando = db.scalars(
        select(NotaEmitida)
        .outerjoin(Nota, and_(Nota.empresa_id == NotaEmitida.empresa_id, Nota.chave == NotaEmitida.chave))
        .where(NotaEmitida.ambiente == PRODUCAO, NotaEmitida.chave.is_not(None),
               NotaEmitida.situacao.in_(("autorizada", "cancelada")), Nota.id.is_(None))).all()
    feitas = sum(1 for nota in faltando if espelhar(db, nota))
    db.commit()
    return feitas
