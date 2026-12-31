"""Motor de emissão de NF-e e NFC-e: numeração, XML, envio, consulta e cancelamento.

- O número é reservado e gravado antes do envio.
- Nota rejeitada reenviada com a mesma referência mantém o número e troca o cNF.
- Sem resposta da SEFAZ: consulta pela chave antes de qualquer reenvio.
- Produção só com CONTASK_NFE_PRODUCAO=true e a empresa liberada.
- Certificado: só o e-CNPJ da própria empresa.
"""
from __future__ import annotations

import logging
import secrets
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.certificados import carregar_pfx
from app.core.config import config
from app.core.demonstracao import eh_demonstracao
from app.emissor import assinatura
from app.jobs.entradas import certificado_para
from app.models import EmissorEmpresa, EmissorNfe, Empresa, NotaMercadoria, agora
from app.nfe import qrcode as qr
from app.nfe.soap import ClienteNfe, ErroSefazNfe
from app.nfe.validacao import NotaInvalida, crt_de
from app.nfe.xml_nota import (
    DadosNota, Endereco, Item, Pessoa, assinar, envelope_envio, montar, proc_nfe, validar_xsd,
)

log = logging.getLogger("contask.nfe")
PRODUCAO, HOMOLOGACAO = 1, 2
_travas: dict[int, threading.Lock] = defaultdict(threading.Lock)
_trava_dict = threading.Lock()

FabricaCliente = type(lambda: None)
fabrica_cliente = lambda amb, modelo, uf, pfx, senha: ClienteNfe(  # noqa: E731
    ambiente=amb, modelo=modelo, uf=uf, pfx=pfx, senha=senha)


def _trava(empresa_id: int):
    with _trava_dict:
        return _travas[empresa_id]


class ErroEmissao(Exception):
    def __init__(self, mensagem: str, status: int = 422):
        super().__init__(mensagem)
        self.status = status


def producao_disponivel() -> bool:
    return bool(config().nfe_producao)


def ambiente(cfg: EmissorNfe | None, ambiente_chave: str | None = None) -> int:
    if ambiente_chave == "homologacao":
        return HOMOLOGACAO
    if producao_disponivel() and cfg is not None and cfg.producao_liberada:
        return PRODUCAO
    return HOMOLOGACAO


def _dig(v) -> str:
    return "".join(c for c in str(v or "") if c.isdigit())


def config_nfe(db: Session, e: Empresa) -> EmissorNfe:
    cfg = db.get(EmissorNfe, e.id)
    if cfg is None:
        cfg = EmissorNfe(empresa_id=e.id, atualizado_em=agora())
        db.add(cfg)
        db.flush()
    _completar_do_cadastro(e, cfg)
    return cfg


def _completar_do_cadastro(e: Empresa, cfg: EmissorNfe) -> None:
    bruto = e.dados_brasilapi or {}
    if not cfg.uf:
        cfg.uf = (e.uf or bruto.get("uf") or "")[:2] or None
    if not cfg.municipio:
        cfg.municipio = e.municipio or bruto.get("municipio")
    if not cfg.cod_municipio and bruto.get("codigo_municipio_ibge"):
        cfg.cod_municipio = str(bruto["codigo_municipio_ibge"])
    if not cfg.logradouro:
        logr = " ".join(x for x in (bruto.get("descricao_tipo_de_logradouro"), bruto.get("logradouro")) if x)
        cfg.logradouro = logr or bruto.get("logradouro")
    if not cfg.numero:
        cfg.numero = str(bruto.get("numero") or "") or None
    if not cfg.bairro:
        cfg.bairro = bruto.get("bairro")
    if not cfg.cep and bruto.get("cep"):
        cfg.cep = _dig(bruto.get("cep"))[:8]
    if not cfg.complemento:
        cfg.complemento = bruto.get("complemento")
    if not cfg.crt:
        emp = None
        try:
            from sqlalchemy.orm import object_session
            sess = object_session(e)
            emp = sess.get(EmissorEmpresa, e.id) if sess is not None else None
        except Exception:  # noqa: BLE001
            emp = None
        if emp is not None:
            try:
                cfg.crt = crt_de(emp.op_simples, emp.regime_tributario)
            except NotaInvalida:
                pass


