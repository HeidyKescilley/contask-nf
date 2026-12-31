"""Emissor de NFS-e: cadastros (empresas emissoras, dados do prestador, serviços e tomadores)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.escopo import escritorio_atual
from app.api.notas import EnvioEmailIn, EnvioWhatsappIn, enviar_pacote, enviar_pacote_whatsapp
from app.core import brasilapi
from app.core.certificados import situacao_validade
from app.core.db import sessao
from app.emissor import tabelas
from app.emissor import textos
from app.emissor.motor import ISSNET_DF, NACIONAL, SEM_HOMOLOGACAO, ambiente, canal, eh_simples, nome_canal, pendencia_canal, producao_disponivel
from app.fiscal.documentos import cnpj_valido, cpf_valido, raiz_cnpj
from app.models import Certificado, EmissorEmpresa, Empresa, NotaEmitida, ServicoEmissor, SyncEstado, Tomador

router = APIRouter(prefix="/api/emissor", tags=["emissor"])

OP_SIMPLES = {"1", "2", "3"}       # não optante | MEI | ME/EPP
REG_AP_TRIB_SN = {"1", "2", "3"}
REG_ESP_TRIB = {"0", "1", "2", "3", "4", "5", "6", "9"}


# ---------------------------------------------------------------------------
# Esquemas
# ---------------------------------------------------------------------------

class ConfigIn(BaseModel):
    inscricao_municipal: str | None = None
    op_simples: str
    reg_ap_trib_sn: str | None = None
    reg_esp_trib: str = "0"
    serie: str = "1"
    proximo_numero: int = Field(1, ge=1)
    cod_municipio: str | None = None
    percentual_tributos: Decimal | None = Field(None, ge=0, le=100)
    regime_tributario: str | None = None
    texto_fixo: str | None = Field(None, max_length=1000)


REGIMES = {"simples", "presumido", "real"}


class EmissaoLote(BaseModel):
    empresa_ids: list[int]
    emite: bool


class CodigosServicoIn(BaseModel):
    """Códigos do serviço informados na própria nota (duplicar sem ter o serviço cadastrado)."""
    ctribnac: str
    cnbs: str
    ctribmun: str | None = None
    cindop: str | None = None
    cclasstrib: str | None = None


class ServicoIn(CodigosServicoIn):
    descricao: str
    nome: str | None = None  # nome curto para escolher numa lista (não vai na nota)
    ativo: bool = True


class TomadorIn(BaseModel):
    documento: str
    nome: str
    inscricao_municipal: str | None = None
    cep: str | None = None
    cod_municipio: str | None = None
    municipio: str | None = None
    uf: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    telefone: str | None = None
    email: str | None = None
    # Tomador no exterior (pais diferente de BR): NIF ou motivo de não ter, e endereço no exterior
    pais: str | None = None
    nif: str | None = None
    nao_nif: str | None = None
    cod_postal: str | None = None
    cidade: str | None = None
    estado_provincia: str | None = None
    # NF-e: situação no ICMS (1 contribuinte, 2 isento, 9 não contribuinte) e inscrição estadual.
    # Só mudam quando vêm no pedido (a tela da NFS-e não manda e não apaga).
    indicador_ie: str | None = Field(None, pattern="^[129]$")
    inscricao_estadual: str | None = Field(None, max_length=20)


class ComercioExteriorIn(BaseModel):
    """Grupo comExt da nota com tomador no exterior (códigos do leiaute da NFS-e)."""
    moeda: str = "220"
    valor_moeda: Decimal = Field(gt=0)
    modo: str = Field("1", pattern="^[1-6]$")
    vinculo: str = Field("0", pattern="^[0-69]$")
    mec_prestador: str = Field("01", pattern="^0[1-8]$")
    mec_tomador: str = Field("01", pattern="^(0[1-9]|1[0-9]|2[0-6])$")
    mov_temp_bens: str = Field("1", pattern="^[1-3]$")
    mdic: str = Field("0", pattern="^[01]$")
    exportacao: bool = False  # tribISSQN = 3: o resultado do serviço se verifica no exterior


# Moedas mais usadas (tabela de moedas do Banco Central); outra moeda pode ser informada pelo código de 3 dígitos
MOEDAS = [("220", "Dólar dos Estados Unidos"), ("978", "Euro"), ("540", "Libra esterlina"), ("470", "Iene"),
          ("425", "Franco suíço"), ("706", "Peso argentino")]


# ---------------------------------------------------------------------------
# Auxiliares
# ---------------------------------------------------------------------------

def _dig(v: str | None) -> str:
    return re.sub(r"\D", "", v or "")


def _txt(v: str | None) -> str | None:
    v = re.sub(r"\s+", " ", v or "").strip()
    return v or None


def _empresa(db: Session, empresa_id: int, esc: int) -> Empresa:
    e = db.get(Empresa, empresa_id)
    if e is None or e.escritorio_id != esc:
        raise HTTPException(404, "Empresa não encontrada.")
    return e


def config_prestador(db: Session, e: Empresa) -> EmissorEmpresa:
    """Dados de prestador; na primeira vez, o regime vem do Simples informado pela BrasilAPI."""
    c = db.get(EmissorEmpresa, e.id)
    if c is None:
        d = e.dados_brasilapi or {}
        if d.get("opcao_pelo_mei"):
            op, ap = "2", None
        elif d.get("opcao_pelo_simples"):
            op, ap = "3", "1"
        else:
            op, ap = "1", None
        ibge = d.get("codigo_municipio_ibge")
        c = EmissorEmpresa(empresa_id=e.id, op_simples=op, reg_ap_trib_sn=ap, reg_esp_trib="0", serie="1", proximo_numero=1, producao_liberada=True,
                           cod_municipio=str(ibge) if ibge else None)
        db.add(c)
        db.flush()
    return c


def certificado_proprio(db: Session, e: Empresa) -> Certificado | None:
    """e-CNPJ da própria empresa (mesma raiz de CNPJ)."""
    if not (e.is_contabilidade or e.modo_certificado == "proprio") or not e.certificado_id:
        return None
    c = db.get(Certificado, e.certificado_id)
    if c is None or c.tipo != "e-CNPJ" or raiz_cnpj(c.titular_doc) != raiz_cnpj(e.cnpj):
        return None
    return c


def certificado_procuracao(db: Session, e: Empresa) -> Certificado | None:
    """Certificado da contabilidade, para empresa que entrou por procuração.

    Desde 01/11/2026 a Sefin de produção aceita a DPS assinada pelo procurador. A produção restrita
    ainda recusa (E0718). O cancelamento por procuração (autor = prestador, assinado pelo procurador) é aceito
    em produção desde dez/2026 (testado em 08/12/2026); antes dava E0812.
    """
    from app.core import procuracao
    # Com dois certificados na contabilidade, vale o que a busca no ADN confirmou ter a procuração da empresa
    return procuracao.certificado_procurador(db, e)


def certificado_emissor(db: Session, e: Empresa) -> Certificado | None:
    """Certificado que assina a DPS: o da própria empresa ou, por procuração, o da contabilidade."""
    return certificado_proprio(db, e) or certificado_procuracao(db, e)


def emite_por_procuracao(db: Session, e: Empresa) -> bool:
    return certificado_proprio(db, e) is None and certificado_procuracao(db, e) is not None


def ja_usou_emissor(db: Session, e: Empresa, servicos: int) -> bool:
    """A empresa já emitiu nota ou tem serviço cadastrado: se estiver desmarcada, provavelmente foi sem querer."""
    return servicos > 0 or db.scalar(select(NotaEmitida.id).where(NotaEmitida.empresa_id == e.id).limit(1)) is not None


def _item_empresa(db: Session, e: Empresa) -> dict:
    cfg = db.get(EmissorEmpresa, e.id)
    cert = certificado_emissor(db, e)
    procuracao = emite_por_procuracao(db, e)
    n_serv = db.scalar(select(func.count()).select_from(ServicoEmissor)
                       .where(ServicoEmissor.empresa_id == e.id, ServicoEmissor.ativo)) or 0
    pendencias = []
    if cert is None:
        pendencias.append("Cadastre o certificado A1 da empresa ou use a procuração (certificado da contabilidade).")
    elif situacao_validade(cert.validade) == "vencido":
        pendencias.append(f"O certificado venceu em {cert.validade:%d/%m/%Y}.")
    if cfg is not None and not cfg.cod_municipio:
        from app.emissor.municipio import garantir_municipio
        if not garantir_municipio(db, e, cfg):
            pendencias.append("Não foi possível descobrir o código IBGE do município da empresa. Confira o município e "
                              "a UF no cadastro da empresa ou informe o código nos dados do prestador.")
    pend_canal = pendencia_canal(db, e, cfg)
    if pend_canal:
        pendencias.append(pend_canal)
    if not e.ativa:
        pendencias.append("A empresa está inativa.")
    avisos = []
    if regime_regular(cfg):
        sem_codigos = db.scalar(select(func.count()).select_from(ServicoEmissor).where(
            ServicoEmissor.empresa_id == e.id, ServicoEmissor.ativo,
            or_(ServicoEmissor.cindop.is_(None), ServicoEmissor.cclasstrib.is_(None)))) or 0
        if sem_codigos:
            avisos.append(f"{sem_codigos} serviço(s) sem cIndOp e cClassTrib. Empresa fora do Simples precisa do grupo "
                          "IBS/CBS na nota: edite o serviço para emitir com ele.")
    if e.emite_nfse and n_serv == 0:
        avisos.append("Nenhum serviço cadastrado. Cadastre um abaixo ou duplique uma nota já emitida: os códigos do "
                      "serviço vêm da própria nota.")
    if procuracao and canal(cfg) == NACIONAL:
        if ambiente(cfg) == 2:
            pendencias.append("Emissão por procuração só é aceita em produção: a homologação da Sefin recusa (E0718). "
                              "Escolha Produção no ambiente de emissão ou cadastre o certificado da empresa.")
        avisos.append("Emite e cancela com o certificado da contabilidade (procuração).")
        sync = db.get(SyncEstado, e.id)
        if sync is not None and sync.situacao == "sem_procuracao":
            avisos.append("A busca no ADN indica procuração pendente: confira se ela inclui os serviços da NFS-e.")
    return {
        "id": e.id, "cnpj": e.cnpj, "razao_social": e.razao_social, "nome_fantasia": e.nome_fantasia,
        "apelido": e.apelido, "uf": e.uf, "municipio": e.municipio, "ativa": e.ativa,
        "is_contabilidade": e.is_contabilidade, "emite_nfse": e.emite_nfse,
        "ja_usou_emissor": ja_usou_emissor(db, e, n_serv),
        "certificado": None if cert is None else {
            "titular_nome": cert.titular_nome, "titular_doc": cert.titular_doc, "validade": cert.validade,
            "situacao": situacao_validade(cert.validade), "procuracao": procuracao,
            "filial": not procuracao and cert.titular_doc != e.cnpj},
        "servicos": n_serv,
        "config": None if cfg is None else {
            "inscricao_municipal": cfg.inscricao_municipal, "op_simples": cfg.op_simples,
            "reg_ap_trib_sn": cfg.reg_ap_trib_sn, "reg_esp_trib": cfg.reg_esp_trib,
            "serie": cfg.serie, "proximo_numero": cfg.proximo_numero, "cod_municipio": cfg.cod_municipio,
            "percentual_tributos": float(cfg.percentual_tributos) if cfg.percentual_tributos is not None else None,
            "producao_liberada": cfg.producao_liberada, "regime_tributario": cfg.regime_tributario,
            "simples": eh_simples(cfg), "exige_ibscbs": regime_regular(cfg), "texto_fixo": cfg.texto_fixo},
        "ambiente": ambiente(cfg),
        "canal": canal(cfg),
        "pendencias": pendencias,
        "avisos": avisos,
        "pronta": e.emite_nfse and not pendencias,
    }


def _servico_out(s: ServicoEmissor) -> dict:
    serv = tabelas.servico(s.ctribnac)
    return {
        "id": s.id, "empresa_id": s.empresa_id, "nome": s.nome, "rotulo": rotulo_servico(s), "descricao": s.descricao,
        "ctribnac": s.ctribnac,
        "ctribnac_formatado": tabelas.formatar_ctribnac(s.ctribnac),
        "ctribnac_descricao": serv["descricao"] if serv else None,
        "cnbs": s.cnbs, "cnbs_formatado": tabelas.formatar_nbs(s.cnbs), "cnbs_descricao": tabelas.nbs_descricao(s.cnbs),
        "ctribmun": s.ctribmun, "cindop": s.cindop, "cclasstrib": s.cclasstrib, "ativo": s.ativo,
        "atualizado_em": s.atualizado_em,
    }


def rotulo_servico(s: ServicoEmissor) -> str:
    """Como o serviço aparece numa lista: o nome curto ou, sem ele, o começo da descrição."""
    if s.nome:
        return s.nome
    d = " ".join((s.descricao or "").split())
    return d if len(d) <= 80 else d[:77].rstrip() + "..."


def _validar_servico(d: ServicoIn) -> dict:
    descricao = (d.descricao or "").strip()
    if not descricao:
        raise HTTPException(422, "Informe a descrição do serviço.")
    if len(descricao) > 2000:
        raise HTTPException(422, "A descrição pode ter no máximo 2.000 caracteres.")
    nome = " ".join((d.nome or "").split()) or None
    if nome and len(nome) > 80:
        raise HTTPException(422, "O nome do serviço pode ter no máximo 80 caracteres.")
    return {"nome": nome, "descricao": descricao, **_validar_codigos(d), "ativo": d.ativo}


def validar_ibscbs(cindop: str | None, cclasstrib: str | None) -> dict:
    """cIndOp e cClassTrib: 6 dígitos e presentes nas tabelas oficiais que valem para a NFS-e."""
    campos = {}
    for nome, v, rotulo, achar in (("cindop", cindop, "O indicador da operação (cIndOp)", tabelas.cindop),
                                   ("cclasstrib", cclasstrib, "A classificação tributária (cClassTrib)", tabelas.cclasstrib)):
        v = _dig(v)
        if v and len(v) != 6:
            raise HTTPException(422, f"{rotulo} deve ter 6 dígitos.")
        if v and achar(v) is None:
            raise HTTPException(422, f"{rotulo} {v} não está entre os códigos que valem para a NFS-e. Escolha um da lista.")
        if nome == "cclasstrib" and v in tabelas.SO_PESSOA_FISICA:
            raise HTTPException(422, f"O cClassTrib {v} é só para prestador pessoa física (autônomo ou nanoempreendedor).")
        campos[nome] = v or None
    return campos


def _validar_codigos(d: CodigosServicoIn) -> dict:
    ctrib, nbs = _dig(d.ctribnac), _dig(d.cnbs)
    if tabelas.servico(ctrib) is None:
        raise HTTPException(422, "Código de tributação nacional não encontrado na lista oficial (LC 116).")
    if len(nbs) != 9 or tabelas.nbs_descricao(nbs) is None:
        raise HTTPException(422, "Código NBS não encontrado na tabela oficial (NBS 2.0).")
    campos = {"ctribnac": ctrib, "cnbs": nbs}
    campos.update(validar_ibscbs(d.cindop, d.cclasstrib))
    mun = _dig(d.ctribmun)
    if len(mun) > 10:
        raise HTTPException(422, "O código municipal deve ter até 10 dígitos (3 no padrão nacional; até 10 no ISSNet do DF).")
    campos["ctribmun"] = mun or None
    return campos


def _tomador_out(t: Tomador) -> dict:
    return {c: getattr(t, c) for c in ("id", "documento", "nome", "inscricao_municipal", "cep", "cod_municipio",
                                       "municipio", "uf", "logradouro", "numero", "complemento", "bairro",
                                       "telefone", "email", "pais", "nif", "nao_nif", "cod_postal", "cidade",
                                       "estado_provincia", "indicador_ie", "inscricao_estadual", "atualizado_em")}


def _documento(v: str) -> str:
    d = _dig(v)
    if (len(d) == 14 and cnpj_valido(d)) or (len(d) == 11 and cpf_valido(d)):
        return d
    raise HTTPException(422, "CNPJ ou CPF inválido: confira os dígitos.")


def _paises() -> dict[str, str]:
    from app.fiscal.danfse import _ibge
    return _ibge()["paises"]


def _validar_tomador_exterior(d: TomadorIn, nome: str) -> dict:
    """Tomador no exterior: país ISO (nunca BR), NIF ou motivo, e endereço completo (E0242)."""
    pais = (_txt(d.pais) or "").upper()
    if pais not in _paises() or pais == "BR":
        raise HTTPException(422, "Escolha o país do tomador no exterior.")
    nif = _txt(d.nif)
    nao_nif = (_txt(d.nao_nif) or "") if not nif else ""
    if not nif and nao_nif not in ("1", "2"):
        raise HTTPException(422, "Informe o NIF do tomador (identificação fiscal no país dele) ou o motivo de não ter.")
    if nif and len(nif) > 40:
        raise HTTPException(422, "O NIF pode ter até 40 caracteres.")
    campos = {k: _txt(getattr(d, k)) for k in ("cod_postal", "cidade", "estado_provincia", "logradouro", "numero", "bairro")}
    if not all(campos.values()):
        raise HTTPException(422, "Tomador no exterior: informe código postal, cidade, estado ou província, logradouro, "
                                 "número e bairro (a Sefin exige o endereço completo, E0242).")
    fone, email = _dig(d.telefone), _txt(d.email)
    if fone and not 6 <= len(fone) <= 20:
        raise HTTPException(422, "Telefone inválido.")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "E-mail inválido.")
    chave = re.sub(r"[^A-Z0-9]", "", (nif or nome).upper())[:36]
    return {"documento": f"EX{pais}{chave}"[:40], "nome": nome[:300], "pais": pais, "nif": nif, "nao_nif": nao_nif or None,
            "cod_postal": campos["cod_postal"][:11], "cidade": campos["cidade"][:60],
            "estado_provincia": campos["estado_provincia"][:60], "logradouro": campos["logradouro"],
            "numero": campos["numero"], "bairro": campos["bairro"], "complemento": _txt(d.complemento),
            "telefone": fone or None, "email": email, "inscricao_municipal": None, "cep": None, "cod_municipio": None,
            "municipio": None, "uf": None}


def _validar_tomador(d: TomadorIn) -> dict:
    nome = _txt(d.nome)
    if not nome:
        raise HTTPException(422, "Informe o nome ou a razão social do tomador.")
    if (_txt(d.pais) or "BR").upper() != "BR":
        return _validar_tomador_exterior(d, nome)
    campos = {"documento": _documento(d.documento), "nome": nome[:300],
              "pais": None, "nif": None, "nao_nif": None, "cod_postal": None, "cidade": None, "estado_provincia": None}
    cep, mun, fone = _dig(d.cep), _dig(d.cod_municipio), _dig(d.telefone)
    if cep and len(cep) != 8:
        raise HTTPException(422, "O CEP deve ter 8 dígitos.")
    if mun and len(mun) != 7:
        raise HTTPException(422, "O código IBGE do município deve ter 7 dígitos.")
    if fone and not 6 <= len(fone) <= 20:
        raise HTTPException(422, "Telefone inválido: informe DDD e número.")
    email = _txt(d.email)
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "E-mail inválido.")
    if any([cep, mun, _txt(d.logradouro)]) and not (cep and mun and _txt(d.logradouro) and _txt(d.numero) and _txt(d.bairro)):
        raise HTTPException(422, "Endereço incompleto: informe CEP, município, logradouro, número e bairro, ou deixe o endereço em branco.")
    campos.update(cep=cep or None, cod_municipio=mun or None, telefone=fone or None, email=email,
                  inscricao_municipal=_txt(d.inscricao_municipal), municipio=_txt(d.municipio),
                  uf=(_txt(d.uf) or "").upper()[:2] or None, logradouro=_txt(d.logradouro),
                  numero=_txt(d.numero), complemento=_txt(d.complemento), bairro=_txt(d.bairro))
    if {"indicador_ie", "inscricao_estadual"} & d.model_fields_set:
        ie = re.sub(r"[^0-9A-Za-z]", "", d.inscricao_estadual or "").upper() or None
        ind = d.indicador_ie or ("2" if ie == "ISENTO" else "1" if ie else "9")
        if ind == "1" and (not ie or ie == "ISENTO"):
            raise HTTPException(422, "Contribuinte do ICMS: informe a inscrição estadual.")
        campos.update(indicador_ie=ind, inscricao_estadual=ie if ind == "1" else None)
    return campos


def tomador_da_brasilapi(bruto: dict) -> dict:
    tipo = _txt(bruto.get("descricao_tipo_de_logradouro"))
    logr = _txt(bruto.get("logradouro"))
    if tipo and logr and not logr.upper().startswith(tipo.upper()):
        logr = f"{tipo} {logr}"
    ibge = bruto.get("codigo_municipio_ibge")
    return {
        "nome": _txt(bruto.get("razao_social")), "cep": _dig(bruto.get("cep")) or None,
        "cod_municipio": str(ibge) if ibge else None,
        "municipio": brasilapi._titulo(bruto.get("municipio")), "uf": _txt(bruto.get("uf")),
        "logradouro": logr, "numero": _txt(bruto.get("numero")) or "S/N",
        "complemento": _txt(bruto.get("complemento")), "bairro": _txt(bruto.get("bairro")),
        "telefone": _dig(bruto.get("ddd_telefone_1")) or None,
        "email": (_txt(bruto.get("email")) or "").lower() or None,
    }


# ---------------------------------------------------------------------------
# Empresas emissoras
# ---------------------------------------------------------------------------

@router.get("/empresas")
def listar_empresas(db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    empresas = db.scalars(select(Empresa).where(Empresa.escritorio_id == esc)
                          .order_by(Empresa.is_contabilidade.desc(), Empresa.razao_social))
    return [_item_empresa(db, e) for e in empresas]


@router.put("/empresas/emissao")
def definir_emissao(dados: EmissaoLote, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    ids = set(dados.empresa_ids)
    if not ids:
        raise HTTPException(422, "Selecione pelo menos uma empresa.")
    empresas = list(db.scalars(select(Empresa).where(Empresa.escritorio_id == esc, Empresa.id.in_(ids))))
    if len(empresas) != len(ids):
        raise HTTPException(404, "Empresa não encontrada.")
    for e in empresas:
        e.emite_nfse = dados.emite
        if dados.emite:
            config_prestador(db, e)
    db.commit()
    return {"atualizadas": len(empresas)}


@router.get("/empresas/{empresa_id}")
def obter_empresa(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = _empresa(db, empresa_id, esc)
    config_prestador(db, e)
    db.commit()
    return _item_empresa(db, e)


def validar_config(dados: ConfigIn) -> dict:
    """Confere os dados de prestador (tela, assistente e MCP) e devolve os campos normalizados."""
    regime = dados.regime_tributario or None
    if regime is not None and regime not in REGIMES:
        raise HTTPException(422, "Regime tributário inválido.")
    op, ap = dados.op_simples, dados.reg_ap_trib_sn or None
    if regime in ("presumido", "real"):
        op, ap = "1", None  # fora do Simples
    elif regime == "simples" and op not in ("2", "3"):
        raise HTTPException(422, "Empresa do Simples Nacional: escolha ME/EPP ou MEI.")
    if op not in OP_SIMPLES:
        raise HTTPException(422, "Situação no Simples Nacional inválida.")
    if op == "3":
        if ap not in REG_AP_TRIB_SN:
            raise HTTPException(422, "Para ME/EPP do Simples, informe o regime de apuração dos tributos.")
    elif ap:
        raise HTTPException(422, "O regime de apuração do Simples só vale para ME/EPP optante.")
    if dados.reg_esp_trib not in REG_ESP_TRIB:
        raise HTTPException(422, "Regime especial de tributação inválido.")
    serie = _dig(dados.serie)
    if not serie or not 1 <= int(serie) <= 49999:
        raise HTTPException(422, "A série deve estar entre 1 e 49999 (faixa de aplicativo próprio).")
    im = _txt(dados.inscricao_municipal)
    if im and len(im) > 15:
        raise HTTPException(422, "A inscrição municipal pode ter no máximo 15 caracteres.")
    mun = _dig(dados.cod_municipio)
    if mun and len(mun) != 7:
        raise HTTPException(422, "O código IBGE do município deve ter 7 dígitos.")
    campos = {"regime_tributario": regime, "op_simples": op, "reg_ap_trib_sn": ap, "reg_esp_trib": dados.reg_esp_trib,
              "serie": str(int(serie)), "proximo_numero": dados.proximo_numero, "inscricao_municipal": im,
              "cod_municipio": mun or None, "percentual_tributos": dados.percentual_tributos}
    if "texto_fixo" in dados.model_fields_set:
        campos["texto_fixo"] = " ".join((dados.texto_fixo or "").split()) or None
    return campos


def aplicar_config(c: EmissorEmpresa, campos: dict) -> None:
    for k, v in campos.items():
        if k == "cod_municipio":
            v = v or c.cod_municipio
        setattr(c, k, v)


@router.put("/empresas/{empresa_id}/config")
def salvar_config(empresa_id: int, dados: ConfigIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = _empresa(db, empresa_id, esc)
    campos = validar_config(dados)
    aplicar_config(config_prestador(db, e), campos)
    db.commit()
    return _item_empresa(db, e)


# ---------------------------------------------------------------------------
# Serviços
# ---------------------------------------------------------------------------

@router.get("/empresas/{empresa_id}/servicos")
def listar_servicos(empresa_id: int, inativos: bool = False, db: Session = Depends(sessao),
                    esc: int = Depends(escritorio_atual)):
    _empresa(db, empresa_id, esc)
    stmt = select(ServicoEmissor).where(ServicoEmissor.empresa_id == empresa_id)
    if not inativos:
        stmt = stmt.where(ServicoEmissor.ativo)
    return [_servico_out(s) for s in db.scalars(stmt.order_by(ServicoEmissor.ativo.desc(), ServicoEmissor.descricao))]


@router.post("/empresas/{empresa_id}/servicos", status_code=201)
def criar_servico(empresa_id: int, dados: ServicoIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    _empresa(db, empresa_id, esc)
    s = ServicoEmissor(empresa_id=empresa_id, **_exigir_ibscbs(db, empresa_id, _validar_servico(dados)))
    db.add(s)
    db.commit()
    return _servico_out(s)


def regime_regular(cfg: EmissorEmpresa | None) -> bool:
    """Fora do Simples: a DPS leva o grupo IBS/CBS (ver dps.exige_ibscbs)."""
    return cfg is not None and cfg.op_simples == "1"


def _exigir_ibscbs(db: Session, empresa_id: int, campos: dict) -> dict:
    if regime_regular(db.get(EmissorEmpresa, empresa_id)) and campos.get("ativo", True) and not (
            campos.get("cindop") and campos.get("cclasstrib")):
        raise HTTPException(422, "Empresa fora do Simples: informe o cIndOp e o cClassTrib (IBS/CBS). "
                                 "As sugestões vêm da NBS escolhida.")
    return campos


def _servico(db: Session, servico_id: int, esc: int) -> ServicoEmissor:
    s = db.get(ServicoEmissor, servico_id)
    if s is None or db.get(Empresa, s.empresa_id).escritorio_id != esc:
        raise HTTPException(404, "Serviço não encontrado.")
    return s


@router.put("/servicos/{servico_id}")
def editar_servico(servico_id: int, dados: ServicoIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    s = _servico(db, servico_id, esc)
    for k, v in _exigir_ibscbs(db, s.empresa_id, _validar_servico(dados)).items():
        setattr(s, k, v)
    db.commit()
    return _servico_out(s)


@router.delete("/servicos/{servico_id}", status_code=204)
def excluir_servico(servico_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    db.delete(_servico(db, servico_id, esc))
    db.commit()


# ---------------------------------------------------------------------------
# Tabelas oficiais
# ---------------------------------------------------------------------------

@router.get("/codigos/servicos")
def codigos_servicos(q: str = "", limite: int = Query(30, ge=1, le=400)):
    return tabelas.buscar_servicos(q, limite)


@router.get("/codigos/nbs")
def codigos_nbs(q: str = "", limite: int = Query(30, ge=1, le=200)):
    return tabelas.buscar_nbs(q, limite)


@router.get("/codigos/exterior")
def codigos_exterior():
    """Países (ISO 2, sem o Brasil) e moedas mais usadas para tomador no exterior."""
    import unicodedata
    sem_acento = lambda t: unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()  # noqa: E731
    paises = sorted(((c, n) for c, n in _paises().items() if c != "BR"), key=lambda x: sem_acento(x[1]))
    return {"paises": [{"codigo": c, "nome": n} for c, n in paises],
            "moedas": [{"codigo": c, "nome": n} for c, n in MOEDAS]}


@router.get("/codigos/municipios")
def codigos_municipios(uf: str = ""):
    """Municípios da UF (código IBGE e nome), para escolher na tela em vez de digitar o código."""
    from app.core import ibge
    return ibge.lista(uf)


@router.get("/codigos/ibscbs")
def codigos_ibscbs(ctribnac: str = "", cnbs: str = ""):
    """cIndOp e cClassTrib que valem para a NFS-e, com os sugeridos para o serviço (Anexo VIII) primeiro."""
    return tabelas.opcoes_ibscbs(_dig(ctribnac) or None, _dig(cnbs) or None)


@router.get("/codigos/sugestoes/{ctribnac}")
def codigos_sugestoes(ctribnac: str):
    return tabelas.sugestoes(_dig(ctribnac))


@router.get("/codigos/ctribmun-df")
def codigos_ctribmun_df(q: str = "", ctribnac: str | None = None, limite: int = Query(40, ge=1, le=300)):
    """cTribMun do DF (ISSNet), com os ligados ao código nacional do serviço primeiro."""
    from app.emissor.issnet import ctribmun_df
    return ctribmun_df.buscar(q, _dig(ctribnac) or None, limite)


# ---------------------------------------------------------------------------
# RPS do ISSNet do DF
# ---------------------------------------------------------------------------

def _empresa_issnet(db: Session, empresa_id: int, esc: int) -> tuple[Empresa, EmissorEmpresa]:
    e = _empresa(db, empresa_id, esc)
    cfg = db.get(EmissorEmpresa, e.id)
    if canal(cfg) != ISSNET_DF:
        raise HTTPException(409, "Esta empresa emite pela Sefin Nacional: não usa RPS do ISSNet.")
    return e, cfg


@router.get("/empresas/{empresa_id}/rps")
def resumo_rps(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.emissor.issnet import rps
    e, cfg = _empresa_issnet(db, empresa_id, esc)
    return rps.resumo(db, e.id, ambiente(cfg)).como_dict()


@router.post("/empresas/{empresa_id}/rps/atualizar")
def atualizar_rps(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Lê no ISSNet a lista de RPS liberados (só leitura) e devolve o resumo."""
    from app.core.certificados import carregar_pfx
    from app.emissor import motor
    from app.emissor.issnet import rps
    e, cfg = _empresa_issnet(db, empresa_id, esc)
    pend = pendencia_canal(db, e, cfg)
    if pend:
        raise HTTPException(422, pend)
    amb = ambiente(cfg)
    pfx, senha = carregar_pfx(certificado_emissor(db, e))
    with motor._trava(e.id), motor.fabrica_issnet(amb, pfx, senha) as cli:
        sinc = rps.sincronizar(db, e.id, e.cnpj, cfg.inscricao_municipal, amb, cli)
    if sinc.erro:
        raise HTTPException(502, sinc.erro)
    return rps.resumo(db, e.id, amb).como_dict()


