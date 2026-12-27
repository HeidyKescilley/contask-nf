"""Fechamento do mês: o que está pronto e o que falta em cada empresa do escritório, com os totais do mês.

- O mês é por competência, como no Dashboard. Valores e retenções somam só notas autorizadas.
- Cada pendência tem um nível: `impede` (as notas do mês podem estar incompletas), `atencao` (conferir) e
  `info` (só contexto). Nada aqui proíbe concluir: quem decide é a pessoa.
- Ao concluir, guarda uma foto dos totais. Se depois chegar nota nova ou cancelamento, a empresa volta a
  aparecer como "mudou depois de concluída".
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.jobs import issnet
from app.models import (
    Certificado, Empresa, Fechamento, IssnetSync, NfeEntrada, NfeSync, Nota, NotaEmitida, SyncEstado, Usuario,
)

BRASILIA = timezone(timedelta(hours=-3))
ZERO = Decimal("0.00")
DIAS_CERTIFICADO = 30
ORDEM = {"impede": 0, "atencao": 1, "info": 2}
GRUPOS = (("prestadas", "prestadas"), ("tomadas", "tomadas"), ("entradas", "NF-e de entrada"))


def hoje() -> date:
    return datetime.now(BRASILIA).date()


def limites(mes: str) -> tuple[date, date]:
    """Primeiro dia do mês e primeiro dia do mês seguinte."""
    ano, m = int(mes[:4]), int(mes[5:7])
    return date(ano, m, 1), date(ano + (m == 12), m % 12 + 1, 1)


def mes_anterior(d: date) -> str:
    return (d.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def em_andamento(mes: str) -> bool:
    return limites(mes)[1] > hoje()


def _d(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


def _utc(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _br(d: datetime) -> str:
    return _utc(d).astimezone(BRASILIA).strftime("%d/%m/%Y")


def _vazio() -> dict:
    servicos = lambda: {"quantidade": 0, "valor": ZERO, "iss": ZERO, "canceladas": 0,  # noqa: E731
                        "retencoes": {"iss": ZERO, "irrf": ZERO, "crf": ZERO, "inss": ZERO}}
    return {"prestadas": servicos(), "tomadas": servicos(), "entradas": {"quantidade": 0, "valor": ZERO, "canceladas": 0}}


def _totais(db: Session, ids: list[int], do_esc, ini: date, fim: date) -> dict[int, dict]:
    saida = {i: _vazio() for i in ids}
    soma = lambda c: func.coalesce(func.sum(c), 0)  # noqa: E731
    linhas = db.execute(
        select(Nota.empresa_id, Nota.papel, Nota.status, func.count(), soma(Nota.valor_servico), soma(Nota.valor_iss),
               soma(Nota.ret_iss), soma(Nota.ret_irrf), soma(Nota.ret_pis), soma(Nota.ret_cofins), soma(Nota.ret_csll),
               soma(Nota.ret_cp))
        .where(Nota.empresa_id.in_(do_esc), Nota.competencia >= ini, Nota.competencia < fim,
               Nota.papel.in_(("prestada", "tomada")))
        .group_by(Nota.empresa_id, Nota.papel, Nota.status))
    for eid, papel, status, q, v, iss, r_iss, r_ir, r_pis, r_cof, r_csll, r_cp in linhas:
        if eid not in saida:
            continue
        t = saida[eid]["prestadas" if papel == "prestada" else "tomadas"]
        if status == "cancelada":
            t["canceladas"] = q
        elif status == "autorizada":
            t.update(quantidade=q, valor=_d(v), iss=_d(iss), retencoes={
                "iss": _d(r_iss), "irrf": _d(r_ir), "crf": _d(r_pis) + _d(r_cof) + _d(r_csll), "inss": _d(r_cp)})
    linhas = db.execute(
        select(NfeEntrada.empresa_id, NfeEntrada.situacao, func.count(), soma(NfeEntrada.valor_total))
        .where(NfeEntrada.empresa_id.in_(do_esc), NfeEntrada.data_emissao >= datetime.combine(ini, time.min),
               NfeEntrada.data_emissao < datetime.combine(fim, time.min))
        .group_by(NfeEntrada.empresa_id, NfeEntrada.situacao))
    for eid, situacao, q, v in linhas:
        if eid not in saida:
            continue
        if situacao == "cancelada":
            saida[eid]["entradas"]["canceladas"] = q
        elif situacao == "autorizada":
            saida[eid]["entradas"].update(quantidade=q, valor=_d(v))
    return saida


def foto(t: dict) -> dict:
    """Totais gravados ao concluir (valor em texto: o JSON do banco não guarda Decimal)."""
    return {k: [t[k]["quantidade"], str(t[k]["valor"]), t[k]["canceladas"]] for k, _ in GRUPOS}


def mudancas(antes: dict, agora: dict) -> list[str]:
    saida = []
    for k, nome in GRUPOS:
        a, b = antes.get(k) or [0, "0", 0], agora[k]
        notas = lambda n: f"{n} nota" if n == 1 else f"{n} notas"  # noqa: E731
        canceladas = b[2] - a[2]
        dif = (b[0] + b[2]) - (a[0] + a[2])
        if canceladas > 0:
            saida.append(f"{notas(canceladas)} {'cancelada' if canceladas == 1 else 'canceladas'} em {nome}")
        if dif > 0:
            saida.append(f"{notas(dif)} a mais em {nome}")
        elif dif < 0:
            saida.append(f"{notas(-dif)} a menos em {nome}")
        elif a[0] == b[0] and Decimal(a[1]) != Decimal(b[1]):
            saida.append(f"valor alterado em {nome}")
    return saida


def _pendencias(e: Empresa, *, sync: SyncEstado | None, iss: IssnetSync | None, nfe: NfeSync | None,
                cert: Certificado | None, emitidas: dict[str, int], sem_xml: int, t: dict, fim: date,
                teve_antes: bool, tem_alguma: bool) -> list[dict]:
    p: list[dict] = []
    agora = datetime.now(timezone.utc)

    def por(codigo: str, nivel: str, texto: str, rota: str | None = None) -> None:
        p.append({"codigo": codigo, "nivel": nivel, "texto": texto, "rota": rota})

    cadastro = f"/empresas/{e.id}?empresa={e.id}"
    situacao = sync.situacao if sync else "nunca_buscada"
    if situacao == "sem_procuracao":
        por("sem_procuracao", "impede", "Sem procuração no Portal Nacional: as notas não estão sendo buscadas.", cadastro)
    elif situacao == "erro_certificado":
        por("certificado", "impede", "O certificado foi recusado na busca das notas.", cadastro)
    elif situacao == "nunca_buscada":
        por("nunca_buscada", "impede", "As notas desta empresa ainda não foram buscadas.", cadastro)
    elif situacao in ("limite_mes", "limite_teste"):
        por("limite", "impede", "A busca parou no limite de notas da conta.", cadastro)
    elif situacao == "erro":
        por("erro_busca", "atencao", "A última busca no Portal Nacional falhou. O sistema tenta de novo sozinho.", cadastro)
    ultima = _utc(sync.ultima_busca_em) if sync else None
    virada = datetime.combine(fim, time.min, tzinfo=BRASILIA)
    if situacao in ("em_dia", "erro") and virada <= agora and (ultima is None or ultima < virada):
        por("busca_antiga", "atencao", "A última busca foi antes do fim do mês: ainda podem chegar notas.", cadastro)

    if cert is not None:
        validade = _utc(cert.validade)
        if validade <= agora:
            por("certificado_vencido", "impede", f"Certificado vencido em {_br(validade)}.", cadastro)
        elif (validade - agora).days < DIAS_CERTIFICADO:
            por("certificado_vence", "atencao", f"Certificado vence em {_br(validade)}.", cadastro)

    if iss is not None and (issnet.eh_do_df(e) or iss.inscricao):
        rota = f"{cadastro}#issnet"
        if iss.falta_inscricao and not issnet.eh_simples(e):
            por("issnet_inscricao", "impede", "Falta a inscrição no CF/DF: as notas emitidas no ISSNet não são buscadas.", rota)
        if iss.situacao == "sem_autorizacao":
            por("issnet_autorizacao", "impede", "Sem autorização para buscar no ISSNet do DF.", rota)
        elif iss.situacao == "erro" and not iss.recebidas_falha_desde:
            por("issnet_erro", "atencao", "O ISSNet do DF falhou na última busca. O sistema tenta de novo sozinho.", rota)
        if iss.numeros_faltando:
            por("numeros_faltando", "atencao", f"Números pulados nas notas emitidas: {iss.numeros_faltando}.", rota)

    if iss is not None and iss.recebidas_falha_desde:
        por("issnet_recebidas", "atencao", "O ISSNet do DF não responde a consulta das notas recebidas desde "
            f"{iss.recebidas_falha_desde:%d/%m/%Y} (erro E232 do ISSNet): confira as recebidas no portal.",
            f"{cadastro}#issnet")

    emissor = f"/emissor?empresa={e.id}"
    recusadas = emitidas.get("rejeitada", 0)
    if recusadas:
        por("emissao_rejeitada", "atencao", "1 nota recusada na emissão e ainda não corrigida." if recusadas == 1
            else f"{recusadas} notas recusadas na emissão e ainda não corrigidas.", emissor)
    if emitidas.get("pendente") or emitidas.get("enviando"):
        por("emissao_pendente", "impede", "Há nota enviada e ainda sem resposta da Sefin ou do ISSNet.", emissor)

    if e.captura_nfe:
        rota = f"/entradas?empresa={e.id}"
        if nfe is not None and nfe.situacao in ("sem_certificado", "erro"):
            por("nfe_captura", "atencao", nfe.ultimo_erro or "A captura das NF-e de entrada está com problema.", rota)
        if sem_xml:
            por("nfe_sem_xml", "atencao", f"{sem_xml} NF-e de entrada aguardando o XML completo.", rota)

    total = sum(t[k]["quantidade"] + t[k]["canceladas"] for k in ("prestadas", "tomadas"))
    if total == 0 and situacao in ("em_dia", "erro"):
        if teve_antes:
            por("sem_notas", "atencao", "Nenhuma nota no mês, mas houve nos 3 meses anteriores.", f"/prestados?empresa={e.id}")
        elif not tem_alguma:
            por("nunca_teve", "info", "A busca funciona, mas nunca veio nenhuma nota.", cadastro)
        else:
            por("sem_movimento", "info", "Sem notas no mês.")
    return sorted(p, key=lambda x: ORDEM[x["nivel"]])


def montar(db: Session, escritorio_id: int, mes: str) -> dict:
    ini, fim = limites(mes)
    empresas = list(db.scalars(select(Empresa).where(Empresa.escritorio_id == escritorio_id, Empresa.ativa.is_(True))
                               .order_by(Empresa.razao_social)))
    do_esc = select(Empresa.id).where(Empresa.escritorio_id == escritorio_id, Empresa.ativa.is_(True))
    totais = _totais(db, [e.id for e in empresas], do_esc, ini, fim)

    def por_empresa(modelo) -> dict:
        return {x.empresa_id: x for x in db.scalars(select(modelo).where(modelo.empresa_id.in_(do_esc)))}

    syncs, isss, nfes = por_empresa(SyncEstado), por_empresa(IssnetSync), por_empresa(NfeSync)
    certs = {c.id: c for c in db.scalars(select(Certificado).where(Certificado.escritorio_id == escritorio_id))}
    emitidas: dict[int, dict[str, int]] = defaultdict(dict)
    for eid, situacao, q in db.execute(
            select(NotaEmitida.empresa_id, NotaEmitida.situacao, func.count())
            .where(NotaEmitida.escritorio_id == escritorio_id, NotaEmitida.ambiente == 1, NotaEmitida.competencia >= ini,
                   NotaEmitida.competencia < fim, NotaEmitida.situacao.in_(("rejeitada", "pendente", "enviando")))
            .group_by(NotaEmitida.empresa_id, NotaEmitida.situacao)):
        emitidas[eid][situacao] = q
    sem_xml = dict(db.execute(
        select(NfeEntrada.empresa_id, func.count())
        .where(NfeEntrada.empresa_id.in_(do_esc), NfeEntrada.completa.is_(False), NfeEntrada.situacao == "autorizada",
               NfeEntrada.data_emissao >= datetime.combine(ini, time.min),
               NfeEntrada.data_emissao < datetime.combine(fim, time.min))
        .group_by(NfeEntrada.empresa_id)).all())
    antes = ini
    for _ in range(3):
        antes = (antes - timedelta(days=1)).replace(day=1)
    teve_antes = set(db.scalars(select(Nota.empresa_id).where(
        Nota.empresa_id.in_(do_esc), Nota.competencia >= antes, Nota.competencia < ini).distinct()))
    tem_alguma = set(db.scalars(select(Empresa.id).where(
        Empresa.escritorio_id == escritorio_id, select(Nota.id).where(Nota.empresa_id == Empresa.id).exists())))
    fechados = {f.empresa_id: f for f in db.scalars(select(Fechamento).where(Fechamento.mes == mes,
                                                                             Fechamento.empresa_id.in_(do_esc)))}
    quem = dict(db.execute(select(Usuario.id, Usuario.nome).where(Usuario.escritorio_id == escritorio_id)).all())

    itens = []
    for e in empresas:
        t = totais[e.id]
        proprio = e.modo_certificado == "proprio" or e.is_contabilidade
        pend = _pendencias(e, sync=syncs.get(e.id), iss=isss.get(e.id), nfe=nfes.get(e.id),
                           cert=certs.get(e.certificado_id) if proprio else None, emitidas=emitidas.get(e.id, {}),
                           sem_xml=sem_xml.get(e.id, 0), t=t, fim=fim, teve_antes=e.id in teve_antes,
                           tem_alguma=e.id in tem_alguma)
        f = fechados.get(e.id)
        mudou = mudancas(f.foto, foto(t)) if f else []
        niveis = {x["nivel"] for x in pend}
        itens.append({
            "empresa_id": e.id, "nome": e.apelido or e.razao_social, "razao_social": e.razao_social, "cnpj": e.cnpj,
            "situacao": ("mudou" if mudou else "concluida") if f
            else "pendente" if "impede" in niveis else "conferir" if "atencao" in niveis else "pronta",
            "pendencias": pend, **t,
            "fechamento": {"concluido_em": _utc(f.concluido_em), "por": quem.get(f.usuario_id), "observacao": f.observacao,
                           "mudancas": mudou} if f else None,
        })
    return {"mes": mes, "inicio": ini, "fim": fim - timedelta(days=1), "em_andamento": em_andamento(mes), "empresas": itens,
            "totais": _somar(itens), "contagem": _contar(itens)}


def _contar(itens: list[dict]) -> dict:
    c = {"total": len(itens), "pendente": 0, "conferir": 0, "pronta": 0, "concluida": 0, "mudou": 0}
    for i in itens:
        c[i["situacao"]] += 1
    return c


def _somar(itens: list[dict]) -> dict:
    t = _vazio()
    for i in itens:
        for k, _ in GRUPOS:
            for campo in ("quantidade", "valor", "canceladas"):
                t[k][campo] += i[k][campo]
            if k != "entradas":
                t[k]["iss"] += i[k]["iss"]
                for r in t[k]["retencoes"]:
                    t[k]["retencoes"][r] += i[k]["retencoes"][r]
    return t
