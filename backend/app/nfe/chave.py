"""Chave de acesso da NF-e/NFC-e (44 dígitos) e dígito verificador módulo 11."""
from __future__ import annotations

import secrets
from datetime import datetime


def dv_modulo11(base: str) -> str:
    """DV da chave: pesos 2..9 da direita para a esquerda. Resto 0 ou 1 vira 0."""
    pesos = list(range(2, 10))
    soma = 0
    i = 0
    for c in reversed(base):
        soma += (ord(c) - 48) * pesos[i % 8]
        i += 1
    resto = soma % 11
    return "0" if resto < 2 else str(11 - resto)


def cnf_aleatorio(nnf: int) -> str:
    """cNF de 8 dígitos, nunca igual ao número da nota (rejeição 897)."""
    while True:
        n = secrets.randbelow(10**8)
        texto = f"{n:08d}"
        if int(texto) != int(nnf) and texto != f"{int(nnf):08d}":
            return texto


def montar(*, cuf: int, aamm: str, cnpj: str, modelo: int, serie: int, nnf: int,
           tp_emis: int, cnf: str) -> str:
    corpo = (f"{cuf:02d}{aamm}{cnpj}{modelo:02d}{serie:03d}{nnf:09d}{tp_emis}{cnf}")
    if len(corpo) != 43:
        raise ValueError("A chave de acesso precisa de 43 dígitos antes do DV.")
    return corpo + dv_modulo11(corpo)


def aamm_de(dh: datetime) -> str:
    return dh.strftime("%y%m")


def valida(chave: str) -> bool:
    if not chave or len(chave) != 44 or not chave.isdigit():
        return False
    return chave[-1] == dv_modulo11(chave[:43])
