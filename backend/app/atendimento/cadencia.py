"""Cadência de follow-up do playbook comercial (docs/agente/PLAYBOOK_COMERCIAL.md).

Roda nas rotinas do trabalhador e cria retomadas (AtFollowup). Com o envio automático desligado
(`followup_automatico`), toda retomada nasce "sugerida" e só sai quando a equipe aprova; ligado, ela é agendada e
sai pela fila, no horário e nos dias configurados. Nunca para quem mandou SAIR, para conversa com humano ou pausada,
nem para a conta de demonstração.

1. Lead do site que nunca falou no WhatsApp: um primeiro contato, até 2 dias depois do formulário.
2. Lead que conversou e não cadastrou: D+1, D+3 e D+7 depois da última mensagem nossa (com `followup_dias` = 1);
   sem resposta depois da última, vai para "frio".
3. Conta em teste: D+1 (já emitiu a primeira nota?), D+2 e D+4 (só se parou num dos primeiros passos: ajuda naquele
   passo, app/primeiros_passos.py), D+7 (como está o uso), D+20 (faltam 10 dias, planos),
   D+27 (fim do teste chegando) e D+31 (teste vencido sem assinatura: perguntar o motivo). Cada marco sai uma vez,
   só se ainda estiver dentro de 3 dias do dia certo (o sistema não dispara marcos antigos de uma vez).
4. Retorno combinado com a pessoa: a Luiza agenda com `agendar_followup` (quando), sem passar por aqui.
A mensagem é escrita pela IA do atendimento com o que o monitoramento mostra do uso da conta.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistente import provedores
from app.atendimento import base, configuracao, contatos
from app import primeiros_passos
from app.core import escritorios as regras
from app.models import AtContato, AtFollowup, Escritorio, agora

log = logging.getLogger("contask.atendimento")

TRAVOU = "travou"  # objetivo montado com o passo que falta (primeiros_passos); sem passo faltando, não sai
MARCOS = [
    (1, "d1", "Primeiro dia do teste: pergunte se já conseguiu emitir a primeira nota e ofereça ajuda no próximo passo."),
    (2, "d2", TRAVOU),
    (4, "d4", TRAVOU),
    (7, "d7", "Uma semana de teste: pergunte como está sendo o uso e ofereça ajuda no que ainda falta."),
    (20, "d20", "Faltam 10 dias de teste: lembre com leveza e apresente o plano que cabe no perfil dela."),
    (27, "d27", "O teste termina em poucos dias: ajude a escolher o plano para não perder o acesso."),
]
JANELA_MARCO = 3  # dias de tolerância para um marco ainda sair
ABERTAS = ("sugerido", "agendado", "na_fila")


def _abertas(db: Session) -> set[int]:
    return set(db.scalars(select(AtFollowup.contato_id).where(AtFollowup.situacao.in_(ABERTAS))))


def _pode(db: Session, c: AtContato, abertas: set[int]) -> bool:
    from app.atendimento.luiza import pausada
    if c.optout or c.precisa_humano or pausada(c) or c.id in abertas or contatos.da_equipe(db, c):
        return False
    esc = contatos.conta(db, c)
    return not (esc is not None and esc.demonstracao)


def _texto(db: Session, c: AtContato, objetivo: str, padrao: str) -> str:
    from app.atendimento import gestor
    cfg = configuracao.obter(db)
    if configuracao.ia_pronta(db, cfg):
        esc = contatos.conta(db, c)
        uso = base.uso_da_conta(db, esc.id) if esc else {}
        referencia = (f"Pessoa: {contatos.nome(c)}; empresa: {c.empresa or '-'}; perfil: {c.perfil or c.segmento or '-'}; "
                      f"dor: {c.dor or '-'}; rotina: {c.rotina or '-'}.\n"
                      + (f"Uso da conta (monitoramento): {base.texto_uso(uso)}.\nPróximo passo dela: "
                         f"{base.proximo_passo(uso)}.\n" if esc else "Ainda não tem conta.\n")
                      + "Link do teste: https://contasknf.com.br/30-dias-gratis/?utm_source=whatsapp-agente\n"
                      + "Últimas mensagens:\n" + (gestor._ultimas(db, c, 8) or "(nunca conversamos pelo WhatsApp)"))
        try:
            t = gestor.escrever(db, objetivo + " Uma pergunta só, 1 a 3 linhas, sem cobrar resposta. Apresente-se "
                                            f"como {cfg.nome_agente}, assistente virtual do Contask NF, se nunca "
                                            "conversaram.", referencia, c.id)
            if t:
                return t
        except provedores.ErroProvedor as e:
            log.info("Retomada sem IA: %s", e)
    from app.atendimento.gestor import variaveis
    return variaveis(padrao, c)


def _criar(db: Session, c: AtContato, motivo: str, texto: str, origem: str = "cadencia", quando=None) -> None:
    cfg = configuracao.obter(db)
    db.add(AtFollowup(contato_id=c.id, quando=quando or agora(), motivo=motivo[:300], texto=texto[:2000],
                      origem=origem, situacao="agendado" if cfg.followup_automatico else "sugerido"))


def primeiro_contato(db: Session) -> int:
    """Lead do site sem conversa: um contato só, até 2 dias depois do formulário."""
    abertas, n = _abertas(db), 0
    limite = agora() - timedelta(days=2)
    for c in db.scalars(select(AtContato).where(AtContato.origem == "site", AtContato.ultima_saida_em.is_(None),
                                                AtContato.ultima_entrada_em.is_(None), AtContato.criado_em >= limite)):
        if not _pode(db, c, abertas) or (c.pendente or {}).get("primeiro_contato"):
            continue
        tem_conta = c.escritorio_id is not None
        objetivo = ("A pessoa criou a conta de teste no site e ainda não conversou com a gente: dê as boas-vindas e "
                    "ofereça ajuda no próximo passo dela." if tem_conta else
                    "A pessoa deixou o contato no site e não chegou a criar o teste: pergunte se ficou alguma dúvida e "
                    "convide para o teste de 30 dias.")
        padrao = ("Oi, {nome}! Aqui é do Contask NF. Vi que você começou o teste grátis: posso te ajudar com o "
                  "primeiro passo?" if tem_conta else
                  "Oi, {nome}! Aqui é do Contask NF. Vi seu interesse pelo site: ficou alguma dúvida que eu possa "
                  "responder?")
        c.pendente = {**(c.pendente or {}), "primeiro_contato": agora().isoformat()}
        _criar(db, c, "Primeiro contato: veio do site e nunca falou no WhatsApp", _texto(db, c, objetivo, padrao))
        abertas.add(c.id)
        n += 1
    db.commit()
    return n


def leads(db: Session) -> int:
    """Conversou e não cadastrou: D+1, D+3, D+7 (intervalos de followup_dias, 2x e 4x); depois, frio."""
    cfg = configuracao.obter(db)
    passo = cfg.followup_dias or 1
    maximo = cfg.followup_max or 3
    abertas, n = _abertas(db), 0
    for c in db.scalars(select(AtContato).where(AtContato.etapa.in_(contatos.ETAPAS_LEAD),
                                                AtContato.escritorio_id.is_(None),
                                                AtContato.ultima_saida_em.is_not(None))):
        if not _pode(db, c, abertas):
            continue
        entrada, saida = base._utc(c.ultima_entrada_em), base._utc(c.ultima_saida_em)
        if entrada and entrada > saida:
            continue  # a última palavra foi da pessoa: é resposta pendente, não retomada
        k = c.followups_seguidos or 0
        espera = timedelta(days=passo * (2 ** min(k, maximo)))
        if agora() - saida < espera:
            continue
        if k >= maximo:
            c.etapa = "frio"  # playbook: 3 tentativas sem resposta, sai da cadência
            continue
        objetivo = ["A pessoa parou de responder: pergunte se ficou alguma dúvida e lembre que o teste de 30 dias "
                    "está a um link.",
                    "Segunda retomada: lembre a dor que ela contou e ofereça ajuda para configurar isso no teste.",
                    "Último contato: deixe o link do teste para quando quiser e diga que é só chamar."][min(k, 2)]
        _criar(db, c, f"Cadência de lead: retomada {k + 1} de {maximo}", _texto(
            db, c, objetivo, "Oi, {nome}! Ficou alguma dúvida sobre o Contask NF? O teste de 30 dias é grátis: "
                             "https://contasknf.com.br/30-dias-gratis/"))
        abertas.add(c.id)
        n += 1
    db.commit()
    return n


def marcos_do_teste(db: Session) -> int:
    """Marcos de quem está no teste (D+1, D+7, D+20, D+27) e do teste vencido sem assinatura (D+31)."""
    abertas, n = _abertas(db), 0
    hoje = agora().astimezone(regras.BRASILIA).date()
    for c in db.scalars(select(AtContato).where(AtContato.escritorio_id.is_not(None),
                                                AtContato.etapa.notin_(("cliente", "perdido")))):
        esc: Escritorio | None = contatos.conta(db, c)
        if esc is None or esc.demonstracao or esc.situacao != "teste" or esc.criado_em is None:
            continue
        if c.etapa in ("teste", "convidado", "novo", "conversando", "qualificado") and base.ativada(db, esc.id):
            c.etapa = "ativado"
        feitos = set((c.pendente or {}).get("marcos") or [])
        inicio = base._utc(esc.criado_em).astimezone(regras.BRASILIA).date()
        if esc.teste_ate is not None and esc.teste_ate < hoje:
            d, chave = (esc.teste_ate - inicio).days + 1, "vencido"
            objetivo = ("O teste venceu sem assinatura: pergunte com cuidado o motivo e se pode ajudar a continuar "
                        "(sem pressionar).")
            atraso = (hoje - esc.teste_ate).days - 1
        else:
            dias = (hoje - inicio).days
            alcancados = [m for m in MARCOS if m[0] <= dias]
            if not alcancados:
                continue
            d, chave, objetivo = alcancados[-1]
            atraso = dias - d
            if objetivo == TRAVOU:
                passo = primeiros_passos.travou_em(db, esc)
                if passo is None:  # nada travado: o marco conta como feito e não sai mensagem
                    c.pendente = {**(c.pendente or {}), "marcos": sorted(feitos | {chave})}
                    continue
                objetivo = (f"A pessoa parou no passo \"{passo.titulo}\" do teste. Ofereça ajuda só nesse passo, em "
                            f"poucas linhas, explicando o que fazer: {passo.ajuda} Pergunte se pode ajudar agora.")
        if chave in feitos or atraso > JANELA_MARCO:
            continue
        if not _pode(db, c, abertas) or base.antes(c.ultima_entrada_em, 12) or base.antes(c.ultima_saida_em, 12):
            continue  # conversaram há pouco: tenta na próxima rodada
        c.pendente = {**(c.pendente or {}), "marcos": sorted(feitos | {k for dia_m, k, _obj in MARCOS if dia_m <= d} | {chave})}
        rotulo = "teste vencido" if chave == "vencido" else f"D+{d} do teste"
        _criar(db, c, f"Marco do teste: {rotulo}", _texto(
            db, c, objetivo, "Oi, {nome}! Como está sendo o teste do Contask NF? Posso te ajudar com alguma coisa?"))
        abertas.add(c.id)
        n += 1
    db.commit()
    return n


def rodar(db: Session) -> dict:
    """Tudo que a cadência faz numa rodada (chamado pelas rotinas do trabalhador)."""
    return {"sincronizados": base.sincronizar(db), "primeiro_contato": primeiro_contato(db), "leads": leads(db),
            "marcos": marcos_do_teste(db)}


def proximos_marcos(db: Session, ate: date) -> list[dict]:
    """Marcos ainda por vir até `ate` (para a agenda)."""
    hoje = agora().astimezone(regras.BRASILIA).date()
    saida = []
    for c in db.scalars(select(AtContato).where(AtContato.escritorio_id.is_not(None), AtContato.optout.is_(False))):
        esc = contatos.conta(db, c)
        if esc is None or esc.demonstracao or esc.situacao != "teste" or esc.criado_em is None:
            continue
        inicio = base._utc(esc.criado_em).astimezone(regras.BRASILIA).date()
        feitos = set((c.pendente or {}).get("marcos") or [])
        for d, chave, objetivo in MARCOS:
            dia = inicio + timedelta(days=d)
            if chave not in feitos and hoje <= dia <= ate:
                if objetivo == TRAVOU:
                    passo = primeiros_passos.travou_em(db, esc)
                    if passo is None:
                        continue
                    objetivo = f"Só se ainda estiver parado em: {passo.titulo}."
                saida.append({"dia": dia, "contato_id": c.id, "nome": contatos.nome(c), "titulo": f"D+{d} do teste",
                              "detalhe": objetivo})
        if esc.teste_ate and "vencido" not in feitos and hoje <= esc.teste_ate + timedelta(days=1) <= ate:
            saida.append({"dia": esc.teste_ate + timedelta(days=1), "contato_id": c.id, "nome": contatos.nome(c),
                          "titulo": "Teste vence", "detalhe": "Se não assinar, perguntar o motivo."})
    return saida
