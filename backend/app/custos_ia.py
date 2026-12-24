"""Custo da IA: tabela oficial dos provedores, gasto separado por uso e saldo real da conta.

Usos (o que a tela de Resultados separa):
- assistente: Assistente de Emissão, no sistema (IaUso canal chat) e pelo WhatsApp (AtUso agente "notas").
- atendimento: Luiza vendendo e dando suporte, gestor semanal e textos escritos com IA (os outros AtUso).
- reforma: textos da reforma tributária (IaUso canal reforma).

Preço: DeepSeek pela tabela oficial (api-docs.deepseek.com/quick_start/pricing, conferida em 24/12/2026), com a
entrada lida do cache bem mais barata e metade do preço fora do horário de pico (pico: segunda a sexta, 01h às 04h e
06h às 10h UTC; feriados chineses ficam como pico, então o custo sai um pouco acima). Outros modelos usam o preço
informado na administração ([entrada, saída] em US$ por milhão). Chamada antiga, sem a contagem do cache, usa a
proporção de cache medida nas chamadas que têm a contagem (estimativa); sem nenhuma, conta tudo como entrada nova.

Saldo real: a DeepSeek não tem API de gasto, só a de saldo (GET /user/balance). O job lê o saldo de cada chave a cada
6 horas (IaSaldo) e o gasto real do período é a soma das quedas do saldo. Quando o saldo sobe (recarga), o intervalo
não conta. O que a equipe lançar como gasto real do mês (CustoLancamento ia_assistente / ia_atendimento) vale mais
que tudo isso.
"""
from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Iterable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AtUso, IaSaldo, IaUso

log = logging.getLogger(__name__)

USOS = {"assistente": "Assistente de emissão (sistema e WhatsApp)",
        "atendimento": "Atendimento e comunicação com clientes (Luiza, gestor, textos)",
        "reforma": "Reforma tributária"}

# US$ por milhão de tokens no horário de pico: (entrada do cache, entrada nova, saída). Fora do pico: metade.
TABELA: dict[tuple[str, str], tuple[float, float, float]] = {
    ("deepseek", "deepseek-flash"): (0.006, 0.30, 1.20),
    ("deepseek", "deepseek-v4-flash"): (0.006, 0.30, 1.20),  # nome antigo, cobrado como o flash
    ("deepseek", "deepseek-v4-flash-vision-exp"): (0.006, 0.30, 1.20),
    ("deepseek", "deepseek-v4-pro"): (0.044, 1.32, 3.96),
}
TABELA_CONFERIDA_EM = "24/12/2026"
PICO_UTC = ((1, 4), (6, 10))  # [início, fim) em horas UTC, segunda a sexta


def uso_de(linha: IaUso | AtUso) -> str:
    if isinstance(linha, IaUso):
        return "reforma" if linha.canal == "reforma" else "assistente"
    return "assistente" if linha.agente == "notas" else "atendimento"


def pico(dt: datetime | None) -> bool:
    if dt is None:
        return True
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    u = dt.astimezone(timezone.utc)
    return u.weekday() < 5 and any(a <= u.hour < b for a, b in PICO_UTC)


def oficial(provedor: str | None, modelo: str | None) -> tuple[float, float, float] | None:
    return TABELA.get(((provedor or "").lower(), (modelo or "").lower()))


@dataclass
class Custo:
    usd: float = 0.0
    chamadas: int = 0
    entrada: int = 0
    cache: int = 0
    saida: int = 0
    sem_preco: set[str] | None = None
    estimado: bool = False  # parte das chamadas sem a contagem do cache

    def __post_init__(self):
        if self.sem_preco is None:
            self.sem_preco = set()


def custo_linha(provedor: str | None, modelo: str | None, quando: datetime | None, entrada: int, cache: int | None,
                saida: int, manual: dict | None = None, proporcao_cache: float = 0.0) -> float | None:
    """US$ de uma chamada. None quando o modelo não tem preço (nem oficial, nem informado)."""
    entrada, saida = entrada or 0, saida or 0
    tab = oficial(provedor, modelo)
    if tab is not None:
        lidos = cache if cache is not None else int(entrada * proporcao_cache)
        lidos = max(0, min(lidos, entrada))
        fator = 1.0 if pico(quando) else 0.5
        return fator * (lidos * tab[0] + (entrada - lidos) * tab[1] + saida * tab[2]) / 1_000_000
    pr = (manual or {}).get(modelo or "")
    if pr and len(pr) == 2:
        return (entrada * float(pr[0]) + saida * float(pr[1])) / 1_000_000
    return None


