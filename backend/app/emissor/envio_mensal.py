"""Envio mensal dos XMLs: no dia 1º, um e-mail com o ZIP das NFS-e do mês anterior (em geral, para o contador).

Regras:
- Entra toda NFS-e de produção da empresa com data de emissão no mês (horário de Brasília): as emitidas pelo
  Contask e as prestadas que vieram do ADN (emitidas fora do Contask). Notas de homologação não entram.
- Canceladas vão em pasta própria, com o XML do evento de cancelamento. Cancelamentos feitos no mês de notas
  de meses anteriores também vão (pasta eventos/), para o contador acertar a escrita.
- Mês sem nota: o e-mail sai do mesmo jeito, avisando que não houve emissão.
- Ao ligar o envio, o mês anterior conta como já coberto: o primeiro envio automático é o do mês corrente,
  no dia 1º seguinte. Meses passados saem pelo botão "Enviar agora".
- Falha no envio: tenta de novo nas próximas verificações (a cada 10 minutos), até 5 vezes no mês da vez.
"""
from __future__ import annotations

import csv
import html
import io
import logging
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import email as email_sistema
from app.core.config import config
from app.emissor.dps import PRODUCAO
from app.emissor.envio_email import ErroEnvio, destinatarios
from app.models import Empresa, EnvioMensal, EnvioMensalLog, Nota, NotaEmitida

log = logging.getLogger("contask.envio_mensal")

BRASILIA = timezone(timedelta(hours=-3))
MAX_TENTATIVAS = 5
TAMANHO_PARTE = 15 * 1024 * 1024  # o anexo cresce ~33% no e-mail; a Hostinger aceita até 35 MB por mensagem
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]


def hoje() -> date:
    return datetime.now(BRASILIA).date()


def mes_anterior(d: date) -> str:
    p = d.replace(day=1) - timedelta(days=1)
    return f"{p.year:04d}-{p.month:02d}"


def validar_mes(mes: str, dia: date | None = None) -> tuple[int, int]:
    try:
        ano, m = (int(x) for x in mes.split("-"))
        date(ano, m, 1)
    except (ValueError, TypeError):
        raise ErroEnvio("Mês inválido: use aaaa-mm (ex.: 2026-11).") from None
    ref = dia or hoje()
    if (ano, m) > (ref.year, ref.month):
        raise ErroEnvio("Esse mês ainda não começou.")
    return ano, m


def _brasilia(dt: datetime | None, sem_fuso_e_utc: bool) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc if sem_fuso_e_utc else BRASILIA)
    return dt.astimezone(BRASILIA)


@dataclass
class Item:
    numero: str
    emissao: datetime | None
    competencia: date | None
    tomador_doc: str
    tomador_nome: str
    valor: Decimal | None
    iss: Decimal | None
    situacao: str
    chave: str
    origem: str
    arquivos: list[tuple[str, bytes]] = field(default_factory=list)


@dataclass
class Pacote:
    mes: str
    itens: list[Item]
    eventos: list[tuple[str, bytes]]  # cancelamentos no mês de notas de meses anteriores

    @property
    def autorizadas(self) -> list[Item]:
        return [i for i in self.itens if i.situacao == "autorizada"]

    @property
    def canceladas(self) -> list[Item]:
        return [i for i in self.itens if i.situacao == "cancelada"]

    @property
    def total(self) -> Decimal:
        return sum((i.valor or Decimal("0") for i in self.autorizadas), Decimal("0"))


def _ler(rel: str | None) -> bytes | None:
    if not rel:
        return None
    p = config().dados_dir / rel
    return p.read_bytes() if p.is_file() else None