def pendencias(db: Session, e: Empresa, cfg: EmissorNfe) -> list[str]:
    faltas = []
    if certificado_para(db, e) is None:
        faltas.append("Envie o certificado A1 (e-CNPJ) da própria empresa. A SEFAZ não aceita procuração na NF-e nem na NFC-e.")
    if not (cfg.inscricao_estadual or "").strip():
        faltas.append("Informe a inscrição estadual da empresa.")
    if not cfg.uf or cfg.uf not in __import__("app.sefaz.distribuicao", fromlist=["UF_IBGE"]).UF_IBGE:
        faltas.append("Informe a UF da empresa.")
    for campo, nome in (("logradouro", "logradouro"), ("bairro", "bairro"), ("cep", "CEP"),
                        ("cod_municipio", "código IBGE do município"), ("municipio", "município")):
        if not (getattr(cfg, campo) or "").strip():
            faltas.append(f"Informe o {nome} do emitente.")
    try:
        from app.api.emissor import config_prestador
        emp = config_prestador(db, e)
        cfg.crt = crt_de(emp.op_simples, emp.regime_tributario)
    except NotaInvalida as ex:
        faltas.append(str(ex))
    return faltas


def _endereco(cfg: EmissorNfe) -> Endereco:
    return Endereco(logradouro=cfg.logradouro or "", numero=cfg.numero or "S/N", bairro=cfg.bairro or "",
                    municipio=cfg.municipio or "", cod_municipio=cfg.cod_municipio or "",
                    uf=cfg.uf or "", cep=cfg.cep or "", complemento=cfg.complemento)


def _pessoa_dest(d: dict | None) -> Pessoa | None:
    if not d:
        return None
    end = d.get("endereco") or {}
    endereco = None
    if end.get("logradouro") and end.get("cod_municipio") and end.get("uf"):
        endereco = Endereco(logradouro=end.get("logradouro") or "", numero=end.get("numero") or "S/N",
                            bairro=end.get("bairro") or "", municipio=end.get("municipio") or "",
                            cod_municipio=str(end.get("cod_municipio") or end.get("codigo_municipio") or ""),
                            uf=end.get("uf") or "", cep=end.get("cep") or "",
                            complemento=end.get("complemento"))
    return Pessoa(documento=_dig(d.get("documento")), nome=d.get("nome") or "",
                  ie=d.get("inscricao_estadual"), ind_ie=indicador_ie(d),
                  endereco=endereco, email=d.get("email"))


def indicador_ie(d: dict) -> str:
    """1 contribuinte (tem IE), 2 isento de IE, 9 não contribuinte. Sem indicador: vem da inscrição informada."""
    if d.get("indicador_ie") in ("1", "2", "9"):
        return d["indicador_ie"]
    ie = "".join(c for c in str(d.get("inscricao_estadual") or "") if c.isalnum()).upper()
    if ie == "ISENTO":
        return "2"
    return "1" if ie else "9"


EXTRAS = ("transporte", "informacoes", "finalidade", "tipo_operacao", "nfe_referenciada", "consumidor_final", "presenca",
          "operacao")


def _extras(entrada: dict) -> dict:
    return {k: entrada.get(k) for k in EXTRAS if entrada.get(k) not in (None, "", {})}


def entrada_da_nota(n: NotaMercadoria) -> dict:
    """O pedido completo guardado na nota (para reenviar o rascunho ou a rejeitada)."""
    return {"referencia": n.referencia, "natureza": n.natureza, "destinatario": n.destinatario,
            "itens": n.itens, "pagamento": n.pagamento, **(n.extras or {})}


