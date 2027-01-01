"""Captura de NF-e de entrada pela Distribuição DF-e da SEFAZ, com Ciência da Operação automática.

Fluxo por empresa (só com `empresa.captura_nfe` ligada):
1. Respeita o relógio da SEFAZ: nada antes de `nfe_sync.proxima_consulta_em` (1 hora depois de 137/656).
2. Percorre a fila a partir do ultNSU salvo. Em cada página: grava os arquivos, depois banco + NSU numa
   transação (se algo falhar, o NSU não avança e a página é refeita).
3. Resumo novo de nota autorizada: registra a Ciência da Operação (210210, não conclusiva). O XML completo
   chega sozinho como documento novo na fila, numa consulta seguinte.
4. Situação recalculada pela chave a partir dos eventos.

Segurança: só ficam notas cujo destinatário é a própria empresa ou outra empresa do mesmo escritório
(notas que chegam pelo autXML do escritório). O resto é descartado.
"""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.certificados import carregar_pfx, situacao_validade
from app.core.config import config
from app.models import Certificado, Empresa, NfeEntrada, NfeEvento, NfeSync
from app.sefaz import nfe
from app.sefaz.distribuicao import (
    CIENCIA, ClienteSefaz, ConsumoIndevido, DocZip, ErroCertificadoSefaz, ErroSefaz, ErroTemporarioSefaz,
    ESPERA_SEM_DOCUMENTOS,
)

log = logging.getLogger("contask.entradas")

FabricaSefaz = Callable[[bytes, str], ClienteSefaz]
MAX_PAGINAS = 40  # 50 documentos por página: até 2.000 por rodada
MAX_TENTATIVAS_CIENCIA = 3
# Consulta pela chave (consChNFe): no máximo 20 por hora por CNPJ; a 21ª dá 656 e bloqueia o CNPJ por 1 hora,
# inclusive a distribuição por NSU (NT 2014.002, 3.11.4.2)
LIMITE_CHAVES_HORA = 20
# Rejeições da ciência que não adianta repetir (prazo, nota inexistente, cancelada, denegada...)
CIENCIA_DEFINITIVA = {"217", "218", "236", "573", "580", "596", "650", "651"}


def agora() -> datetime:
    return datetime.now(timezone.utc)


