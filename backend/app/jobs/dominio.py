"""Fila de envio: uma nota por vez, um token por passagem, no mesmo processo da busca."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core import cripto
from app.core.config import config
from app.dominio.cliente import (
    AGUARDANDO, DominioErro, consultar_lote, enviar_xml, situacao_consulta,
)
from app.dominio.token import cliente_de_teste, obter
from app.models import DominioEmpresa, DominioEnvio, Nota, agora

log = logging.getLogger("contask.dominio")


def _proximo(db: Session) -> DominioEnvio | None:
    ordem = case((DominioEnvio.status == "pendente", 0), else_=1)
    return db.scalar(
        select(DominioEnvio)
        .where(DominioEnvio.status.in_(("pendente", "enviado")))
        .order_by(ordem, DominioEnvio.atualizado_em, DominioEnvio.id)
        .limit(1)
    )


def _xml(nota: Nota) -> bytes | None:
    if not nota.xml_path:
        return None
    caminho = Path(config().dados_dir) / nota.xml_path
    if not caminho.is_file():
        return None
    return caminho.read_bytes()


def _marcar(envio: DominioEnvio, status: str, mensagem: str | None) -> None:
    envio.status = status
    envio.mensagem = (mensagem or "")[:500] or None
    envio.atualizado_em = agora()


def passagem(db: Session) -> bool:
    """Processa um item. False quando não há fila ou o token do dia não veio.

    Falha de token não muda a nota. O pedido de token acontece uma vez aqui;
    o cache impede um pedido novo à Thomson Reuters enquanto o token vale.
    """
    envio = _proximo(db)
    if envio is None:
        return False
    try:
        token = obter()
    except DominioErro:
        log.warning("token do Domínio indisponível")
        return False

    lig = db.get(DominioEmpresa, envio.empresa_id)
    if lig is None or lig.ativada_em is None or not lig.integration_key_cifrada:
        _marcar(envio, "erro", "A empresa não está ligada ao Domínio.")
        return True
    try:
        chave = cripto.decifrar_texto(lig.integration_key_cifrada)
    except cripto.ErroCripto:
        _marcar(envio, "erro", "Não foi possível ler a chave de integração desta empresa.")
        return True

    try:
        if envio.status == "pendente":
            nota = db.get(Nota, envio.nota_id)
            xml = _xml(nota) if nota is not None else None
            if nota is None or xml is None:
                _marcar(envio, "erro", "O XML da nota não está neste computador.")
                envio.tentativas += 1
                return True
            lote, mensagem = enviar_xml(token, chave, xml, lig.boxe, f"{nota.chave}.xml", cliente_de_teste())
            envio.batch_id = lote
            envio.tentativas += 1
            _marcar(envio, "enviado", mensagem or AGUARDANDO)
        else:
            if not envio.batch_id:
                _marcar(envio, "erro", "O envio não tem identificador para consultar.")
                return True
            armazenado, mensagem = consultar_lote(token, chave, envio.batch_id, cliente_de_teste())
            situacao = situacao_consulta(armazenado, mensagem)
            if situacao == "armazenado":
                nota = db.get(Nota, envio.nota_id)
                envio.status_nota = nota.status if nota is not None else envio.status_nota
                _marcar(envio, "armazenado", mensagem)
            elif situacao == "aguardando":
                _marcar(envio, "enviado", mensagem)
            else:
                _marcar(envio, "erro", mensagem or "A Domínio recusou o XML.")
    except DominioErro as e:
        envio.tentativas += 1
        _marcar(envio, "erro", str(e))
    return True


class Enviador:
    """Uma nota por vez, em segundo plano. Copia o ciclo de vida do exportador."""

    def __init__(self, sessao_factory):
        self._sf = sessao_factory
        self._parar = threading.Event()
        self._acordar = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._laco, name="dominio-envio", daemon=True)
        self._thread.start()

    def parar(self, esperar: float = 5.0) -> None:
        self._parar.set()
        self._acordar.set()
        if self._thread is not None:
            self._thread.join(timeout=esperar)

    def acordar(self) -> None:
        self._acordar.set()

    def _laco(self) -> None:
        while not self._parar.is_set():
            fez = False
            try:
                with self._sf() as db:
                    fez = passagem(db)
                    if fez:
                        db.commit()
                    else:
                        db.rollback()
            except Exception:  # noqa: BLE001
                log.exception("Falha na fila do Domínio")
            self._acordar.wait(config().pausa_paginas if fez else 2.0)
            self._acordar.clear()
