"""Disponibilidade do Sistema Nacional da NFS-e (ADN, Sefin Nacional e portal), para a bolinha no topo das telas.

Dois sinais, combinados por serviço:
- Verificação ativa a cada minuto, sem certificado: só abre a conexão (ADN: aperto de mão TLS; Sefin e portal:
  um GET que devolve 403/302). Não consulta, não emite, não envia nenhum dado.
- Chamadas reais do sistema (busca no ADN, emissão e consultas na Sefin): 5xx, 429 seguidos ou falha de rede
  contam como erro do lado do governo. Erro de certificado do cliente não conta.

Fica tudo em memória (um processo só); ao reiniciar começa como "verificando".
"""
from __future__ import annotations

import socket
import ssl
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx

VERDE, AMARELO, VERMELHO, CINZA = "verde", "amarelo", "vermelho", "cinza"
ORDEM = {CINZA: 0, VERDE: 1, AMARELO: 2, VERMELHO: 3}

INTERVALO_S = 60
TIMEOUT_S = 10.0
LENTO_MS = 5000
JANELA_REAIS_S = 10 * 60


@dataclass
class Servico:
    id: str
    nome: str
    principal: bool  # principal: decide verde/amarelo/vermelho geral; secundário só leva a amarelo
    host: str
    caminho: str | None = None  # None: só aperto de mão TLS (o ADN fecha sem certificado)
    sondas: deque = field(default_factory=lambda: deque(maxlen=5))  # (instante, ok, erro_servidor, ms)
    reais: deque = field(default_factory=lambda: deque(maxlen=200))  # (instante, ok)


SERVICOS = [
    Servico("adn", "ADN (consulta e download de notas)", True, "adn.nfse.gov.br"),
    Servico("sefin", "Sefin Nacional (emissão e cancelamento)", True, "sefin.nfse.gov.br", "/SefinNacional/nfse"),
    Servico("portal", "Portal Emissor Nacional", False, "www.nfse.gov.br", "/EmissorNacional"),
    Servico("sefin_restrita", "Produção restrita (homologação)", False, "sefin.producaorestrita.nfse.gov.br",
            "/API/SefinNacional/nfse"),
]
_POR_ID = {s.id: s for s in SERVICOS}
_HOSTS = {s.host: s.id for s in SERVICOS} | {"adn.producaorestrita.nfse.gov.br": None}
_trava = threading.Lock()
_geral = {"status": CINZA, "desde": None}
_verificado_em: datetime | None = None


def _agora() -> float:
    return time.time()


# --- sinal das chamadas reais -------------------------------------------------------------------------------------

def registrar_chamada(url: str, ok: bool) -> None:
    """Chamado pelos clientes do ADN e da Sefin a cada requisição. ok=False só para falha do lado do governo."""
    try:
        sid = _HOSTS.get(httpx.URL(str(url)).host)
    except Exception:  # noqa: BLE001
        return
    if sid:
        with _trava:
            _POR_ID[sid].reais.append((_agora(), ok))


# --- verificação ativa --------------------------------------------------------------------------------------------

def _sondar_tls(host: str) -> tuple[bool, bool, int]:
    """Abre TCP e faz o aperto de mão TLS. Recusa por falta de certificado do cliente ainda prova que está no ar."""
    ini = time.perf_counter()
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((host, 443), timeout=TIMEOUT_S) as s:
            try:
                with ctx.wrap_socket(s, server_hostname=host):
                    pass
            except ssl.SSLCertVerificationError:
                return False, True, int((time.perf_counter() - ini) * 1000)
            except (ssl.SSLError, ConnectionResetError):
                pass  # o servidor respondeu e pediu certificado: está no ar
    except OSError:
        return False, False, int((time.perf_counter() - ini) * 1000)
    return True, False, int((time.perf_counter() - ini) * 1000)


def _sondar_http(host: str, caminho: str) -> tuple[bool, bool, int]:
    ini = time.perf_counter()
    try:
        r = httpx.get(f"https://{host}{caminho}", timeout=TIMEOUT_S, follow_redirects=False)
    except httpx.HTTPError:
        return False, False, int((time.perf_counter() - ini) * 1000)
    ms = int((time.perf_counter() - ini) * 1000)
    if r.status_code >= 500:
        return False, True, ms
    return True, False, ms


def sondar(s: Servico) -> tuple[bool, bool, int]:
    return _sondar_tls(s.host) if s.caminho is None else _sondar_http(s.host, s.caminho)


