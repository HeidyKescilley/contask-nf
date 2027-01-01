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
    {"name": "nfe_de_saida",
     "description": "NF-e de saída importadas: notas de mercadoria que a empresa emitiu em outro sistema e foram "
                    "enviadas por XML (as emitidas pelo Contask ficam no emissor). Por período de emissão, com o link do "
                    "XML e, em dados_para_duplicar (quando pedido), destinatário, itens e frete para preparar_nfe.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}, **PERIODO,
                     "situacao": {"type": "string", "enum": ["autorizada", "cancelada"]},
                     "busca": {"type": "string", "description": "Número, chave, valor ou nome do cliente."},
                     "duplicar_id": {"type": "integer", "description": "id de uma nota da lista: traz os dados dela para duplicar."},
                     "pagina": {"type": "integer", "minimum": 1}}, ["empresa"])},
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
    {"name": "tomadores",
     "description": "Tomadores cadastrados para a emissão (nome, CPF/CNPJ, e-mail, endereço).",
     "schema": _obj({"busca": {"type": "string", "description": "Parte do nome ou do documento."}})},
    {"name": "salvar_tomador",
     "description": "Cadastra ou atualiza um tomador (pelo CPF/CNPJ). Para conferir os dados de um CNPJ, use buscar_tomador antes.",
     "schema": _obj({"documento": S, "nome": S, "email": S, "telefone": S, "inscricao_municipal": S, "cep": S,
                     "cod_municipio": {"type": "string", "description": "IBGE, 7 dígitos."}, "municipio": S, "uf": S,
                     "logradouro": S, "numero": S, "complemento": S, "bairro": S}, ["documento", "nome"])},
    {"name": "apagar_tomador",
     "description": "Apaga o cadastro de um tomador (o id vem de tomadores). Só depois do sim do usuário.",
     "schema": _obj({"tomador_id": {"type": "integer"}, "confirmado": {"type": "boolean"}}, ["tomador_id", "confirmado"])},
    {"name": "verificar_situacao_nota",
     "description": "Confere na Sefin (só leitura) e nos eventos do ADN se uma nota emitida foi cancelada ou substituída fora do Contask.",
     "schema": _obj({"nota_id": {"type": "integer", "description": "id da nota emitida (consultar_notas)."}}, ["nota_id"])},
    {"name": "reenviar_nota",
     "description": "Reenvia uma nota emitida que foi rejeitada ou ficou sem resposta, com os mesmos dados. Mostre a nota "
                    "ao usuário e só chame com confirmado=true depois do sim dele.",
     "schema": _obj({"nota_id": {"type": "integer"}, "confirmado": {"type": "boolean"}}, ["nota_id", "confirmado"])},
    {"name": "enviar_nota",
     "description": "Envia o PDF e o XML de uma nota autorizada por e-mail ou pelo WhatsApp do Contask. origem emitida: "
                    "nota emitida pelo Contask (consultar_notas); capturada: NFS-e capturada (notas_capturadas). Mostre o "
                    "destino ao usuário e só chame com confirmado=true depois do sim dele.",
     "schema": _obj({"origem": {"type": "string", "enum": ["emitida", "capturada"]}, "nota_id": {"type": "integer"},
                     "canal": {"type": "string", "enum": ["email", "whatsapp"]},
                     "para": {"type": "string", "description": "E-mails separados por vírgula ou o número de WhatsApp com DDD."},
                     "assunto": S, "mensagem": S, "confirmado": {"type": "boolean"}},
                    ["origem", "nota_id", "canal", "para", "confirmado"])},
    {"name": "notas_recorrentes",
     "description": "Notas recorrentes da empresa: dia, competência, tomador, valor, próxima emissão e a última nota.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}}, ["empresa"])},
    {"name": "criar_recorrente",
     "description": "Cria uma nota recorrente a partir de uma nota preparada com preparar_nota (rascunho_id): a nota sai "
                    "sozinha todo mês no dia escolhido. Mostre o resumo ao usuário e só chame com confirmado=true depois "
                    "do sim dele. A descrição aceita variáveis como {mes} e {ano}.",
     "schema": _obj({"rascunho_id": {"type": "integer"}, "nome": S, "dia": {"type": "integer", "minimum": 1, "maximum": 31},
                     "competencia": {"type": "string", "enum": ["atual", "anterior"]},
                     "email_enviar": {"type": "boolean", "description": "Envia a nota ao tomador por e-mail quando sair."},
                     "confirmado": {"type": "boolean"}}, ["rascunho_id", "nome", "dia", "confirmado"])},
    {"name": "pausar_recorrente",
     "description": "Pausa (ativa=false) ou retoma (ativa=true) uma nota recorrente.",
     "schema": _obj({"recorrente_id": {"type": "integer"}, "ativa": {"type": "boolean"}}, ["recorrente_id", "ativa"])},
    {"name": "apagar_recorrente",
     "description": "Apaga uma nota recorrente. Só depois do sim do usuário.",
     "schema": _obj({"recorrente_id": {"type": "integer"}, "confirmado": {"type": "boolean"}}, ["recorrente_id", "confirmado"])},
    {"name": "ambiente_de_emissao",
     "description": "Põe a empresa em produção (notas com valor fiscal) ou em homologação (teste, sem valor). Confirme com "
                    "o usuário antes; só chame com confirmado=true depois do sim dele.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}, "producao": {"type": "boolean"}, "confirmado": {"type": "boolean"}},
                    ["empresa", "producao", "confirmado"])},
    {"name": "ver_empresa",
     "description": "O cadastro da empresa: dados, certificado (sem a senha), busca, emissão e captura.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}}, ["empresa"])},
    {"name": "editar_empresa",
     "description": "Muda o cadastro da empresa: razão social, nome fantasia, apelido, UF, município, se está ativa e se "
                    "emite NFS-e. Desativar para as buscas; reativar ocupa uma vaga do plano. Confirme com o usuário antes.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}, "razao_social": S, "nome_fantasia": S, "apelido": S, "uf": S, "municipio": S,
                     "ativa": {"type": "boolean"}, "emite_nfse": {"type": "boolean"}}, ["empresa"])},
    {"name": "issnet",
     "description": "Busca no ISSNet do DF: com a empresa, a situação dela; sem, o painel de todas (o que falta para "
                    "buscar, como a inscrição no CF/DF).",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número. Vazio: todas."}})},
    {"name": "inscricao_issnet",
     "description": "Grava a inscrição no CF/DF da empresa, usada na busca das notas prestadas no ISSNet.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número da empresa."}, "inscricao": S}, ["empresa", "inscricao"])},
    {"name": "produtos_da_reforma",
     "description": "Consulta da reforma tributária pela base oficial: produto por NCM ou nome, com as classificações "
                    "(cClassTrib), reduções, Imposto Seletivo e as condições de cada benefício. É estimativa.",
     "schema": _obj({"busca": {"type": "string", "description": "NCM ou nome do produto (2 letras ou mais)."}}, ["busca"])},
    {"name": "checkups_de_fornecedores",
     "description": "Check-ups de fornecedores da conta (nota, certidão, regime), de uma empresa ou de todas.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ da empresa compradora. Vazio: todos."}})},
    {"name": "ver_checkup",
     "description": "Detalhe de um check-up de fornecedor: nota, certidão, sanções e o que falta.",
     "schema": _obj({"checkup_id": {"type": "integer"}}, ["checkup_id"])},
    {"name": "checkup_fornecedor",
     "description": "Faz o check-up de um fornecedor pelo CNPJ (dados públicos e certidão negativa). Cada certidão nova "
                    "gasta uma do plano: avise o usuário e só chame com confirmado=true depois do sim dele. Com "
                    "atualizar=true refaz um check-up existente.",
     "schema": _obj({"cnpj": S, "empresa": {"type": "string", "description": "CNPJ da empresa compradora (opcional)."},
                     "atualizar": {"type": "boolean"}, "confirmado": {"type": "boolean"}}, ["cnpj", "confirmado"])},
    {"name": "creditos_da_reforma",
     "description": "Monitor de créditos de IBS e CBS a partir das notas de entrada (prévia, é estimativa), por período.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número. Vazio: todas."}, **PERIODO})},
    {"name": "consumo_da_conta",
     "description": "Uso da conta nos últimos meses: XMLs, CNPJs, notas e certidões, com os limites do plano.",
     "schema": _obj({})},
    {"name": "primeiros_passos",
     "description": "Roteiro do teste grátis: o que já foi feito e o que falta (vazio fora do teste).",
     "schema": _obj({})},
    {"name": "definir_numero_empresa",
     "description": "Grava (ou apaga, com numero vazio) o número da empresa no escritório, o código usado nas pastas da "
                    "exportação e nas buscas. Confirme com o usuário antes.",
     "schema": _obj({"empresa": {"type": "string", "description": "CNPJ ou número atual da empresa."},
                     "numero": {"type": "string", "description": "Até 20 letras, números, ponto, hífen ou sublinhado."}},
                    ["empresa"])},
]

