"""Chaves da API pública (área do desenvolvedor).

- Formato: cnf_prod_<40 caracteres> (produção) ou cnf_test_<40 caracteres> (homologação).
- Só o SHA-256 da chave fica gravado; a chave inteira aparece uma vez, quando é criada.
- Vai no cabeçalho Authorization: Bearer <chave> (ou X-API-Key: <chave>). Nunca em URL.
- Limite de chamadas por chave (janela de 1 minuto), guardado em memória.
"""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ChaveApi, agora

PREFIXOS = {"producao": "cnf_prod_", "homologacao": "cnf_test_"}
LIMITE_POR_MINUTO = 120
MAX_CHAVES_ATIVAS = 20


def hash_chave(chave: str) -> str:
    return hashlib.sha256(chave.encode()).hexdigest()


def gerar(ambiente: str) -> tuple[str, str, str]:
    """Devolve (chave, prefixo para exibir, hash)."""
    chave = PREFIXOS[ambiente] + secrets.token_urlsafe(30)[:40]
    return chave, chave[:13], hash_chave(chave)


def da_requisicao(authorization: str | None, x_api_key: str | None) -> str | None:
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    if authorization:
        tipo, _, valor = authorization.strip().partition(" ")
        if tipo.lower() == "bearer" and valor.strip():
            return valor.strip()
    return None


def localizar(db: Session, chave: str) -> ChaveApi | None:
    if not chave.startswith(tuple(PREFIXOS.values())) or len(chave) > 80:
        return None
    c = db.scalar(select(ChaveApi).where(ChaveApi.hash == hash_chave(chave)))
    if c is None or c.revogada_em is not None:
        return None
    return c


def marcar_uso(db: Session, c: ChaveApi) -> None:
    """Grava o último uso no máximo uma vez por minuto (evita escrita a cada chamada)."""
    from datetime import timedelta, timezone
    ultimo = c.ultimo_uso_em
    if ultimo is not None and ultimo.tzinfo is None:
        ultimo = ultimo.replace(tzinfo=timezone.utc)
    if ultimo is None or agora() - ultimo > timedelta(minutes=1):
        c.ultimo_uso_em = agora()
        db.commit()


_janelas: dict[int, deque] = defaultdict(deque)
_trava = threading.Lock()


def dentro_do_limite(chave_id: int, limite: int = LIMITE_POR_MINUTO) -> tuple[bool, int]:
    """(permitido, segundos até liberar)."""
    agora_s = time.monotonic()
    with _trava:
        j = _janelas[chave_id]
        while j and agora_s - j[0] >= 60:
            j.popleft()
        if len(j) >= limite:
            return False, max(int(60 - (agora_s - j[0])) + 1, 1)
        j.append(agora_s)
        return True, 0


def zerar_limites() -> None:
    """Para os testes."""
    with _trava:
        _janelas.clear()
