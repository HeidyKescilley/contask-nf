"""Ferramentas do MCP para o dia a dia do escritório: empresas (com o número), notas capturadas, NF-e de entrada,
resumo do mês, buscas, fechamento, exportação e importação, captura e manifesto interno das NF-e de entrada e o
Cálculo do ICMS. O objetivo é fazer pelo MCP tudo o que a pessoa faz na tela. Tudo pelas mesmas regras da API pública (app/integracao.py).

Gravam: buscas (leitura no ADN, pela fila do sistema), exportação, importação, fechamento, manifesto interno e ICMS;
número da empresa e captura de NF-e só com o escopo "configurar" do token; concluir o fechamento e a análise do
ICMS só com confirmado=true, depois do sim do usuário. Arquivos saem por link assinado, válido por 24 horas.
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
    {"name": "importar_xml",
     "description": "Importa XMLs de notas que não estão no sistema (NFS-e fora do Portal Nacional, NF-e anteriores à "
                    "captura), como a área Importar da tela Exportações. Aceita XML solto, ZIP ou RAR, em base64. Cada "
                    "nota vai para a empresa da conta que é prestadora, tomadora ou destinatária; nota já existente é "
                    "ignorada. A nota importada fica marcada como importada e sai nas exportações. Até 50 arquivos e "
                    "25 MB por chamada; para mais, junte em ZIP ou divida.",
     "schema": _obj({"arquivos": {"type": "array", "minItems": 1, "maxItems": 50, "items": _obj({
                         "nome": {"type": "string", "description": "Nome do arquivo com a extensão (.xml, .zip ou .rar)."},
                         "conteudo_base64": {"type": "string", "description": "Conteúdo do arquivo em base64."}},
                         ["nome", "conteudo_base64"])},
                     "empresa": {"type": "string", "description": "CNPJ ou número da empresa. Vazio: cada nota vai "
                                                                  "para a empresa da conta que aparece nela."}},
                    ["arquivos"])},
    {"name": "controlar_busca",
     "description": "Pausa, retoma ou cancela uma busca de notas (o id vem de situacao_das_buscas).",
     "schema": _obj({"busca_id": {"type": "integer"}, "acao": {"type": "string", "enum": ["pausar", "retomar", "cancelar"]}},
                    ["busca_id", "acao"])},
    {"name": "painel_da_empresa",
     "description": "O Dashboard da empresa: totais do mês (XMLs, NFS-e e valor autorizado) e o que mudou.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}, "mes": MES}, ["empresa"])},
    {"name": "exportacoes_feitas",
     "description": "Histórico de exportações: de uma empresa, ou (sem empresa) as gerais, de todas ou várias empresas.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número. Vazio: as exportações gerais."}})},
    {"name": "concluir_fechamento",
     "description": "Marca o mês como conferido para as empresas (Fechamento do mês). Nota que chegar depois aparece "
                    "como \"mudou depois\". Mostre ao usuário o que vai ser concluído e só chame com confirmado=true "
                    "depois do sim dele.",
     "schema": _obj({"mes": MES, "empresas": {"type": "array", "items": S, "description": "CNPJs ou números. Vazio: todas as ativas."},
                     "observacao": {"type": "string"}, "confirmado": {"type": "boolean"}}, ["mes", "confirmado"])},
    {"name": "reabrir_fechamento",
     "description": "Desfaz a conclusão do mês das empresas.",
     "schema": _obj({"mes": MES, "empresas": {"type": "array", "items": S, "description": "CNPJs ou números. Vazio: todas as ativas."}},
                    ["mes"])},
    {"name": "captura_nfe",
     "description": "Vê ou muda a captura de NF-e de entrada na SEFAZ da empresa. Ligada, o sistema registra sozinho a "
                    "Ciência da Operação para baixar o XML completo (exige o e-CNPJ da própria empresa). Sem ligar: só "
                    "mostra a situação. Para mudar, confirme com o usuário antes.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."},
                     "ligar": {"type": "boolean", "description": "true liga, false desliga; vazio só consulta."}}, ["empresa"])},
    {"name": "destinacao_nfe",
     "description": "Manifesto interno de NF-e de entrada (não é a manifestação da SEFAZ): a mesma destinação e, se "
                    "informada, a data de chegada para uma ou várias notas da empresa. destinacao vazia tira o manifesto. "
                    "Para ver as sugestões por item, use ver_analise_icms.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."},
                     "notas": {"type": "array", "items": {"type": "integer"}, "minItems": 1, "description": "ids das NF-e (nfe_de_entrada)."},
                     "destinacao": {"type": "string", "enum": ["revenda", "uso_consumo", "insumo_servico", "industrializacao",
                                                               "ativo", "remessa", "transferencia", "devolucao", "outros"]},
                     "data_chegada": {"type": "string", "description": "AAAA-MM-DD. Vazio: a data de emissão."}},
                    ["empresa", "notas"])},
    {"name": "icms_do_mes",
     "description": "Cálculo do ICMS na entrada (DF): notas de outros estados do mês da chegada com a situação de cada "
                    "uma (aguardando manifesto, análise ou guia, analisada), o resumo a recolher e as guias preparadas.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}, "mes": MES,
                     "situacao": {"type": "string", "enum": ["aguardando_manifesto", "aguardando_analise", "aguardando_guia", "analisada", "sem_xml"]},
                     "busca": {"type": "string"}}, ["empresa"])},
    {"name": "ver_analise_icms",
     "description": "A análise de uma NF-e de entrada: cada item com NCM, CFOP, CEST, destinação, sugestão, as opções de "
                    "tributação (opcoes) e o imposto, mais a memória do cálculo.",
     "schema": _obj({"nfe_id": {"type": "integer"}}, ["nfe_id"])},
    {"name": "escolher_tributacao_icms",
     "description": "Escolhe a tributação de um item entre as opções dele (o id da opção vem de ver_analise_icms; "
                    "\"sem_incidencia\" também vale). mesmo_ncm replica para os itens da nota com o mesmo NCM.",
     "schema": _obj({"nfe_id": {"type": "integer"}, "n_item": {"type": "integer"}, "opcao": S,
                     "mesmo_ncm": {"type": "boolean"}}, ["nfe_id", "n_item", "opcao"])},
    {"name": "concluir_analise_icms",
     "description": "Conclui a análise da nota: guarda os valores e trava a nota; só as notas analisadas vão para as guias. "
                    "Quem conclui declara estar apto e assume a responsabilidade pela incidência e pelo cálculo: mostre o "
                    "resumo ao usuário e só chame com confirmado=true depois do sim dele.",
     "schema": _obj({"nfe_id": {"type": "integer"}, "observacao": S, "sem_incidencia": {"type": "boolean"},
                     "confirmado": {"type": "boolean"}}, ["nfe_id", "confirmado"])},
    {"name": "reabrir_analise_icms",
     "description": "Cancela a análise concluída da nota, que volta a ser editável.",
     "schema": _obj({"nfe_id": {"type": "integer"}}, ["nfe_id"])},
    {"name": "registrar_guia_icms",
     "description": "Registra o DAR que o usuário já emitiu no portal da SEFAZ-DF (o sistema não emite a guia: o portal "
                    "tem captcha). O guia_id vem das guias preparadas em icms_do_mes; valor e itens saem dela. Confirme "
                    "com o usuário que a guia foi emitida.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}, "mes": MES,
                     "guia_id": S}, ["empresa", "mes", "guia_id"])},
    {"name": "apagar_guia_icms",
     "description": "Apaga o registro de uma guia de ICMS (o id vem de emitidas, em icms_do_mes).",
     "schema": _obj({"guia_id": {"type": "integer"}}, ["guia_id"])},
    {"name": "definir_numero_empresa",
     "description": "Grava (ou apaga, com numero vazio) o número da empresa no escritório, o código usado nas pastas da "
                    "exportação e nas buscas. Confirme com o usuário antes.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número atual da empresa."},
                     "numero": {"type": "string", "description": "Até 20 letras, números, ponto, hífen ou sublinhado."}},
                    ["empresa"])},
]

CONFIGURACAO = {"definir_numero_empresa"}  # captura_nfe só muda com o escopo, abaixo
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
    from pydantic import ValidationError
    try:
        return f(*a, **k)
    except HTTPException as ex:
        raise ErroFerramenta(str(ex.detail)) from None
    except ValidationError as ex:
        raise ErroFerramenta("Dados inválidos: " + "; ".join(
            f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in ex.errors()[:5])) from None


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


MAX_IMPORTACAO_MCP = 25 * 1024 * 1024


def importar_xml(ctx, arquivos: list[dict], empresa: str | None = None) -> dict:
    import base64
    import binascii
    from app.assistente.ferramentas import ErroFerramenta
    lidos, total = [], 0
    for a in arquivos or []:
        if not isinstance(a, dict):
            raise ErroFerramenta("Cada arquivo precisa de nome e conteudo_base64.")
        try:
            dados = base64.b64decode(str(a.get("conteudo_base64") or ""), validate=True)
        except (binascii.Error, ValueError):
            raise ErroFerramenta(f"{str(a.get('nome'))[:80]}: conteúdo não está em base64.") from None
        total += len(dados)
        if total > MAX_IMPORTACAO_MCP:
            raise ErroFerramenta("Passa de 25 MB por chamada. Divida em mais chamadas ou use a tela Exportações.")
        lidos.append((str(a.get("nome") or ""), dados))
    r = _chamar(ig.importar_xml, ctx.db, _escopo(ctx), lidos, empresa)
    return {**r, "_auditoria": f"importação de {len(lidos)} arquivo(s): {r['notas_novas']} NFS-e e {r['nfe_novas']} NF-e novas"}


def definir_numero_empresa(ctx, empresa: str, numero: str | None = None) -> dict:
    e = _chamar(ig.definir_numero, ctx.db, _escopo(ctx), empresa, numero)
    return {"empresa": ig.empresa_out(ctx.db, e), "_auditoria": f"número {e.numero or 'apagado'}"}


# ---------------------------------------------------------------------------
# Ações das telas: buscas, Dashboard, exportações, fechamento, captura, manifesto interno e ICMS na entrada.
# Cada uma chama a rota da tela, então as regras (teste, plano, liberação do ICMS) são as mesmas.
# ---------------------------------------------------------------------------

def _req(ctx):
    from types import SimpleNamespace
    from app.models import Usuario
    return SimpleNamespace(state=SimpleNamespace(usuario=ctx.db.get(Usuario, ctx.usuario_id)))


def _emp(ctx, ref):
    return _chamar(ig.empresa, ctx.db, _escopo(ctx), ref)


def _confirmado(v) -> None:
    from app.assistente.ferramentas import ErroFerramenta
    if v is not True:
        raise ErroFerramenta("Mostre o resumo ao usuário e chame de novo com confirmado=true depois do sim dele.")


def controlar_busca(ctx, busca_id: int, acao: str) -> dict:
    from app.api import buscas
    f = {"pausar": buscas.pausar, "retomar": buscas.retomar, "cancelar": buscas.cancelar}.get(acao)
    if f is None:
        from app.assistente.ferramentas import ErroFerramenta
        raise ErroFerramenta("Ação inválida: use pausar, retomar ou cancelar.")
    r = _chamar(f, int(busca_id), ctx.db, ctx.escritorio_id)
    return {**(r if isinstance(r, dict) else {"ok": True}), "_auditoria": f"busca {busca_id}: {acao}"}


def painel_da_empresa(ctx, empresa: str, mes: str | None = None) -> dict:
    from app.api.dashboard import dashboard
    return _chamar(dashboard, _emp(ctx, empresa).id, mes, ctx.db, ctx.escritorio_id)


def exportacoes_feitas(ctx, empresa: str | None = None) -> dict:
    from app.api import exportacoes
    if empresa:
        lista = _chamar(exportacoes.historico, _emp(ctx, empresa).id, ctx.db, ctx.escritorio_id)
    else:
        lista = _chamar(exportacoes.historico_escritorio, ctx.db, ctx.escritorio_id)
    return {"exportacoes": [ig.exportacao_out(ctx.db, x) for x in lista]}


def _ids_empresas(ctx, refs: list[str] | None) -> list[int]:
    if refs:
        return list({_emp(ctx, r).id for r in refs})
    return [e.id for e in ig.empresas(ctx.db, _escopo(ctx))]


def concluir_fechamento(ctx, mes: str, confirmado: bool = False, empresas: list[str] | None = None,
                        observacao: str | None = None) -> dict:
    from app.api import fechamento as f
    _confirmado(confirmado)
    c = _chamar(f.Conclusao, mes=mes, empresas=_ids_empresas(ctx, empresas), observacao=observacao)
    r = _chamar(f.concluir, c, _req(ctx), ctx.db, ctx.escritorio_id)
    return {**r, "_auditoria": f"fechamento {mes} concluído ({r['concluidas']})"}


def reabrir_fechamento(ctx, mes: str, empresas: list[str] | None = None) -> dict:
    from app.api import fechamento as f
    r = _chamar(f.reabrir, _chamar(f.Selecao, mes=mes, empresas=_ids_empresas(ctx, empresas)), ctx.db, ctx.escritorio_id)
    return {**r, "_auditoria": f"fechamento {mes} reaberto ({r['reabertas']})"}


def captura_nfe(ctx, empresa: str, ligar: bool | None = None) -> dict:
    from app.api import entradas
    from app.assistente.ferramentas import ErroFerramenta
    e = _emp(ctx, empresa)
    if ligar is None:
        return _chamar(entradas.ver_captura, e.id, ctx.db, ctx.escritorio_id)
    if not (ctx.token and ctx.token.configurar):
        raise ErroFerramenta("Este token não pode mudar a captura. Ligue o escopo configurar no perfil do Contask NF.")
    r = _chamar(entradas.mudar_captura, e.id, entradas.PedidoCaptura(ligar=bool(ligar)), ctx.db, ctx.escritorio_id)
    return {**r, "_auditoria": f"captura de NF-e {'ligada' if ligar else 'desligada'}"}


def destinacao_nfe(ctx, empresa: str, notas: list[int], destinacao: str | None = None,
                   data_chegada: str | None = None) -> dict:
    from app.api import icms_entradas as ic
    e = _emp(ctx, empresa)
    p = _chamar(ic.PedidoManifesto, notas=[int(n) for n in notas], destinacao=destinacao, data_chegada=data_chegada)
    r = _chamar(ic.manifestar, e.id, p, _req(ctx), ctx.db, ctx.escritorio_id)
    return {**(r if isinstance(r, dict) else {"ok": True}),
            "_auditoria": f"manifesto interno de {len(notas)} nota(s): {destinacao or 'retirado'}"}


def icms_do_mes(ctx, empresa: str, mes: str | None = None, situacao: str = "", busca: str = "") -> dict:
    from app.api import icms_entradas as ic
    return _chamar(ic.listar, _emp(ctx, empresa).id, mes, situacao or "", (busca or "")[:80], ctx.db, ctx.escritorio_id)


def ver_analise_icms(ctx, nfe_id: int) -> dict:
    from app.api import icms_entradas as ic
    return _chamar(ic.detalhe, int(nfe_id), ctx.db, ctx.escritorio_id)


def escolher_tributacao_icms(ctx, nfe_id: int, n_item: int, opcao: str, mesmo_ncm: bool = False) -> dict:
    from app.api import icms_entradas as ic
    p = _chamar(ic.PedidoOpcao, opcao=opcao, mesmo_ncm=bool(mesmo_ncm))
    r = _chamar(ic.escolher_opcao, int(nfe_id), int(n_item), p, _req(ctx), ctx.db, ctx.escritorio_id)
    return {**(r if isinstance(r, dict) else {"ok": True}), "_auditoria": f"NF-e {nfe_id} item {n_item}: {opcao}"}


def concluir_analise_icms(ctx, nfe_id: int, confirmado: bool = False, observacao: str | None = None,
                          sem_incidencia: bool = False) -> dict:
    from app.api import icms_entradas as ic
    _confirmado(confirmado)
    p = _chamar(ic.PedidoAnalise, observacao=observacao, sem_incidencia=bool(sem_incidencia))
    r = _chamar(ic.concluir_analise, int(nfe_id), p, _req(ctx), ctx.db, ctx.escritorio_id)
    return {**(r if isinstance(r, dict) else {"ok": True}), "_auditoria": f"análise da NF-e {nfe_id} concluída"}


def reabrir_analise_icms(ctx, nfe_id: int) -> dict:
    from app.api import icms_entradas as ic
    r = _chamar(ic.cancelar_analise, int(nfe_id), ctx.db, ctx.escritorio_id)
    return {**(r if isinstance(r, dict) else {"ok": True}), "_auditoria": f"análise da NF-e {nfe_id} reaberta"}


def registrar_guia_icms(ctx, empresa: str, mes: str, guia_id: str) -> dict:
    from app.api import icms_entradas as ic
    from app.assistente.ferramentas import ErroFerramenta
    e = _emp(ctx, empresa)
    lista = _chamar(ic.listar, e.id, mes, "", "", ctx.db, ctx.escritorio_id)
    g = next((x for x in lista["guias"] if x["id"] == guia_id), None)
    if g is None:
        raise ErroFerramenta("Guia não encontrada entre as preparadas do mês. Veja as guias em icms_do_mes.")
    p = _chamar(ic.PedidoGuia, tipo=g["tipo"], mes=g["mes"], valor=g["valor"], itens=g["itens"])
    r = _chamar(ic.registrar_guia, e.id, p, _req(ctx), ctx.db, ctx.escritorio_id)
    return {**r, "tipo": g["tipo"], "valor": g["valor"], "_auditoria": f"guia {g['tipo']} {g['mes']} registrada"}


def apagar_guia_icms(ctx, guia_id: int) -> dict:
    from app.api import icms_entradas as ic
    r = _chamar(ic.apagar_guia, int(guia_id), ctx.db, ctx.escritorio_id)
    return {**(r if isinstance(r, dict) else {"ok": True}), "_auditoria": f"guia {guia_id} apagada"}


FUNCOES = {d["name"]: globals()[d["name"]] for d in DEFINICOES}