# Só com o escopo "configurar" do token (captura_nfe só para mudar, conferido na função)
CONFIGURACAO = {"definir_numero_empresa", "editar_empresa", "inscricao_issnet", "ambiente_de_emissao"}
# Só com o escopo "emitir": geram nota
EMISSAO = {"reenviar_nota", "criar_recorrente"}
NOMES = {d["name"] for d in DEFINICOES}


def definicoes(token) -> list[dict]:
    fora = (set() if token and token.configurar else CONFIGURACAO) | (set() if token and token.emitir else EMISSAO)
    return [d for d in DEFINICOES if d["name"] not in fora]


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


def nfe_de_saida(ctx, empresa: str, inicio: str | None = None, fim: str | None = None, situacao: str | None = None,
                 busca: str | None = None, duplicar_id: int | None = None, pagina: int = 1) -> dict:
    from app.api import saidas_nfe as sa
    from app.core.escritorios import em_teste
    e = _emp(ctx, empresa)
    if duplicar_id:
        n = _chamar(sa.obter, ctx.db, int(duplicar_id), ctx.escritorio_id)
        if n.empresa_id != e.id:
            from app.assistente.ferramentas import ErroFerramenta
            raise ErroFerramenta("Essa nota não é desta empresa.")
        return {"nota": sa.item(n), "dados_para_duplicar": _chamar(sa.copia, n.id, ctx.db, ctx.escritorio_id)}
    r = _chamar(sa.listar, e.id, q=busca or "", inicio=inicio, fim=fim, situacao=situacao or "", page=int(pagina or 1),
                db=ctx.db, esc=ctx.escritorio_id)
    if not em_teste(ctx.db, ctx.escritorio_id):  # XML só no plano contratado, como na tela
        for it in r["itens"]:
            it["link_xml"] = _link(ctx, "nfe_saida", it["id"])
    return r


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


