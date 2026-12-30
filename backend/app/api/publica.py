"""API pública de emissão de NFS-e (/api/v1), autenticada por chave de API.

Feita para o sistema do cliente emitir a nota sem abrir o Contask: o mínimo vai na requisição (tomador e valor)
e o resto sai dos padrões que a empresa configurou na plataforma (área do desenvolvedor).
A documentação para o cliente fica em frontend/src/features/desenvolvedor/conteudoApi.ts e precisa acompanhar
toda mudança aqui (tests/test_api_publica.py confere se cada rota está documentada).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.emissor import (
    CodigosServicoIn, ComercioExteriorIn, EmissaoIn, EventoIn, ImovelIn, MateriaisIn, ObraIn, OperacaoIn, TomadorIn, _dig, _documento, _entrada, config_prestador,
    tomador_da_brasilapi, tributacao_iss_out,
)
from app.core import chaves_api
from app.core.db import sessao
from app.emissor.dps import PRODUCAO, RESTRITA
from app.models import (
    ApiEmpresa, ChaveApi, Empresa, Escritorio, Nota, NotaEmitida, NotaEnvio, ServicoEmissor, Tomador,
)

PREFIXO = "/api/v1"
router = APIRouter(prefix=PREFIXO, tags=["API pública"])


# ---------------------------------------------------------------------------
# Autenticação por chave
# ---------------------------------------------------------------------------

@dataclass
class Contexto:
    escritorio_id: int
    chave_id: int
    chave_nome: str
    chave_prefixo: str
    ambiente: str           # producao | homologacao
    empresa_id: int | None  # chave presa a uma empresa


def contexto(request: Request, db: Session = Depends(sessao),
             authorization: str | None = Header(None), x_api_key: str | None = Header(None)) -> Contexto:
    from app.core.escritorios import motivo_bloqueio
    bruta = chaves_api.da_requisicao(authorization, x_api_key)
    c = chaves_api.localizar(db, bruta) if bruta else None
    if c is None:
        raise HTTPException(401, "Chave de API ausente ou inválida. Envie no cabeçalho Authorization: Bearer <chave>.",
                            headers={"WWW-Authenticate": "Bearer"})
    request.state.chave_api_id, request.state.chave_escritorio_id = c.id, c.escritorio_id
    motivo = motivo_bloqueio(db.get(Escritorio, c.escritorio_id))
    if motivo:
        raise HTTPException(403, motivo)
    ok, espera = chaves_api.dentro_do_limite(c.id, chaves_api.LIMITE_POR_MINUTO)
    if not ok:
        raise HTTPException(429, f"Limite de {chaves_api.LIMITE_POR_MINUTO} chamadas por minuto atingido. "
                                 f"Tente de novo em {espera} segundos.", headers={"Retry-After": str(espera)})
    chaves_api.marcar_uso(db, c)
    return Contexto(escritorio_id=c.escritorio_id, chave_id=c.id, chave_nome=c.nome, chave_prefixo=c.prefixo,
                    ambiente=c.ambiente, empresa_id=c.empresa_id)


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------

class EnderecoApiIn(BaseModel):
    cep: str | None = None
    codigo_municipio: str | None = None  # IBGE, 7 dígitos
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    # Tomador no exterior
    codigo_postal: str | None = None
    cidade: str | None = None
    estado_provincia: str | None = None


class TomadorApiIn(BaseModel):
    documento: str | None = Field(None, max_length=20)  # CPF ou CNPJ (no exterior, deixe vazio)
    nome: str | None = Field(None, max_length=300)
    email: str | None = Field(None, max_length=200)
    telefone: str | None = Field(None, max_length=20)
    inscricao_municipal: str | None = Field(None, max_length=15)
    endereco: EnderecoApiIn | None = None
    # Tomador no exterior
    pais: str | None = Field(None, max_length=2)   # ISO de 2 letras (ex.: US); vazio = Brasil
    nif: str | None = Field(None, max_length=40)
    motivo_sem_nif: str | None = Field(None, pattern="^[12]$")


class ServicoApiIn(BaseModel):
    ctribnac: str
    cnbs: str
    ctribmun: str | None = None
    cindop: str | None = None
    cclasstrib: str | None = None


class RetencoesIn(BaseModel):
    pis: Decimal = Field(Decimal("0"), ge=0)
    cofins: Decimal = Field(Decimal("0"), ge=0)
    csll: Decimal = Field(Decimal("0"), ge=0)
    irrf: Decimal = Field(Decimal("0"), ge=0)
    inss: Decimal = Field(Decimal("0"), ge=0)


def _codigo_texto(v, digitos: int):
    """Aceita o código como texto ("1", "99") ou número (1, 99); número ganha zeros à esquerda até `digitos`."""
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return str(v).zfill(digitos)
    return v.strip() if isinstance(v, str) else v


class SubstituicaoApiIn(BaseModel):
    """A nota sai como substituta: autorizada, a Sefin cancela a original sozinha (evento 105102)."""
    nota_id: int | None = None                          # id da nota emitida pela API ou pela plataforma
    chave_acesso: str | None = Field(None, max_length=60)  # ou a chave de acesso (50 dígitos), também de nota de fora
    motivo: str = Field(pattern="^(01|02|03|04|05|99)$")
    justificativa: str = Field(min_length=15, max_length=255)

    @field_validator("motivo", mode="before")
    @classmethod
    def _motivo(cls, v):
        return _codigo_texto(v, 2)


class NfseIn(BaseModel):
    referencia: str | None = Field(None, min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._:/\-]+$")
    prestador_cnpj: str | None = None
    servico_id: int | None = None
    servico: ServicoApiIn | None = None
    descricao: str | None = Field(None, max_length=2000)
    competencia: date | None = None
    valor: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    desconto: Decimal = Field(Decimal("0"), ge=0, max_digits=15, decimal_places=2)
    tomador: TomadorApiIn | None = None
    iss_retido: bool = False
    aliquota_iss: Decimal | None = Field(None, gt=0, le=5)
    retencoes: RetencoesIn | None = None
    municipio_prestacao: str | None = None
    informacoes_complementares: str | None = Field(None, max_length=2000)
    comercio_exterior: ComercioExteriorIn | None = None
    # Exigidos conforme o código do serviço: obra (construção civil), evento (item 12 e 17.10), imóvel (cIndOp 02xxxx)
    obra: ObraIn | None = None
    evento: EventoIn | None = None
    imovel: ImovelIn | None = None
    # Tipo da operação do IBS/CBS: compra de governo e subitens 10.05, 15.09, 17.12 e 25.05
    operacao: OperacaoIn | None = None
    # Construção civil (itens 7.02 e 7.05): materiais fornecidos pelo prestador, fora da base do ISS
    materiais: MateriaisIn | None = None
    # Tributação do ISSQN: 1 tributável, 2 imunidade, 3 exportação, 4 não incidência. Vazio: automático
    tributacao_iss: str | None = Field(None, pattern="^[1-4]$")
    tipo_imunidade: str | None = Field(None, pattern="^[0-5]$")
    enviar_email: bool | None = None
    email_para: str | list[str] | None = None
    substituicao: SubstituicaoApiIn | None = None


class CancelamentoApiIn(BaseModel):
    motivo: str = Field(pattern="^[129]$")  # 1 erro na emissão | 2 serviço não prestado | 9 outros
    justificativa: str = Field(min_length=15, max_length=255)

    @field_validator("motivo", mode="before")
    @classmethod
    def _motivo(cls, v):
        return _codigo_texto(v, 1)


class EmailApiIn(BaseModel):
    para: str | list[str]
    mensagem: str | None = Field(None, max_length=2000)


# ---------------------------------------------------------------------------
# Saída
# ---------------------------------------------------------------------------

def _f(v):
    return float(v) if v is not None else None


def _utc(dt):
    from datetime import timezone
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _email_da_nota(db: Session, n: NotaEmitida) -> dict | None:
    if n.email_pendente:
        return {"situacao": "pendente", "para": n.email_pendente.get("para"), "erro": None, "em": None}
    r = db.scalar(select(NotaEnvio).where(NotaEnvio.nota_emitida_id == n.id).order_by(NotaEnvio.id.desc()))
    if r is None:
        return None
    return {"situacao": r.situacao, "para": r.para, "erro": r.erro, "em": _utc(r.criado_em)}


def _nome_servico(db: Session, servico_id: int | None) -> str | None:
    from app.api.emissor import rotulo_servico
    s = db.get(ServicoEmissor, servico_id) if servico_id else None
    return rotulo_servico(s) if s else None


def saida(db: Session, n: NotaEmitida) -> dict:
    e = db.get(Empresa, n.empresa_id)
    t = n.tomador or {}
    base = f"{PREFIXO}/nfse/{n.id}"
    autorizada = bool(n.xml_nfse_path)
    return {
        "id": n.id,
        "referencia": n.referencia,
        "situacao": n.situacao,
        "ambiente": "producao" if n.ambiente == PRODUCAO else "homologacao",
        "prestador": {"cnpj": e.cnpj, "razao_social": e.razao_social},
        "numero_nfse": n.numero_nfse,
        "chave_acesso": n.chave,
        "dps": {"serie": n.serie, "numero": n.numero},
        "competencia": n.competencia,
        "data_emissao": _utc(n.autorizado_em),
        "criado_em": _utc(n.criado_em),
        "valores": {
            "servico": _f(n.valor_servico), "desconto": _f(n.desconto), "iss": _f(n.valor_iss),
            "aliquota_iss": _f(n.aliquota_iss), "iss_retido": n.iss_retido, "liquido": _f(n.valor_liquido),
            "retencoes": {"pis": _f(n.ret_pis), "cofins": _f(n.ret_cofins), "csll": _f(n.ret_csll),
                          "irrf": _f(n.ret_irrf), "inss": _f(n.ret_cp)},
        },
        "tomador": {"documento": t.get("documento"), "nome": t.get("nome"), "email": t.get("email")} if t else None,
        "servico": {"id": n.servico_id, "nome": _nome_servico(db, n.servico_id), "descricao": n.descricao,
                    "ctribnac": n.ctribnac, "cnbs": n.cnbs, "ctribmun": n.ctribmun, "cindop": n.cindop,
                    "cclasstrib": n.cclasstrib},
        **{g: (n.especiais or {}).get(g) for g in ("obra", "evento", "imovel", "operacao", "materiais")},
        **tributacao_iss_out(n),
        "mensagem": n.mensagem,
        "erros": [{"codigo": x.get("codigo"), "descricao": x.get("descricao"), "complemento": x.get("complemento")}
                  for x in (n.erros or [])],
        "cancelamento": {"em": _utc(n.cancelado_em), "justificativa": n.motivo_cancelamento}
        if n.situacao == "cancelada" else None,
        "substitui": {"chave_acesso": n.subst_chave, "motivo": n.subst_motivo, "justificativa": n.subst_justificativa,
                      "nota_id": _id_da_chave(db, n, n.subst_chave)} if n.subst_chave else None,
        "substituida_por": _ref_substituta(db, n) if n.substituida_por_id else None,
        "email": _email_da_nota(db, n),
        "links": {"nota": base, "pdf": f"{base}/pdf" if autorizada else None, "xml": f"{base}/xml" if autorizada else None},
    }


def _id_da_chave(db: Session, n: NotaEmitida, chave: str | None) -> int | None:
    """id da nota do Contask com esta chave (da mesma empresa), ou None quando foi emitida fora dele."""
    if not chave:
        return None
    return db.scalar(select(NotaEmitida.id).where(NotaEmitida.empresa_id == n.empresa_id, NotaEmitida.chave == chave,
                                                  NotaEmitida.id != n.id))


def _ref_substituta(db: Session, n: NotaEmitida) -> dict | None:
    s = db.get(NotaEmitida, n.substituida_por_id)
    if s is None or s.empresa_id != n.empresa_id:
        return None
    return {"nota_id": s.id, "numero_nfse": s.numero_nfse, "chave_acesso": s.chave}


def _substituicao(db: Session, e: Empresa, ctx: Contexto, s: SubstituicaoApiIn | None) -> dict | None:
    """Traduz a substituição da API para o emissor: nota do Contask pelo id ou pela chave; nota de fora pela chave
    (prestada da empresa que chegou pelo ADN). Sempre da empresa que emite."""
    if s is None:
        return None
    if bool(s.nota_id) == bool(s.chave_acesso):
        raise HTTPException(422, "Na substituição, informe nota_id ou chave_acesso (um dos dois).")
    base = {"motivo": s.motivo, "justificativa": s.justificativa}
    if s.nota_id:
        n = db.get(NotaEmitida, s.nota_id)
        if n is None or n.escritorio_id != ctx.escritorio_id or n.empresa_id != e.id:
            raise HTTPException(404, "Nota a substituir não encontrada para esta empresa.")
        return {**base, "nota_id": n.id}
    chave = _dig(s.chave_acesso)
    if len(chave) != 50:
        raise HTTPException(422, "A chave de acesso da nota a substituir tem 50 dígitos.")
    n = db.scalar(select(NotaEmitida).where(NotaEmitida.empresa_id == e.id, NotaEmitida.escritorio_id == ctx.escritorio_id,
                                            NotaEmitida.chave == chave))
    if n is not None:
        return {**base, "nota_id": n.id}
    adn = db.scalar(select(Nota).where(Nota.empresa_id == e.id, Nota.chave == chave, Nota.papel == "prestada"))
    if adn is None:
        raise HTTPException(404, "Nota a substituir não encontrada entre as notas desta empresa (nem nas que chegaram "
                                 "pelo Portal Nacional).")
    return {**base, "nota_adn_id": adn.id}


def _empresa_out(db: Session, e: Empresa, ctx: Contexto) -> dict:
    from app.emissor.motor import ambiente as ambiente_empresa
    from app.api.emissor import _item_empresa
    item = _item_empresa(db, e)
    pad = db.get(ApiEmpresa, e.id)
    serv = db.get(ServicoEmissor, pad.servico_id) if pad and pad.servico_id else None
    from app.api.emissor import certificado_emissor, emite_por_procuracao
    from app.core.certificados import situacao_validade
    from app.emissor.motor import NACIONAL, canal
    cfg = config_prestador(db, e)
    amb = RESTRITA if ctx.ambiente == "homologacao" else ambiente_empresa(cfg)
    cert = certificado_emissor(db, e)
    procuracao = cert is not None and emite_por_procuracao(db, e)
    pendencias = [p for p in item["pendencias"] if "E0718" not in p]  # recalculada abaixo pelo ambiente da chave
    if cert is None:
        pendencias = [p for p in pendencias if "certificado" not in p.lower()] + [MSG_CERTIFICADO]
    elif procuracao and amb == RESTRITA and canal(cfg) == NACIONAL:
        pendencias.append(MSG_PROCURACAO_HOMOLOGACAO)
    return {
        "cnpj": e.cnpj, "razao_social": e.razao_social, "nome_fantasia": e.nome_fantasia,
        "ambiente": "producao" if amb == PRODUCAO else "homologacao",
        "pronta": not pendencias, "pendencias": pendencias,
        "certificado": {"titular": cert.titular_nome, "validade": cert.validade, "procuracao": procuracao,
                        "situacao": situacao_validade(cert.validade)} if cert else None,
        "padroes": {
            "servico": _servico_out(serv, True) if serv and serv.ativo else None,
            "enviar_email": bool(pad and pad.enviar_email),
        },
    }


def _servico_out(s: ServicoEmissor, padrao: bool) -> dict:
    from app.api.emissor import rotulo_servico
    return {"id": s.id, "nome": rotulo_servico(s), "descricao": s.descricao, "ctribnac": s.ctribnac, "cnbs": s.cnbs,
            "ctribmun": s.ctribmun, "cindop": s.cindop, "cclasstrib": s.cclasstrib, "padrao": padrao}


# ---------------------------------------------------------------------------
# Resolução: empresa, serviço e tomador (o que falta vem dos padrões e dos cadastros)
# ---------------------------------------------------------------------------

MSG_CERTIFICADO = ("A empresa está sem certificado para assinar as notas. Envie o e-CNPJ A1 dela em Desenvolvedor > "
                   "Certificado digital ou use a procuração para a contabilidade, com o certificado dela cadastrado.")
MSG_PROCURACAO_HOMOLOGACAO = ("A empresa emite por procuração, e a homologação (produção restrita) da Sefin não reconhece "
                              "procurações (E0718). Use uma chave de produção ou envie o e-CNPJ A1 da própria empresa.")


def _exigir_certificado(db: Session, e: Empresa) -> None:
    """Certificado próprio ou, por procuração, o da contabilidade: o mesmo que o emissor da plataforma usa."""
    from app.api.emissor import certificado_emissor
    if certificado_emissor(db, e) is None:
        raise HTTPException(409, MSG_CERTIFICADO)


def _empresas_emissoras(db: Session, ctx: Contexto) -> list[Empresa]:
    stmt = select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id, Empresa.emite_nfse.is_(True),
                                 Empresa.ativa.is_(True))
    if ctx.empresa_id:
        stmt = stmt.where(Empresa.id == ctx.empresa_id)
    return list(db.scalars(stmt.order_by(Empresa.razao_social)))


def _empresa(db: Session, ctx: Contexto, cnpj: str | None) -> Empresa:
    cnpj = _dig(cnpj)
    if ctx.empresa_id:
        e = db.get(Empresa, ctx.empresa_id)
        if e is None:
            raise HTTPException(404, "A empresa desta chave não existe mais.")
        if cnpj and cnpj != e.cnpj:
            raise HTTPException(403, f"Esta chave só emite pela empresa de CNPJ {e.cnpj}.")
        return e
    if cnpj:
        e = db.scalar(select(Empresa).where(Empresa.escritorio_id == ctx.escritorio_id, Empresa.cnpj == cnpj))
        if e is None:
            raise HTTPException(404, f"Empresa de CNPJ {cnpj} não encontrada na sua conta.")
        return e
    emissoras = _empresas_emissoras(db, ctx)
    if len(emissoras) == 1:
        return emissoras[0]
    if not emissoras:
        raise HTTPException(422, "Nenhuma empresa da sua conta está marcada para emitir NFS-e.")
    raise HTTPException(422, f"Sua conta tem {len(emissoras)} empresas emissoras: informe prestador_cnpj "
                             "ou use uma chave presa a uma empresa.")


def _servico(db: Session, e: Empresa, d: NfseIn) -> tuple[int | None, CodigosServicoIn | None]:
    if d.servico_id:
        s = db.get(ServicoEmissor, d.servico_id)
        if s is None or s.empresa_id != e.id or not s.ativo:
            raise HTTPException(404, "Serviço não encontrado nesta empresa (ou inativo).")
        return s.id, None
    if d.servico:
        return None, CodigosServicoIn(**d.servico.model_dump())
    pad = db.get(ApiEmpresa, e.id)
    s = db.get(ServicoEmissor, pad.servico_id) if pad and pad.servico_id else None
    if s is None or not s.ativo:
        raise HTTPException(422, "Informe o serviço (servico_id ou os códigos em servico) ou configure o serviço "
                                 "padrão da empresa na área do desenvolvedor.")
    return s.id, None


CAMPOS_SALVOS = ("nome", "inscricao_municipal", "cep", "cod_municipio", "municipio", "uf", "logradouro", "numero",
                 "complemento", "bairro", "telefone", "email")


def _tomador(db: Session, esc: int, t: TomadorApiIn | None) -> TomadorIn | None:
    """Junta o que veio na requisição com o tomador já salvo (ou, se for CNPJ novo sem nome, a Receita)."""
    if t is None:
        return None
    end = t.endereco or EnderecoApiIn()
    pedido = {
        "documento": t.documento or "", "nome": t.nome, "email": t.email, "telefone": t.telefone,
        "inscricao_municipal": t.inscricao_municipal, "cep": end.cep, "cod_municipio": end.codigo_municipio,
        "logradouro": end.logradouro, "numero": end.numero, "complemento": end.complemento, "bairro": end.bairro,
        "pais": t.pais, "nif": t.nif, "nao_nif": t.motivo_sem_nif, "cod_postal": end.codigo_postal,
        "cidade": end.cidade, "estado_provincia": end.estado_provincia,
    }
    pedido = {k: v for k, v in pedido.items() if v not in (None, "")}
    if (t.pais or "BR").upper() != "BR":
        return TomadorIn(**{"documento": "", **pedido})
    doc = _documento(t.documento or "")
    base: dict = {}
    salvo = db.scalar(select(Tomador).where(Tomador.escritorio_id == esc, Tomador.documento == doc))
    if salvo is not None:
        base = {k: getattr(salvo, k) for k in CAMPOS_SALVOS if getattr(salvo, k) not in (None, "")}
    elif not t.nome:
        if len(doc) == 11:
            raise HTTPException(422, "Tomador pessoa física ainda não cadastrado: informe o nome (CPF não é consultado).")
        from app.core import brasilapi
        try:
            base = {k: v for k, v in tomador_da_brasilapi(brasilapi.consultar(doc)["bruto"]).items() if v}
        except brasilapi.BrasilApiErro as ex:
            raise HTTPException(422, f"Não foi possível consultar o CNPJ do tomador na Receita ({ex}). "
                                     "Informe o nome e o endereço.") from None
    if t.endereco is not None:  # endereço enviado substitui o salvo por inteiro (não mistura dois endereços)
        for k in ("cep", "cod_municipio", "municipio", "uf", "logradouro", "numero", "complemento", "bairro"):
            base.pop(k, None)
    return TomadorIn(**{**base, **pedido, "documento": doc})


def _destino_email(db: Session, e: Empresa, d: NfseIn, tomador: TomadorIn | None) -> str | None:
    """Destinatários do envio automático, conferidos antes de emitir (para não descobrir o erro depois)."""
    from app.core.escritorios import em_teste
    from app.emissor import envio_email
    pad = db.get(ApiEmpresa, e.id)
    # email_para sozinho já pede o envio; sem nada, vale o padrão da empresa
    querer = d.enviar_email if d.enviar_email is not None else bool(d.email_para or (pad and pad.enviar_email))
    if not querer:
        return None
    if em_teste(db, e.escritorio_id):
        if d.enviar_email:
            from app.core.escritorios import CONTRATE
            raise HTTPException(402, f"O envio da nota por e-mail não faz parte do teste grátis. {CONTRATE}")
        return None
    para = d.email_para or (tomador.email if tomador else None)
    if not para:
        if d.enviar_email:
            raise HTTPException(422, "Para enviar por e-mail, informe email_para ou o e-mail do tomador.")
        return None  # padrão ligado, mas o tomador não tem e-mail: segue sem enviar
    try:
        return ", ".join(envio_email.destinatarios(para))
    except envio_email.ErroEnvio as ex:
        raise HTTPException(422, str(ex)) from None


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------

@router.get("/conta")
def conta(ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    """Quem é a chave e quais empresas ela emite. Serve também para testar a conexão."""
    esc = db.get(Escritorio, ctx.escritorio_id)
    return {
        "conta": {"nome": esc.nome, "tipo": esc.tipo},
        "chave": {"nome": ctx.chave_nome, "prefixo": ctx.chave_prefixo, "ambiente": ctx.ambiente,
                  "empresa_cnpj": db.get(Empresa, ctx.empresa_id).cnpj if ctx.empresa_id else None},
        "empresas": [_empresa_out(db, e, ctx) for e in _empresas_emissoras(db, ctx)],
    }


def _lista_servicos(db: Session, e: Empresa) -> list[dict]:
    """Serviços ativos da empresa, pelo nome. Cada um pode ser usado na emissão por servico_id."""
    from sqlalchemy import func
    pad = db.get(ApiEmpresa, e.id)
    padrao = pad.servico_id if pad else None
    lista = db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == e.id, ServicoEmissor.ativo.is_(True))
                       .order_by(func.lower(func.coalesce(ServicoEmissor.nome, ServicoEmissor.descricao))))
    return [_servico_out(s, s.id == padrao) for s in lista]


@router.get("/servicos")
def servicos_da_empresa(prestador_cnpj: str | None = None, ctx: Contexto = Depends(contexto),
                        db: Session = Depends(sessao)):
    """Serviços cadastrados para mostrar no sistema do cliente: a empresa da chave, a única emissora da conta ou
    a de prestador_cnpj."""
    return _lista_servicos(db, _empresa(db, ctx, prestador_cnpj))


@router.get("/empresas/{cnpj}/servicos")
def servicos(cnpj: str, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    return _lista_servicos(db, _empresa(db, ctx, cnpj))


def _resposta(db: Session, request: Request, n: NotaEmitida, repetida: bool = False):
    request.state.api_nota_id = n.id
    corpo = saida(db, n)
    if repetida:
        return JSONResponse(_json(corpo), status_code=200, headers={"Idempotent-Replayed": "true"})
    if n.situacao == "rejeitada":
        erros = "; ".join(f"{x['codigo']}: {x['descricao']}" for x in corpo["erros"] if x.get("codigo")) or n.mensagem
        detalhe = f"A nota foi rejeitada: {erros}" if erros else "A nota foi rejeitada."
        request.state.api_erro = detalhe[:300]
        return JSONResponse(_json({"detail": detalhe, "nota": corpo}), status_code=422)
    return JSONResponse(_json(corpo), status_code=201 if n.situacao == "autorizada" else 202)


def _json(v):
    from fastapi.encoders import jsonable_encoder
    return jsonable_encoder(v)


@router.post("/nfse", status_code=201)
def emitir(d: NfseIn, request: Request, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app.emissor import envio_email, motor
    e = _empresa(db, ctx, d.prestador_cnpj)
    existente = None
    if d.referencia:
        existente = db.scalar(select(NotaEmitida).where(NotaEmitida.empresa_id == e.id,
                                                        NotaEmitida.referencia == d.referencia))
        # Rejeitada: corrige e reenvia. Pendente: confere na Sefin e só reenvia se não gerou. O resto: devolve a nota.
        if existente is not None and existente.situacao not in ("rejeitada", "pendente"):
            return _resposta(db, request, existente, repetida=True)
    _exigir_certificado(db, e)
    servico_id, servico = _servico(db, e, d)
    tomador = _tomador(db, ctx.escritorio_id, d.tomador)
    para = _destino_email(db, e, d, tomador)
    r = d.retencoes or RetencoesIn()
    try:
        ent = _entrada(EmissaoIn(
            empresa_id=e.id, servico_id=servico_id, servico=servico, descricao=d.descricao,
            competencia=d.competencia or _hoje(), valor=d.valor, desconto=d.desconto, tomador=tomador,
            iss_retido=d.iss_retido, aliquota_iss=d.aliquota_iss, ret_pis=r.pis, ret_cofins=r.cofins, ret_csll=r.csll,
            ret_irrf=r.irrf, ret_cp=r.inss, cod_municipio_prestacao=d.municipio_prestacao,
            info_complementar=d.informacoes_complementares, comercio_exterior=d.comercio_exterior,
            obra=d.obra, evento=d.evento, imovel=d.imovel, operacao=d.operacao, materiais=d.materiais,
            tributacao_iss=d.tributacao_iss, tipo_imunidade=d.tipo_imunidade,
            cindop=servico.cindop if servico else None, cclasstrib=servico.cclasstrib if servico else None,
        ))
    except ValueError as ex:  # pydantic
        raise HTTPException(422, f"Dados inválidos: {ex}") from None
    ent.ambiente_forcado = RESTRITA if ctx.ambiente == "homologacao" else None
    ent.chave_api_id, ent.referencia = ctx.chave_id, d.referencia
    ent.substituicao = _substituicao(db, e, ctx, d.substituicao)
    try:
        if existente is not None:  # mesmo número (mesma DPS): a Sefin recusa duplicidade, nunca sai nota em dobro
            n = motor.reenviar(db, ctx.escritorio_id, existente.id, ent)
        else:
            n = motor.emitir(db, ctx.escritorio_id, None, ent)
    except motor.ErroEmissao as ex:
        raise HTTPException(ex.status, str(ex)) from None
    except IntegrityError:  # a mesma referência chegou duas vezes ao mesmo tempo
        db.rollback()
        n = db.scalar(select(NotaEmitida).where(NotaEmitida.empresa_id == e.id, NotaEmitida.referencia == d.referencia))
        if n is None:
            raise
        return _resposta(db, request, n, repetida=True)
    if para:
        n.email_pendente = {"para": para, "mensagem": "", "tentativas": 0}
        db.commit()
        envio_email.processar_pendentes(db, [n.id])
        db.refresh(n)
    return _resposta(db, request, n)


def _hoje() -> date:
    from app.emissor.envio_mensal import hoje
    return hoje()


def _nota(db: Session, ctx: Contexto, nota_id: int) -> NotaEmitida:
    n = db.get(NotaEmitida, nota_id)
    if (n is None or n.escritorio_id != ctx.escritorio_id or (ctx.empresa_id and n.empresa_id != ctx.empresa_id)
            or (ctx.ambiente == "homologacao" and n.ambiente != RESTRITA)):
        raise HTTPException(404, "Nota não encontrada.")
    return n


@router.get("/nfse")
def listar(request: Request, referencia: str | None = None, situacao: str | None = None, prestador_cnpj: str | None = None,
           desde: date | None = None, ate: date | None = None, pagina: int = Query(1, ge=1),
           por_pagina: int = Query(50, ge=1, le=100), ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from datetime import datetime, time, timedelta
    stmt = select(NotaEmitida).where(NotaEmitida.escritorio_id == ctx.escritorio_id)
    if ctx.empresa_id:
        stmt = stmt.where(NotaEmitida.empresa_id == ctx.empresa_id)
    if ctx.ambiente == "homologacao":
        stmt = stmt.where(NotaEmitida.ambiente == RESTRITA)
    if prestador_cnpj:
        stmt = stmt.where(NotaEmitida.empresa_id == _empresa(db, ctx, prestador_cnpj).id)
    if referencia:
        stmt = stmt.where(NotaEmitida.referencia == referencia)
    if situacao:
        if situacao not in ("enviando", "autorizada", "rejeitada", "pendente", "cancelada"):
            raise HTTPException(422, "Situação inválida: use autorizada, rejeitada, pendente, enviando ou cancelada.")
        stmt = stmt.where(NotaEmitida.situacao == situacao)
    if desde:  # data de criação, em UTC (margem de 3 horas pelo fuso de Brasília)
        stmt = stmt.where(NotaEmitida.criado_em >= datetime.combine(desde, time.min) + timedelta(hours=3))
    if ate:
        stmt = stmt.where(NotaEmitida.criado_em < datetime.combine(ate + timedelta(days=1), time.min) + timedelta(hours=3))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    notas = db.scalars(stmt.order_by(NotaEmitida.id.desc()).offset((pagina - 1) * por_pagina).limit(por_pagina))
    return {"dados": [saida(db, n) for n in notas], "pagina": pagina, "por_pagina": por_pagina, "total": total}


@router.get("/nfse/{nota_id}")
def obter(nota_id: int, request: Request, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    n = _nota(db, ctx, nota_id)
    request.state.api_nota_id = n.id
    return saida(db, n)


@router.get("/nfse/{nota_id}/pdf")
def pdf(nota_id: int, request: Request, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app.core.config import config
    from app.fiscal import danfse_receita
    n = _nota(db, ctx, nota_id)
    request.state.api_nota_id = n.id
    if not n.xml_nfse_path or not (config().dados_dir / n.xml_nfse_path).is_file():
        raise HTTPException(409, "A nota ainda não foi autorizada: o PDF só existe depois da autorização.")
    marca = ("SUBSTITUÍDA" if n.substituida_por_id else "CANCELADA") if n.situacao == "cancelada" else None
    conteudo, _ = danfse_receita.gerar((config().dados_dir / n.xml_nfse_path).read_bytes(), marca_dagua=marca)
    return Response(conteudo, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="DANFSe_{n.numero_nfse or n.id}_{n.chave}.pdf"'})


@router.get("/nfse/{nota_id}/xml")
def xml(nota_id: int, request: Request, tipo: str = Query("nfse", pattern="^(nfse|dps|cancelamento)$"),
        ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app.core.config import config
    from app.core.escritorios import exigir_plano
    n = _nota(db, ctx, nota_id)
    request.state.api_nota_id = n.id
    exigir_plano(db, ctx.escritorio_id)
    rel = {"nfse": n.xml_nfse_path, "dps": n.xml_dps_path, "cancelamento": n.xml_cancelamento_path}[tipo]
    if not rel or not (config().dados_dir / rel).is_file():
        raise HTTPException(409 if tipo == "nfse" else 404,
                            "A nota ainda não foi autorizada." if tipo == "nfse" else "Arquivo não disponível para esta nota.")
    arq = config().dados_dir / rel
    return Response(arq.read_bytes(), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{arq.name}"'})


@router.post("/nfse/{nota_id}/cancelamento")
def cancelar(nota_id: int, d: CancelamentoApiIn, request: Request, ctx: Contexto = Depends(contexto),
             db: Session = Depends(sessao)):
    from app.emissor import motor
    n = _nota(db, ctx, nota_id)
    request.state.api_nota_id = n.id
    _exigir_certificado(db, db.get(Empresa, n.empresa_id))
    try:
        n = motor.cancelar(db, ctx.escritorio_id, n.id, d.motivo, d.justificativa)
    except motor.ErroEmissao as ex:
        raise HTTPException(ex.status, str(ex)) from None
    return saida(db, n)


@router.post("/nfse/{nota_id}/email")
def enviar_email(nota_id: int, d: EmailApiIn, request: Request, ctx: Contexto = Depends(contexto),
                 db: Session = Depends(sessao)):
    from app.core.escritorios import CONTRATE, exigir_plano
    from app.emissor import envio_email
    n = _nota(db, ctx, nota_id)
    request.state.api_nota_id = n.id
    exigir_plano(db, ctx.escritorio_id, f"O envio da nota por e-mail não faz parte do teste grátis. {CONTRATE}")
    try:
        r = envio_email.enviar(db, envio_email.pacote_emitida(db, n), envio_email.destinatarios(d.para), d.mensagem, None)
    except envio_email.ErroEnvio as ex:
        raise HTTPException(ex.status, str(ex)) from None
    return {"situacao": r.situacao, "para": r.para, "em": _utc(r.criado_em)}


# ---------------------------------------------------------------------------
# Escritório: empresas, notas capturadas, NF-e de entrada, resumo, buscas, fechamento e exportação
# (as mesmas regras das telas, em app/integracao.py; na contabilidade, todos os clientes da conta)
# ---------------------------------------------------------------------------

def _es(ctx: Contexto):
    from app import integracao
    return integracao.Escopo(ctx.escritorio_id, ctx.empresa_id)


class NumeroIn(BaseModel):
    numero: str | None = Field(None, max_length=20)


class ExportacaoIn(BaseModel):
    empresas: list[str] | None = Field(None, max_length=2000, description="CNPJs ou números. Vazio: todas as ativas.")
    tipo: str = "ambos"
    inicio: date
    fim: date
    campo_data: str = "competencia"
    status: str = "autorizada"
    relatorio: str = "xlsx"
    incluir_xml: bool = True
    incluir_pdf: bool = False
    incluir_eventos: bool = False
    incluir_nfe: bool = True
    documento: str = "ambos"
    por_destinacao: bool = False


def _arquivo(conteudo: bytes, nome: str, tipo: str) -> Response:
    return Response(conteudo, media_type=tipo, headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/empresas")
def empresas_da_conta(busca: str | None = None, inativas: bool = False, ctx: Contexto = Depends(contexto),
                      db: Session = Depends(sessao)):
    """Empresas da conta (na contabilidade, os clientes) com o número de cada uma no escritório."""
    from app import integracao as ig
    lista = ig.empresas(db, _es(ctx), inativas=inativas, busca=busca)
    return {"dados": [ig.empresa_out(db, e) for e in lista], "total": len(lista)}


@router.put("/empresas/{empresa}/numero")
def numero_da_empresa(empresa: str, d: NumeroIn, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return ig.empresa_out(db, ig.definir_numero(db, _es(ctx), empresa, d.numero))


@router.get("/notas")
def notas_capturadas(empresa: str | None = None, tipo: str = "todas", inicio: date | None = None,
                     fim: date | None = None, campo_data: str = "competencia", status: str | None = None,
                     busca: str | None = None, pagina: int = Query(1, ge=1), por_pagina: int = Query(50, ge=1, le=200),
                     ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    """NFS-e capturadas (prestadas e tomadas) de uma empresa (CNPJ ou número) ou de todas."""
    from app import integracao as ig
    return ig.notas(db, _es(ctx), empresa, tipo, inicio and inicio.isoformat(), fim and fim.isoformat(), campo_data,
                    status, busca, pagina, por_pagina)


@router.get("/notas/{nota_id}")
def nota_capturada(nota_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return ig.nota_detalhe(db, _es(ctx), nota_id)


@router.get("/notas/{nota_id}/xml")
def nota_capturada_xml(nota_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return _arquivo(*ig.nota_xml(db, _es(ctx), nota_id), "application/xml")


@router.get("/notas/{nota_id}/pdf")
def nota_capturada_pdf(nota_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return _arquivo(*ig.nota_pdf(db, _es(ctx), nota_id), "application/pdf")


@router.get("/nfe-entradas")
def nfe_entradas(empresa: str | None = None, inicio: date | None = None, fim: date | None = None,
                 situacao: str | None = None, busca: str | None = None, pagina: int = Query(1, ge=1),
                 por_pagina: int = Query(50, ge=1, le=200), ctx: Contexto = Depends(contexto),
                 db: Session = Depends(sessao)):
    """NF-e de entrada capturadas na SEFAZ, por data de emissão."""
    from app import integracao as ig
    return ig.nfe_entradas(db, _es(ctx), empresa, inicio and inicio.isoformat(), fim and fim.isoformat(), situacao,
                           busca, pagina, por_pagina)


@router.get("/nfe-entradas/{nfe_id}")
def nfe_entrada(nfe_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return ig.nfe_detalhe(db, _es(ctx), nfe_id)


@router.get("/nfe-entradas/{nfe_id}/xml")
def nfe_entrada_xml(nfe_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return _arquivo(*ig.nfe_xml(db, _es(ctx), nfe_id), "application/xml")


@router.get("/resumo")
def resumo_do_mes(mes: str | None = None, empresa: str | None = None, ctx: Contexto = Depends(contexto),
                  db: Session = Depends(sessao)):
    """Totais do mês (AAAA-MM) por empresa: NFS-e prestadas e tomadas, retenções e NF-e de entrada."""
    from app import integracao as ig
    return ig.resumo_mes(db, _es(ctx), mes, empresa)


class BuscaIn(BaseModel):
    empresa: str
    tipo: str = "incremental"


@router.get("/buscas")
def buscas(ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return ig.buscas(db, _es(ctx))


@router.post("/buscas", status_code=202)
def nova_busca(d: BuscaIn, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    """Põe na fila a busca de notas de uma empresa no Portal Nacional (só leitura)."""
    from app import integracao as ig
    return ig.pedir_busca(db, _es(ctx), d.empresa, d.tipo)


@router.get("/fechamento")
def fechamento(mes: str | None = None, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return ig.fechamento(db, _es(ctx), mes)


@router.post("/importacoes")
async def importar_xml(arquivos: list[UploadFile] = File(...), empresa: str | None = None,
                       ctx: Contexto = Depends(contexto)):
    """Envia XMLs (soltos, em ZIP ou RAR) de notas que não estão no sistema: NFS-e e NF-e. Multipart, campo arquivos."""
    from starlette.concurrency import run_in_threadpool
    from app import integracao as ig
    from app.api.importacao_xml import _ler
    from app.core.db import nova_sessao
    if len(arquivos) > ig.MAX_ARQUIVOS_IMPORTACAO:
        raise HTTPException(422, f"Envie até {ig.MAX_ARQUIVOS_IMPORTACAO} arquivos por vez (ou junte em um ZIP).")
    lidos = [(a.filename, await _ler(a)) for a in arquivos]

    def _rodar():
        with nova_sessao() as db:
            return ig.importar_xml(db, _es(ctx), lidos, empresa)
    return await run_in_threadpool(_rodar)


@router.post("/exportacoes", status_code=202)
def exportar(d: ExportacaoIn, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    """ZIP de uma, várias ou todas as empresas: prestados|tomados / NFS-e|NF-e / <número-nome>/<chave>.xml."""
    from app import integracao as ig
    dados = d.model_dump(exclude={"empresas"})
    dados["inicio"], dados["fim"] = d.inicio.isoformat(), d.fim.isoformat()
    return ig.exportar(db, _es(ctx), d.empresas, **dados)


@router.get("/exportacoes/{exportacao_id}")
def exportacao(exportacao_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from app import integracao as ig
    return ig.exportacao(db, _es(ctx), exportacao_id)


@router.get("/exportacoes/{exportacao_id}/arquivo")
def exportacao_arquivo(exportacao_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(sessao)):
    from fastapi.responses import FileResponse
    from app import integracao as ig
    caminho, nome = ig.exportacao_arquivo(db, _es(ctx), exportacao_id)
    return FileResponse(caminho, media_type="application/zip", filename=nome)


@router.get("/openapi.json", include_in_schema=False)
def openapi(request: Request):
    """Especificação OpenAPI só da API pública (para importar no Postman, Insomnia etc.). Não exige chave."""
    from fastapi.openapi.utils import get_openapi
    from app.api.publica_nfe import router as router_nfe
    esquema = get_openapi(title="Contask NF - API de NFS-e, NF-e e NFC-e", version="1.12",
                          description="Emissão de NFS-e, NF-e e NFC-e, PDF e XML. Autenticação: Authorization: Bearer <chave>.",
                          routes=[r for r in list(router.routes) + list(router_nfe.routes)
                                  if getattr(r, "include_in_schema", True)])
    esquema["servers"] = [{"url": str(request.base_url).rstrip("/")}]
    esquema.setdefault("components", {})["securitySchemes"] = {"chave": {"type": "http", "scheme": "bearer"}}
    esquema["security"] = [{"chave": []}]
    return esquema


def rotas_documentadas() -> list[tuple[str, str]]:
    """(método, caminho) de cada rota pública, para o teste que confere a documentação."""
    saida_ = []
    from app.api.publica_nfe import router as router_nfe
    for r in list(router.routes) + list(router_nfe.routes):
        for m in sorted(getattr(r, "methods", []) or []):
            if m != "HEAD":
                saida_.append((m, re.sub(r"\{[^}]+\}", "{id}", r.path)))
    return saida_