def proporcao_cache(linhas: Iterable[IaUso | AtUso]) -> float:
    ent = cache = 0
    for u in linhas:
        if u.tokens_cache is not None and u.tokens_entrada:
            ent += u.tokens_entrada
            cache += u.tokens_cache
    return cache / ent if ent else 0.0


def somar(linhas: list[IaUso | AtUso], manual: dict | None = None) -> Custo:
    """Soma o custo de várias chamadas (mesmo uso); estima o cache das antigas pela proporção das novas."""
    c = Custo()
    prop = proporcao_cache(linhas)
    for u in linhas:
        c.chamadas += 1
        c.entrada += u.tokens_entrada or 0
        c.saida += u.tokens_saida or 0
        if u.tokens_cache is not None:
            c.cache += u.tokens_cache
        elif u.tokens_entrada and oficial(u.provedor, u.modelo):
            c.estimado = True
            c.cache += int((u.tokens_entrada or 0) * prop)
        v = custo_linha(u.provedor, u.modelo, u.criado_em, u.tokens_entrada, u.tokens_cache, u.tokens_saida,
                        manual, prop)
        if v is None:
            if u.modelo and (u.tokens_entrada or u.tokens_saida):
                c.sem_preco.add(u.modelo)
        else:
            c.usd += v
    return c


def precos_manuais(db: Session) -> dict:
    """Preços informados na administração (assistente e atendimento), para os modelos fora da tabela."""
    from app.assistente import configuracao as ia_cfg
    from app.atendimento import configuracao as at_cfg
    p = dict(ia_cfg.obter(db).precos or {})
    p.update({k: v for k, v in (at_cfg.obter(db).precos or {}).items() if k not in p})
    return p


def por_uso(db: Session, ini: datetime, fim: datetime) -> dict[str, Custo]:
    """Custo por uso (assistente, atendimento, reforma) entre ini e fim."""
    grupos: dict[str, list] = {k: [] for k in USOS}
    for u in db.scalars(select(IaUso).where(IaUso.criado_em >= ini, IaUso.criado_em < fim)):
        grupos[uso_de(u)].append(u)
    for u in db.scalars(select(AtUso).where(AtUso.criado_em >= ini, AtUso.criado_em < fim)):
        grupos[uso_de(u)].append(u)
    manual = precos_manuais(db)
    return {k: somar(v, manual) for k, v in grupos.items()}


# ---------------------------------------------------------------------------
# Saldo real da conta (DeepSeek)
# ---------------------------------------------------------------------------

URL_SALDO = "https://api.deepseek.com/user/balance"
LeitorSaldo = Callable[[str], dict]


def _ler_deepseek(chave: str) -> dict:
    r = httpx.get(URL_SALDO, headers={"Authorization": f"Bearer {chave}", "Accept": "application/json"}, timeout=20)
    r.raise_for_status()
    return r.json()


leitor_saldo: LeitorSaldo = _ler_deepseek  # trocado nos testes (nada sai do computador)


def impressao(chave: str) -> str:
    return hashlib.sha256(chave.encode()).hexdigest()[:16]


def chaves_deepseek(db: Session) -> dict[str, tuple[str, set[str]]]:
    """Chaves DeepSeek em uso: impressão -> (chave, usos). A mesma chave nos dois lugares é lida uma vez."""
    from app.assistente import configuracao as ia_cfg
    from app.atendimento import configuracao as at_cfg
    saida: dict[str, tuple[str, set[str]]] = {}
    for uso, mod in (("assistente", ia_cfg), ("atendimento", at_cfg)):
        try:
            chave = mod.chave(db, "deepseek")
        except Exception:  # noqa: BLE001 - chave ilegível não para a leitura das outras
            log.warning("Chave DeepSeek do %s não abriu", uso)
            chave = None
        if chave:
            imp = impressao(chave)
            saida.setdefault(imp, (chave, set()))[1].add(uso)
    return saida


def ler_saldos(db: Session) -> int:
    """Lê o saldo de cada chave DeepSeek e grava. Só leitura na DeepSeek; a chave nunca é gravada nem registrada."""
    n = 0
    for imp, (chave, usos) in chaves_deepseek(db).items():
        try:
            d = leitor_saldo(chave)
        except Exception as ex:  # noqa: BLE001
            log.warning("Saldo da DeepSeek não lido (%s)", type(ex).__name__)
            continue
        for b in d.get("balance_infos") or []:
            try:
                db.add(IaSaldo(provedor="deepseek", chave=imp, usos=",".join(sorted(usos)),
                               moeda=str(b.get("currency") or "USD")[:3], total=Decimal(str(b.get("total_balance") or 0)),
                               bonus=Decimal(str(b.get("granted_balance") or 0)),
                               recarga=Decimal(str(b.get("topped_up_balance") or 0)),
                               disponivel=bool(d.get("is_available", True))))
                n += 1
            except Exception:  # noqa: BLE001 - resposta fora do formato: ignora a linha
                log.warning("Saldo da DeepSeek em formato inesperado")
    db.commit()
    return n


