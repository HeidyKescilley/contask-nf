"""Regras de MEI e Simples Nacional antes de montar a NF-e ou a NFC-e."""
from __future__ import annotations

from decimal import Decimal

CSOSN_PERMITIDOS = {"101", "102", "400", "500"}
CSOSN_MEI_NFE = {"102", "400"}
CSOSN_MEI_NFCE = {"102"}
PAGAMENTOS = {"01", "02", "03", "04", "05", "10", "11", "12", "13", "15", "16", "17", "18", "19", "90", "99"}


class NotaInvalida(ValueError):
    pass


def conferir_documento(doc: str, de_quem: str) -> None:
    """CPF (11) ou CNPJ (14) com os dígitos verificadores certos."""
    from app.fiscal.documentos import cnpj_valido, cpf_valido
    ok = cpf_valido(doc) if len(doc) == 11 else cnpj_valido(doc) if len(doc) == 14 else False
    if not ok:
        raise NotaInvalida(f"O CPF ou CNPJ {de_quem} não é válido. Confira os números.")


def crt_de(op_simples: str | None, regime: str | None) -> str:
    """CRT 4 = MEI, 1 = Simples. Outro regime fica de fora deste recorte."""
    if op_simples == "2":
        return "4"
    if op_simples == "3" or regime == "simples":
        return "1"
    raise NotaInvalida("A emissão de NF-e e NFC-e neste recorte vale só para MEI e Simples Nacional.")


def conferir_csosn(csosn: str, *, crt: str, modelo: int) -> None:
    if csosn not in CSOSN_PERMITIDOS:
        raise NotaInvalida(f"CSOSN {csosn} fora do recorte: use 101, 102, 400 ou 500.")
    if crt == "4":
        ok = CSOSN_MEI_NFCE if modelo == 65 else CSOSN_MEI_NFE
        if csosn not in ok:
            raise NotaInvalida(
                "MEI emite NFC-e só com CSOSN 102." if modelo == 65
                else "MEI emite NF-e só com CSOSN 102 ou 400."
            )


def conferir_item(item: dict, *, crt: str, modelo: int, p_cred_sn: Decimal | None) -> None:
    ncm = "".join(c for c in str(item.get("ncm") or "") if c.isdigit())
    if len(ncm) != 8:
        raise NotaInvalida("O NCM do item precisa ter 8 dígitos.")
    cfop = "".join(c for c in str(item.get("cfop") or "") if c.isdigit())
    if len(cfop) != 4:
        raise NotaInvalida("O CFOP do item precisa ter 4 dígitos.")
    csosn = str(item.get("csosn") or "")
    conferir_csosn(csosn, crt=crt, modelo=modelo)
    if csosn == "101":
        aliq = item.get("p_cred_sn") if item.get("p_cred_sn") is not None else p_cred_sn
        if aliq is None:
            raise NotaInvalida("CSOSN 101 exige a alíquota de crédito do Simples (p_cred_sn) no item ou no cadastro.")
    q = Decimal(str(item.get("quantidade") or 0))
    v = Decimal(str(item.get("valor_unitario") or 0))
    if q <= 0 or v < 0:
        raise NotaInvalida("Quantidade precisa ser maior que zero e o valor unitário não pode ser negativo.")
    if not (item.get("descricao") or "").strip():
        raise NotaInvalida("Informe a descrição do item.")
    if not (item.get("codigo") or "").strip():
        raise NotaInvalida("Informe o código do produto.")


def conferir_pagamento(pag: dict | None, total: Decimal) -> dict:
    p = pag or {"forma": "01", "valor": total}
    forma = str(p.get("forma") or "01").zfill(2)
    if forma not in PAGAMENTOS:
        raise NotaInvalida("Forma de pagamento inválida.")
    valor = Decimal(str(p.get("valor") if p.get("valor") is not None else total))
    if valor < 0:
        raise NotaInvalida("O valor do pagamento não pode ser negativo.")
    return {"forma": forma, "valor": valor}
