"""Relê o XML das notas gravadas antes das colunas de retenção e preenche os valores retidos.

Roda em segundo plano ao subir o servidor, em lotes, e só mexe em notas com retenção nula.
Nota sem XML legível fica nula (a tabela mostra "—") e não é tentada de novo nesta execução.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from sqlalchemy import select

from app.core.config import config
from app.fiscal.parser import XmlInvalido, parse_nfse
from app.models import Nota

log = logging.getLogger("contask.retencoes")
LOTE = 300


def preencher(nova_sessao, base: Path | None = None) -> int:
    base = base or config().dados_dir
    ultimo, feitas = 0, 0
    while True:
        with nova_sessao() as db:
            notas = db.scalars(select(Nota).where(Nota.ret_iss.is_(None), Nota.xml_path.is_not(None), Nota.id > ultimo)
                               .order_by(Nota.id).limit(LOTE)).all()
            if not notas:
                return feitas
            for n in notas:
                ultimo = n.id
                try:
                    d = parse_nfse((base / n.xml_path).read_bytes())
                except (OSError, XmlInvalido):
                    continue
                for k, v in (d.retencoes or {}).items():
                    setattr(n, k, v)
                feitas += 1
            db.commit()


def iniciar(nova_sessao) -> threading.Thread:
    def rodar():
        try:
            n = preencher(nova_sessao)
            if n:
                log.info("Retenções preenchidas em %s notas antigas.", n)
        except Exception:  # noqa: BLE001 - nunca derruba o servidor
            log.exception("Falha ao preencher retenções das notas antigas.")

    t = threading.Thread(target=rodar, name="retencoes-antigas", daemon=True)
    t.start()
    return t
