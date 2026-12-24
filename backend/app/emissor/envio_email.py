"""Envio da NFS-e por e-mail (DANFSe em PDF + XML), pela caixa do sistema (notas@).

Vale para qualquer nota do escritório: as emitidas pelo Contask e as que chegaram pelo ADN (prestadas ou
tomadas). A nota recorrente pode pedir o envio automático: a nota nasce com `email_pendente` e o e-mail sai
assim que ela é autorizada (na hora da transmissão ou numa verificação seguinte).

Cuidados: no máximo LIMITE_DESTINATARIOS por envio e LIMITE_DIA envios por escritório em 24 horas (a caixa
é do sistema; não pode virar disparo em massa). O conteúdo do e-mail não vai para log.
"""
from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, null, select
from sqlalchemy.orm import Session

from app.core import email as email_sistema
from app.core.config import config
from app.models import Empresa, Nota, NotaEmitida, NotaEnvio, NotaRecorrente, Usuario, agora

log = logging.getLogger("contask.envio_email")

LIMITE_DESTINATARIOS = 5
LIMITE_DIA = 200
TENTATIVAS_AUTOMATICAS = 3
_EMAIL = re.compile(r"^[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[^@\s,;<>\"']+$")


class ErroEnvio(Exception):
    """Mensagem pensada para o usuário."""

    def __init__(self, mensagem: str, status: int = 422):
        super().__init__(mensagem)
        self.status = status


@dataclass
class Pacote:
    escritorio_id: int
    empresa_id: int
    chave: str
    numero: str | None
    prestador: str
    tomador: str | None
    valor: Decimal | None
    emissao: datetime | None
    cancelada: bool
    xml: bytes
    pdf: bytes
    nota_id: int | None = None
    nota_emitida_id: int | None = None


def destinatarios(texto: str | list[str] | None) -> list[str]:
    """Separa por vírgula, ponto e vírgula ou espaço; valida e tira repetidos."""
    partes = texto if isinstance(texto, list) else re.split(r"[,;\s]+", texto or "")
    lista: list[str] = []
    for p in partes:
        p = (p or "").strip().lower()
        if not p:
            continue
        if len(p) > 200 or not _EMAIL.match(p):
            raise ErroEnvio(f"E-mail inválido: {p}")
        if p not in lista:
            lista.append(p)
    if not lista:
        raise ErroEnvio("Informe pelo menos um e-mail de destino.")
    if len(lista) > LIMITE_DESTINATARIOS:
        raise ErroEnvio(f"No máximo {LIMITE_DESTINATARIOS} destinatários por envio.")
    return lista


# --- montagem do pacote ---------------------------------------------------------------------------

def _ler(rel: str | None, faltando: str) -> bytes:
    if not rel or not (config().dados_dir / rel).is_file():
        raise ErroEnvio(faltando, 404)
    return (config().dados_dir / rel).read_bytes()


def pacote_adn(db: Session, n: Nota) -> Pacote:
    from fastapi import HTTPException
    from app.api.notas import pdf_da_nota
    e = db.get(Empresa, n.empresa_id)
    xml = _ler(n.xml_path, "O XML desta nota não está no servidor. Rode a busca de novo.")
    try:
        pdf = pdf_da_nota(db, n)
    except HTTPException as ex:
        raise ErroEnvio(str(ex.detail), ex.status_code) from None
    return Pacote(escritorio_id=e.escritorio_id, empresa_id=n.empresa_id, chave=n.chave, numero=n.numero,
                  prestador=n.emitente_nome or "-", tomador=n.tomador_nome, valor=n.valor_servico,
                  emissao=n.data_emissao, cancelada=n.status == "cancelada", xml=xml, pdf=pdf, nota_id=n.id)


