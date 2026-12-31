"""Notas fiscais pelo WhatsApp: a Luiza usa as ferramentas do Assistente de Emissão para o cliente verificado.

As regras são as mesmas do chat do sistema, porque é o mesmo código (app/assistente):
- só para o usuário que confirmou o número com o código enviado ao e-mail de acesso (`AtContato.usuario_id`);
  número que só bate com o cadastro do lead não basta;
- só com o assistente liberado para a conta (plano e chave, `motivo_chat`) e o usuário ativo;
- só as empresas que esse usuário pode emitir (o assistente confere a conta e o certificado ou a procuração);
- o resumo da nota, do cancelamento ou da configuração é escrito pelo servidor e enviado antes da resposta da Luiza;
  a nota só sai com o "sim" curto da pessoa numa mensagem nova, depois do resumo (`confirmacao.eh_confirmacao`);
- a nota autorizada volta em PDF na conversa, e a cancelada também (com a marca CANCELADA); a nota só consultada (base para outra) vai uma vez, com a legenda
  "Só para conferir", e não se repete na mesma conversa por 2 horas.
A conversa fica registrada numa IaConversa do usuário (canal "whatsapp"), com a auditoria do assistente.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistente import ferramentas as assist
from app.assistente import instrucao
from app.models import AtContato, AtMensagem, IaConversa, IaMensagem, NotaEmitida, Usuario, agora

log = logging.getLogger("contask.atendimento")

CANAL = "whatsapp"


@dataclass
class Notas:
    usuario: Usuario
    ctx: assist.Contexto
    nomes: set[str] = field(default_factory=set)

    @property
    def ctx_dia(self) -> str:
        from app.assistente.conversa import _contexto_do_dia
        return _contexto_do_dia()


def usuario(db: Session, c: AtContato) -> Usuario | None:
    """Usuário que confirmou este número pelo código do e-mail, ainda ativo e na mesma conta."""
    if not c.usuario_id or not c.id:
        return None
    u = db.get(Usuario, c.usuario_id)
    if u is None or not u.ativo or not u.escritorio_id or u.escritorio_id != c.escritorio_id:
        return None
    return u


def motivo(db: Session, c: AtContato) -> str | None:
    """Por que a emissão pelo WhatsApp não está disponível para este contato (None = disponível)."""
    from app.assistente import configuracao as cfg_assist
    if not c.escritorio_id:
        return "o número não está ligado a uma conta"
    u = usuario(db, c)
    if u is None:
        return "falta conectar o número (Configurações > WhatsApp no sistema, ou o código no e-mail pelo verificar_cliente)"
    return cfg_assist.motivo_chat(db, u)


def _conversa(db: Session, c: AtContato, u: Usuario) -> IaConversa:
    conv = db.get(IaConversa, c.ia_conversa_id) if c.ia_conversa_id else None
    if conv is None or conv.usuario_id != u.id:
        conv = IaConversa(escritorio_id=u.escritorio_id, usuario_id=u.id, canal=CANAL, titulo="WhatsApp")
        db.add(conv)
        db.flush()
        c.ia_conversa_id = conv.id
    return conv


def abrir(db: Session, c: AtContato) -> Notas | None:
    """Prepara o contexto do assistente para esta resposta e copia para ele as mensagens novas da pessoa
    (a confirmação do resumo é conferida na última delas)."""
    if motivo(db, c):
        return None
    u = usuario(db, c)
    conv = _conversa(db, c, u)
    desde = int((c.pendente or {}).get("notas_desde") or 0)  # mensagens antes da verificação não entram
    novas = list(db.scalars(select(AtMensagem).where(AtMensagem.contato_id == c.id, AtMensagem.direcao == "entrada",
                                                     AtMensagem.id > desde).order_by(AtMensagem.id)))
    for m in novas[-10:]:
        db.add(IaMensagem(conversa_id=conv.id, papel="usuario", texto=m.texto[:4000]))
    if novas:
        c.pendente = {**(c.pendente or {}), "notas_desde": novas[-1].id}
    conv.atualizado_em = agora()
    db.commit()
    ctx = assist.Contexto(db=db, escritorio_id=u.escritorio_id, usuario_id=u.id, canal="chat", conversa_id=conv.id)
    return Notas(usuario=u, ctx=ctx, nomes={d["name"] for d in assist.definicoes("chat")})


def definicoes() -> list[dict]:
    return assist.definicoes("chat")


def executar(n: Notas, nome: str, args: dict) -> dict:
    return assist.executar(n.ctx, nome, args)


def registrar_resposta(db: Session, n: Notas, texto: str) -> None:
    """A resposta da Luiza também entra na conversa do assistente (histórico do usuário)."""
    if texto:
        db.add(IaMensagem(conversa_id=n.ctx.conversa_id, papel="assistente", texto=texto[:8000]))
        db.commit()


def resumos(n: Notas) -> list[str]:
    """Resumos escritos pelo servidor nesta resposta (vão antes do texto da Luiza)."""
    return [m.texto for m in n.ctx.resumos]


CONFERIR_REPETE_H = 2  # a mesma nota de consulta não volta para a conversa antes disso


def pdfs(db: Session, n: Notas, c: AtContato | None = None) -> list[tuple[str, bytes, str]]:
    """(nome, PDF, legenda) das notas desta resposta.

    Nota emitida agora sai sempre, como "autorizada"; nota cancelada agora sai com a marca CANCELADA. Nota só consultada (por exemplo, a que serve de base para uma
    nova) sai uma vez, com a legenda deixando claro que é só para conferir, e não volta na mesma conversa nas
    próximas horas, mesmo que a Luiza consulte de novo."""
    from app.emissor.envio_email import ErroEnvio, pacote_emitida
    por_nota: dict[int, bool] = {}  # nota_id -> só consulta
    for a in n.ctx.anexos:
        nid = a.get("nota_id")
        if isinstance(nid, int):
            por_nota[nid] = por_nota.get(nid, True) and bool(a.get("so_link"))
    saida = []
    for nid, so_consulta in por_nota.items():
        nota = db.get(NotaEmitida, nid)
        if nota is None or nota.escritorio_id != n.usuario.escritorio_id:
            continue
        nome = f"NFSe_{nota.numero_nfse or nota.id}.pdf"
        if so_consulta and c is not None and c.id and _ja_mandou(db, c, nome):
            continue
        try:
            p = pacote_emitida(db, nota)
        except ErroEnvio as e:
            log.warning("DANFSe da nota %s não saiu pelo WhatsApp: %s", nota.id, e)
            continue
        numero = p.numero or nota.numero_nfse or nota.id
        nome = f"NFSe_{numero}.pdf"
        if p.cancelada and not so_consulta:
            legenda = f"NFS-e nº {numero} cancelada."
        elif so_consulta:
            legenda = f"Só para conferir: esta é a NFS-e nº {numero}, já emitida antes. Não é uma nota nova."
        else:
            legenda = f"NFS-e nº {numero} autorizada."
        saida.append((nome, p.pdf, legenda))
    saida += _danfes(db, n)
    return saida


def _danfes(db: Session, n: Notas) -> list[tuple[str, bytes, str]]:
    """DANFE das NF-e emitidas (ou canceladas) nesta resposta."""
    from app.models import NotaMercadoria
    from app.nfe import motor as motor_nfe
    saida, vistos = [], set()
    for a in n.ctx.anexos:
        nid = a.get("nfe_id")
        if not isinstance(nid, int) or nid in vistos:
            continue
        vistos.add(nid)
        nota = db.get(NotaMercadoria, nid)
        if nota is None or nota.escritorio_id != n.usuario.escritorio_id:
            continue
        try:
            nome, pdf = motor_nfe.danfe_pdf(nota)
        except motor_nfe.ErroEmissao as e:
            log.warning("DANFE da NF-e %s não saiu pelo WhatsApp: %s", nota.id, e)
            continue
        legenda = f"NF-e nº {nota.numero} cancelada." if nota.situacao == "cancelada" else f"NF-e nº {nota.numero} autorizada."
        saida.append((nome, pdf, legenda))
    return saida


def _ja_mandou(db: Session, c: AtContato, nome: str) -> bool:
    desde = agora() - timedelta(hours=CONFERIR_REPETE_H)
    return bool(db.scalar(select(AtMensagem.id).where(
        AtMensagem.contato_id == c.id, AtMensagem.origem == "nota", AtMensagem.criado_em >= desde,
        AtMensagem.texto.like(f"[Arquivo: {nome}]%"))))


def _fora(linha: str) -> bool:
    """Linhas do assistente que só limitam o assunto da conversa (a Luiza também atende vendas e suporte)."""
    return linha.startswith(("Você é o Assistente de Emissão", "e cancelar NFS-e e NF-e")) or \
        "Atenda apenas" in linha or "qualquer outro assunto" in linha


def instrucao_notas() -> str:
    """As instruções inteiras do Assistente de Emissão, valendo para tudo que for nota fiscal no WhatsApp.

    Só sai o que limita o assunto (o primeiro parágrafo e as duas regras de escopo): todas as regras de emissão,
    dados, arquivos, configuração, orientação tributária e estilo seguem iguais às do chat do sistema."""
    linhas = instrucao.SISTEMA.split("\n")  # cada regra já é uma linha (o código usa "\\" para quebrar)
    texto = "\n".join(x for x in linhas if not _fora(x)).strip()
    return f"# Instruções do Assistente de Emissão (versão {instrucao.VERSAO})\n{texto}"

