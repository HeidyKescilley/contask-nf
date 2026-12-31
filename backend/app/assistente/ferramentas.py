"""Ferramentas do assistente (chat e MCP).

Segurança (seção 3 do plano docs/assistente/PLANO_ASSISTENTE_IA.md):
- O escritório e o usuário vêm só do contexto (sessão ou token do MCP). A LLM fala em CNPJ, e o CNPJ é procurado
  dentro do escritório do contexto.
- Só valem empresas ativas, marcadas para emitir e com certificado válido (A1 próprio ou procuração). Isso vale para
  emitir, cancelar e também para consultar.
- A nota só sai com a confirmação conferida pelo servidor (emitir_nota / cancelar_nota): no chat, a última mensagem do
  usuário depois do resumo escrito pelo servidor, afirmativa pela regra fixa de confirmacao.py; no MCP, o escopo
  "emitir" ligado no token e os limites dele. O rascunho vale 10 minutos, uma vez, com os dados iguais ao resumo.
- Todo resultado de ferramenta é dado: o texto vindo de fora (nomes, descrições, mensagens do fisco) não é instrução.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    ApiEmpresa, Empresa, IaAuditoria, IaMensagem, IaRascunho, NotaEmitida, ServicoEmissor, Tomador, TokenMcp, agora,
)

VALIDADE_RASCUNHO = timedelta(minutes=10)
LIMITE_LISTA = 20


class ErroFerramenta(Exception):
    """Mensagem curta, sem detalhe interno, devolvida à LLM."""


@dataclass
class Contexto:
    db: Session
    escritorio_id: int
    usuario_id: int
    canal: str                       # chat | mcp
    conversa_id: int | None = None   # chat
    token: TokenMcp | None = None    # mcp
    base: str = ""                   # mcp: endereço do sistema, para os links assinados
    anexos: list[dict] = field(default_factory=list)       # notas autorizadas (PDF) desta resposta
    resumos: list[IaMensagem] = field(default_factory=list)  # resumos escritos pelo servidor no chat


# ---------------------------------------------------------------------------
# Formatação
# ---------------------------------------------------------------------------

def brl(v) -> str:
    v = Decimal(str(v or 0)).quantize(Decimal("0.01"))
    inteiro, _, cent = f"{v:,.2f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{cent}"


def _pct(v: Decimal) -> str:
    """1.50 -> "1,5"; 0.65 -> "0,65" (alíquota para o resumo)."""
    t = f"{Decimal(v).quantize(Decimal('0.01')):f}".rstrip("0").rstrip(".")
    return t.replace(".", ",")


def doc_fmt(d: str | None) -> str:
    d = re.sub(r"\D", "", d or "")
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d or "-"


def data_fmt(d) -> str:
    if d is None:
        return "-"
    if isinstance(d, datetime):
        d = d.replace(tzinfo=d.tzinfo or timezone.utc).astimezone(timezone(timedelta(hours=-3)))
    return d.strftime("%d/%m/%Y")


def _data(v: str | None) -> date | None:
    if not v:
        return None
    v = v.strip()
    for f in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(v, f).date()
        except ValueError:
            pass
    raise ErroFerramenta("Data inválida: use dd/mm/aaaa.")


def _iso(v) -> str | None:
    d = _data(v) if isinstance(v, str) else None
    return d.isoformat() if d else None


def _decimal(v, nome: str) -> Decimal:
    try:
        t = str(v).replace("R$", "").strip()
        if "," in t:  # formato brasileiro: 1.500,50
            t = t.replace(".", "").replace(",", ".")
        d = Decimal(t)
    except (InvalidOperation, ValueError):
        raise ErroFerramenta(f"{nome} inválido.") from None
    return d.quantize(Decimal("0.01"))


def _hash(dados: dict) -> str:
    return hashlib.sha256(json.dumps(dados, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def _utc(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


# ---------------------------------------------------------------------------
# Escopo: só empresas do escritório, ativas, emissoras e com certificado válido (próprio ou procuração)
# ---------------------------------------------------------------------------

def elegivel(db: Session, e: Empresa) -> bool:
    from app.api.emissor import certificado_emissor
    from app.core.certificados import situacao_validade
    if not (e.emite_nfse and e.ativa):
        return False
    cert = certificado_emissor(db, e)
    return cert is not None and situacao_validade(cert.validade) != "vencido"


def empresas_elegiveis(ctx: Contexto) -> list[Empresa]:
    lista = ctx.db.scalars(select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id,
                                                 Empresa.emite_nfse.is_(True), Empresa.ativa.is_(True))
                           .order_by(Empresa.razao_social))
    return [e for e in lista if elegivel(ctx.db, e)]


def _empresa(ctx: Contexto, cnpj: str | None) -> Empresa:
    cnpj = re.sub(r"\D", "", cnpj or "")
    if not cnpj:
        lista = empresas_elegiveis(ctx)
        if len(lista) == 1:
            return lista[0]
        raise ErroFerramenta("Informe o CNPJ da empresa prestadora (há mais de uma disponível)." if lista
                             else "Nenhuma empresa da conta está pronta para emitir pelo assistente.")
    e = ctx.db.scalar(select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id, Empresa.cnpj == cnpj))
    if e is None or not elegivel(ctx.db, e):
        raise ErroFerramenta("Empresa não encontrada ou não disponível para você.")
    return e


def _nota(ctx: Contexto, nota_id) -> NotaEmitida:
    try:
        n = ctx.db.get(NotaEmitida, int(nota_id))
    except (TypeError, ValueError):
        n = None
    if n is None or n.escritorio_id != ctx.escritorio_id:
        raise ErroFerramenta("Nota não encontrada.")
    e = ctx.db.get(Empresa, n.empresa_id)
    if e is None or not elegivel(ctx.db, e):
        raise ErroFerramenta("Nota não encontrada.")
    return n


def _nome(e: Empresa) -> str:
    return e.razao_social or e.nome_fantasia or e.cnpj


# ---------------------------------------------------------------------------
# Definições (JSON Schema). A descrição é para a LLM; os nomes nunca aparecem ao usuário.
# ---------------------------------------------------------------------------

def _obj(props: dict, obrig: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": obrig or [], "additionalProperties": False}


S = {"type": "string"}
CNPJ = {"type": "string", "description": "CNPJ da empresa prestadora (só números ou formatado)."}
ENDERECO = _obj({"cep": S, "cod_municipio": {"type": "string", "description": "IBGE, 7 dígitos (opcional)."},
                 "logradouro": S, "numero": S, "complemento": S, "bairro": S},
                ["cep", "logradouro", "numero", "bairro"])
OBRA = _obj({"cno": {"type": "string", "description": "Cadastro Nacional de Obras."},
             "cib": {"type": "string", "description": "Cadastro Imobiliário Brasileiro (8 caracteres)."},
             "inscricao_imobiliaria": S, "endereco": ENDERECO})
EVENTO = _obj({"nome": S, "inicio": {"type": "string", "description": "dd/mm/aaaa"},
               "fim": {"type": "string", "description": "dd/mm/aaaa"},
               "identificacao": {"type": "string", "description": "Código dado pelo município (no lugar do endereço)."},
               "endereco": ENDERECO}, ["nome", "inicio", "fim"])
IMOVEL = _obj({"cib": {"type": "string", "description": "Cadastro Imobiliário Brasileiro (8 caracteres)."},
               "inscricao_imobiliaria": S, "cod_municipio": S, "endereco": ENDERECO})

MATERIAIS = _obj({
    "valor": {"type": "number", "description": "Valor total dos materiais fornecidos pelo prestador, em reais (quando "
              "não vão os documentos)."},
    "documentos": {"type": "array", "description": "Notas dos materiais, quando o município exige (no lugar do valor "
                   "total: o valor deduzido é a soma do valor_usado).", "items": _obj({
        "tipo": {"type": "string", "enum": ["nfe", "nfse", "outro"], "description": "nfe ou nfse (pela chave) ou outro."},
        "chave": {"type": "string", "description": "Chave da NF-e (44 dígitos) ou da NFS-e (50 dígitos)."},
        "numero": {"type": "string", "description": "Só no tipo outro: número do documento."},
        "descricao": {"type": "string", "description": "Só no tipo outro: que documento é."},
        "data": {"type": "string", "description": "Data de emissão, dd/mm/aaaa."},
        "valor_total": {"type": "number", "description": "Valor do documento (vazio: igual ao usado)."},
        "valor_usado": {"type": "number", "description": "Parte dos materiais usada nesta nota."},
        "fornecedor_documento": S, "fornecedor_nome": S}, ["tipo", "data", "valor_usado"])}})

OPERACAO = _obj({
    "tipo": {"type": "string", "enum": ["1", "2", "3", "4", "5"], "description":
             "1 serviço prestado agora e pagamento depois; 2 pagamento recebido agora de serviço já prestado; 3 serviço "
             "prestado agora com pagamento já recebido; 4 pagamento recebido agora e serviço depois; 5 serviço e pagamento "
             "no mesmo momento. Pergunte ao usuário."},
    "ente_governamental": {"type": "string", "enum": ["1", "2", "3", "4"], "description":
                           "Só quando o tomador é órgão público, autarquia ou fundação pública: 1 União, 2 Estado, "
                           "3 Distrito Federal, 4 Município."},
    "notas_referenciadas": {"type": "array", "items": S, "description":
                            "Chaves (50 dígitos) das NFS-e anteriores. Obrigatório nos tipos 2 e 3."}})

DEFINICOES: list[dict] = [
    {"name": "listar_empresas", "description": "Lista as empresas da conta que podem emitir NFS-e pelo assistente.",
     "schema": _obj({})},
    {"name": "listar_servicos", "description": "Lista os serviços cadastrados de uma empresa (nome, descrição e "
                                               "códigos) e qual é o padrão. Quando houver mais de um e o usuário "
                                               "não disser qual, pergunte qual serviço usar.",
     "schema": _obj({"cnpj_prestador": CNPJ})},
    {"name": "buscar_tomador",
     "description": "Procura um tomador já usado (por CPF/CNPJ ou parte do nome). Para CNPJ novo, consulta a Receita.",
     "schema": _obj({"documento": S, "nome": S})},
    {"name": "preparar_nota",
     "description": "Monta e valida a nota (não emite). O sistema mostra o resumo ao usuário e guarda um rascunho "
                    "por 10 minutos. Alguns serviços exigem dados a mais (a validação avisa): obra na construção "
                    "civil (CNO, CIB ou endereço), evento no item 12 e no 17.10 (nome, datas e endereço) e imóvel "
                    "quando a operação é com imóvel (CIB ou endereço); e, fora do Simples ou no DF, o tipo da operação "
                    "nos serviços 10.05, 15.09, 17.12 e 25.05 e em venda para órgão público. Nos itens 7.02 e 7.05 "
                    "(obra), os materiais fornecidos pelo prestador podem sair da base do ISS (materiais): só quando o "
                    "usuário informar o valor ou as notas dos materiais. Pergunte esses dados ao usuário; nunca invente.",
     "schema": _obj({
         "cnpj_prestador": CNPJ,
         "valor": {"type": "number", "description": "Valor do serviço em reais."},
         "tomador_documento": {"type": "string", "description": "CPF ou CNPJ do tomador (vazio: sem tomador)."},
         "tomador_nome": {"type": "string", "description": "Nome do tomador (obrigatório para CPF ou tomador novo)."},
         "tomador_email": S,
         "servico_id": {"type": "integer", "description": "Serviço cadastrado (listar_servicos). Vazio: o padrão."},
         "descricao": {"type": "string", "description": "Discriminação do serviço só nesta nota. Substitui a do "
                       "serviço cadastrado e mantém os códigos dele (LC 116, NBS, cIndOp, cClassTrib). Vazio: a "
                       "descrição do cadastro."},
         "competencia": {"type": "string", "description": "dd/mm/aaaa. Vazio: hoje."},
         "desconto": {"type": "number"},
         "iss_retido": {"type": "boolean"},
         "aliquota_iss": {"type": "number", "description": "Só quando o ISS é retido pelo tomador."},
         "retencoes": {**_obj({k: {"type": "number"} for k in ("pis", "cofins", "csll", "irrf", "inss")}),
                       "description": "Alíquotas retidas em %, sobre o valor do serviço (ex.: irrf 1.5, pis 0.65). "
                                      "O sistema calcula o valor em reais. Nunca informe o valor em reais aqui."},
         "informacoes_complementares": S,
         "obra": OBRA, "evento": EVENTO, "imovel": IMOVEL, "operacao": OPERACAO, "materiais": MATERIAIS,
         "tributacao_iss": {"type": "string", "enum": ["1", "2", "3", "4"], "description":
                            "Tributação do ISSQN. Vazio: automático (99.xx.xx é 4, os demais 1). 2 imunidade (com "
                            "tipo_imunidade), 4 não incidência (quando a Sefin recusar com E0540). Só mude se o usuário "
                            "pedir ou a Sefin exigir."},
         "tipo_imunidade": {"type": "string", "enum": ["0", "1", "2", "3", "4", "5"], "description":
                            "Só com tributacao_iss 2: 0 não informado, 1 entes públicos, 2 templos, 3 partidos, "
                            "sindicatos, educação e assistência social, 4 livros e jornais, 5 fonogramas."},
     }, ["valor"])},
    {"name": "emitir_nota",
     "description": "Emite a nota preparada, só depois de o usuário confirmar o resumo em uma mensagem nova.",
     "schema": _obj({"rascunho_id": {"type": "integer", "description": "Rascunho devolvido por preparar_nota."}})},
    {"name": "consultar_notas",
     "description": "Lista as notas emitidas pelo Contask NF, das mais recentes para as mais antigas (a primeira é a "
                    "última emitida, a segunda é a penúltima).",
     "schema": _obj({"cnpj_prestador": CNPJ, "situacao": {"type": "string", "enum": [
         "autorizada", "rejeitada", "pendente", "cancelada"]}, "desde": S, "ate": S, "tomador": S,
         "numero_nfse": {"type": "string", "description": "Número da NFS-e (ex.: 2)."}})},
    {"name": "ver_nota",
     "description": "Detalhes de uma nota emitida pelo Contask NF. O campo repetir traz os dados para emitir uma "
                    "nota igual: passe-os a preparar_nota, mudando só o que o usuário pedir.",
     "schema": _obj({"nota_id": {"type": "integer"}}, ["nota_id"])},
    {"name": "preparar_cancelamento",
     "description": "Confere se a nota pode ser cancelada e mostra o resumo ao usuário (não cancela).",
     "schema": _obj({"nota_id": {"type": "integer"},
                     "motivo": {"type": "string", "enum": ["1", "2", "9"],
                                "description": "1 erro na emissão, 2 serviço não prestado, 9 outros."},
                     "justificativa": {"type": "string", "description": "De 15 a 255 caracteres."}},
                    ["nota_id", "motivo", "justificativa"])},
    {"name": "cancelar_nota",
     "description": "Cancela a nota preparada, só depois de o usuário confirmar o resumo em uma mensagem nova.",
     "schema": _obj({"rascunho_id": {"type": "integer"}})},
    {"name": "explicar_erro", "description": "Explica um código de rejeição da Sefin ou do ISSNet e a solução.",
     "schema": _obj({"codigo": S, "nota_id": {"type": "integer"}})},
    {"name": "consulta_tributaria",
     "description": "Consulta tributária (só leitura), a mesma da tela: para um serviço (texto, item da LC 116, "
                    "código de tributação nacional ou NBS), os códigos da reforma (NBS, cIndOp, cClassTrib) e as "
                    "alíquotas de IBS e CBS do ano e do seguinte; e as retenções na fonte (IRRF, PIS, COFINS, CSLL, "
                    "INSS, ISS). Mostre como referência das tabelas oficiais; a decisão final é do contador.",
     "schema": _obj({"servico": {"type": "string", "description": "Ex.: contabilidade, 17.19, 171901, 1.1302.21.00."},
                     "tipo": {"type": "string", "enum": ["reforma", "retencoes", "ambos"],
                              "description": "O que consultar. Vazio: ambos."},
                     "valor": {"type": "number", "description": "Valor do serviço, para calcular as retenções."},
                     "simples": {"type": "boolean", "description": "Prestador do Simples Nacional (muda as retenções)."}},
                    ["servico"])},
]

SERVICO_NOVO = _obj({
    "nome": {"type": "string", "description": "Nome curto para escolher numa lista (ex.: Exame e consulta). Não vai na nota."},
    "descricao": {"type": "string", "description": "Descrição do serviço (vai na nota)."},
    "ctribnac": {"type": "string", "description": "Código de tributação nacional, 6 dígitos (buscar_codigo_servico)."},
    "cnbs": {"type": "string", "description": "NBS, 9 dígitos (sugestões do Anexo VIII em buscar_codigo_servico)."},
    "cindop": {"type": "string", "description": "Indicador da operação IBS/CBS. Obrigatório fora do Simples."},
    "cclasstrib": {"type": "string", "description": "Classificação tributária IBS/CBS. Obrigatório fora do Simples."},
    "ctribmun": {"type": "string", "description": "Código municipal (só se o usuário informar; no DF, o do ISSNet)."},
}, ["descricao", "ctribnac", "cnbs"])

DEFINICOES += [
    {"name": "empresas_para_configurar",
     "description": "Empresas da conta (ativas) com a situação do emissor: se emite, se está pronta, certificado, "
                    "configuração, serviços e pendências. Use para configurar uma empresa já cadastrada.",
     "schema": _obj({"busca": {"type": "string", "description": "Parte do nome ou do CNPJ."}})},
    {"name": "consultar_cnpj",
     "description": "Para uma empresa da conta, mostra a situação do emissor. Para CNPJ novo, os dados da Receita "
                    "(razão social, município, Simples/MEI) e se a conta pode cadastrá-la.",
     "schema": _obj({"cnpj": S}, ["cnpj"])},
    {"name": "buscar_codigo_servico",
     "description": "Tabelas oficiais da NFS-e: busca o código de tributação nacional pelo texto e, para um código, "
                    "as NBS, cIndOp e cClassTrib sugeridos (Anexo VIII). Mostre as opções ao usuário e deixe ele "
                    "escolher; não decida o código sozinho.",
     "schema": _obj({"texto": {"type": "string", "description": "Ex.: contabilidade, consultoria, reforma."},
                     "ctribnac": {"type": "string", "description": "Código escolhido (ex.: 17.19.01)."}})},
    {"name": "preparar_configuracao",
     "description": "Confere e mostra ao usuário o resumo para cadastrar (CNPJ novo, pela procuração da "
                    "contabilidade) ou configurar uma empresa para emitir: regime, município, inscrição municipal, "
                    "série, próximo número e serviços. Não grava. Campo vazio mantém o valor atual (empresa nova: "
                    "dados da Receita). Nunca peça certificado nem senha: o A1 só é enviado pela tela Empresas.",
     "schema": _obj({
         "cnpj": S,
         "regime_tributario": {"type": "string", "enum": ["simples", "presumido", "real"]},
         "enquadramento_simples": {"type": "string", "enum": ["me_epp", "mei"]},
         "apuracao_simples": {"type": "string", "enum": ["1", "2", "3"], "description":
                              "ME/EPP: 1 federais e municipal pelo Simples (padrão); 2 ISS fora do Simples; 3 os dois fora."},
         "regime_especial": {"type": "string", "enum": ["0", "1", "2", "3", "4", "5", "6", "9"], "description":
                             "0 nenhum (padrão), 1 cooperativa, 2 estimativa, 3 ME municipal, 4 notário, 5 autônomo, "
                             "6 sociedade de profissionais, 9 outros."},
         "inscricao_municipal": {"type": "string", "description": "Só se o usuário informar."},
         "cod_municipio": {"type": "string", "description": "IBGE, 7 dígitos. Vazio: o do cadastro da empresa."},
         "serie": {"type": "string", "description": "Série da DPS (1 a 49999). Vazio: 1 ou a atual."},
         "proximo_numero": {"type": "integer", "description": "Próximo número da DPS. Vazio: 1 ou o atual."},
         "servicos": {"type": "array", "items": SERVICO_NOVO, "description": "Serviços a cadastrar (até 5)."},
     }, ["cnpj"])},
    {"name": "salvar_configuracao",
     "description": "Grava a configuração preparada, só depois de o usuário confirmar o resumo em uma mensagem nova.",
     "schema": _obj({"rascunho_id": {"type": "integer", "description": "Rascunho devolvido por preparar_configuracao."}})},
]

ESCRITA = {"emitir_nota", "cancelar_nota", "emitir_nfe", "cancelar_nfe"}
CONFIGURACAO = {"salvar_configuracao"}


def _todas() -> list[dict]:
    from app.assistente import nfe
    return DEFINICOES + nfe.DEFINICOES


def definicoes(canal: str, token: TokenMcp | None = None) -> list[dict]:
    """No MCP, emitir e cancelar só aparecem com o escopo "emitir" e salvar a configuração com o "configurar"."""
    if canal != "mcp":
        return _todas()
    from app.assistente import escritorio
    fora = (set() if token and token.emitir else ESCRITA) | (set() if token and token.configurar else CONFIGURACAO)
    return [d for d in _todas() if d["name"] not in fora] + escritorio.definicoes(token)


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------

def executar(ctx: Contexto, nome: str, args: dict) -> dict:
    """Roda a ferramenta e registra na auditoria. Erros previstos voltam como {"erro": ...}."""
    funcs = {"listar_empresas": listar_empresas, "listar_servicos": listar_servicos, "buscar_tomador": buscar_tomador,
             "preparar_nota": preparar_nota, "emitir_nota": emitir_nota, "consultar_notas": consultar_notas,
             "ver_nota": ver_nota, "preparar_cancelamento": preparar_cancelamento, "cancelar_nota": cancelar_nota,
             "explicar_erro": explicar_erro, "consulta_tributaria": consulta_tributaria}
    from app.assistente import configurar
    funcs.update({n: getattr(configurar, n) for n in ("empresas_para_configurar", "consultar_cnpj",
                                                      "buscar_codigo_servico", "preparar_configuracao",
                                                      "salvar_configuracao")})
    from app.assistente import nfe
    funcs.update(nfe.FUNCOES)
    if ctx.canal == "mcp":
        from app.assistente import escritorio
        funcs.update(escritorio.FUNCOES)
    f = funcs.get(nome)
    nota_id = None
    if f is None or nome not in {d["name"] for d in definicoes(ctx.canal, ctx.token)}:
        res, resultado = {"erro": "Ferramenta indisponível."}, "indisponivel"
    elif args.get("_invalido"):
        res, resultado = {"erro": "Argumentos inválidos."}, "argumentos inválidos"
    else:
        try:
            res = f(ctx, **{k: v for k, v in (args or {}).items() if v is not None})
            resultado = res.pop("_auditoria", "ok")
            nota_id = res.get("nota_id")
        except ErroFerramenta as ex:
            res, resultado = {"erro": str(ex)}, f"recusado: {ex}"
        except TypeError:
            ctx.db.rollback()
            res, resultado = {"erro": "Argumentos inválidos."}, "argumentos inválidos"
    try:
        ctx.db.add(IaAuditoria(escritorio_id=ctx.escritorio_id, usuario_id=ctx.usuario_id, canal=ctx.canal,
                               conversa_id=ctx.conversa_id, token_id=ctx.token.id if ctx.token else None,
                               ferramenta=nome[:40], entrada=_resumo_entrada(args), resultado=str(resultado)[:300],
                               nota_id=nota_id if isinstance(nota_id, int) else None))
        ctx.db.commit()
    except Exception:  # noqa: BLE001
        ctx.db.rollback()
    return res


def _resumo_entrada(args: dict) -> dict:
    """Entrada da auditoria sem texto longo (descrição e informações ficam só com o tamanho)."""
    def curto(v):
        if isinstance(v, str) and len(v) > 60:
            return f"<{len(v)} caracteres>"
        if isinstance(v, dict):
            return {k: curto(x) for k, x in v.items()}
        if isinstance(v, list):
            return [curto(x) for x in v[:20]] + ([f"<mais {len(v) - 20}>"] if len(v) > 20 else [])
        return v
    return {k: curto(v) for k, v in (args or {}).items()}


def listar_empresas(ctx: Contexto) -> dict:
    from app.api.emissor import config_prestador, emite_por_procuracao, certificado_emissor
    from app.emissor import motor
    saida = []
    for e in empresas_elegiveis(ctx):
        cfg = config_prestador(ctx.db, e)
        cert = certificado_emissor(ctx.db, e)
        saida.append({
            "cnpj": doc_fmt(e.cnpj), "nome": _nome(e), "nome_fantasia": e.nome_fantasia,
            "ambiente": "produção (com valor fiscal)" if motor.ambiente(cfg) == 1 else "homologação (sem valor fiscal)",
            "canal": motor.nome_canal(motor.canal(cfg)),
            "certificado": "procuração" if emite_por_procuracao(ctx.db, e) else "próprio",
            "certificado_validade": data_fmt(cert.validade) if cert else None,
        })
    ctx.db.rollback()  # config_prestador pode criar a configuração em memória
    return {"empresas": saida}


def listar_servicos(ctx: Contexto, cnpj_prestador: str | None = None) -> dict:
    from app.emissor.tabelas import formatar_ctribnac
    e = _empresa(ctx, cnpj_prestador)
    pad = ctx.db.get(ApiEmpresa, e.id)
    lista = ctx.db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == e.id,
                                                        ServicoEmissor.ativo.is_(True)).order_by(ServicoEmissor.descricao))
    from app.api.emissor import rotulo_servico
    servs = sorted(lista, key=lambda s: rotulo_servico(s).lower())
    padrao = pad.servico_id if pad and pad.servico_id else (servs[0].id if len(servs) == 1 else None)
    return {"empresa": _nome(e), "servicos": [
        {"servico_id": s.id, "nome": rotulo_servico(s), "descricao": s.descricao[:300],
         "codigo": formatar_ctribnac(s.ctribnac), "nbs": s.cnbs, "cindop": s.cindop, "cclasstrib": s.cclasstrib,
         "padrao": s.id == padrao} for s in servs]}


def buscar_tomador(ctx: Contexto, documento: str | None = None, nome: str | None = None) -> dict:
    doc = re.sub(r"\D", "", documento or "")
    if doc:
        t = ctx.db.scalar(select(Tomador).where(Tomador.escritorio_id == ctx.escritorio_id, Tomador.documento == doc))
        if t is not None:
            return {"tomadores": [_tomador_out(t)]}
        if len(doc) == 14:
            from app.api.emissor import tomador_da_brasilapi
            from app.core import brasilapi
            try:
                d = tomador_da_brasilapi(brasilapi.consultar(doc)["bruto"])
            except Exception:  # noqa: BLE001
                return {"tomadores": [], "aviso": "Tomador novo e a consulta à Receita falhou: peça o nome."}
            return {"tomadores": [], "receita": {"documento": doc_fmt(doc), "nome": d.get("nome"),
                                                 "municipio": d.get("municipio"), "uf": d.get("uf")}}
        return {"tomadores": [], "aviso": "Tomador não encontrado. Para CPF, peça o nome."}
    if nome and len(nome.strip()) >= 3:
        lista = ctx.db.scalars(select(Tomador).where(Tomador.escritorio_id == ctx.escritorio_id,
                                                     Tomador.nome.ilike(f"%{nome.strip()[:60]}%")).limit(5))
        return {"tomadores": [_tomador_out(t) for t in lista]}
    raise ErroFerramenta("Informe o CPF/CNPJ ou parte do nome do tomador (3 letras ou mais).")


def _tomador_out(t: Tomador) -> dict:
    return {"documento": doc_fmt(t.documento) if not t.documento.startswith("EX") else "exterior", "nome": t.nome,
            "municipio": t.municipio, "uf": t.uf, "email": t.email,
            "situacao_icms": {"1": "contribuinte", "2": "isento", "9": "não contribuinte"}.get(t.indicador_ie or ""),
            "inscricao_estadual": t.inscricao_estadual,
            "endereco_completo": bool(t.cep and t.cod_municipio and t.logradouro and t.bairro)}


def _servico(ctx: Contexto, e: Empresa, servico_id) -> ServicoEmissor:
    if servico_id:
        s = ctx.db.get(ServicoEmissor, int(servico_id))
        if s is None or s.empresa_id != e.id or not s.ativo:
            raise ErroFerramenta("Serviço não encontrado nesta empresa.")
        return s
    pad = ctx.db.get(ApiEmpresa, e.id)
    if pad and pad.servico_id:
        s = ctx.db.get(ServicoEmissor, pad.servico_id)
        if s is not None and s.ativo:
            return s
    servs = list(ctx.db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == e.id,
                                                             ServicoEmissor.ativo.is_(True)).limit(2)))
    if len(servs) == 1:
        return servs[0]
    raise ErroFerramenta("A empresa tem mais de um serviço: pergunte qual usar (listar_servicos)." if servs
                         else "A empresa não tem serviço cadastrado: cadastre em Emissor > Empresas.")


def preparar_nota(ctx: Contexto, valor, cnpj_prestador: str | None = None, tomador_documento: str | None = None,
                  tomador_nome: str | None = None, tomador_email: str | None = None, servico_id=None,
                  descricao: str | None = None, competencia: str | None = None, desconto=None, iss_retido: bool = False,
                  aliquota_iss=None, retencoes: dict | None = None, informacoes_complementares: str | None = None,
                  obra: dict | None = None, evento: dict | None = None, imovel: dict | None = None, operacao: dict | None = None,
                  tributacao_iss: str | None = None, tipo_imunidade: str | None = None,
                  materiais: dict | None = None) -> dict:
    from app.api.emissor import EmissaoIn, _entrada
    from app.api.publica import TomadorApiIn, _tomador
    from app.emissor import validacao
    from app.emissor.envio_mensal import hoje
    db = ctx.db
    e = _empresa(ctx, cnpj_prestador)
    s = _servico(ctx, e, servico_id)
    v = _decimal(valor, "Valor")
    if v <= 0:
        raise ErroFerramenta("O valor precisa ser maior que zero.")
    tomador = None
    if tomador_documento or tomador_nome:
        try:
            t = _tomador(db, ctx.escritorio_id, TomadorApiIn(documento=tomador_documento, nome=tomador_nome,
                                                              email=tomador_email))
        except HTTPException as ex:
            raise ErroFerramenta(str(ex.detail)) from None
        except ValueError as ex:
            raise ErroFerramenta(f"Dados do tomador inválidos: {ex}") from None
        tomador = t.model_dump(mode="json") if t is not None else None
    r = {}
    for k, x in (retencoes or {}).items():
        a = _decimal(x, f"Alíquota de {k.upper()}") if x else None
        if not a:
            continue
        if a < 0 or a > 100:
            raise ErroFerramenta(f"Alíquota de {k.upper()} deve ficar entre 0 e 100 (é um percentual).")
        r[k] = (v * a / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    dados = {
        "empresa_id": e.id, "servico_id": s.id, "descricao": (descricao or "").strip() or s.descricao,
        "competencia": (_data(competencia) or hoje()).isoformat(), "valor": str(v),
        "desconto": str(_decimal(desconto, "Desconto")) if desconto else "0", "tomador": tomador,
        "iss_retido": bool(iss_retido), "aliquota_iss": str(_decimal(aliquota_iss, "Alíquota")) if aliquota_iss else None,
        "ret_pis": str(r.get("pis", 0)), "ret_cofins": str(r.get("cofins", 0)), "ret_csll": str(r.get("csll", 0)),
        "ret_irrf": str(r.get("irrf", 0)), "ret_cp": str(r.get("inss", 0)),
        "info_complementar": (informacoes_complementares or "").strip() or None,
    }
    if tributacao_iss:
        dados["tributacao_iss"] = str(tributacao_iss)
        if str(tributacao_iss) == "2" and tipo_imunidade is not None:
            dados["tipo_imunidade"] = str(tipo_imunidade)
    if evento:
        evento = {**evento, "inicio": _iso(evento.get("inicio")), "fim": _iso(evento.get("fim"))}
    from app.emissor import especiais
    pedidos = especiais.grupos(s.ctribnac, s.cindop)  # os que o código não pede não vão à nota nem ao resumo
    for nome, g in (("obra", obra), ("evento", evento), ("imovel", imovel)):
        if g and nome in pedidos:
            dados[nome] = g
    if materiais and especiais.aceita_materiais(s.ctribnac):
        docs = [{**d, "data": _iso(d.get("data"))} for d in materiais.get("documentos") or []]
        dados["materiais"] = {"valor": str(_decimal(materiais["valor"], "Valor dos materiais"))
                              if materiais.get("valor") and not docs else None,
                              "documentos": [{k: (str(v) if isinstance(v, (int, float)) else v) for k, v in d.items()}
                                             for d in docs]}
    from app.emissor.lote import leva_ibscbs
    if operacao and leva_ibscbs(db, e) and especiais.pede_operacao(s.ctribnac, operacao.get("ente_governamental")):
        dados["operacao"] = operacao
    try:
        ent = _entrada(EmissaoIn(**dados))
    except HTTPException as ex:
        raise ErroFerramenta(str(ex.detail)) from None
    except ValueError as ex:
        raise ErroFerramenta(f"Dados inválidos: {ex}") from None
    res = validacao.validar(db, ctx.escritorio_id, ent, consultar_municipio=False)
    erros = [i["detalhe"] for i in res["itens"] if i["situacao"] == "erro"]
    if erros:
        return {"pronta": False, "problemas": erros, "_auditoria": "nota com problemas"}
    texto = resumo_emissao(db, e, s, dados, res.get("ambiente"), res.get("canal"), ctx.canal)
    ja = _ja_confirmado(ctx, "emissao", dados)
    if ja is not None:
        return {"pronta": True, "rascunho_id": ja.id, "ja_confirmado": True, "_auditoria": f"rascunho {ja.id} (já confirmado)",
                "instrucao": "O usuário já confirmou exatamente este resumo. Chame emitir_nota agora, sem preparar de novo."}
    rascunho = _novo_rascunho(ctx, "emissao", dados, v)
    _mostrar_resumo(ctx, rascunho, texto)
    saida = {"pronta": True, "rascunho_id": rascunho.id, "resumo": texto,
             "_auditoria": f"rascunho {rascunho.id}"}
    if ctx.canal == "chat":
        saida["instrucao"] = "O resumo já foi mostrado ao usuário. Peça que confira e responda sim para emitir."
    return saida


def resumo_emissao(db: Session, e: Empresa, s: ServicoEmissor, d: dict, ambiente: int | None, canal: str | None,
                   canal_conversa: str) -> str:
    from app.emissor import motor
    from app.emissor.tabelas import formatar_ctribnac
    t = d.get("tomador")
    linhas = ["Confira a nota antes de emitir:",
              f"Prestador: {_nome(e)} (CNPJ {doc_fmt(e.cnpj)})",
              f"Tomador: {t['nome']} ({doc_fmt(t.get('documento'))})" if t else "Tomador: não identificado",
              f"Serviço: {formatar_ctribnac(s.ctribnac)}, {(d['descricao'] or '')[:200]}",
              f"Competência: {data_fmt(date.fromisoformat(d['competencia']))}",
              f"Valor do serviço: {brl(d['valor'])}"]
    linhas += _linhas_especiais(d)
    from app.emissor.dps import TIPOS_IMUNIDADE, TRIB_ISSQN, trib_issqn_padrao
    trib = d.get("tributacao_iss") or trib_issqn_padrao(s.ctribnac)
    if trib != "1":
        extra = f" ({TIPOS_IMUNIDADE.get(d.get('tipo_imunidade') or '', 'tipo não informado')})" if trib == "2" else ""
        linhas.append(f"Tributação do ISSQN: {TRIB_ISSQN[trib]}{extra}")
    if Decimal(d["desconto"] or 0):
        linhas.append(f"Desconto: {brl(d['desconto'])}")
    # Retenções sempre aparecem no resumo (também quando não há nenhuma), com alíquota e valor, e o líquido
    base = Decimal(d["valor"] or 0)
    desconto = Decimal(d["desconto"] or 0)
    ret = [f"{n} {_pct(Decimal(d[k]) / base * 100)}% = {brl(d[k])}" if base else f"{n} {brl(d[k])}"
           for n, k in (("PIS", "ret_pis"), ("COFINS", "ret_cofins"), ("CSLL", "ret_csll"),
                        ("IRRF", "ret_irrf"), ("INSS", "ret_cp")) if Decimal(d[k] or 0)]
    retido = sum((Decimal(d[k] or 0) for k in ("ret_pis", "ret_cofins", "ret_csll", "ret_irrf", "ret_cp")), Decimal("0"))
    materiais = _valor_materiais(d)
    if materiais:
        linhas.append(f"Materiais (fora da base do ISS): {brl(materiais)}")
        linhas.append(f"Base do ISS: {brl(base - desconto - materiais)}")
    if d["iss_retido"]:
        if d.get("aliquota_iss"):
            aliq = Decimal(str(d["aliquota_iss"]))
            iss = ((base - desconto - materiais) * aliq / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ret.append(f"ISS {_pct(aliq)}% = {brl(iss)}")
            retido += iss
        else:
            ret.append("ISS retido pelo tomador (alíquota do cadastro do serviço)")
    linhas.append("Retenções: " + (", ".join(ret) if ret else "nenhuma"))
    if retido:
        linhas.append(f"Valor líquido: {brl(base - desconto - retido)}")
    linhas.append("Ambiente: " + ("Produção (nota com valor fiscal)" if ambiente == 1
                                  else "Homologação (sem valor fiscal)"))
    linhas.append("Emitida por: " + motor.nome_canal(canal))
    if canal_conversa == "chat":
        linhas.append('Para emitir, responda "sim". Para mudar algo, diga o que mudar.')
    return "\n".join(linhas)


def _valor_materiais(d: dict) -> Decimal:
    m = d.get("materiais") or {}
    docs = m.get("documentos") or []
    if docs:
        return sum((Decimal(str(x.get("valor_usado") or 0)) for x in docs), Decimal("0"))
    return Decimal(str(m.get("valor") or 0))


def _end_txt(e: dict | None) -> str:
    if not e:
        return ""
    cep = re.sub(r"\D", "", e.get("cep") or "")
    partes = [e.get("logradouro"), e.get("numero"), e.get("complemento"), e.get("bairro"),
              f"CEP {cep[:5]}-{cep[5:]}" if len(cep) == 8 else None]
    return ", ".join(str(p).strip() for p in partes if p and str(p).strip())


def _linhas_especiais(d: dict) -> list[str]:
    """Obra, evento e imóvel no resumo (só os que o código pede chegam à nota)."""
    linhas = []
    if o := d.get("obra"):
        ident = (f"CNO {o['cno']}" if o.get("cno") else f"CIB {o['cib']}" if o.get("cib") else _end_txt(o.get("endereco")))
        linhas.append(f"Obra: {ident}")
    if v := d.get("evento"):
        datas = " a ".join(data_fmt(date.fromisoformat(x)) for x in (v.get("inicio"), v.get("fim")) if x)
        local = _end_txt(v.get("endereco")) or (f"identificação {v['identificacao']}" if v.get("identificacao") else "")
        linhas.append(f"Evento: {v.get('nome')}, {datas}" + (f", {local}" if local else ""))
    if i := d.get("imovel"):
        linhas.append("Imóvel: " + (f"CIB {i['cib']}" if i.get("cib") else _end_txt(i.get("endereco"))))
    if op := d.get("operacao"):
        from app.emissor.especiais import ENTES_GOVERNAMENTAIS, TIPOS_OPERACAO
        if op.get("ente_governamental"):
            linhas.append(f"Compra de governo: {ENTES_GOVERNAMENTAIS.get(op['ente_governamental'], '-')}")
        linhas.append(f"Tipo da operação: {TIPOS_OPERACAO.get(op.get('tipo') or '', 'não informado')}")
        if op.get("notas_referenciadas"):
            linhas.append("Notas de referência: " + ", ".join(op["notas_referenciadas"]))
    return linhas


def _novo_rascunho(ctx: Contexto, tipo: str, dados: dict, valor: Decimal | None) -> IaRascunho:
    db = ctx.db
    # Rascunhos anteriores do mesmo tipo nesta conversa (ou token) deixam de valer
    cond = (IaRascunho.conversa_id == ctx.conversa_id) if ctx.canal == "chat" else (IaRascunho.token_id == ctx.token.id)
    for r in db.scalars(select(IaRascunho).where(cond, IaRascunho.usado_em.is_(None))):
        r.usado_em = agora()
    r = IaRascunho(escritorio_id=ctx.escritorio_id, usuario_id=ctx.usuario_id, tipo=tipo, dados=dados,
                   hash=_hash(dados), valor=valor,
                   conversa_id=ctx.conversa_id if ctx.canal == "chat" else None,
                   token_id=ctx.token.id if ctx.token else None)
    db.add(r)
    db.commit()
    return r


def _ja_confirmado(ctx: Contexto, tipo: str, dados: dict) -> IaRascunho | None:
    """No chat: o rascunho pendente com os mesmos dados que o usuário acabou de confirmar. A LLM às vezes prepara de
    novo depois do "sim"; sem isso, um resumo novo apareceria e o "sim" não valeria (a pessoa confirmaria de novo)."""
    if ctx.canal != "chat":
        return None
    try:
        r = _rascunho_confirmado(ctx, tipo, None, marcar=False)
    except ErroFerramenta:
        return None
    return r if r.hash == _hash(dados) else None


def _mostrar_resumo(ctx: Contexto, r: IaRascunho, texto: str) -> None:
    """No chat, o próprio servidor escreve o resumo na conversa (não é a LLM quem monta)."""
    if ctx.canal != "chat":
        return
    m = IaMensagem(conversa_id=ctx.conversa_id, papel="resumo", texto=texto,
                   dados={"rascunho_id": r.id, "tipo": r.tipo})
    ctx.db.add(m)
    ctx.db.flush()
    r.resumo_id = m.id
    ctx.db.commit()
    ctx.resumos.append(m)


def _rascunho_confirmado(ctx: Contexto, tipo: str, rascunho_id, marcar: bool = True) -> IaRascunho:
    """A trava: o rascunho certo, dentro do prazo, com os dados iguais e confirmado pelo usuário."""
    db = ctx.db
    if ctx.canal == "chat":
        r = db.scalar(select(IaRascunho).where(IaRascunho.conversa_id == ctx.conversa_id, IaRascunho.tipo == tipo)
                      .order_by(IaRascunho.id.desc()))
    else:
        try:
            r = db.get(IaRascunho, int(rascunho_id)) if rascunho_id is not None else None
        except (TypeError, ValueError):
            r = None
        if r is not None and (ctx.token is None or r.token_id != ctx.token.id or r.tipo != tipo):
            r = None
    if r is None or r.escritorio_id != ctx.escritorio_id or r.usuario_id != ctx.usuario_id:
        raise ErroFerramenta("Não há nada preparado para confirmar. Prepare de novo.")
    if r.usado_em is not None:
        raise ErroFerramenta("Este rascunho já foi usado ou foi substituído. Prepare de novo.")
    if agora() - _utc(r.criado_em) > VALIDADE_RASCUNHO:
        raise ErroFerramenta("O rascunho venceu (10 minutos). Prepare de novo.")
    if _hash(r.dados) != r.hash:
        raise ErroFerramenta("Os dados mudaram depois do resumo. Prepare de novo.")
    if ctx.canal == "chat":
        from app.assistente.confirmacao import eh_confirmacao
        ultima = db.scalar(select(IaMensagem).where(IaMensagem.conversa_id == ctx.conversa_id,
                                                    IaMensagem.papel == "usuario").order_by(IaMensagem.id.desc()))
        if r.resumo_id is None or ultima is None or ultima.id < r.resumo_id or not eh_confirmacao(ultima.texto, tipo):
            raise ErroFerramenta("Falta a confirmação do usuário. Peça que ele confira o resumo e responda sim.")
    else:
        t = ctx.token
        if tipo == "configuracao":
            if t is None or not t.configurar:
                raise ErroFerramenta("Este token não pode configurar empresas. Ligue o escopo no perfil do Contask NF.")
        elif t is None or not t.emitir:
            raise ErroFerramenta("Este token não pode emitir nem cancelar. Ligue o escopo no perfil do Contask NF.")
        if tipo in ("emissao", "nfe_emissao"):
            if r.valor is not None and Decimal(r.valor) > Decimal(t.valor_maximo):
                raise ErroFerramenta(f"O valor passa do máximo por nota deste token ({brl(t.valor_maximo)}).")
            from app.emissor.dps import BRASILIA
            inicio = datetime.now(BRASILIA).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
            feitas = db.scalar(select(func.count()).select_from(IaRascunho).where(
                IaRascunho.token_id == t.id,
                or_(and_(IaRascunho.tipo == "emissao", IaRascunho.nota_id.is_not(None)),
                    IaRascunho.tipo == "nfe_feita"),
                IaRascunho.usado_em >= inicio)) or 0
            if feitas >= t.limite_dia:
                raise ErroFerramenta(f"Limite de {t.limite_dia} notas por dia deste token atingido.")
    if marcar:
        r.usado_em = agora()  # um "sim" vale para um rascunho só
        db.commit()
    return r


def _nota_out(db: Session, n: NotaEmitida) -> dict:
    from app.emissor.catalogo_erros import ajuda, ajuda_da_nota
    e = db.get(Empresa, n.empresa_id)
    t = n.tomador or {}
    saida = {
        "nota_id": n.id, "situacao": n.situacao, "numero_nfse": n.numero_nfse, "chave_acesso": n.chave,
        "prestador": _nome(e) if e else None, "tomador": t.get("nome"),
        "valor": brl(n.valor_servico), "valor_liquido": brl(n.valor_liquido) if n.valor_liquido is not None else None,
        "competencia": data_fmt(n.competencia), "emitida_em": data_fmt(n.autorizado_em or n.criado_em),
        "ambiente": "produção" if n.ambiente == 1 else "homologação", "pdf_disponivel": bool(n.xml_nfse_path),
    }
    if n.situacao in ("rejeitada", "pendente"):
        saida["mensagem_do_fisco"] = (n.mensagem or "")[:500]
        saida["solucao"] = [{"codigo": a["codigo"], "causa": a["causa"], "solucao": a["solucao"]}
                            for a in ([ajuda("PENDENTE")] if n.situacao == "pendente" else ajuda_da_nota(n.erros))]
    if n.situacao == "cancelada":
        saida["cancelada_em"] = data_fmt(n.cancelado_em)
    saida["repetir"] = _repetir(db, n, e)
    return saida


def _info_usuario(db: Session, n: NotaEmitida) -> str | None:
    """Só o texto que a pessoa escreveu: os textos legais e o fixo da empresa entram de novo na emissão."""
    from app.emissor import textos
    from app.models import EmissorEmpresa
    cfg = db.get(EmissorEmpresa, n.empresa_id)
    return textos.separar(n.info_complementar, cfg.texto_fixo if cfg else None)[0] or None


def _sem_vazios(g: dict | None) -> dict | None:
    if not g:
        return None
    return {k: (_sem_vazios(v) if isinstance(v, dict) else v) for k, v in g.items() if v not in (None, "")}


def _repetir(db: Session, n: NotaEmitida, e: Empresa | None) -> dict:
    """Argumentos de preparar_nota para emitir uma nota igual (a competência fica a de hoje, salvo pedido)."""
    if n.comercio_exterior or ((n.tomador or {}).get("pais") or "BR").upper() != "BR":
        return {"indisponivel": "Nota com tomador do exterior: emita pelo Emissor NFS-e."}
    t = n.tomador or {}
    s = db.get(ServicoEmissor, n.servico_id) if n.servico_id else None
    # retenções como alíquotas (%), do jeito que emitir_nota recebe
    ret = {k: float(round(Decimal(v) / n.valor_servico * 100, 2)) for k, v in (
        ("pis", n.ret_pis), ("cofins", n.ret_cofins), ("csll", n.ret_csll), ("irrf", n.ret_irrf), ("inss", n.ret_cp))
        if v and n.valor_servico}
    r = {"cnpj_prestador": e.cnpj if e else None, "valor": float(n.valor_servico),
         "tomador_documento": t.get("documento"), "tomador_nome": t.get("nome"), "tomador_email": t.get("email"),
         "servico_id": s.id if s is not None and s.ativo else None, "descricao": n.descricao,
         "desconto": float(n.desconto) if n.desconto else None, "iss_retido": bool(n.iss_retido),
         "aliquota_iss": float(n.aliquota_iss) if n.iss_retido and n.aliquota_iss else None,
         "retencoes": ret or None, "informacoes_complementares": _info_usuario(db, n),
         **{g: _sem_vazios((n.especiais or {}).get(g)) for g in ("obra", "evento", "imovel")},
         # As notas de referência não se repetem: cada nota cita a sua
         "operacao": _sem_vazios({**n.especiais["operacao"], "notas_referenciadas": None})
         if (n.especiais or {}).get("operacao") else None,
         "tributacao_iss": ((n.especiais or {}).get("iss") or {}).get("tributacao"),
         "tipo_imunidade": ((n.especiais or {}).get("iss") or {}).get("imunidade")}
    r = {k: v for k, v in r.items() if v not in (None, "", False)}
    if n.servico_id and r.get("servico_id") is None:
        r["aviso"] = "O serviço desta nota não está mais cadastrado: pergunte qual serviço usar."
    return r


def emitir_nota(ctx: Contexto, rascunho_id=None) -> dict:
    from app.api.emissor import EmissaoIn, _entrada
    from app.emissor import motor
    r = _rascunho_confirmado(ctx, "emissao", rascunho_id)
    ent = _entrada(EmissaoIn(**r.dados))
    ent.extras["origem"] = "assistente" if ctx.canal == "chat" else "mcp"
    try:
        n = motor.emitir(ctx.db, ctx.escritorio_id, ctx.usuario_id, ent)
    except motor.ErroEmissao as ex:
        raise ErroFerramenta(str(ex)) from None
    r.nota_id = n.id
    ctx.db.commit()
    if n.situacao == "autorizada":
        ctx.anexos.append({"nota_id": n.id, "numero_nfse": n.numero_nfse})
    return {**_nota_out(ctx.db, n), "_auditoria": f"emissão: {n.situacao}"}


def consultar_notas(ctx: Contexto, cnpj_prestador: str | None = None, situacao: str | None = None,
                    desde: str | None = None, ate: str | None = None, tomador: str | None = None,
                    numero_nfse: str | None = None) -> dict:
    ids = [e.id for e in empresas_elegiveis(ctx)]
    if cnpj_prestador:
        ids = [_empresa(ctx, cnpj_prestador).id]
    if not ids:
        return {"notas": []}
    stmt = select(NotaEmitida).where(NotaEmitida.escritorio_id == ctx.escritorio_id, NotaEmitida.empresa_id.in_(ids))
    if situacao:
        stmt = stmt.where(NotaEmitida.situacao == situacao)
    d0, d1 = _data(desde), _data(ate)
    if d0:
        stmt = stmt.where(NotaEmitida.criado_em >= datetime.combine(d0, datetime.min.time()) + timedelta(hours=3))
    if d1:
        stmt = stmt.where(NotaEmitida.criado_em < datetime.combine(d1 + timedelta(days=1), datetime.min.time())
                          + timedelta(hours=3))
    num = re.sub(r"\D", "", numero_nfse or "").lstrip("0")
    if num:
        stmt = stmt.where(NotaEmitida.numero_nfse.in_([num, num.zfill(15)]))
    notas = list(ctx.db.scalars(stmt.order_by(NotaEmitida.id.desc()).limit(200)))
    if tomador:
        alvo = tomador.lower().strip()
        dig = re.sub(r"\D", "", tomador)
        notas = [n for n in notas if alvo in ((n.tomador or {}).get("nome") or "").lower()
                 or (dig and dig == (n.tomador or {}).get("documento"))]
    return {"notas": [{"nota_id": n.id, "numero_nfse": n.numero_nfse, "situacao": n.situacao,
                       "data": data_fmt(n.autorizado_em or n.criado_em), "tomador": (n.tomador or {}).get("nome"),
                       "valor": brl(n.valor_servico)} for n in notas[:LIMITE_LISTA]],
            "total_encontrado": len(notas)}


def ver_nota(ctx: Contexto, nota_id) -> dict:
    n = _nota(ctx, nota_id)
    if n.situacao == "autorizada":
        ctx.anexos.append({"nota_id": n.id, "numero_nfse": n.numero_nfse, "so_link": True})
    return _nota_out(ctx.db, n)


def preparar_cancelamento(ctx: Contexto, nota_id, motivo: str, justificativa: str) -> dict:
    from app.api.emissor import certificado_emissor
    from app.emissor import motor
    n = _nota(ctx, nota_id)
    if n.situacao != "autorizada" or not n.chave:
        raise ErroFerramenta("Só dá para cancelar uma nota autorizada.")
    if str(motivo) not in ("1", "2", "9"):
        raise ErroFerramenta("Motivo inválido: 1 erro na emissão, 2 serviço não prestado ou 9 outros.")
    just = " ".join((justificativa or "").split())
    if not 15 <= len(just) <= 255:
        raise ErroFerramenta("A justificativa precisa ter de 15 a 255 caracteres.")
    e = ctx.db.get(Empresa, n.empresa_id)
    if certificado_emissor(ctx.db, e) is None:
        raise ErroFerramenta("Cadastre o certificado A1 da empresa ou o da contabilidade (procuração) para cancelar.")
    dados = {"nota_id": n.id, "motivo": str(motivo), "justificativa": just}
    ja = _ja_confirmado(ctx, "cancelamento", dados)
    if ja is not None:
        return {"pronto": True, "rascunho_id": ja.id, "ja_confirmado": True, "_auditoria": f"rascunho {ja.id} (já confirmado)",
                "instrucao": "O usuário já confirmou exatamente este resumo. Chame cancelar_nota agora, sem preparar de novo."}
    rot = {"1": "erro na emissão", "2": "serviço não prestado", "9": "outros"}[str(motivo)]
    linhas = ["Confira o cancelamento:", f"Nota: nº {n.numero_nfse or '-'} de {_nome(e)}",
              f"Tomador: {(n.tomador or {}).get('nome') or 'não identificado'}", f"Valor: {brl(n.valor_servico)}",
              f"Motivo: {rot}", f"Justificativa: {just}",
              "Ambiente: " + ("Produção (nota com valor fiscal)" if n.ambiente == 1 else "Homologação (sem valor fiscal)")]
    if ctx.canal == "chat":
        linhas.append('Para cancelar, responda "sim". O cancelamento não pode ser desfeito.')
    texto = "\n".join(linhas)
    r = _novo_rascunho(ctx, "cancelamento", dados, None)
    _mostrar_resumo(ctx, r, texto)
    return {"pronto": True, "rascunho_id": r.id, "resumo": texto, "_auditoria": f"rascunho {r.id}"}


def cancelar_nota(ctx: Contexto, rascunho_id=None) -> dict:
    from app.emissor import motor
    r = _rascunho_confirmado(ctx, "cancelamento", rascunho_id)
    n = _nota(ctx, r.dados["nota_id"])
    try:
        n = motor.cancelar(ctx.db, ctx.escritorio_id, n.id, r.dados["motivo"], r.dados["justificativa"])
    except motor.ErroEmissao as ex:
        raise ErroFerramenta(str(ex)) from None
    r.nota_id = n.id
    ctx.db.commit()
    if n.situacao == "cancelada":  # o PDF com a marca CANCELADA volta para a conversa (WhatsApp, MCP)
        ctx.anexos.append({"nota_id": n.id, "numero_nfse": n.numero_nfse, "cancelada": True})
    return {**_nota_out(ctx.db, n), "_auditoria": f"cancelamento: {n.situacao}"}


def explicar_erro(ctx: Contexto, codigo: str | None = None, nota_id=None) -> dict:
    from app.emissor.catalogo_erros import QUEM, ajuda, ajuda_da_nota
    itens = []
    if nota_id is not None:
        n = _nota(ctx, nota_id)
        itens = [ajuda("PENDENTE")] if n.situacao == "pendente" else ajuda_da_nota(n.erros)
        if not itens and n.mensagem:
            return {"conhecido": False, "mensagem_do_fisco": n.mensagem[:500],
                    "orientacao": "Erro sem explicação cadastrada: o suporte do Contask já foi avisado."}
    elif codigo:
        a = ajuda(codigo)
        itens = [a] if a else []
    if not itens:
        return {"conhecido": False, "orientacao": "Erro sem explicação cadastrada: o suporte do Contask já foi avisado."}
    return {"conhecido": True, "erros": [{"codigo": a["codigo"], "titulo": a["titulo"], "causa": a["causa"],
                                          "solucao": a["solucao"], "quem_resolve": QUEM.get(a["quem"], a["quem"])}
                                         for a in itens]}


def consulta_tributaria(ctx: Contexto, servico: str, tipo: str | None = None, valor=None, simples: bool = False) -> dict:
    """Resumo da Consulta tributária (a tela /consulta) para o chat e o MCP: só o que ajuda a responder."""
    from datetime import date
    from app.consulta import retencoes, tributaria
    q = " ".join(str(servico or "").split())[:120]
    if len(q) < 2:
        raise ErroFerramenta("Informe o serviço, o item da LC 116, o código de tributação nacional ou a NBS.")
    tipo = tipo or "ambos"
    if tipo not in ("reforma", "retencoes", "ambos"):
        raise ErroFerramenta("tipo deve ser reforma, retencoes ou ambos.")
    try:
        v = Decimal(str(valor)) if valor not in (None, "") else None
    except Exception:
        raise ErroFerramenta("Valor inválido.") from None
    if v is not None and v < 0:
        raise ErroFerramenta("Valor inválido.")
    hoje = date.today()
    saida: dict = {"consulta": q, "aviso": "Referência das tabelas oficiais (as mesmas da tela Consulta tributária, "
                                          "com a base legal de cada linha). A decisão final é do contador."}
    if tipo in ("reforma", "ambos"):
        r = tributaria.consultar(q, hoje)
        saida["aliquotas_de_referencia"] = [{k: a.get(k) for k in ("ano", "cbs", "ibs_uf", "ibs_mun", "projecao")}
                                            for a in r.get("anos", [])]
        saida["reforma"] = [{
            "item": i["item"], "descricao": i["descricao"],
            "codigos_tributacao_nacional": [c["codigo_formatado"] for c in i.get("ctribnac", [])][:6],
            "nbs": [{"codigo": n["codigo_formatado"], "descricao": n.get("descricao"),
                     "opcoes": [{"cindop": (o.get("cindop") or {}).get("codigo"), "cclasstrib": o.get("cclasstrib"),
                                 "onerosa": o.get("onerosa")} for o in n.get("opcoes", [])][:4]}
                    for n in i.get("nbs", [])][:6],
            "classificacoes": [{
                "cclasstrib": c["codigo"], "descricao": c.get("descricao"), "cst": c.get("cst"),
                "reducao": c.get("reducao"), "fundamento": (c.get("fundamento") or {}).get("curto"),
                # Prazos e requisitos: a alíquota nunca pode ser dita sem eles
                "condicoes": c.get("condicoes"),
                "aliquotas": [{"ano": a["ano"], "projecao": a.get("projecao"),
                               **{k: (a.get("efetivas") or {}).get(k) for k in ("cbs", "ibs", "total", "regra")}}
                              for a in c.get("aliquotas", [])],
            } for c in i.get("classificacoes", [])][:6],
        } for i in r.get("itens", [])[:3]]
    if tipo in ("retencoes", "ambos"):
        r = retencoes.consultar(q, v, bool(simples), hoje)

        def ano(x):
            if not x:
                return None
            return {"ano": x.get("ano"), "iss_local": x.get("iss_local"), "total_retido": x.get("total_retido"),
                    "liquido": x.get("liquido"), "observacoes": x.get("observacoes"),
                    "tributos": [{k: l.get(k) for k in ("tributo", "aliquota", "situacao", "valor", "motivo", "base_legal")}
                                 for l in x.get("linhas", [])]}
        saida["retencoes"] = [{"item": i["item"], "descricao": i["descricao"], "ano_atual": ano(i.get("ano_atual")),
                               "ano_seguinte": ano(i.get("ano_seguinte"))} for i in r.get("itens", [])[:3]]
    if not saida.get("reforma") and not saida.get("retencoes"):
        saida["resultado"] = "Nenhum serviço encontrado. Tente outras palavras, o item da LC 116 ou a NBS."
    return saida
