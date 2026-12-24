"""Content-Security-Policy das telas (o frontend compilado servido pelo próprio sistema).

Tudo vem do próprio domínio: o sistema não carrega script, fonte nem imagem de fora. O único script inline é o
que aplica o tema antes da primeira pintura (frontend/index.html); ele entra pelo hash, calculado do index.html
compilado, então mudar esse script não exige mexer aqui. Estilos inline continuam liberados (atributo style do
React e o reprodutor das gravações do Monitoramento)."""
from __future__ import annotations

import base64
import hashlib
import re
from functools import lru_cache
from pathlib import Path

_INLINE = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)


def hashes_inline(html: str) -> list[str]:
    return [f"'sha256-{base64.b64encode(hashlib.sha256(s.encode('utf-8')).digest()).decode()}'"
            for s in _INLINE.findall(html)]


def montar(html: str | None) -> str:
    scripts = " ".join(["'self'", *hashes_inline(html or "")])
    return "; ".join([
        "default-src 'self'",
        f"script-src {scripts}",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "media-src 'self' data: blob:",
        "frame-src 'self' blob:",  # DANFSe em PDF (blob) e o mapa de calor do Monitoramento (a própria tela)
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'self'",
    ])


@lru_cache(maxsize=4)
def politica(dist: Path, _versao: float) -> str:
    index = dist / "index.html"
    return montar(index.read_text(encoding="utf-8") if index.is_file() else None)


def para(dist: Path) -> str:
    """Política do index.html atual (recalcula quando o build muda)."""
    index = dist / "index.html"
    return politica(dist, index.stat().st_mtime if index.is_file() else 0.0)
