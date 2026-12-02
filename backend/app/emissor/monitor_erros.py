"""Monitor de erros de emissão: registra cada rejeição (ou resultado pendente) e avisa a administração.

- Um registro por código de erro da nota, com escritório, empresa, canal, ambiente e origem.
- A mensagem é gravada com CPF e CNPJ mascarados (sem dados do tomador).
- Quando a mesma nota é autorizada depois, os registros dela ficam como resolvidos.
- Alerta por e-mail aos administradores: código nunca visto, ou o mesmo código 3 vezes em 24 horas num escritório.
Nada aqui pode atrapalhar a emissão: qualquer falha do monitor só vai para o log.
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AcompanhamentoErro, Escritorio, FalhaEmissao, NotaEmitida, Usuario, agora

log = logging.getLogger("contask.monitor_erros")

REPETICOES_ALERTA = 3


def mascarar(texto: str | None) -> str | None:
    """Esconde CPF/CNPJ (com ou sem pontuação) e e-mails que a mensagem do fisco possa trazer."""
    if not texto:
        return texto
    t = re.sub(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", "**.***.***/****-**", texto)
    t = re.sub(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}", "***.***.***-**", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "***@***", t)
    return t[:600]


def origem_da_nota(nota: NotaEmitida, origem: str | None = None) -> str:
    if origem:
        return origem
    if nota.chave_api_id:
        return "api"
    if nota.recorrente_id:
        return "recorrente"
    return "tela"


def registrar(db: Session, nota: NotaEmitida, origem: str | None = None) -> None:
    """Chamado depois de cada envio. Autorizada: resolve os registros anteriores da nota."""
    try:
        if nota.situacao == "autorizada":
            for f in db.scalars(select(FalhaEmissao).where(FalhaEmissao.nota_id == nota.id,
                                                           FalhaEmissao.resolvida_em.is_(None))):
                f.resolvida_em = agora()
            db.commit()
            return
        if nota.situacao not in ("rejeitada", "pendente"):
            return
        codigos: list[tuple[str, str | None]] = []
        if nota.situacao == "pendente":
            codigos.append(("PENDENTE", nota.mensagem))
        for x in nota.erros or []:
            cod = (x.get("codigo") or "").strip().upper()[:20] or "SEM_CODIGO"
            if cod not in [c for c, _ in codigos]:
                codigos.append((cod, " ".join(filter(None, [x.get("descricao"), x.get("complemento")]))))
        if not codigos:
            codigos.append(("SEM_CODIGO", nota.mensagem))
        novos = []
        for cod, msg in codigos:
            db.add(FalhaEmissao(escritorio_id=nota.escritorio_id, empresa_id=nota.empresa_id, nota_id=nota.id,
                                codigo=cod, mensagem=mascarar(msg), canal=nota.canal or "nacional",
                                ambiente=nota.ambiente, origem=origem_da_nota(nota, origem)))
            novos.append(cod)
        db.commit()
        for cod in novos:
            _talvez_alertar(db, cod, nota.escritorio_id)
    except Exception:  # noqa: BLE001 - o monitor nunca derruba a emissão
        log.exception("Falha ao registrar erro de emissão da nota %s", getattr(nota, "id", None))
        db.rollback()


def _talvez_alertar(db: Session, codigo: str, escritorio_id: int) -> None:
    from app.emissor.catalogo_erros import ajuda
    acomp = db.get(AcompanhamentoErro, codigo)
    motivo = None
    if acomp is None:
        acomp = AcompanhamentoErro(codigo=codigo, situacao="novo")
        db.add(acomp)
        motivo = "Código de erro visto pela primeira vez" + ("" if ajuda(codigo) else " (sem catálogo)")
    else:
        desde = agora() - timedelta(hours=24)
        n = db.scalar(select(func.count()).select_from(FalhaEmissao).where(
            FalhaEmissao.codigo == codigo, FalhaEmissao.escritorio_id == escritorio_id, FalhaEmissao.criado_em >= desde))
        ultimo = acomp.alertado_em
        if ultimo is not None and ultimo.tzinfo is None:
            from datetime import timezone
            ultimo = ultimo.replace(tzinfo=timezone.utc)
        if n >= REPETICOES_ALERTA and (ultimo is None or ultimo < desde):
            motivo = f"O mesmo erro {n} vezes em 24 horas no mesmo escritório"
        if acomp.situacao == "resolvido":
            acomp.situacao = "novo"  # voltou a aparecer
    if motivo:
        acomp.alertado_em = agora()
        esc = db.get(Escritorio, escritorio_id)
        destinos = [u.email for u in db.scalars(select(Usuario).where(Usuario.admin_sistema.is_(True),
                                                                     Usuario.ativo.is_(True)))]
        _enviar_alerta(destinos, codigo, motivo, esc.nome if esc else str(escritorio_id))
    db.commit()


def _enviar_alerta(destinos: list[str], codigo: str, motivo: str, escritorio: str) -> None:
    from app.core import email
    from app.core.config import config
    if not destinos or not email.configurado():
        return
    base = (config().app_url or "").rstrip("/")
    texto = (f"{motivo}: {codigo}.\nEscritório: {escritorio}.\n\n"
             f"Veja na administração, em Erros de emissão{': ' + base + '/admin/erros' if base else ''}.\n")

    def enviar():
        try:
            email.enviar(destinos, f"Contask NF: erro de emissão {codigo}", texto)
        except Exception:  # noqa: BLE001
            log.warning("Não foi possível enviar o alerta do erro %s.", codigo)

    threading.Thread(target=enviar, daemon=True).start()