def montar(db: Session, e: Empresa, mes: str, dia: date | None = None) -> Pacote:
    ano, m = validar_mes(mes, dia)
    inicio = datetime(ano, m, 1, tzinfo=BRASILIA)
    fim = datetime(ano + (m == 12), m % 12 + 1, 1, tzinfo=BRASILIA)
    no_mes = lambda dt: dt is not None and inicio <= dt < fim  # noqa: E731
    # Filtro largo no banco (datas sem fuso), o exato em Python
    largo_ini = datetime.combine(inicio.date() - timedelta(days=1), time.min)
    itens: list[Item] = []
    eventos: list[tuple[str, bytes]] = []
    chaves: set[str] = set()
    stmt = select(NotaEmitida).where(NotaEmitida.empresa_id == e.id, NotaEmitida.ambiente == PRODUCAO,
                                     NotaEmitida.situacao.in_(("autorizada", "cancelada")))
    for n in db.scalars(stmt):
        if n.chave:
            chaves.add(n.chave)
        emissao = _brasilia(n.autorizado_em or n.criado_em, True)
        if not no_mes(emissao):
            cancelada_em = _brasilia(n.cancelado_em, True)
            ev = _ler(n.xml_cancelamento_path)
            if n.situacao == "cancelada" and no_mes(cancelada_em) and ev:
                eventos.append((f"eventos/Cancelamento_NFSe_{n.numero_nfse or ''}_{n.chave}.xml", ev))
            continue
        xml = _ler(n.xml_nfse_path)
        if xml is None:
            continue
        pasta = "canceladas" if n.situacao == "cancelada" else "autorizadas"
        nome = f"NFSe_{n.numero_nfse or n.numero}_{n.chave}"
        arq = [(f"{pasta}/{nome}.xml", xml)]
        ev = _ler(n.xml_cancelamento_path)
        if n.situacao == "cancelada" and ev:
            arq.append((f"{pasta}/{nome}_cancelamento.xml", ev))
        t = n.tomador or {}
        itens.append(Item(numero=n.numero_nfse or "", emissao=emissao, competencia=n.competencia,
                          tomador_doc=t.get("documento") or "", tomador_nome=t.get("nome") or "",
                          valor=n.valor_servico, iss=n.valor_iss, situacao=n.situacao, chave=n.chave or "",
                          origem="Contask", arquivos=arq))
    stmt = select(Nota).where(Nota.empresa_id == e.id, Nota.papel == "prestada", Nota.data_emissao >= largo_ini,
                              Nota.data_emissao < datetime.combine(fim.date() + timedelta(days=1), time.min))
    for n in db.scalars(stmt):
        if n.chave in chaves or not no_mes(_brasilia(n.data_emissao, False)):
            continue
        xml = _ler(n.xml_path)
        if xml is None:
            continue
        situacao = "cancelada" if n.status == "cancelada" else "autorizada"
        pasta = "canceladas" if situacao == "cancelada" else "autorizadas"
        itens.append(Item(numero=n.numero or "", emissao=_brasilia(n.data_emissao, False), competencia=n.competencia,
                          tomador_doc=n.tomador_doc or "", tomador_nome=n.tomador_nome or "", valor=n.valor_servico,
                          iss=n.valor_iss, situacao=situacao, chave=n.chave, origem="Emitida fora do Contask",
                          arquivos=[(f"{pasta}/NFSe_{n.numero or ''}_{n.chave}.xml", xml)]))
    itens.sort(key=lambda i: (i.emissao or inicio, i.numero))
    return Pacote(mes=mes, itens=itens, eventos=eventos)


def _moeda(v: Decimal | None) -> str:
    if v is None:
        return ""
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def resumo_csv(p: Pacote) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Número", "Emissão", "Competência", "CPF/CNPJ do tomador", "Tomador", "Valor do serviço",
                "Valor do ISS", "Situação", "Chave de acesso", "Origem"])
    for i in p.itens:
        w.writerow([i.numero, i.emissao.strftime("%d/%m/%Y") if i.emissao else "",
                    i.competencia.strftime("%d/%m/%Y") if i.competencia else "", i.tomador_doc, i.tomador_nome,
                    _moeda(i.valor), _moeda(i.iss), i.situacao, i.chave, i.origem])
    return buf.getvalue().encode("utf-8-sig")


def zips(p: Pacote, base: str) -> list[tuple[str, bytes]]:
    """Um ZIP, ou vários (partes) quando passa do tamanho de um anexo. O resumo vai na primeira parte."""
    arquivos = [a for i in p.itens for a in i.arquivos] + p.eventos
    partes: list[list[tuple[str, bytes]]] = [[("resumo.csv", resumo_csv(p))]]
    tamanho = len(partes[0][0][1])
    for nome, conteudo in arquivos:
        if tamanho + len(conteudo) > TAMANHO_PARTE and len(partes[-1]) > 0:
            partes.append([])
            tamanho = 0
        partes[-1].append((nome, conteudo))
        tamanho += len(conteudo)
    saida = []
    for n, parte in enumerate(partes, 1):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for nome, conteudo in parte:
                z.writestr(nome, conteudo)
        sufixo = f"_parte{n}" if len(partes) > 1 else ""
        saida.append((f"{base}{sufixo}.zip", buf.getvalue()))
    return saida


