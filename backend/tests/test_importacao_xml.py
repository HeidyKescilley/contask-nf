"""Envio de XMLs que não estão no ADN: XML solto, ZIP e RAR, padrão nacional e ABRASF, sem duplicar."""
import io
import zipfile
from decimal import Decimal as D
from pathlib import Path

import pytest

from tests.adn_simulado import chave_fake, evento_xml, nfse_xml
from tests.test_api_publica import _limites_zerados  # noqa: F401 (fixture)
from tests.test_assistente import llm  # noqa: F401 (fixture)
from tests.xml_municipal import abrasf_10, abrasf_204

PREST = "11444777000161"
TOMA = "11222333000181"
RAR = Path(__file__).parent / "importacao_teste.rar"


@pytest.fixture()
def empresas(cliente):
    from app.core.db import nova_sessao
    from app.models import Empresa
    with nova_sessao() as db:
        a = Empresa(escritorio_id=1, cnpj=PREST, razao_social="PRESTADOR FICTICIO LTDA")
        b = Empresa(escritorio_id=1, cnpj=TOMA, razao_social="TOMADOR FICTICIO LTDA")
        db.add_all([a, b])
        db.commit()
        return {"prest": a.id, "toma": b.id}


def _enviar(cliente, *arquivos):
    files = [("arquivos", (nome, dados, "application/octet-stream")) for nome, dados in arquivos]
    return cliente.post("/api/notas/importar", files=files)


def _notas(empresa_id):
    from sqlalchemy import select
    from app.core.db import nova_sessao
    from app.models import Nota
    with nova_sessao() as db:
        return {n.chave: n for n in db.scalars(select(Nota).where(Nota.empresa_id == empresa_id))}


def _zip(*itens) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dados in itens:
            z.writestr(nome, dados)
    return buf.getvalue()


def test_abrasf_204_vai_para_prestador_e_tomador_com_retencoes(cliente, empresas):
    r = _enviar(cliente, ("nota.xml", abrasf_204(123, prest=PREST, toma=TOMA)))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["notas_novas"] == 2 and d["duplicadas"] == 0  # uma prestada e uma tomada
    n = _notas(empresas["prest"])["MUN5300108" + PREST + "123"]
    assert n.papel == "prestada" and n.origem == "importada_abrasf" and n.status == "autorizada"
    assert n.valor_servico == D("1000.00") and n.numero == "123" and n.emitente_uf == "DF"
    assert (n.ret_pis, n.ret_cofins, n.ret_csll, n.ret_irrf, n.ret_iss) == (D("6.5"), D("30"), D("10"), D("15"), D("50"))
    t = _notas(empresas["toma"])["MUN5300108" + PREST + "123"]
    assert t.papel == "tomada" and t.emitente_nome == "PRESTADOR MUNICIPAL FICTICIO"
    # de novo: tudo duplicado, nada novo
    d = _enviar(cliente, ("nota.xml", abrasf_204(123, prest=PREST, toma=TOMA))).json()
    assert d["notas_novas"] == 0 and d["duplicadas"] == 2


def test_abrasf_10_cancelada_e_iss_nao_retido(cliente, empresas):
    _enviar(cliente, ("a.xml", abrasf_10(77, prest="99888777000155", toma=TOMA)),
            ("b.xml", abrasf_204(5, prest=PREST, toma="99888777000155", cancelada=True, iss_retido=False)))
    n = _notas(empresas["toma"])["MUN3550308" + "99888777000155" + "77"]
    assert n.ret_irrf == D("7.5") and n.ret_iss == 0 and n.emitente_uf == "SP"
    c = _notas(empresas["prest"])["MUN5300108" + PREST + "5"]
    assert c.status == "cancelada" and c.ret_iss == 0


def test_nacional_com_evento_em_zip_aninhado_e_sem_duplicar_do_adn(cliente, empresas):
    ch1, ch2 = chave_fake(1, PREST), chave_fake(2, PREST)
    interno = _zip(("n2.xml", nfse_xml(ch2, prest=PREST, toma=TOMA)), ("leia.txt", b"ignorar"))
    pacote = _zip(("n1.xml", nfse_xml(ch1, prest=PREST, toma=None)), ("canc.xml", evento_xml(ch1, "101101")),
                  ("sub/outro.zip", interno), ("lixo.xml", b"<html>nada</html>"), ("ruim.xml", b"<a><b></a>"))
    d = _enviar(cliente, ("lote.zip", pacote)).json()
    assert d["notas_novas"] == 3 and d["eventos_novos"] == 1  # n1 (prestada), n2 (prestada e tomada)
    assert d["invalidos"] == 1 and d["nao_nfse"] == 1
    ns = _notas(empresas["prest"])
    assert ns[ch1].status == "cancelada" and ns[ch1].origem == "importada_nacional"
    assert ns[ch2].status == "autorizada"
    d = _enviar(cliente, ("lote.zip", pacote)).json()
    assert d["notas_novas"] == 0 and d["eventos_novos"] == 0


def test_rar(cliente, empresas):
    from app.fiscal import importacao
    try:
        importacao._ferramenta_rar()
    except importacao.ErroArquivo:
        pytest.skip("Sem bsdtar/unrar nesta máquina.")
    d = _enviar(cliente, ("lote.rar", RAR.read_bytes())).json()
    assert d["notas_novas"] == 4 and d["arquivos_xml"] == 2