def verificar_todos(sonda=sondar) -> dict:
    global _verificado_em
    for s in SERVICOS:
        ok, erro_servidor, ms = sonda(s)
        with _trava:
            s.sondas.append((_agora(), ok, erro_servidor, ms))
    _verificado_em = datetime.now(timezone.utc)
    return situacao()


# --- avaliação ----------------------------------------------------------------------------------------------------

def avaliar(s: Servico) -> tuple[str, str, int | None]:
    sondas = list(s.sondas)
    limite = _agora() - JANELA_REAIS_S
    reais = [ok for t, ok in s.reais if t >= limite]
    falhas_reais = reais.count(False)
    ms = sondas[-1][3] if sondas else None
    if not sondas and not reais:
        return CINZA, "Verificando…", None
    if len(sondas) >= 2 and not sondas[-1][1] and not sondas[-2][1]:
        return VERMELHO, "Fora do ar: não responde nas últimas verificações.", ms
    if len(reais) >= 3 and falhas_reais == len(reais) and sondas and not sondas[-1][1]:
        return VERMELHO, "Fora do ar: as chamadas do sistema estão falhando.", ms
    if sondas and not sondas[-1][1]:
        return AMARELO, ("Respondendo com erro do servidor." if sondas[-1][2] else "Não respondeu na última verificação."), ms
    if len(reais) >= 3 and falhas_reais / len(reais) >= 0.5:
        return AMARELO, f"Instável: {falhas_reais} de {len(reais)} chamadas falharam nos últimos 10 minutos.", ms
    if any(not x[1] for x in sondas):
        return AMARELO, "Instável: oscilou nas últimas verificações.", ms
    if ms is not None and ms > LENTO_MS:
        return AMARELO, f"Lento: respondeu em {ms / 1000:.1f} s.", ms
    return VERDE, "Funcionando normalmente.", ms


MENSAGENS = {
    VERDE: ("Sistema Nacional da NFS-e funcionando", "Emissão, consulta e download de notas estão funcionando normalmente."),
    AMARELO: ("Sistema Nacional da NFS-e instável",
              "O sistema do governo está com lentidão ou falhas. A emissão e a busca de notas podem demorar ou falhar; tente de novo em alguns minutos."),
    VERMELHO: ("Sistema Nacional da NFS-e fora do ar",
               "O sistema do governo está indisponível no momento. Emissões, cancelamentos e buscas de notas não vão funcionar até ele voltar. Não é um problema do Contask NF."),
    CINZA: ("Verificando o Sistema Nacional da NFS-e", "A primeira verificação ainda não terminou."),
}


def situacao() -> dict:
    comps = []
    for s in SERVICOS:
        st, msg, ms = avaliar(s)
        comps.append({"id": s.id, "nome": s.nome, "status": st, "mensagem": msg, "latencia_ms": ms, "principal": s.principal})
    principais = [c["status"] for c in comps if c["principal"]]
    geral = max(principais, key=ORDEM.get)
    if geral == VERDE and any(c["status"] in (AMARELO, VERMELHO) for c in comps if not c["principal"]):
        geral = AMARELO
    agora = datetime.now(timezone.utc)
    with _trava:
        if _geral["status"] != geral:
            _geral.update(status=geral, desde=agora)
        desde = _geral["desde"]
    titulo, mensagem = MENSAGENS[geral]
    if geral == AMARELO and all(c["status"] == VERDE for c in comps if c["principal"]):
        mensagem = "Emissão e consulta em produção funcionam; um serviço secundário está com problema."
    return {"status": geral, "titulo": titulo, "mensagem": mensagem,
            "desde": desde.isoformat() if desde else None,
            "verificado_em": _verificado_em.isoformat() if _verificado_em else None,
            "componentes": comps}


def zerar() -> None:
    global _verificado_em
    with _trava:
        for s in SERVICOS:
            s.sondas.clear()
            s.reais.clear()
        _geral.update(status=CINZA, desde=None)
        _verificado_em = None


class Monitor:
    """Linha de execução que verifica a cada minuto."""

    def __init__(self, intervalo: float = INTERVALO_S):
        self.intervalo = intervalo
        self._parar = threading.Event()
        self._t: threading.Thread | None = None

    def iniciar(self) -> None:
        self._t = threading.Thread(target=self._laco, name="status-nfse", daemon=True)
        self._t.start()

    def _laco(self) -> None:
        while not self._parar.is_set():
            try:
                verificar_todos()
            except Exception:  # noqa: BLE001 - o monitor nunca derruba o servidor
                pass
            self._parar.wait(self.intervalo)

    def parar(self) -> None:
        self._parar.set()
