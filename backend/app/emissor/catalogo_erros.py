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
    "E0532": {
        "titulo": "Serviço 99 sem incidência de ISSQN",
        "causa": "Os serviços 99.xx.xx não têm ISSQN nem ICMS: a nota precisa sair com a tributação do ISSQN "
                 "4 - Não incidência.",
        "solucao": "O Contask já preenche 4 - Não incidência nesses códigos. Em Corrigir e reenviar, confira o campo "
                   "Tributação do ISSQN e envie de novo.",
        "quem": "contask", "previne": True,
    },
    "E0540": {
        "titulo": "Município diz que o serviço não tem incidência de ISSQN",
        "causa": "Na parametrização do município de incidência, este código de serviço é não incidente. A nota precisa sair "
                 "com a tributação do ISSQN 4 - Não incidência.",
        "solucao": "Em Corrigir e reenviar, escolha 4 - Não incidência em Tributação do ISSQN (sem ISS retido) e envie de novo.",
        "quem": "cliente", "previne": False,
    },
    "E0539": {
        "titulo": "Município diz que o serviço tem incidência de ISSQN",
        "causa": "A nota saiu como não incidência, mas na parametrização do município este código de serviço é incidente.",
        "solucao": "Em Corrigir e reenviar, escolha 1 - Operação tributável em Tributação do ISSQN e envie de novo.",
        "quem": "cliente", "previne": False,
    },
    "E0441": {
        "titulo": "Município não aceita dedução para empresa do Simples",
        "causa": "A nota trouxe dedução (por exemplo, os materiais da obra nos itens 7.02 e 7.05), mas a parametrização do "
                 "município de incidência não permite dedução neste código de serviço para ME ou EPP do Simples Nacional.",
        "solucao": "Em Corrigir e reenviar, tire os materiais da obra e envie de novo, com o ISS sobre o valor do serviço. "
                   "Depois da primeira recusa, o Contask já avisa antes de enviar para o mesmo município e código.",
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
    "E0120": {
        "titulo": "Inscrição municipal do prestador não deve ir na nota",
        "causa": "O município não registrou a inscrição da empresa no cadastro nacional (CNC). Quando é assim, a Sefin recusa a "
                 "nota que informa a inscrição.",
        "solucao": "Apague a inscrição municipal em Emissor > Empresas > Dados do prestador, salve e reenvie a nota.",
        "quem": "cliente", "previne": False,
    },
    "EM028": {
        "titulo": "Inscrição municipal do tomador incorreta",
        "causa": "A inscrição do tomador informada na nota não confere com o cadastro do ISSNet do DF.",
        "solucao": "No campo Inscrição municipal do tomador, corrija o número (CF/DF) ou apague, se ele não tiver inscrição no "
                   "DF. Com ISS retido, a inscrição é necessária.",
        "quem": "cliente", "previne": False,
    },
    "EM057": {
        "titulo": "O tomador não pode reter o ISS",
        "causa": "No ISSNet do DF só retém o ISS quem é substituto tributário e tem a inscrição (CF/DF) informada na nota.",
        "solucao": "Se o tomador for substituto tributário, preencha a inscrição municipal dele. Se não for, desmarque ISS retido "
                   "pelo tomador e reenvie.",
        "quem": "cliente", "previne": False,
    },
    "EM059": {
        "titulo": "Este tomador é obrigado a reter o ISS",
        "causa": "O tomador é substituto tributário no DF e, para este serviço, a retenção do ISS é obrigatória.",
        "solucao": "Marque ISS retido pelo tomador, confira o endereço e a inscrição municipal dele e reenvie.",
        "quem": "cliente", "previne": False,
    },
    "EM068": {
        "titulo": "CEP do imóvel não confere com o local da prestação",
        "causa": "O CEP informado para o imóvel ou a obra não existe ou é de outro município.",
        "solucao": "Em Serviço, corrija o CEP do imóvel ou o local da prestação: os dois precisam ser do mesmo município.",
        "quem": "cliente", "previne": False,
    },
    "E0903": {
        "titulo": "Falta o tipo da operação (tpOper)",
        "causa": "Os serviços 10.05, 15.09, 17.12 e 25.05 e as compras de governo exigem o tipo da operação no grupo IBS/CBS.",
        "solucao": "Em Serviço, escolha o Tipo da operação (se o serviço e o pagamento acontecem juntos ou não) e reenvie.",
        "quem": "cliente", "previne": True,
    },
    "E0904": {
        "titulo": "O tipo da operação não vale para este serviço",
        "causa": "O tipo da operação só vai em compra de governo e nos serviços 10.05, 15.09, 17.12 e 25.05.",
        "solucao": "Confira o código do serviço e a opção Compra de governo e reenvie.",
        "quem": "cliente", "previne": True,
    },
    "E0905": {
        "titulo": "Falta a nota de referência",
        "causa": "Quando o serviço e o pagamento acontecem em momentos diferentes, a segunda nota precisa citar a primeira.",
        "solucao": "Em Serviço, informe a chave da NFS-e anterior no Tipo da operação e reenvie.",
        "quem": "cliente", "previne": True,
    },
    "E0907": {
        "titulo": "Chave da nota de referência inválida",
        "causa": "A chave informada no Tipo da operação não é de uma NFS-e válida.",
        "solucao": "Copie a chave de 50 dígitos da nota anterior e reenvie.",
        "quem": "cliente", "previne": True,
    },
    "E0932": {
        "titulo": "Faltam os dados do imóvel",
        "causa": "O cIndOp escolhido é de operação com imóvel, e a nota precisa identificar o imóvel (CIB ou endereço).",
        "solucao": "Em Serviço, preencha os dados do imóvel. Se o serviço não for sobre um imóvel, escolha outro cIndOp com o "
                   "contador responsável.",
        "quem": "cliente", "previne": True,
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
