"""Proteção da API.

- Host: só 127.0.0.1/localhost ou o domínio configurado (bloqueia DNS rebinding).
- Origin: quando presente, só a própria aplicação (bloqueia sites abertos no mesmo navegador).
- Sec-Fetch-Site cross-site em requisições que mudam estado também é recusado.
- Toda rota /api exige sessão válida, exceto as públicas; quem precisa trocar a senha só acessa
  as rotas de login até trocar.
- GET /api/dominio/token não entra nas rotas públicas: exige a chave interna do produto
  (CONTASK_DOMINIO_TOKEN_CHAVE) e segue sem sessão de escritório.
"""
import secrets

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import config

METODOS_ESCRITA = {"POST", "PUT", "PATCH", "DELETE"}
ROTAS_PUBLICAS = {
    "/api/auth/eu", "/api/auth/entrar", "/api/auth/sair", "/api/auth/cadastrar", "/api/ping", "/api/saude",
}
ROTAS_TROCA_SENHA = ROTAS_PUBLICAS | {"/api/auth/senha"}
ROTA_TOKEN_DOMINIO = "/api/dominio/token"


def _chave_interna_ok(request: Request) -> bool:
    cfg = config()
    esperado = ""
    if cfg.dominio_token_chave is not None:
        esperado = cfg.dominio_token_chave.get_secret_value().strip()
    if not esperado:
        return False
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("bearer "):
        return False
    recebido = header[7:].strip().encode()
    guardado = esperado.encode()
    if len(recebido) != len(guardado):
        return False
    return secrets.compare_digest(recebido, guardado)


def _usuario(token: str | None):
    from app.core import autenticacao
    from app.core.db import nova_sessao

    with nova_sessao() as db:
        u = autenticacao.usuario_da_sessao(db, token)
        if u is not None:
            db.expunge(u)
        return u


class ProtecaoLocalMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cfg = config()
        host = (request.headers.get("host") or "").lower()
        if host not in cfg.hosts_permitidos:
            return JSONResponse({"detail": "Host não permitido."}, status_code=400)

        origin = request.headers.get("origin")
        if origin is not None and origin.lower() not in cfg.origens_permitidas:
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)

        if request.method in METODOS_ESCRITA and request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)

        caminho = request.url.path
        if caminho == ROTA_TOKEN_DOMINIO:
            if not _chave_interna_ok(request):
                return JSONResponse({"detail": "Não autorizado."}, status_code=401)
        elif caminho.startswith("/api/") and caminho not in ROTAS_PUBLICAS:
            from app.core.autenticacao import COOKIE

            u = await run_in_threadpool(_usuario, request.cookies.get(COOKIE))
            if u is None:
                return JSONResponse({"detail": "Entre com seu e-mail e senha."}, status_code=401)
            if u.trocar_senha and caminho not in ROTAS_TROCA_SENHA:
                return JSONResponse({"detail": "Troque a senha para continuar."}, status_code=403)
            request.state.usuario = u

        resposta = await call_next(request)
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        resposta.headers.setdefault("X-Frame-Options", "DENY")
        resposta.headers.setdefault("Referrer-Policy", "no-referrer")
        if cfg.cookie_secure:
            resposta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if caminho.startswith("/api/"):
            resposta.headers.setdefault("Cache-Control", "no-store")
        return resposta
