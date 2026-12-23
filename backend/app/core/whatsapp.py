"""Envio de mensagens pelo WhatsApp, pela Evolution API (contêiner próprio no servidor, deploy/evolution).

Usado nos avisos das notas recorrentes. Fica desligado até a Evolution API estar configurada e com o número
conectado (CONTASK_EVOLUTION_URL, CONTASK_EVOLUTION_CHAVE e CONTASK_EVOLUTION_INSTANCIA). O conteúdo das
mensagens não vai para log.
"""
from __future__ import annotations

import base64
import re

import httpx

from app.core.config import config

TEMPO_S = 30


class ErroWhatsapp(Exception):
    """Mensagem pensada para o usuário."""


def configurado() -> bool:
    c = config()
    return bool(c.evolution_url.strip() and c.evolution_instancia.strip() and c.evolution_chave is not None
                and c.evolution_chave.get_secret_value().strip())


def numero(texto: str | None) -> str:
    """Celular com DDI e DDD, só dígitos. Sem DDI, assume o Brasil (55)."""
    d = re.sub(r"\D", "", texto or "")
    if len(d) in (10, 11):
        d = "55" + d
    if not (12 <= len(d) <= 15):
        raise ErroWhatsapp("WhatsApp inválido: informe o número com DDD, por exemplo (61) 99999-9999.")
    return d


def _post(caminho: str, corpo: dict) -> dict:
    c = config()
    if not configurado():
        raise ErroWhatsapp("O envio pelo WhatsApp ainda não está ligado no servidor.")
    url = f"{c.evolution_url.rstrip('/')}/{caminho}/{c.evolution_instancia.strip()}"
    try:
        r = httpx.post(url, json=corpo, timeout=TEMPO_S, headers={"apikey": c.evolution_chave.get_secret_value()})
    except httpx.HTTPError:
        raise ErroWhatsapp("Não foi possível falar com o serviço de WhatsApp agora.") from None
    if r.status_code >= 400:
        raise ErroWhatsapp(f"O WhatsApp recusou a mensagem (código {r.status_code}). Confira o número e a conexão.")
    try:
        return r.json()
    except ValueError:
        return {}


def enviar_texto(para: str, texto: str) -> None:
    _post("message/sendText", {"number": numero(para), "text": texto})


def enviar_documento(para: str, conteudo: bytes, nome: str, legenda: str, mimetype: str = "application/pdf") -> None:
    _post("message/sendMedia", {"number": numero(para), "mediatype": "document", "mimetype": mimetype,
                                "media": base64.b64encode(conteudo).decode(), "fileName": nome, "caption": legenda})
