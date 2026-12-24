"""Notas fiscais pelo WhatsApp: a Luiza usa as ferramentas do Assistente de Emissão para o cliente verificado.

As regras são as mesmas do chat do sistema, porque é o mesmo código (app/assistente):
- só para o usuário que confirmou o número com o código enviado ao e-mail de acesso (`AtContato.usuario_id`);
  número que só bate com o cadastro do lead não basta;
- só com o assistente liberado para a conta (plano e chave, `motivo_chat`) e o usuário ativo;
- só as empresas que esse usuário pode emitir (o assistente confere a conta e o certificado ou a procuração);
- o resumo da nota, do cancelamento ou da configuração é escrito pelo servidor e enviado antes da resposta da Luiza;
  a nota só sai com o "sim" curto da pessoa numa mensagem nova, depois do resumo (`confirmacao.eh_confirmacao`);
- a nota autorizada volta em PDF na conversa.
A conversa fica registrada numa IaConversa do usuário (canal "whatsapp"), com a auditoria do assistente.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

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


def pdfs(db: Session, n: Notas) -> list[tuple[str, bytes, str]]:
    """(nome, PDF, legenda) das notas autorizadas nesta resposta."""
    from app.emissor.envio_email import ErroEnvio, pacote_emitida
    saida = []
    for a in n.ctx.anexos:
        nota = db.get(NotaEmitida, a.get("nota_id"))
        if nota is None or nota.escritorio_id != n.usuario.escritorio_id:
            continue
        try:
            p = pacote_emitida(db, nota)
        except ErroEnvio as e:
            log.warning("DANFSe da nota %s não saiu pelo WhatsApp: %s", nota.id, e)
            continue
        numero = p.numero or nota.id
        saida.append((f"NFSe_{numero}.pdf", p.pdf, f"NFS-e nº {numero} autorizada."))
    return saida


def _fora(linha: str) -> bool:
    """Linhas do assistente que só limitam o assunto da conversa (a Luiza também atende vendas e suporte)."""
    return linha.startswith(("Você é o Assistente de Emissão", "e cancelar NFS-e das empresas da conta dele")) or \
        "Atenda apenas" in linha or "qualquer outro assunto" in linha


def instrucao_notas() -> str:
    """As instruções inteiras do Assistente de Emissão, valendo para tudo que for nota fiscal no WhatsApp.

    Só sai o que limita o assunto (o primeiro parágrafo e as duas regras de escopo): todas as regras de emissão,
    dados, arquivos, configuração, orientação tributária e estilo seguem iguais às do chat do sistema."""
    linhas = instrucao.SISTEMA.split("\n")  # cada regra já é uma linha (o código usa "\\" para quebrar)
    texto = "\n".join(x for x in linhas if not _fora(x)).strip()
    return f"# Instruções do Assistente de Emissão (versão {instrucao.VERSAO})\n{texto}"

