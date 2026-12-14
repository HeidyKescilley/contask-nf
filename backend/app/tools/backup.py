"""Backup da pasta dados/ num ZIP, com cópia consistente do banco (API de backup do SQLite).

    .venv\\Scripts\\python -m app.tools.backup [--destino PASTA]

Inclui: banco, XMLs e eventos das empresas, certificados (cifrados), foto da migração.
Não inclui: PDFs (são gerados de novo a partir do XML) e exportações (podem ser geradas de novo).

ATENÇÃO: os certificados no backup estão cifrados com CONTASK_CHAVE_MESTRA. Sem a mesma
variável, as notas e os XMLs continuam legíveis, mas o .pfx precisa ser enviado de novo.
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from app.core.config import RAIZ, config

IGNORAR = {"pdf", "exportacoes"}
NOME = re.compile(r"^contask_backup_(\d{8})_(\d{6})\.zip$")
DIAS_GUARDADOS = 14
DIAS_COMPLETOS = 2  # nos dias mais recentes ficam todos (cada versão publicada gera um)


def podar(destino: Path, agora: datetime | None = None) -> list[Path]:
    """Apaga os antigos: 1 por dia (o último) até 14 dias, todos os dos 2 últimos dias. Nunca apaga o mais novo."""
    hoje = (agora or datetime.now()).date()
    arquivos = sorted((p for p in destino.glob("contask_backup_*.zip") if NOME.match(p.name)), key=lambda p: p.name)
    dia = lambda p: datetime.strptime(NOME.match(p.name)[1], "%Y%m%d").date()  # noqa: E731
    ultimo_do_dia = {dia(p): p for p in arquivos}
    apagados = []
    for p in arquivos[:-1]:
        idade = (hoje - dia(p)).days
        if idade < DIAS_COMPLETOS or (idade <= DIAS_GUARDADOS and ultimo_do_dia[dia(p)] == p):
            continue
        p.unlink()
        apagados.append(p)
    return apagados


def fazer_backup(destino: Path | None = None) -> Path:
    dados = config().dados_dir
    destino = destino or (RAIZ / "backups")
    destino.mkdir(parents=True, exist_ok=True)
    final = destino / f"contask_backup_{datetime.now():%Y%m%d_%H%M%S}.zip"
    for resto in destino.glob("contask_backup_*.zip.tmp"):  # backup interrompido no meio
        resto.unlink(missing_ok=True)
    arq = final.with_name(final.name + ".tmp")
    with tempfile.TemporaryDirectory() as tmp:
        copia = Path(tmp) / "contask.db"
        origem = sqlite3.connect(dados / "contask.db")
        alvo = sqlite3.connect(copia)
        with alvo:
            origem.backup(alvo)
        origem.close()
        situacao = alvo.execute("PRAGMA quick_check").fetchone()[0]
        alvo.close()
        if situacao != "ok":
            raise RuntimeError(f"A cópia do banco não passou na conferência: {situacao}")
        with zipfile.ZipFile(arq, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copia, "dados/contask.db")
            for p in sorted(dados.rglob("*")):
                rel = p.relative_to(dados)
                if not p.is_file() or rel.parts[0] in IGNORAR or p.name.startswith("contask.db") or p.suffix == ".tmp":
                    continue
                if len(rel.parts) > 2 and rel.parts[0] == "empresas" and rel.parts[2] in IGNORAR:
                    continue
                z.write(p, f"dados/{rel.as_posix()}")
            z.writestr("LEIA-ME.txt", (
                "Backup do Contask NF.\n\nPara restaurar: feche o sistema, extraia a pasta 'dados' deste ZIP na pasta do "
                "Contask NF (substituindo a atual) e abra o iniciar.bat.\n\nOs certificados estão cifrados com "
                "CONTASK_CHAVE_MESTRA. Sem a mesma variável no ambiente, envie os certificados de novo pela tela: "
                "as notas e os XMLs continuam disponíveis.\n"))
    with zipfile.ZipFile(arq) as z:
        ruim = z.testzip()
    if ruim:
        raise RuntimeError(f"O backup saiu com arquivo corrompido: {ruim}")
    os.replace(arq, final)  # só vira .zip depois de conferido
    return final


def main(argv=None):
    ap = argparse.ArgumentParser(description="Backup da pasta dados/ do Contask NF.")
    ap.add_argument("--destino", type=Path)
    ap.add_argument("--podar", action="store_true", help="apaga os backups antigos depois de criar o novo")
    a = ap.parse_args(argv)
    arq = fazer_backup(a.destino)
    print(f"Backup criado: {arq} ({arq.stat().st_size / 1_048_576:.1f} MB)")
    if a.podar:
        apagados = podar(arq.parent)
        if apagados:
            print(f"Backups antigos apagados: {len(apagados)}")


if __name__ == "__main__":
    sys.exit(main())
