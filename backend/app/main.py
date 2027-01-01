"""Contask NF: API local em 127.0.0.1 que também serve o frontend compilado."""
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import (
    acessos, admin, admin_atendimento, admin_cobrancas, admin_whatsapp, assinatura, consulta, termos, admin_assistente, admin_erros, admin_resultados, assistente, auth, buscas, dashboard, desenvolvedor, emissor, links, reforma,
    calculadora, emissor_mercadoria, emissor_notas, empresas, entradas, exportacoes, fechamento, icms_entradas, importacao, importacao_certificados, importacao_xml, issnet, leads, mcp, saidas_nfe,
    monitoramento, notas, precificacao, publica, publica_nfe, sistema, uso,
)
from app.core import cripto
from app.core.config import config
from app.core.migracao import migrar
from app.core.seguranca import ProtecaoLocalMiddleware

log = logging.getLogger("contask")


class _SemTokenNoLog(logging.Filter):
    """Tira token, chave e senha dos endereços no log de acesso (webhook do WhatsApp, agenda .ics, Asaas)."""
    _padrao = re.compile(r"((?:token|chave|key|senha|apikey)=)[^&\s\"]+", re.I)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self._padrao.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(_SemTokenNoLog())


def _campo(loc: tuple) -> str:
    """Caminho do campo sem o "body" (ex.: tomador.documento), para o desenvolvedor achar o erro."""
    partes = [str(p) for p in loc if p not in ("body", "query", "path", "header")]
    return ".".join(partes) or str(loc[-1])


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cfg = config()
    if cfg.host not in ("127.0.0.1", "localhost") and not cfg.lista_hosts:
        raise RuntimeError("Fora de 127.0.0.1 é obrigatório definir CONTASK_HOSTS.")
    migrar()
    if not cripto.chave_disponivel():
        raise RuntimeError(
            "Defina CONTASK_CHAVE_MESTRA (chave Fernet em base64) no ambiente ou no .env. Sem ela a API não sobe."
        )
    cfg = config()
    from app.core.db import nova_sessao as _sessao
    from app.emissor.prestados import espelhar_pendentes
    with _sessao() as db:  # notas emitidas antes de entrarem nos prestados na hora
        espelhar_pendentes(db)
    g = None
    if cfg.fila_ativa:
        from app.adn.cliente import ClienteADN
        from app.core.db import nova_sessao
        from app.jobs import definir_gerenciador
        from app.jobs.fila import Gerenciador

        g = Gerenciador(nova_sessao, lambda pfx, senha: ClienteADN(pfx=pfx, senha=senha, base_url=cfg.adn_url),
                        max_total=cfg.max_buscas, pausa=cfg.pausa_paginas, intervalo_h=cfg.intervalo_busca_h,
                        buscar_ao_abrir=cfg.buscar_ao_abrir)
        definir_gerenciador(g)
        g.iniciar()
    exp = None
    if cfg.fila_ativa:
        from app.core.db import nova_sessao
        from app.jobs import definir_exportador
        from app.jobs.exportador import Exportador

        exp = Exportador(nova_sessao)
        definir_exportador(exp)
        exp.retomar_pendentes()
    rec = None
    if cfg.fila_ativa:
        from app.core.db import nova_sessao
        from app.emissor.recorrencia import Agendador

        rec = Agendador(nova_sessao)
        rec.iniciar()
    if cfg.fila_ativa:
        from app.core.db import nova_sessao
        from app.fiscal import retencoes_antigas

        retencoes_antigas.iniciar(nova_sessao)
    ent = None
    if cfg.fila_ativa:
        from app.core.db import nova_sessao
        from app.jobs import entradas as captura_entradas

        ent = captura_entradas.Agendador(nova_sessao, captura_entradas.fabrica_padrao(cfg.entradas_ambiente),
                                 intervalo_min=cfg.entradas_intervalo_min)
        ent.iniciar()
    iss = None
    if cfg.fila_ativa and cfg.issnet_busca:
        from app.core.db import nova_sessao
        from app.jobs import issnet as busca_issnet

        iss = busca_issnet.Agendador(nova_sessao, pausa=cfg.issnet_pausa)
        iss.iniciar()
    mon = None
    if cfg.fila_ativa and cfg.status_nfse:
        from app.core.status_nfse import Monitor

        mon = Monitor()
        mon.iniciar()
    ale = None
    if cfg.fila_ativa:
        from app.core.db import nova_sessao
        from app.jobs import alertas

        ale = alertas.Agendador(nova_sessao)
        ale.iniciar()
    chk = None
    if cfg.fila_ativa:
        from app.core.db import nova_sessao
        from app.reforma import lote

        chk = lote.Trabalhadores(nova_sessao)
        chk.iniciar()
    atd = None
    if cfg.fila_ativa:
        from app.atendimento.trabalhador import Trabalhador
        from app.core.db import nova_sessao

        atd = Trabalhador(nova_sessao)
        atd.iniciar()
    sal = None
    if cfg.fila_ativa:
        from app.core.db import nova_sessao
        from app.custos_ia import VigiaSaldo

        sal = VigiaSaldo(nova_sessao)
        sal.iniciar()
    try:
        yield
    finally:
        if sal is not None:
            sal.parar()
        if atd is not None:
            atd.parar()
        if chk is not None:
            chk.parar()
        if ale is not None:
            ale.parar()
        if ent is not None:
            ent.parar()
        if iss is not None:
            iss.parar()
        if mon is not None:
            mon.parar()
        if rec is not None:
            rec.parar()
        if exp is not None:
            exp.parar()
            from app.jobs import definir_exportador
            definir_exportador(None)
        if g is not None:
            g.parar()
            from app.jobs import definir_gerenciador
            definir_gerenciador(None)


