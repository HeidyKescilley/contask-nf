"""Ferramentas da NF-e (modelo 55) no Assistente de Emissão, no WhatsApp e no MCP.

As mesmas travas da NFS-e: preparar só valida e mostra o resumo escrito pelo servidor; emitir e cancelar só valem
com o rascunho confirmado ("sim" numa mensagem nova, ou o escopo emitir no MCP). Cliente e produtos vêm dos
cadastros (Emissor NF-e > Produtos e clientes) ou dos dados que o usuário informar.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.assistente.ferramentas import (
    Contexto, ErroFerramenta, S, _ja_confirmado, _mostrar_resumo, _novo_rascunho, _obj, _rascunho_confirmado, brl,
    doc_fmt,
)
from app.models import Empresa, NotaMercadoria, ProdutoNfe, Tomador
from app.nfe import motor
from app.nfe.operacoes import OPERACOES, POR_ID, cfop_para

MODALIDADES = {"0": "por conta do emitente (CIF)", "1": "por conta do destinatário (FOB)", "2": "por conta de terceiros",
               "3": "transporte próprio do remetente", "4": "transporte próprio do destinatário", "9": "sem frete"}
FORMAS = {"01": "dinheiro", "03": "cartão de crédito", "04": "cartão de débito", "05": "crédito loja", "15": "boleto",
          "17": "PIX", "90": "sem pagamento", "99": "outros"}
IND_IE = {"1": "contribuinte do ICMS", "2": "isento de inscrição estadual", "9": "não contribuinte"}

CNPJ_EMIT = {"type": "string", "description": "CNPJ da empresa que emite a NF-e (só números ou formatado)."}
ITEM = _obj({
    "produto_codigo": {"type": "string", "description": "Código do produto cadastrado (listar_produtos_nfe). Com ele, "
                       "descrição, NCM, unidade, CSOSN e preço vêm do cadastro."},
    "quantidade": {"type": "number"},
    "valor_unitario": {"type": "number", "description": "Preço unitário. Vazio: o do cadastro do produto."},
    "desconto": {"type": "number", "description": "Desconto do item em reais."},
    "descricao": {"type": "string", "description": "Só para produto sem cadastro."},
    "ncm": {"type": "string", "description": "Só para produto sem cadastro: NCM com 8 dígitos (nunca invente)."},
    "unidade": {"type": "string", "description": "Só para produto sem cadastro (padrão UN)."},
    "csosn": {"type": "string", "enum": ["101", "102", "400", "500"], "description": "Só para produto sem cadastro "
              "(padrão 102)."},
    "cfop": {"type": "string", "description": "Só se o usuário pedir um CFOP diferente do da operação."},
}, ["quantidade"])

DEFINICOES: list[dict] = [
    {"name": "listar_produtos_nfe",
     "description": "Produtos cadastrados de uma empresa para a NF-e (código, descrição, NCM, unidade, preço). Use para "
                    "achar o produto que o usuário citou; se houver mais de um parecido, pergunte qual.",
     "schema": _obj({"cnpj_emitente": CNPJ_EMIT, "busca": {"type": "string", "description": "Parte do nome, código, "
                                                                                     "NCM ou código de barras."}})},
    {"name": "preparar_nfe",
     "description": "Monta e valida a NF-e de mercadoria (não emite). O sistema mostra o resumo ao usuário e guarda um "
                    "rascunho por 10 minutos. O cliente (destinatário) precisa estar nos cadastros ou ser buscado antes "
                    "com buscar_tomador; cliente novo: informe os dados dele (nome, endereço com CEP e município, e a "
                    "situação no ICMS). Operação padrão: venda de mercadoria. Devolução exige a chave da nota de origem. "
                    "Pergunte o que faltar; nunca invente NCM, inscrição estadual nem endereço.",
     "schema": _obj({
         "cnpj_emitente": CNPJ_EMIT,
         "cliente_documento": {"type": "string", "description": "CPF ou CNPJ do cliente (destinatário)."},
         "cliente": {**_obj({
             "nome": S, "indicador_ie": {"type": "string", "enum": ["1", "2", "9"], "description":
                                         "1 contribuinte do ICMS (com inscrição estadual), 2 isento, 9 não contribuinte."},
             "inscricao_estadual": S, "cep": S,
             "cod_municipio": {"type": "string", "description": "IBGE, 7 dígitos."},
             "municipio": S, "uf": S, "logradouro": S, "numero": S, "complemento": S, "bairro": S, "email": S}),
             "description": "Só para cliente que ainda não está nos cadastros. Ele fica salvo para as próximas notas."},
         "itens": {"type": "array", "items": ITEM},
         "operacao": {"type": "string", "enum": [o.id for o in OPERACOES], "description": "Tipo de operação. Vazio: "
                      "venda. " + "; ".join(f"{o.id}: {o.rotulo}" for o in OPERACOES)},
         "nfe_referenciada": {"type": "string", "description": "Chave (44 dígitos) da nota de origem. Obrigatória na devolução."},
         "frete": {**_obj({
             "modalidade": {"type": "string", "enum": ["0", "1", "2", "3", "4", "9"], "description":
                            "; ".join(f"{k} {v}" for k, v in MODALIDADES.items())},
             "valor_frete": {"type": "number"}, "valor_seguro": {"type": "number"},
             "transportadora_documento": S, "transportadora_nome": S,
             "volumes": {"type": "integer"}, "especie": S, "peso_bruto": {"type": "number"},
             "peso_liquido": {"type": "number"}}), "description": "Frete. Vazio: sem frete."},
         "pagamento": {"type": "string", "enum": list(FORMAS), "description": "Forma de pagamento: "
                       + ", ".join(f"{k} {v}" for k, v in FORMAS.items()) + ". Vazio: 01."},
         "informacoes": {"type": "string", "description": "Informações complementares da nota."},
     }, ["itens"])},
    {"name": "emitir_nfe",
     "description": "Emite a NF-e preparada, só depois de o usuário confirmar o resumo em uma mensagem nova.",
     "schema": _obj({"rascunho_id": {"type": "integer", "description": "Rascunho devolvido por preparar_nfe."}})},
    {"name": "consultar_nfe",
     "description": "Lista as NF-e emitidas pelo Contask NF, das mais recentes para as mais antigas.",
     "schema": _obj({"cnpj_emitente": CNPJ_EMIT, "situacao": {"type": "string", "enum": [
         "autorizada", "rejeitada", "pendente", "cancelada", "rascunho"]},
         "numero": {"type": "integer"}, "cliente": {"type": "string", "description": "Parte do nome ou do documento."}})},
    {"name": "preparar_cancelamento_nfe",
     "description": "Confere se a NF-e pode ser cancelada (até 24 horas da autorização) e mostra o resumo (não cancela).",
     "schema": _obj({"nfe_id": {"type": "integer"},
                     "justificativa": {"type": "string", "description": "De 15 a 255 caracteres."}},
                    ["nfe_id", "justificativa"])},
    {"name": "cancelar_nfe",
     "description": "Cancela a NF-e preparada, só depois de o usuário confirmar o resumo em uma mensagem nova.",
     "schema": _obj({"rascunho_id": {"type": "integer"}})},
]
ESCRITA = {"emitir_nfe", "cancelar_nfe"}


def _dig(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def _dec(v, nome: str) -> Decimal:
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        raise ErroFerramenta(f"Valor inválido em {nome}.") from None
    if d < 0:
        raise ErroFerramenta(f"{nome} não pode ser negativo.")
    return d


def empresas_nfe(ctx: Contexto) -> list[Empresa]:
    """Empresas da conta que emitem NF-e e estão prontas (cadastro completo e certificado próprio)."""
    lista = ctx.db.scalars(select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id, Empresa.ativa.is_(True),
                                                 Empresa.is_contabilidade.is_(False)).order_by(Empresa.razao_social))
    saida = []
    for e in lista:
        cfg = ctx.db.get(motor.EmissorNfe, e.id)
        if cfg is not None and cfg.emite_nfe and not motor.pendencias(ctx.db, e, cfg):
            saida.append(e)
    return saida


def _empresa(ctx: Contexto, cnpj: str | None) -> Empresa:
    lista = empresas_nfe(ctx)
    if not lista:
        raise ErroFerramenta("Nenhuma empresa da conta está pronta para emitir NF-e. Ligue a emissão e complete o "
                             "cadastro em Emissor NF-e > Empresas.")
    if cnpj:
        d = _dig(cnpj)
        for e in lista:
            if e.cnpj == d:
                return e
        raise ErroFerramenta("Essa empresa não está pronta para emitir NF-e (ou não é da conta).")
    if len(lista) == 1:
        return lista[0]
    raise ErroFerramenta("Há mais de uma empresa que emite NF-e: pergunte qual (" +
                         "; ".join(f"{e.razao_social} {doc_fmt(e.cnpj)}" for e in lista[:8]) + ").")


def listar_produtos_nfe(ctx: Contexto, cnpj_emitente: str | None = None, busca: str | None = None) -> dict:
    from app.api.emissor_mercadoria import listar_produtos, produto_out
    e = _empresa(ctx, cnpj_emitente)
    produtos = listar_produtos(ctx.db, e, busca or "", limite=20, so_ativos=True)
    return {"empresa": e.razao_social, "produtos": [
        {k: v for k, v in produto_out(p).items() if k in ("codigo", "descricao", "ncm", "unidade", "valor_unitario",
                                                           "csosn")} for p in produtos],
        **({} if produtos else {"aviso": "Nenhum produto cadastrado com isso. Peça descrição, NCM e preço, ou "
                                         "sugira cadastrar em Emissor NF-e > Produtos e clientes."})}


def _cliente(ctx: Contexto, documento: str | None, novo: dict | None) -> tuple[dict, Tomador | None]:
    """Destinatário da NF-e: o cadastro (com a situação no ICMS) ou os dados novos, que ficam salvos."""
    from app.api.emissor import TomadorIn, _validar_tomador
    from fastapi import HTTPException
    doc = _dig(documento)
    if not doc:
        raise ErroFerramenta("Informe o CPF ou CNPJ do cliente.")
    t = ctx.db.scalar(select(Tomador).where(Tomador.escritorio_id == ctx.escritorio_id, Tomador.documento == doc))
    if novo:
        base = {} if t is None else {k: getattr(t, k) for k in (
            "nome", "cep", "cod_municipio", "municipio", "uf", "logradouro", "numero", "complemento", "bairro", "email",
            "indicador_ie", "inscricao_estadual")}
        base.update({k: v for k, v in novo.items() if v not in (None, "")})
        try:
            campos = _validar_tomador(TomadorIn(documento=doc, **{k: v for k, v in base.items() if v is not None}))
        except HTTPException as ex:
            raise ErroFerramenta(str(ex.detail)) from None
        if t is None:
            t = Tomador(escritorio_id=ctx.escritorio_id)
            ctx.db.add(t)
        for k, v in campos.items():
            setattr(t, k, v)
        ctx.db.flush()
    if t is None:
        raise ErroFerramenta("Cliente não está nos cadastros. Busque com buscar_tomador e peça ao usuário nome, "
                             "endereço (CEP, município, logradouro, número, bairro) e a situação no ICMS.")
    if not (t.cep and t.cod_municipio and t.logradouro and t.bairro):
        raise ErroFerramenta(f"O cadastro de {t.nome} está sem endereço completo. Peça CEP, município, logradouro, "
                             "número e bairro.")
    ind = t.indicador_ie or ("1" if t.inscricao_estadual else "9")
    dest = {"documento": t.documento, "nome": t.nome, "indicador_ie": ind,
            "inscricao_estadual": t.inscricao_estadual if ind == "1" else None, "email": t.email,
            "endereco": {"logradouro": t.logradouro, "numero": t.numero or "S/N", "complemento": t.complemento,
                         "bairro": t.bairro, "cep": t.cep, "cod_municipio": t.cod_municipio,
                         "municipio": t.municipio, "uf": t.uf}}
    return dest, t


def _itens(ctx: Contexto, e: Empresa, itens: list[dict], cfop_padrao: str, csosn_op: str | None) -> list[dict]:
    if not itens:
        raise ErroFerramenta("Informe ao menos um item.")
    saida = []
    for n, i in enumerate(itens[:100], start=1):
        p = None
        if i.get("produto_codigo"):
            p = ctx.db.scalar(select(ProdutoNfe).where(ProdutoNfe.empresa_id == e.id,
                                                       ProdutoNfe.codigo == str(i["produto_codigo"]).strip()))
            if p is None:
                raise ErroFerramenta(f"Item {n}: produto {i['produto_codigo']} não está cadastrado nesta empresa.")
        qtd = _dec(i.get("quantidade"), f"quantidade do item {n}")
        if qtd <= 0:
            raise ErroFerramenta(f"Item {n}: a quantidade precisa ser maior que zero.")
        preco = i.get("valor_unitario")
        if preco is None:
            if p is None or p.valor_unitario is None:
                raise ErroFerramenta(f"Item {n}: informe o preço unitário.")
            preco = p.valor_unitario
        ncm = _dig(i.get("ncm") or (p.ncm if p else ""))
        if len(ncm) != 8:
            raise ErroFerramenta(f"Item {n}: falta o NCM (8 dígitos). Pergunte ao usuário ou use um produto cadastrado.")
        descricao = (i.get("descricao") or (p.descricao if p else "")).strip()
        if not descricao:
            raise ErroFerramenta(f"Item {n}: falta a descrição.")
        saida.append({
            "codigo": p.codigo if p else (str(i.get("produto_codigo") or "") or f"ITEM{n}"),
            "descricao": descricao[:120], "ncm": ncm,
            "cfop": _dig(i.get("cfop")) or cfop_padrao,
            "unidade": (i.get("unidade") or (p.unidade if p else "UN") or "UN").upper()[:6],
            "quantidade": str(qtd), "valor_unitario": str(_dec(preco, f"preço do item {n}")),
            "csosn": csosn_op or i.get("csosn") or (p.csosn if p else "102"),
            "desconto": str(_dec(i.get("desconto") or 0, f"desconto do item {n}")),
            "origem": p.origem if p else "0", "cest": p.cest if p else None, "ean": (p.gtin if p and p.gtin else None),
        })
    return saida


def _transporte(f: dict | None) -> dict:
    if not f or (f.get("modalidade") or "9") == "9":
        return {"modalidade": "9"}
    t: dict = {"modalidade": f["modalidade"]}
    for k in ("valor_frete", "valor_seguro"):
        if f.get(k):
            t[k] = str(_dec(f[k], k.replace("_", " ")))
    if f.get("transportadora_documento") or f.get("transportadora_nome"):
        t["transportadora"] = {"documento": _dig(f.get("transportadora_documento")) or None,
                               "nome": f.get("transportadora_nome")}
    if f.get("volumes") or f.get("peso_bruto") or f.get("peso_liquido"):
        t["volumes"] = [{"quantidade": f.get("volumes"), "especie": f.get("especie"),
                         "peso_bruto": f.get("peso_bruto"), "peso_liquido": f.get("peso_liquido")}]
    return t


def resumo_nfe(e: Empresa, entrada: dict, validado: dict, canal_conversa: str) -> str:
    d = entrada["destinatario"]
    op = POR_ID.get(entrada.get("operacao") or "venda")
    linhas = ["Confira a NF-e antes de emitir:",
              f"Emitente: {e.razao_social} (CNPJ {doc_fmt(e.cnpj)})",
              f"Operação: {op.rotulo if op else entrada.get('natureza')} ({entrada.get('natureza')})",
              f"Cliente: {d['nome']} ({doc_fmt(d['documento'])}), {IND_IE.get(d.get('indicador_ie') or '9')}"
              + (f", IE {d['inscricao_estadual']}" if d.get("inscricao_estadual") else ""),
              f"Endereço: {d['endereco']['logradouro']}, {d['endereco']['numero']}, {d['endereco']['bairro']}, "
              f"{d['endereco']['municipio']}/{d['endereco']['uf']}",
              "Itens:"]
    produtos = Decimal("0")
    descontos = Decimal("0")
    for i in entrada["itens"]:
        total = Decimal(i["quantidade"]) * Decimal(i["valor_unitario"])
        produtos += total
        descontos += Decimal(i.get("desconto") or 0)
        qtd = f"{Decimal(i['quantidade']).normalize():f}".replace(".", ",")
        linhas.append(f"- {qtd} {i['unidade']} {i['descricao']} (NCM {i['ncm']}, CFOP {i['cfop']}, CSOSN {i['csosn']}) "
                      f"x {brl(i['valor_unitario'])} = {brl(total)}")
    t = entrada.get("transporte") or {}
    linhas.append(f"Produtos: {brl(produtos)}")
    if descontos:
        linhas.append(f"Descontos: {brl(descontos)}")
    linhas.append("Frete: " + MODALIDADES.get(t.get("modalidade") or "9", "sem frete")
                  + (f", {brl(t['valor_frete'])}" if t.get("valor_frete") else "")
                  + (f", seguro {brl(t['valor_seguro'])}" if t.get("valor_seguro") else "")
                  + (f", transportadora {t['transportadora'].get('nome') or doc_fmt(t['transportadora'].get('documento'))}"
                     if t.get("transportadora") else ""))
    if entrada.get("nfe_referenciada"):
        linhas.append(f"Nota de origem: {entrada['nfe_referenciada']}")
    pag = (entrada.get("pagamento") or {}).get("forma") or "01"
    linhas.append(f"Pagamento: {FORMAS.get(pag, pag)}")
    linhas.append(f"Total da nota: {brl(validado['valor'])}")
    linhas.append(f"Número: {validado['numero']} (série {validado['serie']})")
    linhas.append("Ambiente: " + ("Produção (nota com valor fiscal)" if validado["ambiente"] == motor.PRODUCAO
                                  else "Homologação (sem valor fiscal)"))
    if canal_conversa == "chat":
        linhas.append('Para emitir, responda "sim". Para mudar algo, diga o que mudar.')
    return "\n".join(linhas)


def preparar_nfe(ctx: Contexto, itens: list, cnpj_emitente: str | None = None, cliente_documento: str | None = None,
                 cliente: dict | None = None, operacao: str | None = None, nfe_referenciada: str | None = None,
                 frete: dict | None = None, pagamento: str | None = None, informacoes: str | None = None) -> dict:
    e = _empresa(ctx, cnpj_emitente)
    cfg = motor.config_nfe(ctx.db, e)
    op = POR_ID.get(operacao or "venda")
    if op is None:
        raise ErroFerramenta("Operação desconhecida.")
    dest, _ = _cliente(ctx, cliente_documento, cliente)
    outro_estado = bool(dest["endereco"].get("uf") and cfg.uf and dest["endereco"]["uf"] != cfg.uf)
    ref = _dig(nfe_referenciada)
    if op.referencia == "obrigatoria" and len(ref) != 44:
        raise ErroFerramenta("Esta operação precisa da chave (44 dígitos) da nota de origem.")
    entrada = {
        "operacao": op.id, "natureza": op.natureza, "tipo_operacao": op.tipo, "finalidade": op.finalidade,
        "nfe_referenciada": ref or None, "destinatario": dest,
        "itens": _itens(ctx, e, itens, cfop_para(op.cfop, outro_estado), op.csosn),
        "transporte": _transporte(frete),
        "pagamento": {"forma": pagamento or "01"}, "informacoes": (informacoes or None),
    }
    try:
        v = motor.validar(ctx.db, e, 55, entrada)
    except motor.ErroEmissao as ex:
        ctx.db.rollback()
        raise ErroFerramenta(str(ex)) from None
    entrada["pagamento"]["valor"] = 0 if entrada["pagamento"]["forma"] == "90" else v["valor"]
    ctx.db.commit()  # cliente novo fica salvo
    dados = {"empresa_id": e.id, "entrada": entrada}
    valor = Decimal(str(v["valor"]))
    ja = _ja_confirmado(ctx, "nfe_emissao", dados)
    if ja is not None:
        return {"rascunho_id": ja.id, "confirmado": True,
                "proximo_passo": "O usuário já confirmou este resumo: chame emitir_nfe agora."}
    r = _novo_rascunho(ctx, "nfe_emissao", dados, valor)
    texto = resumo_nfe(e, entrada, v, ctx.canal)
    _mostrar_resumo(ctx, r, texto)
    return {"rascunho_id": r.id, "resumo": texto,
            "proximo_passo": "O resumo já apareceu para o usuário. Pergunte só se pode emitir; não repita o resumo."}


def _saida(n: NotaMercadoria) -> dict:
    s = motor.saida(n)
    return {"nfe_id": n.id, "numero": n.numero, "serie": n.serie, "situacao": n.situacao, "chave": n.chave,
            "valor": s.get("valor"), "cliente": (n.destinatario or {}).get("nome"), "ambiente": s.get("ambiente"),
            "mensagem": n.mensagem, "c_stat": n.c_stat,
            "criada_em": n.criado_em.isoformat() if n.criado_em else None}


def emitir_nfe(ctx: Contexto, rascunho_id=None) -> dict:
    r = _rascunho_confirmado(ctx, "nfe_emissao", rascunho_id)
    e = ctx.db.get(Empresa, r.dados["empresa_id"])
    if e is None or e.escritorio_id != ctx.escritorio_id:
        raise ErroFerramenta("Empresa não encontrada.")
    try:
        n = motor.emitir(ctx.db, e, 55, dict(r.dados["entrada"]))
    except motor.ErroEmissao as ex:
        raise ErroFerramenta(str(ex)) from None
    r.tipo = "nfe_feita"  # conta no limite diário do token do MCP
    ctx.db.commit()
    if n.situacao in ("autorizada",):
        ctx.anexos.append({"nfe_id": n.id, "numero": n.numero})
    return {**_saida(n), "_auditoria": f"NF-e: {n.situacao}"}


def consultar_nfe(ctx: Contexto, cnpj_emitente: str | None = None, situacao: str | None = None,
                  numero: int | None = None, cliente: str | None = None) -> dict:
    stmt = select(NotaMercadoria).where(NotaMercadoria.escritorio_id == ctx.escritorio_id, NotaMercadoria.modelo == 55)
    if cnpj_emitente:
        e = ctx.db.scalar(select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id,
                                                Empresa.cnpj == _dig(cnpj_emitente)))
        if e is None:
            raise ErroFerramenta("Empresa não encontrada na conta.")
        stmt = stmt.where(NotaMercadoria.empresa_id == e.id)
    if situacao:
        stmt = stmt.where(NotaMercadoria.situacao == situacao)
    if numero:
        stmt = stmt.where(NotaMercadoria.numero == int(numero))
    notas = list(ctx.db.scalars(stmt.order_by(NotaMercadoria.id.desc()).limit(60)))
    if cliente:
        c = cliente.lower()
        notas = [n for n in notas if c in str((n.destinatario or {}).get("nome", "")).lower()
                 or _dig(c) and _dig(c) in str((n.destinatario or {}).get("documento", ""))]
    return {"notas": [_saida(n) for n in notas[:15]]}


def _nfe(ctx: Contexto, nfe_id) -> NotaMercadoria:
    try:
        n = ctx.db.get(NotaMercadoria, int(nfe_id))
    except (TypeError, ValueError):
        n = None
    if n is None or n.escritorio_id != ctx.escritorio_id or n.modelo != 55:
        raise ErroFerramenta("NF-e não encontrada.")
    return n


def preparar_cancelamento_nfe(ctx: Contexto, nfe_id, justificativa: str) -> dict:
    n = _nfe(ctx, nfe_id)
    if n.situacao != "autorizada":
        raise ErroFerramenta("Só a NF-e autorizada pode ser cancelada.")
    just = (justificativa or "").strip()
    if not 15 <= len(just) <= 255:
        raise ErroFerramenta("A justificativa precisa ter de 15 a 255 caracteres.")
    dados = {"nfe_id": n.id, "justificativa": just}
    ja = _ja_confirmado(ctx, "nfe_cancela", dados)
    if ja is not None:
        return {"rascunho_id": ja.id, "confirmado": True,
                "proximo_passo": "O usuário já confirmou este resumo: chame cancelar_nfe agora."}
    r = _novo_rascunho(ctx, "nfe_cancela", dados, None)
    texto = "\n".join([
        "Confira o cancelamento:",
        f"NF-e nº {n.numero} (série {n.serie}), {(n.destinatario or {}).get('nome') or 'sem cliente'}, {brl(n.valor)}",
        f"Chave: {n.chave}",
        f"Justificativa: {just}",
        "A SEFAZ só aceita o cancelamento até 24 horas depois da autorização.",
    ] + (['Para cancelar, responda "sim".'] if ctx.canal == "chat" else []))
    _mostrar_resumo(ctx, r, texto)
    return {"rascunho_id": r.id, "resumo": texto,
            "proximo_passo": "O resumo já apareceu para o usuário. Pergunte só se pode cancelar."}


def cancelar_nfe(ctx: Contexto, rascunho_id=None) -> dict:
    r = _rascunho_confirmado(ctx, "nfe_cancela", rascunho_id)
    n = _nfe(ctx, r.dados["nfe_id"])
    try:
        n = motor.cancelar(ctx.db, ctx.db.get(Empresa, n.empresa_id), n, r.dados["justificativa"])
    except motor.ErroEmissao as ex:
        raise ErroFerramenta(str(ex)) from None
    if n.situacao == "cancelada":
        ctx.anexos.append({"nfe_id": n.id, "numero": n.numero, "cancelada": True})
    return {**_saida(n), "_auditoria": f"cancelamento NF-e: {n.situacao}"}


FUNCOES = {"listar_produtos_nfe": listar_produtos_nfe, "preparar_nfe": preparar_nfe, "emitir_nfe": emitir_nfe,
           "consultar_nfe": consultar_nfe, "preparar_cancelamento_nfe": preparar_cancelamento_nfe,
           "cancelar_nfe": cancelar_nfe}
