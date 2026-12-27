"""Ferramentas do MCP para o dia a dia do escritório: empresas (com o número), notas capturadas, NF-e de entrada,
resumo do mês, buscas, fechamento e exportação em lote. Tudo pelas mesmas regras da API pública (app/integracao.py).

Só leitura, salvo pedir uma busca (leitura no ADN, pela fila do sistema), gerar uma exportação e gravar o número da
empresa (este só com o escopo "configurar" do token). Arquivos saem por link assinado, válido por 24 horas.
"""
from __future__ import annotations

from fastapi import HTTPException

from app import integracao as ig

S = {"type": "string"}
EMPRESA = {"type": "string", "description": "CNPJ da empresa ou o número dela no escritório (ex.: 1001). Vazio: todas "
                                            "as empresas da conta."}
PERIODO = {"inicio": {"type": "string", "description": "Data inicial AAAA-MM-DD."},
           "fim": {"type": "string", "description": "Data final AAAA-MM-DD."}}
PAGINA = {"pagina": {"type": "integer", "minimum": 1}, "por_pagina": {"type": "integer", "minimum": 1, "maximum": 200}}
MES = {"type": "string", "description": "Mês AAAA-MM. Vazio: o mês atual (no fechamento, o último que terminou)."}


def _obj(props: dict, req: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": req or [], "additionalProperties": False}


DEFINICOES: list[dict] = [
    {"name": "empresas_da_conta",
     "description": "Lista as empresas da conta (na contabilidade, todos os clientes) com o número de cada uma no "
                    "escritório, CNPJ, nome e a situação da busca de notas. Use o número ou o CNPJ nas outras ferramentas.",
     "schema": _obj({"busca": {"type": "string", "description": "Parte do nome, número ou CNPJ."},
                     "inativas": {"type": "boolean"}})},
    {"name": "notas_capturadas",
     "description": "NFS-e capturadas no Portal Nacional (e no ISSNet do DF), prestadas e tomadas, de uma empresa ou de "
                    "todas, por período. Traz o total e o valor autorizado.",
     "schema": _obj({"empresa": EMPRESA, "tipo": {"type": "string", "enum": ["prestadas", "tomadas", "todas"]},
                     **PERIODO, "campo_data": {"type": "string", "enum": ["competencia", "emissao"]},
                     "status": {"type": "string", "enum": ["autorizada", "cancelada", "rejeitada", "todas"]},
                     "busca": {"type": "string", "description": "Número, nome ou CPF/CNPJ do emitente ou do tomador."},
                     **PAGINA})},
    {"name": "ver_nota_capturada",
     "description": "Detalhe de uma NFS-e capturada (valores, retenções, eventos) e links para o XML e o PDF.",
     "schema": _obj({"nota_id": {"type": "integer"}}, ["nota_id"])},
    {"name": "nfe_de_entrada",
     "description": "NF-e de entrada (compras) capturadas na SEFAZ, de uma empresa ou de todas, por período de emissão.",
     "schema": _obj({"empresa": EMPRESA, **PERIODO,
                     "situacao": {"type": "string", "enum": ["autorizada", "cancelada", "denegada"]},
                     "busca": {"type": "string", "description": "Número, chave, nome ou CNPJ do emitente."}, **PAGINA})},
    {"name": "ver_nfe_de_entrada",
     "description": "Detalhe de uma NF-e de entrada (itens, impostos) e o link para o XML.",
     "schema": _obj({"nfe_id": {"type": "integer"}}, ["nfe_id"])},
    {"name": "resumo_do_mes",
     "description": "Totais do mês por empresa: NFS-e prestadas e tomadas (valor autorizado, ISS, ISS retido e retenções "
                    "federais) e NF-e de entrada. Bom para conferir o mês de todos os clientes de uma vez.",
     "schema": _obj({"mes": MES, "empresa": EMPRESA})},
    {"name": "situacao_das_buscas",
     "description": "Buscas de notas em andamento e as últimas concluídas, com erros.",
     "schema": _obj({})},
    {"name": "buscar_notas_agora",
     "description": "Põe na fila uma busca de notas de uma empresa no Portal Nacional (só leitura). incremental traz o "
                    "que chegou desde a última busca; refazer relê tudo desde o início.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."},
                     "tipo": {"type": "string", "enum": ["incremental", "refazer"]}}, ["empresa"])},
    {"name": "fechamento_do_mes",
     "description": "Painel do fechamento do mês: cada empresa com o que entrou, o que mudou depois de concluído e o que "
                    "falta conferir.",
     "schema": _obj({"mes": MES})},
    {"name": "exportar_notas",
     "description": "Gera um ZIP com os XMLs (e, se pedido, PDFs e eventos) e o relatório, de uma, várias ou todas as "
                    "empresas, por período. Pastas: prestados ou tomados > tipo de nota (NFS-e, NF-e) > empresa no padrão "
                    "número-nome (ex.: 1001-Contelb). Gera em segundo plano: acompanhe com ver_exportacao, que traz o link.",
     "schema": _obj({"empresas": {"type": "array", "items": S,
                                  "description": "CNPJs ou números das empresas. Vazio: todas as empresas ativas."},
                     "tipo": {"type": "string", "enum": ["ambos", "prestados", "tomados"]}, **PERIODO,
                     "campo_data": {"type": "string", "enum": ["competencia", "emissao"]},
                     "status": {"type": "string", "enum": ["autorizada", "cancelada", "rejeitada", "todas"]},
                     "relatorio": {"type": "string", "enum": ["xlsx", "pdf"]},
                     "incluir_xml": {"type": "boolean"}, "incluir_pdf": {"type": "boolean"},
                     "incluir_eventos": {"type": "boolean"},
                     "incluir_nfe": {"type": "boolean", "description": "NF-e de entrada em tomados/NF-e (padrão: sim)."},
                     "documento": {"type": "string", "enum": ["ambos", "nfse", "nfe"],
                                   "description": "nfse: só NFS-e; nfe: só NF-e de entrada; ambos (padrão)."},
                     "por_destinacao": {"type": "boolean",
                                        "description": "Só NF-e: uma pasta por destinação do manifesto (Revenda, Uso e consumo...)."}},
                    ["inicio", "fim"])},
    {"name": "ver_exportacao",
     "description": "Situação de uma exportação e, quando pronta, o link do ZIP (válido por 24 horas).",
     "schema": _obj({"exportacao_id": {"type": "integer"}}, ["exportacao_id"])},
    {"name": "definir_numero_empresa",
     "description": "Grava (ou apaga, com numero vazio) o número da empresa no escritório, o código usado nas pastas da "
                    "exportação e nas buscas. Confirme com o usuário antes.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número atual da empresa."},
                     "numero": {"type": "string", "description": "Até 20 letras, números, ponto, hífen ou sublinhado."}},
                    ["empresa"])},
]