# ---------------------------------------------------------------------------
# Emissor (tomadores, reenvio, envio da nota, recorrentes, ambiente), Empresas, ISSNet, Reforma e uso da conta
# ---------------------------------------------------------------------------

def _ok(r, auditoria: str) -> dict:
    if r is None or not isinstance(r, dict):
        r = {"ok": True} if not isinstance(r, list) else {"dados": r}
    return {**r, "_auditoria": auditoria}


def tomadores(ctx, busca: str = "") -> dict:
    from app.api.emissor import listar_tomadores
    return {"tomadores": _chamar(listar_tomadores, busca or "", ctx.db, ctx.escritorio_id)}


def salvar_tomador(ctx, documento: str, nome: str, **campos) -> dict:
    from app.api.emissor import TomadorIn, salvar_tomador as salvar
    t = _chamar(TomadorIn, documento=documento, nome=nome, **campos)
    return _ok(_chamar(salvar, t, ctx.db, ctx.escritorio_id), f"tomador salvo: {nome[:60]}")


def apagar_tomador(ctx, tomador_id: int, confirmado: bool = False) -> dict:
    from app.api.emissor import excluir_tomador
    _confirmado(confirmado)
    _chamar(excluir_tomador, int(tomador_id), ctx.db, ctx.escritorio_id)
    return {"apagado": True, "_auditoria": f"tomador {tomador_id} apagado"}


def verificar_situacao_nota(ctx, nota_id: int) -> dict:
    from app.api.emissor import verificar_situacao
    return _chamar(verificar_situacao, int(nota_id), ctx.db, ctx.escritorio_id)


