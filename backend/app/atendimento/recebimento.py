"""Mensagens que a Evolution avisa (webhook MESSAGES_UPSERT): grava no histórico e põe na fila de resposta.

- Mensagem da pessoa: grava, zera os follow-ups seguidos e agenda a resposta da Luiza para daqui a alguns segundos
  (junta mensagens mandadas em sequência numa resposta só).
- Mensagem enviada pelo celular do Contask que não saiu do sistema: é um humano respondendo. A Luiza pausa nesta
  conversa por `pausa_humano_min` (2 horas); cada nova mensagem humana empurra o prazo.
- SAIR, PARAR e parecidos: a pessoa deixa de receber mensagens ativas na hora, sem depender da IA.
- Grupos e status são ignorados. Os números da equipe conversam normalmente (marcados por `contatos.da_equipe`).
- A cada poucos minutos, `recuperar_perdidas` confere as mensagens que a Evolution guardou e grava as que o aviso
  não trouxe (sistema reiniciando, falha no aviso).
"""
from __future__ import annotations

import base64
import logging
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.atendimento import configuracao, contatos, envio, vinculo
from app.core import whatsapp
from app.models import AtContato, AtFollowup, AtMensagem, agora

log = logging.getLogger("contask.atendimento")

JUNTAR_S = 8  # espera por mais mensagens antes de responder
RECUPERAR_H = 12  # janela da conferência com a Evolution (mensagens que o aviso não trouxe)
PALAVRAS_SAIR = {"sair", "parar", "pare", "stop", "descadastrar", "cancelar mensagens", "não quero mais mensagens",
                 "nao quero mais mensagens"}


def _texto(msg: dict) -> tuple[str, str, dict | None]:
    """(texto, tipo, mídia) da mensagem do WhatsApp."""
    m = msg.get("message") or {}
    if m.get("conversation"):
        return m["conversation"], "texto", None
    if (m.get("extendedTextMessage") or {}).get("text"):
        return m["extendedTextMessage"]["text"], "texto", None
    for chave, tipo in (("audioMessage", "audio"), ("imageMessage", "imagem"), ("documentMessage", "documento"),
                        ("documentWithCaptionMessage", "documento"), ("videoMessage", "video"), ("stickerMessage", "figurinha")):
        if chave in m:
            corpo = m[chave] or {}
            if chave == "documentWithCaptionMessage":
                corpo = ((corpo.get("message") or {}).get("documentMessage")) or {}
            return (corpo.get("caption") or ""), tipo, corpo
    for chave in ("buttonsResponseMessage", "listResponseMessage", "templateButtonReplyMessage"):
        if chave in m:
            corpo = m[chave] or {}
            return (corpo.get("selectedDisplayText") or corpo.get("title") or ""), "texto", None
    return "", "outro", None


def _telefone(data: dict) -> str | None:
    k = data.get("key") or {}
    jid = k.get("remoteJid") or ""
    if jid.endswith("@g.us") or jid.startswith("status@") or jid.endswith("@broadcast") or jid.endswith("@newsletter"):
        return None
    if jid.endswith("@lid"):  # contas com identificador privado: o número vem em outro campo
        jid = k.get("remoteJidAlt") or k.get("senderPn") or data.get("senderPn") or ""
    return contatos.telefone(jid.split("@")[0])


def _ler_midia(data: dict, tipo: str, corpo: dict) -> str:
    """Áudio vira transcrição; imagem e PDF viram o texto lido (comprovantes, prints de erro)."""
    from app.assistente import anexos
    if tipo not in ("audio", "imagem", "documento"):
        return ""
    b64 = (data.get("message") or {}).get("base64") or data.get("base64")
    try:
        dados = base64.b64decode(b64) if b64 else whatsapp.midia_base64(data)
    except (ValueError, whatsapp.ErroWhatsapp):
        dados = None
    if not dados:
        return ""
    nome = corpo.get("fileName") or {"audio": "audio.ogg", "imagem": "imagem.jpg"}.get(tipo, "arquivo.pdf")
    try:
        a = anexos.ler(nome, dados)
    except Exception as e:  # noqa: BLE001 - arquivo que não dá para ler não derruba o recebimento
        log.info("Mídia do WhatsApp não lida: %s", e)
        return ""
    return (getattr(a, "texto", "") or "").strip()


def _momento(data: dict) -> datetime:
    ts = data.get("messageTimestamp")
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc) if ts else agora()
    except (TypeError, ValueError, OverflowError):
        return agora()


