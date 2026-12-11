"""Ferramentas do assistente (chat e MCP) para cadastrar e configurar empresas emissoras.

Mesmas regras da tela (Emissor NFS-e > empresa) e o mesmo rito da emissão:
- tudo dentro do escritório do contexto; cadastrar CNPJ novo só em conta de contador, com vaga no plano e pela
  procuração (certificado da contabilidade);
- preparar_configuracao só confere e mostra o resumo escrito pelo servidor; salvar_configuracao grava depois do
  "sim" do usuário (chat) ou com o escopo "configurar" ligado no token (MCP), com rascunho de 10 minutos;
- certificado A1 e senha nunca passam pelo assistente: o envio é sempre pela tela Empresas.
"""
from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy import select

from app.assistente.ferramentas import (
    Contexto, ErroFerramenta, _ja_confirmado, _mostrar_resumo, _novo_rascunho, _rascunho_confirmado, doc_fmt,
)
from app.models import Empresa, ServicoEmissor

REGIMES = {"simples": "Simples Nacional", "presumido": "Lucro Presumido", "real": "Lucro Real"}
ENQUADRAMENTOS = {"me_epp": "3", "mei": "2"}
APURACAO_SN = {"1": "tributos federais e municipal pelo Simples", "2": "federais pelo Simples, ISS fora do Simples",
               "3": "federais e municipal fora do Simples"}
REG_ESP = {"0": "nenhum", "1": "ato cooperado", "2": "estimativa", "3": "microempresa municipal",
           "4": "notário ou registrador", "5": "profissional autônomo", "6": "sociedade de profissionais", "9": "outros"}
MAX_SERVICOS = 5


def _http(f, *a, **k):
    """Chama a validação da API e devolve o erro dela como mensagem para a LLM."""
    try:
        return f(*a, **k)
    except HTTPException as ex:
        raise ErroFerramenta(str(ex.detail)) from None


def _cnpj(v: str | None) -> str:
    from app.fiscal.documentos import cnpj_valido
    c = re.sub(r"\D", "", v or "")
    if not cnpj_valido(c):
        raise ErroFerramenta("CNPJ inválido: confira os dígitos.")
    return c


def _da_conta(ctx: Contexto, cnpj: str) -> Empresa | None:
    return ctx.db.scalar(select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id, Empresa.cnpj == cnpj))


def _situacao(ctx: Contexto, e: Empresa) -> dict:
    """Situação do emissor da empresa, no formato curto que a LLM usa."""
    from app.api.emissor import _item_empresa
    i = _item_empresa(ctx.db, e)
    cert = i["certificado"]
    cfg = i["config"] or {}
    return {
        "cnpj": e.cnpj, "nome": e.razao_social or e.nome_fantasia, "municipio": e.municipio, "uf": e.uf,
        "ativa": e.ativa, "emite_nfse": e.emite_nfse, "pronta_para_emitir": i["pronta"],
        "certificado": None if cert is None else {
            "forma": "procuração (certificado da contabilidade)" if cert["procuracao"] else "A1 da própria empresa",
            "titular": cert["titular_nome"], "validade": cert["validade"].strftime("%d/%m/%Y"),
            "situacao": cert["situacao"]},
        "configuracao": {k: cfg.get(k) for k in ("regime_tributario", "op_simples", "reg_ap_trib_sn", "reg_esp_trib",
                                                  "inscricao_municipal", "cod_municipio", "serie", "proximo_numero")},
        "servicos": i["servicos"], "ambiente": "produção" if i["ambiente"] == 1 else "homologação",
        "pendencias": i["pendencias"], "avisos": i["avisos"],
    }


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------

