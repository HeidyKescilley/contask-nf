"""Conversa do chat: confere acesso e limites, chama a LLM, roda as ferramentas e guarda o histórico."""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assistente import anexos as anexos_mod, configuracao, ferramentas, instrucao, provedores
from app.models import IaConversa, IaMensagem, IaUso, Usuario, agora

log = logging.getLogger("contask.assistente")

HISTORICO_MAX = 30  # mensagens anteriores enviadas à LLM


class Bloqueio(Exception):
    """Mensagem para o usuário (acesso, limite ou falha do provedor)."""

    def __init__(self, mensagem: str, status: int = 409):
        super().__init__(mensagem)
        self.status = status


_janelas: dict[int, deque] = defaultdict(deque)
_trava = threading.Lock()


def zerar_limites() -> None:
    with _trava:
        _janelas.clear()


def _por_minuto(usuario_id: int, limite: int) -> bool:
    agora_s = time.monotonic()
    with _trava:
        j = _janelas[usuario_id]
        while j and agora_s - j[0] >= 60:
            j.popleft()
        if len(j) >= limite:
            return False
        j.append(agora_s)
        return True


def _conferir_limites(db: Session, u: Usuario, texto: str, lim: dict) -> None:
    if len(texto) > lim["caracteres_mensagem"]:
        raise Bloqueio(f"Mensagem longa demais (máximo de {lim['caracteres_mensagem']} caracteres).", 422)
    from app.models import Escritorio
    esc = db.get(Escritorio, u.escritorio_id) if u.escritorio_id else None
    if esc is not None and esc.uso_livre:  # uso livre: sem limite de mensagens do dia nem do mês (só o anti-rajada)
        if not _por_minuto(u.id, lim["mensagens_minuto"]):
            raise Bloqueio("Muitas mensagens seguidas. Espere um minuto.", 429)
        return
    dia = agora() - timedelta(days=1)
    n = db.scalar(select(func.count()).select_from(IaUso).where(IaUso.usuario_id == u.id, IaUso.criado_em >= dia)) or 0
    if n >= lim["mensagens_dia"]:
        raise Bloqueio("Você chegou ao limite de mensagens do dia no assistente. Tente amanhã.", 429)
    from app.core.uso import inicio_do_mes
    tokens = db.scalar(select(func.coalesce(func.sum(IaUso.tokens_entrada + IaUso.tokens_saida), 0)).where(
        IaUso.escritorio_id == u.escritorio_id, IaUso.criado_em >= inicio_do_mes())) or 0
    if tokens >= lim["tokens_mes_escritorio"]:
        raise Bloqueio("A conta chegou ao limite mensal do assistente. Fale com o suporte.", 429)
    if not _por_minuto(u.id, lim["mensagens_minuto"]):
        raise Bloqueio("Muitas mensagens seguidas. Espere um minuto.", 429)


def _historico(db: Session, conversa_id: int, ate_id: int) -> list[tuple[str, str]]:
    msgs = list(db.scalars(select(IaMensagem).where(IaMensagem.conversa_id == conversa_id, IaMensagem.id < ate_id,
                                                    IaMensagem.papel.in_(("usuario", "assistente", "resumo")))
                           .order_by(IaMensagem.id.desc()).limit(HISTORICO_MAX)))
    saida = []
    for m in reversed(msgs):
        if m.papel == "usuario":
            saida.append(("user", anexos_mod.para_modelo(m.texto, (m.dados or {}).get("anexos"))))
        elif m.papel == "resumo":
            saida.append(("assistant", "[Resumo mostrado pelo sistema] (se o usuário confirmar, chame emitir_nota ou "
                                       f"cancelar_nota direto, sem preparar de novo)\n{m.texto}"))
        else:
            saida.append(("assistant", m.texto))
    return saida


def _contexto_do_dia() -> str:
    from app.emissor.dps import BRASILIA
    return f"\n\nHoje é {datetime.now(BRASILIA):%d/%m/%Y}."


