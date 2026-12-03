"""Cliente HTTP da API Onvio do Domínio.

Contrato da solução 8476 (suporte Domínio) e do portal do desenvolvedor Thomson Reuters.
O XML enviado é o da NFS-e nacional, sem conversão. Este módulo não pede token por nota:
quem chama entrega o access token já obtido.
"""
from __future__ import annotations

import json
from typing import Any

import httpx

AUTH_URL = "https://auth.thomsonreuters.com/oauth/token"
BASE = "https://api.onvio.com.br/dominio"
# Público na solução 8476. Identifica a API contábil do Onvio.
AUDIENCE = "409f91f6-dc17-44c8-a5d8-e0a1bafd8b67"
TIMEOUT = 30.0
AGUARDANDO = "Aguardando processamento"
ARMAZENADO = "Arquivo armazenado na API"


class DominioErro(Exception):
    """Falha falada pela Domínio ou de rede. A mensagem nunca carrega client_secret."""


class IntegracaoDesligada(DominioErro):
    """Este processo não tem segredo da Domínio nem endereço do token compartilhado."""


def _cliente() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, headers={"User-Agent": "ContaskNF/0.1", "Accept": "application/json"})


def _executar(cliente: httpx.Client | None, fn):
    proprio = cliente is None
    c = cliente or _cliente()
    try:
        return fn(c)
    except httpx.HTTPError:
        raise DominioErro("A Domínio não respondeu.") from None
    finally:
        if proprio:
            c.close()


def _json(r: httpx.Response) -> dict:
    try:
        d = r.json()
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _mensagem(d: dict, fallback: str) -> str:
    status = d.get("status")
    if isinstance(status, dict):
        texto = status.get("message") or status.get("mensagem")
        if isinstance(texto, str) and texto.strip():
            return texto.strip()[:500]
    for chave in ("message", "mensagem", "error_description"):
        texto = d.get(chave)
        if isinstance(texto, str) and texto.strip():
            return texto.strip()[:500]
    return fallback


def _erro(r: httpx.Response, segredo: str | None = None) -> DominioErro:
    detalhe = _mensagem(_json(r), f"A Domínio respondeu com erro ({r.status_code}).")
    if segredo and segredo in detalhe:
        detalhe = detalhe.replace(segredo, "").strip() or f"A Domínio respondeu com erro ({r.status_code})."
    return DominioErro(detalhe)


def _texto(d: dict, *chaves: str) -> str:
    for chave in chaves:
        valor = d.get(chave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
    return ""


def _aninhado(d: dict, nome: str) -> dict:
    valor = d.get(nome)
    return valor if isinstance(valor, dict) else {}


def _ativacao(d: dict) -> tuple[str, str, str]:
    """Nome da contabilidade, nome do cliente e CNPJ. O portal não publica o schema;
    estes nomes cobrem o retorno usado pelas integrações publicadas da mesma API."""
    cliente = _aninhado(d, "client") or _aninhado(d, "cliente")
    cnpj = _texto(d, "clientCnpj", "cnpjCliente") or _texto(cliente, "cnpj", "clientCnpj", "cnpjCliente") or _texto(d, "cnpj")
    contabilidade = _texto(d, "accountantOfficeName", "accountingOfficeName", "nomeContabilidade")
    nome = _texto(d, "clientName", "nomeCliente") or _texto(cliente, "name", "nome", "clientName")
    if not cnpj:
        raise DominioErro("A Domínio não devolveu o CNPJ do cliente.")
    return contabilidade or "Contabilidade", nome or "Cliente", cnpj


def pedir_token(client_id: str, client_secret: str, cliente: httpx.Client | None = None) -> tuple[str, int]:
    """Um access token do produto. Corpo form-urlencoded, sem cookie e sem Basic."""
    def fazer(c: httpx.Client):
        r = c.post(AUTH_URL, data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
            "audience": AUDIENCE,
        }, headers={"Content-Type": "application/x-www-form-urlencoded"})
        if r.status_code != 200:
            raise _erro(r, client_secret) from None
        d = _json(r)
        token = d.get("access_token")
        if not isinstance(token, str) or not token:
            raise DominioErro("A Domínio não devolveu o token.")
        expira = d.get("expires_in")
        return token, int(expira) if isinstance(expira, int) and expira > 0 else 86400

    return _executar(cliente, fazer)


def _cabecalhos(token: str, chave: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "x-integration-key": chave, "Accept": "application/json"}


def consultar_ativacao(token: str, chave_contador: str, cliente: httpx.Client | None = None) -> tuple[str, str, str]:
    def fazer(c: httpx.Client):
        r = c.get(f"{BASE}/integration/v1/activation/info", headers=_cabecalhos(token, chave_contador))
        if r.status_code != 200:
            raise _erro(r) from None
        return _ativacao(_json(r))

    return _executar(cliente, fazer)


def ativar(token: str, chave_contador: str, cliente: httpx.Client | None = None) -> str:
    def fazer(c: httpx.Client):
        r = c.post(f"{BASE}/integration/v1/activation/enable", headers=_cabecalhos(token, chave_contador))
        if r.status_code != 200:
            raise _erro(r) from None
        chave = _json(r).get("integrationKey")
        if not isinstance(chave, str) or not chave.strip():
            raise DominioErro("A Domínio não devolveu a chave de integração.")
        return chave.strip()

    return _executar(cliente, fazer)


def enviar_xml(token: str, integration_key: str, xml: bytes, boxe: bool, nome_arquivo: str,
               cliente: httpx.Client | None = None) -> tuple[str, str]:
    """O header leva a integrationKey, nunca a chave que o contador colou."""
    consulta = json.dumps({"boxeFile": bool(boxe)}, separators=(",", ":"))

    def fazer(c: httpx.Client):
        r = c.post(
            f"{BASE}/invoice/v3/batches",
            headers={"Authorization": f"Bearer {token}", "x-integration-key": integration_key, "Accept": "application/json"},
            files={
                "file[]": (nome_arquivo, xml, "application/xml"),
                "query": (None, consulta, "application/json"),
            },
        )
        if r.status_code not in (200, 201, 202):
            raise _erro(r) from None
        d = _json(r)
        lote = d.get("id") or d.get("batchId")
        if not isinstance(lote, str) or not lote.strip():
            raise DominioErro("A Domínio não devolveu o identificador do envio.")
        return lote.strip(), _mensagem(d, AGUARDANDO)

    return _executar(cliente, fazer)


def consultar_lote(token: str, integration_key: str, batch_id: str,
                   cliente: httpx.Client | None = None) -> tuple[bool, str]:
    """armazenado só com a mensagem exata de sucesso. Aguardar não é sucesso nem erro."""
    def fazer(c: httpx.Client):
        r = c.get(f"{BASE}/invoice/v3/batches/{batch_id}", headers=_cabecalhos(token, integration_key))
        if r.status_code != 200:
            raise _erro(r) from None
        mensagem = _mensagem(_json(r), "")
        return mensagem == ARMAZENADO or ARMAZENADO in mensagem, mensagem or AGUARDANDO

    return _executar(cliente, fazer)


def situacao_consulta(armazenado: bool, mensagem: str) -> str:
    if armazenado:
        return "armazenado"
    if AGUARDANDO in mensagem:
        return "aguardando"
    return "recusa"


def corpo_de(pedido: httpx.Request) -> dict[str, Any]:
    """Ajuda de teste: lê o formulário do pedido de token."""
    from urllib.parse import parse_qs
    return {k: v[0] if len(v) == 1 else v for k, v in parse_qs(pedido.content.decode()).items()}
