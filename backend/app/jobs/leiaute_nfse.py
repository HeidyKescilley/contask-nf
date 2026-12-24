"""Checagem diária da documentação técnica da NFS-e (gov.br/nfse), para nenhuma mudança de leiaute pegar o
cliente de surpresa.

Uma vez por dia, a partir das 7h de Brasília, lê só páginas públicas do portal (a API de leitura do site,
`++api++`) e compara com a leitura anterior:
- a lista de arquivos de cada página da documentação técnica (nota técnica, anexo ou XSD novo, ou que saiu);
- a data de alteração de cada arquivo da documentação (anexo ou nota técnica trocados com o mesmo nome);
- o SHA-256 dos pacotes de XSD em uso (documentação atual e produção restrita);
- o texto do cronograma das releases da NT 009 e as notícias novas.
Quando algo muda, avisa os administradores por e-mail e a equipe pelo WhatsApp (`equipe_whatsapp` do
Atendimento). Cada leitura fica em `vigia_leiaute`, com o que mudou, e aparece em Administração > Erros de
emissão. Se o portal não puder ser lido por 2 dias seguidos, a equipe também é avisada (uma vez por
queda). Nada aqui emite, cancela ou chama a Sefin ou o ADN.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Usuario, VigiaLeiaute, agora

log = logging.getLogger("contask.leiaute_nfse")

BRASILIA = timezone(timedelta(hours=-3))
HORA = 7
DIAS_FALHA = 2  # dias seguidos sem ler o portal até avisar a equipe
API = "https://www.gov.br/nfse/++api++/pt-br"
DOC = "biblioteca/documentacao-tecnica"
PAGINAS = {
    "documentacao-atual": ("Documentação atual (produção)", f"{DOC}/documentacao-atual"),
    "rtc": ("Reforma tributária (RTC) e notas técnicas", f"{DOC}/rtc"),
    "producao-restrita": ("Produção restrita (homologação)", f"{DOC}/producao-restrita"),
    "atualizacoes": ("Atualizações e implantações", f"{DOC}/atualizacoes-e-implantacoes"),
    "apis": ("APIs de produção e produção restrita", f"{DOC}/apis-prod-restrita-e-producao"),
}
CRONOGRAMA = f"{DOC}/atualizacoes-e-implantacoes/cronograma-das-releases-da-nota-tecnica-009"
ARQUIVOS = f"{DOC}/@search?portal_type=File&metadata_fields=modified&b_size=500"
NOTICIAS = "noticias/@search?portal_type=News%20Item&sort_on=effective&sort_order=descending&b_size=15"
# Pacotes de XSD que valem hoje (os antigos ficam em leiaute-e-esquemas-antigos e não contam)
PASTAS_XSD = ("/documentacao-atual/", "/producao-restrita/")
IMPORTANTE = re.compile(r"xsd|esquema|anexo[ _-]?i\b|anexo[ _-]?i[-_]|nota[ -]?t[eé]cnica|\bnt[ -]?0\d\d|leiaute|layout|"
                        r"cronograma|release|danfse|rejei|regra", re.I)
TIMEOUT = 30

Buscar = Callable[[str], bytes]


def buscar_padrao(url: str) -> bytes:
    r = httpx.get(url, timeout=TIMEOUT, follow_redirects=True,
                  headers={"User-Agent": "ContaskNF-vigia/1.0", "Accept": "application/json"})
    r.raise_for_status()
    return r.content


def _texto_dos_blocos(d: dict) -> str:
    """Texto visível dos blocos da página (slate e html), na ordem da página, sem marcação."""
    partes: list[str] = []
    blocos = d.get("blocks") or {}
    for k in (d.get("blocks_layout") or {}).get("items", []):
        b = blocos.get(k) or {}
        if b.get("@type") == "html":
            partes.append(re.sub(r"<[^>]+>", " ", b.get("html") or ""))
        else:
            partes += re.findall(r'"text": "((?:[^"\\]|\\.)*)"', json.dumps(b, ensure_ascii=False))
    return re.sub(r"\s+", " ", " ".join(partes)).strip()


def ler_portal(buscar: Buscar = buscar_padrao) -> dict:
    """Foto atual da documentação. Levanta exceção se alguma leitura falhar (a checagem fica como erro)."""
    def js(caminho: str) -> dict:
        return json.loads(buscar(f"{API}/{caminho}"))

    paginas = {}
    for chave, (_, caminho) in PAGINAS.items():
        d = js(caminho)
        paginas[chave] = {"modified": d.get("modified"),
                          "itens": {i["@id"]: i.get("title") or i["@id"].rsplit("/", 1)[-1] for i in d.get("items", [])}}
    arquivos = {i["@id"]: {"titulo": i.get("title"), "modified": i.get("modified")} for i in js(ARQUIVOS).get("items", [])}
    xsd = {}
    for url, a in arquivos.items():
        if url.lower().endswith(".zip") and "xsd" in url.lower() and any(p in url for p in PASTAS_XSD):
            xsd[url] = hashlib.sha256(buscar(f"{url}/@@download/file")).hexdigest()
    crono = _texto_dos_blocos(js(CRONOGRAMA))
    noticias = {i["@id"]: i.get("title") for i in js(NOTICIAS).get("items", [])}
    return {"paginas": paginas, "arquivos": arquivos, "xsd": xsd, "noticias": noticias,
            "cronograma": {"hash": hashlib.sha256(crono.encode()).hexdigest(), "texto": crono[:4000]}}


def _mud(fonte: str, tipo: str, titulo: str, url: str) -> dict:
    return {"fonte": fonte, "tipo": tipo, "titulo": titulo, "url": url,
            "importante": tipo in ("xsd", "cronograma") or bool(IMPORTANTE.search(f"{titulo} {url}"))}


def comparar(antes: dict, depois: dict) -> list[dict]:
    """O que mudou entre duas fotos. Só a data de alteração de uma página, sem arquivo novo, não conta."""
    m: list[dict] = []
    for chave, (nome, caminho) in PAGINAS.items():
        a = (antes.get("paginas") or {}).get(chave, {}).get("itens", {})
        d = (depois.get("paginas") or {}).get(chave, {}).get("itens", {})
        m += [_mud(nome, "novo", d[u], u) for u in d if u not in a]
        m += [_mud(nome, "saiu", a[u], u) for u in a if u not in d]
    a_arq, d_arq = antes.get("arquivos") or {}, depois.get("arquivos") or {}
    ja = {x["url"] for x in m}
    for u, info in d_arq.items():
        if u in ja:
            continue
        if u not in a_arq:
            m.append(_mud("Documentação técnica", "novo", info.get("titulo") or u, u))
        elif a_arq[u].get("modified") != info.get("modified"):
            m.append(_mud("Documentação técnica", "atualizado", info.get("titulo") or u, u))
    a_xsd = antes.get("xsd") or {}
    for u, h in (depois.get("xsd") or {}).items():
        if u in a_xsd and a_xsd[u] != h:
            m.append(_mud("Esquemas XSD", "xsd", f"Conteúdo do pacote mudou: {u.rsplit('/', 1)[-1]}", u))
    if (antes.get("cronograma") or {}).get("hash") != (depois.get("cronograma") or {}).get("hash"):
        m.append(_mud("Cronograma da NT 009", "cronograma", "O cronograma das releases da NT 009 mudou",
                      f"https://www.gov.br/nfse/pt-br/{CRONOGRAMA}"))
    a_not = antes.get("noticias") or {}
    m += [_mud("Notícias", "noticia", t or u, u) for u, t in (depois.get("noticias") or {}).items() if u not in a_not]
    return m


TIPO = {"novo": "Novo", "saiu": "Saiu", "atualizado": "Atualizado", "xsd": "XSD", "cronograma": "Cronograma",
        "noticia": "Notícia"}


def _mensagem(mudancas: list[dict]) -> tuple[str, str]:
    imp = [x for x in mudancas if x["importante"]]
    assunto = (f"Contask NF: {len(mudancas)} mudança(s) na documentação da NFS-e"
               + (f", {len(imp)} importante(s)" if imp else ""))
    linhas = [f"- [{TIPO.get(x['tipo'], x['tipo'])}] {x['fonte']}: {x['titulo']}\n  {x['url']}"
              for x in sorted(mudancas, key=lambda x: not x["importante"])[:30]]
    texto = ("A checagem diária achou mudanças no portal da NFS-e (gov.br/nfse).\n\n" + "\n".join(linhas)
             + ("\n\nE mais." if len(mudancas) > 30 else "")
             + "\n\nConfira se o emissor precisa de ajuste (leiaute da DPS, XSD em backend/app/emissor/xsd, regras de "
               "validação e DANFSe). O histórico fica em Administração > Erros de emissão.\n")
    return assunto, texto


def _enviar(db: Session, assunto: str, texto: str, curto: str) -> int:
    """E-mail aos administradores e WhatsApp à equipe. Devolve quantos avisos saíram."""
    from app.core import email, whatsapp
    n = 0
    destinos = list(db.scalars(select(Usuario.email).where(Usuario.admin_sistema.is_(True), Usuario.ativo.is_(True))))
    if destinos and email.configurado():
        try:
            email.enviar(destinos, assunto, texto)
            n += len(destinos)
        except email.ErroEmail as e:
            log.warning("Aviso de leiaute por e-mail não saiu: %s", e)
    try:
        from app.atendimento import configuracao, envio
        equipe = configuracao.obter(db).equipe_whatsapp or []
    except Exception:  # noqa: BLE001 - sem atendimento configurado, fica só o e-mail
        equipe = []
    if equipe and whatsapp.configurado():
        for t in equipe:
            try:
                envio.lembrar(t, curto)
                whatsapp.enviar_texto(t, curto)
                n += 1
            except whatsapp.ErroWhatsapp as e:
                log.warning("Aviso de leiaute pelo WhatsApp não saiu: %s", e)
    return n


def avisar(db: Session, mudancas: list[dict]) -> int:
    """Avisa a equipe do que mudou na documentação. Devolve quantos avisos saíram."""
    assunto, texto = _mensagem(mudancas)
    curto = f"📄 *{assunto}*\n\n" + "\n".join(
        f"• {x['fonte']}: {x['titulo']}" for x in sorted(mudancas, key=lambda x: not x["importante"])[:8]) \
        + "\n\nDetalhes no e-mail e em Administração > Erros de emissão."
    return _enviar(db, assunto, texto, curto)


def _dia(v: VigiaLeiaute) -> object:
    quando = v.verificado_em
    quando = quando.replace(tzinfo=timezone.utc) if quando.tzinfo is None else quando
    return quando.astimezone(BRASILIA).date()


def avisar_falha(db: Session, atual: VigiaLeiaute) -> int:
    """Depois de DIAS_FALHA dias seguidos sem conseguir ler o portal, avisa a equipe uma vez por queda.
    Sem isso, uma mudança no portal (fora do ar ou formato novo) deixaria a checagem cega sem ninguém saber."""
    ultima_ok = db.scalars(select(VigiaLeiaute.id).where(VigiaLeiaute.situacao != "erro")
                           .order_by(VigiaLeiaute.id.desc()).limit(1)).first()
    q = select(VigiaLeiaute).where(VigiaLeiaute.situacao == "erro", VigiaLeiaute.id != atual.id)
    if ultima_ok is not None:
        q = q.where(VigiaLeiaute.id > ultima_ok)
    erros = list(db.scalars(q)) + [atual]
    if any(e.avisados for e in erros) or len({_dia(e) for e in erros}) < DIAS_FALHA:
        return 0
    inicio = min(_dia(e) for e in erros).strftime("%d/%m/%Y")
    assunto = f"Checagem do leiaute da NFS-e sem ler o portal desde {inicio}"
    texto = (f"A checagem diária da documentação da NFS-e (gov.br/nfse) não consegue ler o portal desde {inicio} "
             f"({len(erros)} tentativas).\n\nÚltimo erro: {atual.resumo}\n\n"
             "Enquanto isso, mudanças de leiaute, XSD e notas técnicas não são vistas. Confira se o portal está no ar "
             "ou se mudou de formato (backend/app/jobs/leiaute_nfse.py). O histórico fica em Administração > "
             "Erros de emissão, com o botão Conferir agora.\n")
    curto = (f"⚠️ *{assunto}*\n\n{atual.resumo}\n\nMudanças de leiaute não estão sendo vistas. "
             "Detalhes em Administração > Erros de emissão.")
    return _enviar(db, assunto, texto, curto)


def ultima_boa(db: Session) -> VigiaLeiaute | None:
    return db.scalars(select(VigiaLeiaute).where(VigiaLeiaute.assinatura.is_not(None))
                      .order_by(VigiaLeiaute.id.desc()).limit(1)).first()


def conferir(db: Session, buscar: Buscar = buscar_padrao, avisar_equipe: bool = True,
             momento: datetime | None = None) -> VigiaLeiaute:
    """Lê o portal, compara com a última leitura boa, grava o resultado e avisa quando muda."""
    try:
        foto = ler_portal(buscar)
    except Exception as e:  # noqa: BLE001 - portal fora do ar ou formato novo: registra e tenta amanhã
        log.warning("Checagem do leiaute da NFS-e falhou: %s", e)
        v = VigiaLeiaute(situacao="erro", resumo=f"Não foi possível ler o portal: {str(e)[:300]}", mudancas=None,
                         verificado_em=momento or agora())
        db.add(v)
        db.flush()
        if avisar_equipe:
            v.avisados = avisar_falha(db, v)
        db.commit()
        return v
    anterior = ultima_boa(db)
    arquivos = len(foto["arquivos"])
    if anterior is None:
        v = VigiaLeiaute(situacao="primeira", assinatura=foto, mudancas=[],
                         resumo=f"Primeira leitura: {arquivos} arquivos da documentação e {len(foto['xsd'])} pacotes de XSD.")
    else:
        mud = comparar(anterior.assinatura or {}, foto)
        if not mud:
            v = VigiaLeiaute(situacao="igual", assinatura=foto, mudancas=[],
                             resumo=f"Nada mudou ({arquivos} arquivos e {len(foto['xsd'])} pacotes de XSD conferidos).")
        else:
            imp = sum(1 for x in mud if x["importante"])
            v = VigiaLeiaute(situacao="mudou", assinatura=foto, mudancas=mud,
                             resumo=f"{len(mud)} mudança(s), {imp} importante(s).")
            if avisar_equipe:
                v.avisados = avisar(db, mud)
    v.verificado_em = momento or agora()
    db.add(v)
    db.commit()
    return v


def vigiar(db: Session, momento: datetime | None = None, buscar: Buscar = buscar_padrao) -> VigiaLeiaute | None:
    """Chamado a cada rodada dos alertas (30 minutos): confere uma vez por dia, a partir das 7h de Brasília.
    Depois de um erro, tenta de novo na rodada seguinte, no máximo a cada 3 horas."""
    local = (momento or agora()).astimezone(BRASILIA)
    if local.hour < HORA:
        return None
    ultima = db.scalars(select(VigiaLeiaute).order_by(VigiaLeiaute.id.desc()).limit(1)).first()
    if ultima is not None:
        quando = ultima.verificado_em
        quando = quando.replace(tzinfo=timezone.utc) if quando.tzinfo is None else quando
        if ultima.situacao != "erro" and quando.astimezone(BRASILIA).date() == local.date():
            return None
        if ultima.situacao == "erro" and (momento or agora()) - quando < timedelta(hours=3):
            return None
    return conferir(db, buscar, momento=momento)