def pacote_emitida(db: Session, n: NotaEmitida) -> Pacote:
    from app.fiscal import danfse_receita
    from app.fiscal.parser import XmlInvalido, parse_nfse
    if n.situacao not in ("autorizada", "cancelada") or not n.chave:
        raise ErroEnvio("Só dá para enviar nota autorizada.", 409)
    xml = _ler(n.xml_nfse_path, "O XML da nota autorizada não está no servidor.")
    cancelada = n.situacao == "cancelada"
    marca = ("SUBSTITUÍDA" if n.substituida_por_id else "CANCELADA") if cancelada else None
    try:
        pdf, _ = danfse_receita.gerar(xml, marca_dagua=marca)
        d = parse_nfse(xml)
    except XmlInvalido as ex:
        raise ErroEnvio(f"Não foi possível gerar o DANFSe: XML inválido ({ex}).") from None
    e = db.get(Empresa, n.empresa_id)
    return Pacote(escritorio_id=n.escritorio_id, empresa_id=n.empresa_id, chave=n.chave, numero=n.numero_nfse or d.numero,
                  prestador=d.emitente_nome or e.razao_social, tomador=d.tomador_nome or (n.tomador or {}).get("nome"),
                  valor=n.valor_servico, emissao=d.data_emissao, cancelada=cancelada, xml=xml, pdf=pdf,
                  nota_emitida_id=n.id)


def sugestao_adn(n: Nota) -> str | None:
    """Nota prestada: o e-mail do tomador que está no XML."""
    from app.fiscal.parser import email_tomador
    if n.papel != "prestada" or not n.xml_path or not (config().dados_dir / n.xml_path).is_file():
        return None
    return email_tomador((config().dados_dir / n.xml_path).read_bytes())


def sugestao_emitida(n: NotaEmitida) -> str | None:
    return ((n.tomador or {}).get("email") or "").strip() or None


# --- texto do e-mail -----------------------------------------------------------------------------

def _moeda(v: Decimal | None) -> str:
    if v is None:
        return "-"
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def assunto_padrao(p: Pacote) -> str:
    num = f"nº {p.numero}" if p.numero else ""
    return f"NFS-e {num} {'cancelada ' if p.cancelada else ''}- {p.prestador}".replace("  ", " ")


def _texto(p: Pacote, mensagem: str | None, assunto: str | None = None) -> tuple[str, str, str]:
    num = f"nº {p.numero}" if p.numero else ""
    assunto = " ".join((assunto or "").split()) or assunto_padrao(p)
    linhas = [
        ("Prestador", p.prestador),
        ("Tomador", p.tomador or "-"),
        ("Número", p.numero or "-"),
        ("Emissão", p.emissao.strftime("%d/%m/%Y") if p.emissao else "-"),
        ("Valor do serviço", _moeda(p.valor)),
        ("Chave de acesso", p.chave),
    ]
    abertura = (f"Segue a NFS-e {num} emitida por {p.prestador}" + (f" para {p.tomador}" if p.tomador else "") + ".")
    if p.cancelada:
        abertura += " Atenção: esta nota está CANCELADA."
    msg = (mensagem or "").strip()
    rodape = ("Em anexo: o DANFSe (PDF) e o XML da nota. A autenticidade pode ser conferida pela chave de acesso "
              "na consulta pública do portal da NFS-e Nacional (nfse.gov.br).")
    texto = "\n".join(["Olá,", "", abertura, ""] + [f"{r}: {v}" for r, v in linhas]
                      + ([""] + [msg] if msg else []) + ["", rodape, "", "Enviado pelo Contask NF."])
    e = html.escape
    tabela = "".join(f'<tr><td style="padding:2px 12px 2px 0;color:#555">{e(r)}</td><td><b>{e(v)}</b></td></tr>'
                     for r, v in linhas)
    corpo_msg = f'<p style="white-space:pre-line">{e(msg)}</p>' if msg else ""
    html_ = (f'<div style="font-family:Arial,sans-serif;font-size:14px;color:#111">'
             f"<p>Olá,</p><p>{e(abertura)}</p><table>{tabela}</table>{corpo_msg}"
             f'<p style="color:#555">{e(rodape)}</p><p style="color:#888;font-size:12px">Enviado pelo Contask NF.</p></div>')
    return assunto, texto, html_


# --- envio ---------------------------------------------------------------------------------------