def _utc(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


@dataclass
class Resultado:
    situacao: str
    notas_novas: int = 0
    xmls_completos: int = 0
    eventos: int = 0
    ciencias: int = 0
    descartados: int = 0
    mensagem: str | None = None
    erros: list[str] = field(default_factory=list)


def certificado_para(db: Session, e: Empresa) -> Certificado | None:
    """Certificado com a mesma raiz de CNPJ da empresa (a SEFAZ não aceita procuração)."""
    raiz = e.cnpj[:8]
    if e.certificado_id:
        proprio = db.get(Certificado, e.certificado_id)
        if proprio and proprio.titular_doc[:8] == raiz and situacao_validade(proprio.validade) != "vencido":
            return proprio
    candidatos = db.scalars(select(Certificado).where(Certificado.escritorio_id == e.escritorio_id,
                                                      Certificado.tipo == "e-CNPJ")).all()
    validos = [c for c in candidatos if c.titular_doc[:8] == raiz and situacao_validade(c.validade) != "vencido"]
    return max(validos, key=lambda c: _utc(c.validade), default=None)


def _gravar(caminho: Path, dados: bytes) -> str:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    tmp.write_bytes(dados)
    os.replace(tmp, caminho)
    return caminho.relative_to(config().dados_dir).as_posix()


def _pasta(empresa: Empresa) -> Path:
    return config().dados_dir / "empresas" / empresa.cnpj / "nfe"


def _sync(db: Session, empresa_id: int) -> NfeSync:
    s = db.get(NfeSync, empresa_id)
    if s is None:
        s = NfeSync(empresa_id=empresa_id, ultimo_nsu=0, situacao="nunca")
        db.add(s)
        db.flush()
    return s


def recalcular(db: Session, empresa_id: int, chaves: set[str]) -> None:
    for chave in chaves:
        n = db.scalar(select(NfeEntrada).where(NfeEntrada.empresa_id == empresa_id, NfeEntrada.chave == chave))
        if n is None:
            continue
        codigos = list(db.scalars(select(NfeEvento.codigo).where(NfeEvento.empresa_id == empresa_id,
                                                                 NfeEvento.chave == chave).order_by(NfeEvento.id)))
        n.situacao = nfe.situacao(n.situacao_resumo, codigos)
        n.manifestacao = nfe.manifestacao(codigos)


def _aplicar_nota(n: NfeEntrada, d: nfe.NotaEntrada) -> None:
    for campo in ("emitente_doc", "emitente_nome", "emitente_ie", "emitente_uf", "destinatario_doc", "numero", "serie",
                  "modelo", "natureza", "tipo_operacao", "data_emissao", "valor_total", "valor_produtos", "valor_icms",
                  "valor_icms_st", "valor_ipi", "valor_frete", "valor_desconto", "valor_ibs", "valor_cbs", "protocolo",
                  "autorizada_em"):
        valor = getattr(d, campo)
        if valor is not None:
            setattr(n, campo, valor)
    if d.situacao_resumo:
        n.situacao_resumo = d.situacao_resumo


def processar_documento(db: Session, empresa: Empresa, doc: DocZip, chaves: dict[int, set[str]], r: Resultado) -> None:
    try:
        lido = nfe.ler(doc.xml)
    except nfe.XmlNfeInvalido as e:
        r.erros.append(f"NSU {doc.nsu}: {e}")
        return
    if isinstance(lido, nfe.EventoEntrada):
        _gravar_evento(db, empresa, lido, doc, chaves, r)
        return
    dono = empresa
    if lido.completa and lido.destinatario_doc and lido.destinatario_doc != empresa.cnpj:
        # Chegou pelo autXML: só fica se o destinatário for empresa deste escritório
        dono = db.scalar(select(Empresa).where(Empresa.escritorio_id == empresa.escritorio_id,
                                               Empresa.cnpj == lido.destinatario_doc))
        if dono is None:
            r.descartados += 1
            return
    n = db.scalar(select(NfeEntrada).where(NfeEntrada.empresa_id == dono.id, NfeEntrada.chave == lido.chave))
    if n is None:
        n = NfeEntrada(empresa_id=dono.id, chave=lido.chave, completa=False, situacao="autorizada",
                       ciencia_tentativas=0)
        db.add(n)
        r.notas_novas += 1
    _aplicar_nota(n, lido)
    n.nsu = doc.nsu or n.nsu
    if lido.completa:
        n.xml_path = _gravar(_pasta(dono) / f"{lido.chave}.xml", doc.xml)
        if not n.completa:
            r.xmls_completos += 1
        n.completa = True
    else:
        n.resumo_path = _gravar(_pasta(dono) / "resumos" / f"{lido.chave}.xml", doc.xml)
    db.flush()
    chaves.setdefault(dono.id, set()).add(lido.chave)


def _gravar_evento(db: Session, empresa: Empresa, ev: nfe.EventoEntrada, doc: DocZip | None,
                   chaves: dict[int, set[str]], r: Resultado, origem: str = "sefaz") -> None:
    existe = db.scalar(select(NfeEvento).where(NfeEvento.empresa_id == empresa.id, NfeEvento.chave == ev.chave,
                                               NfeEvento.codigo == ev.codigo, NfeEvento.sequencia == ev.sequencia))
    if existe is None:
        existe = NfeEvento(empresa_id=empresa.id, chave=ev.chave, codigo=ev.codigo, sequencia=ev.sequencia,
                           origem=origem)
        db.add(existe)
        r.eventos += 1
    existe.descricao = (ev.descricao or "")[:100]
    existe.data_evento, existe.autor_doc = ev.data_evento, ev.autor_doc
    existe.protocolo = ev.protocolo or existe.protocolo
    if doc is not None:
        existe.nsu = doc.nsu or existe.nsu
        existe.xml_path = _gravar(_pasta(empresa) / "eventos" / f"{ev.chave}-{ev.codigo}-{ev.sequencia}.xml", doc.xml)
    db.flush()
    chaves.setdefault(empresa.id, set()).add(ev.chave)


@dataclass
class ResultadoImportacao:
    notas_novas: int = 0
    completadas: int = 0  # já havia o resumo; o XML importado completou a nota
    duplicadas: int = 0
    eventos_novos: int = 0
    sem_empresa: int = 0  # destinatária não é empresa do escritório
    sem_autorizacao: int = 0
    nao_nfe: int = 0
    por_empresa: dict[int, int] = field(default_factory=dict)  # empresa_id -> notas novas
    saidas_novas: int = 0  # NF-e emitidas pela própria empresa (app.nfe.saidas)
    por_empresa_saidas: dict[int, int] = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)


