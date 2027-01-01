"""O que o usuário vê no início do sistema e em Configurações > Uso.

- `funcoes`: as funções que a pessoa mais usa (eventos de uso dos últimos 90 dias) e as que combinam com elas.
- `consumo`: o uso do plano no mês (XMLs, CNPJs, notas emitidas e certidões), com os últimos 6 meses.
Só leitura; nada aqui chama serviço de fora.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import monitoramento
from app.core import planos
from app.core import uso as uso_core
from app.core.escritorios import conta_empresa
from app.models import BuscaJob, Empresa, Escritorio, NotaEmitida, UsoEvento

DIAS = 90
# Funções que aparecem como atalho (o front tem o nome, o ícone e a rota de cada uma)
CATALOGO = ["notas", "entradas", "exportacao", "fechamento", "emissor", "emissor_nfe", "emissor_nfce", "lote", "recorrentes", "consulta", "assistente",
            "whatsapp_conectar", "mcp", "api", "empresas", "reforma", "reforma_simulador", "reforma_fornecedores",
            "reforma_produtos", "icms_entrada", "reforma_precificacao", "saidas_nfe"]
COM_IA = {"assistente", "whatsapp_conectar", "mcp"}
# Quem usa a chave costuma gostar destas
COMBINA = {
    "notas": ["fechamento", "exportacao", "entradas"],
    "exportacao": ["fechamento", "api"],
    "fechamento": ["exportacao", "reforma_simulador"],
    "emissor": ["whatsapp_conectar", "recorrentes", "assistente", "lote"],
    "emissor_nfe": ["saidas_nfe", "emissor_nfce", "entradas"],
    "saidas_nfe": ["emissor_nfe", "exportacao"],
    "emissor_nfce": ["emissor_nfe", "entradas"],
    "recorrentes": ["whatsapp_conectar", "lote"],
    "lote": ["recorrentes", "api"],
    "assistente": ["whatsapp_conectar", "mcp"],
    "whatsapp_conectar": ["assistente", "recorrentes"],
    "consulta": ["reforma_produtos", "reforma_simulador"],
    "entradas": ["icms_entrada", "reforma_simulador", "reforma_fornecedores"],
    "icms_entrada": ["entradas", "fechamento"],
    "reforma_precificacao": ["reforma_simulador", "reforma_produtos"],
    "empresas": ["fechamento", "exportacao"],
    "reforma": ["reforma_fornecedores", "reforma_simulador"],
    "reforma_simulador": ["reforma_fornecedores", "reforma_precificacao", "consulta"],
    "reforma_fornecedores": ["reforma_simulador"],
    "reforma_produtos": ["consulta", "reforma_simulador"],
    "api": ["mcp"],
    "mcp": ["api", "whatsapp_conectar"],
}
PADRAO = ["whatsapp_conectar", "emissor", "fechamento", "recorrentes", "assistente", "exportacao", "consulta",
          "reforma_simulador"]
# Rotas que contam como a mesma função do catálogo
APELIDOS = {"email": "emissor", "whatsapp_nota": "emissor", "assistente_arquivos": "assistente",
            "assistente_whatsapp": "whatsapp_conectar", "importacao_xml": "notas", "reforma_lote": "reforma_fornecedores",
            "reforma_creditos": "reforma"}


def _disponiveis(db: Session, esc: Escritorio | None) -> set[str]:
    ids = set(CATALOGO)
    if esc is None or planos.motivo_sem_ia(esc):
        ids -= COM_IA
    if esc is not None and conta_empresa(db, esc.id):
        ids.discard("empresas")
    return ids


def funcoes(db: Session, escritorio_id: int, usuario_id: int, agora: datetime | None = None) -> dict:
    agora = agora or datetime.now(timezone.utc)
    esc = db.get(Escritorio, escritorio_id)
    livres = _disponiveis(db, esc)
    linhas = db.execute(select(UsoEvento.tipo, UsoEvento.nome, func.count())
                        .where(UsoEvento.usuario_id == usuario_id, UsoEvento.momento >= agora - timedelta(days=DIAS),
                               UsoEvento.tipo.in_(("pagina", "acao")))
                        .group_by(UsoEvento.tipo, UsoEvento.nome)).all()
    vezes: Counter[str] = Counter()
    for tipo, nome, n in linhas:
        fid = monitoramento.funcao_da_rota(nome) if tipo == "pagina" else monitoramento.funcao_da_acao(nome)
        fid = APELIDOS.get(fid or "", fid)
        if fid in livres:
            vezes[fid] += int(n)
    mais = [{"id": f, "vezes": n} for f, n in vezes.most_common(6)]
    usadas = set(vezes)
    sugeridas: list[dict] = []
    for f, _ in vezes.most_common():
        for s in COMBINA.get(f, []):
            if s in livres and s not in usadas and all(x["id"] != s for x in sugeridas):
                sugeridas.append({"id": s, "por": f})
    for s in PADRAO:
        if s in livres and s not in usadas and all(x["id"] != s for x in sugeridas):
            sugeridas.append({"id": s, "por": None})
    return {"mais_usadas": mais, "sugeridas": sugeridas[:4]}


def _meses(agora: datetime, n: int) -> list[datetime]:
    ini = uso_core.inicio_do_mes(agora)
    saida = [ini]
    for _ in range(n - 1):
        ini = (ini - timedelta(days=1)).replace(day=1)
        saida.append(ini)
    return list(reversed(saida))


def consumo(db: Session, escritorio_id: int, agora: datetime | None = None) -> dict:
    agora = agora or datetime.now(timezone.utc)
    esc = db.get(Escritorio, escritorio_id)
    meses = _meses(agora, 6)
    chave = [m.strftime("%Y-%m") for m in meses]
    xmls = dict.fromkeys(chave, 0)
    jobs = db.execute(select(BuscaJob.iniciado_em, BuscaJob.docs_recebidos)
                      .join(Empresa, Empresa.id == BuscaJob.empresa_id)
                      .where(Empresa.escritorio_id == escritorio_id, BuscaJob.tipo == "incremental",
                             BuscaJob.iniciado_em >= meses[0])).all()
    for quando, n in jobs:
        if quando is None:
            continue
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=timezone.utc)
        k = quando.astimezone(uso_core.BRASILIA).strftime("%Y-%m")
        if k in xmls:
            xmls[k] += int(n or 0)
    notas = dict.fromkeys(chave, 0)
    for (quando,) in db.execute(select(NotaEmitida.autorizado_em).where(
            NotaEmitida.escritorio_id == escritorio_id, NotaEmitida.ambiente == 1,
            NotaEmitida.autorizado_em.is_not(None), NotaEmitida.autorizado_em >= meses[0])).all():
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=timezone.utc)
        k = quando.astimezone(uso_core.BRASILIA).strftime("%Y-%m")
        if k in notas:
            notas[k] += 1
    plano = planos.resumo(db, escritorio_id)
    certidoes = None
    if esc is not None and planos.limite_cnds(esc) > 0:
        from app.reforma import cnd
        c = cnd.consumo(db, escritorio_id)
        certidoes = {"usadas": c["usadas"], "limite": c["limite"], "teste": c["teste"]}
    return {
        "mes": chave[-1],
        "xmls": uso_core.resumo(db, escritorio_id),
        "plano": plano,
        "cnpjs": planos.cnpjs_em_uso(db, escritorio_id),
        "serie": [{"mes": k, "xmls": xmls[k], "notas": notas[k]} for k in chave],
        "certidoes": certidoes,
    }
