"""Envio de mensagens pelo WhatsApp, pela Evolution API (contêiner próprio no servidor, deploy/evolution).

Usado nos avisos das notas recorrentes. Configurada pelo servidor (CONTASK_EVOLUTION_URL e CONTASK_EVOLUTION_CHAVE;
a instância é "contask" se CONTASK_EVOLUTION_INSTANCIA estiver vazia). O número é conectado pela administração
(Administração > WhatsApp, QR Code); o canal só aparece ligado para os clientes com o número conectado.
O conteúdo das mensagens não vai para log.
"""
from __future__ import annotations

import base64
import re
import time
from datetime import datetime

import httpx

from app.core.config import config

TEMPO_S = 30


class ErroWhatsapp(Exception):
    """Mensagem pensada para o usuário."""


INSTANCIA_PADRAO = "contask"
CACHE_ESTADO_S = 60
_cache: dict = {"em": 0.0, "estado": None}


def configurado() -> bool:
    c = config()
    return bool(c.evolution_url.strip() and c.evolution_chave is not None and c.evolution_chave.get_secret_value().strip())


def instancia() -> str:
    return config().evolution_instancia.strip() or INSTANCIA_PADRAO


def _pedir(metodo: str, caminho: str, corpo: dict | None = None, params: dict | None = None) -> httpx.Response:
    c = config()
    if not configurado():
        raise ErroWhatsapp("O serviço de WhatsApp não está instalado neste servidor.")
    try:
        return httpx.request(metodo, f"{c.evolution_url.rstrip('/')}/{caminho}", json=corpo, params=params, timeout=TEMPO_S,
                             headers={"apikey": c.evolution_chave.get_secret_value()})
    except httpx.HTTPError:
        raise ErroWhatsapp("Não foi possível falar com o serviço de WhatsApp agora.") from None


def _json(r: httpx.Response):
    try:
        return r.json()
    except ValueError:
        return {}


def estado() -> str:
    """open (conectado), connecting (esperando o QR Code), close, sem_instancia ou nao_configurado."""
    if not configurado():
        return "nao_configurado"
    r = _pedir("GET", f"instance/connectionState/{instancia()}")
    if r.status_code == 404:
        return "sem_instancia"
    if r.status_code >= 400:
        raise ErroWhatsapp(f"O serviço de WhatsApp respondeu com erro (código {r.status_code}).")
    est = ((_json(r).get("instance") or {}).get("state")) or "close"
    _cache.update(em=time.monotonic(), estado=est)
    return est


def ligado() -> bool:
    """Número conectado: o canal aparece para os clientes. Guarda o estado por um minuto."""
    if not configurado():
        return False
    if _cache["estado"] is None or time.monotonic() - _cache["em"] > CACHE_ESTADO_S:
        try:
            estado()
        except ErroWhatsapp:
            _cache.update(em=time.monotonic(), estado="erro")
    return _cache["estado"] == "open"


def perfil() -> dict:
    """Número e nome do WhatsApp conectado (quando houver)."""
    r = _pedir("GET", "instance/fetchInstances", params={"instanceName": instancia()})
    dados = _json(r) if r.status_code < 400 else []
    item = dados[0] if isinstance(dados, list) and dados else {}
    item = item.get("instance", item) if isinstance(item, dict) else {}
    jid = item.get("ownerJid") or item.get("owner") or ""
    return {"numero": re.sub(r"\D", "", jid.split("@")[0]) or None, "nome": item.get("profileName") or None}


def conectar(numero_pareamento: str | None = None) -> dict:
    """Cria a instância se faltar e devolve o QR Code (imagem base64) e, com número, o código de pareamento."""
    if estado() == "sem_instancia":
        r = _pedir("POST", "instance/create", {"instanceName": instancia(), "integration": "WHATSAPP-BAILEYS", "qrcode": True})
        if r.status_code >= 400:
            raise ErroWhatsapp(f"Não foi possível criar a conexão do WhatsApp (código {r.status_code}).")
    params = {"number": numero(numero_pareamento)} if numero_pareamento else None
    r = _pedir("GET", f"instance/connect/{instancia()}", params=params)
    if r.status_code >= 400:
        raise ErroWhatsapp(f"Não foi possível gerar o QR Code (código {r.status_code}).")
    d = _json(r)
    _cache.update(em=0.0, estado=None)
    return {"qr": d.get("base64") or None, "codigo_pareamento": d.get("pairingCode") or None}


def desconectar() -> None:
    r = _pedir("DELETE", f"instance/logout/{instancia()}")
    _cache.update(em=0.0, estado=None)
    if r.status_code >= 400 and r.status_code != 404:
        raise ErroWhatsapp(f"Não foi possível desconectar (código {r.status_code}).")


def numero(texto: str | None) -> str:
    """Celular com DDI e DDD, só dígitos. Sem DDI, assume o Brasil (55)."""
    d = re.sub(r"\D", "", texto or "")
    if len(d) in (10, 11):
        d = "55" + d
    if not (12 <= len(d) <= 15):
        raise ErroWhatsapp("WhatsApp inválido: informe o número com DDD, por exemplo (61) 99999-9999.")
    return d


def _post(caminho: str, corpo: dict) -> dict:
    if not configurado():
        raise ErroWhatsapp("O envio pelo WhatsApp ainda não está ligado no servidor.")
    r = _pedir("POST", f"{caminho}/{instancia()}", corpo)
    if r.status_code >= 400:
        raise ErroWhatsapp(f"O WhatsApp recusou a mensagem (código {r.status_code}). Confira o número e a conexão.")
    return _json(r)