def _enviados_24h(db: Session, esc: int) -> int:
    return int(db.scalar(select(func.count()).select_from(NotaEnvio).where(
        NotaEnvio.escritorio_id == esc, NotaEnvio.situacao == "enviado",
        NotaEnvio.criado_em >= agora() - timedelta(hours=24))) or 0)


LIMITE_ASSUNTO = 200


def enviar(db: Session, p: Pacote, para: list[str], mensagem: str | None, usuario_id: int | None, *,
           recorrente_id: int | None = None, automatico: bool = False, assunto: str | None = None) -> NotaEnvio:
    """Envia e registra o resultado. Erro de e-mail fica registrado e sobe como ErroEnvio."""
    from app.core.demonstracao import eh_demonstracao
    if eh_demonstracao(db, p.escritorio_id):  # demonstração: registra como enviado, sem mandar nada
        reg = NotaEnvio(escritorio_id=p.escritorio_id, empresa_id=p.empresa_id, chave=p.chave, nota_id=p.nota_id,
                        nota_emitida_id=p.nota_emitida_id, recorrente_id=recorrente_id, usuario_id=usuario_id,
                        para=", ".join(para), situacao="enviado", automatico=automatico, criado_em=agora())
        db.add(reg)
        db.commit()
        return reg
    if not email_sistema.configurado():
        raise ErroEnvio("O e-mail do sistema ainda não está configurado no servidor. Fale com o suporte.", 503)
    if _enviados_24h(db, p.escritorio_id) >= LIMITE_DIA:
        raise ErroEnvio(f"Limite de {LIMITE_DIA} envios por e-mail em 24 horas atingido. Tente mais tarde.", 429)
    if mensagem and len(mensagem) > 2000:
        raise ErroEnvio("A mensagem pode ter no máximo 2.000 caracteres.")
    if assunto and len(assunto) > LIMITE_ASSUNTO:
        raise ErroEnvio(f"O assunto pode ter no máximo {LIMITE_ASSUNTO} caracteres.")
    u = db.get(Usuario, usuario_id) if usuario_id else None
    assunto, texto, corpo_html = _texto(p, mensagem, assunto)
    nome = f"NFSe_{p.numero or ''}_{p.chave}".replace("__", "_")
    reg = NotaEnvio(escritorio_id=p.escritorio_id, empresa_id=p.empresa_id, chave=p.chave, nota_id=p.nota_id,
                    nota_emitida_id=p.nota_emitida_id, recorrente_id=recorrente_id, usuario_id=usuario_id,
                    para=", ".join(para), situacao="enviado", automatico=automatico, criado_em=agora())
    try:
        email_sistema.enviar(para, assunto, texto, corpo_html,
                             anexos=[(f"{nome}.pdf", p.pdf, "application/pdf"), (f"{nome}.xml", p.xml, "application/xml")],
                             responder_para=u.email if u is not None and u.escritorio_id else None)
    except email_sistema.ErroEmail as ex:
        reg.situacao, reg.erro = "erro", str(ex)
        db.add(reg)
        db.commit()
        raise ErroEnvio(str(ex), 502) from None
    db.add(reg)
    db.commit()
    return reg


