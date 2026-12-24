"""Notas: lista com filtros e paginação no servidor, detalhes com eventos, XML e DANFSe (PDF)."""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Integer, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import config
from app.api.escopo import escritorio_atual, obter_empresa, obter_nota
from app.core.db import sessao
from app.fiscal import danfse_receita
from app.fiscal.parser import XmlInvalido
from app.fiscal.status import CONHECIDOS, DESCRICOES
from app.models import Empresa, EventoNota, Nota

router = APIRouter(prefix="/api", tags=["notas"])

def interpretar_valor(q: str) -> Decimal | None:
    """Aceita '1.234,56', '1234,56', 'R$ 1.234,56', '1234.56' e '1234'."""
    s = q.strip().replace("R$", "").replace(" ", "")
    if not re.fullmatch(r"[\d.,]+", s) or not re.search(r"\d", s):
        return None
    if "," in s:
        if s.count(",") > 1 or not re.fullmatch(r"\d{1,3}(\.\d{3})*,\d{1,2}|\d+,\d{1,2}", s):
            return None
        s = s.replace(".", "").replace(",", ".")
    elif "." in s:
        if re.fullmatch(r"\d+\.\d{1,2}", s):
            pass  # 1234.56
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")  # 1.234 (milhar)
        else:
            return None
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _filtro_busca(q: str):
    q = q.strip()
    digitos = re.sub(r"\D", "", q)
    conds = []
    if re.fullmatch(r"\d{50}", digitos) and digitos == q.replace(" ", ""):
        return Nota.chave == digitos
    if digitos and len(digitos) >= 20 and digitos == q.replace(" ", ""):
        return Nota.chave.like(f"%{digitos}%")
    valor = interpretar_valor(q)
    if valor is not None:
        conds += [Nota.valor_servico == valor, Nota.valor_liquido == valor]
    if q.isdigit() and len(q) <= 15:
        conds.append(Nota.numero.in_({q, q.lstrip("0") or "0"}))
    if not q.replace(",", "").replace(".", "").isdigit():
        termo = f"%{q}%"
        conds += [Nota.emitente_nome.ilike(termo), Nota.tomador_nome.ilike(termo)]
        doc = re.sub(r"[^0-9A-Za-z]", "", q)
        if len(doc) >= 8 and re.search(r"\d{4}", doc):
            conds += [Nota.emitente_doc.like(f"%{doc}%"), Nota.tomador_doc.like(f"%{doc}%"), Nota.prestador_doc.like(f"%{doc}%")]
    elif len(digitos) >= 8:
        conds += [Nota.emitente_doc.like(f"%{digitos}%"), Nota.tomador_doc.like(f"%{digitos}%")]
    return or_(*conds) if conds else Nota.id == -1


def _data(v: str | None, nome: str) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(422, f"Data inválida em {nome}: use AAAA-MM-DD.") from None


def filtros_notas(empresa_id: int, papel: str | None, q: str | None, inicio: str | None, fim: str | None,
                  campo_data: str, status: str | None) -> list:
    conds = [Nota.empresa_id == empresa_id]
    if papel and papel != "todas":
        if papel not in ("prestada", "tomada", "intermediada", "outra"):
            raise HTTPException(422, "Papel inválido.")
        conds.append(Nota.papel == papel)
    if status and status != "todas":
        if status not in ("autorizada", "cancelada", "rejeitada"):
            raise HTTPException(422, "Status inválido.")
        conds.append(Nota.status == status)
    ini, fi = _data(inicio, "início"), _data(fim, "fim")
    if ini and fi and ini > fi:
        raise HTTPException(422, "A data inicial é maior que a final.")
    if campo_data == "competencia":
        if ini:
            conds.append(Nota.competencia >= ini)
        if fi:
            conds.append(Nota.competencia <= fi)
    else:
        # data_emissao é gravada com o horário local do XML: compara pelo dia
        if ini:
            conds.append(Nota.data_emissao >= datetime.combine(ini, datetime.min.time()))
        if fi:
            conds.append(Nota.data_emissao < datetime.combine(fi + timedelta(days=1), datetime.min.time()))
    if q and q.strip():
        conds.append(_filtro_busca(q))
    return conds


