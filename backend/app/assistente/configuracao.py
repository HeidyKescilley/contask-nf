"""Configuração do assistente (administração) e regras de acesso de cada usuário."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core import cripto
from app.models import Escritorio, IaConfig, IaProvedor, IaUsuario, Usuario

LIMITES_PADRAO = {
    "mensagens_minuto": 10,          # por usuário
    "mensagens_dia": 200,            # por usuário
    "tokens_mes_escritorio": 3_000_000,
    "caracteres_mensagem": 2000,
    "ferramentas_mensagem": 8,       # chamadas de ferramenta por mensagem (evita loop)
}

ESFORCOS = ("low", "medium", "high")


def obter(db: Session) -> IaConfig:
    c = db.get(IaConfig, 1)
    if c is None:
        c = IaConfig(id=1, ligado=False, liberar_todos=False, liberar_teste=False, escritorios=[],
                     limites=dict(LIMITES_PADRAO), precos={})
        db.add(c)
        db.flush()
    return c


def limites(c: IaConfig) -> dict:
    return {**LIMITES_PADRAO, **(c.limites or {})}


def chave(db: Session, provedor: str | None) -> str | None:
    """Chave decifrada (só em memória, para a chamada ao provedor). Nunca vai para log nem resposta."""
    if not provedor:
        return None
    p = db.get(IaProvedor, provedor)
    if p is None or not p.chave_cifrada:
        return None
    return cripto.decifrar_texto(p.chave_cifrada)


def escritorio_liberado(db: Session, c: IaConfig, escritorio_id: int) -> str | None:
    """Motivo do bloqueio do escritório (chat e MCP), ou None."""
    from app.core.escritorios import em_teste, motivo_bloqueio
    esc = db.get(Escritorio, escritorio_id)
    motivo = motivo_bloqueio(esc)
    if motivo:
        return motivo
    from app.core.planos import motivo_sem_ia
    sem_ia = motivo_sem_ia(esc)
    if sem_ia:
        return sem_ia
    if esc is not None and esc.uso_livre:  # uso livre: assistente e MCP sempre liberados
        return None
    if not (c.liberar_todos or escritorio_id in (c.escritorios or [])):
        return "O assistente ainda não foi liberado para a sua conta."
    if em_teste(db, escritorio_id) and not c.liberar_teste:
        return "O assistente não faz parte do teste grátis."
    return None


def ligado_para_usuario(db: Session, usuario_id: int) -> bool:
    p = db.get(IaUsuario, usuario_id)
    return True if p is None else bool(p.ligado)


def motivo_chat(db: Session, u: Usuario) -> str | None:
    """Por que o chat não está disponível para o usuário (None = disponível)."""
    c = obter(db)
    if not c.ligado or not c.provedor or not c.modelo or not chave(db, c.provedor):
        return "O assistente está desligado no momento."
    if u.escritorio_id is None:
        return "Usuário sem escritório."
    m = escritorio_liberado(db, c, u.escritorio_id)
    if m:
        return m
    if not ligado_para_usuario(db, u.id):
        return "Você desligou o assistente no seu perfil."
    return None


def motivo_mcp(db: Session, u: Usuario) -> str | None:
    """O MCP usa a LLM do próprio cliente: depende só da liberação do escritório."""
    if u.escritorio_id is None or not u.ativo:
        return "Usuário sem acesso."
    return escritorio_liberado(db, obter(db), u.escritorio_id)