def empresas_para_configurar(ctx: Contexto, busca: str | None = None) -> dict:
    stmt = select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id, Empresa.ativa.is_(True))
    if busca and busca.strip():
        termo, dig = f"%{busca.strip()}%", re.sub(r"\D", "", busca)
        conds = [Empresa.razao_social.ilike(termo), Empresa.nome_fantasia.ilike(termo), Empresa.apelido.ilike(termo)]
        if dig:
            conds.append(Empresa.cnpj.like(f"%{dig}%"))
        from sqlalchemy import or_
        stmt = stmt.where(or_(*conds))
    lista = list(ctx.db.scalars(stmt.order_by(Empresa.emite_nfse.desc(), Empresa.razao_social).limit(20)))
    return {"empresas": [_situacao(ctx, e) for e in lista],
            "observacao": "Só as 20 primeiras. Filtre por nome ou CNPJ." if len(lista) == 20 else None}


def consultar_cnpj(ctx: Contexto, cnpj: str) -> dict:
    """Empresa já da conta: a situação do emissor. CNPJ novo: os dados da Receita e se dá para cadastrar."""
    from app.core import brasilapi
    c = _cnpj(cnpj)
    e = _da_conta(ctx, c)
    if e is not None:
        return {"ja_cadastrada": True, **_situacao(ctx, e)}
    try:
        d = brasilapi.consultar(c)
    except brasilapi.BrasilApiErro as ex:
        return {"ja_cadastrada": False, "cnpj": c, "erro": str(ex)}
    bruto = d.get("bruto") or {}
    return {"ja_cadastrada": False, "cnpj": c, "razao_social": d["razao_social"], "nome_fantasia": d["nome_fantasia"],
            "municipio": d["municipio"], "uf": d["uf"], "situacao_cadastral": d["situacao_cadastral"],
            "simples": bool(bruto.get("opcao_pelo_simples")), "mei": bool(bruto.get("opcao_pelo_mei")),
            "pode_cadastrar": _motivo_sem_cadastro(ctx) or "sim, pela procuração (certificado da contabilidade)"}


def _motivo_sem_cadastro(ctx: Contexto) -> str | None:
    """Por que a conta não pode cadastrar CNPJ novo pelo assistente (None: pode)."""
    from app.api.empresas import _contabilidade
    from fastapi import HTTPException
    from app.core.escritorios import exigir_conta_contador
    from app.core.planos import exigir_vaga_cnpj
    from app.core.uso import LimiteTeste, exigir_vaga_empresa
    try:
        exigir_conta_contador(ctx.db, ctx.escritorio_id)
    except HTTPException:
        return "não: a conta é de uma empresa só e não cadastra outros CNPJs."
    try:
        exigir_vaga_empresa(ctx.db, ctx.escritorio_id)
        exigir_vaga_cnpj(ctx.db, ctx.escritorio_id)
    except LimiteTeste as ex:
        return f"não: {ex}"
    except HTTPException as ex:
        return f"não: {ex.detail}"
    contab = _contabilidade(ctx.db, ctx.escritorio_id)
    if contab is None or contab.certificado_id is None:
        return "não: cadastre primeiro a contabilidade e o certificado dela na tela Empresas."
    return None


def buscar_codigo_servico(ctx: Contexto, texto: str | None = None, ctribnac: str | None = None) -> dict:
    """Códigos oficiais: busca na lista de serviços (LC 116) e, para um código, as NBS, cIndOp e cClassTrib que o
    Anexo VIII liga a ele."""
    from app.emissor import tabelas
    saida: dict = {}
    if texto and texto.strip():
        saida["servicos"] = [{"ctribnac": s["codigo"], "codigo": s["codigo_formatado"], "descricao": s["descricao"]}
                             for s in tabelas.buscar_servicos(texto, 10)]
    cod = re.sub(r"\D", "", ctribnac or "")
    if cod:
        serv = tabelas.servico(cod)
        if serv is None:
            raise ErroFerramenta("Código de tributação nacional não encontrado na lista oficial.")
        saida["servico"] = {"ctribnac": cod, "codigo": tabelas.formatar_ctribnac(cod), "descricao": serv["descricao"]}
        saida["sugestoes_anexo_viii"] = [
            {"cnbs": s["nbs"], "nbs": s["nbs_formatado"], "nbs_descricao": s["nbs_descricao"], "cindop": s["cindop"],
             "cclasstrib": s["cclasstrib"]} for s in tabelas.sugestoes(cod)[:15]]
        op = tabelas.opcoes_ibscbs(cod)
        saida["cindop_sugeridos"] = [{"codigo": o["codigo"], "tipo": o["tipo"]} for o in op["cindop"] if o["sugerido"]]
        saida["cclasstrib_sugeridos"] = [{"codigo": o["codigo"], "nome": o["nome"], "cst": o["nome_cst"]}
                                         for o in op["cclasstrib"] if o["sugerido"]]
    if not saida:
        raise ErroFerramenta("Informe um texto para buscar ou o código do serviço.")
    return saida