def responder(db: Session, u: Usuario, conversa: IaConversa, texto: str,
              anexos: list[anexos_mod.Anexo] | None = None) -> list[IaMensagem]:
    """Recebe a mensagem do usuário (com os arquivos já lidos) e devolve as mensagens novas (resumos e a resposta)."""
    motivo = configuracao.motivo_chat(db, u)
    if motivo:
        raise Bloqueio(motivo, 403)
    cfg = configuracao.obter(db)
    lim = configuracao.limites(cfg)
    texto = (texto or "").strip()
    anexos = anexos or []
    if not texto and not anexos:
        raise Bloqueio("Escreva uma mensagem.", 422)
    _conferir_limites(db, u, texto, lim)

    dados_anexos = [a.para_banco() for a in anexos]
    pergunta = IaMensagem(conversa_id=conversa.id, papel="usuario", texto=texto,
                          dados={"anexos": dados_anexos} if dados_anexos else None)
    db.add(pergunta)
    if not conversa.titulo:
        audio = next((a.texto for a in anexos if a.tipo == "audio"), None)
        conversa.titulo = (texto or audio or anexos[0].nome)[:80]
    conversa.atualizado_em = agora()
    db.commit()

    ctx = ferramentas.Contexto(db=db, escritorio_id=u.escritorio_id, usuario_id=u.id, canal="chat",
                               conversa_id=conversa.id)
    historico = _historico(db, conversa.id, pergunta.id) + [("user", anexos_mod.para_modelo(texto, dados_anexos))]
    imagens = [a.imagem for a in anexos if a.imagem]
    sistema = instrucao.SISTEMA + _contexto_do_dia()
    defs = ferramentas.definicoes("chat")
    uso = IaUso(escritorio_id=u.escritorio_id, usuario_id=u.id, canal="chat", provedor=cfg.provedor, modelo=cfg.modelo,
                tokens_entrada=0, tokens_saida=0, ferramentas=0)

    def abrir(provedor: str, modelo: str, esforco: str | None):
        chave = configuracao.chave(db, provedor)
        if not chave:
            raise provedores.ErroProvedor("Provedor sem chave.")
        d = provedores.fabrica_dialogo(provedor, chave, modelo, esforco, sistema, defs, list(historico))
        if imagens and provedores.aceita_imagem(provedor) and hasattr(d, "anexar_imagens"):
            d.anexar_imagens(imagens)  # o modelo vê a imagem além do texto lido
        return d

    resposta, ferramentas_usadas = "", 0
    try:
        try:
            dialogo = abrir(cfg.provedor, cfg.modelo, cfg.esforco)
            passo = dialogo.passo()
        except provedores.ErroProvedor as ex:
            if not (cfg.provedor_reserva and cfg.modelo_reserva):
                raise
            log.warning("Modelo principal falhou (%s); usando o reserva.", ex)
            uso.provedor, uso.modelo = cfg.provedor_reserva, cfg.modelo_reserva
            dialogo = abrir(cfg.provedor_reserva, cfg.modelo_reserva, None)
            passo = dialogo.passo()
        while True:
            uso.tokens_entrada += passo.tokens_entrada
            uso.tokens_saida += passo.tokens_saida
            if passo.tokens_cache is not None:
                uso.tokens_cache = (uso.tokens_cache or 0) + passo.tokens_cache
            if not passo.chamadas:
                resposta = passo.texto
                break
            if ferramentas_usadas + len(passo.chamadas) > lim["ferramentas_mensagem"]:
                resposta = "Não consegui concluir o pedido. Pode reformular em partes menores?"
                break
            itens = []
            for c in passo.chamadas:
                ferramentas_usadas += 1
                r = ferramentas.executar(ctx, c.nome, c.args)
                itens.append((c.id, json.dumps(r, ensure_ascii=False, default=str)))
            dialogo.resultados(itens)
            passo = dialogo.passo()
    except provedores.ErroProvedor as ex:
        db.rollback()
        uso.erro = str(ex)[:300]
        resposta = ""
    uso.ferramentas = ferramentas_usadas
    db.add(uso)
    if uso.erro:
        final = IaMensagem(conversa_id=conversa.id, papel="aviso",
                           texto="O assistente está com instabilidade agora. Tente de novo em instantes.")
    else:
        dados = {"notas": ctx.anexos} if ctx.anexos else None
        final = IaMensagem(conversa_id=conversa.id, papel="assistente", texto=resposta or "Pronto.", dados=dados)
    db.add(final)
    conversa.atualizado_em = agora()
    db.commit()
    return [*ctx.resumos, final]


def mensagem_out(m: IaMensagem) -> dict:
    criado = m.criado_em.replace(tzinfo=m.criado_em.tzinfo or timezone.utc) if m.criado_em else None
    dados = m.dados
    if dados and dados.get("anexos"):
        # A tela mostra o arquivo e, no áudio, a transcrição; o texto lido do PDF ou da imagem fica só no servidor
        dados = {**dados, "anexos": [{k: v for k, v in a.items() if k != "texto" or a.get("tipo") == "audio"}
                                     for a in dados["anexos"]]}
    return {"id": m.id, "papel": m.papel, "texto": m.texto, "dados": dados, "criado_em": criado}
