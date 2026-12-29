"""O que o atendimento sabe da base do Contask: leads do site, contas e o uso de cada conta (monitoramento).

- `sincronizar` traz para o atendimento quem deixou o WhatsApp no site (formulário do teste grátis, ofertas, lista
  de espera) e ainda não tem conversa: o contato nasce sem mensagem, e o primeiro contato sai pela cadência
  (cadencia.py), sugerido para a equipe aprovar, salvo se o envio automático estiver ligado.
- `uso_da_conta` resume o que a conta já fez (empresas, certificado, buscas, notas emitidas, recorrentes, últimos
  acessos e telas usadas), para a Luiza, o gestor e as retomadas falarem do momento real de cada pessoa.
Conta de demonstração fica de fora.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.atendimento import contatos
from app.core import escritorios as regras
from app.models import (
    AtContato, BuscaJob, Certificado, Empresa, Escritorio, Exportacao, Lead, NotaEmitida, NotaRecorrente, UsoEvento,
    agora,
)

DIAS_LEADS = 30  # leads do site mais antigos que isso não entram (não é para disparar para a base inteira)
RESULTADOS_LEAD = ("conta_criada", "oferta", "plano_personalizado", "lista_espera", "email_existente")


def _utc(dt):
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def sincronizar(db: Session, dias: int = DIAS_LEADS) -> int:
    """Cria o contato de quem deixou o WhatsApp no site e nunca falou com a gente. Devolve quantos criou."""
    desde = agora() - timedelta(days=dias)
    n = 0
    for lead in db.scalars(select(Lead).where(Lead.criado_em >= desde, Lead.resultado.in_(RESULTADOS_LEAD))
                           .order_by(Lead.criado_em)):
        tel = contatos.telefone(lead.telefone)
        if tel is None or contatos.achar(db, tel) is not None:
            continue
        esc = db.get(Escritorio, lead.escritorio_id) if lead.escritorio_id else None
        if esc is not None and esc.demonstracao:
            continue
        c = AtContato(telefone=tel, nome=lead.contato or None, empresa=lead.nome, email=lead.email,
                      segmento=lead.segmento, escritorio_id=esc.id if esc else None, lead_id=lead.id, origem="site",
                      etapa="novo", optout=False, precisa_humano=False, followups_seguidos=0,
                      como_conheceu=_canal(lead.origem))
        db.add(c)
        db.flush()
        aplicar_qualificacao(db, lead, c)
        if esc is not None:
            t = contatos.tipo(db, c)
            c.etapa = {"teste": "teste", "cliente": "cliente"}.get(t, "convidado")
            if t == "teste" and ativada(db, esc.id):
                c.etapa = "ativado"
        n += 1
    db.commit()
    return n


def aplicar_qualificacao(db: Session, lead: Lead, c: AtContato | None = None) -> None:
    """Leva as respostas da segunda etapa do formulário (api/leads.QUALIFICACAO) para o contato da Luiza."""
    from app.api.leads import COMO_CONHECEU, QUALIFICACAO, texto_qualificacao
    q = lead.qualificacao or {}
    if not q:
        return
    if c is None:
        c = db.scalar(select(AtContato).where(AtContato.lead_id == lead.id))
        if c is None:
            tel = contatos.telefone(lead.telefone)
            c = contatos.achar(db, tel) if tel else None
    if c is None:
        return  # o contato nasce na próxima sincronização, já com as respostas
    r, perguntas = q.get("respostas") or {}, QUALIFICACAO.get(q.get("perfil") or "", {})
    rot = lambda k: perguntas[k][1].get(r[k], r[k]) if k in r and k in perguntas else None  # noqa: E731
    if q.get("perfil") == "contador":
        c.perfil = c.perfil or "escritorio"
        c.porte = c.porte or (f"{rot('empresas')} empresas" if rot("empresas") else None)
        c.dor = c.dor or rot("dor")
    elif q.get("perfil") == "empresa":
        c.perfil = c.perfil or ("mei" if r.get("regime") == "mei" else "pj")
        c.porte = c.porte or rot("regime")
        c.volume_mes = c.volume_mes or {"ate_10": 10, "11_50": 50, "51_200": 200, "acima_200": 300}.get(r.get("notas"))
    else:
        c.porte = c.porte or rot("faturamento")
    if q.get("cidade") and not c.municipio:
        c.municipio = q["cidade"]
    if q.get("como_conheceu") and not c.como_conheceu:
        c.como_conheceu = COMO_CONHECEU.get(q["como_conheceu"])
    linha = f"Formulário do teste: {texto_qualificacao(q)}"
    if linha not in (c.observacoes or ""):
        c.observacoes = ((c.observacoes + "\n") if c.observacoes else "") + linha


def _canal(origem: str | None) -> str | None:
    """utm_source da página do formulário (ou a própria página)."""
    o = origem or ""
    if "utm_source=" in o:
        return o.split("utm_source=", 1)[1].split("&", 1)[0][:120] or None
    return ("site " + o.split("?", 1)[0])[:120] if o else None


def ativada(db: Session, esc_id: int) -> bool:
    """Marco de ativação do playbook: primeira nota emitida ou primeira recorrência configurada."""
    return bool(db.scalar(select(NotaEmitida.id).where(NotaEmitida.escritorio_id == esc_id).limit(1))
                or db.scalar(select(NotaRecorrente.id).where(NotaRecorrente.escritorio_id == esc_id).limit(1)))


def uso_da_conta(db: Session, esc_id: int) -> dict:
    esc = db.get(Escritorio, esc_id)
    if esc is None:
        return {}
    # Na conta de empresa a própria empresa fica marcada como is_contabilidade: ela conta (não há clientes)
    filtro_emp = [Empresa.escritorio_id == esc_id, Empresa.ativa.is_(True)]
    if esc.tipo != "empresa":
        filtro_emp.append(Empresa.is_contabilidade.is_(False))
    empresas = db.scalar(select(func.count()).select_from(Empresa).where(*filtro_emp)) or 0
    certificados = db.scalar(select(func.count()).select_from(Certificado).where(Certificado.escritorio_id == esc_id)) or 0
    buscas = db.scalar(select(func.count()).select_from(BuscaJob).join(Empresa, Empresa.id == BuscaJob.empresa_id)
                       .where(Empresa.escritorio_id == esc_id, BuscaJob.status == "concluido")) or 0
    exportacoes = db.scalar(select(func.count()).select_from(Exportacao).join(Empresa, Empresa.id == Exportacao.empresa_id)
                            .where(Empresa.escritorio_id == esc_id)) or 0
    notas = dict(db.execute(select(NotaEmitida.situacao, func.count()).where(NotaEmitida.escritorio_id == esc_id)
                            .group_by(NotaEmitida.situacao)).all())
    recorrentes = db.scalar(select(func.count()).select_from(NotaRecorrente).where(
        NotaRecorrente.escritorio_id == esc_id)) or 0
    ultimo = _utc(db.scalar(select(func.max(UsoEvento.momento)).where(UsoEvento.escritorio_id == esc_id)))
    desde = agora() - timedelta(days=30)
    dias_ativos = len({_utc(m).astimezone(regras.BRASILIA).date() for (m,) in db.execute(
        select(UsoEvento.momento).where(UsoEvento.escritorio_id == esc_id, UsoEvento.momento >= desde))})
    from app.monitoramento import FUNCOES, funcao_da_acao, funcao_da_rota
    rotulo = {f[0]: f[1] for f in FUNCOES}
    funcoes: Counter = Counter()
    for tipo, nome in db.execute(select(UsoEvento.tipo, UsoEvento.nome).where(
            UsoEvento.escritorio_id == esc_id, UsoEvento.momento >= desde, UsoEvento.tipo.in_(("pagina", "acao")))):
        fid = funcao_da_rota(nome) if tipo == "pagina" else funcao_da_acao(nome)
        if fid:
            funcoes[rotulo.get(fid, fid)] += 1
    criada = _utc(esc.criado_em)
    return {
        "dias_de_conta": (agora() - criada).days if criada else None,
        "situacao": esc.situacao, "teste_ate": esc.teste_ate, "plano": esc.plano, "tipo": esc.tipo,
        "empresas": empresas, "certificados": certificados, "buscas_concluidas": buscas, "exportacoes": exportacoes,
        "notas_autorizadas": notas.get("autorizada", 0), "notas_rejeitadas": notas.get("rejeitada", 0),
        "recorrentes": recorrentes, "ativada": ativada(db, esc_id),
        "ultimo_acesso": ultimo, "dias_ativos_30": dias_ativos,
        "telas_mais_usadas": [n for n, _ in funcoes.most_common(5)],
    }


def texto_uso(u: dict) -> str:
    """Uma linha para o prompt da Luiza, do gestor e das retomadas."""
    if not u:
        return "sem dados de uso"
    ult = u.get("ultimo_acesso")
    partes = [
        f"conta com {u['dias_de_conta']} dias" if u.get("dias_de_conta") is not None else None,
        (("empresa própria cadastrada" if u["empresas"] else "empresa própria ainda não cadastrada")
         + " (conta de empresa: emite as notas da própria empresa, não cadastra clientes)"
         if u.get("tipo") == "empresa" else f"{u['empresas']} empresa(s) cliente(s) cadastrada(s)"),
        "certificado cadastrado" if u["certificados"] else "sem certificado",
        f"{u['buscas_concluidas']} busca(s) de notas concluída(s)",
        f"{u['notas_autorizadas']} nota(s) emitida(s)" + (f", {u['notas_rejeitadas']} rejeitada(s)" if u["notas_rejeitadas"] else ""),
        f"{u['recorrentes']} recorrência(s)" if u["recorrentes"] else None,
        "ativada (já emitiu nota ou configurou recorrência)" if u["ativada"] else "ainda não ativou (sem nota emitida nem recorrência)",
        f"último acesso em {ult.astimezone(regras.BRASILIA):%d/%m/%Y}" if ult else "nunca acessou depois do cadastro",
        f"{u['dias_ativos_30']} dia(s) de uso nos últimos 30",
        ("telas mais usadas: " + ", ".join(u["telas_mais_usadas"])) if u.get("telas_mais_usadas") else None,
    ]
    return "; ".join(p for p in partes if p)


def proximo_passo(u: dict) -> str:
    """Onde a pessoa parou no caminho do playbook (conta, empresa, certificado, primeira nota)."""
    if not u:
        return "criar a conta"
    if not u.get("ultimo_acesso"):
        return "entrar no sistema pela primeira vez (o acesso foi por e-mail)"
    da_empresa = u.get("tipo") == "empresa"
    if not u["empresas"]:
        return "cadastrar a própria empresa (Minha empresa)" if da_empresa else "cadastrar a primeira empresa cliente"
    if not u["certificados"]:
        return ("enviar o certificado digital da empresa (Minha empresa)" if da_empresa
                else "cadastrar o certificado digital ou a procuração (na tela Empresas)")
    if not u["ativada"]:
        return "emitir a primeira nota ou configurar uma recorrência"
    return "usar no dia a dia e escolher o plano"


def antes(momento: datetime | None, horas: float) -> bool:
    m = _utc(momento)
    return m is not None and agora() - m < timedelta(hours=horas)
