"""Thread do atendimento: responde as conversas (a cada poucos segundos), esvazia a fila de envio, confere na Evolution as mensagens que o aviso não trouxe e roda as rotinas
(retomadas, prospecção, comunicados agendados, a memória das conversas e o relatório semanal do gestor)."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Callable

from sqlalchemy.orm import Session

from app.atendimento import configuracao, envio, gestor, luiza, memoria, recebimento
from app.core import escritorios as regras
from app.models import agora

log = logging.getLogger("contask.atendimento")

PASSO_S = 3
ROTINAS_S = 600
RECUPERAR_S = 300  # conferência com a Evolution: mensagens que o aviso não trouxe
GESTOR_DIAS = 7


class Trabalhador:
    def __init__(self, fabrica_sessao: Callable[[], Session]):
        self._sf = fabrica_sessao
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self._rotinas_em = 0.0
        self._recuperar_em = 0.0

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._laco, name="atendimento", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _laco(self) -> None:
        if self._parar.wait(20):
            return
        while not self._parar.is_set():
            self.passo()
            self._parar.wait(PASSO_S)

    def passo(self) -> None:
        try:
            with self._sf() as db:
                for cid in recebimento.contatos_para_responder(db)[:5]:
                    try:
                        luiza.responder(db, cid)
                    except Exception:  # noqa: BLE001 - uma conversa com problema não para as outras
                        log.exception("Falha ao responder o contato %s", cid)
                        db.rollback()
                envio.processar_fila(db)
        except Exception:  # noqa: BLE001
            log.exception("Falha no passo do atendimento")
        if time.monotonic() - self._recuperar_em >= RECUPERAR_S:
            self._recuperar_em = time.monotonic()
            try:
                with self._sf() as db:
                    recebimento.recuperar_perdidas(db)
            except Exception:  # noqa: BLE001
                log.exception("Falha ao recuperar mensagens do WhatsApp")
        if time.monotonic() - self._rotinas_em >= ROTINAS_S:
            self._rotinas_em = time.monotonic()
            self.rotinas()

    def rotinas(self) -> None:
        for tarefa in (gestor.followups_por_regra, gestor.followups_vencidos, gestor.comunicados_agendados,
                       gestor.prospectar, memoria.rotina, _gestor_semanal):
            try:
                with self._sf() as db:
                    tarefa(db)
            except Exception:  # noqa: BLE001
                log.exception("Falha em %s", tarefa.__name__)


def _gestor_semanal(db: Session) -> None:
    cfg = configuracao.obter(db)
    if not configuracao.ia_pronta(db, cfg):
        return
    ultimo = luiza._utc(cfg.ultimo_gestor_em)
    hora = datetime.now(regras.BRASILIA).hour
    if (ultimo is None or agora() - ultimo >= timedelta(days=GESTOR_DIAS)) and 7 <= hora < 19:
        gestor.rodar_gestor(db)