def _id(r: dict) -> str | None:
    return ((r or {}).get("key") or {}).get("id") if isinstance(r, dict) else None


def enviar_texto(para: str, texto: str, digitando_ms: int = 0) -> str | None:
    """Envia e devolve o id da mensagem no WhatsApp. `digitando_ms` mostra "digitando..." antes de chegar."""
    corpo = {"number": numero(para), "text": texto}
    if digitando_ms > 0:
        corpo["delay"] = int(digitando_ms)
    return _id(_post("message/sendText", corpo))


# --- recebimento (atendimento da Luiza) -----------------------------------------------------------

def ligar_webhook(url: str) -> None:
    """Pede à Evolution que avise o sistema de cada mensagem recebida ou enviada pelo celular."""
    r = _pedir("POST", f"webhook/set/{instancia()}", {"webhook": {
        "enabled": True, "url": url, "byEvents": False, "base64": True, "events": ["MESSAGES_UPSERT"]}})
    if r.status_code >= 400:
        raise ErroWhatsapp(f"Não foi possível ligar o recebimento de mensagens (código {r.status_code}).")


def webhook_atual() -> dict:
    r = _pedir("GET", f"webhook/find/{instancia()}")
    d = _json(r) if r.status_code < 400 else {}
    d = d.get("webhook", d) if isinstance(d, dict) else {}
    return {"ligado": bool(d.get("enabled")), "url": d.get("url") or None}


def midia_base64(mensagem: dict) -> bytes | None:
    """Arquivo (áudio, imagem, documento) de uma mensagem recebida, quando não veio junto no aviso."""
    r = _pedir("POST", f"chat/getBase64FromMediaMessage/{instancia()}", {"message": {"key": mensagem.get("key") or {}}})
    if r.status_code >= 400:
        return None
    b64 = _json(r).get("base64")
    try:
        return base64.b64decode(b64) if b64 else None
    except ValueError:
        return None


def historico(telefone: str, limite: int = 100) -> list[dict]:
    """Mensagens que a própria Evolution guardou desta conversa (só as que chegaram depois de ligar o histórico)."""
    jid = f"{numero(telefone)}@s.whatsapp.net"
    r = _pedir("POST", f"chat/findMessages/{instancia()}", {"where": {"key": {"remoteJid": jid}}, "limit": limite})
    if r.status_code >= 400:
        raise ErroWhatsapp(f"A Evolution não devolveu o histórico (código {r.status_code}).")
    d = _json(r)
    if isinstance(d, dict):
        d = (d.get("messages") or {}).get("records") if isinstance(d.get("messages"), dict) else d.get("messages")
    return [m for m in (d or []) if isinstance(m, dict)]


def recentes(desde: datetime, por_pagina: int = 100, paginas: int = 5) -> list[dict]:
    """Mensagens que a Evolution guardou desde `desde`, de todas as conversas (a mais nova primeiro).

    A busca da Evolution não filtra por data: as páginas vêm da mais nova para a mais antiga e a leitura para na
    primeira mensagem anterior a `desde`."""
    corte = int(desde.timestamp())
    saida: list[dict] = []
    for pagina in range(1, paginas + 1):
        r = _pedir("POST", f"chat/findMessages/{instancia()}", {"where": {}, "limit": por_pagina, "page": pagina})
        if r.status_code >= 400:
            raise ErroWhatsapp(f"A Evolution não devolveu as mensagens (código {r.status_code}).")
        d = _json(r)
        bloco = d.get("messages") if isinstance(d, dict) else d
        registros = bloco.get("records") if isinstance(bloco, dict) else bloco
        registros = [m for m in (registros or []) if isinstance(m, dict)]
        for m in registros:
            try:
                ts = int(m.get("messageTimestamp") or 0)
            except (TypeError, ValueError):
                continue
            if ts < corte:
                return saida
            saida.append(m)
        total_paginas = bloco.get("pages") if isinstance(bloco, dict) else None
        if len(registros) < por_pagina or (isinstance(total_paginas, int) and pagina >= total_paginas):
            break
    return saida


def enviar_documento(para: str, conteudo: bytes, nome: str, legenda: str, mimetype: str = "application/pdf") -> str | None:
    return _id(_post("message/sendMedia", {"number": numero(para), "mediatype": "document", "mimetype": mimetype,
                                           "media": base64.b64encode(conteudo).decode(), "fileName": nome, "caption": legenda}))


def tipo_midia(mimetype: str) -> str:
    """audio (vai como mensagem de voz), image, video ou document."""
    m = (mimetype or "").lower()
    if m.startswith("audio/"):
        return "audio"
    if m in ("image/jpeg", "image/png", "image/webp"):
        return "image"
    if m in ("video/mp4", "video/3gpp"):
        return "video"
    return "document"


def enviar_midia(para: str, conteudo: bytes, nome: str, mimetype: str, legenda: str = "") -> str | None:
    """Imagem, vídeo, documento (PDF, planilha, XML...) ou áudio. Devolve o id da mensagem no WhatsApp."""
    b64 = base64.b64encode(conteudo).decode()
    tipo = tipo_midia(mimetype)
    if tipo == "audio":  # a Evolution converte para o formato de mensagem de voz do WhatsApp
        return _id(_post("message/sendWhatsAppAudio", {"number": numero(para), "audio": b64, "encoding": True}))
    corpo = {"number": numero(para), "mediatype": tipo, "mimetype": mimetype or "application/octet-stream",
             "media": b64, "fileName": nome, "caption": legenda or ""}
    return _id(_post("message/sendMedia", corpo))