def nota_resumo(n: Nota) -> dict:
    return {
        "id": n.id, "chave": n.chave, "papel": n.papel, "numero": n.numero, "serie": n.serie,
        "emitente_doc": n.emitente_doc, "emitente_nome": n.emitente_nome, "emitente_uf": n.emitente_uf,
        "prestador_doc": n.prestador_doc, "tomador_doc": n.tomador_doc, "tomador_nome": n.tomador_nome,
        "valor_servico": n.valor_servico, "valor_liquido": n.valor_liquido, "valor_iss": n.valor_iss,
        "ret_pis": n.ret_pis, "ret_cofins": n.ret_cofins, "ret_csll": n.ret_csll, "ret_irrf": n.ret_irrf,
        "ret_cp": n.ret_cp, "ret_iss": n.ret_iss,
        "data_emissao": n.data_emissao.isoformat() if n.data_emissao else None,
        "competencia": n.competencia, "municipio": n.municipio, "status": n.status, "status_detalhe": n.status_detalhe,
        "em_analise_fiscal": n.em_analise_fiscal, "bloqueada": n.bloqueada, "origem": n.origem,
    }


@router.get("/empresas/{empresa_id}/notas")
def listar_notas(
    empresa_id: int, papel: str | None = None, q: str | None = None, inicio: str | None = None, fim: str | None = None,
    campo_data: str = Query("competencia", pattern="^(emissao|competencia)$"), status: str | None = None,
    page: int = Query(1, ge=1), limite: int = Query(50, ge=1, le=200),
    ordem: str = Query("emissao_desc", pattern="^(emissao_desc|emissao|valor_desc|valor|numero_desc|numero)$"),
    db: Session = Depends(sessao), esc: int = Depends(escritorio_atual),
):
    obter_empresa(db, empresa_id, esc)
    conds = filtros_notas(empresa_id, papel, q, inicio, fim, campo_data, status)
    onde = and_(*conds)
    total, soma_aut = db.execute(
        select(func.count(Nota.id),
               func.coalesce(func.sum(func.iif(Nota.status == "autorizada", Nota.valor_servico, 0)), 0))
        .where(onde)).one()
    por_status = dict(db.execute(select(Nota.status, func.count()).where(onde).group_by(Nota.status)).all())
    # Soma das retenções das notas autorizadas do filtro inteiro (não só da página), para a linha de totais
    col_ret = ("ret_pis", "ret_cofins", "ret_csll", "ret_irrf", "ret_iss")
    somas_ret = db.execute(select(*[
        func.coalesce(func.sum(func.iif(Nota.status == "autorizada", getattr(Nota, c), 0)), 0) for c in col_ret
    ]).where(onde)).one()
    numero_int = cast(Nota.numero, Integer)
    ordens = {
        "emissao_desc": (Nota.data_emissao.desc(), Nota.id.desc()), "emissao": (Nota.data_emissao.asc(), Nota.id.asc()),
        "valor_desc": (Nota.valor_servico.desc(), Nota.id.desc()), "valor": (Nota.valor_servico.asc(), Nota.id.asc()),
        "numero_desc": (numero_int.desc(), Nota.id.desc()), "numero": (numero_int.asc(), Nota.id.asc()),
    }[ordem]
    itens = db.scalars(select(Nota).where(onde).order_by(*ordens).offset((page - 1) * limite).limit(limite)).all()
    return {
        "itens": [nota_resumo(n) for n in itens], "total": total, "pagina": page, "limite": limite,
        "paginas": max(1, -(-total // limite)),
        "totais": {"valor_autorizado": Decimal(str(soma_aut)).quantize(Decimal("0.01")),
                   "autorizadas": por_status.get("autorizada", 0), "canceladas": por_status.get("cancelada", 0),
                   "rejeitadas": por_status.get("rejeitada", 0),
                   **{c: Decimal(str(v)).quantize(Decimal("0.01")) for c, v in zip(col_ret, somas_ret)}},
    }


@router.get("/notas/{nota_id}")
def detalhe_nota(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    n = obter_nota(db, nota_id, esc)
    eventos = db.scalars(select(EventoNota).where(EventoNota.empresa_id == n.empresa_id, EventoNota.chave == n.chave)
                         .order_by(EventoNota.data_evento, EventoNota.nsu)).all()
    return {
        **nota_resumo(n), "n_dps": n.n_dps, "c_stat": n.c_stat, "nsu": n.nsu, "empresa_id": n.empresa_id,
        "eventos": [{"codigo": e.codigo, "descricao": DESCRICOES.get(e.codigo or "") or e.descricao or "Evento não classificado",
                     "conhecido": e.codigo in CONHECIDOS, "data_evento": e.data_evento, "nsu": e.nsu} for e in eventos],
    }


def _arquivo_xml(n: Nota) -> Path:
    if not n.xml_path:
        raise HTTPException(404, "O XML desta nota não está no computador. Rode a busca de novo.")
    p = config().dados_dir / n.xml_path
    if not p.is_file():
        raise HTTPException(404, "O arquivo XML não foi encontrado na pasta de dados. Rode \"Refazer do zero\" para baixá-lo de novo.")
    return p


@router.get("/notas/{nota_id}/xml")
def baixar_xml(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.core.escritorios import exigir_plano
    exigir_plano(db, esc)
    n = obter_nota(db, nota_id, esc)
    return FileResponse(_arquivo_xml(n), media_type="application/xml", filename=f"{n.chave}.xml")


def marca_dagua(n: Nota) -> str | None:
    if n.status != "cancelada":
        return None
    return "SUBSTITUÍDA" if (n.status_detalhe or "").lower().find("substitui") >= 0 else "CANCELADA"


@router.get("/notas/{nota_id}/pdf")
def danfse(nota_id: int, download: int = 0, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """DANFSe gerado a partir do XML (NT 008/2026), guardado para os próximos acessos.

    Gerador oficial da Receita quando ativo (arquivo .receita.pdf); senão, o próprio (.pdf)."""
    if download:
        from app.core.escritorios import exigir_plano
        exigir_plano(db, esc)  # no teste, o PDF só abre para ver
    n = obter_nota(db, nota_id, esc)
    disp = "attachment" if download else "inline"
    return Response(pdf_da_nota(db, n), media_type="application/pdf",
                    headers={"Content-Disposition": f'{disp}; filename="DANFSe_{n.numero or n.chave}_{n.chave}.pdf"',
                             "Cache-Control": "no-cache"})


def pdf_da_nota(db: Session, n: Nota) -> bytes:
    """DANFSe da nota do ADN, gerado do XML e guardado para os próximos acessos."""
    if n.origem == "importada_abrasf":
        raise HTTPException(422, "Esta nota municipal foi importada de um XML do padrão ABRASF: o DANFSe nacional não se "
                                 "aplica a ela. Baixe o XML ou o PDF no site da prefeitura.")
    xml_path = _arquivo_xml(n)
    marca = marca_dagua(n)
    sufixo = "" if marca is None else ("-substituida" if marca == "SUBSTITUÍDA" else "-cancelada")
    mes = xml_path.parent.name
    empresa = db.get(Empresa, n.empresa_id)
    pasta = config().dados_dir / "empresas" / empresa.cnpj / "pdf" / mes
    oficial = pasta / f"{n.chave}{sufixo}.receita.pdf"
    proprio = pasta / f"{n.chave}{sufixo}.pdf"
    receita = danfse_receita.receita_ativa()
    # Com a Receita ativa, os PDFs guardados do gerador próprio não valem: gera de novo pelo oficial
    destino = oficial if receita else proprio
    if not destino.is_file():
        try:
            pdf, origem = danfse_receita.gerar(xml_path.read_bytes(), marca_dagua=marca)
        except XmlInvalido as e:
            raise HTTPException(422, f"Não foi possível gerar o DANFSe: XML inválido ({e}).") from None
        destino = oficial if origem == danfse_receita.RECEITA else proprio
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        tmp.write_bytes(pdf)
        os.replace(tmp, destino)
        rel = destino.relative_to(config().dados_dir).as_posix()
        if n.pdf_path != rel:
            n.pdf_path = rel
            db.commit()
    return destino.read_bytes()


# --- envio por e-mail (qualquer nota do escritório, emitida ou não pelo Contask) ---------------------

class EnvioEmailIn(BaseModel):
    para: str = Field(max_length=1200)
    assunto: str | None = Field(None, max_length=200)  # vazio = assunto padrão (NFS-e nº … - prestador)
    mensagem: str | None = Field(None, max_length=2000)


def info_envio(db: Session, esc: int, empresa_id: int, chave: str, sugestao: str | None,
               sugestao_whatsapp: str | None = None) -> dict:
    from app.core import email as email_sistema
    from app.core import whatsapp
    from app.emissor import envio_email
    return {"sugestao": sugestao, "configurado": email_sistema.configurado(),
            "whatsapp": whatsapp.ligado(), "sugestao_whatsapp": sugestao_whatsapp,
            "limite_destinatarios": envio_email.LIMITE_DESTINATARIOS,
            "envios": envio_email.historico(db, esc, empresa_id, chave)}


def enviar_pacote(db: Session, request: Request, montar, d: EnvioEmailIn) -> dict:
    from app.core.escritorios import CONTRATE, exigir_plano
    from app.emissor import envio_email
    u = request.state.usuario
    exigir_plano(db, u.escritorio_id, f"O envio da nota por e-mail não faz parte do teste grátis. {CONTRATE}")
    try:
        para = envio_email.destinatarios(d.para)
        r = envio_email.enviar(db, montar(), para, d.mensagem, u.id, assunto=d.assunto)
    except envio_email.ErroEnvio as ex:
        raise HTTPException(ex.status, str(ex)) from None
    return envio_email.envio_out(r, {u.id: u.nome or u.email})


class EnvioWhatsappIn(BaseModel):
    para: str = Field(max_length=30)
    mensagem: str | None = Field(None, max_length=2000)


def enviar_pacote_whatsapp(db: Session, request: Request, montar, d: EnvioWhatsappIn) -> dict:
    from app.core.escritorios import CONTRATE, exigir_plano
    from app.emissor import envio_email
    u = request.state.usuario
    exigir_plano(db, u.escritorio_id, f"O envio da nota pelo WhatsApp não faz parte do teste grátis. {CONTRATE}")
    try:
        r = envio_email.enviar_whatsapp(db, montar(), d.para, d.mensagem, u.id)
    except envio_email.ErroEnvio as ex:
        raise HTTPException(ex.status, str(ex)) from None
    return envio_email.envio_out(r, {u.id: u.nome or u.email})


@router.post("/notas/{nota_id}/whatsapp")
def enviar_por_whatsapp(nota_id: int, d: EnvioWhatsappIn, request: Request, db: Session = Depends(sessao),
                        esc: int = Depends(escritorio_atual)):
    from app.emissor import envio_email
    n = obter_nota(db, nota_id, esc)
    return enviar_pacote_whatsapp(db, request, lambda: envio_email.pacote_adn(db, n), d)


@router.get("/notas/{nota_id}/email")
def envio_email_info(nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.emissor import envio_email
    n = obter_nota(db, nota_id, esc)
    return info_envio(db, esc, n.empresa_id, n.chave, envio_email.sugestao_adn(n))


@router.post("/notas/{nota_id}/email")
def enviar_por_email(nota_id: int, d: EnvioEmailIn, request: Request, db: Session = Depends(sessao),
                     esc: int = Depends(escritorio_atual)):
    from app.emissor import envio_email
    n = obter_nota(db, nota_id, esc)
    return enviar_pacote(db, request, lambda: envio_email.pacote_adn(db, n), d)