def reenviar_nota(ctx, nota_id: int, confirmado: bool = False) -> dict:
    from app.api.emissor import reenviar_nota as reenviar
    _confirmado(confirmado)
    r = _chamar(reenviar, int(nota_id), None, ctx.db, ctx.escritorio_id)
    return _ok(r, f"reenvio da nota {nota_id}: {r.get('situacao') if isinstance(r, dict) else ''}")


def enviar_nota(ctx, origem: str, nota_id: int, canal: str, para: str, confirmado: bool = False,
                assunto: str | None = None, mensagem: str | None = None) -> dict:
    from app.api import emissor, notas
    _confirmado(confirmado)
    mod = emissor if origem == "emitida" else notas
    if canal == "whatsapp":
        d = _chamar(notas.EnvioWhatsappIn, para=para, mensagem=mensagem)
        r = _chamar(mod.enviar_por_whatsapp, int(nota_id), d, _req(ctx), ctx.db, ctx.escritorio_id)
    else:
        d = _chamar(notas.EnvioEmailIn, para=para, assunto=assunto, mensagem=mensagem)
        r = _chamar(mod.enviar_por_email, int(nota_id), d, _req(ctx), ctx.db, ctx.escritorio_id)
    return _ok(r, f"nota {origem} {nota_id} enviada por {canal}")


def notas_recorrentes(ctx, empresa: str) -> dict:
    from app.api.emissor_notas import listar_recorrentes
    return {"recorrentes": _chamar(listar_recorrentes, _emp(ctx, empresa).id, ctx.db, ctx.escritorio_id)}


def criar_recorrente(ctx, rascunho_id: int, nome: str, dia: int, confirmado: bool = False, competencia: str = "atual",
                     email_enviar: bool = False) -> dict:
    from app.api.emissor_notas import RecorrenteIn, criar_recorrente as criar
    from app.assistente.ferramentas import ErroFerramenta
    from app.models import IaRascunho
    _confirmado(confirmado)
    r = ctx.db.get(IaRascunho, int(rascunho_id))
    if r is None or r.escritorio_id != ctx.escritorio_id or r.tipo != "emissao" or (ctx.token and r.token_id != ctx.token.id):
        raise ErroFerramenta("Rascunho não encontrado: prepare a nota com preparar_nota antes.")
    dados = {k: v for k, v in r.dados.items() if k not in ("rascunho_id", "empresa_id", "competencia")}
    d = _chamar(RecorrenteIn, empresa_id=r.dados.get("empresa_id"), nome=nome, dia=int(dia), competencia=competencia,
                dados=dados, email_enviar=bool(email_enviar))
    out = _chamar(criar, d, _req(ctx), ctx.db, ctx.escritorio_id)
    return _ok(out, f"recorrente criada: {nome[:60]} (dia {dia})")


def pausar_recorrente(ctx, recorrente_id: int, ativa: bool) -> dict:
    from app.api.emissor_notas import _recorrente, _recorrente_out
    from app.emissor.recorrencia import calcular_proxima, hoje_brasilia
    r = _chamar(_recorrente, ctx.db, int(recorrente_id), ctx.escritorio_id)
    r.ativa = bool(ativa)
    r.proxima_em = calcular_proxima(r, hoje_brasilia()) if r.ativa else None
    ctx.db.commit()
    return _ok(_recorrente_out(ctx.db, r), f"recorrente {recorrente_id} {'retomada' if ativa else 'pausada'}")


def apagar_recorrente(ctx, recorrente_id: int, confirmado: bool = False) -> dict:
    from app.api.emissor_notas import excluir_recorrente
    _confirmado(confirmado)
    _chamar(excluir_recorrente, int(recorrente_id), ctx.db, ctx.escritorio_id)
    return {"apagada": True, "_auditoria": f"recorrente {recorrente_id} apagada"}


def ambiente_de_emissao(ctx, empresa: str, producao: bool, confirmado: bool = False) -> dict:
    from app.api.emissor import LiberacaoIn, liberar_producao
    _confirmado(confirmado)
    r = _chamar(liberar_producao, _emp(ctx, empresa).id, LiberacaoIn(liberada=bool(producao)), ctx.db, ctx.escritorio_id)
    return _ok(r, f"emissão em {'produção' if producao else 'homologação'}")


def ver_empresa(ctx, empresa: str) -> dict:
    from app.api.empresas import obter_empresa
    r = _chamar(obter_empresa, _emp(ctx, empresa).id, ctx.db, ctx.escritorio_id)
    return r.model_dump(mode="json") if hasattr(r, "model_dump") else r