def _itens(lista: list[dict]) -> list[Item]:
    saida = []
    for i in lista:
        saida.append(Item(
            codigo=str(i.get("codigo") or ""), descricao=i.get("descricao") or "",
            ncm=str(i.get("ncm") or ""), cfop=str(i.get("cfop") or ""),
            unidade=i.get("unidade") or "UN", quantidade=Decimal(str(i.get("quantidade") or 0)),
            valor_unitario=Decimal(str(i.get("valor_unitario") or 0)),
            csosn=str(i.get("csosn") or ""), origem=str(i.get("origem") or "0"),
            desconto=Decimal(str(i.get("desconto") or 0)),
            p_cred_sn=Decimal(str(i["p_cred_sn"])) if i.get("p_cred_sn") is not None else None,
            cest=i.get("cest"), ean=i.get("ean") or "SEM GTIN",
        ))
    return saida


def _valor(itens: list[Item], entrada: dict | None = None, modelo: int = 55) -> Decimal:
    total = Decimal("0")
    for it in itens:
        total += (it.quantidade * it.valor_unitario - it.desconto)
    t = (entrada or {}).get("transporte") or {}
    if modelo == 55:
        total += Decimal(str(t.get("valor_frete") or 0)) + Decimal(str(t.get("valor_seguro") or 0))
    return total.quantize(Decimal("0.01"))


def _cliente(db: Session, e: Empresa, amb: int, modelo: int, uf: str, pfx: bytes, senha: str) -> ClienteNfe:
    if eh_demonstracao(db, e.escritorio_id):
        from app.nfe import simulada
        return simulada.cliente(amb, modelo, uf, pfx=pfx, senha=senha)
    return fabrica_cliente(amb, modelo, uf, pfx, senha)


def _gravar(rel: str, dados: bytes) -> str:
    caminho = config().dados_dir / rel
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(dados)
    return rel


def _dados(db: Session, e: Empresa, cfg: EmissorNfe, modelo: int, amb: int, serie: int, numero: int,
           entrada: dict, cnf: str | None = None) -> DadosNota:
    from app.api.emissor import config_prestador
    emp = config_prestador(db, e)
    cfg.crt = crt_de(emp.op_simples, emp.regime_tributario)
    crt = cfg.crt
    dest = _pessoa_dest(entrada.get("destinatario"))
    return DadosNota(
        modelo=modelo, ambiente=amb, serie=serie, numero=numero,
        emitente=Pessoa(documento=e.cnpj, nome=e.razao_social, ie=cfg.inscricao_estadual,
                        endereco=_endereco(cfg)),
        crt=crt, itens=_itens(entrada["itens"]), natureza=entrada.get("natureza") or "VENDA",
        destinatario=dest, pagamento=entrada.get("pagamento"),
        informacoes=entrada.get("informacoes"), cnf=cnf, p_cred_sn=cfg.p_cred_sn,
        ind_final=entrada.get("consumidor_final"), ind_pres=entrada.get("presenca"),
        tipo=int(entrada.get("tipo_operacao") if entrada.get("tipo_operacao") is not None else 1),
        finalidade=int(entrada.get("finalidade") or 1),
        transporte=entrada.get("transporte"), nfe_referenciada=entrada.get("nfe_referenciada"),
    )


def validar(db: Session, e: Empresa, modelo: int, entrada: dict, ambiente_chave: str | None = None) -> dict:
    cfg = config_nfe(db, e)
    faltas = pendencias(db, e, cfg)
    if faltas:
        raise ErroEmissao(" ".join(faltas))
    amb = ambiente(cfg, ambiente_chave)
    serie = cfg.serie_nfce if modelo == 65 else cfg.serie_nfe
    numero = cfg.proximo_nfce if modelo == 65 else cfg.proximo_nfe
    try:
        nfe, chave, cnf = montar(_dados(db, e, cfg, modelo, amb, serie, numero, entrada))
        cert = certificado_para(db, e)
        pfx, senha = carregar_pfx(cert)
        chave_priv, x509 = assinatura.carregar_chave(pfx, senha)
        assinar(nfe, chave_priv, x509)
        validar_xsd(nfe)
    except (NotaInvalida, qr.QrIndisponivel) as ex:
        raise ErroEmissao(str(ex)) from None
    xml = etree.tostring(nfe, encoding="utf-8", xml_declaration=True)
    qr_url = None
    if modelo == 65:
        qr_url = qr.montar(chave, amb, cfg.uf)
    return {"ok": True, "chave": chave, "numero": numero, "serie": serie, "ambiente": amb,
            "xml": xml.decode(), "qr_code": qr_url, "valor": float(_valor(_itens(entrada["itens"]), entrada, modelo))}


