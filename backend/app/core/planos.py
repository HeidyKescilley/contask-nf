"""Planos à venda (site: /#preco, /emissor/#preco e a página da reforma) e o que cada um libera.

O plano limita quantos CNPJs a conta cadastra e libera (ou não) o assistente de IA e a conexão MCP.
Não há limite de XMLs. `cnds`: certidões de fornecedor (CND) por mês; cada uma tem custo (app/reforma/cnd.py).
Os planos do produto "reforma" são das contas que só usam as ferramentas da reforma tributária (sem empresas). Escritório sem plano escolhido (contas antigas) segue como antes: sem limite de
CNPJs e o assistente conforme a liberação da administração. No teste grátis vale o que o teste permite.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Empresa, Escritorio


@dataclass(frozen=True)
class Plano:
    codigo: str
    nome: str
    tipo: str  # contador | empresa (o tipo de conta que pode ter o plano)
    max_cnpjs: int
    ia: bool
    preco: Decimal
    cnds: int = 0
    produto: str = "completo"  # completo | reforma (Escritorio.produto)


PLANOS: dict[str, Plano] = {p.codigo: p for p in [
    Plano("empresa_individual", "Empresa Individual", "empresa", 1, False, Decimal("29.90"), 20),
    Plano("empresa_plus", "Empresa Plus", "empresa", 3, False, Decimal("49.90"), 40),
    Plano("empresa_pro", "Empresa Pro", "empresa", 5, True, Decimal("64.90"), 60),
    Plano("contador_basic", "Contador Basic", "contador", 20, False, Decimal("59.90"), 50),
    Plano("contador_plus", "Contador Plus", "contador", 50, True, Decimal("79.90"), 80),
    Plano("contador_pro", "Contador Pro", "contador", 150, True, Decimal("99.90"), 120),
    Plano("reforma_50", "Reforma 50", "contador", 0, True, Decimal("49.90"), 50, "reforma"),
    Plano("reforma_100", "Reforma 100", "contador", 0, True, Decimal("79.90"), 100, "reforma"),
    Plano("reforma_200", "Reforma 200", "contador", 0, True, Decimal("129.90"), 200, "reforma"),
]}

CNDS_TESTE = 5  # no teste grátis inteiro
CNDS_SEM_PLANO = 10  # contas antigas, sem plano escolhido
CNDS_USO_LIVRE = 100_000  # uso livre: na prática sem limite (cada certidão ainda tem custo na FiscalAPI)

MSG_IA = "O assistente de IA e a conexão MCP fazem parte dos planos Empresa Pro, Contador Plus e Contador Pro."


def do_escritorio(esc: Escritorio | None) -> Plano | None:
    return PLANOS.get(esc.plano) if esc is not None and esc.plano else None


def serve(p: Plano, esc: Escritorio) -> bool:
    """O plano pode ser contratado por esta conta. Na conta só da reforma não há contador nem empresa."""
    return p.produto == esc.produto and (esc.produto == "reforma" or p.tipo == esc.tipo)


def limite_cnds(esc: Escritorio | None) -> int:
    """Certidões (CND) por mês; no teste grátis, para o teste inteiro."""
    if esc is None:
        return 0
    if esc.uso_livre:
        return CNDS_USO_LIVRE
    if esc.situacao == "teste":
        return CNDS_TESTE
    p = do_escritorio(esc)
    if p is not None:
        return p.cnds
    return 0 if esc.produto == "reforma" else CNDS_SEM_PLANO


def cnpjs_em_uso(db: Session, escritorio_id: int) -> int:
    """CNPJs que contam no plano: as empresas ativas da conta, a contabilidade (ou a empresa principal) inclusive."""
    return int(db.scalar(select(func.count()).select_from(Empresa).where(
        Empresa.escritorio_id == escritorio_id, Empresa.ativa.is_(True))) or 0)


def _limite_vale(esc: Escritorio | None) -> Plano | None:
    """O plano cujo limite vale agora: no teste grátis valem as regras do teste, não as do plano."""
    p = do_escritorio(esc)
    return None if p is None or esc.situacao == "teste" else p


def exigir_vaga_cnpj(db: Session, escritorio_id: int, novas: int = 1) -> None:
    """403 quando o cadastro (ou a reativação) passaria do número de CNPJs do plano."""
    esc = db.get(Escritorio, escritorio_id)
    if esc is not None and esc.uso_livre:
        return
    p = _limite_vale(esc)
    if p is None:
        return
    atuais = cnpjs_em_uso(db, escritorio_id)
    if atuais + novas > p.max_cnpjs:
        raise HTTPException(403, f"O plano {p.nome} vai até {p.max_cnpjs} CNPJ{'s' if p.max_cnpjs > 1 else ''} "
                                 f"e a conta já tem {atuais}. Para cadastrar mais, mude de plano ou desative "
                                 "uma empresa que não usa mais.")


def varios_cnpjs(esc: Escritorio | None) -> bool:
    """Conta de empresa com plano de mais de um CNPJ (Empresa Plus e Empresa Pro), ou em uso livre."""
    if esc is not None and esc.uso_livre:
        return True
    p = do_escritorio(esc)
    return p is not None and p.max_cnpjs > 1


def motivo_sem_ia(esc: Escritorio | None) -> str | None:
    """O plano não inclui o assistente de IA nem o MCP (no teste grátis decide a liberação do teste)."""
    if esc is not None and esc.uso_livre:
        return None
    p = _limite_vale(esc)
    return MSG_IA if p is not None and not p.ia else None


def resumo(db: Session, escritorio_id: int) -> dict | None:
    esc = db.get(Escritorio, escritorio_id)
    p = do_escritorio(esc)
    if p is None:
        return None
    return {"codigo": p.codigo, "nome": p.nome, "max_cnpjs": p.max_cnpjs, "ia": p.ia, "cnds": p.cnds,
            "cnpjs": cnpjs_em_uso(db, escritorio_id), "vale_agora": esc.situacao != "teste"}


def catalogo() -> list[dict]:
    return [{"codigo": p.codigo, "nome": p.nome, "tipo": p.tipo, "max_cnpjs": p.max_cnpjs, "ia": p.ia,
             "preco": float(p.preco), "cnds": p.cnds, "produto": p.produto} for p in PLANOS.values()]