# ---------------------------------------------------------------------------
# Preparar e salvar
# ---------------------------------------------------------------------------

def preparar_configuracao(ctx: Contexto, cnpj: str, regime_tributario: str | None = None,
                          enquadramento_simples: str | None = None, apuracao_simples: str | None = None,
                          regime_especial: str | None = None, inscricao_municipal: str | None = None,
                          cod_municipio: str | None = None, serie: str | None = None,
                          proximo_numero: int | None = None, servicos: list | None = None) -> dict:
    from app.api.emissor import ConfigIn, ServicoIn, _validar_servico, validar_config
    from app.core import brasilapi
    c = _cnpj(cnpj)
    e = _da_conta(ctx, c)
    nova = None
    if e is None:
        motivo = _motivo_sem_cadastro(ctx)
        if motivo:
            raise ErroFerramenta(f"Não dá para cadastrar esta empresa: {motivo}")
        try:
            d = brasilapi.consultar(c)
        except brasilapi.BrasilApiErro as ex:
            raise ErroFerramenta(f"{ex} Para cadastrar sem a Receita, use a tela Empresas.") from None
        bruto = d.get("bruto") or {}
        nova = {"razao_social": d["razao_social"], "nome_fantasia": d["nome_fantasia"], "uf": d["uf"],
                "municipio": d["municipio"], "situacao_cadastral": d["situacao_cadastral"],
                "simples": bool(bruto.get("opcao_pelo_simples")), "mei": bool(bruto.get("opcao_pelo_mei")),
                "cod_municipio": str(bruto.get("codigo_municipio_ibge") or "") or None}
        if not nova["razao_social"]:
            raise ErroFerramenta("A Receita não devolveu a razão social. Cadastre pela tela Empresas.")
    elif not e.ativa:
        raise ErroFerramenta("A empresa está inativa. Reative-a na tela Empresas.")

    from app.models import EmissorEmpresa
    atual = ctx.db.get(EmissorEmpresa, e.id) if e is not None else None
    regime = (regime_tributario or "").strip().lower() or (atual.regime_tributario if atual else None)
    if not regime and ((nova and (nova["simples"] or nova["mei"])) or (atual and atual.op_simples in ("2", "3"))):
        regime = "simples"  # optante pela Receita, ou já configurada como ME/EPP ou MEI
    if not regime:
        raise ErroFerramenta("Pergunte ao usuário o regime tributário: Simples Nacional, Lucro Presumido ou Lucro Real.")
    if regime not in REGIMES:
        raise ErroFerramenta("Regime tributário inválido: use simples, presumido ou real.")
    if regime == "simples":
        enq = (enquadramento_simples or "").strip().lower()
        if enq:
            if enq not in ENQUADRAMENTOS:
                raise ErroFerramenta("Enquadramento no Simples inválido: use me_epp ou mei.")
            op = ENQUADRAMENTOS[enq]
        elif atual and atual.op_simples in ("2", "3"):
            op = atual.op_simples
        else:
            op = "2" if nova and nova["mei"] else "3"
        ap = (apuracao_simples or (atual.reg_ap_trib_sn if atual else None) or "1") if op == "3" else None
    else:
        op, ap = "1", None
    cfg_in = ConfigIn(
        op_simples=op, reg_ap_trib_sn=ap, regime_tributario=regime,
        reg_esp_trib=regime_especial or (atual.reg_esp_trib if atual else "0"),
        inscricao_municipal=inscricao_municipal if inscricao_municipal is not None else (atual.inscricao_municipal if atual else None),
        cod_municipio=cod_municipio or (atual.cod_municipio if atual else None) or (nova or {}).get("cod_municipio"),
        serie=str(serie) if serie else (atual.serie if atual else "1"),
        proximo_numero=proximo_numero or (atual.proximo_numero if atual else 1),
        percentual_tributos=atual.percentual_tributos if atual else None)
    campos = _http(validar_config, cfg_in)

    servicos = servicos or []
    if len(servicos) > MAX_SERVICOS:
        raise ErroFerramenta(f"No máximo {MAX_SERVICOS} serviços por vez.")
    novos = []
    for s in servicos:
        if not isinstance(s, dict):
            raise ErroFerramenta("Argumentos inválidos.")
        v = _http(_validar_servico, ServicoIn(nome=s.get("nome"), descricao=s.get("descricao") or "", ctribnac=s.get("ctribnac") or "",
                                              cnbs=s.get("cnbs") or "", ctribmun=s.get("ctribmun"),
                                              cindop=s.get("cindop"), cclasstrib=s.get("cclasstrib")))
        if campos["op_simples"] == "1" and not (v["cindop"] and v["cclasstrib"]):
            raise ErroFerramenta("Empresa fora do Simples: cada serviço precisa do cIndOp e do cClassTrib (IBS/CBS). "
                                 "Use buscar_codigo_servico para ver os sugeridos e confirme com o usuário.")
        novos.append(v)
    if e is None and not novos:
        raise ErroFerramenta("Pergunte qual serviço a empresa presta, para cadastrar pelo menos um.")

    dados = {"cnpj": c, "nova": nova, "config": {k: (str(v) if v is not None and k == "percentual_tributos" else v)
                                                   for k, v in campos.items()}, "servicos": novos}
    r = _ja_confirmado(ctx, "configuracao", dados) or _novo_rascunho(ctx, "configuracao", dados, None)
    texto = _texto_resumo(e, dados)
    if r.resumo_id is None:
        _mostrar_resumo(ctx, r, texto)
    return {"rascunho_id": r.id, "resumo": texto,
            "proximo_passo": "Peça ao usuário que confira o resumo e responda sim para salvar."}