def salvar_rascunho(db: Session, e: Empresa, modelo: int, entrada: dict,
                    nota: NotaMercadoria | None = None) -> NotaMercadoria:
    """Guarda a nota sem enviar e sem gastar número. A rejeitada também pode ser corrigida e guardada."""
    if nota is not None and nota.situacao not in ("rascunho", "rejeitada"):
        raise ErroEmissao("Só o rascunho e a nota rejeitada podem ser editados.", 409)
    if nota is None:
        cfg = config_nfe(db, e)
        nota = NotaMercadoria(escritorio_id=e.escritorio_id, empresa_id=e.id, modelo=modelo,
                              ambiente=ambiente(cfg, "homologacao"), serie=0, numero=0, cnf="00000000",
                              situacao="rascunho", criado_em=agora())
        db.add(nota)
    nota.natureza = (entrada.get("natureza") or "VENDA")[:60]
    nota.destinatario = entrada.get("destinatario")
    nota.itens = entrada.get("itens") or []
    nota.pagamento = entrada.get("pagamento")
    nota.extras = _extras(entrada)
    nota.valor = _valor(_itens(nota.itens), entrada, modelo)
    db.commit()
    db.refresh(nota)
    return nota


def emitir(db: Session, e: Empresa, modelo: int, entrada: dict, *, ambiente_chave: str | None = None,
           chave_api_id: int | None = None, nota: NotaMercadoria | None = None) -> NotaMercadoria:
    """`nota`: rascunho (ganha número agora) ou rejeitada (mantém o número e troca o cNF)."""
    cfg = config_nfe(db, e)
    faltas = pendencias(db, e, cfg)
    if faltas:
        raise ErroEmissao(" ".join(faltas))
    amb = ambiente(cfg, ambiente_chave)
    if amb == PRODUCAO and not producao_disponivel():
        raise ErroEmissao("A emissão de NF-e e NFC-e em produção ainda não está liberada.", 422)

    referencia = entrada.get("referencia")
    existente = None
    if nota is not None:
        if nota.situacao not in ("rascunho", "rejeitada"):
            raise ErroEmissao("Esta nota já foi enviada.", 409)
        existente = nota
    elif referencia:
        existente = db.scalar(select(NotaMercadoria).where(NotaMercadoria.empresa_id == e.id,
                                                          NotaMercadoria.referencia == referencia))
        if existente is not None and existente.situacao not in ("rejeitada", "pendente", "rascunho"):
            return existente

    with _trava(e.id):
        db.refresh(cfg)
        if existente is not None and existente.situacao == "pendente" and existente.chave:
            return _recuperar(db, e, existente)
        if existente is None or existente.situacao == "rascunho":
            if modelo == 65:
                serie, numero = cfg.serie_nfce, cfg.proximo_nfce
                cfg.proximo_nfce = numero + 1
            else:
                serie, numero = cfg.serie_nfe, cfg.proximo_nfe
                cfg.proximo_nfe = numero + 1
        if existente is not None and existente.situacao == "rascunho":
            existente.serie, existente.numero, existente.ambiente = serie, numero, amb
        if existente is None:
            nota = NotaMercadoria(
                escritorio_id=e.escritorio_id, empresa_id=e.id, modelo=modelo, ambiente=amb,
                serie=serie, numero=numero, cnf="00000000", situacao="enviando",
                referencia=referencia, natureza=entrada.get("natureza") or "VENDA",
                destinatario=entrada.get("destinatario"), itens=entrada["itens"],
                pagamento=entrada.get("pagamento"), valor=_valor(_itens(entrada["itens"]), entrada, modelo),
                extras=_extras(entrada), chave_api_id=chave_api_id, criado_em=agora(),
            )
            db.add(nota)
            db.flush()
        else:
            nota = existente
            nota.situacao = "enviando"
            nota.ambiente = amb  # a rejeitada corrigida sai no ambiente atual da empresa
            nota.itens = entrada["itens"]
            nota.destinatario = entrada.get("destinatario")
            nota.pagamento = entrada.get("pagamento")
            nota.natureza = (entrada.get("natureza") or "VENDA")[:60]
            nota.extras = _extras(entrada)
            nota.valor = _valor(_itens(entrada["itens"]), entrada, modelo)
        try:
            nfe, chave, cnf = montar(_dados(db, e, cfg, modelo, amb, nota.serie, nota.numero, entrada,
                                            cnf=None if nota.situacao else nota.cnf))
        except (NotaInvalida, qr.QrIndisponivel) as ex:
            nota.situacao = "rejeitada"
            nota.mensagem = str(ex)
            db.commit()
            raise ErroEmissao(str(ex)) from None
        nota.cnf, nota.chave = cnf, chave
        if modelo == 65:
            nota.qr_code = qr.montar(chave, amb, cfg.uf)
        db.commit()

        cert = certificado_para(db, e)
        pfx, senha = carregar_pfx(cert)
        chave_priv, x509 = assinatura.carregar_chave(pfx, senha)
        try:
            assinar(nfe, chave_priv, x509)
            validar_xsd(nfe)
        except NotaInvalida as ex:
            nota.situacao = "rejeitada"
            nota.mensagem = str(ex)
            db.commit()
            raise ErroEmissao(str(ex)) from None
        xml_assinado = etree.tostring(nfe, encoding="utf-8", xml_declaration=False)
        lote = f"{secrets.randbelow(10**15):015d}"
        envi = envelope_envio(xml_assinado, lote)
        try:
            with _cliente(db, e, amb, modelo, cfg.uf, pfx, senha) as cli:
                ret = cli.autorizar(envi)
        except ErroSefazNfe as ex:
            if ex.temporario:
                nota.situacao = "pendente"
                nota.mensagem = str(ex)
                db.commit()
                return nota
            nota.situacao = "rejeitada"
            nota.mensagem = str(ex)
            db.commit()
            raise ErroEmissao(str(ex)) from None
        nota.c_stat, nota.mensagem = ret.c_stat, ret.motivo
        if ret.autorizada:
            nota.situacao = "autorizada"
            nota.protocolo = ret.protocolo
            nota.autorizada_em = datetime.now(timezone.utc)
            xml_proc = proc_nfe(xml_assinado, ret.xml_prot or b"")
            nota.xml_path = _gravar(f"nfe/{e.cnpj}/{chave}.xml", xml_proc)
        else:
            nota.situacao = "rejeitada"
        db.commit()
        db.refresh(nota)
        return nota


