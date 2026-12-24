"""Cliente mínimo da API v3 do Asaas (https://docs.asaas.com).

A chave fica só no servidor (CONTASK_ASAAS_CHAVE) e nunca vai para log nem para resposta da API.
O pagamento é feito na fatura do próprio Asaas (invoiceUrl): o Contask nunca vê dados de cartão.
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import config

log = logging.getLogger(__name__)

URLS = {"sandbox": "https://api-sandbox.asaas.com/v3", "producao": "https://api.asaas.com/v3"}
FORMAS = {"PIX": "Pix", "BOLETO": "Boleto", "CREDIT_CARD": "Cartão de crédito"}


class ErroAsaas(Exception):
    """Mensagem segura para mostrar na tela (sem chave nem corpo da requisição)."""


def configurado() -> bool:
    c = config()
    return c.asaas_chave is not None and bool(c.asaas_chave.get_secret_value().strip()) and c.asaas_ambiente in URLS


def _requisicao(metodo: str, caminho: str, corpo: dict | None = None, params: dict | None = None) -> dict:
    c = config()
    if not configurado():
        raise ErroAsaas("O pagamento online ainda não está disponível.")
    try:
        r = httpx.request(metodo, URLS[c.asaas_ambiente] + caminho, json=corpo, params=params, timeout=20,
                          headers={"access_token": c.asaas_chave.get_secret_value().strip(),
                                   "User-Agent": "ContaskNF/1.0", "Accept": "application/json"})
    except httpx.HTTPError as e:
        log.warning("Asaas fora do ar (%s %s: %s).", metodo, caminho.split("/")[1], type(e).__name__)
        raise ErroAsaas("Não foi possível falar com o Asaas agora. Tente de novo em alguns minutos.") from None
    if r.status_code >= 400:
        try:
            erros = r.json().get("errors") or []
            msg = "; ".join(e.get("description", "") for e in erros if e.get("description"))
        except ValueError:
            msg = ""
        log.warning("Asaas recusou %s %s: %s %s", metodo, caminho.split("/")[1], r.status_code, msg[:200])
        if r.status_code in (401, 403):
            raise ErroAsaas("O pagamento online está fora do ar. Fale com o suporte do Contask NF.")
        raise ErroAsaas(f"O Asaas recusou o pedido: {msg}" if msg else "O Asaas recusou o pedido.")
    return r.json() if r.content else {}


def criar_cliente(nome: str, cpf_cnpj: str, email: str, referencia: str) -> str:
    d = _requisicao("POST", "/customers", {
        "name": nome[:100], "cpfCnpj": cpf_cnpj, "email": email, "externalReference": referencia,
        # Os avisos de cobrança saem pelo e-mail do Contask (o Asaas cobra pelos dele)
        "notificationDisabled": True,
    })
    return d["id"]


def atualizar_cliente(cliente_id: str, nome: str, cpf_cnpj: str, email: str) -> None:
    _requisicao("PUT", f"/customers/{cliente_id}", {"name": nome[:100], "cpfCnpj": cpf_cnpj, "email": email,
                                                    "notificationDisabled": True})


CICLOS = {"mensal": "MONTHLY", "anual": "YEARLY"}


def criar_assinatura(cliente_id: str, forma: str, valor: float, vencimento: str, descricao: str,
                     referencia: str, ciclo: str = "mensal") -> str:
    d = _requisicao("POST", "/subscriptions", {
        "customer": cliente_id, "billingType": forma, "value": valor, "nextDueDate": vencimento,
        "cycle": CICLOS[ciclo], "description": descricao[:500], "externalReference": referencia,
    })
    return d["id"]


def atualizar_assinatura(assinatura_id: str, forma: str, valor: float, descricao: str, ciclo: str = "mensal") -> None:
    _requisicao("PUT", f"/subscriptions/{assinatura_id}", {
        "billingType": forma, "value": valor, "description": descricao[:500], "updatePendingPayments": True,
        "cycle": CICLOS[ciclo],
    })


def cancelar_assinatura(assinatura_id: str) -> None:
    _requisicao("DELETE", f"/subscriptions/{assinatura_id}")


def cobrancas(assinatura_id: str) -> list[dict]:
    """Cobranças já geradas da assinatura (as futuras ainda não aparecem)."""
    return _requisicao("GET", f"/subscriptions/{assinatura_id}/payments", params={"limit": 100}).get("data") or []


def criar_cobranca(cliente_id: str, forma: str, valor: float, vencimento: str, descricao: str,
                   referencia: str) -> dict:
    """Cobrança avulsa (fora da assinatura)."""
    return _requisicao("POST", "/payments", {
        "customer": cliente_id, "billingType": forma, "value": valor, "dueDate": vencimento,
        "description": descricao[:500], "externalReference": referencia,
    })


def cobranca(cobranca_id: str) -> dict:
    return _requisicao("GET", f"/payments/{cobranca_id}")


def cancelar_cobranca(cobranca_id: str) -> None:
    _requisicao("DELETE", f"/payments/{cobranca_id}")


def mudar_valor_assinatura(assinatura_id: str, valor: float) -> None:
    """Valor das próximas mensalidades, sem mexer nas que já foram geradas (desconto por cliente)."""
    _requisicao("PUT", f"/subscriptions/{assinatura_id}", {"value": valor, "updatePendingPayments": False})


def mudar_valor_cobranca(cobranca_id: str, valor: float) -> dict:
    """Valor de uma cobrança ainda em aberto (desconto por cliente)."""
    return _requisicao("PUT", f"/payments/{cobranca_id}", {"value": valor})
