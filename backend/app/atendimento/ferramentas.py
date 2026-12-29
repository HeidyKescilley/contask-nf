"""Ferramentas da Luiza. Tudo vale só para o contato da conversa: nenhuma ferramenta vê outra conta.

Na simulação (Administração > Atendimento > Testar a Luiza) nada é gravado nem enviado: as ferramentas devolvem
o que fariam.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.atendimento import configuracao, contatos
from app.core import escritorios as regras
from app.core import planos
from app.models import (
    AtAcao, AtContato, AtFollowup, Assinatura, Cobranca, DescontoAssinatura, Escritorio, Usuario, agora,
)

log = logging.getLogger("contask.atendimento")

SEGMENTOS = {"contabilidade", "bpo", "financeiro", "empresa"}


@dataclass
class Contexto:
    db: Session
    contato: AtContato
    ultima_entrada_id: int = 0  # id da última mensagem recebida (para confirmar troca de plano)
    simulacao: bool = False
    chamou_humano: bool = False
    acoes: list[str] = field(default_factory=list)


def _def(nome: str, descricao: str, props: dict | None = None, obrig: list[str] | None = None) -> dict:
    return {"name": nome, "description": descricao,
            "schema": {"type": "object", "properties": props or {}, "required": obrig or [], "additionalProperties": False}}


DEFINICOES = [
    _def("registrar_lead", "Guarda cada resposta da qualificação assim que a pessoa responde (só os campos novos) e a "
         "etapa do funil: conversando (qualificando), qualificado (perfil e dor conhecidos), convidado (recebeu o "
         "convite do teste), frio (sem resposta) ou perdido (sem interesse, com o motivo).", {
             "nome": {"type": "string"}, "empresa": {"type": "string"}, "email": {"type": "string"},
             "segmento": {"type": "string", "enum": sorted(SEGMENTOS)},
             "perfil": {"type": "string", "enum": sorted(contatos.PERFIS),
                        "description": "pf (sem CNPJ), mei, pj (outra empresa) ou escritorio (contabilidade/BPO)"},
             "porte": {"type": "string", "description": "Regime da empresa (MEI, Simples...) ou quantos clientes o "
                                                        "escritório atende"},
             "rotina": {"type": "string", "description": "Como emite as notas hoje (site da prefeitura, contador, sistema X)"},
             "volume_mes": {"type": "integer", "minimum": 0, "description": "Notas por mês, aproximado"},
             "dor": {"type": "string", "description": "O que mais dá trabalho hoje, em uma frase"},
             "municipio": {"type": "string", "description": "Cidade/UF onde emite as notas"},
             "como_conheceu": {"type": "string", "description": "Instagram, LinkedIn, site, indicação, grupo de "
                                                               "WhatsApp, evento, Google..."},
             "interesse": {"type": "string", "description": "O que a pessoa precisa, em uma frase"},
             "motivo_perda": {"type": "string", "description": "Só com etapa perdido: preço, cidade não atendida, sem "
                                                              "interesse, sem CNPJ..."},
             "etapa": {"type": "string", "enum": ["conversando", "qualificado", "convidado", "frio", "perdido"]}}),
    _def("agendar_followup", "Agenda uma retomada: quando a pessoa pede para ser chamada depois (use quando, no dia e "
         "horário combinados) ou para a conversa parar sem decisão (use dias).", {
        "dias": {"type": "number", "minimum": 0.5, "maximum": 30},
        "quando": {"type": "string", "description": "Dia e hora combinados, dd/mm/aaaa hh:mm (Brasília)"},
        "motivo": {"type": "string"},
        "mensagem": {"type": "string", "description": "Mensagem curta que retoma de onde parou"}}, ["motivo", "mensagem"]),
    _def("chamar_humano", "Passa a conversa para a equipe: avisa no WhatsApp quem cuida do atendimento e você para de "
         "responder esta pessoa até um humano assumir. Use quando não conseguir resolver, quando o assunto não está "
         "previsto (desconto, negociação, cancelamento, reembolso, erro do sistema, reclamação) ou a pessoa pedir.", {
             "motivo": {"type": "string", "description": "O que a equipe precisa saber, em uma ou duas frases"}}, ["motivo"]),
    _def("parar_mensagens", "A pessoa pediu para não receber mais mensagens (comunicados, retomadas e ofertas)."),
    _def("criar_teste_gratis", "Cria a conta de teste grátis de 14 dias e manda o acesso para o e-mail informado.", {
        "nome": {"type": "string", "description": "Nome do escritório ou da empresa"},
        "email": {"type": "string"},
        "segmento": {"type": "string", "enum": sorted(SEGMENTOS),
                     "description": "contabilidade, bpo ou financeiro cuidam de vários CNPJs; empresa é a própria empresa"}},
         ["nome", "email", "segmento"]),
    _def("verificar_cliente", "Quem diz que já tem conta e o número não está ligado a ela: manda um código para o e-mail "
         "de acesso. Depois use confirmar_codigo.", {"email": {"type": "string"}}, ["email"]),
    _def("confirmar_codigo", "Confere o código de 6 dígitos que a pessoa recebeu no e-mail e liga este número à conta.",
         {"codigo": {"type": "string"}}, ["codigo"]),
    _def("ver_conta", "Situação da conta ligada a este número: plano, teste, bloqueio, mensalidade, cobranças em aberto, "
         "desconto e planos disponíveis."),
    _def("segunda_via", "Links das cobranças em aberto (fatura com boleto e Pix) da conta ligada a este número."),
    _def("conferir_pagamento", "Confere no Asaas se o pagamento já entrou e, se entrou, libera o acesso. Use quando a "
         "pessoa diz que pagou ou manda comprovante."),
    _def("trocar_plano", "Contrata ou troca o plano da conta. Primeiro chame com confirmado=false para ter o resumo e "
         "mostrar à pessoa; só depois que ela disser sim, chame de novo com confirmado=true e os mesmos dados.", {
             "plano": {"type": "string", "enum": list(planos.PLANOS)},
             "forma": {"type": "string", "enum": ["PIX", "BOLETO", "CREDIT_CARD"]},
             "documento": {"type": "string", "description": "CPF ou CNPJ para a cobrança, se a conta ainda não tiver"},
             "confirmado": {"type": "boolean"}}, ["plano", "confirmado"]),
]
NOMES = {d["name"] for d in DEFINICOES}


def _brl(v) -> str:
    return f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def executar(ctx: Contexto, nome: str, args: dict) -> dict:
    if nome not in NOMES:
        return {"erro": "Ferramenta desconhecida."}
    try:
        r = globals()[f"_t_{nome}"](ctx, args or {})
    except HTTPException as e:
        r = {"erro": str(e.detail)}
    except Exception:  # noqa: BLE001 - a conversa continua; a equipe vê no log
        log.exception("Ferramenta %s falhou", nome)
        ctx.db.rollback()
        r = {"erro": "Não deu certo agora. Chame a equipe se for importante."}
    if not ctx.simulacao:
        resumo = str(r.get("erro") or r.get("ok") or r.get("resultado") or "ok")[:300]
        entrada = {k: v for k, v in (args or {}).items() if k not in ("codigo", "documento")}
        ctx.db.add(AtAcao(contato_id=ctx.contato.id, ferramenta=nome, entrada=entrada or None, resultado=resumo))
        ctx.db.flush()
    ctx.acoes.append(nome)
    return r


# --- lead e conversa ------------------------------------------------------------------------------

def _t_registrar_lead(ctx: Contexto, a: dict) -> dict:
    c = ctx.contato
    if ctx.simulacao:
        return {"ok": "Dados guardados (simulação)."}
    tamanhos = {"nome": 200, "empresa": 200, "interesse": 300, "porte": 120, "rotina": 300, "dor": 300,
                "municipio": 120, "como_conheceu": 120, "motivo_perda": 200}
    for campo, n in tamanhos.items():
        if str(a.get(campo) or "").strip():
            setattr(c, campo, " ".join(str(a[campo]).split())[:n])
    if (a.get("email") or "").strip():
        c.email = a["email"].strip().lower()[:200]
    if a.get("segmento") in SEGMENTOS:
        c.segmento = a["segmento"]
    if a.get("perfil") in contatos.PERFIS:
        c.perfil = a["perfil"]
    try:
        if a.get("volume_mes") not in (None, ""):
            c.volume_mes = max(0, min(int(a["volume_mes"]), 1_000_000))
    except (TypeError, ValueError):
        pass
    etapa = a.get("etapa")
    # conta criada (teste, ativado, cliente) não volta para etapa de lead
    if etapa in ("conversando", "qualificado", "convidado", "frio", "perdido") and \
            (c.etapa not in ("teste", "ativado", "cliente") or etapa == "perdido" and not c.escritorio_id):
        c.etapa = etapa
    grande = configuracao.obter(ctx.db).escritorio_grande or 0
    if c.perfil == "escritorio" and grande and _numero(c.porte) >= grande:
        return {"ok": f"Dados guardados. Escritório com {grande} clientes ou mais: pelo playbook, passe para a equipe "
                      "(chamar_humano) depois de convidar para o teste."}
    return {"ok": "Dados guardados."}


def _numero(texto: str | None) -> int:
    import re
    m = re.search(r"\d+", (texto or "").replace(".", ""))
    return int(m.group()) if m else 0


def _t_agendar_followup(ctx: Contexto, a: dict) -> dict:
    texto = (a.get("mensagem") or "").strip()
    if not texto:
        return {"erro": "Escreva a mensagem da retomada."}
    quando = None
    if (a.get("quando") or "").strip():
        try:
            quando = datetime.strptime(a["quando"].strip(), "%d/%m/%Y %H:%M").replace(tzinfo=regras.BRASILIA)
        except ValueError:
            return {"erro": "Use dd/mm/aaaa hh:mm em quando."}
        if quando <= agora() or quando > agora() + timedelta(days=60):
            return {"erro": "O horário combinado precisa estar entre agora e os próximos 60 dias."}
    dias = min(max(float(a.get("dias") or 2), 0.5), 30)
    momento = quando.astimezone(timezone.utc) if quando else agora() + timedelta(days=dias)
    rotulo = f"para {quando:%d/%m/%Y às %H:%M}" if quando else f"para daqui a {dias:g} dias"
    if ctx.simulacao:
        return {"ok": f"Retomada agendada {rotulo} (simulação)."}
    db, c = ctx.db, ctx.contato
    for f in db.scalars(select(AtFollowup).where(AtFollowup.contato_id == c.id,
                                                  AtFollowup.situacao.in_(("sugerido", "agendado")))):
        f.situacao = "descartado"  # vale a retomada mais nova
    from app.atendimento.apresentacao import corrigir
    db.add(AtFollowup(contato_id=c.id, quando=momento, motivo=(a.get("motivo") or "")[:300],
                      texto=corrigir(texto), situacao="agendado", origem="combinado" if quando else "luiza"))
    return {"ok": f"Retomada agendada {rotulo}." + (" Confirme o dia e o horário com a pessoa." if quando else
                                                   " Não precisa avisar a pessoa.")}


def _t_chamar_humano(ctx: Contexto, a: dict) -> dict:
    motivo = (a.get("motivo") or "").strip()[:300] or "A Luiza pediu ajuda."
    ctx.chamou_humano = True
    if ctx.simulacao:
        return {"ok": "Equipe avisada (simulação). Diga à pessoa que alguém da equipe vai continuar a conversa."}
    from app.atendimento import luiza
    avisados = luiza.chamar_equipe(ctx.db, ctx.contato, motivo)
    extra = "" if avisados else " (nenhum número da equipe configurado: a conversa ficou marcada no painel)"
    return {"ok": "Equipe avisada" + extra + ". Diga à pessoa, com naturalidade, que alguém da equipe vai continuar "
                  "a conversa por aqui em breve. Não prometa horário."}


def _t_parar_mensagens(ctx: Contexto, a: dict) -> dict:
    if not ctx.simulacao:
        ctx.contato.optout = True
        for f in ctx.db.scalars(select(AtFollowup).where(AtFollowup.contato_id == ctx.contato.id,
                                                         AtFollowup.situacao.in_(("sugerido", "agendado")))):
            f.situacao = "descartado"
    return {"ok": "Pronto: esta pessoa não recebe mais mensagens ativas. Ela ainda pode chamar quando quiser."}


# --- teste grátis ---------------------------------------------------------------------------------

def _t_criar_teste_gratis(ctx: Contexto, a: dict) -> dict:
    import re

    from app.api import leads as leads_api
    from app.core import autenticacao as auth
    from app.core.config import config
    from app.models import EscritorioEvento, Lead
    db, c = ctx.db, ctx.contato
    if c.escritorio_id:
        return {"erro": "Este número já está ligado a uma conta. Ajude a pessoa a entrar (esqueceu a senha: chame a equipe)."}
    email = auth.normalizar_email(a.get("email") or "")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return {"erro": "E-mail inválido. Peça o e-mail de novo."}
    nome = " ".join((a.get("nome") or "").split())[:200]
    if len(nome) < 2:
        return {"erro": "Falta o nome do escritório ou da empresa."}
    segmento = {"empresa": "nenhum"}.get(a.get("segmento"), a.get("segmento"))
    if segmento not in leads_api.SEGMENTOS:
        return {"erro": "Pergunte se é contabilidade, BPO, financeiro ou a própria empresa."}
    if db.scalar(select(Usuario.id).where(Usuario.email == email)):
        return {"erro": "Já existe conta com esse e-mail. A pessoa pode entrar em https://app.contasknf.com.br; "
                        "se esqueceu a senha, use verificar_cliente e depois chame a equipe."}
    if ctx.simulacao:
        return {"ok": f"Conta de teste criada para {email} (simulação). O acesso chega por e-mail."}
    senha = auth.senha_aleatoria()
    u = auth.criar_usuario(db, email, nome, senha, trocar_senha=True, novo_escritorio=nome,
                           tipo=leads_api.TIPO_DA_CONTA[segmento])
    esc = db.get(Escritorio, u.escritorio_id)
    regras.iniciar_teste(esc, config().lead_teste_dias)
    local = c.telefone[2:] if c.telefone.startswith("55") else c.telefone
    lead = Lead(nome=nome, segmento=segmento, email=email, telefone=local[:20], origem="WhatsApp (atendimento)",
                resultado="conta_criada", email_status="pendente", escritorio_id=esc.id, usuario_id=u.id,
                contato=c.nome or contatos.nome_perfil(c.nome_whatsapp))
    db.add(lead)
    db.add(EscritorioEvento(escritorio_id=esc.id, tipo="criado", descricao=(
        f"Conta de {regras.TIPO_ROTULO[esc.tipo].lower()} criada pelo atendimento no WhatsApp, teste até "
        f"{esc.teste_ate:%d/%m/%Y}, usuário {email}")))
    db.flush()
    c.escritorio_id, c.lead_id, c.email, c.etapa = esc.id, lead.id, email, "teste"
    c.empresa = c.empresa or nome
    db.commit()
    status = leads_api.enviar_acesso(lead.id, senha)  # a senha só existe aqui, até o e-mail sair
    del senha
    if status != "enviado":
        return {"ok": f"Conta criada (teste até {esc.teste_ate:%d/%m/%Y}), mas o e-mail com o acesso não saiu. "
                      "Diga que a equipe vai mandar o acesso e use chamar_humano."}
    return {"ok": f"Conta criada, teste até {esc.teste_ate:%d/%m/%Y}. O acesso (e-mail e senha provisória) foi para "
                  f"{email}; no primeiro acesso o sistema pede uma senha nova. Endereço: https://app.contasknf.com.br"}


# --- verificação do cliente -----------------------------------------------------------------------

CODIGO_MIN = 15
TENTATIVAS = 5


def _hash(codigo: str) -> str:
    return hashlib.sha256(codigo.encode()).hexdigest()


def _t_verificar_cliente(ctx: Contexto, a: dict) -> dict:
    from app.core import autenticacao as auth
    from app.core import email as correio
    db, c = ctx.db, ctx.contato
    email = auth.normalizar_email(a.get("email") or "")
    u = db.scalar(select(Usuario).where(Usuario.email == email, Usuario.ativo.is_(True),
                                        Usuario.escritorio_id.is_not(None)))
    resposta = {"ok": "Se esse e-mail tiver conta, chegou um código de 6 dígitos nele (vale 15 minutos). Peça o código."}
    if ctx.simulacao or u is None:
        return resposta  # não revela se o e-mail existe
    if not correio.configurado():
        return {"erro": "O envio de e-mail não está disponível agora. Chame a equipe para confirmar a conta."}
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    c.pendente = {**(c.pendente or {}), "verificacao": {
        "hash": _hash(codigo), "usuario_id": u.id, "ate": (agora() + timedelta(minutes=CODIGO_MIN)).isoformat(),
        "tentativas": 0}}
    try:
        correio.enviar(u.email, "Código para o atendimento do Contask NF",
                       f"Olá, {u.nome}!\n\nSeu código para confirmar a conta no atendimento do Contask NF pelo WhatsApp "
                       f"é {codigo}. Ele vale {CODIGO_MIN} minutos.\n\nSe não foi você, ignore este e-mail.\n\nEquipe Contask NF")
    except correio.ErroEmail:
        return {"erro": "O e-mail com o código não saiu. Chame a equipe para confirmar a conta."}
    return resposta


def _t_confirmar_codigo(ctx: Contexto, a: dict) -> dict:
    c = ctx.contato
    v = (c.pendente or {}).get("verificacao")
    if not v:
        return {"erro": "Nenhum código pendente. Use verificar_cliente primeiro."}
    if ctx.simulacao:
        return {"ok": "Número ligado à conta (simulação)."}
    if datetime.fromisoformat(v["ate"]) < agora() or v.get("tentativas", 0) >= TENTATIVAS:
        c.pendente = {k: x for k, x in (c.pendente or {}).items() if k != "verificacao"}
        return {"erro": "O código venceu ou teve tentativas demais. Ofereça mandar outro."}
    codigo = "".join(ch for ch in str(a.get("codigo") or "") if ch.isdigit())
    if _hash(codigo) != v["hash"]:
        v["tentativas"] = v.get("tentativas", 0) + 1
        c.pendente = {**(c.pendente or {}), "verificacao": dict(v)}
        return {"erro": "Código não confere."}
    u = ctx.db.get(Usuario, v["usuario_id"])
    c.pendente = {k: x for k, x in (c.pendente or {}).items() if k != "verificacao"}
    if u is None or not u.escritorio_id:
        return {"erro": "A conta não foi encontrada."}
    # um número por usuário: o anterior deixa de valer (igual à conexão pelo sistema)
    for outro in ctx.db.scalars(select(AtContato).where(AtContato.usuario_id == u.id, AtContato.id != c.id)):
        outro.usuario_id, outro.ia_conversa_id, outro.vinculado_em = None, None, None
    c.escritorio_id, c.email, c.usuario_id, c.vinculado_em = u.escritorio_id, u.email, u.id, agora()
    # a conversa de notas começa depois da verificação (o código não vai para o assistente)
    c.pendente = {**(c.pendente or {}), "notas_desde": ctx.ultima_entrada_id}
    c.nome = c.nome or u.nome
    if contatos.tipo(ctx.db, c) == "cliente":
        c.etapa = "cliente"
    return {"ok": "Número ligado à conta e ao usuário. Agora você pode ver a conta, cobranças e plano e, se o "
                  "assistente estiver liberado na conta, emitir, consultar e cancelar notas e configurar empresas."}


# --- conta e cobrança -----------------------------------------------------------------------------

def _conta(ctx: Contexto) -> Escritorio:
    esc = contatos.conta(ctx.db, ctx.contato)
    if esc is None:
        raise HTTPException(409, "Este número não está ligado a nenhuma conta. Se a pessoa já é cliente, use "
                                 "verificar_cliente com o e-mail de acesso.")
    if esc.demonstracao:
        raise HTTPException(409, "É a conta de demonstração: não tem cobrança nem plano.")
    return esc


def _abertas(db: Session, esc_id: int) -> list[Cobranca]:
    from app.pagamento.cobranca import EM_ABERTO
    return list(db.scalars(select(Cobranca).where(Cobranca.escritorio_id == esc_id, Cobranca.situacao.in_(EM_ABERTO))
                           .order_by(Cobranca.vencimento)))


def _cob(c: Cobranca) -> dict:
    return {"descricao": c.descricao, "valor": _brl(c.valor), "vencimento": f"{c.vencimento:%d/%m/%Y}",
            "situacao": "vencida" if c.situacao == "OVERDUE" else "em aberto", "link_fatura": c.link,
            "boleto_pdf": c.boleto}


def _t_ver_conta(ctx: Contexto, a: dict) -> dict:
    from app.pagamento import cobranca, desconto
    db = ctx.db
    esc = _conta(ctx)
    a_ = db.get(Assinatura, esc.id)
    p = planos.PLANOS.get(esc.plano or "")
    d = db.get(DescontoAssinatura, esc.id)
    situacao = {"teste": "em teste grátis", "ativo": "ativa", "suspenso": "suspensa"}.get(esc.situacao, esc.situacao)
    return {"resultado": "ok", "conta": esc.nome, "tipo": "contador (vários CNPJs)" if esc.tipo == "contador" else "empresa",
            "situacao": situacao, "teste_ate": f"{esc.teste_ate:%d/%m/%Y}" if esc.teste_ate else None,
            "bloqueio": regras.motivo_bloqueio(esc), "plano_atual": p.nome if p else None,
            "cnpjs_em_uso": planos.cnpjs_em_uso(db, esc.id),
            "assinatura": cobranca.resumo(a_), "cobrancas_em_aberto": [_cob(c) for c in _abertas(db, esc.id)],
            "desconto": desconto.descricao(d) if d is not None else None,
            "planos_da_conta": [f"{x.nome} ({x.codigo}): {_brl(x.preco)}/mês, até {x.max_cnpjs} CNPJs"
                                for x in planos.PLANOS.values() if planos.serve(x, esc)]}


def _t_segunda_via(ctx: Contexto, a: dict) -> dict:
    from app.pagamento import asaas, cobranca
    db = ctx.db
    esc = _conta(ctx)
    abertas = _abertas(db, esc.id)
    a_ = db.get(Assinatura, esc.id)
    if not abertas and a_ is not None and a_.situacao != "cancelada" and asaas.configurado() and not ctx.simulacao:
        try:
            cobranca.sincronizar(db, a_)
            db.commit()
        except asaas.ErroAsaas:
            pass
        abertas = _abertas(db, esc.id)
    if abertas:
        return {"resultado": "ok", "cobrancas": [_cob(c) for c in abertas],
                "dica": "Mande o link da fatura: nele a pessoa paga por boleto ou Pix."}
    if a_ is None or a_.situacao == "cancelada":
        return {"resultado": "sem_assinatura", "dica": "A conta não tem assinatura. Ajude a escolher o plano (trocar_plano)."}
    return {"resultado": "nada_em_aberto", "dica": "Não há cobrança em aberto agora. A próxima mensalidade aparece perto "
                                                    "do dia 15."}


def _t_conferir_pagamento(ctx: Contexto, a: dict) -> dict:
    from app.pagamento import asaas, cobranca
    db = ctx.db
    esc = _conta(ctx)
    a_ = db.get(Assinatura, esc.id)
    if a_ is None or a_.situacao == "cancelada":
        return {"resultado": "sem_assinatura", "dica": "Não há assinatura nesta conta para conferir."}
    if not ctx.simulacao:
        if not asaas.configurado():
            return {"erro": "A conferência com o Asaas não está disponível agora."}
        try:
            cobranca.sincronizar(db, a_)
            db.commit()
        except asaas.ErroAsaas as e:
            return {"erro": str(e)}
        db.refresh(esc)
    liberado = regras.motivo_bloqueio(esc) is None
    abertas = [_cob(c) for c in _abertas(db, esc.id)]
    if liberado and not abertas:
        return {"resultado": "pago", "ok": "Pagamento confirmado e acesso liberado."}
    return {"resultado": "ainda_nao_confirmado", "acesso_liberado": liberado, "cobrancas_em_aberto": abertas,
            "dica": "O Asaas ainda não confirmou. Boleto leva até 3 dias úteis; Pix costuma ser na hora. Se a pessoa "
                    "mandou comprovante e insiste, chame a equipe com o motivo."}


def _t_trocar_plano(ctx: Contexto, a: dict) -> dict:
    from app.pagamento import asaas, cobranca
    db, c = ctx.db, ctx.contato
    esc = _conta(ctx)
    p = planos.PLANOS.get(a.get("plano") or "")
    if p is None or not planos.serve(p, esc):
        return {"erro": "Esse plano não serve para esta conta.",
                "planos_da_conta": [x.codigo for x in planos.PLANOS.values() if planos.serve(x, esc)]}
    a_ = db.get(Assinatura, esc.id)
    forma = a.get("forma") or (a_.forma if a_ is not None else None) or "BOLETO"
    pend = (c.pendente or {}).get("plano") or {}
    documento = "".join(ch for ch in str(a.get("documento") or "") if ch.isdigit()) or pend.get("documento") \
        or (a_.cpf_cnpj if a_ is not None else "")
    if forma not in asaas.FORMAS:
        return {"erro": "Forma de pagamento inválida."}
    if not documento:
        return {"erro": "Falta o CPF ou CNPJ que vai na cobrança. Peça à pessoa."}
    em_uso = planos.cnpjs_em_uso(db, esc.id)
    if em_uso > p.max_cnpjs:
        return {"erro": f"A conta tem {em_uso} CNPJs ativos e o {p.nome} vai até {p.max_cnpjs}. Sugira um plano maior."}
    resumo = f"{p.nome}, {_brl(p.preco)} por mês, {asaas.FORMAS[forma]}, vencimento todo dia 15"
    if not a.get("confirmado"):
        if not ctx.simulacao:
            c.pendente = {**(c.pendente or {}), "plano": {"plano": p.codigo, "forma": forma, "documento": documento,
                                                          "desde": ctx.ultima_entrada_id}}
        return {"resultado": "aguardando_confirmacao", "resumo": resumo,
                "dica": "Mostre o resumo e pergunte se pode confirmar. Só chame de novo com confirmado=true depois do sim."}
    if ctx.simulacao:
        return {"ok": f"Plano contratado (simulação): {resumo}."}
    if not pend or pend.get("plano") != p.codigo or pend.get("forma") != forma or ctx.ultima_entrada_id <= pend.get("desde", 0):
        return {"erro": "Antes de confirmar, mostre o resumo (confirmado=false) e espere a pessoa responder sim."}
    c.pendente = {k: x for k, x in (c.pendente or {}).items() if k != "plano"}
    db.flush()
    cobranca.contratar(db, esc, None, p.codigo, forma, documento)
    a_ = db.get(Assinatura, esc.id)
    abertas = [_cob(x) for x in _abertas(db, esc.id)]
    return {"ok": f"Feito: {resumo}.", "cobrancas_em_aberto": abertas,
            "dica": "Se tiver cobrança em aberto, mande o link da fatura. O acesso segue liberado enquanto estiver em dia."}


def utc(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


__all__ = ["Contexto", "DEFINICOES", "executar", "configuracao"]
