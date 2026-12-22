"""Check-up de fornecedores em lote (Reforma tributária).

- A fila fica no banco (checkup_fila): se o servidor reiniciar, continua de onde parou. Ela guarda só o lote atual (ou o
  último, até a pessoa fechar o aviso), com uma linha por CNPJ.
- Antes de entrar na fila, o lote é comparado com as certidões que sobram no plano: nunca começa o que não cabe. A vaga
  de cada certidão continua sendo reservada na hora da consulta (cnd.reservar).
- Filiais da mesma empresa usam uma certidão só: ela sai no CNPJ da matriz e vale para todas.
- A FiscalAPI aceita 20 consultas por minuto, e cada certidão usa até 2: uma começa no mínimo 6 segundos depois da outra.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core import brasilapi
from app.core import escritorios as regras
from app.models import CheckupFila, CndConsulta, FornecedorCheckup
from app.reforma import cnd, fornecedor

log = logging.getLogger(__name__)

MAXIMO = 300  # CNPJs na fila de uma conta
TRABALHADORES = 3
PAUSA_CERTIDAO_S = 6.0
ATIVAS = ("fila", "fazendo")


class LoteNaoCabe(Exception):
    """O lote pede mais certidões do que o plano ainda tem, ou passa do tamanho máximo."""


def certidoes_do_lote(db: Session, escritorio_id: int, cnpjs: list[str]) -> dict[str, bool]:
    """Por CNPJ, se o check-up vai pedir uma certidão nova. Filiais aparecem cada uma; a conta é por raiz (gasto)."""
    feitos = {c.cnpj: c for c in db.scalars(select(FornecedorCheckup).where(FornecedorCheckup.escritorio_id == escritorio_id))}
    andamento = {doc for doc, q in cnd.ultimas(db, escritorio_id).items() if cnd.em_andamento(q)}
    raizes = fornecedor.raizes_com_certidao(db, escritorio_id)
    return {doc: doc not in andamento and doc[:8] not in raizes
            and (doc not in feitos or fornecedor.precisa_certidao(feitos[doc])) for doc in cnpjs}


def gasto(gastam: dict[str, bool]) -> int:
    return len({doc[:8] for doc, sim in gastam.items() if sim})


def _ativos(db: Session, escritorio_id: int) -> list[str]:
    return list(db.scalars(select(CheckupFila.cnpj).where(CheckupFila.escritorio_id == escritorio_id,
                                                          CheckupFila.situacao.in_(ATIVAS))))


def enfileirar(db: Session, escritorio_id: int, usuario_id: int | None, cnpjs: list[str], empresa: str | None = None) -> int:
    from app.core.demonstracao import exigir_conta_real
    exigir_conta_real(db, escritorio_id, "o check-up em lote (certidões)")
    ativos = set(_ativos(db, escritorio_id))
    novos = [c for c in dict.fromkeys(cnpjs) if c not in ativos]
    if len(novos) + len(ativos) > MAXIMO:
        raise LoteNaoCabe(f"O lote vai até {MAXIMO} fornecedores por vez. Selecione menos.")
    if cnd.ligada():
        precisa = gasto(certidoes_do_lote(db, escritorio_id, [*novos, *ativos]))
        restam = cnd.consumo(db, escritorio_id)["restantes"]
        if precisa > restam:
            raise LoteNaoCabe(f"O lote precisa de {precisa} certidões e {'resta' if restam == 1 else 'restam'} {restam}. "
                              "Selecione menos fornecedores ou mude de plano.")
    nomes = {f["cnpj"]: f["nome"] for f in fornecedor.fornecedores_das_notas(db, escritorio_id, None)}
    # Sem nada em andamento, começa um lote novo: o resumo do anterior sai
    antigos = delete(CheckupFila).where(CheckupFila.escritorio_id == escritorio_id)
    db.execute(antigos.where(CheckupFila.cnpj.in_(novos)) if ativos else antigos)
    db.add_all(CheckupFila(escritorio_id=escritorio_id, cnpj=c, nome=(nomes.get(c) or "")[:200] or None, situacao="fila", empresa=empresa,
                           usuario_id=usuario_id) for c in novos)
    db.commit()
    acordar()
    return len(novos)


def resumo(db: Session, escritorio_id: int) -> dict | None:
    itens = list(db.scalars(select(CheckupFila).where(CheckupFila.escritorio_id == escritorio_id).order_by(CheckupFila.id)))
    if not itens:
        return None
    n = {s: sum(i.situacao == s for i in itens) for s in ("fila", "fazendo", "ok", "falhou")}
    return {"total": len(itens), "prontos": n["ok"], "falhas": n["falhou"], "andamento": n["fila"] + n["fazendo"], "na_fila": n["fila"],
            "erros": [{"cnpj": i.cnpj, "nome": i.nome, "erro": i.erro} for i in itens if i.situacao == "falhou"],
            "feitos": [i.cnpj for i in itens if i.situacao == "ok"]}


def situacoes(db: Session, escritorio_id: int) -> dict[str, str]:
    return {doc: s for doc, s in db.execute(select(CheckupFila.cnpj, CheckupFila.situacao).where(
        CheckupFila.escritorio_id == escritorio_id, CheckupFila.situacao.in_(ATIVAS)))}


def parar(db: Session, escritorio_id: int) -> None:
    """Tira da fila o que ainda não começou. Sem nada em andamento, fecha o resumo do lote."""
    db.execute(delete(CheckupFila).where(CheckupFila.escritorio_id == escritorio_id, CheckupFila.situacao == "fila")
               if _ativos(db, escritorio_id) else delete(CheckupFila).where(CheckupFila.escritorio_id == escritorio_id))
    db.commit()


# ---------------------------------------------------------------------------
# Trabalho
# ---------------------------------------------------------------------------

_pegar = threading.Lock()
_acorda = threading.Condition()


def acordar() -> None:
    with _acorda:
        _acorda.notify_all()


def proximo(db: Session) -> int | None:
    """Escolhe um item e marca como "fazendo". Reveza entre as contas e não faz duas filiais juntas (seriam duas
    certidões para a mesma empresa). Conta bloqueada espera na fila."""
    with _pegar:
        fila = db.execute(select(CheckupFila.id, CheckupFila.escritorio_id, CheckupFila.cnpj)
                          .where(CheckupFila.situacao == "fila").order_by(CheckupFila.id)).all()
        if not fila:
            db.commit()
            return None
        fazendo = db.execute(select(CheckupFila.escritorio_id, CheckupFila.cnpj).where(CheckupFila.situacao == "fazendo")).all()
        ocupadas = {(e, doc[:8]) for e, doc in fazendo}
        carga: dict[int, int] = {}
        for e, _doc in fazendo:
            carga[e] = carga.get(e, 0) + 1
        fora = regras.ids_bloqueados(db)
        livres = [(carga.get(e, 0), i) for i, e, doc in fila if e not in fora and (e, doc[:8]) not in ocupadas]
        if not livres:
            db.commit()
            return None
        item = min(livres)[1]
        db.execute(update(CheckupFila).where(CheckupFila.id == item).values(situacao="fazendo"))
        db.commit()
        return item


def processar(db: Session, item_id: int, antes_da_certidao: Callable[[], None] = lambda: None) -> None:
    """Um fornecedor do lote: dados públicos e, se preciso, a certidão. Nenhuma transação aberta durante as consultas."""
    i = db.get(CheckupFila, item_id)
    if i is None:
        return
    esc_id, doc, usuario_id, empresa = i.escritorio_id, i.cnpj, i.usuario_id, i.empresa
    db.commit()
    erro = None
    try:
        c = fornecedor.checar(db, esc_id, doc, usuario_id, empresa=empresa)
        if fornecedor.precisa_certidao(c) and not cnd.em_andamento(cnd.ultima(db, esc_id, doc)):
            if not cnd.ligada():
                erro = "A consulta automática de certidão ainda não está ligada: o check-up fica sem nota."
            elif not fornecedor.aproveitar_certidao(db, c):
                db.commit()
                antes_da_certidao()
                q_id = cnd.reservar(db, esc_id, doc, "lote").id
                fornecedor.concluir_certidao(db, q_id)
                q = db.get(CndConsulta, q_id)
                if q is not None and q.situacao != "ok":
                    erro = q.erro or "A certidão não saiu agora. Tente de novo."
    except brasilapi.BrasilApiErro as e:
        erro = ("CNPJ não encontrado nos dados públicos." if e.nao_encontrado else
                "A consulta de CNPJ não respondeu. Tente de novo em instantes.")
    except cnd.LimiteCnd as e:
        erro = str(e)
    except Exception:  # noqa: BLE001 - um fornecedor com problema não para o lote
        log.exception("Check-up em lote falhou")
        erro = "O check-up falhou agora. Tente de novo em alguns minutos."
    db.rollback()
    db.execute(update(CheckupFila).where(CheckupFila.id == item_id)
               .values(situacao="falhou" if erro else "ok", erro=(erro or "")[:300] or None))
    db.commit()


def retomar(db: Session) -> None:
    """Na subida do servidor: o que estava no meio volta para a fila, e a certidão interrompida deixa de ocupar vaga."""
    db.execute(update(CheckupFila).where(CheckupFila.situacao == "fazendo").values(situacao="fila"))
    db.execute(update(CndConsulta).where(CndConsulta.situacao == "consultando")
               .values(situacao="falhou", erro="A consulta da certidão foi interrompida. Tente de novo."))
    db.commit()


class Trabalhadores:
    """Threads que fazem os check-ups da fila."""

    def __init__(self, fabrica_sessao: Callable[[], Session], quantos: int = TRABALHADORES, pausa_s: float = PAUSA_CERTIDAO_S):
        self._sf, self._quantos, self._pausa = fabrica_sessao, quantos, pausa_s
        self._parar = threading.Event()
        self._vez, self._ultima = threading.Lock(), 0.0
        self._threads: list[threading.Thread] = []

    def iniciar(self) -> None:
        with self._sf() as db:
            retomar(db)
        for n in range(self._quantos):
            t = threading.Thread(target=self._laco, name=f"checkup-{n}", daemon=True)
            t.start()
            self._threads.append(t)

    def parar(self) -> None:
        self._parar.set()
        acordar()
        for t in self._threads:
            t.join(timeout=2)

    def _espera(self) -> None:
        with self._vez:
            falta = self._ultima + self._pausa - time.monotonic()
            if self._ultima and falta > 0:
                self._parar.wait(falta)
            self._ultima = time.monotonic()

    def _laco(self) -> None:
        while not self._parar.is_set():
            try:
                with self._sf() as db:
                    item = proximo(db)
                    if item is not None:
                        processar(db, item, self._espera)
                        continue
            except Exception:  # noqa: BLE001 - a fila nunca para por causa de um erro
                log.exception("Falha na fila de check-ups")
            with _acorda:
                if not self._parar.is_set():
                    _acorda.wait(timeout=15)