def importar_nfe(db: Session, por_cnpj: dict[str, list[Empresa]], xmls: list[tuple[str, bytes]]) -> ResultadoImportacao:
    """Parte NF-e do envio único de XML (app.fiscal.importacao): cada NF-e autorizada vai para a empresa do escritório
    que é a destinatária. São as notas anteriores à captura, que a SEFAZ não entrega pela fila. Não registra ciência
    nem manifestação: quem tem o XML já tem a nota. Não faz commit."""
    r = ResultadoImportacao()
    tocadas: dict[int, set[str]] = {}
    eventos: list[tuple[nfe.EventoEntrada, bytes]] = []
    for nome, dados in xmls:
        nome = Path(nome).name
        try:
            lido = nfe.ler(dados)
        except nfe.XmlNfeInvalido:
            r.nao_nfe += 1
            continue
        if isinstance(lido, nfe.EventoEntrada):
            eventos.append((lido, dados))
            continue
        if not lido.completa:
            r.nao_nfe += 1  # resumo solto não serve: a captura traz e completa sozinha
            continue
        if not lido.protocolo:
            r.sem_autorizacao += 1
            r.avisos.append(f"{nome}: NF-e sem o protocolo de autorização (envie o XML autorizado, nfeProc).")
            continue
        # Emitida pela empresa do escritório: vai para as NF-e de saída (não é entrada dela)
        from app.nfe import saidas
        emitentes = [e for e in por_cnpj.get(lido.emitente_doc or "", [])]
        for empresa in emitentes:
            estado = saidas.gravar(db, empresa, lido, dados)
            if estado == "duplicada":
                r.duplicadas += 1
            elif estado == "nova":
                r.saidas_novas += 1
                r.por_empresa_saidas[empresa.id] = r.por_empresa_saidas.get(empresa.id, 0) + 1
            else:
                r.completadas += 1
        donos = [e for e in por_cnpj.get(lido.destinatario_doc or "", []) if e not in emitentes]
        if not donos:
            if not emitentes:
                r.sem_empresa += 1
            continue
        for empresa in donos:
            n = db.scalar(select(NfeEntrada).where(NfeEntrada.empresa_id == empresa.id, NfeEntrada.chave == lido.chave))
            if n is not None and n.completa:
                r.duplicadas += 1
                continue
            if n is None:
                n = NfeEntrada(empresa_id=empresa.id, chave=lido.chave, completa=False, situacao="autorizada",
                               ciencia_tentativas=0, origem="importada")
                db.add(n)
                r.notas_novas += 1
                r.por_empresa[empresa.id] = r.por_empresa.get(empresa.id, 0) + 1
            else:
                r.completadas += 1
            _aplicar_nota(n, lido)
            n.xml_path = _gravar(_pasta(empresa) / f"{lido.chave}.xml", dados)
            n.completa = True
            db.flush()
            tocadas.setdefault(empresa.id, set()).add(lido.chave)
    # Eventos (cancelamento, manifestação...) só valem para notas que a empresa já tem
    r_ev = Resultado(situacao="")
    empresas = {e.id: e for es in por_cnpj.values() for e in es}
    for ev, dados in eventos:
        alvos = db.scalars(select(NfeEntrada.empresa_id).where(NfeEntrada.chave == ev.chave,
                                                                NfeEntrada.empresa_id.in_(list(empresas)))).all()
        from app.nfe import saidas
        de_saida = saidas.aplicar_evento(db, list(empresas), ev, dados)
        if de_saida:
            r.eventos_novos += 1
        if not alvos:
            if not de_saida:
                r.sem_empresa += 1
            continue
        for empresa_id in alvos:
            _gravar_evento(db, empresas[empresa_id], ev, DocZip(nsu=None, schema="", xml=dados), {}, r_ev,
                           origem="importacao")
            tocadas.setdefault(empresa_id, set()).add(ev.chave)
    r.eventos_novos += r_ev.eventos
    for empresa_id, chaves in tocadas.items():
        recalcular(db, empresa_id, chaves)
    return r


