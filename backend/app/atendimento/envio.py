"""Saída de mensagens: resposta da conversa (na hora) e fila de mensagens ativas (uma por vez, com intervalo).

Toda mensagem que o sistema manda fica registrada aqui antes de sair, para o recebimento separar o que foi o
sistema do que foi uma pessoa respondendo pelo celular (é assim que a Luiza percebe que um humano assumiu).
"""
from __future__ import annotations

import hashlib
import logging
import random
import re
import threading
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.atendimento import configuracao
from app.core import whatsapp
from app.models import AtContato, AtEnvio, AtMensagem, agora

log = logging.getLogger("contask.atendimento")

LEMBRAR_S = 300
PAUSA_ENCADEAMENTO_S = (4, 9)  # entre o vídeo e o texto do mesmo comunicado
INTERVALO_FILA_S = (25, 70)  # entre duas mensagens ativas (o WhatsApp desconfia de envio em rajada)
_recentes: dict[str, float] = {}
_ids: dict[str, float] = {}
_trava = threading.Lock()
_ultimo_envio_fila = {"em": 0.0, "espera": 0.0}


def _assinatura(tel: str, texto: str) -> str:
    return hashlib.sha256(f"{tel[-8:]}|{' '.join((texto or '').split())}".encode()).hexdigest()


def _limpar(agora_s: float) -> None:
    for d in (_recentes, _ids):
        for k in [k for k, v in d.items() if agora_s - v > LEMBRAR_S]:
            del d[k]


def lembrar(tel: str, texto: str, wa_id: str | None = None) -> None:
    agora_s = time.monotonic()
    with _trava:
        _limpar(agora_s)
        _recentes[_assinatura(tel, texto)] = agora_s
        if wa_id:
            _ids[wa_id] = agora_s


def foi_o_sistema(tel: str, texto: str, wa_id: str | None) -> bool:
    with _trava:
        _limpar(time.monotonic())
        return bool((wa_id and wa_id in _ids) or _assinatura(tel, texto) in _recentes)


def partes(texto: str) -> list[str]:
    """Resposta longa vira mensagens curtas, como uma pessoa escreve no WhatsApp."""
    blocos = [b.strip() for b in re.split(r"\n\s*\n", (texto or "").strip()) if b.strip()]
    saida: list[str] = []
    for b in blocos:
        if saida and len(saida[-1]) + len(b) < 160 and not b.startswith(("-", "•", "*", "1")):
            saida[-1] += "\n\n" + b
        else:
            saida.append(b)
    while len(saida) > 4:  # no máximo 4 balões
        saida[-2] += "\n\n" + saida.pop()
    return saida


def mandar(db: Session, c: AtContato, texto: str, autor: str, origem: str = "conversa", usuario_id: int | None = None,
           digitar: bool = False) -> AtMensagem:
    """Envia agora e guarda no histórico (com o erro, se não saiu)."""
    m = AtMensagem(contato_id=c.id, direcao="saida", autor=autor, texto=texto, origem=origem, usuario_id=usuario_id)
    lembrar(c.telefone, texto)
    try:
        espera = min(6000, 900 + len(texto) * 25) if digitar else 0
        m.wa_id = whatsapp.enviar_texto(c.telefone, texto, espera)
        if m.wa_id:
            lembrar(c.telefone, texto, m.wa_id)
            if db.scalar(select(AtMensagem.id).where(AtMensagem.wa_id == m.wa_id)):
                m.wa_id = None  # o recebimento já gravou esta (corrida rara): fica só a nossa
    except whatsapp.ErroWhatsapp as e:
        m.erro = str(e)[:300]
    db.add(m)
    c.ultima_saida_em = agora()
    db.flush()
    return m


TIPOS_ARQUIVO = {"audio": "audio", "image": "imagem", "video": "video", "document": "documento"}
ROTULO_ARQUIVO = {"audio": "Áudio", "imagem": "Imagem", "video": "Vídeo", "documento": "Arquivo"}


def mandar_arquivo(db: Session, c: AtContato, conteudo: bytes, nome: str, mimetype: str, legenda: str, autor: str,
                   origem: str = "conversa", usuario_id: int | None = None) -> AtMensagem:
    """Envia um arquivo (PDF, imagem, documento ou áudio). O arquivo não fica guardado: o histórico registra o nome."""
    tipo = TIPOS_ARQUIVO[whatsapp.tipo_midia(mimetype)]
    descricao = f"[{ROTULO_ARQUIVO[tipo]}: {nome}]" + (f"\n{legenda}" if legenda else "")
    m = AtMensagem(contato_id=c.id, direcao="saida", autor=autor, texto=descricao, tipo=tipo, origem=origem,
                   usuario_id=usuario_id)
    lembrar(c.telefone, legenda or "")
    try:
        m.wa_id = whatsapp.enviar_midia(c.telefone, conteudo, nome, mimetype, legenda)
        if m.wa_id:
            lembrar(c.telefone, legenda or "", m.wa_id)
            if db.scalar(select(AtMensagem.id).where(AtMensagem.wa_id == m.wa_id)):
                m.wa_id = None
    except whatsapp.ErroWhatsapp as e:
        m.erro = str(e)[:300]
    db.add(m)
    c.ultima_saida_em = agora()
    db.flush()
    return m


