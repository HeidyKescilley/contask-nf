"""Um access token do produto para todos os escritórios.

O processo que tem client_id e client_secret pede o token à Thomson Reuters, no máximo
uma vez por validade (renova quando faltam 5 minutos). Os outros processos buscam
esse token em dominio_token_url. Esse GET não conta no limite de 40 da Domínio.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

import httpx

from app.core.config import config
from app.dominio.cliente import DominioErro, IntegracaoDesligada, pedir_token

log = logging.getLogger("contask.dominio")

_lock = threading.Lock()
_cache: tuple[str, datetime] | None = None
_cliente_teste: httpx.Client | None = None
_FOLGA = timedelta(minutes=5)


def definir_cliente_para_testes(cliente: httpx.Client | None) -> None:
    global _cliente_teste
    _cliente_teste = cliente
    limpar()


def cliente_de_teste() -> httpx.Client | None:
    return _cliente_teste


def limpar() -> None:
    global _cache
    with _lock:
        _cache = None


def _valor(segredo) -> str:
    if segredo is None:
        return ""
    return segredo.get_secret_value().strip()


def _emissor() -> tuple[str, str]:
    cfg = config()
    return cfg.dominio_client_id.strip(), _valor(cfg.dominio_client_secret)


def emissor_configurado() -> bool:
    ident, segredo = _emissor()
    return bool(ident and segredo)


def _renovar() -> tuple[str, int]:
    ident, segredo = _emissor()
    if ident and segredo:
        return pedir_token(ident, segredo, _cliente_teste)
    cfg = config()
    url = cfg.dominio_token_url.strip()
    chave = _valor(cfg.dominio_token_chave)
    if url and chave:
        return _buscar(url, chave)
    raise IntegracaoDesligada("A integração com o Domínio não está configurada.")


def _buscar(url: str, chave: str) -> tuple[str, int]:
    proprio = _cliente_teste is None
    c = _cliente_teste or httpx.Client(timeout=30.0, headers={"Accept": "application/json", "User-Agent": "ContaskNF/0.1"})
    try:
        r = c.get(url, headers={"Authorization": f"Bearer {chave}", "Accept": "application/json"})
    except httpx.HTTPError:
        raise DominioErro("token do Domínio indisponível") from None
    finally:
        if proprio:
            c.close()
    if r.status_code != 200:
        raise DominioErro("token do Domínio indisponível")
    try:
        d = r.json()
    except ValueError:
        d = {}
    token = d.get("access_token") if isinstance(d, dict) else None
    if not isinstance(token, str) or not token:
        raise DominioErro("token do Domínio indisponível")
    expira = d.get("expires_in") if isinstance(d, dict) else None
    return token, int(expira) if isinstance(expira, int) and expira > 0 else 86400


def obter_detalhe() -> tuple[str, int]:
    """Devolve (access_token, segundos restantes). Uma renovação por validade, sob lock."""
    global _cache
    with _lock:
        agora = datetime.now(timezone.utc)
        if _cache is not None and _cache[1] - agora > _FOLGA:
            return _cache[0], max(0, int((_cache[1] - agora).total_seconds()))
        try:
            token, expira = _renovar()
        except IntegracaoDesligada:
            raise
        except DominioErro:
            log.warning("token do Domínio indisponível")
            raise DominioErro("token do Domínio indisponível") from None
        _cache = (token, agora + timedelta(seconds=expira))
        return token, expira


def obter() -> str:
    token, _expira = obter_detalhe()
    return token
