"""Termos de Uso e contrato: versão vigente e aceite de cada usuário.

- A administração cria a versão como rascunho e publica quando o texto estiver pronto (sem campos
  entre colchetes). Publicada, a versão não muda mais; a vigente é a última publicada.
- Enquanto não houver versão publicada, nada é pedido a ninguém.
- Quem não aceitou a vigente só usa as rotas de login e de aceite (middleware em core/seguranca.py).
- Conta nova aceita no cadastro; conta criada pela administração aceita no primeiro acesso.
"""
from __future__ import annotations

import hashlib
import re
import threading
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AceiteTermo, TermoVersao, Usuario

# Rotas que quem tem aceite pendente ainda pode chamar
ROTAS_LIVRES = {"/api/termos/vigente", "/api/termos/aceitar"}
# Campos por preencher no texto, como [RAZÃO SOCIAL] ou [00.000.000/0000-00]
_CAMPO = re.compile(r"\[[^\]\n]{1,60}\](?!\()")
_DOCS = Path(__file__).resolve().parents[3] / "docs" / "juridico"

_trava = threading.Lock()
_vigente: tuple[float, int | None] = (0.0, None)  # (momento da leitura, id)
_aceitos: set[tuple[int, int]] = set()  # (versao_id, usuario_id) já conferidos
TTL = 30.0


def limpar_cache() -> None:
    global _vigente
    with _trava:
        _vigente = (0.0, None)
        _aceitos.clear()


def calcular_hash(termos: str, contrato: str) -> str:
    return hashlib.sha256(f"{termos}\n\x1e\n{contrato}".encode("utf-8")).hexdigest()


def campos_pendentes(*textos: str) -> list[str]:
    vistos: list[str] = []
    for t in textos:
        for m in _CAMPO.findall(t or ""):
            if m not in vistos:
                vistos.append(m)
    return vistos


def vigente(db: Session) -> TermoVersao | None:
    return db.scalar(select(TermoVersao).where(TermoVersao.publicado_em.is_not(None))
                     .order_by(TermoVersao.numero.desc()).limit(1))


def _vigente_id(db: Session) -> int | None:
    global _vigente
    with _trava:
        momento, vid = _vigente
        if time.monotonic() - momento < TTL:
            return vid
    v = vigente(db)
    with _trava:
        _vigente = (time.monotonic(), v.id if v else None)
    return v.id if v else None


def pendente(db: Session, usuario: Usuario) -> bool:
    """True quando há versão vigente que este usuário ainda não aceitou. Administração não conta."""
    if usuario.escritorio_id is None:
        return False
    vid = _vigente_id(db)
    if vid is None or (vid, usuario.id) in _aceitos:
        return False
    ok = db.scalar(select(AceiteTermo.id).where(AceiteTermo.versao_id == vid, AceiteTermo.usuario_id == usuario.id))
    if ok is not None:
        with _trava:
            _aceitos.add((vid, usuario.id))
        return False
    return True


def aceitar(db: Session, usuario: Usuario, versao: TermoVersao, ip: str | None, navegador: str | None,
            origem: str = "sistema") -> AceiteTermo:
    ja = db.scalar(select(AceiteTermo).where(AceiteTermo.versao_id == versao.id, AceiteTermo.usuario_id == usuario.id))
    if ja is not None:
        return ja
    a = AceiteTermo(versao_id=versao.id, usuario_id=usuario.id, escritorio_id=usuario.escritorio_id,
                    nome=usuario.nome[:200], email=usuario.email[:200], hash=versao.hash or "",
                    ip=(ip or "")[:64] or None, navegador=(navegador or "")[:300] or None, origem=origem)
    db.add(a)
    db.flush()
    with _trava:
        _aceitos.add((versao.id, usuario.id))
    return a


def versao_json(v: TermoVersao | None, completo: bool = True) -> dict | None:
    if v is None:
        return None
    d = {"id": v.id, "numero": v.numero, "titulo": v.titulo, "resumo": v.resumo, "hash": v.hash,
         "publicado_em": v.publicado_em, "criado_em": v.criado_em}
    if completo:
        d |= {"termos": v.termos, "contrato": v.contrato}
    return d


def rascunho_do_repositorio() -> dict:
    """Textos de partida para a primeira versão: os rascunhos de docs/juridico (sem o aviso de rascunho)."""
    def ler(nome: str) -> str:
        p = _DOCS / nome
        if not p.exists():
            return ""
        linhas = p.read_text(encoding="utf-8").splitlines()
        # tira o título (vira o título da aba) e o bloco "> Rascunho para revisão jurídica"
        saida = [l for l in linhas[1:] if not l.startswith(">")]
        return "\n".join(saida).strip() + "\n"
    return {"titulo": "Termos de Uso e Contrato do Contask NF", "resumo": "",
            "termos": ler("TERMOS_DE_USO.md"), "contrato": ler("CONTRATO.md")}
