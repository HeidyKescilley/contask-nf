"""Certidão de débitos federais (CND, Receita e PGFN) pela FiscalAPI, com o consumo de cada conta.

- Cada certidão devolvida custa dinheiro (R$ 0,10 no plano de entrada da FiscalAPI). Consulta que falha, que ainda
  está sendo emitida ou com resposta "erro" não é cobrada de nós nem descontada do cliente.
- O limite do mês vem do plano (core/planos.Plano.cnds). A vaga é reservada no banco ANTES da chamada, para duas
  consultas ao mesmo tempo não passarem do limite. Apagar o check-up não devolve a vaga.
- Primeiro lê a certidão que já existe, depois pede uma nova (até 2 consultas na FiscalAPI, 1 no plano do cliente):
  a antiga continua "válida" por 180 dias mesmo que a empresa tenha ficado devendo depois. A ordem importa: se a nova
  é recusada, a FiscalAPI guarda a recusa e esconde a válida.
- A certidão sai no CNPJ da matriz e vale para as filiais.
- A chave fica em segredos/fiscalapi.env no servidor (CONTASK_FISCALAPI_CHAVE), nunca em log ou resposta.
"""
from __future__ import annotations

import base64
import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import httpx
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core import escritorios as regras
from app.core import planos
from app.core.config import config
from app.fiscal.documentos import matriz
from app.models import CndConsulta, Escritorio

log = logging.getLogger(__name__)

URL = "https://api.fiscalapi.com.br/api/consultar-cnd-federal"
ESPERA_MAXIMA_S = 180  # a emissão na Receita leva até uns 60 segundos
ESPERA_RENOVAR_S = 120
PENDENTE_VALE_MIN = 10  # consulta interrompida (o servidor reiniciou) deixa de contar depois disto
TETO_TESTES_MES = 200  # soma das contas em teste grátis: segura o custo se alguém criar contas em série
STATUS = {"negativa": "negativa", "positiva_com_efeitos_de_negativa": "positiva_efeito_negativa",
          "positiva": "positiva", "nao_contribuinte": "nao_contribuinte"}


# A certidão anterior ainda vale, mas o site da Receita não emitiu uma nova hoje (não tira pontos)
RENOVACAO_RECUSADA = {"negativa": "negativa_nao_renovada", "positiva_efeito_negativa": "efeito_negativa_nao_renovada"}


class ErroCnd(Exception):
    """A certidão não veio (nada é descontado). `nossa`: problema da nossa conta na FiscalAPI (chave ou saldo)."""

    def __init__(self, mensagem: str, nossa: bool = False):
        super().__init__(mensagem)
        self.nossa = nossa


class LimiteCnd(Exception):
    """O limite de certidões do plano (ou do teste) acabou."""


@dataclass
class Certidao:
    resultado: str
    emissao: date | None = None
    validade: date | None = None
    protocolo: str | None = None
    pdf: bytes | None = None


def configurado() -> bool:
    c = config().fiscalapi_chave
    return c is not None and bool(c.get_secret_value().strip())


