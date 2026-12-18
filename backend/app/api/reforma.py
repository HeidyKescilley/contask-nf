"""Reforma tributária (módulo em teste): consulta de produtos, simulador 2027, check-up de fornecedor e monitor de
créditos. Tudo com login (middleware) e sempre no escritório da sessão."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import autenticacao as auth
from app.core import brasilapi
from app.core.db import nova_sessao, sessao
from app.models import CndConsulta, Empresa, Escritorio, FornecedorCheckup, ReformaItem, ReformaSimulacao, Usuario
from app.reforma import cnd, creditos, fornecedor, ia, produtos, relatorio, simulador

router = APIRouter(prefix="/api/reforma", tags=["reforma"])
publico = APIRouter(prefix="/api/publico", tags=["site"])
limite_publico = auth.Limitador(maximo=60, janela=60 * 60)  # consultas da página do site por IP por hora
limite_checkup = auth.Limitador(maximo=120, janela=60 * 60)  # check-ups por escritório por hora
MAX_ENVIO = 20 * 1024 * 1024  # o mesmo limite do servidor (request_body do Caddy)


def _usuario(request: Request) -> Usuario:
    u = getattr(request.state, "usuario", None)
    if u is None:
        raise HTTPException(401, "Entre com seu e-mail e senha.")
    if u.escritorio_id is None:
        raise HTTPException(403, "Esta área é das contas de cliente.")
    return u


def _cnpj(v: str) -> str:
    d = re.sub(r"\D", "", v or "")
    if len(d) != 14:
        raise HTTPException(422, "Informe um CNPJ com 14 dígitos.")
    return d


# ---------------------------------------------------------------------------------------------------------------
# Consulta de produtos
# ---------------------------------------------------------------------------------------------------------------

@router.get("/produtos")
def consultar_produto(q: str = Query("", max_length=120), u: Usuario = Depends(_usuario)):
    if len(q.strip()) < 2:
        raise HTTPException(422, "Digite o NCM ou o nome do produto.")
    return produtos.consultar(q)


@router.get("/produtos/sugestoes")
def sugestoes_produto(q: str = Query("", max_length=120), u: Usuario = Depends(_usuario)):
    return {"sugestoes": produtos.sugerir(q)}


@publico.get("/reforma")
def situacao_da_venda():
    """O teste grátis só abre com a certidão automática ligada; antes disso o formulário vira lista de espera."""
    return {"aberto": cnd.ligada()}


@publico.get("/produtos")
def consulta_do_site(request: Request, q: str = Query("", max_length=80)):
    """Página /reforma-tributaria do site: a mesma consulta, com até 5 produtos e limite por IP. Sem login."""
    from app.api.auth import ip_cliente
    ip = ip_cliente(request)
    if limite_publico.bloqueado(ip):
        raise HTTPException(429, "Muitas consultas nesta hora. Crie a conta grátis para consultar sem limite.")
    limite_publico.falhou(ip)
    if len(q.strip()) < 2:
        raise HTTPException(422, "Digite o NCM ou o nome do produto.")
    r = produtos.consultar(q)
    itens = []
    for i in r["itens"][:5]:
        classes = [{"codigo": c["codigo"], "descricao": c["descricao"], "cst": c["cst"], "anexo": c.get("anexo"),
                    "item_anexo": c.get("item_anexo"), "reducao": (c.get("reducao") or {}).get("cbs") or 0,
                    "total_2027": next((a["efetivas"]["total"] for a in c["aliquotas"] if a["ano"] == 2027 and a["efetivas"]), None),
                    "alternativa": bool(c.get("alternativa")),
                    "condicoes": {"resumo": c["condicoes"]["resumo"]} if c.get("condicoes") else None} for c in i["classificacoes"]]
        itens.append({"ncm": i["ncm"], "ncm_formatado": i["ncm_formatado"], "descricao": i["descricao"],
                      "contexto": next((h["descricao"].lstrip("- ").strip() for h in reversed(i["hierarquia"])
                                        if h["descricao"] and not re.fullmatch(r"[-\s]*outr[oa]s\.?", h["descricao"], re.I)), None),
                      "regime_diferenciado": i["regime_diferenciado"], "imposto_seletivo": i["imposto_seletivo"],
                      "classificacoes": classes})
    return {"consulta": r["consulta"], "itens": itens, "total": len(r["itens"])}


class PedidoNcm(BaseModel):
    descricao: str = Field(min_length=3, max_length=300)


@router.post("/produtos/ia")
def ncm_pela_ia(d: PedidoNcm, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    try:
        codigos = ia.sugerir_ncm(db, u.escritorio_id, u.id, d.descricao)
    except ia.SemIa as ex:
        raise HTTPException(409, str(ex)) from None
    base = produtos.base()
    validos = [c for c in codigos if c in base["ncm"]]
    itens = [i for c in validos for i in produtos.consultar(c)["itens"][:1]]
    return {"sugeridos": validos, "itens": itens,
            "aviso": "Sugestão da IA a partir da descrição. Confira o NCM na nota do fornecedor ou com o contador."}


@router.get("/ia")
def ia_disponivel(u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    return {"disponivel": ia.disponivel(db)}


# ---------------------------------------------------------------------------------------------------------------
# Simulador 2027
# ---------------------------------------------------------------------------------------------------------------

def _sim(db: Session, sim_id: int, u: Usuario) -> ReformaSimulacao:
    s = db.get(ReformaSimulacao, sim_id)
    if s is None or s.escritorio_id != u.escritorio_id:
        raise HTTPException(404, "Simulação não encontrada.")
    return s


def _atividade_da_empresa(e: Empresa) -> str | None:
    b = e.dados_brasilapi or {}
    b = b.get("bruto", b)
    if b.get("cnae_fiscal"):
        return f"{b['cnae_fiscal']} {b.get('cnae_fiscal_descricao') or ''}".strip()[:200]
    return None


def _regime_da_empresa(e: Empresa) -> str | None:
    b = e.dados_brasilapi or {}
    b = b.get("bruto", b)
    if b.get("opcao_pelo_simples") or b.get("opcao_pelo_mei"):
        return "simples"
    return None


def _sim_json(db: Session, s: ReformaSimulacao, completo: bool = False) -> dict:
    contagem = dict(db.execute(select(ReformaItem.origem, func.count()).where(ReformaItem.simulacao_id == s.id)
                               .group_by(ReformaItem.origem)).all())
    r = s.resultado or {}
    d = {"id": s.id, "nome": s.nome, "cnpj": s.cnpj, "empresa_id": s.empresa_id, "ano": s.ano, "regime": s.regime,
         "regime_nome": simulador.REGIMES.get(s.regime, s.regime), "atividade": s.atividade, "situacao": s.situacao,
         "premissas": {**simulador.PREMISSAS_PADRAO, **(s.premissas or {})}, "itens": sum(contagem.values()),
         "itens_sistema": contagem.get("sistema", 0), "itens_arquivo": contagem.get("arquivo", 0),
         "criado_em": s.criado_em.isoformat(), "atualizado_em": s.atualizado_em.isoformat(),
         "resumo": {k: (r.get("totais") or {}).get(k) for k in ("receita", "atual", "reforma", "diferenca")} if r else None}
    if completo:
        d["resultado"] = s.resultado
    return d


@router.get("/simulacoes")
def listar_simulacoes(u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    sims = db.scalars(select(ReformaSimulacao).where(ReformaSimulacao.escritorio_id == u.escritorio_id)
                      .order_by(ReformaSimulacao.atualizado_em.desc()))
    empresas = [{"id": e.id, "cnpj": e.cnpj, "nome": e.apelido or e.razao_social, "atividade": _atividade_da_empresa(e),
                 "regime": _regime_da_empresa(e)}
                for e in db.scalars(select(Empresa).where(Empresa.escritorio_id == u.escritorio_id, Empresa.ativa.is_(True),
                                                          Empresa.is_contabilidade.is_(False)).order_by(Empresa.razao_social))]
    return {"simulacoes": [_sim_json(db, s) for s in sims], "empresas": empresas, "regimes": simulador.REGIMES,
            "classes": simulador.CLASSES, "ia": ia.disponivel(db), "aliquotas": simulador.aliquotas_reforma()}


class NovaSimulacao(BaseModel):
    empresa_id: int | None = None
    cnpj: str = ""
    nome: str = Field(default="", max_length=200)
    ano: int = Field(default=2026, ge=2024, le=2026)
    regime: Literal["simples", "presumido", "real"]
    atividade: str = Field(default="", max_length=200)


@router.post("/simulacoes", status_code=201)
def criar_simulacao(d: NovaSimulacao, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    empresa = None
    if d.empresa_id:
        empresa = db.get(Empresa, d.empresa_id)
        if empresa is None or empresa.escritorio_id != u.escritorio_id:
            raise HTTPException(404, "Empresa não encontrada.")
    cnpj = empresa.cnpj if empresa else _cnpj(d.cnpj)
    nome, atividade = d.nome.strip(), d.atividade.strip()
    if empresa:
        nome = nome or empresa.razao_social
        atividade = atividade or _atividade_da_empresa(empresa) or ""
    if not nome or not atividade:
        try:
            b = brasilapi.consultar(cnpj)["bruto"]
            nome = nome or (b.get("razao_social") or "").strip()
            if not atividade and b.get("cnae_fiscal"):
                atividade = f"{b['cnae_fiscal']} {b.get('cnae_fiscal_descricao') or ''}".strip()
        except brasilapi.BrasilApiErro:
            pass
    s = ReformaSimulacao(escritorio_id=u.escritorio_id, empresa_id=empresa.id if empresa else None, cnpj=cnpj,
                         nome=(nome or f"CNPJ {cnpj}")[:200], ano=d.ano, regime=d.regime, atividade=atividade[:200] or None,
                         premissas={}, situacao="montando", criado_por_id=u.id)
    db.add(s)
    db.commit()
    importado = None
    if empresa:
        importado = simulador.importar_do_sistema(db, s)
    return {**_sim_json(db, s), "importado": importado}


@router.get("/simulacoes/{sim_id}")
def ver_simulacao(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    return _sim_json(db, _sim(db, sim_id, u), completo=True)


class Premissas(BaseModel):
    crescimento_2027: float = Field(default=0.0, ge=-90, le=500)
    credito_simples: float = Field(default=1.0, ge=0, le=20)
    das_aliquota: float = Field(default=6.0, ge=0, le=40)
    das_anexo: Literal["I", "II", "III", "IV", "V"] | None = None


class DadosSimulacao(BaseModel):
    nome: str = Field(min_length=2, max_length=200)
    regime: Literal["simples", "presumido", "real"]
    atividade: str = Field(default="", max_length=200)
    premissas: Premissas = Premissas()


@router.put("/simulacoes/{sim_id}")
def alterar_simulacao(sim_id: int, d: DadosSimulacao, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    s.nome, s.regime, s.atividade = d.nome.strip(), d.regime, d.atividade.strip() or None
    s.premissas = d.premissas.model_dump()
    if s.resultado:
        simulador.calcular(db, s)
    db.commit()
    return _sim_json(db, s, completo=True)


@router.delete("/simulacoes/{sim_id}", status_code=204)
def apagar_simulacao(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    db.delete(s)
    db.commit()


@router.post("/simulacoes/{sim_id}/importar-sistema")
def importar_sistema(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    return simulador.importar_do_sistema(db, s)


@router.post("/simulacoes/{sim_id}/arquivos")
def enviar_arquivos(sim_id: int, arquivos: list[UploadFile] = File(...), u: Usuario = Depends(_usuario),
                    db: Session = Depends(sessao)):
    from app.fiscal.importacao import ErroArquivo
    s = _sim(db, sim_id, u)
    lidos, total = [], 0
    for a in arquivos[:20]:
        dados = a.file.read(MAX_ENVIO + 1)  # rota síncrona: ler os XMLs não para as outras telas
        total += len(dados)
        if len(dados) > MAX_ENVIO or total > MAX_ENVIO:
            raise HTTPException(413, "Os arquivos passam de 20 MB. Envie em partes.")
        lidos.append((a.filename or "arquivo.xml", dados))
    try:
        return simulador.importar_arquivos(db, s, lidos)
    except ErroArquivo as ex:
        raise HTTPException(422, str(ex)) from None


@router.delete("/simulacoes/{sim_id}/itens", status_code=204)
def limpar_itens(sim_id: int, origem: Literal["sistema", "arquivo"] | None = None, u: Usuario = Depends(_usuario),
                 db: Session = Depends(sessao)):
    simulador.limpar_itens(db, _sim(db, sim_id, u), origem)


@router.get("/simulacoes/{sim_id}/grupos")
def listar_grupos(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    return {"grupos": simulador.grupos(db, s), "classes": simulador.CLASSES,
            "classes_venda": sorted(simulador.CLASSES_VENDA), "classes_compra": sorted(simulador.CLASSES_COMPRA)}


class AlteracaoGrupo(BaseModel):
    classe: str | None = None
    reducao: float | None = Field(default=None, ge=0, le=100)
    limpar_reducao: bool = False


@router.put("/simulacoes/{sim_id}/grupos/{grupo}")
def alterar_grupo(sim_id: int, grupo: str, d: AlteracaoGrupo, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    try:
        n = simulador.alterar_grupo(db, s, grupo[:64], d.classe, d.reducao, d.limpar_reducao)
    except ValueError as ex:
        raise HTTPException(422, str(ex)) from None
    if not n:
        raise HTTPException(404, "Grupo não encontrado.")
    return {"itens": n}


@router.post("/simulacoes/{sim_id}/ia")
def classificar_ia(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    pendentes = simulador.para_ia(db, s)
    if not pendentes:
        return {"grupos": 0, "alterados": 0}
    try:
        classes = ia.classificar_compras(db, u.escritorio_id, u.id, s.atividade or "", pendentes)
    except ia.SemIa as ex:
        raise HTTPException(409, str(ex)) from None
    return {"grupos": len(pendentes), "alterados": simulador.aplicar_ia(db, s, classes)}


@router.post("/simulacoes/{sim_id}/calcular")
def calcular(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    if not db.scalar(select(func.count()).select_from(ReformaItem).where(ReformaItem.simulacao_id == s.id)):
        raise HTTPException(409, "Inclua as notas do ano antes de calcular.")
    simulador.calcular(db, s)
    return _sim_json(db, s, completo=True)


@router.post("/simulacoes/{sim_id}/comentario")
def comentar(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    if not s.resultado:
        raise HTTPException(409, "Calcule a simulação antes.")
    r = dict(s.resultado)
    resumo = {"regime": r["regime_nome"], "atividade": s.atividade, "totais": r["totais"], "aliquotas": r["aliquotas"],
              "simples": r.get("simples"), "pontos": [p["titulo"] + ": " + p["texto"] for p in r.get("pontos", [])]}
    try:
        r["comentario_ia"] = ia.comentar(db, u.escritorio_id, u.id, resumo)[:3000]
    except ia.SemIa as ex:
        raise HTTPException(409, str(ex)) from None
    s.resultado = r
    db.commit()
    return {"comentario": r["comentario_ia"]}


@router.get("/simulacoes/{sim_id}/pdf")
def baixar_pdf(sim_id: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    s = _sim(db, sim_id, u)
    if not s.resultado:
        raise HTTPException(409, "Calcule a simulação antes de gerar o PDF.")
    esc = db.get(Escritorio, u.escritorio_id)
    conteudo = relatorio.pdf(s, s.resultado, simulador.grupos(db, s), esc.nome if esc else "")
    nome = re.sub(r"[^A-Za-z0-9]+", "-", f"simulacao-reforma-{s.cnpj}-{s.ano}").strip("-")
    return Response(conteudo, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{nome}.pdf"'})


# ---------------------------------------------------------------------------------------------------------------
# Check-up de fornecedor
# ---------------------------------------------------------------------------------------------------------------

def _checkup(db: Session, cid: int, u: Usuario) -> FornecedorCheckup:
    c = db.get(FornecedorCheckup, cid)
    if c is None or c.escritorio_id != u.escritorio_id:
        raise HTTPException(404, "Check-up não encontrado.")
    return c


def _json(db: Session, c: FornecedorCheckup, aviso: str | None = None) -> dict:
    return {**fornecedor.json_checkup(c, cnd.ultima(db, c.escritorio_id, c.cnpj)), "aviso": aviso}


@router.get("/fornecedores")
def listar_checkups(u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    itens = db.scalars(select(FornecedorCheckup).where(FornecedorCheckup.escritorio_id == u.escritorio_id)
                       .order_by(FornecedorCheckup.consultado_em.desc()))
    consultas = cnd.ultimas(db, u.escritorio_id)
    return {"checkups": [fornecedor.json_checkup(c, consultas.get(c.cnpj)) for c in itens],
            "certidoes": cnd.consumo(db, u.escritorio_id)}


class PedidoCheckup(BaseModel):
    cnpj: str = Field(max_length=20)


def _terminar_certidao(consulta_id: int) -> None:
    with nova_sessao() as db:
        fornecedor.concluir_certidao(db, consulta_id)


def _rodar_checkup(db: Session, u: Usuario, cnpj: str, tarefas: BackgroundTasks, forcar: bool = False) -> dict:
    """Dados públicos na hora; a certidão (que tem custo e demora até 1 minuto) sai em segundo plano."""
    chave = f"esc:{u.escritorio_id}"
    if limite_checkup.bloqueado(chave):
        raise HTTPException(429, "Muitos check-ups nesta hora. Tente de novo mais tarde.")
    limite_checkup.falhou(chave)
    try:
        c = fornecedor.checar(db, u.escritorio_id, cnpj, u.id)
    except brasilapi.BrasilApiErro as ex:
        db.rollback()
        raise HTTPException(404 if ex.nao_encontrado else 502,
                            "CNPJ não encontrado nos dados públicos." if ex.nao_encontrado else
                            "A consulta de CNPJ não respondeu agora. Tente de novo em instantes.") from None
    aviso = None
    if cnd.em_andamento(cnd.ultima(db, u.escritorio_id, cnpj)):
        pass  # já está a caminho
    elif fornecedor.precisa_certidao(c, forcar):
        if not cnd.ligada():
            aviso = "A consulta automática de certidão ainda não está ligada: o check-up fica sem nota."
        else:
            try:
                tarefas.add_task(_terminar_certidao, cnd.reservar(db, u.escritorio_id, cnpj, "pessoa").id)
            except cnd.LimiteCnd as ex:
                aviso = str(ex)
    elif forcar and c.cnd and not (c.nota == 0):
        aviso = "A certidão deste fornecedor já foi consultada hoje. Os outros dados foram atualizados."
    return _json(db, c, aviso)


@router.post("/fornecedores", status_code=201)
def novo_checkup(d: PedidoCheckup, tarefas: BackgroundTasks, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    return _rodar_checkup(db, u, _cnpj(d.cnpj), tarefas)


@router.get("/fornecedores/das-notas")
def fornecedores_das_notas(u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    lista = fornecedor.fornecedores_das_notas(db, u.escritorio_id)
    feitos = {c.cnpj: c for c in db.scalars(select(FornecedorCheckup).where(FornecedorCheckup.escritorio_id == u.escritorio_id))}
    for f in lista:
        c = feitos.get(f["cnpj"])
        nota, letra = fornecedor.situacao_atual(c) if c else (None, None)
        f["checkup"] = {"id": c.id, "nota": nota, "faixa": letra} if c else None
    return {"fornecedores": lista}


@router.get("/fornecedores/{cid}")
def ver_checkup(cid: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    return _json(db, _checkup(db, cid, u))


@router.post("/fornecedores/{cid}/atualizar")
def atualizar_checkup(cid: int, tarefas: BackgroundTasks, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    """Dados públicos e certidão novos (gasta 1 certidão do plano, salvo se a última for de hoje)."""
    return _rodar_checkup(db, u, _checkup(db, cid, u).cnpj, tarefas, forcar=True)


@router.get("/fornecedores/{cid}/cnd.pdf")
def baixar_certidao(cid: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    c = _checkup(db, cid, u)
    q = db.get(CndConsulta, (c.cnd or {}).get("consulta_id") or 0)
    if q is None or q.escritorio_id != u.escritorio_id or not q.tem_pdf or not cnd.arquivo(q).is_file():
        raise HTTPException(404, "O PDF desta certidão não está disponível.")
    return Response(cnd.arquivo(q).read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="CND-{c.cnpj}.pdf"'})


class Vigiar(BaseModel):
    vigiar: bool


@router.put("/fornecedores/{cid}/vigiar")
def vigiar(cid: int, d: Vigiar, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    c = _checkup(db, cid, u)
    c.vigiar = d.vigiar
    db.commit()
    return _json(db, c)


@router.delete("/fornecedores/{cid}", status_code=204)
def apagar_checkup(cid: int, u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    db.delete(_checkup(db, cid, u))
    db.commit()


# ---------------------------------------------------------------------------------------------------------------
# Monitor de créditos
# ---------------------------------------------------------------------------------------------------------------

@router.get("/creditos")
def monitor_creditos(empresa_id: int | None = None, inicio: date | None = None, fim: date | None = None,
                     u: Usuario = Depends(_usuario), db: Session = Depends(sessao)):
    hoje = datetime.now(timezone.utc).date()
    inicio = inicio or date(hoje.year, 1, 1)
    fim = fim or hoje
    if fim < inicio or (fim - inicio).days > 400:
        raise HTTPException(422, "Escolha um período de até 1 ano.")
    empresas = [{"id": e.id, "cnpj": e.cnpj, "nome": e.apelido or e.razao_social}
                for e in db.scalars(select(Empresa).where(Empresa.escritorio_id == u.escritorio_id, Empresa.ativa.is_(True))
                                    .order_by(Empresa.razao_social))]
    return {**creditos.resumo(db, u.escritorio_id, empresa_id, inicio, fim), "empresas": empresas}