def _texto_resumo(e: Empresa | None, dados: dict) -> str:
    from app.emissor import tabelas
    from app.fiscal.danfse import municipio_uf
    cfg, nova = dados["config"], dados["nova"]
    nome = (nova or {}).get("razao_social") or (e.razao_social if e else "")
    linhas = [("Cadastrar a empresa e configurar o emissor" if nova else "Configurar o emissor da empresa"),
              f"Empresa: {nome} ({doc_fmt(dados['cnpj'])})"]
    if nova:
        linhas.append("Certificado: procuração (certificado da contabilidade)")
        if nova.get("situacao_cadastral") and nova["situacao_cadastral"] != "ATIVA":
            linhas.append(f"Atenção: situação na Receita {nova['situacao_cadastral']}")
    regime = REGIMES.get(cfg["regime_tributario"] or "", "—")
    if cfg["op_simples"] == "2":
        regime += " (MEI)"
    elif cfg["op_simples"] == "3":
        regime += f" (ME/EPP; {APURACAO_SN.get(cfg['reg_ap_trib_sn'] or '', '')})"
    linhas.append(f"Regime: {regime}")
    if cfg["reg_esp_trib"] != "0":
        linhas.append(f"Regime especial: {REG_ESP.get(cfg['reg_esp_trib'], cfg['reg_esp_trib'])}")
    mun = cfg["cod_municipio"]
    linhas.append(f"Município: {municipio_uf(mun) or mun or 'descoberto pelo cadastro da empresa'}")
    linhas.append(f"Inscrição municipal: {cfg['inscricao_municipal'] or 'não informada'}")
    linhas.append(f"Série da DPS: {cfg['serie']}; próximo número: {cfg['proximo_numero']}")
    for s in dados["servicos"]:
        linha = (f"Serviço: {s['descricao'][:80]} — {tabelas.formatar_ctribnac(s['ctribnac'])}, "
                 f"NBS {tabelas.formatar_nbs(s['cnbs'])}")
        if s.get("cindop"):
            linha += f", cIndOp {s['cindop']}, cClassTrib {s['cclasstrib']}"
        linhas.append(linha)
    return "\n".join(linhas)


