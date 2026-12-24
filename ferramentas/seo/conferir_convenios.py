"""Confere na API oficial de Parâmetros Municipais do ADN (só leitura) se cada capital usa o Emissor Nacional.

Roda DENTRO do contêiner de produção (precisa de um certificado A1 para o TLS do ADN), por exemplo:
    docker cp ferramentas/seo contask-app:/tmp/seo
    docker exec -w /app/backend contask-app python /tmp/seo/conferir_convenios.py > convenios.json
(sem argumento o resultado sai na tela; as linhas de progresso vão para o stderr)
Usa o primeiro certificado válido do escritório 1 (a CONTELB, dona do sistema). Grava só o resultado público
(aderente ao emissor nacional / ao ambiente nacional) e a data da consulta; nada do certificado.
"""
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path.cwd()))  # roda com -w /app/backend
from capitais import CAPITAIS  # noqa: E402

from sqlalchemy import select  # noqa: E402

from app.core.certificados import carregar_pfx  # noqa: E402
from app.core.db import nova_sessao  # noqa: E402
from app.emissor import parametros  # noqa: E402
from app.models import Certificado  # noqa: E402


def main(saida: str) -> None:
    with nova_sessao() as db:
        certs = db.scalars(select(Certificado).where(Certificado.escritorio_id == 1,
                                                     Certificado.validade >= datetime.now(timezone.utc))
                           .order_by(Certificado.validade.desc()))
        cert = next(iter(certs), None)
        if cert is None:
            raise SystemExit("Nenhum certificado válido para o TLS do ADN.")
        pfx, senha = carregar_pfx(cert)
    res = {}
    with parametros.ClienteParametros(pfx=pfx, senha=senha) as cli:
        for cmun, nome, uf, slug in CAPITAIS:
            try:
                c = cli.convenio(cmun)
                res[slug] = {"emissor_nacional": c.aderente_emissor_nacional, "ambiente_nacional": c.aderente_ambiente_nacional}
            except parametros.ErroParametros as e:
                res[slug] = {"erro": str(e)}
            print(nome, uf, res[slug], file=sys.stderr)
    texto = json.dumps({"conferido_em": date.today().isoformat(), "fonte":
                                       "API Parâmetros Municipais do ADN (adn.nfse.gov.br/parametrizacao)",
                                       "capitais": res}, ensure_ascii=False, indent=1)
    if saida == "-":
        print(texto)
    else:
        Path(saida).write_text(texto, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "-")
