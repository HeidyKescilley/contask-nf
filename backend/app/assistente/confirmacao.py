"""Regra fixa (sem LLM) que decide se a mensagem do usuário confirma o resumo mostrado pelo servidor.

Só uma resposta curta e afirmativa vale. Qualquer número, negação ou pedido de mudança não vale: nesse caso a
nota precisa ser preparada de novo.
"""
from __future__ import annotations

import re
import unicodedata

AFIRMA = {"sim", "s", "confirmo", "confirma", "confirmado", "confirmada", "pode", "ok", "okay", "certo", "correto",
          "correta", "isso", "perfeito", "positivo", "claro", "manda", "mande", "segue", "prossiga", "autorizo"}
AFIRMA_EMISSAO = {"emite", "emita", "emitir", "emitida"}
AFIRMA_CANCELAMENTO = {"cancela", "cancele", "cancelar", "cancelada"}
NEGA = {"nao", "nem", "mas", "porem", "errado", "errada", "espera", "espere", "aguarde", "aguarda", "altera",
        "alterar", "altere", "muda", "mudar", "mude", "troca", "trocar", "troque", "corrige", "corrigir", "corrija",
        "antes", "depois", "outro", "outra", "menos", "mais", "exceto", "talvez"}
MAX_PALAVRAS = 6


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFD", t or "").encode("ascii", "ignore").decode().lower()
    return t.strip()


def eh_confirmacao(texto: str, tipo: str = "emissao") -> bool:
    t = _normal(texto)
    if not t or len(t) > 60 or re.search(r"\d", t):
        return False
    palavras = re.findall(r"[a-z]+", t)
    if not palavras or len(palavras) > MAX_PALAVRAS:
        return False
    afirma = AFIRMA | (AFIRMA_EMISSAO if tipo == "emissao" else AFIRMA_CANCELAMENTO)
    nega = NEGA | (AFIRMA_CANCELAMENTO if tipo == "emissao" else AFIRMA_EMISSAO)
    if any(p in nega for p in palavras):
        return False
    return any(p in afirma for p in palavras)
