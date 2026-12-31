"""Administração > WhatsApp: conecta o número do Contask (QR Code), mostra a situação e faz um envio de teste.

O número conectado aqui manda os avisos das notas recorrentes de todos os escritórios que ligarem o aviso por
WhatsApp. Só a sessão da administração passa (exigir_admin).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.admin import exigir_admin
from app.core import whatsapp
from app.models import Usuario

router = APIRouter(prefix="/api/admin/whatsapp", tags=["admin"], dependencies=[Depends(exigir_admin)])
log = logging.getLogger(__name__)


class ConectarIn(BaseModel):
    numero: str | None = Field(None, max_length=30)  # para entrar com código de pareamento em vez do QR Code


class TesteIn(BaseModel):
    numero: str = Field(..., max_length=30)


def _erro(e: whatsapp.ErroWhatsapp):
    return HTTPException(502, str(e))


def _situacao() -> dict:
    saida = {"configurado": whatsapp.configurado(), "instancia": whatsapp.instancia(), "estado": "nao_configurado",
             "numero": None, "nome": None, "erro": None}
    if not saida["configurado"]:
        return saida
    try:
        saida["estado"] = whatsapp.estado()
        if saida["estado"] == "open":
            saida.update(whatsapp.perfil())
        elif saida["estado"] in ("close", "connecting"):
            # O último número conectado já vem preenchido para gerar o código de pareamento
            saida["numero"] = whatsapp.perfil().get("numero")
    except whatsapp.ErroWhatsapp as e:
        saida["estado"], saida["erro"] = "erro", str(e)
    return saida


@router.get("")
def situacao():
    return _situacao()


@router.post("/conectar")
def conectar(d: ConectarIn, adm: Usuario = Depends(exigir_admin)):
    try:
        r = whatsapp.conectar(d.numero or None)
    except whatsapp.ErroWhatsapp as e:
        raise _erro(e) from None
    log.info("WhatsApp: QR Code pedido pela administração (usuário %s)", adm.id)
    return {**_situacao(), **r}


@router.post("/desconectar")
def desconectar(adm: Usuario = Depends(exigir_admin)):
    try:
        whatsapp.desconectar()
    except whatsapp.ErroWhatsapp as e:
        raise _erro(e) from None
    log.info("WhatsApp desconectado pela administração (usuário %s)", adm.id)
    return _situacao()


@router.post("/teste")
def teste(d: TesteIn):
    try:
        whatsapp.enviar_texto(d.numero, "Teste do Contask NF: o envio pelo WhatsApp está funcionando.")
    except whatsapp.ErroWhatsapp as e:
        raise HTTPException(422 if "inválido" in str(e) else 502, str(e)) from None
    return {"ok": True}