def criar_app() -> FastAPI:
    app = FastAPI(title="Contask NF", lifespan=lifespan, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.add_middleware(ProtecaoLocalMiddleware)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(leads.publico)
    app.include_router(leads.painel)
    app.include_router(acessos.publico)
    app.include_router(acessos.painel)
    app.include_router(links.publico)
    app.include_router(links.painel)
    app.include_router(reforma.router)
    app.include_router(reforma.publico)
    app.include_router(monitoramento.router)
    app.include_router(uso.router)
    app.include_router(sistema.router)
    app.include_router(empresas.router)
    app.include_router(entradas.router)
    app.include_router(saidas_nfe.router)
    app.include_router(icms_entradas.router)
    app.include_router(precificacao.router)
    app.include_router(calculadora.publico)
    app.include_router(buscas.router)
    app.include_router(issnet.router)
    app.include_router(importacao_xml.router)
    app.include_router(notas.router)
    app.include_router(dashboard.router)
    app.include_router(fechamento.router)
    app.include_router(exportacoes.router)
    app.include_router(importacao.router)
    app.include_router(importacao_certificados.router)
    app.include_router(emissor.router)
    app.include_router(emissor_notas.router)
    app.include_router(desenvolvedor.router)
    app.include_router(publica.router)
    app.include_router(publica_nfe.router)
    app.include_router(emissor_mercadoria.router)
    app.include_router(admin_erros.router)
    app.include_router(admin_resultados.router)
    app.include_router(admin_assistente.router)
    app.include_router(assistente.router)
    app.include_router(assistente.perfil)
    app.include_router(mcp.router)
    app.include_router(consulta.router)
    app.include_router(termos.router)
    app.include_router(termos.admin)
    app.include_router(assinatura.router)
    app.include_router(assinatura.publico)
    app.include_router(admin_cobrancas.router)
    app.include_router(admin_whatsapp.router)
    app.include_router(admin_atendimento.router)
    app.include_router(admin_atendimento.publico)

    @app.exception_handler(RequestValidationError)
    async def validacao(req: Request, exc: RequestValidationError):
        # Mensagem em pt-BR e sem ecoar valores enviados (podem conter senha)
        campos = sorted({_campo(e.get("loc") or ()) for e in exc.errors() if e.get("loc")})
        detalhe = f"Dados inválidos ou ausentes: {', '.join(campos)}."
        req.state.api_erro = detalhe
        return JSONResponse({"detail": detalhe}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def erro_http(req: Request, exc: StarletteHTTPException):
        req.state.api_erro = exc.detail  # vai para o registro de chamadas da API pública
        return await http_exception_handler(req, exc)

    @app.api_route("/api/{_resto:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def api_inexistente(_resto: str):
        raise HTTPException(404, "Rota da API não encontrada.")

    dist = config().frontend_dist
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{caminho:path}", include_in_schema=False)
    def spa(caminho: str):
        alvo = (dist / caminho).resolve()
        if caminho and alvo.is_file() and dist.resolve() in alvo.parents:
            return FileResponse(alvo)
        index = dist / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return HTMLResponse("<h1>Contask NF</h1><p>Frontend não compilado. Rode <code>npm run build</code> em "
                            "<code>frontend/</code> ou use o <code>iniciar.bat</code>.</p>", status_code=503)

    return app


app = criar_app()
