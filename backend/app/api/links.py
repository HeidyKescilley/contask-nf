"""Links rastreados: link curto de divulgação com parâmetros padronizados e contagem de cliques.

- GET /l/{codigo} é público (fora de /api, sem login): registra o clique e redireciona para o destino com
  utm_source, utm_medium, utm_campaign e utm_content=<codigo>. No domínio do site, a borda (Caddy) manda
  /l/* para o sistema. Link desativado ou inexistente vai para a página inicial, sem contar.
- Sem cookie e sem IP guardado: o visitante é o mesmo HMAC diário de IP + navegador das visitas do site.
- Administração > Links rastreados (/api/admin/links): cria, edita, desativa e mostra cliques, pessoas,
  visitas ao site, pedidos de teste, contas criadas e assinantes de cada link (pelo utm_content).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from datetime import timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.acessos import ROBOS, _visitante
from app.api.admin import exigir_admin
from app.api.auth import ip_cliente
from app.core import autenticacao as auth
from app.core import escritorios as regras
from app.core.config import config
from app.core.db import sessao
from app.models import Escritorio, Lead, LinkClique, LinkRastreado, Usuario, Visita

publico = APIRouter(tags=["site"])
painel = APIRouter(prefix="/api/admin/links", tags=["admin"])

limitador = auth.Limitador(maximo=60, janela=60 * 60)  # cliques contados por IP por hora
CODIGO = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")

# Vocabulário padrão: assim "Instagram", "insta" e "IG" viram a mesma origem nos relatórios
ORIGENS = {
    "instagram": "Instagram", "whatsapp": "WhatsApp", "linkedin": "LinkedIn", "facebook": "Facebook",
    "youtube": "YouTube", "tiktok": "TikTok", "google": "Google", "email": "E-mail", "indicacao": "Indicação",
    "parceiro": "Parceiro", "evento": "Evento", "impresso": "Material impresso", "outro": "Outro",
}
MEIOS = {
    "bio": "Link da bio", "post": "Post", "story": "Story", "reels": "Reels/vídeo", "direct": "Mensagem direta",
    "grupo": "Grupo", "status": "Status do WhatsApp", "anuncio": "Anúncio pago", "organico": "Busca orgânica",
    "newsletter": "Newsletter", "assinatura-email": "Assinatura de e-mail", "qrcode": "QR code", "palestra": "Palestra",
    "outro": "Outro",
}
DESTINOS = {
    "/": "Página inicial (contadores)", "/emissor/": "Página para empresas", "/teste-gratis/": "Teste grátis (14 dias)", "/reforma-tributaria/": "Reforma tributária",
}


def normalizar(v: str, tam: int) -> str:
    """Minúsculas, sem acento, espaços viram hífen: o padrão de UTM que não se divide nos relatórios."""
    v = unicodedata.normalize("NFKD", v or "").encode("ascii", "ignore").decode().lower().strip()
    v = re.sub(r"[^a-z0-9]+", "-", v).strip("-")
    return v[:tam]


def _destino_valido(destino: str) -> str:
    d = (destino or "").strip()
    if d.startswith("/") and not d.startswith("//"):
        return d[:300]
    u = urlsplit(d)
    base = urlsplit(config().site_url or "https://contasknf.com.br").hostname or "contasknf.com.br"
    if u.scheme == "https" and u.hostname and (u.hostname == base or u.hostname.endswith("." + base)):
        return d[:300]
    raise HTTPException(422, "O destino precisa ser uma página do site (começando com /) ou um endereço do Contask NF.")


def url_final(link: LinkRastreado) -> str:
    base = (config().site_url or "https://contasknf.com.br").rstrip("/")
    u = urlsplit(link.destino if not link.destino.startswith("/") else base + link.destino)
    q = [(k, v) for k, vs in parse_qs(u.query).items() for v in vs if not k.startswith("utm_")]
    q += [("utm_source", link.origem), ("utm_medium", link.meio), ("utm_campaign", link.campanha), ("utm_content", link.codigo)]
    return urlunsplit((u.scheme, u.netloc, u.path or "/", urlencode(q), u.fragment))


def url_curta(codigo: str) -> str:
    return f"{(config().site_url or 'https://contasknf.com.br').rstrip('/')}/l/{codigo}"


@publico.get("/l/{codigo}", include_in_schema=False)
def redirecionar(codigo: str, request: Request, db: Session = Depends(sessao)):
    link = db.scalar(select(LinkRastreado).where(LinkRastreado.codigo == codigo.lower()[:40]))
    if link is None or not link.ativo:
        return RedirectResponse((config().site_url or "/").rstrip("/") + "/", status_code=302)
    navegador = request.headers.get("user-agent", "")
    ip = ip_cliente(request)
    if navegador and not ROBOS.search(navegador) and not limitador.bloqueado(ip):
        limitador.falhou(ip)
        ref = urlsplit(request.headers.get("referer", "")).hostname
        hoje = regras.hoje()
        db.add(LinkClique(link_id=link.id, dia=hoje, dispositivo="celular" if "Mobi" in navegador else "computador",
                          referencia=ref[:120] if ref else None, visitante=_visitante(ip, navegador, hoje)))
        db.commit()
    resp = RedirectResponse(url_final(link), status_code=302)
    resp.headers["Cache-Control"] = "no-store"  # cada clique precisa chegar aqui para ser contado
    resp.headers["X-Robots-Tag"] = "noindex"
    return resp


class DadosLink(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    destino: str = Field(max_length=300)
    origem: str = Field(min_length=2, max_length=40)
    meio: str = Field(min_length=2, max_length=40)
    campanha: str = Field(min_length=2, max_length=60)
    codigo: str = Field(default="", max_length=40)
    observacao: str = Field(default="", max_length=300)
    ativo: bool = True


def _aplicar(link: LinkRastreado, d: DadosLink) -> None:
    link.nome = d.nome.strip()
    link.destino = _destino_valido(d.destino)
    link.origem, link.meio, link.campanha = normalizar(d.origem, 40), normalizar(d.meio, 40), normalizar(d.campanha, 60)
    if not (link.origem and link.meio and link.campanha):
        raise HTTPException(422, "Preencha origem, meio e campanha.")
    link.observacao = d.observacao.strip() or None
    link.ativo = d.ativo


def _codigo_livre(db: Session, base: str) -> str:
    base = normalizar(base, 34) or "link"
    if len(base) < 2:
        base += "-link"
    codigo, n = base, 2
    while db.scalar(select(LinkRastreado.id).where(LinkRastreado.codigo == codigo)) is not None:
        codigo, n = f"{base}-{n}", n + 1
    return codigo


def _conteudo_do_lead(origem: str | None) -> str | None:
    if not origem:
        return None
    q = parse_qs(urlsplit(origem.split(" (de ")[0]).query)
    return ((q.get("utm_content") or [None])[0] or "").lower() or None


def _estatisticas(db: Session, dias: int) -> tuple[dict, dict]:
    fim = regras.hoje()
    inicio = fim - timedelta(days=dias - 1)
    cliques, pessoas = Counter(), defaultdict(set)
    por_dia: dict[int, Counter] = defaultdict(Counter)
    celular = Counter()
    for lid, dia, disp, vis in db.execute(select(LinkClique.link_id, LinkClique.dia, LinkClique.dispositivo, LinkClique.visitante)
                                          .where(LinkClique.dia >= inicio)):
        cliques[lid] += 1
        pessoas[lid].add((dia, vis))
        por_dia[lid][dia.isoformat()] += 1
        celular[lid] += disp == "celular"
    codigos = {c: i for i, c in db.execute(select(LinkRastreado.id, LinkRastreado.codigo))}
    visitas, visitantes = Counter(), defaultdict(set)
    for cont, dia, vis in db.execute(select(Visita.conteudo, Visita.dia, Visita.visitante)
                                     .where(Visita.dia >= inicio, Visita.conteudo.in_(list(codigos)))):
        visitas[codigos[cont]] += 1
        visitantes[codigos[cont]].add((dia, vis))
    leads, contas, assinantes = Counter(), Counter(), Counter()
    situacao = dict(db.execute(select(Escritorio.id, Escritorio.situacao)).all())
    for origem, criado, esc_id in db.execute(select(Lead.origem, Lead.criado_em, Lead.escritorio_id)
                                             .where(Lead.origem.like("%utm_content=%"))):
        lid = codigos.get(_conteudo_do_lead(origem) or "")
        criado = criado if criado.tzinfo else criado.replace(tzinfo=timezone.utc)
        if lid is None or criado.astimezone(regras.BRASILIA).date() < inicio:
            continue
        leads[lid] += 1
        if esc_id:
            contas[lid] += 1
            assinantes[lid] += situacao.get(esc_id) == "ativo"
    est = {lid: {"cliques": cliques[lid], "pessoas": len(pessoas[lid]), "celular": celular[lid],
                 "visitas": visitas[lid], "visitantes": len(visitantes[lid]), "leads": leads[lid],
                 "contas": contas[lid], "assinantes": assinantes[lid],
                 "por_dia": [{"dia": (inicio + timedelta(days=i)).isoformat(),
                              "cliques": por_dia[lid][(inicio + timedelta(days=i)).isoformat()]} for i in range(dias)]}
           for lid in codigos.values()}
    return est, {"inicio": inicio.isoformat(), "fim": fim.isoformat()}


def _json(link: LinkRastreado, est: dict | None, total: int) -> dict:
    return {"id": link.id, "codigo": link.codigo, "nome": link.nome, "destino": link.destino, "origem": link.origem,
            "meio": link.meio, "campanha": link.campanha, "observacao": link.observacao, "ativo": link.ativo,
            "criado_em": link.criado_em.isoformat(), "url_curta": url_curta(link.codigo), "url_final": url_final(link),
            "cliques_total": total, "estatisticas": est}


@painel.get("")
def listar(dias: int = 30, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    dias = max(1, min(dias, 365))
    est, periodo = _estatisticas(db, dias)
    totais = dict(db.execute(select(LinkClique.link_id, func.count()).group_by(LinkClique.link_id)).all())
    links = list(db.scalars(select(LinkRastreado).order_by(LinkRastreado.ativo.desc(), LinkRastreado.criado_em.desc())))
    return {"links": [_json(l, est.get(l.id), totais.get(l.id, 0)) for l in links], "periodo": periodo, "dias": dias,
            "base_curta": url_curta(""), "origens": ORIGENS, "meios": MEIOS, "destinos": DESTINOS,
            "campanhas": sorted({l.campanha for l in links})}


@painel.post("", status_code=201)
def criar(d: DadosLink, db: Session = Depends(sessao), adm: Usuario = Depends(exigir_admin)):
    link = LinkRastreado(criado_por_id=adm.id)
    _aplicar(link, d)
    pedido = normalizar(d.codigo, 40)
    if pedido:
        if not CODIGO.match(pedido):
            raise HTTPException(422, "O código precisa ter de 2 a 40 letras, números ou hífens.")
        if db.scalar(select(LinkRastreado.id).where(LinkRastreado.codigo == pedido)) is not None:
            raise HTTPException(409, f"Já existe um link com o código {pedido}.")
        link.codigo = pedido
    else:
        link.codigo = _codigo_livre(db, f"{link.origem}-{link.meio}")
    db.add(link)
    db.commit()
    return _json(link, None, 0)


@painel.put("/{link_id}")
def editar(link_id: int, d: DadosLink, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    """O código não muda: o link curto já pode estar impresso ou publicado."""
    link = db.get(LinkRastreado, link_id)
    if link is None:
        raise HTTPException(404, "Link não encontrado.")
    _aplicar(link, d)
    db.commit()
    return _json(link, None, 0)


@painel.delete("/{link_id}", status_code=204)
def apagar(link_id: int, db: Session = Depends(sessao), _adm: Usuario = Depends(exigir_admin)):
    link = db.get(LinkRastreado, link_id)
    if link is None:
        raise HTTPException(404, "Link não encontrado.")
    if db.scalar(select(LinkClique.id).where(LinkClique.link_id == link.id).limit(1)) is not None:
        raise HTTPException(409, "Este link já tem cliques. Desative em vez de apagar, para não perder o histórico.")
    db.delete(link)
    db.commit()