def _recuperar(db: Session, e: Empresa, nota: NotaMercadoria) -> NotaMercadoria:
    cfg = config_nfe(db, e)
    cert = certificado_para(db, e)
    pfx, senha = carregar_pfx(cert)
    try:
        with _cliente(db, e, nota.ambiente, nota.modelo, cfg.uf, pfx, senha) as cli:
            ret = cli.consultar(nota.chave)
    except ErroSefazNfe as ex:
        nota.mensagem = str(ex)
        db.commit()
        return nota
    nota.c_stat, nota.mensagem = ret.c_stat, ret.motivo
    if ret.autorizada:
        nota.situacao = "autorizada"
        nota.protocolo = ret.protocolo
        nota.autorizada_em = datetime.now(timezone.utc)
    elif ret.c_stat == "217":
        nota.situacao = "pendente"
    db.commit()
    db.refresh(nota)
    return nota


def consultar(db: Session, e: Empresa, nota: NotaMercadoria) -> NotaMercadoria:
    return _recuperar(db, e, nota)


def cancelar(db: Session, e: Empresa, nota: NotaMercadoria, justificativa: str) -> NotaMercadoria:
    if nota.situacao != "autorizada":
        raise ErroEmissao("Só é possível cancelar uma nota autorizada.")
    if not nota.protocolo or not nota.chave:
        raise ErroEmissao("A nota não tem protocolo para cancelar.")
    cfg = config_nfe(db, e)
    cert = certificado_para(db, e)
    if cert is None:
        raise ErroEmissao("Envie o certificado A1 da empresa.")
    pfx, senha = carregar_pfx(cert)
    try:
        with _cliente(db, e, nota.ambiente, nota.modelo, cfg.uf, pfx, senha) as cli:
            ret = cli.cancelar(chave=nota.chave, protocolo=nota.protocolo, justificativa=justificativa, cnpj=e.cnpj)
    except ErroSefazNfe as ex:
        raise ErroEmissao(str(ex)) from None
    nota.c_stat, nota.mensagem = ret.c_stat, ret.motivo
    if ret.ok:
        nota.situacao = "cancelada"
        nota.xml_cancelamento_path = _gravar(f"nfe/{e.cnpj}/{nota.chave}-canc.xml", ret.xml)
    db.commit()
    db.refresh(nota)
    if nota.situacao != "cancelada":
        raise ErroEmissao(f"A SEFAZ recusou o cancelamento: {ret.c_stat} {ret.motivo}")
    return nota