def _data(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _consultar(cnpj: str, cliente: httpx.Client | None = None) -> Certidao:
    if not configurado():
        raise ErroCnd("A consulta automática de certidão ainda não está ligada.", nossa=True)
    cnpj = matriz(cnpj)
    if not cnpj.isdigit():
        raise ErroCnd("A consulta de certidão ainda não aceita CNPJ com letras.")
    with (cliente or httpx.Client(timeout=90)) as c:
        atual, existente = _pedir(c, cnpj, nova=False, espera_s=ESPERA_MAXIMA_S)
        # Emitida agora (ou ontem): nada a renovar
        if not existente or atual.emissao is None or (regras.hoje() - atual.emissao).days <= 1:
            return atual
        try:
            nova, _ = _pedir(c, cnpj, nova=True, espera_s=ESPERA_RENOVAR_S)
        except ErroCnd as e:
            log.info("CND existente mantida: a nova não saiu (%s)", e)
            return atual
    if nova.resultado == "nao_liberada" and atual.resultado in RENOVACAO_RECUSADA:
        atual.resultado = RENOVACAO_RECUSADA[atual.resultado]
        return atual
    return nova


def _pedir(c: httpx.Client, cnpj: str, *, nova: bool, espera_s: float) -> tuple[Certidao, bool]:
    """Uma consulta na FiscalAPI: (certidão, se ela já existia antes)."""
    limite = time.monotonic() + espera_s
    while True:
        try:
            r = c.get(URL, params={"cnpj": cnpj, "emitir_nova": "true" if nova else "false"},
                      headers={"X-API-Key": config().fiscalapi_chave.get_secret_value().strip()})
        except httpx.HTTPError:
            raise ErroCnd("A consulta da certidão não respondeu. Tente de novo em alguns minutos.") from None
        if r.status_code in (401, 402, 403):
            raise ErroCnd("A consulta de certidão está indisponível agora. O suporte já foi avisado.", nossa=True)
        if r.status_code == 429:
            espera = 20.0
        elif r.status_code != 200:
            raise ErroCnd("A consulta da certidão falhou agora. Tente de novo em alguns minutos.")
        else:
            try:
                d = r.json()
                if (d.get("source_status") or {}).get("error_code") != "EM_PROCESSAMENTO":
                    res = d.get("result")
                    return _ler(res), (res or {}).get("modo") == "consulta"
                espera = float(r.headers.get("retry-after") or 15)
            except (ValueError, AttributeError, TypeError):
                raise ErroCnd("A resposta da consulta de certidão não foi entendida.") from None
        espera = min(max(espera, 1.0), 60.0)
        if time.monotonic() + espera > limite:
            raise ErroCnd("A Receita está demorando para emitir a certidão. Tente de novo em alguns minutos.")
        time.sleep(espera)


def _ler(res: dict | None) -> Certidao:
    resultado = STATUS.get((res or {}).get("status") or "")
    if resultado is None:
        raise ErroCnd("A Receita não devolveu a certidão deste CNPJ agora. Tente de novo em alguns minutos.")
    pdf = None
    if res.get("pdf_base64"):
        try:
            pdf = base64.b64decode(res["pdf_base64"])
        except ValueError:
            pdf = None
    if resultado == "positiva" and pdf is None:
        # A FiscalAPI chama de "positiva" também a recusa da Receita ("informações insuficientes para emitir a
        # certidão pela Internet"): pode ser débito, declaração em atraso ou cadastro, e não dá para afirmar qual
        resultado = "nao_liberada"
    return Certidao(resultado, _data(res.get("emissao_iso")), _data(res.get("validade_iso")),
                    (str(res.get("protocolo") or "")[:40] or None), pdf if pdf and pdf.startswith(b"%PDF") else None)


# Injetável nos testes e na demonstração
consultar: Callable[[str], Certidao] = _consultar


# ---------------------------------------------------------------------------
# Consumo
# ---------------------------------------------------------------------------

def ligada() -> bool:
    return configurado() or consultar is not _consultar


def _inicio_do_mes() -> datetime:
    h = regras.hoje()
    return datetime(h.year, h.month, 1, tzinfo=regras.BRASILIA).astimezone(timezone.utc)


def _contam():
    """Consultas que ocupam vaga: as devolvidas e as em andamento há pouco."""
    recente = datetime.now(timezone.utc) - timedelta(minutes=PENDENTE_VALE_MIN)
    return or_(CndConsulta.situacao == "ok", and_(CndConsulta.situacao == "consultando", CndConsulta.criado_em >= recente))


def em_andamento(q: CndConsulta | None) -> bool:
    if q is None or q.situacao != "consultando":
        return False
    return datetime.now(timezone.utc) - q.criado_em.replace(tzinfo=timezone.utc) < timedelta(minutes=PENDENTE_VALE_MIN)


def usadas(db: Session, esc: Escritorio) -> int:
    q = select(func.count()).select_from(CndConsulta).where(CndConsulta.escritorio_id == esc.id, _contam())
    if esc.situacao != "teste":  # no teste grátis o limite é do teste inteiro
        q = q.where(CndConsulta.criado_em >= _inicio_do_mes(), CndConsulta.teste.is_(False))
    return int(db.scalar(q) or 0)


def consumo(db: Session, escritorio_id: int) -> dict:
    esc = db.get(Escritorio, escritorio_id)
    limite, n = planos.limite_cnds(esc), usadas(db, esc)
    return {"limite": limite, "usadas": n, "restantes": max(limite - n, 0), "teste": esc.situacao == "teste",
            "ativa": ligada()}


def reservar(db: Session, escritorio_id: int, cnpj: str, origem: str) -> CndConsulta:
    from app.core.demonstracao import exigir_conta_real
    exigir_conta_real(db, escritorio_id, "a emissão de certidão (CND)")
    esc = db.get(Escritorio, escritorio_id)
    limite, teste = planos.limite_cnds(esc), esc.situacao == "teste"
    q = CndConsulta(escritorio_id=escritorio_id, cnpj=cnpj, origem=origem, situacao="consultando", teste=teste)
    db.add(q)
    db.flush()  # trava a escrita do banco: a contagem abaixo não corre com outra reserva
    if usadas(db, esc) > limite:
        db.rollback()
        raise LimiteCnd(f"As {limite} certidões do teste grátis acabaram. Escolha um plano para continuar." if teste else
                        f"As {limite} certidões do seu plano neste mês acabaram. Mude de plano ou espere o dia 1º.")
    if teste and int(db.scalar(select(func.count()).select_from(CndConsulta).where(
            CndConsulta.teste.is_(True), CndConsulta.criado_em >= _inicio_do_mes(), _contam())) or 0) > TETO_TESTES_MES:
        db.rollback()
        raise LimiteCnd("As certidões do teste grátis estão pausadas agora. Chame o suporte para liberar a sua conta.")
    db.commit()
    return q


def registrar_falta(db: Session, escritorio_id: int, cnpj: str, mensagem: str) -> None:
    """A vigilância mensal não conseguiu renovar por falta de saldo: aparece no check-up e não conta no limite."""
    db.add(CndConsulta(escritorio_id=escritorio_id, cnpj=cnpj, origem="vigilancia", situacao="falhou", erro=mensagem[:300]))
    db.commit()


def arquivo(q: CndConsulta) -> Path:
    return config().dados_dir / "cnd" / str(q.escritorio_id) / f"{q.cnpj}-{q.id}.pdf"


def executar(db: Session, consulta_id: int) -> CndConsulta | None:
    """Faz a consulta reservada. Nenhuma transação fica aberta durante a chamada (ela pode levar minutos)."""
    q = db.get(CndConsulta, consulta_id)
    if q is None or q.situacao != "consultando":
        return None
    cnpj = q.cnpj
    db.commit()
    cert, erro, nossa = None, None, False
    try:
        cert = consultar(cnpj)
    except ErroCnd as e:
        erro, nossa = str(e), e.nossa
    except Exception:  # noqa: BLE001 - nunca deixar a consulta presa em "consultando"
        log.exception("Consulta de CND falhou")
        erro = "A consulta da certidão falhou agora. Tente de novo em alguns minutos."
    q = db.get(CndConsulta, consulta_id)
    if q is None:
        return None
    q.concluido_em = datetime.now(timezone.utc)
    if cert is None:
        q.situacao, q.erro = "falhou", erro
    else:
        q.situacao, q.resultado = "ok", cert.resultado
        q.emissao, q.validade, q.protocolo = cert.emissao, cert.validade, cert.protocolo
        if cert.pdf:
            destino = arquivo(q)
            try:
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(cert.pdf)
                q.tem_pdf = True
            except OSError:
                log.warning("O PDF da certidão %s não foi gravado", consulta_id)
    db.commit()
    if nossa and configurado():
        _avisar_equipe(db)
    return q


def _avisar_equipe(db: Session) -> None:
    """Chave recusada ou saldo da FiscalAPI no fim: um e-mail por dia para a caixa do sistema."""
    from app.core import email
    from app.models import AvisoEnviado
    log.error("A FiscalAPI recusou a consulta: confira a chave e o saldo")
    chave = f"fiscalapi:{regras.hoje():%Y-%m-%d}"
    if not email.configurado() or db.get(AvisoEnviado, chave) is not None:
        return
    db.add(AvisoEnviado(chave=chave))
    db.commit()
    try:
        email.enviar(config().email_remetente, "Contask NF: certidões paradas (FiscalAPI)",
                     "A FiscalAPI recusou uma consulta de CND. Confira o saldo e a chave no painel dela: enquanto isso, "
                     "nenhum cliente consegue consultar certidão.")
    except email.ErroEmail as e:
        log.warning("Aviso da FiscalAPI não enviado: %s", e)


def ultimas(db: Session, escritorio_id: int) -> dict[str, CndConsulta]:
    """A consulta mais recente de cada CNPJ da conta."""
    ids = select(func.max(CndConsulta.id)).where(CndConsulta.escritorio_id == escritorio_id).group_by(CndConsulta.cnpj)
    return {q.cnpj: q for q in db.scalars(select(CndConsulta).where(CndConsulta.id.in_(ids)))}


def ultima(db: Session, escritorio_id: int, cnpj: str) -> CndConsulta | None:
    return db.scalar(select(CndConsulta).where(CndConsulta.escritorio_id == escritorio_id, CndConsulta.cnpj == cnpj)
                     .order_by(CndConsulta.id.desc()).limit(1))