# ---------------------------------------------------------------------------
# Tomadores
# ---------------------------------------------------------------------------

@router.get("/tomadores")
def listar_tomadores(q: str = "", db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    stmt = select(Tomador).where(Tomador.escritorio_id == esc)
    if q.strip():
        conds = [Tomador.nome.ilike(f"%{q.strip()}%")]
        if _dig(q):
            conds.append(Tomador.documento.like(f"%{_dig(q)}%"))
        stmt = stmt.where(or_(*conds))
    return [_tomador_out(t) for t in db.scalars(stmt.order_by(Tomador.nome).limit(200))]


@router.get("/tomadores/consulta/{documento}")
def consultar_tomador(documento: str, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Primeiro os tomadores já salvos; se for CNPJ novo, a BrasilAPI. Nada é gravado aqui."""
    doc = _documento(documento)
    salvo = db.scalar(select(Tomador).where(Tomador.escritorio_id == esc, Tomador.documento == doc))
    if salvo:
        return {"origem": "salvo", "tomador": _tomador_out(salvo), "aviso": None}
    if len(doc) == 11:
        return {"origem": "manual", "tomador": {"documento": doc}, "aviso": "CPF não é consultado: preencha os dados."}
    try:
        dados = brasilapi.consultar(doc)
    except brasilapi.BrasilApiErro as ex:
        return {"origem": "manual", "tomador": {"documento": doc}, "aviso": str(ex)}
    aviso = None
    if dados.get("situacao_cadastral") and dados["situacao_cadastral"] != "ATIVA":
        aviso = f"A situação cadastral na Receita é {dados['situacao_cadastral']}."
    return {"origem": "brasilapi", "tomador": {"documento": doc, **tomador_da_brasilapi(dados["bruto"])}, "aviso": aviso}


@router.post("/tomadores", status_code=201)
def salvar_tomador(dados: TomadorIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Cria ou atualiza pelo CNPJ/CPF."""
    campos = _validar_tomador(dados)
    t = db.scalar(select(Tomador).where(Tomador.escritorio_id == esc, Tomador.documento == campos["documento"]))
    if t is None:
        t = Tomador(escritorio_id=esc)
        db.add(t)
    for k, v in campos.items():
        setattr(t, k, v)
    db.commit()
    return _tomador_out(t)


def _tomador(db: Session, tomador_id: int, esc: int) -> Tomador:
    t = db.get(Tomador, tomador_id)
    if t is None or t.escritorio_id != esc:
        raise HTTPException(404, "Tomador não encontrado.")
    return t


@router.put("/tomadores/{tomador_id}")
def editar_tomador(tomador_id: int, dados: TomadorIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    t = _tomador(db, tomador_id, esc)
    campos = _validar_tomador(dados)
    outro = db.scalar(select(Tomador).where(Tomador.escritorio_id == esc, Tomador.documento == campos["documento"],
                                            Tomador.id != t.id))
    if outro:
        raise HTTPException(409, "Já existe um tomador salvo com esse CNPJ/CPF.")
    for k, v in campos.items():
        setattr(t, k, v)
    db.commit()
    return _tomador_out(t)


@router.delete("/tomadores/{tomador_id}", status_code=204)
def excluir_tomador(tomador_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    db.delete(_tomador(db, tomador_id, esc))
    db.commit()


# ---------------------------------------------------------------------------
# Emissão
# ---------------------------------------------------------------------------

class SubstituicaoIn(BaseModel):
    nota_id: int | None = None       # nota emitida pelo Contask
    nota_adn_id: int | None = None   # nota prestada que veio do ADN (emitida fora do Contask)
    motivo: str = Field(pattern="^(01|02|03|04|05|99)$")
    justificativa: str = Field(min_length=15, max_length=255)


CST_PISCOFINS = {"00", "01", "02", "03", "04", "05", "06", "07", "08", "09", "49", "50", "51", "52", "53", "54", "55", "56",
                 "60", "61", "62", "63", "64", "65", "66", "67", "70", "71", "72", "73", "74", "75", "98", "99"}


class PisCofinsIn(BaseModel):
    """Apuração própria do PIS/COFINS (empresa fora do Simples): situação tributária e alíquotas."""
    cst: str = Field(pattern="^[0-9]{2}$")
    aliq_pis: Decimal | None = Field(None, ge=0, lt=100)
    aliq_cofins: Decimal | None = Field(None, ge=0, lt=100)


def _piscofins(p: PisCofinsIn | None) -> dict | None:
    if p is None:
        return None
    if p.cst not in CST_PISCOFINS:
        raise HTTPException(422, f"Situação tributária do PIS/COFINS inválida: {p.cst}.")
    if (p.aliq_pis is None) != (p.aliq_cofins is None):
        raise HTTPException(422, "Informe as duas alíquotas (PIS e COFINS) ou nenhuma.")
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    return {"cst": p.cst, "aliq_pis": f(p.aliq_pis), "aliq_cofins": f(p.aliq_cofins)}


class EnderecoLocalIn(BaseModel):
    """Endereço da obra, do evento ou do imóvel (o município é o do CEP; o código IBGE é opcional)."""
    cep: str
    cod_municipio: str | None = None
    logradouro: str
    numero: str
    complemento: str | None = None
    bairro: str


class ObraIn(BaseModel):
    """Serviços de construção civil (07.02.01, 07.02.02, 07.04.01, 07.05.01...): CNO, CIB ou endereço."""
    cno: str | None = Field(None, max_length=40)
    cib: str | None = Field(None, max_length=12)
    inscricao_imobiliaria: str | None = Field(None, max_length=40)
    endereco: EnderecoLocalIn | None = None


class EventoIn(BaseModel):
    """Item 12 e subitem 17.10: nome, datas e identificação do município ou endereço do evento."""
    nome: str = Field(max_length=255)
    inicio: date
    fim: date
    identificacao: str | None = Field(None, max_length=40)
    endereco: EnderecoLocalIn | None = None


class ImovelIn(BaseModel):
    """cIndOp de operação com imóvel (02xxxx), fora dos códigos de obra: CIB ou endereço do imóvel."""
    cib: str | None = Field(None, max_length=12)
    inscricao_imobiliaria: str | None = Field(None, max_length=40)
    cod_municipio: str | None = None
    endereco: EnderecoLocalIn | None = None


class OperacaoIn(BaseModel):
    """Grupo IBS/CBS: tipo da operação (tpOper), obrigatório em compra de governo e nos subitens 10.05, 15.09, 17.12
    e 25.05; ente governamental (tpEnteGov) e as NFS-e de referência (gRefNFSe, tipos 2 e 3)."""
    tipo: str | None = Field(None, pattern="^[1-5]$")
    ente_governamental: str | None = Field(None, pattern="^[1-4]$")
    notas_referenciadas: list[str] = Field(default_factory=list, max_length=99)


class DocumentoMaterialIn(BaseModel):
    """Documento dos materiais: NF-e ou NFS-e pela chave, ou outro documento pelo número e a descrição."""
    tipo: str = Field(pattern="^(nfe|nfse|outro)$")
    chave: str | None = Field(None, max_length=60)
    numero: str | None = Field(None, max_length=255)
    descricao: str | None = Field(None, max_length=255)
    data: date
    valor_total: Decimal | None = Field(None, ge=0)   # valor do documento; vazio: igual ao usado
    valor_usado: Decimal = Field(gt=0)                # parte que sai da base do ISS desta nota
    fornecedor_documento: str | None = Field(None, max_length=20)
    fornecedor_nome: str | None = Field(None, max_length=300)


class MateriaisIn(BaseModel):
    """Itens 7.02 e 7.05: materiais fornecidos pelo prestador saem da base do ISS (LC 116, art. 7º, § 2º, I).
    O valor total ou os documentos (aí o valor é a soma do usado em cada um)."""
    valor: Decimal | None = Field(None, ge=0)
    documentos: list[DocumentoMaterialIn] = Field(default_factory=list, max_length=100)


GRUPOS_ESPECIAIS = ("obra", "evento", "imovel", "operacao", "materiais")


def especiais_de(d) -> dict | None:
    """obra, evento, imovel, operação e materiais da entrada (EmissaoIn ou o corpo da API pública) para o motor."""
    g = {k: getattr(d, k).model_dump(mode="json") for k in GRUPOS_ESPECIAIS if getattr(d, k, None)}
    return g or None


class EmissaoIn(BaseModel):
    empresa_id: int
    servico_id: int | None = None
    servico: CodigosServicoIn | None = None  # sem serviço cadastrado: os códigos vêm da nota duplicada
    # IBS/CBS desta nota; em branco, valem os do serviço
    cindop: str | None = None
    cclasstrib: str | None = None
    descricao: str | None = None
    competencia: date
    valor: Decimal = Field(gt=0)
    tomador: TomadorIn | None = None
    salvar_tomador: bool = True
    desconto: Decimal = Field(Decimal("0"), ge=0)
    iss_retido: bool = False
    aliquota_iss: Decimal | None = Field(None, gt=0, le=5)
    ret_pis: Decimal = Field(Decimal("0"), ge=0)
    ret_cofins: Decimal = Field(Decimal("0"), ge=0)
    ret_csll: Decimal = Field(Decimal("0"), ge=0)
    ret_irrf: Decimal = Field(Decimal("0"), ge=0)
    ret_cp: Decimal = Field(Decimal("0"), ge=0)
    piscofins: PisCofinsIn | None = None  # fora do Simples: CST e alíquotas do PIS/COFINS (em branco: CST 00)
    cod_municipio_prestacao: str | None = None
    info_complementar: str | None = Field(None, max_length=2000)
    texto_simples: bool = True
    texto_procon: bool = True
    texto_fixo: bool = True
    comercio_exterior: ComercioExteriorIn | None = None  # obrigatório com tomador no exterior
    # Exigidos conforme o código do serviço (ver emissor.especiais); os que o código não pede são ignorados
    obra: ObraIn | None = None
    evento: EventoIn | None = None
    imovel: ImovelIn | None = None
    operacao: OperacaoIn | None = None
    materiais: MateriaisIn | None = None  # só nos itens 7.02 e 7.05
    # Tributação do ISSQN (tribISSQN): 1 tributável, 2 imunidade, 3 exportação, 4 não incidência. Vazio: automático
    tributacao_iss: str | None = Field(None, pattern="^[1-4]$")
    tipo_imunidade: str | None = Field(None, pattern="^[0-5]$")  # só com tributacao_iss = 2
    rascunho_id: int | None = None   # rascunho que vira esta nota (é apagado depois da emissão)
    substituicao: SubstituicaoIn | None = None  # a nota sai como substituta (grupo subst da DPS)


class CancelamentoIn(BaseModel):
    motivo: str
    justificativa: str


def _entrada(d: EmissaoIn):
    from app.emissor.motor import Entrada
    mun = _dig(d.cod_municipio_prestacao)
    if mun and len(mun) != 7:
        raise HTTPException(422, "O código IBGE do local da prestação deve ter 7 dígitos.")
    return Entrada(
        empresa_id=d.empresa_id, servico_id=d.servico_id, descricao=d.descricao, competencia=d.competencia,
        valor=d.valor, tomador=_validar_tomador(d.tomador) if d.tomador else None, salvar_tomador=d.salvar_tomador,
        desconto=d.desconto, iss_retido=d.iss_retido, aliquota_iss=d.aliquota_iss, ret_pis=d.ret_pis,
        ret_cofins=d.ret_cofins, ret_csll=d.ret_csll, ret_irrf=d.ret_irrf, ret_cp=d.ret_cp,
        cod_municipio_prestacao=mun or None, info_complementar=d.info_complementar,
        texto_simples=d.texto_simples, texto_procon=d.texto_procon, texto_fixo=d.texto_fixo,
        servico_codigos=_validar_codigos(d.servico) if d.servico and not d.servico_id else None,
        substituicao=_substituicao(d.substituicao),
        ibscbs={k: v for k, v in validar_ibscbs(d.cindop, d.cclasstrib).items() if v},
        comercio_exterior=_comex(d),
        piscofins=_piscofins(d.piscofins),
        especiais=especiais_de(d),
        tributacao_iss=d.tributacao_iss, tipo_imunidade=d.tipo_imunidade,
    )


def _comex(d: "EmissaoIn") -> dict | None:
    """Só vale com tomador no exterior; com tomador no Brasil, é ignorado."""
    if not d.tomador or (_txt(d.tomador.pais) or "BR").upper() == "BR":
        return None
    c = d.comercio_exterior
    if c is None:
        raise HTTPException(422, "Tomador no exterior: informe a moeda e o valor do serviço nessa moeda.")
    moeda = _dig(c.moeda)
    if len(moeda) != 3:
        raise HTTPException(422, "A moeda deve ser o código de 3 dígitos da tabela do Banco Central (220 = dólar).")
    return {**c.model_dump(mode="json"), "moeda": moeda}


def _substituicao(s: SubstituicaoIn | None) -> dict | None:
    if s is None:
        return None
    if bool(s.nota_id) == bool(s.nota_adn_id):
        raise HTTPException(422, "Informe a nota a substituir.")
    return s.model_dump()


def _utc(dt):
    """O SQLite devolve sem fuso o que foi gravado em UTC."""
    from datetime import timezone
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def tributacao_iss_out(n: NotaEmitida) -> dict:
    """tribISSQN efetivo da nota (o escolhido ou o automático) e o tipo de imunidade."""
    from app.emissor.dps import trib_issqn_padrao
    iss = (n.especiais or {}).get("iss") or {}
    return {"tributacao_iss": iss.get("tributacao") or trib_issqn_padrao(
                n.ctribnac, bool((n.comercio_exterior or {}).get("exportacao"))),
            "tipo_imunidade": iss.get("imunidade")}


def _nota_out(db: Session, n: NotaEmitida) -> dict:
    e = db.get(Empresa, n.empresa_id)
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    cfg_e = db.get(EmissorEmpresa, n.empresa_id)
    fixo = cfg_e.texto_fixo if cfg_e else None
    info_usuario, tem_simples, tem_procon = textos.separar(n.info_complementar, fixo)
    return {
        "origem": "contask", "data": _utc(n.autorizado_em or n.criado_em), "recorrente_id": n.recorrente_id,
        "info_usuario": info_usuario, "texto_simples": tem_simples, "texto_procon": tem_procon,
        "texto_fixo": textos.tem_fixo(n.info_complementar, fixo),
        "id": n.id, "empresa_id": n.empresa_id, "empresa_nome": e.apelido or e.nome_fantasia or e.razao_social,
        "empresa_cnpj": e.cnpj, "servico_id": n.servico_id, "ambiente": n.ambiente,
        "cancela_pela_api": certificado_emissor(db, e) is not None,
        "homologacao": n.ambiente == 2, "serie": n.serie, "numero": n.numero, "id_dps": n.id_dps,
        "situacao": n.situacao, "competencia": n.competencia, "tomador": n.tomador, "descricao": n.descricao,
        "ctribnac": n.ctribnac, "ctribnac_formatado": tabelas.formatar_ctribnac(n.ctribnac),
        "cnbs": n.cnbs, "cnbs_formatado": tabelas.formatar_nbs(n.cnbs), "ctribmun": n.ctribmun,
        "canal": n.canal, "cindop": n.cindop, "cclasstrib": n.cclasstrib, "comercio_exterior": n.comercio_exterior,
        **{g: (n.especiais or {}).get(g) for g in GRUPOS_ESPECIAIS},
        **tributacao_iss_out(n),
        "cod_municipio_prestacao": n.cod_municipio_prestacao,
        "valor_servico": f(n.valor_servico), "desconto": f(n.desconto), "iss_retido": n.iss_retido,
        "aliquota_iss": f(n.aliquota_iss), "ret_pis": f(n.ret_pis), "ret_cofins": f(n.ret_cofins),
        "ret_csll": f(n.ret_csll), "ret_irrf": f(n.ret_irrf), "ret_cp": f(n.ret_cp), "piscofins": n.piscofins,
        "info_complementar": n.info_complementar, "chave": n.chave, "numero_nfse": n.numero_nfse,
        "valor_iss": f(n.valor_iss), "valor_liquido": f(n.valor_liquido), "erros": n.erros or [],
        "ajuda": _ajuda_erros(n),
        "mensagem": n.mensagem, "motivo_cancelamento": n.motivo_cancelamento,
        "criado_em": _utc(n.criado_em), "enviado_em": _utc(n.enviado_em), "autorizado_em": _utc(n.autorizado_em),
        "cancelado_em": _utc(n.cancelado_em),
        "subst_chave": n.subst_chave, "subst_motivo": n.subst_motivo, "subst_justificativa": n.subst_justificativa,
        "substitui": _ref(db, NotaEmitida.chave == n.subst_chave, n) if n.subst_chave else None,
        "substituida_por": _ref(db, NotaEmitida.id == n.substituida_por_id, n) if n.substituida_por_id else None,
    }


def _ajuda_erros(n: NotaEmitida) -> list[dict]:
    """Solução do catálogo de erros conhecidos para a tela Corrigir e reenviar."""
    from app.emissor.catalogo_erros import ajuda, ajuda_da_nota
    if n.situacao == "pendente":
        return [ajuda("PENDENTE")]
    return ajuda_da_nota(n.erros) if n.situacao == "rejeitada" else []


def _ref(db: Session, cond, n: NotaEmitida) -> dict | None:
    """Nota ligada pela substituição (substituta ou substituída), se for do Contask."""
    o = db.scalar(select(NotaEmitida).where(cond, NotaEmitida.empresa_id == n.empresa_id, NotaEmitida.id != n.id))
    return {"id": o.id, "numero_nfse": o.numero_nfse, "situacao": o.situacao} if o else None


def _erro_emissao(ex) -> HTTPException:
    return HTTPException(ex.status, str(ex))


@router.get("/ambiente")
def ambiente_emissor():
    """Chave geral. Com ela ligada, cada empresa ainda precisa ser liberada para a produção."""
    disp = producao_disponivel()
    return {"producao_disponivel": disp, "ambiente": 1 if disp else 2, "producao": disp,
            "descricao": "Produção liberada por empresa" if disp else "Homologação (produção restrita, sem valor fiscal)"}


class LiberacaoIn(BaseModel):
    liberada: bool


@router.put("/empresas/{empresa_id}/producao")
def liberar_producao(empresa_id: int, dados: LiberacaoIn, db: Session = Depends(sessao),
                     esc: int = Depends(escritorio_atual)):
    e = _empresa(db, empresa_id, esc)
    if dados.liberada and not producao_disponivel():
        raise HTTPException(409, "A emissão em produção está desligada neste sistema (CONTASK_EMISSOR_PRODUCAO).")
    c = config_prestador(db, e)
    if not dados.liberada and canal(c) in SEM_HOMOLOGACAO:
        raise HTTPException(409, f"{nome_canal(canal(c))}: não há homologação, as notas desta empresa saem sempre em produção.")
    c.producao_liberada = dados.liberada
    db.commit()
    return _item_empresa(db, e)


@router.post("/notas", status_code=201)
def emitir_nota(dados: EmissaoIn, request: Request, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.emissor import motor
    u = getattr(request.state, "usuario", None)
    try:
        n = motor.emitir(db, esc, u.id if u else None, _entrada(dados))
    except motor.ErroEmissao as ex:
        raise _erro_emissao(ex) from None
    if dados.rascunho_id:
        from app.models import NotaRascunho
        r = db.get(NotaRascunho, dados.rascunho_id)
        if r is not None and r.escritorio_id == esc and r.empresa_id == n.empresa_id:
            db.delete(r)
            db.commit()
    return _nota_out(db, n)


@router.post("/notas/validar")
def validar_nota(dados: EmissaoIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Confere a nota antes de transmitir (regras, XSD, certificado e parâmetros do município). Nada é enviado
    à Sefin, nenhum número é reservado e o rascunho continua rascunho."""
    from app.emissor import validacao
    try:
        ent = _entrada(dados)
    except HTTPException as ex:
        resultado = {"pronta": False, "erros": 1, "alertas": 0, "ambiente": None, "canal": None,
                     "itens": [{"id": "dados", "titulo": "Dados da nota", "situacao": "erro", "detalhe": str(ex.detail)}]}
    else:
        resultado = validacao.validar(db, esc, ent)
    if dados.rascunho_id:  # a nota continua rascunho, agora com o resultado da validação
        from datetime import datetime, timezone
        from app.models import NotaRascunho
        r = db.get(NotaRascunho, dados.rascunho_id)
        if r is not None and r.escritorio_id == esc and r.empresa_id == dados.empresa_id:
            r.validacao = {k: resultado[k] for k in ("pronta", "erros", "alertas")} | {"em": datetime.now(timezone.utc).isoformat()}
            db.commit()
    return resultado


@router.post("/notas/previa")
def previa_nota(dados: EmissaoIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """PDF da nota antes de transmitir, no leiaute do DANFSe, marcado como sem valor fiscal.
    Não assina, não gasta número, não grava nada e não fala com a Sefin."""
    from app.emissor import motor, previa
    try:
        pdf, _ = previa.gerar(db, esc, _entrada(dados))
    except motor.ErroEmissao as ex:
        raise _erro_emissao(ex) from None
    finally:
        db.rollback()  # nada da prévia fica no banco (o código IBGE descoberto já foi gravado antes)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="Previa_NFS-e_sem_valor_fiscal.pdf"',
                             "Cache-Control": "no-store"})


@router.get("/notas")
def listar_notas(empresa_id: int | None = None, situacao: str | None = None, ambiente: int | None = Query(None, ge=1, le=2),
                 limite: int = Query(100, ge=1, le=500),
                 db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.emissor.situacao import conciliar_com_adn
    if empresa_id:
        _empresa(db, empresa_id, esc)  # 404 antes de conciliar: empresa de outra conta não é tocada
    if conciliar_com_adn(db, empresa_id) if empresa_id else _conciliar_escritorio(db, esc):
        db.commit()
    stmt = select(NotaEmitida).where(NotaEmitida.escritorio_id == esc)
    if empresa_id:
        stmt = stmt.where(NotaEmitida.empresa_id == empresa_id)
    if ambiente:
        stmt = stmt.where(NotaEmitida.ambiente == ambiente)
    if situacao:
        stmt = stmt.where(NotaEmitida.situacao == situacao)
    return [_nota_out(db, n) for n in db.scalars(stmt.order_by(NotaEmitida.id.desc()).limit(limite))]


def _conciliar_escritorio(db: Session, esc: int) -> int:
    from app.emissor.situacao import conciliar_com_adn
    ids = db.scalars(select(NotaEmitida.empresa_id).where(NotaEmitida.escritorio_id == esc,
                                                          NotaEmitida.situacao == "autorizada").distinct())
    return sum(conciliar_com_adn(db, i) for i in ids)


def _nota(db: Session, nota_id: int, esc: int) -> NotaEmitida:
    n = db.get(NotaEmitida, nota_id)
    if n is None or n.escritorio_id != esc:
        raise HTTPException(404, "Nota não encontrada.")
    return n


@router.get("/notas/{nota_id}")
def obter_nota(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    return _nota_out(db, _nota(db, nota_id, esc))


@router.post("/notas/{nota_id}/reenviar")
def reenviar_nota(nota_id: int, dados: EmissaoIn | None = None, db: Session = Depends(sessao),
                  esc: int = Depends(escritorio_atual)):
    from app.emissor import motor
    try:
        n = motor.reenviar(db, esc, nota_id, _entrada(dados) if dados else None)
    except motor.ErroEmissao as ex:
        raise _erro_emissao(ex) from None
    return _nota_out(db, n)


@router.post("/notas/{nota_id}/cancelar")
def cancelar_nota(nota_id: int, dados: CancelamentoIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.emissor import motor
    try:
        n = motor.cancelar(db, esc, nota_id, dados.motivo, dados.justificativa)
    except motor.ErroEmissao as ex:
        raise _erro_emissao(ex) from None
    return _nota_out(db, n)


@router.post("/notas/{nota_id}/verificar-situacao")
def verificar_situacao(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Confere se a nota foi cancelada fora do Contask (eventos do ADN e consulta de leitura à Sefin)."""
    from app.emissor import motor
    try:
        n, msg = motor.verificar_situacao(db, esc, nota_id)
    except motor.ErroEmissao as ex:
        raise _erro_emissao(ex) from None
    return {"nota": _nota_out(db, n), "mensagem": msg}


@router.get("/notas/{nota_id}/xml")
def xml_nota(nota_id: int, tipo: str = Query("nfse", pattern="^(nfse|dps|cancelamento)$"),
             db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.core.config import config
    from app.core.escritorios import exigir_plano
    exigir_plano(db, esc)
    n = _nota(db, nota_id, esc)
    rel = {"nfse": n.xml_nfse_path, "dps": n.xml_dps_path, "cancelamento": n.xml_cancelamento_path}[tipo]
    if not rel or not (config().dados_dir / rel).is_file():
        raise HTTPException(404, "Arquivo não disponível para esta nota.")
    nome = (config().dados_dir / rel).name
    return Response((config().dados_dir / rel).read_bytes(), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/notas/{nota_id}/danfse")
def danfse_nota(nota_id: int, download: int = 0, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.core.config import config
    from app.fiscal import danfse_receita
    if download:
        from app.core.escritorios import exigir_plano
        exigir_plano(db, esc)
    n = _nota(db, nota_id, esc)
    if not n.xml_nfse_path and n.canal == "sao_paulo":
        from app.emissor.saopaulo import envio as sp_envio
        if sp_envio.conciliar(db, n):  # o XML nacional chegou pela busca do ADN
            db.commit()
        elif n.situacao in ("autorizada", "cancelada"):
            raise HTTPException(404, "A nota foi autorizada pela Prefeitura de São Paulo, mas ainda não chegou ao Ambiente "
                                     "Nacional: o PDF fica pronto quando a busca trouxer a nota.")
    if not n.xml_nfse_path or not (config().dados_dir / n.xml_nfse_path).is_file():
        raise HTTPException(404, "A nota ainda não foi autorizada.")
    marca = ("SUBSTITUÍDA" if n.substituida_por_id else "CANCELADA") if n.situacao == "cancelada" else None
    pdf, _ = danfse_receita.gerar((config().dados_dir / n.xml_nfse_path).read_bytes(), marca_dagua=marca)
    disp = "attachment" if download else "inline"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'{disp}; filename="DANFSe_{n.numero_nfse or n.id}_{n.chave}.pdf"',
                             "Cache-Control": "no-cache"})


@router.get("/notas/{nota_id}/email")
def envio_email_info(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.api.notas import info_envio
    from app.emissor import envio_email
    n = _nota(db, nota_id, esc)
    if not n.chave:
        raise HTTPException(409, "Só dá para enviar nota autorizada.")
    return info_envio(db, esc, n.empresa_id, n.chave, envio_email.sugestao_emitida(n), envio_email.sugestao_whatsapp(n))


@router.post("/notas/{nota_id}/email")
def enviar_por_email(nota_id: int, d: EnvioEmailIn, request: Request, db: Session = Depends(sessao),
                     esc: int = Depends(escritorio_atual)):
    from app.emissor import envio_email
    n = _nota(db, nota_id, esc)
    return enviar_pacote(db, request, lambda: envio_email.pacote_emitida(db, n), d)


@router.post("/notas/{nota_id}/whatsapp")
def enviar_por_whatsapp(nota_id: int, d: EnvioWhatsappIn, request: Request, db: Session = Depends(sessao),
                        esc: int = Depends(escritorio_atual)):
    from app.emissor import envio_email
    n = _nota(db, nota_id, esc)
    return enviar_pacote_whatsapp(db, request, lambda: envio_email.pacote_emitida(db, n), d)