CONFIGURACAO = {"definir_numero_empresa"}
NOMES = {d["name"] for d in DEFINICOES}


def definicoes(token) -> list[dict]:
    return [d for d in DEFINICOES if d["name"] not in CONFIGURACAO or (token and token.configurar)]


def _escopo(ctx) -> ig.Escopo:
    return ig.Escopo(ctx.escritorio_id)


def _link(ctx, tipo: str, ident: int) -> str:
    from app.api.mcp import link_arquivo
    return link_arquivo(ctx.base, tipo, ident)


def _chamar(f, *a, **k):
    from app.assistente.ferramentas import ErroFerramenta
    try:
        return f(*a, **k)
    except HTTPException as ex:
        raise ErroFerramenta(str(ex.detail)) from None


def empresas_da_conta(ctx, busca: str | None = None, inativas: bool = False) -> dict:
    lista = ig.empresas(ctx.db, _escopo(ctx), inativas=bool(inativas), busca=busca)
    return {"empresas": [ig.empresa_out(ctx.db, e) for e in lista], "total": len(lista)}


def notas_capturadas(ctx, **k) -> dict:
    r = _chamar(ig.notas, ctx.db, _escopo(ctx), k.pop("empresa", None), **k)
    return r


def ver_nota_capturada(ctx, nota_id: int) -> dict:
    from app.core.escritorios import em_teste
    d = _chamar(ig.nota_detalhe, ctx.db, _escopo(ctx), int(nota_id))
    d["link_pdf"] = _link(ctx, "danfse", int(nota_id))
    if not em_teste(ctx.db, ctx.escritorio_id):  # XML só no plano contratado, como na tela
        d["link_xml"] = _link(ctx, "nfse", int(nota_id))
    return d


def nfe_de_entrada(ctx, **k) -> dict:
    return _chamar(ig.nfe_entradas, ctx.db, _escopo(ctx), k.pop("empresa", None), **k)


def ver_nfe_de_entrada(ctx, nfe_id: int) -> dict:
    from app.core.escritorios import em_teste
    d = _chamar(ig.nfe_detalhe, ctx.db, _escopo(ctx), int(nfe_id))
    if not em_teste(ctx.db, ctx.escritorio_id):
        d["link_xml"] = _link(ctx, "nfe", int(nfe_id))
    return d


def resumo_do_mes(ctx, mes: str | None = None, empresa: str | None = None) -> dict:
    return _chamar(ig.resumo_mes, ctx.db, _escopo(ctx), mes, empresa)


def situacao_das_buscas(ctx) -> dict:
    return _chamar(ig.buscas, ctx.db, _escopo(ctx))


def buscar_notas_agora(ctx, empresa: str, tipo: str = "incremental") -> dict:
    return _chamar(ig.pedir_busca, ctx.db, _escopo(ctx), empresa, tipo)


def fechamento_do_mes(ctx, mes: str | None = None) -> dict:
    return _chamar(ig.fechamento, ctx.db, _escopo(ctx), mes)


def exportar_notas(ctx, empresas: list[str] | None = None, **filtros) -> dict:
    x = _chamar(ig.exportar, ctx.db, _escopo(ctx), empresas or None, **filtros)
    return {**x, "proximo_passo": "Chame ver_exportacao com o id até o status ser concluido; então o link do ZIP aparece."}


def ver_exportacao(ctx, exportacao_id: int) -> dict:
    x = _chamar(ig.exportacao, ctx.db, _escopo(ctx), int(exportacao_id))
    if x["status"] == "concluido" and x.get("disponivel"):
        x["link_zip"] = _link(ctx, "exportacao", int(exportacao_id))
    return x


def definir_numero_empresa(ctx, empresa: str, numero: str | None = None) -> dict:
    e = _chamar(ig.definir_numero, ctx.db, _escopo(ctx), empresa, numero)
    return {"empresa": ig.empresa_out(ctx.db, e), "_auditoria": f"número {e.numero or 'apagado'}"}


FUNCOES = {d["name"]: globals()[d["name"]] for d in DEFINICOES}