def _utc(dt):
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def saida(n: NotaMercadoria) -> dict:
    return {
        "id": n.id, "modelo": n.modelo, "tipo": "nfce" if n.modelo == 65 else "nfe",
        "situacao": n.situacao, "ambiente": "producao" if n.ambiente == PRODUCAO else "homologacao",
        "serie": n.serie, "numero": n.numero, "chave": n.chave, "protocolo": n.protocolo,
        "c_stat": n.c_stat, "mensagem": n.mensagem, "referencia": n.referencia,
        "natureza": n.natureza, "valor": float(n.valor), "destinatario": n.destinatario,
        "itens": n.itens, "pagamento": n.pagamento, "qr_code": n.qr_code, **{k: (n.extras or {}).get(k) for k in EXTRAS},
        "criado_em": _utc(n.criado_em).isoformat() if n.criado_em else None,
        "autorizada_em": _utc(n.autorizada_em).isoformat() if n.autorizada_em else None,
        "links": {
            "xml": f"/api/v1/{'nfce' if n.modelo == 65 else 'nfe'}/{n.id}/xml",
        },
    }


def danfe_pdf(n: NotaMercadoria) -> tuple[str, bytes]:
    """(nome do arquivo, PDF) do DANFE da NF-e autorizada (ou cancelada, com a marca)."""
    from app.nfe import danfe
    if n.modelo != 55:
        raise ErroEmissao("O DANFE é da NF-e (modelo 55).", 422)
    arq = config().dados_dir / n.xml_path if n.xml_path else None
    if arq is None or not arq.is_file():
        raise ErroEmissao("A nota ainda não foi autorizada.", 409)
    return f"NFe_{n.numero}.pdf", danfe.gerar(arq.read_bytes(), cancelada=n.situacao == "cancelada",
                                              logo=logo_da_empresa(n.empresa_id))


def logo_da_empresa(empresa_id: int) -> bytes | None:
    from app.core.db import nova_sessao
    with nova_sessao() as db:
        cfg = db.get(EmissorNfe, empresa_id)
        caminho = cfg.logo_path if cfg else None
    arq = config().dados_dir / caminho if caminho else None
    return arq.read_bytes() if arq is not None and arq.is_file() else None


def gravar_logo(db: Session, e: Empresa, conteudo: bytes) -> str:
    """Confere a imagem (PNG, JPG ou WebP), reduz para no máximo 600 x 300 e guarda como PNG."""
    from io import BytesIO

    from PIL import Image, UnidentifiedImageError
    if len(conteudo) > 2 * 1024 * 1024:
        raise ErroEmissao("A logo pode ter até 2 MB.")
    try:
        img = Image.open(BytesIO(conteudo))
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise ErroEmissao("Envie a logo em PNG, JPG ou WebP.")
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ErroEmissao("Não deu para ler a imagem. Envie a logo em PNG, JPG ou WebP.") from None
    img = img.convert("RGBA")
    img.thumbnail((600, 300))
    saida = BytesIO()
    img.save(saida, format="PNG", optimize=True)
    cfg = config_nfe(db, e)
    caminho = _gravar(f"nfe/{e.cnpj}/logo.png", saida.getvalue())
    cfg.logo_path = caminho
    db.commit()
    return caminho
