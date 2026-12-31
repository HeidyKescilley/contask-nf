"""Tipos de operação da NF-e (os mesmos da tela, frontend/src/lib/cfop.ts): natureza, CFOP no estado, tipo e finalidade.

Mudou aqui, mude lá (e vice-versa). O CFOP troca para a versão interestadual pelo destino (5102 -> 6102, 1202 -> 2202,
5405 -> 6404).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Operacao:
    id: str
    rotulo: str
    natureza: str
    cfop: str
    tipo: int = 1          # 0 entrada, 1 saída
    finalidade: int = 1    # 4 devolução
    referencia: str = "nao"  # nao | opcional | obrigatoria
    csosn: str | None = None


OPERACOES = [
    Operacao("venda", "Venda de mercadoria", "VENDA DE MERCADORIA", "5102"),
    Operacao("venda_producao", "Venda de produção própria", "VENDA DE PRODUCAO DO ESTABELECIMENTO", "5101"),
    Operacao("venda_st", "Venda com ST já retida", "VENDA DE MERCADORIA COM ST", "5405", csosn="500"),
    Operacao("venda_consignada", "Venda de mercadoria consignada", "VENDA DE MERCADORIA CONSIGNADA", "5115", referencia="opcional"),
    Operacao("faturamento_futuro", "Venda para entrega futura (faturamento)", "SIMPLES FATURAMENTO ENTREGA FUTURA", "5922"),
    Operacao("entrega_futura", "Venda para entrega futura (remessa)", "REMESSA DE VENDA PARA ENTREGA FUTURA", "5117", referencia="opcional"),
    Operacao("venda_ordem", "Venda à ordem", "VENDA A ORDEM", "5120", referencia="opcional"),
    Operacao("compra", "Compra para revenda (nota de entrada)", "COMPRA PARA COMERCIALIZACAO", "1102", tipo=0),
    Operacao("compra_consumo", "Compra de uso e consumo (nota de entrada)", "COMPRA PARA USO E CONSUMO", "1556", tipo=0),
    Operacao("compra_ativo", "Compra de ativo imobilizado (nota de entrada)", "COMPRA PARA O ATIVO IMOBILIZADO", "1551", tipo=0),
    Operacao("remessa_bonificacao", "Bonificação, doação ou brinde", "REMESSA EM BONIFICACAO DOACAO OU BRINDE", "5910"),
    Operacao("remessa_amostra", "Amostra grátis", "REMESSA DE AMOSTRA GRATIS", "5911"),
    Operacao("remessa_conserto", "Remessa para conserto", "REMESSA PARA CONSERTO", "5915"),
    Operacao("remessa_demonstracao", "Remessa para demonstração", "REMESSA PARA DEMONSTRACAO", "5912"),
    Operacao("remessa_feira", "Remessa para exposição ou feira", "REMESSA PARA EXPOSICAO OU FEIRA", "5914"),
    Operacao("remessa_consignacao", "Remessa em consignação", "REMESSA EM CONSIGNACAO", "5917"),
    Operacao("remessa_industrializacao", "Remessa para industrialização", "REMESSA PARA INDUSTRIALIZACAO", "5901"),
    Operacao("remessa_comodato", "Remessa em comodato", "REMESSA EM COMODATO", "5908"),
    Operacao("remessa_ordem", "Remessa por conta e ordem (venda à ordem)", "REMESSA POR CONTA E ORDEM DE TERCEIROS", "5923", referencia="opcional"),
    Operacao("retorno_conserto", "Retorno de conserto", "RETORNO DE CONSERTO", "5916", referencia="opcional"),
    Operacao("retorno_demonstracao", "Retorno de demonstração", "RETORNO DE DEMONSTRACAO", "5913", referencia="opcional"),
    Operacao("retorno_industrializacao", "Retorno de industrialização", "RETORNO DE INDUSTRIALIZACAO", "5902", referencia="opcional"),
    Operacao("retorno_comodato", "Retorno de comodato", "RETORNO DE COMODATO", "5909", referencia="opcional"),
    Operacao("retorno_consignacao", "Devolução de consignação recebida", "DEVOLUCAO DE CONSIGNACAO", "5918", referencia="opcional"),
    Operacao("devolucao_compra", "Devolução de compra", "DEVOLUCAO DE COMPRA", "5202", finalidade=4, referencia="obrigatoria"),
    Operacao("devolucao_venda", "Devolução de venda (nota de entrada)", "DEVOLUCAO DE VENDA", "1202", tipo=0, finalidade=4, referencia="obrigatoria"),
    Operacao("outra_saida", "Outra saída", "OUTRA SAIDA DE MERCADORIA", "5949", referencia="opcional"),
    Operacao("outra_entrada", "Outra entrada (nota de entrada)", "OUTRA ENTRADA DE MERCADORIA", "1949", tipo=0, referencia="opcional"),
]
POR_ID = {o.id: o for o in OPERACOES}


def cfop_para(cfop: str, outro_estado: bool) -> str:
    c = "".join(ch for ch in str(cfop or "") if ch.isdigit())
    if len(c) != 4:
        return c
    if outro_estado and c == "5405":
        return "6404"
    if not outro_estado and c == "6404":
        return "5405"
    troca = ({"1": "2", "5": "6"} if outro_estado else {"2": "1", "6": "5"}).get(c[0])
    return troca + c[1:] if troca else c