def editar_empresa(ctx, empresa: str, **campos) -> dict:
    from app.api.empresas import editar_empresa as editar
    from app.schemas import EmpresaPatch
    p = _chamar(EmpresaPatch, **campos)
    r = _chamar(editar, _emp(ctx, empresa).id, p, ctx.db, ctx.escritorio_id)
    out = r.model_dump(mode="json") if hasattr(r, "model_dump") else r
    return _ok(out, "empresa editada: " + ", ".join(sorted(campos)))


def issnet(ctx, empresa: str | None = None) -> dict:
    from app.api import issnet as rota
    if empresa:
        return _chamar(rota.da_empresa, _emp(ctx, empresa).id, ctx.db, ctx.escritorio_id)
    return _chamar(rota.painel, ctx.db, ctx.escritorio_id)


def inscricao_issnet(ctx, empresa: str, inscricao: str) -> dict:
    from app.api import issnet as rota
    r = _chamar(rota.informar_inscricao, _emp(ctx, empresa).id, _chamar(rota.Inscricao, inscricao=inscricao),
                ctx.db, ctx.escritorio_id)
    return _ok(r, "inscrição no CF/DF gravada")


def _usuario(ctx):
    return _req(ctx).state.usuario


def produtos_da_reforma(ctx, busca: str) -> dict:
    from app.api.reforma import consultar_produto
    return _chamar(consultar_produto, (busca or "")[:120], _usuario(ctx))


def checkups_de_fornecedores(ctx, empresa: str | None = None) -> dict:
    from app.api.reforma import listar_checkups
    r = _chamar(listar_checkups, _emp(ctx, empresa).cnpj if empresa else None, _usuario(ctx), ctx.db)
    return r if isinstance(r, dict) else {"checkups": r}


def ver_checkup(ctx, checkup_id: int) -> dict:
    from app.api.reforma import ver_checkup as ver
    return _chamar(ver, int(checkup_id), _usuario(ctx), ctx.db)


def checkup_fornecedor(ctx, cnpj: str, confirmado: bool = False, empresa: str | None = None,
                       atualizar: bool = False) -> dict:
    import threading
    from fastapi import BackgroundTasks
    from app.api import reforma
    _confirmado(confirmado)
    tarefas = BackgroundTasks()
    u = _usuario(ctx)
    if atualizar:
        existente = next((c for c in (checkups_de_fornecedores(ctx).get("checkups") or [])
                          if str(c.get("cnpj")) == "".join(ch for ch in cnpj if ch.isdigit())), None)
        if existente is None:
            from app.assistente.ferramentas import ErroFerramenta
            raise ErroFerramenta("Não há check-up desse CNPJ para atualizar.")
        r = _chamar(reforma.atualizar_checkup, int(existente["id"]), tarefas, u, ctx.db)
    else:
        r = _chamar(reforma.novo_checkup, reforma.PedidoCheckup(cnpj=cnpj, empresa=_emp(ctx, empresa).cnpj if empresa else None), tarefas, u, ctx.db)
    for t in tarefas.tasks:  # a certidão termina em segundo plano, como na tela
        threading.Thread(target=t.func, args=t.args, kwargs=t.kwargs, daemon=True).start()
    return _ok(r, f"check-up do fornecedor {cnpj[:20]}" + (" (atualizado)" if atualizar else ""))


def creditos_da_reforma(ctx, empresa: str | None = None, inicio: str | None = None, fim: str | None = None) -> dict:
    from app.api.reforma import monitor_creditos
    eid = _emp(ctx, empresa).id if empresa else None
    return _chamar(monitor_creditos, eid, ig._data(inicio, "inicio"), ig._data(fim, "fim"), _usuario(ctx), ctx.db)


def consumo_da_conta(ctx) -> dict:
    from app.api.uso import consumo_do_plano
    return _chamar(consumo_do_plano, _req(ctx), ctx.db)


def primeiros_passos(ctx) -> dict:
    from app.api.uso import primeiros_passos as pp
    return _chamar(pp, _req(ctx), ctx.db)


FUNCOES = {d["name"]: globals()[d["name"]] for d in DEFINICOES}
