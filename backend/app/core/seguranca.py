"""Proteção da API.

- Host: só 127.0.0.1/localhost ou o domínio configurado (bloqueia DNS rebinding).
- Origin: quando presente, só a própria aplicação (bloqueia sites abertos no mesmo navegador). O site de
  vendas (CONTASK_SITE_URL) só alcança as rotas do formulário de teste grátis (ROTAS_SITE).
- Sec-Fetch-Site cross-site em requisições que mudam estado também é recusado.
- Toda rota /api exige sessão válida, exceto as públicas; quem precisa trocar a senha só acessa
  as rotas de login até trocar; quem não aceitou a versão vigente dos termos só acessa o login e o
  aceite (428, core/termos.py).
"""
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import config

METODOS_ESCRITA = {"POST", "PUT", "PATCH", "DELETE"}
ROTAS_PUBLICAS = {
    "/api/auth/eu", "/api/auth/entrar", "/api/auth/sair", "/api/auth/cadastrar", "/api/ping", "/api/saude",
    "/api/status-nfse", "/api/termos/vigente",
    "/api/publico/teste", "/api/publico/teste/qualificacao", "/api/publico/black-friday", "/api/publico/visita", "/api/publico/evento",
    "/api/publico/reforma",  # a página de venda da reforma pergunta se o teste já abriu
    "/api/publico/precificacao",  # calculadora de preços do site: o resultado vai por e-mail e WhatsApp (limite por IP)
    "/api/publico/produtos",  # consulta de produtos da página /reforma-tributaria do site (limite por IP)
    "/api/publico/asaas",  # webhook do Asaas: autenticado pelo token do cabeçalho asaas-access-token
    "/api/publico/whatsapp",  # mensagens do WhatsApp (Evolution): autenticado pelo token da URL
    "/api/publico/atendimento/agenda.ics",  # agenda do atendimento (Google Agenda, Outlook): token da URL
}
ROTAS_SITE = {"/api/publico/teste", "/api/publico/teste/qualificacao", "/api/publico/black-friday", "/api/publico/visita", "/api/publico/evento",
              "/api/publico/produtos", "/api/publico/reforma", "/api/publico/precificacao"}
ROTAS_TROCA_SENHA = ROTAS_PUBLICAS | {"/api/auth/senha"}
# Administração: área separada, com login e cookie próprios (core/autenticacao.COOKIE_ADMIN)
PREFIXO_ADMIN = "/api/admin/"
ROTAS_PUBLICAS_ADMIN = {"/api/admin/auth/eu", "/api/admin/auth/entrar", "/api/admin/auth/sair"}
ROTAS_TROCA_SENHA_ADMIN = ROTAS_PUBLICAS_ADMIN | {"/api/admin/auth/senha"}


PREFIXO_API_PUBLICA = "/api/v1/"
ROTAS_COM_PAGAMENTO_PENDENTE = ("/api/auth/", "/api/assinatura", "/api/termos/")


# Conta só da reforma tributária (Escritorio.produto): o resto do sistema não abre nem pela API
ROTAS_PRODUTO_REFORMA = ("/api/auth/", "/api/assinatura", "/api/termos/", "/api/reforma/", "/api/uso")


def _so_reforma(u) -> bool:
    from app.core.db import nova_sessao
    from app.models import Escritorio

    with nova_sessao() as db:
        esc = db.get(Escritorio, u.escritorio_id)
        return esc is not None and esc.produto == "reforma"


def _pagamento_pendente(u) -> str | None:
    from app.core.db import nova_sessao
    from app.core.escritorios import pagamento_pendente
    from app.models import Escritorio

    with nova_sessao() as db:
        return pagamento_pendente(db.get(Escritorio, u.escritorio_id))


def _registrar_chamada(request: Request, status: int, duracao_ms: int) -> None:
    """Registro da chamada à API pública: método, rota, resultado e tempo (sem corpo nem dados do tomador)."""
    from app.core.db import nova_sessao
    from app.models import ApiRequisicao
    erro = getattr(request.state, "api_erro", None) if status >= 400 else None
    with nova_sessao() as db:
        db.add(ApiRequisicao(escritorio_id=request.state.chave_escritorio_id, chave_id=request.state.chave_api_id,
                             metodo=request.method, caminho=request.url.path[:200], status=status,
                             duracao_ms=duracao_ms, nota_id=getattr(request.state, "api_nota_id", None),
                             erro=(str(erro)[:300] if erro else None)))
        db.commit()


def _usuario(token: str | None, area: str = "cliente"):
    from app.core import autenticacao
    from app.core.db import nova_sessao

    with nova_sessao() as db:
        u = autenticacao.usuario_da_sessao(db, token, area)
        if u is not None:
            db.expunge(u)
        return u