def enviar_whatsapp(db: Session, p: Pacote, para: str, mensagem: str | None, usuario_id: int | None, *,
                    recorrente_id: int | None = None, automatico: bool = False) -> NotaEnvio:
    """Manda o DANFSe (PDF) pelo WhatsApp do Contask e registra no mesmo histórico do e-mail ("WhatsApp +55...")."""
    from app.core import whatsapp
    from app.core.demonstracao import eh_demonstracao
    try:
        numero = whatsapp.numero(para)
    except whatsapp.ErroWhatsapp as ex:
        raise ErroEnvio(str(ex)) from None
    if mensagem and len(mensagem) > 2000:
        raise ErroEnvio("A mensagem pode ter no máximo 2.000 caracteres.")
    reg = NotaEnvio(escritorio_id=p.escritorio_id, empresa_id=p.empresa_id, chave=p.chave, nota_id=p.nota_id,
                    nota_emitida_id=p.nota_emitida_id, recorrente_id=recorrente_id, usuario_id=usuario_id,
                    para=f"WhatsApp +{numero}", situacao="enviado", automatico=automatico, criado_em=agora())
    if eh_demonstracao(db, p.escritorio_id):  # demonstração: registra como enviado, sem mandar nada
        db.add(reg)
        db.commit()
        return reg
    if not whatsapp.ligado():
        raise ErroEnvio("O WhatsApp do Contask está desconectado agora. Tente mais tarde ou envie por e-mail.", 503)
    if _enviados_24h(db, p.escritorio_id) >= LIMITE_DIA:
        raise ErroEnvio(f"Limite de {LIMITE_DIA} envios em 24 horas atingido. Tente mais tarde.", 429)
    tipo = "NFS-e cancelada" if p.cancelada else "NFS-e"
    legenda = "\n".join(x for x in (
        f"*{tipo} nº {p.numero or '-'}*", f"Prestador: {p.prestador}", f"Tomador: {p.tomador}" if p.tomador else None,
        f"Valor: {_moeda(p.valor)}", f"Chave de acesso: {p.chave}", "", (mensagem or "").strip() or None,
        "Enviado pelo Contask NF.") if x is not None)
    nome = f"NFSe_{p.numero or ''}_{p.chave}".replace("__", "_")
    try:
        whatsapp.enviar_documento(numero, p.pdf, f"{nome}.pdf", legenda)
    except whatsapp.ErroWhatsapp as ex:
        reg.situacao, reg.erro = "erro", str(ex)
        db.add(reg)
        db.commit()
        raise ErroEnvio(str(ex), 502) from None
    db.add(reg)
    db.commit()
    return reg


def sugestao_whatsapp(n: NotaEmitida) -> str | None:
    """Telefone do tomador, quando a nota emitida pelo Contask tem."""
    tomador = n.tomador if isinstance(n.tomador, dict) else {}
    return (tomador.get("telefone") or "").strip() or None


def envio_out(r: NotaEnvio, nomes: dict[int, str] | None = None) -> dict:
    from datetime import timezone
    criado = r.criado_em if r.criado_em.tzinfo else r.criado_em.replace(tzinfo=timezone.utc)
    return {"id": r.id, "para": r.para, "situacao": r.situacao, "erro": r.erro, "automatico": r.automatico,
            "criado_em": criado, "por": (nomes or {}).get(r.usuario_id) if r.usuario_id else None}


def historico(db: Session, esc: int, empresa_id: int, chave: str) -> list[dict]:
    envios = list(db.scalars(select(NotaEnvio).where(NotaEnvio.escritorio_id == esc, NotaEnvio.empresa_id == empresa_id,
                                                     NotaEnvio.chave == chave)
                             .order_by(NotaEnvio.criado_em.desc(), NotaEnvio.id.desc()).limit(20)))
    ids = {r.usuario_id for r in envios if r.usuario_id}
    nomes = {u.id: u.nome or u.email for u in db.scalars(select(Usuario).where(Usuario.id.in_(ids)))} if ids else {}
    return [envio_out(r, nomes) for r in envios]


# --- envio automático e aviso (nota recorrente) ------------------------------------------------------

def preparar_automatico(rec: NotaRecorrente, nota: NotaEmitida, emissao=None) -> None:
    """Marca a nota da recorrência para o e-mail ao tomador e o aviso, assim que ela tiver resultado.

    O assunto e a mensagem aceitam as variáveis de data ({mes_anterior}, {ultimo_dia_mes_anterior}…), trocadas
    aqui pela data da emissão."""
    from app.emissor import textos
    from app.emissor.recorrencia import hoje_brasilia
    aviso = aviso_valido(rec.aviso)
    if not rec.email_enviar and not aviso and not rec.whatsapp_enviar:
        return
    d = emissao or hoje_brasilia()
    para = (rec.email_para or "").strip() or sugestao_emitida(nota) or ""
    nota.email_pendente = {"email": bool(rec.email_enviar), "para": para,
                           "mensagem": textos.aplicar(rec.email_mensagem, d) if rec.email_mensagem else "",
                           "assunto": textos.aplicar(rec.email_assunto, d) if rec.email_assunto else "",
                           "aviso": aviso, "tentativas": 0,
                           "whatsapp": ((rec.whatsapp_para or "").strip() or sugestao_whatsapp(nota) or "")
                           if rec.whatsapp_enviar else ""}