def gasto_real(db: Session, ini: datetime, fim: datetime) -> dict | None:
    """Gasto real no período pela queda do saldo, somando as contas (chaves com saldos sempre iguais contam uma vez).

    Devolve {"moeda", "valor", "leituras", "recargas", "contas", "ultimo": {...}} ou None sem leituras no período.
    """
    ini, fim = _aware(ini).astimezone(timezone.utc), _aware(fim).astimezone(timezone.utc)
    linhas = list(db.scalars(select(IaSaldo).where(IaSaldo.lido_em < fim).order_by(IaSaldo.chave, IaSaldo.lido_em)))
    por_chave: dict[str, list[IaSaldo]] = {}
    for s in linhas:
        por_chave.setdefault(s.chave, []).append(s)
    # mesma conta: duas chaves cujas leituras têm sempre o mesmo total (ex.: assistente e atendimento na mesma conta)
    assinaturas: dict[tuple, str] = {}
    contas = []
    for imp, ss in por_chave.items():
        chave_conta = tuple((s.moeda, s.total) for s in ss[-3:])
        if chave_conta in assinaturas:
            continue
        assinaturas[chave_conta] = imp
        contas.append(imp)
    total, leituras, recargas, moeda = Decimal("0"), 0, 0, None
    ultimo = []
    for imp in contas:
        ss = por_chave[imp]
        anterior = None
        for s in ss:
            if anterior is not None and anterior.moeda == s.moeda and _aware(s.lido_em) >= ini:
                if s.total <= anterior.total:
                    total += anterior.total - s.total
                else:
                    recargas += 1
            if _aware(s.lido_em) >= ini:
                leituras += 1
            anterior = s
            moeda = s.moeda
        ultimo.append({"usos": ss[-1].usos, "moeda": ss[-1].moeda, "saldo": float(ss[-1].total),
                       "disponivel": ss[-1].disponivel, "lido_em": _aware(ss[-1].lido_em).isoformat()})
    if not leituras:
        return {"moeda": moeda, "valor": None, "leituras": 0, "recargas": 0, "contas": len(contas), "ultimo": ultimo} \
            if ultimo else None
    return {"moeda": moeda, "valor": float(total), "leituras": leituras, "recargas": recargas, "contas": len(contas),
            "ultimo": ultimo}


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


class VigiaSaldo:
    """Thread que lê o saldo da DeepSeek a cada `intervalo_h` horas (a primeira leitura 2 minutos depois de subir)."""

    def __init__(self, fabrica_sessao: Callable[[], Session], intervalo_h: float = 6.0):
        self._sf, self._intervalo = fabrica_sessao, intervalo_h * 3600
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._rodar, name="saldo-ia", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()

    def _rodar(self) -> None:
        if self._parar.wait(120):
            return
        while not self._parar.is_set():
            db = self._sf()
            try:
                ler_saldos(db)
            except Exception:  # noqa: BLE001
                log.exception("Leitura do saldo da IA falhou")
                db.rollback()
            finally:
                db.close()
            self._parar.wait(self._intervalo)


# ---------------------------------------------------------------------------
# Planilha de uso exportada do painel da DeepSeek (Usage > Export): o gasto exato por dia e por chave
# ---------------------------------------------------------------------------

LIMITE_ARQUIVO = 5 * 1024 * 1024
TIPOS = {"input_cache_hit_tokens": "cache", "input_cache_miss_tokens": "entrada", "output_tokens": "saida",
         "request_count": "requisicoes"}


class PlanilhaInvalida(ValueError):
    """Mensagem segura para a tela."""