def processar(db: Session, corpo: dict) -> str:
    """Trata um aviso da Evolution. Devolve o que foi feito (para teste e log)."""
    evento = str(corpo.get("event") or "").lower().replace("_", ".")
    if evento and evento != "messages.upsert":
        return "ignorado"
    itens = corpo.get("data")
    itens = itens if isinstance(itens, list) else [itens] if isinstance(itens, dict) else []
    feito = "ignorado"
    for data in itens:
        feito = _uma(db, data) or feito
    db.commit()
    return feito


def _uma(db: Session, data: dict) -> str | None:
    k = data.get("key") or {}
    tel = _telefone(data)
    if not tel:
        return None
    wa_id = k.get("id")
    if wa_id and db.scalar(select(AtMensagem.id).where(AtMensagem.wa_id == wa_id)):
        return "repetida"
    texto, tipo, corpo = _texto(data)
    cfg = configuracao.obter(db)
    if k.get("fromMe"):
        if envio.foi_o_sistema(tel, texto, wa_id):
            return "nossa"
        c = contatos.obter_ou_criar(db, tel)
        db.add(AtMensagem(contato_id=c.id, direcao="saida", autor="humano", texto=texto or f"({tipo})", tipo=tipo,
                          wa_id=wa_id, criado_em=_momento(data)))
        c.pausada_ate = agora() + timedelta(minutes=cfg.pausa_humano_min or 120)
        c.precisa_humano, c.responder_em, c.ultima_saida_em = False, None, agora()
        return "humano"

    c = contatos.obter_ou_criar(db, tel, data.get("pushName"))
    if tipo in ("audio", "imagem", "documento") and corpo is not None:
        lido = _ler_midia(data, tipo, corpo)
        rotulo = {"audio": "Áudio", "imagem": "Imagem", "documento": "Arquivo"}[tipo]
        if tipo == "audio":
            texto = f"[{rotulo} transcrito] {lido}" if lido else "[Áudio que não deu para ouvir]"
        else:
            texto = "\n\n".join(x for x in [texto, f"[{rotulo} enviado. Texto lido do arquivo:]\n{lido[:3000]}" if lido
                                            else f"[{rotulo} enviado, sem texto legível]"] if x)
    elif tipo in ("video", "figurinha", "outro") and not texto:
        texto = {"video": "[Vídeo enviado]", "figurinha": "[Figurinha]"}.get(tipo, "[Mensagem sem texto]")
    db.add(AtMensagem(contato_id=c.id, direcao="entrada", autor="contato", texto=texto, tipo=tipo if tipo in (
        "texto", "audio", "imagem", "documento") else "texto", wa_id=wa_id, criado_em=_momento(data)))
    c.ultima_entrada_em, c.followups_seguidos = agora(), 0
    # Quem responde cancela as retomadas automáticas que ainda não saíram
    for f in db.scalars(select(AtFollowup).where(AtFollowup.contato_id == c.id, AtFollowup.situacao == "agendado",
                                                  AtFollowup.origem.in_(("regra", "luiza")))):
        f.situacao = "descartado"
    # CONECTAR 123456: código gerado em Configurações > WhatsApp; liga o número ao usuário sem passar pela IA
    codigo = vinculo.pedido(texto) if tipo == "texto" else None
    if codigo:
        db.flush()
        m = db.scalar(select(AtMensagem).where(AtMensagem.contato_id == c.id).order_by(AtMensagem.id.desc()))
        _ligou, resposta = vinculo.confirmar(db, c, codigo, m.id if m else None)
        c.responder_em = None
        envio.mandar(db, c, resposta, "sistema", origem="conectar")
        return "conectado" if _ligou else "conectar_recusado"
    if _quer_sair(texto) and not c.optout:
        c.optout = True
        db.flush()
        envio.mandar(db, c, "Tudo certo, não vou mais te mandar mensagens por aqui. Se precisar de algo, é só chamar. 🙂",
                     "sistema")
        return "optout"
    c.responder_em = agora() + timedelta(seconds=JUNTAR_S)
    return "recebida"


def _quer_sair(texto: str) -> bool:
    t = re.sub(r"[^\wà-úç ]", "", (texto or "").strip().lower())
    return t in PALAVRAS_SAIR


def importar_historico(db: Session, c: AtContato) -> int:
    """Traz da Evolution as mensagens que ela guardou desta conversa e ainda não estão no nosso histórico."""
    novas = 0
    for data in whatsapp.historico(c.telefone, 200):
        k = data.get("key") or {}
        wa_id = k.get("id")
        if not wa_id or db.scalar(select(AtMensagem.id).where(AtMensagem.wa_id == wa_id)):
            continue
        texto, tipo, _ = _texto(data)
        if not texto:
            continue
        de_mim = bool(k.get("fromMe"))
        db.add(AtMensagem(contato_id=c.id, direcao="saida" if de_mim else "entrada",
                          autor="humano" if de_mim else "contato", texto=texto, tipo="texto", wa_id=wa_id,
                          origem="historico", criado_em=_momento(data)))
        novas += 1
    db.commit()
    return novas