def _termos_pendentes(u) -> bool:
    from app.core import termos
    from app.core.db import nova_sessao

    with nova_sessao() as db:
        return termos.pendente(db, u)


class ProtecaoLocalMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cfg = config()
        host = (request.headers.get("host") or "").lower()
        if host not in cfg.hosts_permitidos:
            return JSONResponse({"detail": "Host não permitido."}, status_code=400)

        origin = request.headers.get("origin")
        do_site = (origin is not None and cfg.origem_site is not None and origin.lower() == cfg.origem_site
                   and request.url.path in ROTAS_SITE)
        if origin is not None and origin.lower() not in cfg.origens_permitidas and not do_site:
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)

        if request.method in METODOS_ESCRITA and request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)

        caminho = request.url.path
        if caminho.startswith(PREFIXO_API_PUBLICA):
            # API pública: autenticada pela chave de API na própria rota (app/api/publica.py), sem sessão
            import time
            inicio = time.monotonic()
            resposta = await call_next(request)
            if getattr(request.state, "chave_api_id", None):
                await run_in_threadpool(_registrar_chamada, request, resposta.status_code,
                                        int((time.monotonic() - inicio) * 1000))
            resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
            resposta.headers.setdefault("Cache-Control", "no-store")
            if cfg.cookie_secure:
                resposta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
            return resposta
        if caminho.startswith(PREFIXO_ADMIN):
            if caminho not in ROTAS_PUBLICAS_ADMIN:
                from app.core.autenticacao import COOKIE_ADMIN

                u = await run_in_threadpool(_usuario, request.cookies.get(COOKIE_ADMIN), "admin")
                if u is None:
                    return JSONResponse({"detail": "Entre na administração com seu e-mail e senha."}, status_code=401)
                if u.trocar_senha and caminho not in ROTAS_TROCA_SENHA_ADMIN:
                    return JSONResponse({"detail": "Troque a senha para continuar."}, status_code=403)
                request.state.usuario = u
                request.state.area = "admin"
        elif caminho.startswith("/api/") and caminho not in ROTAS_PUBLICAS:
            from app.core.autenticacao import COOKIE

            u = await run_in_threadpool(_usuario, request.cookies.get(COOKIE))
            if u is None:
                return JSONResponse({"detail": "Entre com seu e-mail e senha."}, status_code=401)
            if u.trocar_senha and caminho not in ROTAS_TROCA_SENHA:
                return JSONResponse({"detail": "Troque a senha para continuar."}, status_code=403)
            # Termos novos: até aceitar, só login, senha e a própria tela de aceite
            if (not caminho.startswith("/api/auth/") and caminho != "/api/termos/aceitar"
                    and await run_in_threadpool(_termos_pendentes, u)):
                return JSONResponse({"detail": "Aceite os Termos de Uso para continuar.", "codigo": "termos_pendentes"},
                                    status_code=428)
            # Teste vencido ou mensalidade em aberto: só a tela de pagamento (e login, senha e termos)
            if not caminho.startswith(ROTAS_COM_PAGAMENTO_PENDENTE):
                motivo = await run_in_threadpool(_pagamento_pendente, u)
                if motivo:
                    return JSONResponse({"detail": motivo, "codigo": "pagamento_pendente"}, status_code=402)
            if not caminho.startswith(ROTAS_PRODUTO_REFORMA) and await run_in_threadpool(_so_reforma, u):
                return JSONResponse({"detail": "Sua conta é só da Reforma tributária. Para usar o Contask NF completo, "
                                               "fale com o suporte.", "codigo": "so_reforma"}, status_code=403)
            request.state.usuario = u

        resposta = await call_next(request)
        u = getattr(request.state, "usuario", None)
        if u is not None and resposta.status_code < 400 and getattr(request.state, "area", "cliente") == "cliente":
            from app.api.uso import acao_da_rota, gravar_acao
            acao = acao_da_rota(request.method, caminho, request.headers.get("x-contask-origem"))
            if acao:
                await run_in_threadpool(gravar_acao, u, acao)
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        # Telas: SAMEORIGIN (o mapa de calor do Monitoramento abre a própria tela num iframe); API: DENY
        resposta.headers.setdefault("X-Frame-Options", "DENY" if caminho.startswith("/api/") else "SAMEORIGIN")
        resposta.headers.setdefault("Referrer-Policy", "no-referrer")
        if not caminho.startswith("/api/") and resposta.headers.get("content-type", "").startswith("text/html"):
            from app.core import csp
            resposta.headers.setdefault("Content-Security-Policy", csp.para(cfg.frontend_dist))
        if cfg.cookie_secure:
            resposta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if caminho.startswith("/api/"):
            resposta.headers.setdefault("Cache-Control", "no-store")
        return resposta