def enfileirar(db: Session, c: AtContato, texto: str, origem: str, ref_id: int | None = None) -> AtEnvio | None:
    """Mensagem ativa: entra na fila (nunca para quem pediu para sair)."""
    if c.optout or not (texto or "").strip():
        return None
    if origem != "comunicado":  # o comunicado é escrito pela equipe e sai como ela escreveu
        from app.atendimento.apresentacao import corrigir
        texto = corrigir(texto)
    e = AtEnvio(contato_id=c.id, texto=texto.strip(), origem=origem, ref_id=ref_id, situacao="pendente")
    db.add(e)
    db.flush()
    return e


def processar_fila(db: Session, forcar: bool = False) -> AtEnvio | None:
    """Manda a próxima mensagem da fila se já passou o intervalo e está no horário. Cobrança sai a qualquer hora
    do horário comercial; o resto respeita o horário configurado."""
    agora_s = time.monotonic()
    if not forcar and agora_s - _ultimo_envio_fila["em"] < _ultimo_envio_fila["espera"]:
        return None
    if not whatsapp.ligado() and not forcar:
        return None
    cfg = configuracao.obter(db)
    if not configuracao.no_horario(cfg):
        return None
    e = db.scalar(select(AtEnvio).where(AtEnvio.situacao == "pendente").order_by(AtEnvio.id).limit(1))
    if e is None:
        return None
    c = db.get(AtContato, e.contato_id)
    if c is None or (c.optout and e.origem != "cobranca"):
        e.situacao, e.erro = "cancelado", "Contato pediu para não receber mensagens."
        db.commit()
        return e
    midia = midia_do_comunicado(db, e.ref_id) if e.origem == "comunicado" and e.ref_id else None
    m = None
    if midia is not None:  # encadeamento: primeiro o vídeo (ou imagem/PDF), depois o texto
        conteudo, nome, tipo = midia
        m = mandar_arquivo(db, c, conteudo, nome, tipo, "", "sistema", e.origem)
        if not m.erro:
            time.sleep(random.uniform(*PAUSA_ENCADEAMENTO_S))
    if m is None or not m.erro:
        m = mandar(db, c, e.texto, "sistema", e.origem)
    e.situacao, e.erro, e.enviado_em = ("erro", m.erro, None) if m.erro else ("enviado", None, agora())
    if not m.erro and e.origem in ("followup", "prospeccao"):
        c.followups_seguidos = (c.followups_seguidos or 0) + 1
    _depois_de_enviar(db, e)
    db.commit()
    _ultimo_envio_fila.update(em=agora_s, espera=random.uniform(*INTERVALO_FILA_S))
    return e


def pasta_comunicados():
    from app.core.config import config
    p = config().dados_dir / "comunicados"
    p.mkdir(parents=True, exist_ok=True)
    return p


def midia_do_comunicado(db: Session, cid: int) -> tuple[bytes, str, str] | None:
    """(conteúdo, nome, mimetype) do arquivo que sai antes do texto, ou None."""
    from app.models import AtComunicado
    com = db.get(AtComunicado, cid)
    if com is None or not com.midia_nome:
        return None
    arq = pasta_comunicados() / str(com.id)
    if not arq.is_file():
        return None
    return arq.read_bytes(), com.midia_nome, com.midia_tipo or "application/octet-stream"


def apagar_midia(cid: int) -> None:
    try:
        (pasta_comunicados() / str(cid)).unlink(missing_ok=True)
    except OSError:
        log.warning("Não foi possível apagar o arquivo do comunicado %s", cid)


def _depois_de_enviar(db: Session, e: AtEnvio) -> None:
    from app.models import AtComunicado, AtFollowup, AtListaItem
    if e.origem == "followup" and e.ref_id:
        f = db.get(AtFollowup, e.ref_id)
        if f is not None:
            f.situacao, f.enviado_em = ("enviado", agora()) if e.situacao == "enviado" else ("descartado", None)
    elif e.origem == "prospeccao" and e.ref_id:
        it = db.get(AtListaItem, e.ref_id)
        if it is not None:
            it.situacao, it.enviado_em = ("enviado", agora()) if e.situacao == "enviado" else ("erro", None)
    elif e.origem == "comunicado" and e.ref_id:
        com = db.get(AtComunicado, e.ref_id)
        if com is not None and not db.scalar(select(AtEnvio.id).where(
                AtEnvio.origem == "comunicado", AtEnvio.ref_id == com.id, AtEnvio.situacao == "pendente")):
            com.situacao = "enviado"
            apagar_midia(com.id)  # terminou: o vídeo não fica guardado


def enviados_hoje(db: Session, origem: str) -> int:
    """Mensagens dessa origem que entraram na fila hoje (horário de Brasília)."""
    from datetime import datetime

    from sqlalchemy import func

    from app.core import escritorios as regras
    inicio = datetime.now(regras.BRASILIA).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(AtEnvio).where(
        AtEnvio.origem == origem, AtEnvio.criado_em >= inicio)) or 0


def zerar_para_testes() -> None:
    with _trava:
        _recentes.clear()
        _ids.clear()
    _ultimo_envio_fila.update(em=0.0, espera=0.0)

