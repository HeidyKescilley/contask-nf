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


def enviar_texto(para: str, texto: str) -> None:
    _post("message/sendText", {"number": numero(para), "text": texto})


def enviar_documento(para: str, conteudo: bytes, nome: str, legenda: str, mimetype: str = "application/pdf") -> None:
    _post("message/sendMedia", {"number": numero(para), "mediatype": "document", "mimetype": mimetype,
                                "media": base64.b64encode(conteudo).decode(), "fileName": nome, "caption": legenda})
