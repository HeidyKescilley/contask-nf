"""Busca das NFS-e direto no webservice do ISSNet do DF (só leitura), a partir de 10/2026.

Por que existe: o DF usa o leiaute nacional, mas boa parte das notas emitidas no ISSNet não chega ao ADN. A nota
que chega tem a mesma chave nos dois, então aqui só entram as que faltam (origem "issnet"); quando o ADN trouxer a
mesma chave, a busca normal assume a nota.

Como o ISSNet responde (conferido na produção em 12/12/2026):
- procuração: vale o certificado da contabilidade; sem autorização vem L090;
- por faixa de números (só prestados, exige a inscrição municipal): traz tudo, 50 por página, com os eventos;
- por período (prestados e tomados): no máximo um mês e só UMA nota por consulta, mesmo com várias no período.
  Por isso os prestados são lidos por faixa, e o período só serve para achar o maior número. Os tomados não têm
  consulta por faixa: o período é dividido até o dia, repetido por prestador conhecido e pelos números vizinhos.
  Limite conhecido: duas notas do mesmo dia, de prestadores que nunca apareceram, podem deixar uma de fora.

Acesso: só empresa ativa do cadastro com o acesso confirmado pela busca no ADN (certificado próprio ou procuração).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from lxml import etree
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import procuracao
from app.core.certificados import carregar_pfx, situacao_validade
from app.core.config import config
from app.core.uso import limite_atingido
from app.emissor.issnet import mensagens
from app.emissor.issnet.soap import ClienteIssnet, ErroIssnet
from app.fiscal.parser import DadosNfse, XmlInvalido, parse_evento, parse_nfse
from app.fiscal.status import DESCRICOES
from app.models import Certificado, EmissorEmpresa, Empresa, EventoNota, IssnetSync, Nota, SyncEstado
from .barramento import barramento

log = logging.getLogger("contask.issnet")

ORIGEM = "issnet"
INICIO = date(2026, 10, 1)      # o DF passou a emitir no leiaute nacional; antes disso não há o que buscar aqui
PRODUCAO = 1
BRASILIA = timezone(timedelta(hours=-3))
FAIXA = 50                      # notas por página na consulta por faixa
RELER_DIAS = 90                 # cancelamentos e notas atrasadas: até onde a releitura volta
FOLGA_DIAS = 5                  # a busca normal dos tomados volta estes dias
DIARIA, SEMANAL = timedelta(hours=20), timedelta(days=7)
MAX_PRESTADORES, MAX_PRESTADORES_DIA = 80, 30
MAX_VIZINHAS = 30
CHAVE_ISSNET = "53001081"       # chave: Brasília (5300108) + ambiente gerador 1 (sistema do município)
VAZIO = {"E212", "E319"}        # nada encontrado / fim das páginas
SEM_AUTORIZACAO, IM_INVALIDA, FALHA_INTERNA = "L090", "E043", "E232"
CF_DF = re.compile(r"0[78]\d{11}")

FabricaIssnet = Callable[[bytes, str], ClienteIssnet]
fabrica_padrao: FabricaIssnet = lambda pfx, senha: ClienteIssnet(ambiente=PRODUCAO, pfx=pfx, senha=senha)  # noqa: E731


class SemAutorizacao(Exception):
    pass


class InscricaoInvalida(Exception):
    pass


class Interrompida(Exception):
    """O sistema está encerrando: a empresa continua pendente."""


class FalhaInterna(ErroIssnet):
    """E232: o ISSNet não conseguiu responder (em geral, consulta grande demais)."""


def agora() -> datetime:
    return datetime.now(timezone.utc)


def _utc(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def hoje() -> date:
    return datetime.now(BRASILIA).date()


# ---------------------------------------------------------------------------
# Pedido, acesso e inscrição
# ---------------------------------------------------------------------------

def marcar(db: Session, empresa_id: int, prioridade: int = 0) -> IssnetSync:
    """Deixa a empresa na fila do ISSNet. Não faz commit."""
    s = db.get(IssnetSync, empresa_id)
    if s is None:
        s = IssnetSync(empresa_id=empresa_id, situacao="nunca", falta_inscricao=False, notas_novas=0, prioridade=0)
        db.add(s)
    s.pendente, s.prioridade = True, max(prioridade, s.prioridade or 0)
    db.flush()
    return s


def acesso(db: Session, e: Empresa) -> bool | None:
    """True: o ADN já confirmou o certificado ou a procuração. False: negou. None: ainda não se sabe."""
    s = db.get(SyncEstado, e.id)
    if s is None:
        return None
    if s.situacao in ("sem_procuracao", "erro_certificado"):
        return False
    return True if s.ultima_busca_em is not None else None


def certificado_para(db: Session, e: Empresa) -> Certificado | None:
    c = procuracao.certificado_procurador(db, e) if procuracao.por_procuracao(e) else \
        (db.get(Certificado, e.certificado_id) if e.certificado_id else None)
    return c if c is not None and situacao_validade(c.validade) != "vencido" else None


def eh_do_df(e: Empresa) -> bool:
    return e.uf == "DF" or str((e.dados_brasilapi or {}).get("codigo_municipio_ibge") or "") == "5300108"


def eh_simples(e: Empresa) -> bool:
    d = e.dados_brasilapi or {}
    return bool(d.get("opcao_pelo_simples") or d.get("opcao_pelo_mei"))


def normalizar_inscricao(v: str | None) -> str | None:
    """CF/DF com 13 dígitos (aceita pontuação e sem o zero da frente); None quando não parece uma."""
    n = re.sub(r"\D", "", v or "").zfill(13)
    return n if CF_DF.fullmatch(n) else None


def inscricoes_candidatas(db: Session, e: Empresa, sync: IssnetSync) -> list[str]:
    """Inscrição informada, a do emissor ou as que aparecem nos XMLs (a mais frequente primeiro), dela ou de outra
    empresa do escritório que tenha nota com ela."""
    cfg = db.get(EmissorEmpresa, e.id)
    saida = [x for x in (sync.inscricao, normalizar_inscricao(cfg.inscricao_municipal if cfg else None)) if x]
    if saida:
        return list(dict.fromkeys(saida))
    achadas: Counter[str] = Counter()
    notas = db.scalars(
        select(Nota.xml_path).join(Empresa, Empresa.id == Nota.empresa_id)
        .where(Empresa.escritorio_id == e.escritorio_id, Nota.xml_path.is_not(None), Nota.chave.like("5300108%"),
               or_(Nota.prestador_doc == e.cnpj, Nota.emitente_doc == e.cnpj, Nota.tomador_doc == e.cnpj))
        .order_by(Nota.id.desc()).limit(200)).all()
    leitor = etree.XMLParser(resolve_entities=False, no_network=True)
    for rel in notas:
        try:
            raiz = etree.fromstring((config().dados_dir / rel).read_bytes(), leitor)
        except (OSError, etree.XMLSyntaxError):
            continue
        for g in raiz.iter("{*}prest", "{*}emit", "{*}toma"):
            im = normalizar_inscricao(g.findtext("{*}IM"))
            if im and g.findtext("{*}CNPJ") == e.cnpj:
                achadas[im] += 1 if etree.QName(g).localname == "toma" else 5  # o prestador sabe a própria inscrição
    return [im for im, _ in achadas.most_common(3)]


# ---------------------------------------------------------------------------
# Gravação
# ---------------------------------------------------------------------------

def _gravar_evento(db: Session, empresa: Empresa, xml: bytes) -> bool:
    try:
        ev = parse_evento(xml)
    except XmlInvalido as ex:
        log.warning("Evento do ISSNet ignorado (empresa %s): %s", empresa.id, ex)
        return False
    if db.scalar(select(EventoNota.id).where(EventoNota.empresa_id == empresa.id, EventoNota.chave == ev.chave,
                                             EventoNota.codigo == ev.codigo)):
        return False
    from .sincronizador import _gravar
    _gravar(config().dados_dir / "empresas" / empresa.cnpj / "eventos" / ev.mes_arquivo /
            f"{ev.chave}_{ev.codigo or 'desconhecido'}_issnet.xml", xml)
    # Sem NSU: se o mesmo evento vier depois pelo ADN, ele só completa este
    db.add(EventoNota(empresa_id=empresa.id, chave=ev.chave, codigo=ev.codigo,
                      descricao=ev.descricao or DESCRICOES.get(ev.codigo or ""), data_evento=ev.data_evento))
    db.flush()
    return True


def _gravar_nota(db: Session, empresa: Empresa, d: DadosNfse, xml: bytes) -> bool:
    if db.scalar(select(Nota.id).where(Nota.empresa_id == empresa.id, Nota.chave == d.chave)):
        return False  # já veio do ADN, do emissor ou de XML enviado
    from .sincronizador import _gravar, _rel
    caminho = config().dados_dir / "empresas" / empresa.cnpj / "xml" / d.mes_arquivo / f"{d.chave}.xml"
    _gravar(caminho, xml)
    n = Nota(empresa_id=empresa.id, chave=d.chave, status="autorizada", origem=ORIGEM, papel=d.papel(empresa.cnpj),
             numero=d.numero, serie=d.serie, n_dps=d.n_dps, emitente_doc=d.emitente_doc, emitente_nome=d.emitente_nome,
             emitente_uf=d.emitente_uf, prestador_doc=d.prestador_doc, tomador_doc=d.tomador_doc,
             tomador_nome=d.tomador_nome, valor_servico=d.valor_servico, valor_liquido=d.valor_liquido,
             valor_iss=d.valor_iss, data_emissao=d.data_emissao, competencia=d.competencia, municipio=d.municipio,
             c_stat=d.c_stat, xml_path=_rel(caminho))
    for k, v in (d.retencoes or {}).items():
        setattr(n, k, v)
    db.add(n)
    db.flush()
    return True


def _numero(d: DadosNfse) -> int | None:
    return int(d.numero) if (d.numero or "").isdigit() else None


class Busca:
    """Uma rodada de leitura de uma empresa."""

    def __init__(self, db: Session, empresa: Empresa, cli: ClienteIssnet, *, pausa: float = 0.4,
                 dormir: Callable[[float], None] = time.sleep, deve_parar: Callable[[], bool] = lambda: False):
        self.db, self.e, self.cli = db, empresa, cli
        self.pausa, self.dormir, self.deve_parar = pausa, dormir, deve_parar
        self.novas = 0
        self.chamadas = 0
        self.lidas: dict[str, DadosNfse] = {}
        self.criadas: set[str] = set()  # chaves que esta empresa ainda não tinha

    # --- transporte ---------------------------------------------------------------

    def consultar(self, metodo: str, dados: str) -> list[DadosNfse]:
        """Faz a consulta, grava o que veio e devolve as notas lidas."""
        for tentativa in range(3):
            if self.deve_parar():
                raise Interrompida
            self.db.commit()  # nada de conexão presa durante a chamada
            self.chamadas += 1
            try:
                r = self.cli.chamar(metodo, dados)
                break
            except ErroIssnet:
                if tentativa == 2:
                    raise
                self.dormir(5 * (tentativa + 1))
        self.dormir(self.pausa)
        if r.erros:
            codigos = {x.get("codigo") for x in r.erros}
            texto = mensagens.texto_erros(r.erros)
            if codigos <= VAZIO:
                return []
            if SEM_AUTORIZACAO in codigos:
                raise SemAutorizacao(texto)
            if IM_INVALIDA in codigos:
                raise InscricaoInvalida(texto)
            if FALHA_INTERNA in codigos:
                raise FalhaInterna("O ISSNet não conseguiu responder a consulta: " + texto)
            raise ErroIssnet("O ISSNet recusou a consulta: " + texto)
        return self.gravar(mensagens.notas_com_eventos(r))

    def gravar(self, itens: list[tuple[bytes, list[bytes]]]) -> list[DadosNfse]:
        from .sincronizador import recalcular_status
        saida: list[DadosNfse] = []
        tocadas: dict[int, set[str]] = {}
        for xml, eventos in itens:
            try:
                d = parse_nfse(xml)
            except XmlInvalido as ex:
                log.warning("NFS-e do ISSNet ignorada (empresa %s): %s", self.e.id, ex)
                continue
            saida.append(d)
            if d.data_emissao and d.data_emissao.date() < INICIO:
                continue  # o bloco de 50 números pode começar antes do período
            self.lidas[d.chave] = d
            for dona in self._donas(d):
                nova = _gravar_nota(self.db, dona, d, xml)
                if nova and dona.id == self.e.id:
                    self.novas += 1
                    self.criadas.add(d.chave)
                elif nova:
                    s = self.db.get(IssnetSync, dona.id) or marcar(self.db, dona.id)
                    s.notas_novas += 1
                mudou = [_gravar_evento(self.db, dona, ev) for ev in eventos]
                if nova or any(mudou):
                    tocadas.setdefault(dona.id, set()).add(d.chave)
        self.db.flush()
        for empresa_id, chaves in tocadas.items():
            recalcular_status(self.db, empresa_id, chaves)
        self.db.commit()
        return saida

    def _donas(self, d: DadosNfse) -> list[Empresa]:
        """A própria empresa e as outras do MESMO escritório que estão na nota, com o acesso já confirmado."""
        docs = {x for x in (d.prestador_doc, d.emitente_doc, d.tomador_doc, d.intermediario_doc) if x}
        donas = [self.e] if self.e.cnpj in docs else []
        for outra in self.db.scalars(select(Empresa).where(
                Empresa.escritorio_id == self.e.escritorio_id, Empresa.ativa, Empresa.id != self.e.id,
                Empresa.cnpj.in_(docs))):
            if acesso(self.db, outra):
                donas.append(outra)
        return donas

    # --- prestados ----------------------------------------------------------------

    def _faixa(self, im: str, de: int, ate: int) -> list[DadosNfse]:
        saida: list[DadosNfse] = []
        pagina = 1
        while True:
            try:
                lote = self.consultar("ConsultarNfsePorFaixa",
                                      mensagens.consultar_faixa(self.e.cnpj, im, de, ate, pagina))
            except FalhaInterna:
                if de == ate:
                    raise
                meio = (de + ate) // 2
                return self._faixa(im, de, meio) + self._faixa(im, meio + 1, ate)
            saida += lote
            if len(lote) < FAIXA:
                return saida
            pagina += 1

    def _maior_numero(self, im: str) -> int | None:
        def ler(a: date, b: date) -> list[DadosNfse]:
            try:
                return self.consultar("ConsultarNfseServicoPrestado",
                                      mensagens.consultar_prestados(self.e.cnpj, im, a, b))
            except FalhaInterna:
                if a == b:
                    raise
                meio = a + (b - a) // 2
                return ler(a, meio) + ler(meio + timedelta(1), b)
        numeros = [n for a, b in meses(INICIO, hoje()) for d in ler(a, b) if (n := _numero(d)) is not None]
        return max(numeros, default=None)

    def prestados(self, im: str, ultimo: int | None, desde: date, reler: bool) -> int | None:
        """Lê as notas emitidas por faixa de números. Devolve o maior número lido."""
        topo = ultimo
        if topo is None:
            topo, reler, desde = self._maior_numero(im), True, INICIO
            if topo is None:
                return None
        base = topo
        de = topo + 1
        while lote := self._faixa(im, de, de + FAIXA - 1):  # para cima: notas novas
            topo = max([topo] + [n for d in lote if (n := _numero(d)) is not None])
            de += FAIXA
        ate, vazias = base, 0
        while reler and ate > 0 and vazias < 2:  # para baixo: notas do período e cancelamentos
            lote = self._faixa(im, max(1, ate - FAIXA + 1), ate)
            no_periodo = any(d.data_emissao and d.data_emissao.date() >= desde for d in lote)
            vazias = 0 if no_periodo else vazias + 1
            ate -= FAIXA
        return topo

    # --- tomados ------------------------------------------------------------------

    def _tomados(self, ini: date, fim: date, por: str, prestador: str | None) -> None:
        """Divide o período até o dia, porque cada consulta devolve uma nota só."""
        if ini > fim:
            return

        def ler(pagina: int = 1) -> list[DadosNfse]:
            return self.consultar("ConsultarNfseServicoTomado", mensagens.consultar_tomados(
                self.e.cnpj, inicio=ini, fim=fim, por=por, prestador=prestador, pagina=pagina))
        achadas: list[DadosNfse] | None
        try:
            achadas = ler()
        except FalhaInterna:
            if ini < fim:
                achadas = None
            else:  # nem um dia só: pode ser passageiro
                self.dormir(5)
                achadas = ler()
        if achadas == [] or (achadas is not None and ini == fim and len(achadas) == 1):
            return
        if achadas and len(achadas) > 1:  # se o ISSNet corrigir a consulta: lista completa, com páginas
            pagina = 2
            while len(achadas) == FAIXA:
                achadas, pagina = ler(pagina), pagina + 1
            return
        dia = None
        if achadas:
            d = achadas[0]
            dia = d.competencia if por == "competencia" else (d.data_emissao.date() if d.data_emissao else None)
        if dia is not None and ini <= dia <= fim:
            partes = [(ini, dia - timedelta(1)), (dia, dia), (dia + timedelta(1), fim)]
        else:  # o ISSNet às vezes considera o dia vizinho ao da emissão
            meio = ini + (fim - ini) // 2
            partes = [(ini, meio), (meio + timedelta(1), fim)]
        for a, b in partes:
            self._tomados(a, b, por, prestador)

    def _prestadores_conhecidos(self, maximo: int) -> list[str]:
        linhas = self.db.execute(
            select(Nota.prestador_doc, Nota.emitente_doc)
            .where(Nota.empresa_id == self.e.id, Nota.papel == "tomada", Nota.chave.like("5300108%"))
            .order_by(Nota.data_emissao.desc()).limit(1000)).all()
        docs = dict.fromkeys(doc for p, emi in linhas if len(doc := p or emi or "") in (11, 14))
        return list(docs)[:maximo]

    def _numero_tomado(self, prestador: str, numero: int) -> bool:
        return bool(self.consultar("ConsultarNfseServicoTomado", mensagens.consultar_tomados(
            self.e.cnpj, numero=numero, prestador=prestador)))

    def _vizinhas(self, notas: list[tuple[str, int]], vistos: set[tuple[str, int]]) -> None:
        """Notas seguidas do mesmo prestador (duas faturas no mesmo dia): número anterior e seguinte."""
        for prestador, numero in notas:
            for passo in (-1, 1):
                n = numero + passo
                for _ in range(MAX_VIZINHAS):
                    if n < 1 or (prestador, n) in vistos:
                        break
                    vistos.add((prestador, n))
                    if not self._numero_tomado(prestador, n):
                        break
                    n += passo

    def tomados(self, desde: date, *, conferir: bool, completa: bool, primeira: bool) -> None:
        for por in (("emissao", "competencia") if completa else ("emissao",)):
            for ini, fim in meses(desde, hoje()):
                self._tomados(ini, fim, por, None)
        if conferir or completa:
            for prestador in self._prestadores_conhecidos(MAX_PRESTADORES if completa else MAX_PRESTADORES_DIA):
                for ini, fim in meses(desde, hoje()):
                    self._tomados(ini, fim, "emissao", prestador)
        lidas = [(doc, n) for d in self.lidas.values() if d.papel(self.e.cnpj) == "tomada"
                 and (doc := d.prestador_doc or d.emitente_doc) and (n := _numero(d)) is not None]
        vistos = set(lidas)
        if completa:  # relê as que o Contask já tem: o cancelamento vem junto com a nota
            linhas = self.db.execute(select(Nota.prestador_doc, Nota.emitente_doc, Nota.numero).where(
                Nota.empresa_id == self.e.id, Nota.papel == "tomada", Nota.status == "autorizada",
                Nota.chave.like(CHAVE_ISSNET + "%"),
                Nota.data_emissao >= datetime.combine(desde, datetime.min.time()))).all()
            for p, emi, numero in linhas:
                alvo = (p or emi or "", int(numero) if (numero or "").isdigit() else 0)
                if not all(alvo) or alvo in vistos:
                    continue
                vistos.add(alvo)
                if self._numero_tomado(*alvo):
                    lidas.append(alvo)
        if not primeira:  # as que já estavam aqui tiveram as vizinhas conferidas quando chegaram
            novas = {(d.prestador_doc or d.emitente_doc, _numero(d)) for ch, d in self.lidas.items()
                     if ch in self.criadas}
            lidas = [x for x in lidas if x in novas]
        self._vizinhas(lidas, vistos)


def meses(desde: date, ate: date) -> list[tuple[date, date]]:
    """Períodos de no máximo um mês (o ISSNet recusa mais que isso: E135)."""
    saida, ini = [], desde
    while ini <= ate:
        seguinte = (ini.replace(day=1) + timedelta(days=32)).replace(day=1)
        saida.append((ini, min(seguinte - timedelta(1), ate)))
        ini = seguinte
    return saida


# ---------------------------------------------------------------------------
# Uma empresa
# ---------------------------------------------------------------------------

def _mensagem_sem_autorizacao(e: Empresa) -> str:
    quem = "o certificado da contabilidade não tem" if procuracao.por_procuracao(e) else "o certificado não tem"
    return f"O ISSNet do DF informou que {quem} autorização para consultar esta empresa."


def buscar(db: Session, e: Empresa, fabrica: FabricaIssnet, *, pausa: float = 0.4,
           dormir: Callable[[float], None] = time.sleep, deve_parar: Callable[[], bool] = lambda: False) -> IssnetSync:
    """Uma rodada da empresa. Erros do ISSNet ficam gravados na sincronização, sem exceção."""
    s = db.get(IssnetSync, e.id) or marcar(db, e.id)
    ok = acesso(db, e)
    cert = certificado_para(db, e) if ok else None
    # Começa com pendente=False: um pedido feito durante a busca volta a marcar e não se perde
    s.pendente, s.prioridade = False, 0
    if not ok or cert is None or not e.ativa:
        s.situacao = "sem_autorizacao"
        s.ultimo_erro = ("Sem certificado válido para consultar o ISSNet do DF." if ok else
                         "O acesso desta empresa não está confirmado na busca do Ambiente Nacional.")
        db.commit()
        return s
    momento = agora()
    s.situacao, s.ultimo_erro = "buscando", None
    db.commit()

    def vencida(d: datetime | None, prazo: timedelta) -> bool:
        return d is None or momento - _utc(d) >= prazo
    conferir, completa = vencida(s.conferida_em, DIARIA), vencida(s.completa_em, SEMANAL)
    limite = max(INICIO, hoje() - timedelta(days=RELER_DIAS))
    if s.completa_em is None:
        desde = INICIO
    elif completa:
        desde = limite
    else:
        desde = max(INICIO, _utc(s.ultima_busca_em).astimezone(BRASILIA).date() - timedelta(days=FOLGA_DIAS))
    b = None
    try:
        pfx, senha = carregar_pfx(cert)
        with fabrica(pfx, senha) as cli:
            del pfx, senha
            b = Busca(db, e, cli, pausa=pausa, dormir=dormir, deve_parar=deve_parar)
            falha = None
            try:
                b.tomados(desde, conferir=conferir, completa=completa, primeira=s.completa_em is None)
            except FalhaInterna as ex:  # há empresa em que o ISSNet sempre falha nos tomados: os prestados seguem
                falha = ex
            if eh_do_df(e):
                # Depois dos tomados: a nota que a empresa recebeu pode ter trazido a inscrição dela
                achou = False
                for im in inscricoes_candidatas(db, e, s):
                    try:
                        s.ultimo_numero = b.prestados(im, s.ultimo_numero, limite, conferir)
                    except InscricaoInvalida:
                        continue
                    s.inscricao, achou = im, True
                    break
                s.falta_inscricao = not achou
        if falha is not None:
            raise ErroIssnet("O ISSNet não conseguiu responder a consulta das notas recebidas desta empresa (E232). "
                             "O sistema tenta de novo na próxima busca.")
        s.situacao, s.ultima_busca_em = "em_dia", momento
        if conferir:
            s.conferida_em = momento
        if completa:
            s.completa_em = momento
    except Interrompida:
        s.pendente, s.situacao = True, "nunca" if s.ultima_busca_em is None else "em_dia"
    except SemAutorizacao:
        s.situacao, s.ultimo_erro = "sem_autorizacao", _mensagem_sem_autorizacao(e)
    except ErroIssnet as ex:
        s.situacao, s.ultimo_erro = "erro", str(ex)
    if b is not None:
        s.notas_novas = (s.notas_novas or 0) + b.novas
    db.commit()
    barramento.publicar({"tipo": "issnet", "empresa_id": e.id, "escritorio_id": e.escritorio_id})  # atualiza as telas
    log.info("ISSNet, empresa %s: %s, %s nota(s) nova(s) em %s consulta(s)", e.id, s.situacao,
             b.novas if b else 0, b.chamadas if b else 0)
    return s


# ---------------------------------------------------------------------------
# Agendador
# ---------------------------------------------------------------------------

class Agendador:
    """Atende as empresas pendentes, até `trabalhadores` ao mesmo tempo. Quem marca a empresa como pendente é a
    fila do ADN (a cada busca, automática ou pedida); ao subir, entram as que nunca passaram por aqui."""

    def __init__(self, fabrica_sessao: Callable[[], Session], fabrica: FabricaIssnet | None = None, *,
                 pausa: float = 0.4, trabalhadores: int = 3, tick: float = 5.0):
        self._sf, self._fabrica, self._pausa = fabrica_sessao, fabrica or fabrica_padrao, pausa
        self._max, self._tick = trabalhadores, tick
        self._lock = threading.Lock()
        self._rodando: set[int] = set()
        self._parar = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=trabalhadores, thread_name_prefix="issnet")
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        with self._sf() as db:  # interrompidas por um desligamento brusco
            for s in db.scalars(select(IssnetSync).where(IssnetSync.situacao == "buscando")):
                s.situacao, s.pendente = "nunca" if s.ultima_busca_em is None else "em_dia", True
            for empresa_id in db.scalars(select(Empresa.id).where(
                    Empresa.ativa, Empresa.id.not_in(select(IssnetSync.empresa_id)))).all():
                marcar(db, empresa_id)
            db.commit()
        self._thread = threading.Thread(target=self._laco, name="issnet", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _laco(self) -> None:
        while not self._parar.wait(self._tick):
            try:
                self.despachar()
            except Exception:  # noqa: BLE001
                log.exception("Erro no laço do ISSNet")

    def despachar(self) -> int:
        from app.core.escritorios import ids_bloqueados
        novas = 0
        with self._lock, self._sf() as db:
            if len(self._rodando) >= self._max:
                return 0
            bloqueados = ids_bloqueados(db)
            no_limite: dict[int, bool] = {}
            pendentes = db.execute(
                select(IssnetSync, Empresa).join(Empresa, Empresa.id == IssnetSync.empresa_id)
                .where(IssnetSync.pendente, Empresa.ativa)
                .order_by(IssnetSync.prioridade.desc(), IssnetSync.ultima_busca_em.is_not(None),
                          IssnetSync.ultima_busca_em, Empresa.id)).all()
            # Primeira carga: antes as do DF fora do Simples, que só emitem pelo ISSNet
            pendentes.sort(key=lambda x: (-x[0].prioridade, x[0].ultima_busca_em is not None,
                                          not (eh_do_df(x[1]) and not eh_simples(x[1]))))
            for _, e in pendentes:
                if len(self._rodando) >= self._max:
                    break
                if e.id in self._rodando or e.escritorio_id in bloqueados or acesso(db, e) is None:
                    continue  # sem resposta do ADN ainda: espera a busca dele terminar
                if e.escritorio_id not in no_limite:
                    no_limite[e.escritorio_id] = limite_atingido(db, e.escritorio_id)
                if no_limite[e.escritorio_id]:
                    continue
                self._rodando.add(e.id)
                novas += 1
                self._pool.submit(self._executar, e.id)
        return novas

    def _executar(self, empresa_id: int) -> None:
        try:
            with self._sf() as db:
                e = db.get(Empresa, empresa_id)
                if e is not None:
                    buscar(db, e, self._fabrica, pausa=self._pausa, dormir=lambda t: self._parar.wait(t),
                           deve_parar=self._parar.is_set)
        except Exception:  # noqa: BLE001
            log.exception("Falha na busca do ISSNet da empresa %s", empresa_id)
            with self._sf() as db:
                s = db.get(IssnetSync, empresa_id)
                if s is not None:
                    s.situacao, s.ultimo_erro = "erro", "Falha inesperada. A próxima busca tenta de novo."
                    db.commit()
        finally:
            with self._lock:
                self._rodando.discard(empresa_id)