def recuperar_perdidas(db: Session, horas: int = RECUPERAR_H) -> int:
    """Traz as mensagens que a Evolution recebeu e o sistema não gravou (aviso perdido numa reinicialização ou falha).

    Vale para todos os números, inclusive os da equipe. A mensagem da pessoa passa pelo mesmo caminho do aviso (SAIR,
    CONECTAR, mídia) e a Luiza só responde se ninguém escreveu na conversa depois dela. A enviada pelo celular do
    Contask (a equipe atende por ele) entra como resposta humana, salvo quando é uma das nossas: mesmo código ou mesmo
    texto gravado pelo sistema naquela conversa; a pausa da Luiza conta a partir do horário da mensagem."""
    if not whatsapp.configurado():
        return 0
    try:
        recebidas = whatsapp.recentes(agora() - timedelta(hours=horas))
    except whatsapp.ErroWhatsapp as e:
        log.info("Recuperação de mensagens do WhatsApp não rodou: %s", e)
        return 0
    novas = 0
    # Primeiro as do celular do Contask, depois as das pessoas (cada grupo da mais antiga para a mais nova): assim a
    # resposta que a equipe já deu está gravada quando a mensagem da pessoa é conferida.
    for data in sorted(recebidas, key=lambda m: (not (m.get("key") or {}).get("fromMe"), int(m.get("messageTimestamp") or 0))):
        k = data.get("key") or {}
        wa_id = k.get("id")
        if not wa_id or db.scalar(select(AtMensagem.id).where(AtMensagem.wa_id == wa_id)):
            continue
        if k.get("fromMe"):
            novas += _recuperar_humana(db, data)
            continue
        feito = _uma(db, data)
        if feito is None:
            continue
        novas += 1
        db.flush()
        m = db.scalar(select(AtMensagem).where(AtMensagem.wa_id == wa_id))
        if m is not None and feito == "recebida":
            depois = db.scalar(select(AtMensagem.id).where(AtMensagem.contato_id == m.contato_id,
                                                          AtMensagem.direcao == "saida",
                                                          AtMensagem.criado_em > m.criado_em))
            if depois:
                db.get(AtContato, m.contato_id).responder_em = None
    db.commit()
    if novas:
        log.warning("WhatsApp: %s mensagem(ns) recuperada(s) da Evolution que não tinham chegado pelo aviso.", novas)
    return novas


def _recuperar_humana(db: Session, data: dict) -> int:
    """Mensagem do celular do Contask que o aviso não trouxe: resposta da equipe, ou uma nossa sem o código gravado."""
    tel = _telefone(data)
    if not tel:
        return 0
    texto, tipo, _ = _texto(data)
    if envio.foi_o_sistema(tel, texto, (data.get("key") or {}).get("id")):
        return 0
    momento = _momento(data)
    c = contatos.obter_ou_criar(db, tel)
    if c.id is not None and texto:
        perto = db.scalar(select(AtMensagem.id).where(
            AtMensagem.contato_id == c.id, AtMensagem.direcao == "saida", AtMensagem.texto == texto,
            AtMensagem.criado_em >= momento - timedelta(minutes=10), AtMensagem.criado_em <= momento + timedelta(minutes=10)))
        if perto:
            return 0
    cfg = configuracao.obter(db)
    db.add(AtMensagem(contato_id=c.id, direcao="saida", autor="humano", texto=texto or f"({tipo})",
                      tipo=tipo if tipo in ("texto", "audio", "imagem", "documento") else "texto",
                      wa_id=(data.get("key") or {}).get("id"), criado_em=momento))
    ate = momento + timedelta(minutes=cfg.pausa_humano_min or 120)
    atual = c.pausada_ate.replace(tzinfo=timezone.utc) if c.pausada_ate and c.pausada_ate.tzinfo is None else c.pausada_ate
    if ate > agora() and (atual is None or ate > atual):
        c.pausada_ate = ate
        c.precisa_humano, c.responder_em = False, None
    return 1


def contatos_para_responder(db: Session) -> list[int]:
    return list(db.scalars(select(AtContato.id).where(AtContato.responder_em.is_not(None),
                                                      AtContato.responder_em <= agora()).order_by(AtContato.responder_em)))