def registrar_ciencias(db: Session, empresa: Empresa, cli: ClienteSefaz, r: Resultado,
                       momento: Callable[[], datetime] = agora) -> None:
    """Ciência da Operação nas notas novas que ainda estão só com o resumo."""
    pendentes = db.scalars(select(NfeEntrada).where(
        NfeEntrada.empresa_id == empresa.id, NfeEntrada.completa.is_(False), NfeEntrada.ciencia_em.is_(None),
        NfeEntrada.situacao == "autorizada", NfeEntrada.ciencia_tentativas < MAX_TENTATIVAS_CIENCIA,
        NfeEntrada.manifestacao.is_(None),
    ).order_by(NfeEntrada.id)).all()
    for n in pendentes:
        n.ciencia_tentativas += 1
        try:
            ret = cli.ciencia(doc=empresa.cnpj, chave=n.chave)
        except ErroTemporarioSefaz as e:
            n.ciencia_erro = str(e)
            db.commit()
            break  # SEFAZ fora: tenta de novo na próxima rodada
        except ErroSefaz as e:
            n.ciencia_erro = str(e)
            db.commit()
            continue
        if ret.ok:
            n.ciencia_em, n.ciencia_protocolo, n.ciencia_erro = momento(), ret.protocolo, None
            ev = nfe.EventoEntrada(chave=n.chave, codigo=CIENCIA, descricao="Ciência da Operação", sequencia=1,
                                   data_evento=momento(), autor_doc=empresa.cnpj, protocolo=ret.protocolo)
            _gravar_evento(db, empresa, ev, None, {}, r, origem="contask")
            recalcular(db, empresa.id, {n.chave})
            r.ciencias += 1
        else:
            n.ciencia_erro = f"{ret.c_stat} - {ret.motivo}"
            if ret.c_stat in CIENCIA_DEFINITIVA:
                n.ciencia_tentativas = MAX_TENTATIVAS_CIENCIA
        db.commit()


@dataclass
class ResultadoManifestacao:
    ok: bool
    mensagem: str
    protocolo: str | None = None


def manifestar(db: Session, empresa: Empresa, nota: NfeEntrada, tipo: str, fabrica: FabricaSefaz, *,
               justificativa: str | None = None, momento: Callable[[], datetime] = agora) -> ResultadoManifestacao:
    """Manifestação conclusiva (210200, 210220, 210240) pedida pela pessoa na tela. Na conta de demonstração nada
    sai do servidor: o evento é simulado."""
    from app.core.demonstracao import eh_demonstracao
    if nota.situacao != "autorizada":
        return ResultadoManifestacao(False, "Só nota autorizada recebe manifestação.")
    if nota.manifestacao == tipo:
        return ResultadoManifestacao(True, "Essa manifestação já estava registrada.")
    descricao = nfe.DESCRICOES[tipo]
    if eh_demonstracao(db, empresa.escritorio_id):
        protocolo, xml = f"DEMO{int(momento().timestamp())}", None
    else:
        cert = certificado_para(db, empresa)
        if cert is None:
            return ResultadoManifestacao(False, "Sem certificado e-CNPJ da própria empresa.")
        pfx, senha = carregar_pfx(cert)
        try:
            with fabrica(pfx, senha) as cli:
                ret = cli.manifestar(doc=empresa.cnpj, chave=nota.chave, tipo=tipo, justificativa=justificativa)
        except (ErroSefaz, ValueError) as e:
            return ResultadoManifestacao(False, str(e))
        finally:
            pfx = senha = None  # noqa: F841
        if not ret.ok:
            return ResultadoManifestacao(False, f"A SEFAZ recusou: {ret.c_stat} - {ret.motivo}")
        protocolo, xml = ret.protocolo, ret.xml
    ev = nfe.EventoEntrada(chave=nota.chave, codigo=tipo, descricao=descricao, sequencia=1, data_evento=momento(),
                           autor_doc=empresa.cnpj, protocolo=protocolo)
    doc = DocZip(nsu=None, schema="retEvento", xml=xml) if xml else None
    _gravar_evento(db, empresa, ev, doc, {}, Resultado(situacao=""), origem="contask")
    recalcular(db, empresa.id, {nota.chave})
    db.commit()
    return ResultadoManifestacao(True, f"{descricao} registrada.", protocolo)


