"""Gestor do atendimento (IA interna) e as rotinas de envio ativo.

- Relatório semanal (ou quando a equipe pede): lê os contatos e as últimas mensagens, descreve o funil e sugere
  follow-ups com a mensagem pronta. Sugestão espera aprovação, a menos que o follow-up automático esteja ligado.
- Regra de retomada: quem parou de responder há `followup_dias` recebe uma retomada (no máximo `followup_max` seguidas).
- Prospecção: até `prospeccao_dia` primeiras mensagens por dia, das listas ativas, sempre com a opção de sair.
- Comunicados e avisos de cobrança: entram na fila de envio (envio.py), que manda um por vez.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistente import provedores
from app.atendimento import configuracao, contatos, envio, prompt
from app.core import escritorios as regras
from app.models import (
    AtComunicado, AtContato, AtEnvio, AtFollowup, AtLista, AtListaItem, AtMensagem, AtRelatorio, AtUso, Escritorio,
    Lead, agora,
)

log = logging.getLogger("contask.atendimento")

RODAPE_SAIR = "Se preferir não receber mensagens por aqui, é só responder SAIR."
PUBLICOS = {"clientes": "Clientes", "teste": "Contas em teste", "contas": "Clientes e contas em teste", "leads": "Leads",
            "todos": "Todos", "lista": "Uma lista"}


def _utc(dt):
    from app.atendimento.ferramentas import utc
    return utc(dt)


def _chamar(db: Session, sistema: str, pedido: str, agente: str, contato_id: int | None = None) -> str:
    """Uma chamada sem ferramentas à IA do atendimento."""
    from app.atendimento.luiza import _dialogo
    cfg = configuracao.obter(db)
    if not configuracao.ia_pronta(db, cfg):
        raise provedores.ErroProvedor("A IA do atendimento não está configurada.")
    _, passo, uso = _dialogo(db, cfg, sistema, [("user", pedido)], [], agente)
    uso.tokens_entrada, uso.tokens_saida, uso.contato_id = passo.tokens_entrada, passo.tokens_saida, contato_id
    uso.tokens_cache = passo.tokens_cache
    db.add(uso)
    db.flush()
    return (passo.texto or "").strip()


def variaveis(texto: str, c: AtContato) -> str:
    primeiro = contatos.primeiro_nome(c)
    return (texto or "").replace("{nome}", primeiro or "tudo bem").replace("{empresa}", c.empresa or "sua empresa").strip()


def escrever(db: Session, instrucao: str, referencia: str = "", contato_id: int | None = None) -> str:
    """A IA escreve uma mensagem de WhatsApp (comunicado, follow-up, prospecção)."""
    cfg = configuracao.obter(db)
    pedido = f"Atendente: {cfg.nome_agente or 'Luiza'}.\nO que escrever: {instrucao}\n\nReferência:\n{referencia or '-'}"
    texto = _chamar(db, prompt.ESCRITOR, pedido, "escrita", contato_id)
    from app.atendimento.apresentacao import corrigir
    return corrigir(texto.strip().strip('"').strip(), cfg.nome_agente or "Luiza")


def _ultimas(db: Session, c: AtContato, n: int = 8) -> str:
    msgs = list(db.scalars(select(AtMensagem).where(AtMensagem.contato_id == c.id).order_by(AtMensagem.id.desc()).limit(n)))
    return "\n".join(f"{'Pessoa' if m.direcao == 'entrada' else 'Contask'}: {m.texto[:300]}" for m in reversed(msgs))


# --- relatório semanal ----------------------------------------------------------------------------

def rodar_gestor(db: Session) -> AtRelatorio:
    cfg = configuracao.obter(db)
    desde = agora() - timedelta(days=30)
    lista = list(db.scalars(select(AtContato).where(
        (AtContato.ultima_entrada_em >= desde) | (AtContato.ultima_saida_em >= desde) | (AtContato.criado_em >= desde))
        .order_by(AtContato.ultima_entrada_em.desc().nullslast()).limit(60)))
    agendados = set(db.scalars(select(AtFollowup.contato_id).where(AtFollowup.situacao.in_(("sugerido", "agendado", "na_fila")))))
    hoje = datetime.now(regras.BRASILIA)
    blocos = []
    for c in lista:
        esc = contatos.conta(db, c)
        extra = ""
        if esc is not None:
            from app.atendimento import base
            extra = f"; conta {esc.situacao}" + (f", teste até {esc.teste_ate:%d/%m/%Y}" if esc.teste_ate else "") + \
                    (f", bloqueio: {regras.motivo_bloqueio(esc)}" if regras.motivo_bloqueio(esc) else "") + \
                    f"; uso (monitoramento): {base.texto_uso(base.uso_da_conta(db, esc.id))}"
        ult = _utc(c.ultima_entrada_em)
        quando = f"{ult.astimezone(regras.BRASILIA):%d/%m/%Y %H:%M}" if ult else "nunca respondeu"
        blocos.append(
            f"## contato_id {c.id}: {contatos.nome(c)} ({contatos.tipo(db, c)}; etapa {c.etapa}{extra})\n"
            f"Empresa: {c.empresa or '-'}; perfil: {c.perfil or '-'}; dor: {c.dor or '-'}; veio por: "
            f"{c.como_conheceu or c.origem}; interesse: {c.interesse or '-'}; saiu da lista: {'sim' if c.optout else 'não'}; "
            f"follow-up já agendado: {'sim' if c.id in agendados else 'não'}; esperando humano: {'sim' if c.precisa_humano else 'não'}; "
            f"última mensagem da pessoa: {quando}")
        blocos[-1] += "\n" + (_ultimas(db, c) or "(sem mensagens)")
    pedido = (f"Hoje é {hoje:%d/%m/%Y} ({['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo'][hoje.weekday()]}). "
              f"Atendente: {cfg.nome_agente}. Prazo padrão de retomada: {cfg.followup_dias} dias.\n\n"
              f"Playbook da equipe:\n{(cfg.playbook or prompt.PLAYBOOK_PADRAO)[:4000]}\n\n"
              f"Contatos ({len(lista)}):\n\n" + ("\n\n".join(blocos) or "(nenhum contato nos últimos 30 dias)"))
    bruto = _chamar(db, prompt.GESTOR, pedido, "gestor")
    dados = _json(bruto)
    texto = str(dados.get("relatorio") or bruto or "Sem análise.")[:20000]
    sugeridos = 0
    validos = {c.id: c for c in lista}
    for f in (dados.get("followups") or [])[:40]:
        try:
            cid, dias = int(f.get("contato_id")), float(f.get("dias") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        c = validos.get(cid)
        from app.atendimento.apresentacao import corrigir
        msg = corrigir(str(f.get("mensagem") or "").strip(), cfg.nome_agente or "Luiza")
        if c is None or c.optout or cid in agendados or not msg or contatos.da_equipe(db, c):
            continue
        db.add(AtFollowup(contato_id=cid, quando=agora() + timedelta(days=min(max(dias, 0), 14)),
                          motivo=str(f.get("motivo") or "")[:300], texto=msg[:2000], origem="ia",
                          situacao="agendado" if cfg.followup_automatico else "sugerido"))
        agendados.add(cid)
        sugeridos += 1
    r = AtRelatorio(texto=texto, sugeridos=sugeridos)
    db.add(r)
    cfg.ultimo_gestor_em = agora()
    db.commit()
    return r


def _json(texto: str) -> dict:
    t = (texto or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    ini, fim = t.find("{"), t.rfind("}")
    try:
        d = json.loads(t[ini:fim + 1]) if ini >= 0 and fim > ini else {}
    except json.JSONDecodeError:
        d = {}
    return d if isinstance(d, dict) else {}


# --- retomadas ------------------------------------------------------------------------------------

def followups_por_regra(db: Session) -> int:
    """Cadência do playbook (cadencia.py): leads do site, leads que pararam de responder e marcos do teste."""
    from app.atendimento import cadencia
    return sum(cadencia.rodar(db).values())


def followups_vencidos(db: Session) -> int:
    n = 0
    for f in db.scalars(select(AtFollowup).where(AtFollowup.situacao == "agendado", AtFollowup.quando <= agora())):
        c = db.get(AtContato, f.contato_id)
        if c is None or c.optout:
            f.situacao = "descartado"
            continue
        if envio.enfileirar(db, c, variaveis(f.texto, c), "followup", f.id):
            f.situacao = "na_fila"
            n += 1
    db.commit()
    return n


# --- prospecção -----------------------------------------------------------------------------------

def prospectar(db: Session) -> int:
    cfg = configuracao.obter(db)
    if not cfg.prospeccao_ligada or not configuracao.no_horario(cfg):
        return 0
    restam = (cfg.prospeccao_dia or 0) - envio.enviados_hoje(db, "prospeccao")
    n = 0
    for lista in db.scalars(select(AtLista).where(AtLista.ativa.is_(True)).order_by(AtLista.id)):
        if restam <= 0:
            break
        for it in db.scalars(select(AtListaItem).where(AtListaItem.lista_id == lista.id, AtListaItem.situacao == "pendente")
                             .order_by(AtListaItem.id).limit(restam)):
            c = db.get(AtContato, it.contato_id)
            ja_conversou = c is not None and db.scalar(select(AtMensagem.id).where(AtMensagem.contato_id == c.id).limit(1))
            if c is None or c.optout or c.escritorio_id or ja_conversou or contatos.da_equipe(db, c):
                it.situacao = "ignorado"
                continue
            texto = _mensagem_de_lista(db, lista, c)
            if envio.enfileirar(db, c, f"{texto}\n\n{RODAPE_SAIR}", "prospeccao", it.id):
                it.situacao = "na_fila"
                c.etapa = "novo" if c.etapa == "novo" else c.etapa
                restam -= 1
                n += 1
    db.commit()
    return n


def _mensagem_de_lista(db: Session, lista: AtLista, c: AtContato) -> str:
    base = variaveis(lista.mensagem_base or "", c)
    if lista.personalizar or not base:
        try:
            texto = escrever(db, "Primeira mensagem para um possível cliente que nunca falou com a gente. Apresente-se "
                                 "como 'Aqui é a [nome], da equipe do Contask NF' (nunca como assistente virtual), diga em uma frase por que está chamando e termine com uma pergunta simples. "
                                 "Nada de link nem preço na primeira mensagem.",
                             f"Objetivo da campanha: {lista.objetivo or '-'}\nMensagem base: {base or '-'}\n"
                             f"Contato: {contatos.nome(c)}; empresa: {c.empresa or '-'}", c.id)
            if texto:
                return texto
        except provedores.ErroProvedor as e:
            log.info("Prospecção sem IA: %s", e)
    cfg = configuracao.obter(db)
    return base or variaveis(f"Oi, {{nome}}! Aqui é a {cfg.nome_agente}, da equipe do Contask NF. Ajudamos escritórios e empresas a "
                             "buscar e emitir notas de serviço sem abrir o portal. Posso te mostrar como funciona?", c)


def importar_lista(db: Session, lista: AtLista, texto: str) -> dict:
    """Uma pessoa por linha: nome; telefone; empresa (separador ; , ou tab; o telefone pode vir em qualquer coluna)."""
    novos = repetidos = invalidos = 0
    for linha in (texto or "").splitlines():
        if not linha.strip():
            continue
        partes = [p.strip() for p in re.split(r"[;\t]|,(?=\s*\D)", linha)]
        tel = next((contatos.telefone(p) for p in partes if contatos.telefone(p)), None)
        if tel is None:
            invalidos += 1
            continue
        resto = [p for p in partes if contatos.telefone(p) is None and p]
        c = contatos.obter_ou_criar(db, tel, origem="lista")
        if resto and not c.nome:
            c.nome = resto[0][:200]
        if len(resto) > 1 and not c.empresa:
            c.empresa = resto[1][:200]
        if db.scalar(select(AtListaItem.id).where(AtListaItem.lista_id == lista.id, AtListaItem.contato_id == c.id)):
            repetidos += 1
            continue
        db.add(AtListaItem(lista_id=lista.id, contato_id=c.id, situacao="pendente"))
        db.flush()
        novos += 1
    db.commit()
    return {"novos": novos, "repetidos": repetidos, "invalidos": invalidos}


# --- comunicados e cobrança -----------------------------------------------------------------------

def contatos_das_contas(db: Session, situacoes: tuple[str, ...]) -> list[AtContato]:
    """Contatos das contas nessas situações: quem já falou pelo WhatsApp e o telefone do cadastro pelo site."""
    escs = {e.id: e for e in db.scalars(select(Escritorio).where(Escritorio.situacao.in_(situacoes),
                                                                  Escritorio.demonstracao.is_(False)))}
    for lead in db.scalars(select(Lead).where(Lead.escritorio_id.in_(list(escs)))):
        tel = contatos.telefone(lead.telefone)
        if tel:
            c = contatos.obter_ou_criar(db, tel, origem="site")
            c.escritorio_id = c.escritorio_id or lead.escritorio_id
    db.flush()
    saida = []
    for c in db.scalars(select(AtContato).where(AtContato.escritorio_id.in_(list(escs)))):
        esc = escs[c.escritorio_id]
        if esc.situacao == "teste" and regras.motivo_bloqueio(esc) and "teste" in situacoes and "ativo" not in situacoes:
            continue
        saida.append(c)
    return saida


def publico(db: Session, com: AtComunicado) -> list[AtContato]:
    if com.publico == "lista":
        ids = db.scalars(select(AtListaItem.contato_id).where(AtListaItem.lista_id == com.lista_id))
        lista = [db.get(AtContato, i) for i in ids]
    elif com.publico == "clientes":
        lista = contatos_das_contas(db, ("ativo",))
    elif com.publico == "teste":
        lista = contatos_das_contas(db, ("teste",))
    elif com.publico == "contas":  # clientes e testes (inclusive os vencidos sem assinatura)
        lista = contatos_das_contas(db, ("ativo", "teste"))
    elif com.publico == "leads":
        lista = [c for c in db.scalars(select(AtContato).where(AtContato.escritorio_id.is_(None)))]
    else:
        contatos_das_contas(db, ("ativo", "teste"))
        lista = list(db.scalars(select(AtContato)))
    vistos, saida = set(), []
    for c in lista:
        if c is not None and not c.optout and c.id not in vistos:
            vistos.add(c.id)
            saida.append(c)
    return saida


def disparar(db: Session, com: AtComunicado) -> int:
    alvo = publico(db, com)
    for c in alvo:
        envio.enfileirar(db, c, variaveis(com.texto, c), "comunicado", com.id)
    com.situacao, com.total = ("enviando" if alvo else "enviado"), len(alvo)
    db.commit()
    return len(alvo)


def comunicados_agendados(db: Session) -> int:
    n = 0
    for com in db.scalars(select(AtComunicado).where(AtComunicado.situacao == "agendado",
                                                     AtComunicado.agendado_para <= agora())):
        n += disparar(db, com)
    return n


def avisar_cobranca(db: Session, escritorio_id: int, assunto: str, texto: str) -> int:
    """Aviso de cobrança (o mesmo do e-mail) também no WhatsApp, se ligado na configuração."""
    cfg = configuracao.obter(db)
    esc = db.get(Escritorio, escritorio_id)
    if not cfg.cobranca_whatsapp or esc is None or esc.demonstracao:
        return 0
    contatos_das_contas(db, (esc.situacao,))
    n = 0
    for c in db.scalars(select(AtContato).where(AtContato.escritorio_id == escritorio_id)):
        if envio.enfileirar(db, c, f"*{assunto}*\n\n{texto}".strip()[:3500], "cobranca"):
            n += 1
    db.commit()
    return n


def avisar_cobranca_por_emails(db: Session, para: list[str] | str, assunto: str, texto: str) -> int:
    """Os avisos de cobrança saem por e-mail com a lista de destinatários: acha a conta por ela."""
    from app.models import Assinatura, Usuario
    emails = [e.lower() for e in ([para] if isinstance(para, str) else para or [])]
    if not emails or not configuracao.obter(db).cobranca_whatsapp:
        return 0
    ids = set(db.scalars(select(Usuario.escritorio_id).where(Usuario.email.in_(emails), Usuario.escritorio_id.is_not(None))))
    ids |= set(db.scalars(select(Assinatura.escritorio_id).where(Assinatura.email_cobranca.in_(emails))))
    return sum(avisar_cobranca(db, i, assunto, texto) for i in ids if i)


def painel(db: Session) -> dict:
    """Números do topo da seção Atendimento."""
    from sqlalchemy import func
    inicio = datetime.now(regras.BRASILIA).replace(hour=0, minute=0, second=0, microsecond=0)
    conta = lambda q: db.scalar(q) or 0  # noqa: E731
    por_etapa = dict(db.execute(select(AtContato.etapa, func.count()).group_by(AtContato.etapa)).all())
    return {
        "conversas_hoje": conta(select(func.count(func.distinct(AtMensagem.contato_id))).where(
            AtMensagem.direcao == "entrada", AtMensagem.criado_em >= inicio)),
        "esperando_humano": conta(select(func.count()).select_from(AtContato).where(AtContato.precisa_humano.is_(True))),
        "fila": conta(select(func.count()).select_from(AtEnvio).where(AtEnvio.situacao == "pendente")),
        "envio": {"no_horario": configuracao.no_horario(cfg_envio := configuracao.obter(db)),
                  "hora_inicio": cfg_envio.hora_inicio, "hora_fim": cfg_envio.hora_fim,
                  "so_dias_uteis": cfg_envio.so_dias_uteis,
                  "proximo": configuracao.proximo_horario(cfg_envio).isoformat()},
        "followups_sugeridos": conta(select(func.count()).select_from(AtFollowup).where(AtFollowup.situacao == "sugerido")),
        "por_etapa": por_etapa,
        "tokens_mes": configuracao.tokens_do_mes(db),
        "respostas_luiza_hoje": conta(select(func.count()).select_from(AtMensagem).where(
            AtMensagem.autor == "luiza", AtMensagem.criado_em >= inicio)),
        "erros_ia_mes": conta(select(func.count()).select_from(AtUso).where(AtUso.erro.is_not(None),
                                                                            AtUso.criado_em >= inicio - timedelta(days=30))),
        "funil": funil(db),
    }


def funil(db: Session, dias: int = 30) -> dict:
    """Métricas do playbook nos contatos dos últimos `dias`, no total e por canal (como conheceu / origem)."""
    from app.atendimento import base
    from app.models import AtAcao
    desde = agora() - timedelta(days=dias)
    humanos = set(db.scalars(select(AtAcao.contato_id).where(AtAcao.ferramenta == "chamar_humano",
                                                            AtAcao.criado_em >= desde)))
    grupos: dict[str, dict] = {}
    pos_qualificado = {"qualificado", "convidado", "teste", "ativado", "cliente"}
    for c in db.scalars(select(AtContato).where(AtContato.criado_em >= desde)):
        canal = (c.como_conheceu or {"site": "site", "manual": "cadastro manual", "lista": "lista de prospecção"}
                 .get(c.origem, "WhatsApp direto")).strip().lower()[:40]
        esc = contatos.conta(db, c)
        if esc is not None and esc.demonstracao:
            continue
        ativado = c.etapa == "ativado" or (esc is not None and base.ativada(db, esc.id))
        linha = {
            "contatos": 1, "responderam": int(c.ultima_entrada_em is not None),
            "qualificados": int(c.etapa in pos_qualificado or bool(c.perfil and c.dor)),
            "convidados": int(c.etapa in pos_qualificado - {"qualificado"}),
            "cadastros": int(esc is not None), "ativados": int(ativado),
            "clientes": int(esc is not None and esc.situacao == "ativo"), "frios": int(c.etapa == "frio"),
            "perdidos": int(c.etapa == "perdido"), "humano": int(c.id in humanos),
        }
        for g in ("total", canal):
            alvo = grupos.setdefault(g, {k: 0 for k in linha})
            for k, v in linha.items():
                alvo[k] += v

    def taxa(a, b):
        return round(100 * a / b) if b else None
    saida = []
    for nome, g in sorted(grupos.items(), key=lambda x: (x[0] != "total", -x[1]["contatos"])):
        saida.append({"canal": nome, **g,
                      "taxa_qualificacao": taxa(g["qualificados"], g["responderam"]),
                      "taxa_aceite": taxa(g["convidados"], g["qualificados"]),
                      "taxa_ativacao": taxa(g["ativados"], g["cadastros"]),
                      "taxa_conversao": taxa(g["clientes"], g["cadastros"]),
                      "taxa_humano": taxa(g["humano"], g["contatos"])})
    return {"dias": dias, "canais": saida}