def aviso_valido(aviso: dict | None) -> dict | None:
    """Aviso ligado só com algum destino preenchido."""
    if not aviso:
        return None
    a = {"email": (aviso.get("email") or "").strip() or None, "whatsapp": (aviso.get("whatsapp") or "").strip() or None,
         "anexo": aviso.get("anexo", True) is not False}
    return a if a["email"] or a["whatsapp"] else None


def _texto_aviso(db: Session, rec: NotaRecorrente | None, n: NotaEmitida, p: Pacote | None) -> tuple[str, str]:
    e = db.get(Empresa, n.empresa_id)
    nome = rec.nome if rec is not None else "Nota recorrente"
    empresa = (e.apelido or e.razao_social) if e is not None else "-"
    tomador = (p.tomador if p else None) or (n.tomador or {}).get("nome") or "-"
    comp = n.competencia.strftime("%m/%Y") if getattr(n, "competencia", None) else "-"
    if n.situacao == "autorizada":
        num = (p.numero if p else None) or n.numero_nfse or "-"
        assunto = f"Nota recorrente emitida: {nome}"
        texto = (f"A nota recorrente \"{nome}\" foi emitida pelo Contask NF.\n\n"
                 f"Empresa: {empresa}\nNFS-e nº {num}\nTomador: {tomador}\nValor: {_moeda(n.valor_servico)}\n"
                 f"Competência: {comp}")
    else:
        assunto = f"Nota recorrente não autorizada: {nome}"
        texto = (f"A nota recorrente \"{nome}\" de {empresa} não foi autorizada.\n\n"
                 f"Motivo: {n.mensagem or 'sem detalhe'}\n\nConfira em Emissor > Notas recorrentes.")
    return assunto, texto


def avisar(db: Session, n: NotaEmitida, aviso: dict | None) -> list[str]:
    """Avisa por e-mail e/ou WhatsApp que a nota da recorrência saiu (com o PDF, se pedido) ou foi recusada.
    Devolve os erros, em texto para a tela. Na conta de demonstração nada sai."""
    from app.core import whatsapp
    from app.core.demonstracao import eh_demonstracao
    aviso = aviso_valido(aviso)
    if not aviso or eh_demonstracao(db, n.escritorio_id):
        return []
    rec = db.get(NotaRecorrente, n.recorrente_id) if n.recorrente_id else None
    p = None
    if n.situacao == "autorizada" and aviso["anexo"]:
        try:
            p = pacote_emitida(db, n)
        except ErroEnvio:
            p = None
    assunto, texto = _texto_aviso(db, rec, n, p)
    nome = f"NFSe_{(p.numero if p else '') or ''}_{n.chave or n.id}".replace("__", "_")
    erros = []
    if aviso["email"]:
        try:
            anexos = [(f"{nome}.pdf", p.pdf, "application/pdf"), (f"{nome}.xml", p.xml, "application/xml")] if p else None
            corpo = "<br>".join(html.escape(x) for x in texto.split("\n"))
            email_sistema.enviar(destinatarios(aviso["email"]), assunto, texto + "\n\nEnviado pelo Contask NF.",
                                 f'<div style="font-family:Arial,sans-serif;font-size:14px">{corpo}</div>', anexos=anexos)
        except (ErroEnvio, email_sistema.ErroEmail) as ex:
            erros.append(f"o aviso por e-mail não saiu ({ex})")
    if aviso["whatsapp"]:
        try:
            if p is not None:
                whatsapp.enviar_documento(aviso["whatsapp"], p.pdf, f"{nome}.pdf", f"*{assunto}*\n\n{texto}")
            else:
                whatsapp.enviar_texto(aviso["whatsapp"], f"*{assunto}*\n\n{texto}")
        except whatsapp.ErroWhatsapp as ex:
            erros.append(f"o aviso pelo WhatsApp não saiu ({ex})")
    return erros