def buscar_por_chave(db: Session, empresa: Empresa, fabrica: FabricaSefaz, chaves: list[str], *,
                     momento: Callable[[], datetime] = agora, limite: int = LIMITE_CHAVES_HORA) -> Resultado:
    """Busca notas pontuais pela chave: as anteriores ao primeiro uso da distribuição (a SEFAZ não gera NSU
    retroativo para quem ficou mais de 60 dias sem consultar, NT 2014.002 item 3.4). Registra a ciência e busca de
    novo para trazer o XML completo. Usa no máximo `limite` consultas, abaixo do limite de 20 por hora."""
    sync = _sync(db, empresa.id)
    from app.core.demonstracao import eh_demonstracao
    if eh_demonstracao(db, empresa.escritorio_id):
        return Resultado(situacao=sync.situacao, mensagem="Conta de demonstração: nada é consultado na SEFAZ.")
    r = Resultado(situacao=sync.situacao)
    proxima = _utc(sync.proxima_consulta_em)
    if sync.situacao == "bloqueada" and proxima and proxima > momento():
        r.mensagem = "A SEFAZ bloqueou este CNPJ por 1 hora. Tente depois."
        return r
    cert = certificado_para(db, empresa)
    if cert is None:
        r.mensagem = "Sem certificado e-CNPJ da própria empresa."
        return r
    chaves = list(dict.fromkeys(c for c in chaves if len(c) == 44 and c.isdigit()))
    pfx, senha = carregar_pfx(cert)
    usadas = 0

    def consultar(chave: str) -> None:
        nonlocal usadas
        usadas += 1
        ret = cli.distribuicao(uf=empresa.uf or "DF", doc=empresa.cnpj, chave=chave)
        mapa: dict[int, set[str]] = {}
        for doc in ret.documentos:
            processar_documento(db, empresa, doc, mapa, r)
        for empresa_id, ch in mapa.items():
            recalcular(db, empresa_id, ch)
        db.commit()

    try:
        with fabrica(pfx, senha) as cli:
            for chave in chaves:
                if usadas >= limite:
                    break
                try:
                    consultar(chave)
                except ConsumoIndevido:
                    raise
                except ErroSefaz as e:
                    r.erros.append(f"{chave}: {e}")
            registrar_ciencias(db, empresa, cli, r, momento)
            # Depois da ciência, a mesma consulta pela chave já devolve o XML completo
            for chave in chaves:
                if usadas >= limite:
                    break
                n = db.scalar(select(NfeEntrada).where(NfeEntrada.empresa_id == empresa.id, NfeEntrada.chave == chave))
                if n is not None and not n.completa and n.ciencia_em is not None:
                    try:
                        consultar(chave)
                    except ConsumoIndevido:
                        raise
                    except ErroSefaz as e:
                        r.erros.append(f"{chave}: {e}")
    except ConsumoIndevido:
        db.rollback()
        sync.situacao, sync.proxima_consulta_em = "bloqueada", momento() + ESPERA_SEM_DOCUMENTOS
        sync.ultimo_erro = "A SEFAZ bloqueou as consultas deste CNPJ por 1 hora (limite de consultas por chave)."
        db.commit()
        r.mensagem = sync.ultimo_erro
    finally:
        pfx = senha = None  # noqa: F841
    r.situacao = sync.situacao
    return r


