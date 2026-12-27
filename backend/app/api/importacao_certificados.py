"""Importação de certificados A1 em lote (tela Empresas > Importar certificados).

A pessoa arrasta vários .pfx de uma vez. A senha vem do nome do arquivo (a palavra depois de "senha" ou a
última palavra); o arquivo cuja senha não está no nome volta como `precisa_senha` e a tela pede a senha,
que vem de novo neste mesmo endpoint, com o arquivo. Para cada e-CNPJ aberto:

- a empresa dona do CNPJ é cadastrada (dados da BrasilAPI ou, sem ela, o nome do certificado) ou, se já
  existe, passa a usar o certificado próprio;
- as outras empresas da conta com a mesma raiz de CNPJ (matriz e filiais) que não têm certificado próprio
  recebem o mesmo certificado.

Nada aqui devolve ou registra a senha: o nome do arquivo volta com a senha trocada por pontos.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import PurePath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.empresas import _agendar_busca_inicial, _remover_cert_orfao
from app.api.escopo import escritorio_atual
from app.core import brasilapi
from app.core.certificados import (
    CertificadoInvalido, InfoCertificado, dias_restantes, ler_pfx, salvar_certificado, situacao_validade, validar_para_uso,
)
from app.core.db import sessao
from app.core.demonstracao import eh_demonstracao
from app.core.escritorios import exigir_conta_contador
from app.core.planos import exigir_vaga_cnpj
from app.core.uso import LimiteTeste, exigir_vaga_empresa
from app.fiscal.documentos import formatar_cnpj, raiz_cnpj
from app.jobs import acordar_fila
from app.models import Certificado, Empresa, SyncEstado

router = APIRouter(prefix="/api/importacao", tags=["importacao"])

MAX_ARQUIVOS = 100
EXTENSOES = (".pfx", ".p12")
MASCARA = "••••"


# ---------------------------------------------------------------------------
# Senha no nome do arquivo
# ---------------------------------------------------------------------------

def _sem_extensao(nome: str) -> str:
    base = PurePath(nome or "").name
    return base[: -len(PurePath(base).suffix)] if PurePath(base).suffix.lower() in EXTENSOES else base


def senhas_do_nome(nome: str) -> list[str]:
    """Senhas prováveis, na ordem de tentativa: o que vem depois de "senha" e a última palavra do nome.

    Ex.: "ACME LTDA senha Ab12.pfx", "acme_senha-Ab12.pfx", "ACME LTDA (Ab12).pfx", "12345678000190 Ab12.pfx".
    """
    base = _sem_extensao(nome).strip()
    cands: list[str] = []
    m = None
    for m in re.finditer(r"senha", base, re.IGNORECASE):
        pass  # a última ocorrência de "senha" vale
    if m is not None:
        resto = re.sub(r"^[\s:=_\-.]+", "", base[m.end():]).strip()
        resto = re.sub(r"^\((.*)\)$|^\[(.*)\]$", lambda x: x.group(1) or x.group(2) or "", resto).strip()
        if resto:
            cands += [resto, resto.split()[0], re.split(r"[\s_]+", resto)[0]]
    palavras = base.split()
    if palavras:
        ultima = palavras[-1]
        cands += [ultima, ultima.strip("()[]")]
    pedacos = [p for p in re.split(r"[\s_\-]+", base) if p]
    if pedacos:
        cands.append(pedacos[-1].strip("()[]"))
    parenteses = re.findall(r"[\(\[]([^\)\]]+)[\)\]]", base)
    if parenteses:
        cands.append(parenteses[-1].strip())
    vistos: list[str] = []
    for c in cands:
        if c and c not in vistos and c.lower() != "senha":
            vistos.append(c)
    return vistos[:8]


def nome_mascarado(nome: str, senha: str | None) -> str:
    base = PurePath(nome or "").name
    if senha and senha in base:
        i = base.rfind(senha)
        return base[:i] + MASCARA + base[i + len(senha):]
    return base


def _abrir(pfx: bytes, senhas: list[str]) -> tuple[InfoCertificado, str] | None:
    """Tenta as senhas; devolve None quando nenhuma abre. Arquivo que não é .pfx vira CertificadoInvalido."""
    for s in senhas:
        try:
            info, _, _ = ler_pfx(pfx, s)
            return info, s
        except CertificadoInvalido as ex:
            if not str(ex).startswith("Senha do certificado incorreta"):
                raise
    return None


# ---------------------------------------------------------------------------
# Empresa dona e filiais
# ---------------------------------------------------------------------------

def _empresa_out(e: Empresa) -> dict:
    return {"id": e.id, "cnpj": e.cnpj, "cnpj_formatado": formatar_cnpj(e.cnpj),
            "razao_social": e.apelido or e.razao_social, "ativa": e.ativa}


def _proprio_exato(db: Session, e: Empresa) -> Certificado | None:
    """O certificado próprio da empresa, do mesmo CNPJ (não de outra empresa da raiz nem de procurador)."""
    if e.modo_certificado != "proprio" or not e.certificado_id:
        return None
    c = db.get(Certificado, e.certificado_id)
    return c if c is not None and c.titular_doc == e.cnpj else None


def _sem_certificado_proprio(db: Session, e: Empresa) -> bool:
    """Para as filiais: sem certificado, usando procuração, com certificado de outra raiz ou vencido."""
    if e.modo_certificado != "proprio" or not e.certificado_id:
        return True
    c = db.get(Certificado, e.certificado_id)
    return (c is None or c.tipo != "e-CNPJ" or raiz_cnpj(c.titular_doc) != raiz_cnpj(e.cnpj)
            or situacao_validade(c.validade) == "vencido")


def _usar(db: Session, e: Empresa, cert: Certificado) -> None:
    antigo = e.certificado_id
    e.modo_certificado, e.certificado_id = "proprio", cert.id
    db.flush()
    if antigo and antigo != cert.id:
        _remover_cert_orfao(db, antigo)
    sync = db.get(SyncEstado, e.id)
    if sync and sync.situacao in ("erro_certificado", "sem_procuracao"):
        sync.situacao, sync.ultimo_erro = "nunca_buscada" if not sync.ultimo_nsu else "em_dia", None
    if e.ativa:
        _agendar_busca_inicial(db, e)


def _nova_empresa(db: Session, esc: int, info: InfoCertificado) -> Empresa:
    cnpj = info.titular_doc
    e = Empresa(cnpj=cnpj, razao_social=info.titular_nome.strip() or formatar_cnpj(cnpj), is_contabilidade=False,
                ativa=True, emite_nfse=False, escritorio_id=esc, modo_certificado="proprio")
    if not eh_demonstracao(db, esc):  # na conta de demonstração nada sai do servidor
        try:
            d = brasilapi.consultar(cnpj)
            e.razao_social = d["razao_social"] or e.razao_social
            e.nome_fantasia, e.uf, e.municipio = d["nome_fantasia"], d["uf"], d["municipio"]
            e.situacao_cadastral, e.dados_brasilapi = d["situacao_cadastral"], d["bruto"]
            time.sleep(0.3)  # gentileza com a API pública
        except brasilapi.BrasilApiErro:
            pass  # fica o nome do certificado; a pessoa completa depois
    return e


def _aplicar(db: Session, esc: int, pfx: bytes, senha: str, info: InfoCertificado) -> dict:
    """Grava o certificado e liga às empresas. Devolve acao, empresa, filiais e mensagem."""
    cnpj = info.titular_doc
    e = db.scalar(select(Empresa).where(Empresa.escritorio_id == esc, Empresa.cnpj == cnpj))
    if e is not None and e.is_contabilidade:
        return {"situacao": "erro", "empresa": _empresa_out(e),
                "mensagem": "É o certificado da contabilidade: para trocar, use a tela Contabilidade."}

    acao, mensagens = "criada", []
    if e is None:
        try:
            exigir_vaga_empresa(db, esc)
        except LimiteTeste as erro:
            return {"situacao": "erro", "mensagem": str(erro)}
        try:
            exigir_vaga_cnpj(db, esc)
        except HTTPException as ex:
            return {"situacao": "erro", "mensagem": str(ex.detail)}
        e = _nova_empresa(db, esc, info)
        db.add(e)
        db.flush()
    else:
        atual = _proprio_exato(db, e)
        if atual is not None and atual.thumbprint == info.thumbprint:
            acao = "existente"
        elif atual is not None and dias_restantes(atual.validade) >= info.dias_restantes:
            return {"situacao": "existente", "empresa": _empresa_out(e),
                    "mensagem": f"A empresa já tem um certificado próprio válido até {atual.validade:%d/%m/%Y}; este não foi usado."}
        else:
            acao = "atualizada" if atual is not None else "vinculada"
        if not e.ativa:
            mensagens.append("A empresa está desativada: a busca só roda depois de reativar.")

    with db.no_autoflush:
        cert = salvar_certificado(db, pfx, senha, info, escritorio_id=esc)
    db.flush()
    if acao != "existente":
        _usar(db, e, cert)

    filiais = []
    for f in db.scalars(select(Empresa).where(Empresa.escritorio_id == esc, Empresa.id != e.id,
                                              Empresa.is_contabilidade.is_(False), Empresa.cnpj.like(raiz_cnpj(cnpj) + "%"))):
        if raiz_cnpj(f.cnpj) == raiz_cnpj(cnpj) and _sem_certificado_proprio(db, f):
            _usar(db, f, cert)
            filiais.append(_empresa_out(f))
    if info.dias_restantes < 30:
        mensagens.append(f"O certificado vence em {info.validade:%d/%m/%Y} ({info.dias_restantes} dias).")
    if acao == "existente" and not filiais:
        mensagens.insert(0, "Este certificado já estava cadastrado nesta empresa.")
    db.commit()
    return {"situacao": "existente" if acao == "existente" and not filiais else "adicionado", "acao": acao,
            "empresa": _empresa_out(e), "filiais": filiais, "mensagem": " ".join(mensagens) or None}


# ---------------------------------------------------------------------------
# Rota
# ---------------------------------------------------------------------------

def _senhas_digitadas(valor: str | None) -> dict[int, str]:
    if not valor:
        return {}
    try:
        d = json.loads(valor)
    except ValueError:
        raise HTTPException(422, "Senhas em formato inválido.") from None
    if not isinstance(d, dict):
        raise HTTPException(422, "Senhas em formato inválido.")
    return {int(k): str(v) for k, v in d.items() if str(k).isdigit() and isinstance(v, str)}


@router.post("/certificados")
async def importar_certificados(arquivos: list[UploadFile] = File(...), senhas: str | None = Form(None),
                                db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """`senhas` (opcional) é um JSON {índice do arquivo: senha digitada}; sem ela, a senha vem do nome."""
    exigir_conta_contador(db, esc)
    if len(arquivos) > MAX_ARQUIVOS:
        raise HTTPException(422, f"Envie no máximo {MAX_ARQUIVOS} certificados de uma vez.")
    digitadas = _senhas_digitadas(senhas)
    itens = []
    adicionou = False
    for i, arq in enumerate(arquivos):
        nome = arq.filename or f"certificado-{i + 1}.pfx"
        item: dict = {"indice": i, "arquivo": nome_mascarado(nome, None), "situacao": "erro", "acao": None,
                      "empresa": None, "filiais": [], "titular": None, "titular_doc": None, "tipo": None,
                      "validade": None, "senha_do_nome": False, "mensagem": None}
        itens.append(item)
        if not nome.lower().endswith(EXTENSOES):
            item["mensagem"] = "Não é um certificado A1 (.pfx ou .p12)."
            continue
        pfx = await arq.read()
        digitada = digitadas.get(i)
        tentativas = [digitada] if digitada is not None else senhas_do_nome(nome)
        try:
            aberto = _abrir(pfx, tentativas)
        except CertificadoInvalido as ex:
            item["mensagem"] = str(ex)
            continue
        if aberto is None:
            item["situacao"] = "senha_errada" if digitada is not None else "precisa_senha"
            item["mensagem"] = ("Senha incorreta. Confira e digite de novo." if digitada is not None
                                else "A senha não está no nome do arquivo. Digite a senha.")
            continue
        info, senha = aberto
        if digitada is None:
            item["arquivo"], item["senha_do_nome"] = nome_mascarado(nome, senha), True
        item.update(titular=info.titular_nome, titular_doc=info.titular_doc, tipo=info.tipo,
                    validade=info.validade.isoformat())
        try:
            validar_para_uso(info)
        except CertificadoInvalido as ex:
            item["mensagem"] = str(ex)
            continue
        if info.tipo != "e-CNPJ":
            item["mensagem"] = ("É um e-CPF, de pessoa: não há empresa para cadastrar. Para usá-lo como procurador, "
                                "envie em Contabilidade > segundo certificado.")
            continue
        try:
            item.update(_aplicar(db, esc, pfx, senha, info))
        except HTTPException as ex:
            db.rollback()
            item["situacao"], item["mensagem"] = "erro", str(ex.detail)
            continue
        adicionou = adicionou or item["situacao"] == "adicionado"
    if adicionou:
        acordar_fila()
    resumo = {k: sum(1 for x in itens if x["situacao"] == k)
              for k in ("adicionado", "existente", "precisa_senha", "senha_errada", "erro")}
    return {"itens": itens, "resumo": resumo}