def processar_pendentes(db: Session, ids: list[int] | None = None) -> int:
    """Envia os e-mails automáticos e os avisos das notas que já têm resultado. Devolve quantos e-mails saíram."""
    q = select(NotaEmitida).where(NotaEmitida.email_pendente.is_not(None))
    if ids is not None:
        q = q.where(NotaEmitida.id.in_(ids))
    enviados = 0
    for n in list(db.scalars(q)):
        pend = dict(n.email_pendente or {})
        if not pend:  # gravado como JSON null em versões anteriores: sai da fila
            n.email_pendente = null()
            db.commit()
            continue
        if n.situacao in ("enviando", "pendente"):
            continue  # ainda sem resultado: espera a próxima verificação
        rec = db.get(NotaRecorrente, n.recorrente_id) if n.recorrente_id else None
        # Aviso a quem cuida da recorrência: uma vez só, com o resultado (autorizada ou recusada)
        if pend.get("aviso") and not pend.get("avisado"):
            falhas = avisar(db, n, pend.get("aviso"))
            pend["avisado"] = True
            n = db.get(NotaEmitida, n.id)
            n.email_pendente = pend
            if falhas and rec is not None and rec.ultima_nota_id == n.id:
                rec.ultimo_erro = "A nota foi emitida, mas " + "; ".join(falhas) + "." if n.situacao == "autorizada" \
                    else rec.ultimo_erro
            db.commit()
        # Nota ao tomador pelo WhatsApp: uma tentativa (o erro fica no histórico de envios e na recorrência)
        if n.situacao == "autorizada" and pend.get("whatsapp") and not pend.get("whatsapp_feito"):
            pend["whatsapp_feito"] = True
            try:
                enviar_whatsapp(db, pacote_emitida(db, n), pend["whatsapp"], pend.get("mensagem"), n.usuario_id,
                                recorrente_id=n.recorrente_id, automatico=True)
            except ErroEnvio as ex:
                if rec is not None and rec.ultima_nota_id == n.id:
                    rec.ultimo_erro = f"A nota foi emitida, mas não foi enviada pelo WhatsApp: {ex}"
            except Exception:  # noqa: BLE001
                log.exception("Falha inesperada no envio da nota %s pelo WhatsApp", n.id)
            n = db.get(NotaEmitida, n.id)
            n.email_pendente = pend
            db.commit()
        if n.situacao != "autorizada" or not pend.get("email", True):
            n.email_pendente = null()  # rejeitada, cancelada ou sem e-mail ao tomador; NULL do SQL, não o JSON null
            db.commit()
            continue
        erro = None
        try:
            para = destinatarios(pend.get("para"))
            enviar(db, pacote_emitida(db, n), para, pend.get("mensagem"), n.usuario_id,
                   recorrente_id=n.recorrente_id, automatico=True, assunto=pend.get("assunto") or None)
            enviados += 1
        except ErroEnvio as ex:
            erro = str(ex)
        except Exception:  # noqa: BLE001
            log.exception("Falha inesperada no envio automático da nota %s", n.id)
            erro = "Falha inesperada no envio."
        n = db.get(NotaEmitida, n.id)
        if erro is None:
            n.email_pendente = null()
        else:
            pend["tentativas"] = int(pend.get("tentativas") or 0) + 1
            # endereço errado não melhora tentando de novo; falha do servidor de e-mail tenta até 3 vezes
            definitivo = (pend["tentativas"] >= TENTATIVAS_AUTOMATICAS
                          or any(x in erro for x in ("destino", "destinatário", "inválido")))
            n.email_pendente = null() if definitivo else pend
            if definitivo and rec is not None and rec.ultima_nota_id == n.id:
                rec.ultimo_erro = f"A nota foi emitida, mas o e-mail não foi enviado: {erro}"
        db.commit()
    return enviados
