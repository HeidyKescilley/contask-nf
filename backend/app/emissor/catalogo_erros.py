"""Catálogo dos erros de emissão já conhecidos: causa, solução, quem resolve e se o Contask já barra antes de enviar.

Serve à aba "Erros de emissão" da administração, à tela "Corrigir e reenviar" e ao assistente (explicar_erro).
Erro novo que aparecer no monitor e for entendido entra aqui, com teste.
"""
from __future__ import annotations

# quem: cliente | contador | contask | prefeitura
CATALOGO: dict[str, dict] = {
    "E0008": {
        "titulo": "Data de emissão posterior ao horário da Sefin",
        "causa": "O relógio da Sefin Nacional está alguns segundos atrás do nosso, e a DPS saiu com horário que, para ela, "
                 "ainda não chegou.",
        "solucao": "Reenvie a nota pela tela Corrigir e reenviar: o Contask já usa um horário de emissão um minuto no passado.",
        "quem": "contask", "previne": True,
    },
    "E232": {
        "titulo": "ISSNet do DF recusou o processamento",
        "causa": "Erro genérico do ISSNet ('procure a Prefeitura'). Nos casos vistos, a causa estava no cadastro da empresa "
                 "no ISSNet (inscrição municipal, atividade ou autorização para emitir por webservice).",
        "solucao": "Confira com a Secretaria de Fazenda do DF o cadastro da empresa no ISSNet (inscrição municipal, atividade "
                   "e liberação para emitir NFS-e). Depois reenvie a nota.",
        "quem": "prefeitura", "previne": False,
    },
    "EM013": {
        "titulo": "Procuração não encontrada no ISSNet",
        "causa": "O certificado usado é o da contabilidade, mas o ISSNet não encontrou procuração da empresa para ela.",
        "solucao": "Cadastre a procuração da empresa para a contabilidade no ISSNet do DF ou envie o certificado A1 da própria "
                   "empresa no Contask.",
        "quem": "contador", "previne": False,
    },
    "E0901": {
        "titulo": "Códigos do serviço não combinam",
        "causa": "O código de tributação nacional, o NBS ou o código municipal informados não formam uma combinação aceita.",
        "solucao": "Revise os códigos do serviço no cadastro (Emissor > Empresas > Serviços) com o contador responsável.",
        "quem": "contador", "previne": False,
    },
    "EM062": {
        "titulo": "Códigos do serviço não combinam (ISSNet)",
        "causa": "O ISSNet não aceita o código municipal junto com o código de tributação nacional informado.",
        "solucao": "Revise o código municipal do serviço com o contador responsável e reenvie.",
        "quem": "contador", "previne": False,
    },
    "E0235": {
        "titulo": "Endereço do tomador incompleto",
        "causa": "Para este tomador a Sefin exige o endereço completo (CEP, logradouro, número e bairro).",
        "solucao": "Complete o endereço do tomador na nota e reenvie.",
        "quem": "cliente", "previne": True,
    },
    "E0718": {
        "titulo": "Procuração não vale na homologação",
        "causa": "A produção restrita (homologação) da Sefin não reconhece procurações: só aceita o certificado da empresa.",
        "solucao": "Escolha Produção no ambiente de emissão da empresa ou cadastre o certificado A1 dela.",
        "quem": "cliente", "previne": True,
    },
    "E0714": {
        "titulo": "Assinatura recusada",
        "causa": "A assinatura digital da DPS não foi aceita (canonicalização ou certificado).",
        "solucao": "Reenvie a nota. Se repetir, avise o suporte do Contask com o número da DPS.",
        "quem": "contask", "previne": True,
    },
    "E0713": {
        "titulo": "Total aproximado de tributos recusado",
        "causa": "Empresa fora do Simples não pode informar o indicador de tributos do Simples na DPS.",
        "solucao": "Confira o regime tributário da empresa nos dados do prestador e reenvie.",
        "quem": "cliente", "previne": True,
    },
    "E0312": {
        "titulo": "Código de serviço sem alíquota no município",
        "causa": "O município emissor não publicou alíquota para o código de tributação informado.",
        "solucao": "Confira o código de tributação do serviço com o contador ou com a prefeitura.",
        "quem": "contador", "previne": False,
    },
    "E0084": {
        "titulo": "Prestador sem estabelecimento no município",
        "causa": "O CNPJ do prestador não está estabelecido no município emissor informado.",
        "solucao": "Confira o município da empresa nos dados do prestador.",
        "quem": "cliente", "previne": False,
    },
    "PENDENTE": {
        "titulo": "Sem resposta da Sefin ou do ISSNet",
        "causa": "O envio ficou sem resposta (rede ou instabilidade do fisco). O Contask confere antes de reenviar.",
        "solucao": "Use Verificar ou Reenviar na nota: o Contask consulta o fisco antes e nunca gera nota em dobro.",
        "quem": "contask", "previne": False,
    },
}

QUEM = {"cliente": "Cliente", "contador": "Contador", "contask": "Contask", "prefeitura": "Prefeitura ou fisco"}


def ajuda(codigo: str | None) -> dict | None:
    """Entrada do catálogo com o código, ou None."""
    if not codigo:
        return None
    item = CATALOGO.get(codigo.strip().upper())
    return {"codigo": codigo.strip().upper(), **item} if item else None


def ajuda_da_nota(erros: list | None) -> list[dict]:
    vistos, saida = set(), []
    for x in erros or []:
        a = ajuda(x.get("codigo"))
        if a and a["codigo"] not in vistos:
            vistos.add(a["codigo"])
            saida.append(a)
    return saida
