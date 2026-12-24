"""Emissão e cancelamento pela Prefeitura de São Paulo (empresa da cidade de SP fora do Simples Nacional).

Conferido na produção em 24/12/2026 (TesteEnvioLoteRPS, que não gera nota): leiaute versão 2 com o grupo IBSCBS
obrigatório (finNFSe, indFinal, cIndOp, indDest, valores/trib/gIBSCBS/cClassTrib), ValorFinalCobrado no lugar do
ValorInicialCobrado (erro 640) e a assinatura do pedido aceita. Emissão e cancelamento só com o certificado da
própria empresa (erro 1107 com o da contabilidade); consultas também com o do contador autorizado na Prefeitura.

Depois da emissão o XML nacional da nota é lido na Sefin pela chave (a Prefeitura manda as notas ao ADN): com ele
saem o DANFSe, os prestados e o resto do sistema como em qualquer nota. Se ainda não estiver lá, a nota fica
autorizada e o XML entra depois, quando a busca do ADN trouxer a mesma chave (conciliar).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.certificados import carregar_pfx
from app.models import EmissorEmpresa, Empresa, Nota, NotaEmitida, agora
from . import mensagens as msg
from . import rps as R
from .soap import ClienteSaoPaulo, ErroSaoPaulo

log = logging.getLogger("contask.emissor.sp")

MUNICIPIO = msg.MUNICIPIO
R_BRASILIA = timezone(timedelta(hours=-3))
UF_IBGE = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI",
           "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES",
           "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF"}
LINK_NOTA = "https://nfe.prefeitura.sp.gov.br/contribuinte/notaprint.aspx?inscricao={i}&nf={n}&verificacao={v}"

FabricaSP = Callable[[bytes, str], ClienteSaoPaulo]
fabrica: FabricaSP = lambda pfx, senha: ClienteSaoPaulo(pfx=pfx, senha=senha)  # noqa: E731


def _digitos(v) -> str:
    return "".join(c for c in str(v or "") if c.isdigit())


def texto_erros(erros: list[dict]) -> str:
    return "; ".join(f"{x.get('codigo')}: {x.get('descricao')}" for x in erros)


def pendencia(db: Session, e: Empresa, cfg: EmissorEmpresa) -> str | None:
    from app.api.emissor import certificado_proprio
    if certificado_proprio(db, e) is None:
        return ("Em São Paulo, empresa fora do Simples emite pela Prefeitura, que só aceita o certificado A1 da própria "
                "empresa (a emissão pela contabilidade é recusada). Cadastre o certificado da empresa.")
    if not _digitos(cfg.inscricao_municipal):
        return "Informe a inscrição municipal (CCM) da empresa nos dados do prestador: a Prefeitura de São Paulo exige."
    return None


def _cliente(db: Session, e: Empresa) -> ClienteSaoPaulo:
    from app.api.emissor import certificado_proprio
    pfx, senha = carregar_pfx(certificado_proprio(db, e))
    return fabrica(pfx, senha)


def descobrir_ccm(db: Session, e: Empresa, cfg: EmissorEmpresa) -> str | None:
    """CCM pela ConsultaCNPJ (só leitura). Preenche a inscrição municipal quando a empresa tem uma só que emite."""
    if _digitos(cfg.inscricao_municipal):
        return cfg.inscricao_municipal
    from app.api.emissor import certificado_proprio
    cert = certificado_proprio(db, e)
    if cert is None:
        return None
    try:
        with _cliente(db, e) as cli:
            ret = cli.chamar("ConsultaCNPJ", msg.pedido_cnpj(cert.titular_doc, e.cnpj))
    except ErroSaoPaulo as ex:
        log.warning("ConsultaCNPJ de %s sem resposta: %s", e.id, ex)
        return None
    emitem = [i for i, emite in msg.inscricoes(ret) if i and emite]
    if len(emitem) == 1:
        cfg.inscricao_municipal = emitem[0]
        db.commit()
        return emitem[0]
    return None


def dados(e: Empresa, cfg: EmissorEmpresa, nota: NotaEmitida) -> R.RpsSP:
    t = nota.tomador or {}
    comex = nota.comercio_exterior or {}
    local_prest = nota.cod_municipio_prestacao or MUNICIPIO
    if comex.get("exportacao"):
        trib = R.EXPORTACAO
    else:
        trib = R.TRIBUTADO_SP if local_prest == MUNICIPIO else R.TRIBUTADO_FORA
    tomador = None
    if t:
        tomador = R.TomadorSP(documento=t.get("documento"), nome=t.get("nome"),
                              inscricao_municipal=t.get("inscricao_municipal"), email=t.get("email"),
                              logradouro=t.get("logradouro"), numero=t.get("numero"), complemento=t.get("complemento"),
                              bairro=t.get("bairro"), cod_municipio=t.get("cod_municipio"), uf=t.get("uf"),
                              cep=t.get("cep"), nif=t.get("nif"), nao_nif=t.get("nao_nif"))
        tomador.uf = UF_IBGE.get(_digitos(tomador.cod_municipio)[:2])
    valor = Decimal(nota.valor_servico or 0) - Decimal(nota.desconto or 0)
    return R.RpsSP(
        inscricao_prestador=cfg.inscricao_municipal or "", serie=nota.serie, numero=nota.numero,
        emissao=datetime.now(R_BRASILIA).date(), codigo_servico=nota.ctribmun or "",
        aliquota=Decimal(str(nota.aliquota_iss)) if nota.aliquota_iss is not None else Decimal("5"),
        valor=valor, discriminacao=_discriminacao(nota), nbs=nota.cnbs or "", tributacao=trib,
        iss_retido=bool(nota.iss_retido), pis=Decimal(nota.ret_pis or 0), cofins=Decimal(nota.ret_cofins or 0),
        inss=Decimal(nota.ret_cp or 0), ir=Decimal(nota.ret_irrf or 0), csll=Decimal(nota.ret_csll or 0),
        tomador=tomador, cod_municipio_prestacao=local_prest,
        cindop=nota.cindop, cclasstrib=nota.cclasstrib,
    )


def _discriminacao(nota: NotaEmitida) -> str:
    partes = [nota.descricao or ""]
    if nota.info_complementar:
        partes.append(nota.info_complementar)
    return " | ".join(p.strip() for p in partes if p and p.strip())


def pedido(db: Session, e: Empresa, cfg: EmissorEmpresa, nota: NotaEmitida, chave=None) -> etree._Element:
    from app.api.emissor import certificado_proprio
    cert = certificado_proprio(db, e)
    return R.pedido_lote(cert.titular_doc if cert else e.cnpj, dados(e, cfg, nota), chave)


def validar(e: Empresa, cfg: EmissorEmpresa, nota: NotaEmitida) -> None:
    R.validar(dados(e, cfg, nota))


def _guardar_ref(nota: NotaEmitida, g: dict) -> None:
    esp = dict(nota.especiais or {})
    esp["prefeitura_sp"] = {"inscricao": g["inscricao"], "numero": g["numero"],
                            "verificacao": g.get("codigo_verificacao")}
    nota.especiais = esp


def link(nota: NotaEmitida) -> str | None:
    ref = (nota.especiais or {}).get("prefeitura_sp")
    if not ref or not ref.get("verificacao"):
        return None
    return LINK_NOTA.format(i=ref["inscricao"], n=ref["numero"], v=ref["verificacao"])


def _xml_nacional(db: Session, e: Empresa, chave: str) -> bytes | None:
    """XML nacional na Sefin (só leitura). None quando a nota ainda não chegou lá."""
    from app.api.emissor import certificado_emissor
    from app.emissor.dps import PRODUCAO
    from app.emissor.sefin import ClienteSefin, ErroSefin
    try:
        pfx, senha = carregar_pfx(certificado_emissor(db, e))
        with ClienteSefin(ambiente=PRODUCAO, pfx=pfx, senha=senha) as cli:
            return cli.obter_nfse(chave)
    except (ErroSefin, Exception) as ex:  # noqa: BLE001
        log.info("XML nacional %s ainda não disponível: %s", chave, ex)
        return None


def _autorizada(db: Session, e: Empresa, nota: NotaEmitida, g: dict, autorizar, gravar, buscar_xml=True) -> None:
    _guardar_ref(nota, g)
    nota.numero_nfse = str(g["numero"])
    chave = g.get("chave_nacional")
    xml = _xml_nacional(db, e, chave) if (chave and buscar_xml) else None
    if xml:
        autorizar(db, e, nota, xml, chave)
        return
    nota.chave = chave
    nota.situacao, nota.erros = "autorizada", None
    nota.autorizado_em = agora()
    nota.mensagem = ("Nota autorizada pela Prefeitura de São Paulo. O PDF fica pronto quando a nota chegar ao "
                     "Ambiente Nacional (costuma levar alguns minutos).")


def enviar(db: Session, e: Empresa, cfg: EmissorEmpresa, nota: NotaEmitida, autorizar, gravar) -> None:
    nota.enviado_em = agora()
    with _cliente(db, e) as cli:
        ped = pedido(db, e, cfg, nota, cli._chave)
        try:
            r = cli.chamar("EnvioLoteRPS", ped, versao=R.VERSAO)
        except ErroSaoPaulo as ex:
            log.warning("Emissão SP %s sem resposta: %s", nota.id_dps, ex)
            recuperar(db, e, cfg, nota, motivo=str(ex), cli=cli, autorizar=autorizar, gravar=gravar)
            return
        if cli.ultimo_envio:
            nota.xml_dps_path = gravar(e, nota.ambiente, f"{nota.id_dps}.xml", etree.tostring(
                etree.fromstring(etree.tostring(ped)), xml_declaration=True, encoding="UTF-8"))
        geradas = R.chaves_geradas(r)
        if r.ok and geradas:
            _autorizada(db, e, nota, geradas[0], autorizar, gravar)
            alertas = texto_erros(r.alertas)
            if alertas and nota.situacao == "autorizada" and not nota.mensagem:
                nota.mensagem = alertas
            return
        if r.ok:
            recuperar(db, e, cfg, nota, motivo="A Prefeitura não devolveu a nota.", cli=cli, autorizar=autorizar,
                      gravar=gravar)
            return
        if any(x.get("codigo") in RPS_JA_CONVERTIDO for x in r.erros):
            if recuperar(db, e, cfg, nota, motivo="A Prefeitura informou que o RPS já virou nota.", cli=cli,
                         autorizar=autorizar, gravar=gravar) == "autorizada":
                return
        nota.situacao, nota.erros = "rejeitada", r.erros
        nota.mensagem = texto_erros(r.erros)


# RPS já convertido em NF-e (o envio anterior deu certo sem resposta)
RPS_JA_CONVERTIDO = {"203", "1203"}


def recuperar(db: Session, e: Empresa, cfg: EmissorEmpresa, nota: NotaEmitida, motivo: str, autorizar, gravar,
              cli: ClienteSaoPaulo | None = None) -> str:
    """autorizada | nao_gerada | desconhecido: consulta pelo RPS antes de qualquer reenvio."""
    from app.api.emissor import certificado_proprio
    remetente = certificado_proprio(db, e).titular_doc
    pedido_rps = msg.pedido_por_rps(remetente, cfg.inscricao_municipal, nota.serie, nota.numero)
    try:
        if cli is None:
            with _cliente(db, e) as c2:
                r = c2.chamar("ConsultaNFe", pedido_rps)
        else:
            r = cli.chamar("ConsultaNFe", pedido_rps)
    except ErroSaoPaulo as ex:
        nota.situacao = "pendente"
        nota.mensagem = f"{motivo} Não foi possível confirmar o resultado ({ex}). Verifique antes de reenviar."
        return "desconhecido"
    notas = msg.notas(r)
    if notas:
        n = notas[0]
        _autorizada(db, e, nota, {"inscricao": n.inscricao_prestador, "numero": n.numero,
                                  "codigo_verificacao": n.codigo_verificacao, "chave_nacional": n.chave_nacional},
                    autorizar, gravar)
        return "autorizada"
    nota.situacao = "pendente"
    if r.sucesso or r.erros:
        nota.mensagem = f"{motivo} A Prefeitura não encontrou nota para este RPS: pode reenviar."
        return "nao_gerada"
    nota.mensagem = f"{motivo} Resposta inesperada da Prefeitura na conferência. Verifique antes de reenviar."
    return "desconhecido"


def cancelar(db: Session, e: Empresa, cfg: EmissorEmpresa, nota: NotaEmitida) -> None:
    """Cancela na Prefeitura (sem motivo no leiaute). Levanta ErroSaoPaulo/ValueError com a mensagem da recusa."""
    from app.api.emissor import certificado_proprio
    ref = (nota.especiais or {}).get("prefeitura_sp") or {}
    numero = ref.get("numero") or _digitos(nota.numero_nfse)
    inscricao = ref.get("inscricao") or cfg.inscricao_municipal
    if not numero or not inscricao:
        raise ValueError("Não encontrei o número da nota na Prefeitura de São Paulo para cancelar.")
    cert = certificado_proprio(db, e)
    if cert is None:
        raise ValueError("A Prefeitura de São Paulo só aceita o cancelamento com o certificado A1 da própria empresa.")
    with _cliente(db, e) as cli:
        r = cli.chamar("CancelamentoNFe", R.pedido_cancelamento(cert.titular_doc, inscricao, int(numero), cli._chave))
    if not r.ok:
        raise ValueError("A Prefeitura de São Paulo recusou o cancelamento: " + (texto_erros(r.erros) or "sem detalhe."))


def conciliar(db: Session, nota: NotaEmitida) -> bool:
    """Nota de SP autorizada sem o XML nacional: usa o da nota que a busca do ADN já trouxe (mesma chave ou, sem a
    chave, o mesmo número emitido pela empresa no sistema de SP). Não faz commit."""
    if nota.xml_nfse_path or nota.situacao not in ("autorizada", "cancelada"):
        return False
    q = select(Nota).where(Nota.empresa_id == nota.empresa_id, Nota.xml_path.is_not(None))
    if nota.chave:
        q = q.where(Nota.chave == nota.chave)
    elif nota.numero_nfse:
        q = q.where(Nota.papel == "prestada", Nota.numero == str(nota.numero_nfse),
                    Nota.chave.like(MUNICIPIO + "1%"))
    else:
        return False
    n = db.scalar(q.limit(1))
    if n is None:
        return False
    nota.chave = n.chave
    nota.xml_nfse_path = n.xml_path
    nota.valor_iss, nota.valor_liquido = n.valor_iss, n.valor_liquido
    if nota.situacao == "autorizada" and nota.mensagem and "Ambiente Nacional" in nota.mensagem:
        nota.mensagem = None
    return True

