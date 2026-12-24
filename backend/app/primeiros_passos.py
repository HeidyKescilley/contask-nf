"""Primeiros passos do teste grátis: o roteiro de ativação mostrado no Dashboard e usado pela Luiza.

Cada passo é conferido no banco (nada é marcado à mão). Só vale para conta no teste do produto completo;
a conta só da reforma tem o próprio caminho. O último passo (WhatsApp) é opcional e não conta para "travou".
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AtContato, BuscaJob, Certificado, Empresa, Escritorio, NotaEmitida, NotaRecorrente, Usuario,
)


@dataclass(frozen=True)
class Passo:
    id: str
    titulo: str
    ajuda: str  # uma frase do que fazer (tela e Luiza)
    link: str
    opcional: bool = False


CERTIFICADO = Passo("certificado", "Enviar o certificado digital",
                    "Envie o certificado A1 da contabilidade (ou da sua empresa); com ele o sistema busca as notas "
                    "no Portal Nacional. Quem tem procuração dos clientes usa o mesmo certificado.", "/contabilidade")
CERTIFICADO_EMPRESA = Passo("certificado", "Enviar o certificado digital",
                            "Envie o certificado A1 da sua empresa: com ele o sistema busca as notas e emite as novas.",
                            "/minha-empresa")
EMPRESAS = Passo("empresas", "Cadastrar as empresas clientes",
                 "Cadastre os CNPJs dos clientes (um a um ou pela planilha). As empresas com procuração entram na "
                 "busca sozinhas.", "/empresas/nova")
BUSCA = Passo("busca", "Buscar as notas no Portal Nacional",
              "Rode a primeira busca: o sistema baixa os XMLs das notas prestadas e tomadas dos últimos meses.",
              "/dashboard")
EMISSAO = Passo("emissao", "Emitir a primeira nota",
                "Emita uma NFS-e pelo emissor (ou crie uma nota recorrente). Dá para emitir em homologação, "
                "sem valor fiscal, para conhecer.", "/emissor/emitir")
WHATSAPP = Passo("whatsapp", "Conectar o WhatsApp",
                 "Conecte o seu número para emitir e consultar notas pelo WhatsApp.", "/configuracoes?aba=whatsapp",
                 opcional=True)


def roteiro(esc: Escritorio) -> list[Passo]:
    if esc.tipo == "empresa":
        return [CERTIFICADO_EMPRESA, BUSCA, EMISSAO, WHATSAPP]
    return [CERTIFICADO, EMPRESAS, BUSCA, EMISSAO, WHATSAPP]


def vale(esc: Escritorio | None) -> bool:
    return bool(esc and esc.situacao == "teste" and esc.produto != "reforma" and not esc.demonstracao)


def feitos(db: Session, esc_id: int) -> set[str]:
    f: set[str] = set()
    if db.scalar(select(Certificado.id).where(Certificado.escritorio_id == esc_id).limit(1)):
        f.add("certificado")
    if db.scalar(select(Empresa.id).where(Empresa.escritorio_id == esc_id, Empresa.is_contabilidade.is_(False),
                                          Empresa.ativa.is_(True)).limit(1)):
        f.add("empresas")
    if db.scalar(select(BuscaJob.id).join(Empresa, Empresa.id == BuscaJob.empresa_id)
                 .where(Empresa.escritorio_id == esc_id, BuscaJob.status == "concluido").limit(1)):
        f.add("busca")
    if (db.scalar(select(NotaEmitida.id).where(NotaEmitida.escritorio_id == esc_id,
                                               NotaEmitida.situacao == "autorizada").limit(1))
            or db.scalar(select(NotaRecorrente.id).where(NotaRecorrente.escritorio_id == esc_id).limit(1))):
        f.add("emissao")
    if db.scalar(select(AtContato.id).join(Usuario, Usuario.id == AtContato.usuario_id)
                 .where(Usuario.escritorio_id == esc_id).limit(1)):
        f.add("whatsapp")
    return f


def situacao(db: Session, esc: Escritorio | None) -> dict | None:
    """Roteiro com o que já foi feito; None fora do teste."""
    if not vale(esc):
        return None
    f = feitos(db, esc.id)
    passos = [{"id": p.id, "titulo": p.titulo, "ajuda": p.ajuda, "link": p.link, "opcional": p.opcional,
               "feito": p.id in f} for p in roteiro(esc)]
    obrig = [p for p in passos if not p["opcional"]]
    return {"passos": passos, "feitos": sum(p["feito"] for p in obrig), "total": len(obrig),
            "concluido": all(p["feito"] for p in obrig)}


def travou_em(db: Session, esc: Escritorio | None) -> Passo | None:
    """O primeiro passo obrigatório que falta (a Luiza oferece ajuda nele)."""
    if not vale(esc):
        return None
    f = feitos(db, esc.id)
    return next((p for p in roteiro(esc) if not p.opcional and p.id not in f), None)
