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
AFIRMA_CONFIGURACAO = {"salva", "salve", "salvar", "configura", "configure", "configurar", "cadastra", "cadastre",
                       "cadastrar"}
AFIRMA_TIPO = {"emissao": AFIRMA_EMISSAO, "cancelamento": AFIRMA_CANCELAMENTO, "configuracao": AFIRMA_CONFIGURACAO,
               "nfe_emissao": AFIRMA_EMISSAO, "nfe_cancela": AFIRMA_CANCELAMENTO}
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
    proprias = AFIRMA_TIPO.get(tipo, AFIRMA_EMISSAO)
    afirma = AFIRMA | proprias
    nega = NEGA | set().union(*(v for k, v in AFIRMA_TIPO.items() if v is not proprias))
    if any(p in nega for p in palavras):
        return False
    return any(p in afirma for p in palavras)