def _csv_de_uso(conteudo: bytes, nome: str) -> tuple[str, str]:
    """Devolve (texto do CSV de quantidades, nome do arquivo). Aceita o .zip exportado ou o CSV `amount-...`."""
    import io
    import zipfile
    if len(conteudo) > LIMITE_ARQUIVO:
        raise PlanilhaInvalida("Arquivo grande demais (até 5 MB).")
    if conteudo[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(conteudo))
        except zipfile.BadZipFile:
            raise PlanilhaInvalida("O .zip não abriu.") from None
        membros = [i for i in z.infolist() if i.filename.lower().endswith(".csv") and "amount" in i.filename.lower()]
        if not membros:
            raise PlanilhaInvalida("O .zip não tem o arquivo amount-....csv exportado pela DeepSeek.")
        info = membros[0]
        if info.file_size > LIMITE_ARQUIVO:
            raise PlanilhaInvalida("Planilha grande demais.")
        return z.read(info).decode("utf-8-sig", errors="replace"), info.filename
    return conteudo.decode("utf-8-sig", errors="replace"), nome or ""


def importar_planilha(db: Session, conteudo: bytes, nome: str = "") -> dict:
    """Importa a planilha de uso: grava o gasto de cada dia por chave (substitui os dias já importados)."""
    import csv
    import io
    import re
    from datetime import date as _date
    from sqlalchemy import delete
    from app.models import IaGastoDia, IaImportacao
    texto, arquivo = _csv_de_uso(conteudo, nome)
    leitor = csv.DictReader(io.StringIO(texto))
    faltam = {"start_time_iso", "model", "api_key_name", "type", "price", "amount"} - set(leitor.fieldnames or [])
    if faltam:
        raise PlanilhaInvalida("Esta não é a planilha de quantidades da DeepSeek (amount-....csv).")
    dias: dict[tuple, dict] = {}
    for r in leitor:
        tipo = TIPOS.get((r.get("type") or "").strip())
        if tipo is None:
            continue
        try:
            dia = _date.fromisoformat((r["start_time_iso"] or "")[:10])
            qtd = Decimal((r.get("amount") or "0").strip() or "0")
            preco = Decimal((r.get("price") or "0").strip() or "0")
        except (ValueError, ArithmeticError):
            raise PlanilhaInvalida("Linha fora do formato na planilha.") from None
        chave = ((r.get("api_key_name") or "sem nome").strip()[:80] or "sem nome",)
        k = (dia, chave[0], (r.get("model") or "").strip()[:80])
        d = dias.setdefault(k, {"cache": 0, "entrada": 0, "saida": 0, "requisicoes": 0, "custo": Decimal("0")})
        d[tipo] += int(qtd)
        if tipo != "requisicoes":
            d["custo"] += preco * qtd
    m = re.search(r"(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})", arquivo or "")
    if m:
        inicio, fim = _date.fromisoformat(m.group(1)), _date.fromisoformat(m.group(2))
    elif dias:
        inicio, fim = min(k[0] for k in dias), max(k[0] for k in dias)
    else:
        raise PlanilhaInvalida("A planilha está vazia e o nome do arquivo não diz o período.")
    if fim < inicio or (fim - inicio).days > 400:
        raise PlanilhaInvalida("Período da planilha inválido.")
    db.execute(delete(IaGastoDia).where(IaGastoDia.dia >= inicio, IaGastoDia.dia <= fim))
    total = Decimal("0")
    for (dia, chave, modelo), d in dias.items():
        if not (inicio <= dia <= fim):
            continue
        db.add(IaGastoDia(dia=dia, chave_nome=chave, modelo=modelo, cache=d["cache"], entrada=d["entrada"],
                          saida=d["saida"], requisicoes=d["requisicoes"], custo_usd=d["custo"]))
        total += d["custo"]
    db.add(IaImportacao(inicio=inicio, fim=fim, custo_usd=total))
    db.commit()
    chaves = sorted({k[1] for k in dias})
    return {"inicio": inicio.isoformat(), "fim": fim.isoformat(), "dias": len({k[0] for k in dias}),
            "chaves": chaves, "custo_usd": float(total)}


def uso_da_chave(nome: str, mapa: dict | None) -> str:
    """Uso de uma chave pelo nome no painel: o que a equipe escolheu, senão 'atend' no nome = atendimento."""
    if mapa and mapa.get(nome) in ("assistente", "atendimento", "reforma"):
        return mapa[nome]
    return "atendimento" if "atend" in nome.lower() or "whats" in nome.lower() else "assistente"


def dias_cobertos(db: Session, ini, fim) -> set:
    """Dias (date) entre ini e fim (inclusive) cobertos por alguma planilha importada."""
    from datetime import timedelta as _td
    from app.models import IaImportacao
    cobertos = set()
    for imp in db.scalars(select(IaImportacao).where(IaImportacao.inicio <= fim, IaImportacao.fim >= ini)):
        d = max(imp.inicio, ini)
        while d <= min(imp.fim, fim):
            cobertos.add(d)
            d += _td(days=1)
    return cobertos