def capturar(db: Session, empresa: Empresa, fabrica: FabricaSefaz, *, ambiente: int = 1,
             momento: Callable[[], datetime] = agora) -> Resultado:
    """Uma rodada de captura da empresa. Nunca consulta a SEFAZ antes da hora permitida."""
    sync = _sync(db, empresa.id)
    if not empresa.captura_nfe or not empresa.ativa:
        return Resultado(situacao=sync.situacao, mensagem="Captura desligada.")
    from app.core.demonstracao import eh_demonstracao
    if eh_demonstracao(db, empresa.escritorio_id):
        return Resultado(situacao=sync.situacao, mensagem="Conta de demonstração: nada é consultado na SEFAZ.")
    proxima = _utc(sync.proxima_consulta_em)
    if proxima and proxima > momento():
        return Resultado(situacao=sync.situacao, mensagem="Aguardando o intervalo da SEFAZ.")
    cert = certificado_para(db, empresa)
    if cert is None:
        sync.situacao = "sem_certificado"
        sync.ultimo_erro = ("A SEFAZ só entrega as notas com um certificado e-CNPJ da própria empresa (mesma raiz "
                            "de CNPJ). Procuração não vale para esse serviço.")
        db.commit()
        return Resultado(situacao=sync.situacao, mensagem=sync.ultimo_erro)
    pfx, senha = carregar_pfx(cert)
    ja_bloqueada = sync.situacao == "bloqueada"
    r = Resultado(situacao="buscando")
    sync.situacao, sync.ultima_consulta_em, sync.ultimo_erro = "buscando", momento(), None
    db.commit()
    try:
        with fabrica(pfx, senha) as cli:
            for _ in range(MAX_PAGINAS):
                ret = cli.distribuicao(uf=empresa.uf or "DF", doc=empresa.cnpj, ult_nsu=sync.ultimo_nsu)
                chaves: dict[int, set[str]] = {}
                for doc in sorted(ret.documentos, key=lambda d: d.nsu or 0):
                    processar_documento(db, empresa, doc, chaves, r)
                for empresa_id, ch in chaves.items():
                    recalcular(db, empresa_id, ch)
                sync.ultimo_nsu = max(sync.ultimo_nsu, ret.ult_nsu)
                db.commit()
                if ret.fim:
                    sync.proxima_consulta_em = momento() + ESPERA_SEM_DOCUMENTOS
                    break
            registrar_ciencias(db, empresa, cli, r, momento)
        sync.situacao = "em_dia"
    except ConsumoIndevido as e:
        db.rollback()
        # Espera só a 1 hora que a SEFAZ pede (decisão de 27/12/2026), também depois de 656 seguidos: tentar antes
        # disso zera o relógio do CNPJ.
        sync.situacao, sync.proxima_consulta_em = "bloqueada", momento() + ESPERA_SEM_DOCUMENTOS
        sync.ultimo_erro = (
            "A SEFAZ bloqueou as consultas deste CNPJ de novo: outro sistema de captura parece consultar a mesma "
            "empresa a cada hora, e os dois dividem o mesmo limite. Nova tentativa em 1 hora. Para a captura "
            "funcionar, desligue a captura de NF-e no outro sistema."
            if ja_bloqueada else
            "A SEFAZ pediu 1 hora de intervalo para este CNPJ (consumo indevido). Se a empresa usa outro sistema "
            "de captura, os dois dividem esse limite.")
        log.info("empresa %s: 656 (último NSU informado pela SEFAZ: %s)", empresa.id, e.ult_nsu)
    except ErroCertificadoSefaz as e:
        db.rollback()
        sync.situacao, sync.ultimo_erro = "sem_certificado", str(e)
    except ErroSefaz as e:
        db.rollback()
        sync.situacao, sync.ultimo_erro = "erro", str(e)
    finally:
        pfx = senha = None  # noqa: F841
    r.situacao = sync.situacao
    r.mensagem = sync.ultimo_erro
    db.commit()
    return r


def fabrica_padrao(ambiente: int) -> FabricaSefaz:
    return lambda pfx, senha: ClienteSefaz(ambiente=ambiente, pfx=pfx, senha=senha)


class Agendador:
    """Thread que roda a captura das empresas com `captura_nfe`, uma por vez, a cada `intervalo_min` minutos.
    Cada empresa só consulta a SEFAZ quando o relógio dela permite (`nfe_sync.proxima_consulta_em`)."""

    def __init__(self, fabrica_sessao: Callable[[], Session], fabrica: FabricaSefaz, *, intervalo_min: int = 10):
        self._sf = fabrica_sessao
        self._fabrica = fabrica
        self._intervalo = intervalo_min * 60
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._laco, name="entradas", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def rodada(self) -> int:
        with self._sf() as db:
            ids = list(db.scalars(select(Empresa.id).where(Empresa.captura_nfe.is_(True), Empresa.ativa.is_(True))))
        feitas = 0
        for empresa_id in ids:
            if self._parar.is_set():
                break
            try:
                with self._sf() as db:
                    e = db.get(Empresa, empresa_id)
                    if e is not None:
                        capturar(db, e, self._fabrica)
                        feitas += 1
            except Exception:  # noqa: BLE001
                log.exception("Falha na captura de notas de entrada da empresa %s", empresa_id)
        return feitas

    def _laco(self) -> None:
        if self._parar.wait(60):
            return
        while not self._parar.is_set():
            self.rodada()
            self._parar.wait(self._intervalo)