def salvar_configuracao(ctx: Contexto, rascunho_id=None) -> dict:
    from app.api.emissor import aplicar_config, config_prestador
    r = _rascunho_confirmado(ctx, "configuracao", rascunho_id)
    d = r.dados
    db = ctx.db
    e = _da_conta(ctx, d["cnpj"])
    if d["nova"]:
        if e is not None:
            raise ErroFerramenta("Esta empresa acabou de ser cadastrada por outra tela. Prepare de novo.")
        motivo = _motivo_sem_cadastro(ctx)
        if motivo:
            raise ErroFerramenta(f"Não dá para cadastrar esta empresa: {motivo}")
        n = d["nova"]
        from app.api.empresas import _agendar_busca_inicial
        from app.core import brasilapi
        e = Empresa(cnpj=d["cnpj"], razao_social=n["razao_social"], nome_fantasia=n["nome_fantasia"], uf=n["uf"],
                    municipio=n["municipio"], situacao_cadastral=n["situacao_cadastral"], is_contabilidade=False,
                    ativa=True, emite_nfse=True, escritorio_id=ctx.escritorio_id, modo_certificado="contabilidade")
        try:
            e.dados_brasilapi = brasilapi.consultar(d["cnpj"]).get("bruto")
        except brasilapi.BrasilApiErro:
            e.dados_brasilapi = {"codigo_municipio_ibge": n.get("cod_municipio")} if n.get("cod_municipio") else None
        db.add(e)
        db.flush()
        _agendar_busca_inicial(db, e)
    elif e is None or not e.ativa:
        raise ErroFerramenta("Empresa não encontrada ou inativa.")
    e.emite_nfse = True
    campos = dict(d["config"])
    if campos.get("percentual_tributos") is not None:
        from decimal import Decimal
        campos["percentual_tributos"] = Decimal(campos["percentual_tributos"])
    aplicar_config(config_prestador(db, e), campos)
    existentes = {(s.ctribnac, s.cnbs, s.descricao.strip().lower()) for s in
                  db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == e.id))}
    criados = 0
    for s in d["servicos"]:
        if (s["ctribnac"], s["cnbs"], s["descricao"].strip().lower()) in existentes:
            continue
        db.add(ServicoEmissor(empresa_id=e.id, **s))
        criados += 1
    db.commit()
    if d["nova"]:
        from app.jobs import acordar_fila
        acordar_fila()
    sit = _situacao(ctx, e)
    proximo = []
    if sit["certificado"] is None:
        proximo.append("Falta o certificado: a procuração da empresa para a contabilidade no Emissor Nacional, ou o "
                       "certificado A1 da própria empresa enviado pela tela Empresas (nunca pelo chat).")
    return {**sit, "salvo": True, "servicos_criados": criados, "empresa_cadastrada": bool(d["nova"]),
            "proximos_passos": proximo or None,
            "_auditoria": f"configuração salva: {d['cnpj']}" + (" (empresa nova)" if d["nova"] else "")}
