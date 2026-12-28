"""Funções do sistema para a API pública (/api/v1) e o MCP: as mesmas regras das telas, num lugar só.

- O escritório vem da chave de API ou do token do MCP; a empresa é procurada dentro dele, pelo CNPJ ou pelo número
  (o código do cliente no escritório, ex.: 1001). Chave presa a uma empresa só enxerga essa empresa.
- Na conta de contabilidade valem todas as empresas (os clientes) do escritório, como nas telas.
- Cada função reaproveita a rota da tela (notas, NF-e de entrada, buscas, fechamento, exportação), então limites do
  teste grátis, planos e validações são os mesmos.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.models import Empresa, Exportacao, NfeEntrada, Nota, SyncEstado

POR_PAGINA_MAX = 200
MES = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@dataclass
class Escopo:
    escritorio_id: int
    empresa_fixa: int | None = None  # chave de API presa a uma empresa


# ---------------------------------------------------------------------------
# Empresas
# ---------------------------------------------------------------------------

def nome(e: Empresa) -> str:
    return e.apelido or e.nome_fantasia or e.razao_social


def empresa_out(db: Session, e: Empresa) -> dict:
    sync = db.get(SyncEstado, e.id)
    return {
        "id": e.id, "numero": e.numero, "cnpj": e.cnpj, "razao_social": e.razao_social, "nome": nome(e),
        "apelido": e.apelido, "uf": e.uf, "municipio": e.municipio, "ativa": e.ativa,
        "contabilidade": e.is_contabilidade, "emite_nfse": e.emite_nfse, "captura_nfe": bool(e.captura_nfe),
        "busca": {"situacao": sync.situacao if sync else "nunca_buscada",
                  "ultima_busca_em": _utc(sync.ultima_busca_em) if sync else None,
                  "ultimo_erro": sync.ultimo_erro if sync else None},
    }


def _base(es: Escopo):
    q = select(Empresa).where(Empresa.escritorio_id == es.escritorio_id)
    if es.empresa_fixa:
        q = q.where(Empresa.id == es.empresa_fixa)
    return q


def empresas(db: Session, es: Escopo, inativas: bool = False, busca: str | None = None) -> list[Empresa]:
    q = _base(es)
    if not inativas:
        q = q.where(Empresa.ativa.is_(True))
    if busca and busca.strip():
        t = busca.strip()
        doc = re.sub(r"\D", "", t)
        conds = [Empresa.razao_social.ilike(f"%{t}%"), Empresa.nome_fantasia.ilike(f"%{t}%"),
                 Empresa.apelido.ilike(f"%{t}%"), Empresa.numero == t]
        if len(doc) >= 4:
            conds.append(Empresa.cnpj.like(f"%{doc}%"))
        q = q.where(or_(*conds))
    return list(db.scalars(q.order_by(Empresa.is_contabilidade.desc(), Empresa.razao_social)))


def empresa(db: Session, es: Escopo, ref: str | int | None) -> Empresa:
    """A empresa pelo CNPJ (14 dígitos, com ou sem pontuação) ou pelo número dela no escritório.
    Sem referência: a da chave presa a uma empresa, ou a única empresa ativa da conta."""
    if ref is None or str(ref).strip() == "":
        if es.empresa_fixa:
            return db.get(Empresa, es.empresa_fixa)
        lista = empresas(db, es)
        if len(lista) == 1:
            return lista[0]
        raise HTTPException(422, "Informe a empresa: o CNPJ ou o número dela no escritório.")
    bruto = str(ref).strip()
    doc = re.sub(r"\D", "", bruto)
    q = _base(es)
    e = db.scalar(q.where(Empresa.cnpj == doc)) if len(doc) == 14 else None
    if e is None:
        e = db.scalar(q.where(Empresa.numero == bruto))
    if e is None:
        raise HTTPException(404, f"Empresa não encontrada: {bruto[:20]}.")
    return e


def definir_numero(db: Session, es: Escopo, ref: str, numero: str | None) -> Empresa:
    from app.api.empresas import numero_empresa
    e = empresa(db, es, ref)
    e.numero = numero_empresa(db, es.escritorio_id, numero, e.id)
    db.commit()
    return e


def _ids(db: Session, es: Escopo, ref: str | None) -> list[int]:
    if ref not in (None, ""):
        return [empresa(db, es, ref).id]
    return [e.id for e in empresas(db, es)]


# ---------------------------------------------------------------------------
# NFS-e capturadas (prestadas e tomadas)
# ---------------------------------------------------------------------------

PAPEIS = {"prestadas": "prestada", "prestada": "prestada", "tomadas": "tomada", "tomada": "tomada", "todas": None, None: None}


def _papel(v: str | None) -> str | None:
    if v not in PAPEIS:
        raise HTTPException(422, "Tipo inválido: use prestadas, tomadas ou todas.")
    return PAPEIS[v]


def _por_pagina(v: int) -> int:
    return max(1, min(int(v or 50), POR_PAGINA_MAX))


def nota_out(n: Nota, e: Empresa) -> dict:
    from app.api.notas import nota_resumo
    return {**nota_resumo(n), "empresa": {"cnpj": e.cnpj, "numero": e.numero, "nome": nome(e)}}


def notas(db: Session, es: Escopo, empresa_ref: str | None = None, tipo: str | None = None, inicio: str | None = None,
          fim: str | None = None, campo_data: str = "competencia", status: str | None = None, busca: str | None = None,
          pagina: int = 1, por_pagina: int = 50) -> dict:
    from app.api.notas import filtros_notas
    if campo_data not in ("competencia", "emissao"):
        raise HTTPException(422, "campo_data inválido: use competencia ou emissao.")
    ids = _ids(db, es, empresa_ref)
    conds = filtros_notas(0, _papel(tipo), busca, inicio, fim, campo_data, status)
    conds[0] = Nota.empresa_id.in_(ids or [-1])
    onde = and_(*conds)
    por_pagina, pagina = _por_pagina(por_pagina), max(1, int(pagina or 1))
    total, valor = db.execute(select(func.count(Nota.id), func.coalesce(func.sum(
        case((Nota.status == "autorizada", Nota.valor_servico), else_=0)), 0)).where(onde)).one()
    linhas = db.execute(select(Nota, Empresa).join(Empresa, Empresa.id == Nota.empresa_id).where(onde)
                        .order_by(Nota.data_emissao.desc(), Nota.id.desc())
                        .offset((pagina - 1) * por_pagina).limit(por_pagina)).all()
    return {"dados": [nota_out(n, e) for n, e in linhas], "total": total, "pagina": pagina, "por_pagina": por_pagina,
            "paginas": max(1, -(-total // por_pagina)),
            "valor_autorizado": Decimal(str(valor)).quantize(Decimal("0.01"))}


def nota(db: Session, es: Escopo, nota_id: int) -> tuple[Nota, Empresa]:
    n = db.get(Nota, nota_id)
    e = db.get(Empresa, n.empresa_id) if n else None
    if n is None or e is None or e.escritorio_id != es.escritorio_id or (es.empresa_fixa and e.id != es.empresa_fixa):
        raise HTTPException(404, "Nota não encontrada.")
    return n, e


def nota_detalhe(db: Session, es: Escopo, nota_id: int) -> dict:
    from app.api.notas import detalhe_nota
    n, e = nota(db, es, nota_id)
    return {**detalhe_nota(n.id, db, es.escritorio_id), "empresa": {"cnpj": e.cnpj, "numero": e.numero, "nome": nome(e)}}


def nota_xml(db: Session, es: Escopo, nota_id: int) -> tuple[bytes, str]:
    from app.api.notas import _arquivo_xml
    from app.core.escritorios import exigir_plano
    exigir_plano(db, es.escritorio_id)
    n, _ = nota(db, es, nota_id)
    return _arquivo_xml(n).read_bytes(), f"{n.chave}.xml"


def nota_pdf(db: Session, es: Escopo, nota_id: int) -> tuple[bytes, str]:
    from app.api.notas import pdf_da_nota
    n, _ = nota(db, es, nota_id)
    return pdf_da_nota(db, n), f"DANFSe_{n.numero or n.id}_{n.chave}.pdf"


# ---------------------------------------------------------------------------
# NF-e de entrada
# ---------------------------------------------------------------------------

def _data(v: str | None, campo: str) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise HTTPException(422, f"Data inválida em {campo}: use AAAA-MM-DD.") from None


def nfe_entradas(db: Session, es: Escopo, empresa_ref: str | None = None, inicio: str | None = None,
                 fim: str | None = None, situacao: str | None = None, busca: str | None = None, pagina: int = 1,
                 por_pagina: int = 50) -> dict:
    from app.api.entradas import SITUACOES, _busca, _item
    ids = _ids(db, es, empresa_ref)
    f = [NfeEntrada.empresa_id.in_(ids or [-1])]
    ini, fi = _data(inicio, "inicio"), _data(fim, "fim")
    if ini:
        f.append(NfeEntrada.data_emissao >= datetime.combine(ini, datetime.min.time()))
    if fi:
        f.append(NfeEntrada.data_emissao < datetime.combine(fi + timedelta(days=1), datetime.min.time()))
    if situacao:
        if situacao not in SITUACOES:
            raise HTTPException(422, "Situação inválida: use autorizada, cancelada ou denegada.")
        f.append(NfeEntrada.situacao == situacao)
    if busca and busca.strip():
        f.append(_busca(busca))
    por_pagina, pagina = _por_pagina(por_pagina), max(1, int(pagina or 1))
    total = db.scalar(select(func.count()).select_from(NfeEntrada).where(*f)) or 0
    valor = db.scalar(select(func.coalesce(func.sum(NfeEntrada.valor_total), 0)).where(*f, NfeEntrada.situacao == "autorizada"))
    hoje = datetime.now(timezone.utc)
    linhas = db.execute(select(NfeEntrada, Empresa).join(Empresa, Empresa.id == NfeEntrada.empresa_id).where(*f)
                        .order_by(NfeEntrada.data_emissao.desc(), NfeEntrada.id.desc())
                        .offset((pagina - 1) * por_pagina).limit(por_pagina)).all()
    return {"dados": [{**_item(n, hoje), "empresa": {"cnpj": e.cnpj, "numero": e.numero, "nome": nome(e)}} for n, e in linhas],
            "total": total, "pagina": pagina, "por_pagina": por_pagina, "paginas": max(1, -(-total // por_pagina)),
            "valor_autorizado": Decimal(str(valor or 0)).quantize(Decimal("0.01"))}


def nfe(db: Session, es: Escopo, nfe_id: int) -> NfeEntrada:
    n = db.get(NfeEntrada, nfe_id)
    e = db.get(Empresa, n.empresa_id) if n else None
    if n is None or e is None or e.escritorio_id != es.escritorio_id or (es.empresa_fixa and e.id != es.empresa_fixa):
        raise HTTPException(404, "NF-e não encontrada.")
    return n


def nfe_detalhe(db: Session, es: Escopo, nfe_id: int) -> dict:
    from app.api.entradas import detalhe
    n = nfe(db, es, nfe_id)
    return detalhe(n.id, db, es.escritorio_id)


def nfe_xml(db: Session, es: Escopo, nfe_id: int) -> tuple[bytes, str]:
    from app.core.config import config
    from app.core.escritorios import exigir_plano
    exigir_plano(db, es.escritorio_id)
    n = nfe(db, es, nfe_id)
    rel = n.xml_path or n.resumo_path
    p = config().dados_dir / rel if rel else None
    if p is None or not p.is_file():
        raise HTTPException(404, "O XML desta NF-e não está disponível.")
    return p.read_bytes(), f"{n.chave}{'' if n.xml_path else '_resumo'}.xml"


# ---------------------------------------------------------------------------
# Resumo do mês, buscas e fechamento
# ---------------------------------------------------------------------------

def _mes(mes: str | None) -> tuple[str, date, date]:
    hoje = date.today()
    m = mes or hoje.strftime("%Y-%m")
    if not MES.match(m):
        raise HTTPException(422, "Mês inválido: use AAAA-MM.")
    ini = date(int(m[:4]), int(m[5:]), 1)
    fim = (ini.replace(day=28) + timedelta(days=4)).replace(day=1)
    return m, ini, fim


def resumo_mes(db: Session, es: Escopo, mes: str | None = None, empresa_ref: str | None = None) -> dict:
    """Totais do mês (competência) por empresa: NFS-e prestadas e tomadas, retenções e NF-e de entrada."""
    m, ini, fim = _mes(mes)
    lista = [empresa(db, es, empresa_ref)] if empresa_ref not in (None, "") else empresas(db, es)
    ids = [e.id for e in lista] or [-1]
    dec = lambda v: Decimal(str(v or 0)).quantize(Decimal("0.01"))  # noqa: E731
    aut = lambda col: func.coalesce(func.sum(case((Nota.status == "autorizada", col), else_=0)), 0)  # noqa: E731
    nfs = {}
    for eid, papel, qtd, aut_q, valor, iss, ret_iss, ret_fed in db.execute(
            select(Nota.empresa_id, Nota.papel, func.count(), func.sum(case((Nota.status == "autorizada", 1), else_=0)),
                   aut(Nota.valor_servico), aut(Nota.valor_iss), aut(Nota.ret_iss),
                   aut(func.coalesce(Nota.ret_pis, 0) + func.coalesce(Nota.ret_cofins, 0) + func.coalesce(Nota.ret_csll, 0)
                       + func.coalesce(Nota.ret_irrf, 0) + func.coalesce(Nota.ret_cp, 0)))
            .where(Nota.empresa_id.in_(ids), Nota.competencia >= ini, Nota.competencia < fim,
                   Nota.papel.in_(["prestada", "tomada"]))
            .group_by(Nota.empresa_id, Nota.papel)):
        nfs[(eid, papel)] = {"notas": qtd, "autorizadas": int(aut_q or 0), "valor_autorizado": dec(valor),
                             "iss": dec(iss), "iss_retido": dec(ret_iss), "retencoes_federais": dec(ret_fed)}
    ent = {eid: {"notas": q, "valor_autorizado": dec(v)} for eid, q, v in db.execute(
        select(NfeEntrada.empresa_id, func.count(), func.coalesce(func.sum(
            case((NfeEntrada.situacao == "autorizada", NfeEntrada.valor_total), else_=0)), 0))
        .where(NfeEntrada.empresa_id.in_(ids),
               NfeEntrada.data_emissao >= datetime.combine(ini, datetime.min.time()),
               NfeEntrada.data_emissao < datetime.combine(fim, datetime.min.time()))
        .group_by(NfeEntrada.empresa_id))}
    vazio = {"notas": 0, "autorizadas": 0, "valor_autorizado": Decimal("0.00"), "iss": Decimal("0.00"),
             "iss_retido": Decimal("0.00"), "retencoes_federais": Decimal("0.00")}
    return {"mes": m, "empresas": [{
        "cnpj": e.cnpj, "numero": e.numero, "nome": nome(e),
        "nfse_prestadas": nfs.get((e.id, "prestada"), vazio), "nfse_tomadas": nfs.get((e.id, "tomada"), vazio),
        "nfe_entrada": ent.get(e.id, {"notas": 0, "valor_autorizado": Decimal("0.00")}),
    } for e in lista]}


def buscas(db: Session, es: Escopo) -> dict:
    from app.api.buscas import estado_buscas
    r = estado_buscas(db, es.escritorio_id)
    if es.empresa_fixa:
        for k in ("ativas", "recentes"):
            r[k] = [j for j in r[k] if j.get("empresa_id") == es.empresa_fixa]
    return r


def pedir_busca(db: Session, es: Escopo, empresa_ref: str | None, tipo: str = "incremental") -> dict:
    """Busca das notas no ADN (e no ISSNet, onde vale): só leitura, na fila do sistema."""
    from app.api.buscas import NovaBusca, nova_busca
    if tipo not in ("incremental", "refazer"):
        raise HTTPException(422, "Tipo de busca inválido: use incremental ou refazer.")
    e = empresa(db, es, empresa_ref)
    return nova_busca(e.id, NovaBusca(tipo=tipo), db, es.escritorio_id)


def fechamento(db: Session, es: Escopo, mes: str | None = None) -> dict:
    from app import fechamento as fch
    from app.api.fechamento import _mes as mes_fechamento
    if es.empresa_fixa:
        raise HTTPException(403, "O fechamento do mês vale para todas as empresas: use uma chave da conta, sem empresa.")
    if mes and not MES.match(mes):
        raise HTTPException(422, "Mês inválido: use AAAA-MM.")
    return fch.montar(db, es.escritorio_id, mes_fechamento(mes))


# ---------------------------------------------------------------------------
# Importação de XML (NFS-e fora do ADN e NF-e anteriores à captura), como em Exportações > Importar
# ---------------------------------------------------------------------------

MAX_ARQUIVOS_IMPORTACAO = 50


def importar_xml(db: Session, es: Escopo, arquivos: list[tuple[str, bytes]], empresa_ref: str | None = None) -> dict:
    """XML, ZIP ou RAR. Cada nota vai para a empresa da conta que é prestadora, tomadora ou destinatária dela;
    com a empresa informada (ou chave presa a uma empresa), só para ela. Nota já existente é ignorada."""
    from app.api.importacao_xml import importar_na_sessao, nome_valido
    from app.fiscal.importacao import MAX_UPLOAD
    if not arquivos:
        raise HTTPException(422, "Envie ao menos um arquivo.")
    if len(arquivos) > MAX_ARQUIVOS_IMPORTACAO:
        raise HTTPException(422, f"Envie até {MAX_ARQUIVOS_IMPORTACAO} arquivos por vez (ou junte em um ZIP).")
    lidos = []
    for nome_arq, dados in arquivos:
        n = nome_valido(nome_arq)
        if len(dados) > MAX_UPLOAD:
            raise HTTPException(413, f"{n}: passa de 100 MB. Divida em arquivos menores.")
        if not dados:
            raise HTTPException(422, f"{n}: arquivo vazio.")
        lidos.append((n, dados))
    empresa_id = empresa(db, es, empresa_ref).id if empresa_ref not in (None, "") else es.empresa_fixa
    r = importar_na_sessao(db, es.escritorio_id, lidos, empresa_id)
    nomes = {e.id: e for e in db.scalars(select(Empresa).where(Empresa.id.in_([x["id"] for x in r["empresas"]] or [-1])))}
    r["empresas"] = [{**x, "cnpj": nomes[x["id"]].cnpj, "numero": nomes[x["id"]].numero}
                     for x in r["empresas"] if x["id"] in nomes]
    return r


# ---------------------------------------------------------------------------
# Exportação em lote
# ---------------------------------------------------------------------------

CAMPOS_EXPORTACAO = ("tipo", "inicio", "fim", "campo_data", "status", "relatorio", "incluir_xml", "incluir_eventos",
                     "incluir_pdf", "incluir_nfe", "documento", "por_destinacao")


def exportar(db: Session, es: Escopo, empresas_ref: list[str] | None = None, **filtros) -> dict:
    """Cria a exportação. Sem empresas: todas as ativas da conta (uma pasta por empresa). O ZIP sai em
    prestados|tomados/<tipo de nota>/<número-nome>/."""
    from app.api.exportacoes import criar_exportacao
    dados = {k: v for k, v in filtros.items() if k in CAMPOS_EXPORTACAO and v is not None}
    if es.empresa_fixa:
        alvo = [empresa(db, es, r) for r in (empresas_ref or [None])]
        if any(e.id != es.empresa_fixa for e in alvo):
            raise HTTPException(404, "Empresa não encontrada.")
        return exportacao_out(db, criar_exportacao(es.empresa_fixa, {**dados, "escopo": "empresa"}, db, es.escritorio_id))
    if empresas_ref:
        alvo = list({e.id: e for e in (empresa(db, es, r) for r in empresas_ref)}.values())
        if len(alvo) == 1:
            return exportacao_out(db, criar_exportacao(alvo[0].id, {**dados, "escopo": "empresa"}, db, es.escritorio_id))
        dados.update(escopo="selecionadas", empresas=[e.id for e in alvo])
        return exportacao_out(db, criar_exportacao(alvo[0].id, dados, db, es.escritorio_id))
    lista = empresas(db, es)
    if not lista:
        raise HTTPException(422, "Nenhuma empresa ativa na conta.")
    return exportacao_out(db, criar_exportacao(lista[0].id, {**dados, "escopo": "todas"}, db, es.escritorio_id))


def exportacao_out(db: Session, x: dict | Exportacao) -> dict:
    if isinstance(x, Exportacao):
        from app.api.exportacoes import _out
        x = _out(db, x)
    return {k: x.get(k) for k in ("id", "status", "descricao", "total_notas", "erro", "criado_em", "escopo", "arquivo",
                                  "disponivel")}


def _exportacao(db: Session, es: Escopo, exp_id: int) -> Exportacao:
    from app.api.escopo import obter_exportacao
    x = obter_exportacao(db, exp_id, es.escritorio_id)
    if es.empresa_fixa and (x.empresa_id != es.empresa_fixa or (x.filtros or {}).get("escopo", "empresa") != "empresa"):
        raise HTTPException(404, "Exportação não encontrada.")
    return x


def exportacao(db: Session, es: Escopo, exp_id: int) -> dict:
    return exportacao_out(db, _exportacao(db, es, exp_id))


def exportacao_arquivo(db: Session, es: Escopo, exp_id: int):
    """(caminho do ZIP, nome do arquivo)."""
    from app.core.config import config
    from app.jobs.exportador import Filtros, nome_arquivo
    x = _exportacao(db, es, exp_id)
    if x.status != "concluido" or not x.zip_path:
        raise HTTPException(409, "A exportação ainda não terminou." if x.status in ("fila", "gerando")
                            else "A exportação não foi gerada: veja o erro.")
    p = config().dados_dir / x.zip_path
    if not p.is_file():
        raise HTTPException(410, "O arquivo desta exportação não existe mais. Gere de novo.")
    return p, nome_arquivo(db.get(Empresa, x.empresa_id), Filtros.model_validate(x.filtros))


def _utc(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