def _texto(e: Empresa, p: Pacote, parte: int, partes: int) -> tuple[str, str, str]:
    ano, m = (int(x) for x in p.mes.split("-"))
    mes_ext = f"{MESES[m - 1]} de {ano}"
    nome = e.razao_social
    assunto = f"XMLs das NFS-e de {m:02d}/{ano} - {nome}" + (f" (parte {parte} de {partes})" if partes > 1 else "")
    doc = f"{e.cnpj[:2]}.{e.cnpj[2:5]}.{e.cnpj[5:8]}/{e.cnpj[8:12]}-{e.cnpj[12:]}" if len(e.cnpj) == 14 else e.cnpj
    if p.itens:
        resumo = [f"Notas autorizadas: {len(p.autorizadas)} (valor total R$ {_moeda(p.total)})",
                  f"Notas canceladas: {len(p.canceladas)}"]
        if p.eventos:
            resumo.append(f"Cancelamentos de notas de meses anteriores: {len(p.eventos)}")
        abertura = f"Seguem os XMLs das NFS-e emitidas por {nome} (CNPJ {doc}) em {mes_ext}."
        rodape = ("Em anexo: o ZIP com os XMLs (pastas autorizadas e canceladas) e o resumo.csv com a lista das notas."
                  + (" O arquivo foi dividido em partes por causa do tamanho." if partes > 1 else ""))
    else:
        resumo = []
        abertura = f"Não houve NFS-e emitida por {nome} (CNPJ {doc}) em {mes_ext}."
        rodape = "Em anexo: o resumo.csv (vazio), para conferência."
    texto = "\n".join(["Olá,", "", abertura, ""] + resumo + ["", rodape, "",
                       "Envio automático do Contask NF, configurado pela empresa."])
    esc = html.escape
    lista = "".join(f"<li>{esc(r)}</li>" for r in resumo)
    corpo = (f'<div style="font-family:Arial,sans-serif;font-size:14px;color:#111"><p>Olá,</p><p>{esc(abertura)}</p>'
             + (f"<ul>{lista}</ul>" if lista else "")
             + f'<p style="color:#555">{esc(rodape)}</p>'
             f'<p style="color:#888;font-size:12px">Envio automático do Contask NF, configurado pela empresa.</p></div>')
    return assunto, texto, corpo


def enviar_mes(db: Session, e: Empresa, para: str, mes: str, *, automatico: bool,
               usuario_id: int | None = None, dia: date | None = None) -> EnvioMensalLog:
    """Monta e envia. O resultado fica no histórico; erro sobe como ErroEnvio."""
    if not email_sistema.configurado():
        raise ErroEnvio("O e-mail do sistema ainda não está configurado no servidor. Fale com o suporte.", 503)
    lista = destinatarios(para)
    p = montar(db, e, mes, dia)
    anexos = zips(p, f"NFS-e_{e.cnpj}_{mes}")
    reg = EnvioMensalLog(empresa_id=e.id, mes=mes, para=", ".join(lista), notas=len(p.itens), situacao="enviado",
                         automatico=automatico, usuario_id=usuario_id)
    try:
        for n, (nome, conteudo) in enumerate(anexos, 1):
            assunto, texto, corpo = _texto(e, p, n, len(anexos))
            email_sistema.enviar(lista, assunto, texto, corpo, anexos=[(nome, conteudo, "application/zip")])
    except email_sistema.ErroEmail as ex:
        reg.situacao, reg.erro = "erro", str(ex)
        db.add(reg)
        db.commit()
        raise ErroEnvio(str(ex), 502) from None
    db.add(reg)
    db.commit()
    return reg


def processar(db: Session, dia: date | None = None) -> int:
    """Chamado pelo agendador: envia o mês anterior de quem ainda não recebeu. Devolve quantos saíram."""
    from app.core.escritorios import bloqueado
    if not email_sistema.configurado():
        return 0
    dia = dia or hoje()
    alvo = mes_anterior(dia)
    enviados = 0
    for cfg in list(db.scalars(select(EnvioMensal).where(EnvioMensal.ativo.is_(True)))):
        if cfg.ultimo_mes is not None and cfg.ultimo_mes >= alvo:
            continue
        if cfg.tentativa_mes != alvo:  # as tentativas contam por mês
            cfg.tentativa_mes, cfg.tentativas = alvo, 0
        if cfg.tentativas >= MAX_TENTATIVAS:
            continue
        e = db.get(Empresa, cfg.empresa_id)
        if e is None or not e.ativa or bloqueado(db, e.escritorio_id):
            continue
        try:
            enviar_mes(db, e, cfg.para, alvo, automatico=True, dia=dia)
        except ErroEnvio as ex:
            cfg.tentativas += 1
            cfg.ultimo_erro = str(ex)
            db.commit()
            continue
        except Exception:  # noqa: BLE001
            log.exception("Falha inesperada no envio mensal da empresa %s", e.id)
            cfg.tentativas += 1
            cfg.ultimo_erro = "Falha inesperada no envio."
            db.commit()
            continue
        cfg.ultimo_mes, cfg.tentativas, cfg.ultimo_erro = alvo, 0, None
        db.commit()
        enviados += 1
    return enviados