def test_nota_de_fora_do_escritorio_e_tipo_errado(cliente, empresas):
    d = _enviar(cliente, ("x.xml", abrasf_204(1, prest="99888777000155", toma="44555666000199"))).json()
    assert d["notas_novas"] == 0 and d["sem_empresa"] == 1
    assert _enviar(cliente, ("planilha.xlsx", b"x")).status_code == 422
    assert _enviar(cliente, ("q.zip", b"PK\x03\x04quebrado")).status_code == 422


def test_isolamento_entre_escritorios(cliente, empresas, app_teste):
    """Outro escritório com a mesma empresa: a nota enviada por um não aparece no outro."""
    from app.core.db import nova_sessao
    from app.models import Empresa, Escritorio
    with nova_sessao() as db:
        db.add(Escritorio(id=2, nome="Outro"))
        db.flush()
        outra = Empresa(escritorio_id=2, cnpj=PREST, razao_social="PRESTADOR FICTICIO LTDA")
        db.add(outra)
        db.commit()
        oid = outra.id
    _enviar(cliente, ("nota.xml", abrasf_204(321, prest=PREST, toma=TOMA)))
    assert _notas(oid) == {}


def test_pdf_de_nota_abrasf_explica(cliente, empresas):
    _enviar(cliente, ("nota.xml", abrasf_204(55, prest=PREST, toma=TOMA)))
    n = _notas(empresas["prest"])["MUN5300108" + PREST + "55"]
    r = cliente.get(f"/api/notas/{n.id}/pdf")
    assert r.status_code == 422 and "ABRASF" in r.json()["detail"]
    assert cliente.get(f"/api/notas/{n.id}/xml").status_code in (200, 402, 403)


def test_importacao_pela_api_publica(cliente, empresas, _limites_zerados):  # noqa: F811
    from tests.test_api_publica import _chave, _h
    chave = _chave(cliente)
    files = [("arquivos", ("notas.zip", _zip(("a.xml", abrasf_204(321, prest=PREST, toma=TOMA))), "application/zip"))]
    r = cliente.post("/api/v1/importacoes", files=files, headers=_h(chave))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["notas_novas"] == 2 and {e["cnpj"] for e in d["empresas"]} == {PREST, TOMA}
    assert _notas(empresas["prest"])["MUN5300108" + PREST + "321"].origem == "importada_abrasf"
    # Empresa informada: só ela recebe a nota
    files = [("arquivos", ("b.xml", abrasf_204(322, prest=PREST, toma=TOMA), "application/xml"))]
    d = cliente.post("/api/v1/importacoes", params={"empresa": TOMA}, files=files, headers=_h(chave)).json()
    assert d["notas_novas"] == 1 and "MUN5300108" + PREST + "322" not in _notas(empresas["prest"])
    # Chave presa a uma empresa: só as notas dela
    presa = _chave(cliente, empresa_id=empresas["prest"])
    files = [("arquivos", ("c.xml", abrasf_204(323, prest=PREST, toma=TOMA), "application/xml"))]
    d = cliente.post("/api/v1/importacoes", files=files, headers=_h(presa)).json()
    assert d["notas_novas"] == 1 and "MUN5300108" + PREST + "323" not in _notas(empresas["toma"])
    assert cliente.post("/api/v1/importacoes", params={"empresa": TOMA}, files=files, headers=_h(presa)).status_code == 404
    # Tipo errado e sem chave
    ruim = [("arquivos", ("nota.pdf", b"%PDF", "application/pdf"))]
    assert cliente.post("/api/v1/importacoes", files=ruim, headers=_h(chave)).status_code == 422
    assert cliente.post("/api/v1/importacoes", files=files).status_code == 401


def test_importacao_pelo_mcp(cliente, empresas, llm):  # noqa: F811
    import base64
    from sqlalchemy import select
    from app.core.db import nova_sessao
    from app.models import IaAuditoria
    from tests.test_assistente import _chamar, _ligar, _rpc
    _ligar(cliente)
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Agente"}).json()["token"]
    assert "importar_xml" in {t["name"] for t in _rpc(cliente, token, "tools/list").json()["result"]["tools"]}
    b64 = base64.b64encode(abrasf_204(401, prest=PREST, toma=TOMA)).decode()
    r, raw = _chamar(cliente, token, "importar_xml", {"arquivos": [{"nome": "n.xml", "conteudo_base64": b64}],
                                                      "empresa": PREST})
    assert not raw["isError"] and r["notas_novas"] == 1, r
    assert _notas(empresas["prest"])["MUN5300108" + PREST + "401"].origem == "importada_abrasf"
    # A auditoria não guarda o conteúdo do arquivo
    with nova_sessao() as db:
        a = db.scalars(select(IaAuditoria).where(IaAuditoria.ferramenta == "importar_xml")).all()[-1]
        assert b64 not in str(a.entrada) and "NFS-e" in a.resultado
    erro, raw = _chamar(cliente, token, "importar_xml", {"arquivos": [{"nome": "n.xml", "conteudo_base64": "@@@"}]})
    assert raw["isError"] and "base64" in erro["erro"]
    erro, raw = _chamar(cliente, token, "importar_xml", {"arquivos": [{"nome": "n.txt", "conteudo_base64": b64}]})
    assert raw["isError"] and "XML, ZIP ou RAR" in erro["erro"]
