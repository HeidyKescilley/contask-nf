"""Funções do escritório pela API pública (/api/v1) e pelo MCP: número da empresa, notas capturadas, NF-e de entrada,
resumo do mês, buscas, fechamento e exportação em lote com as pastas número-nome."""
from __future__ import annotations

import io
import zipfile

from tests.test_api_publica import _chave, _h, _limites_zerados  # noqa: F401 (fixture)
from tests.test_assistente import _chamar, _ligar, _rpc, llm  # noqa: F401 (fixture)
from tests.test_exportacao import EMP, OUTUBRO, emp  # noqa: F401 (fixture)


def test_api_do_escritorio(cliente, emp):
    eid, chaves = emp
    chave = _chave(cliente)
    # Número da empresa pela API; repetido dá 409; a empresa passa a ser achada pelo número
    r = cliente.put(f"/api/v1/empresas/{EMP}/numero", json={"numero": "1001"}, headers=_h(chave))
    assert r.status_code == 200 and r.json()["numero"] == "1001", r.text
    lista = cliente.get("/api/v1/empresas", headers=_h(chave)).json()
    assert {e["numero"] for e in lista["dados"]} >= {"1001"} and lista["total"] == 2  # contabilidade e cliente
    outra = next(e for e in lista["dados"] if e["cnpj"] != EMP)
    assert cliente.put(f"/api/v1/empresas/{outra['cnpj']}/numero", json={"numero": "1001"},
                       headers=_h(chave)).status_code == 409
    # Notas capturadas pelo número, por período
    r = cliente.get("/api/v1/notas", params={"empresa": "1001", "tipo": "prestadas", "inicio": "2026-10-01",
                                             "fim": "2026-10-31"}, headers=_h(chave))
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["total"] == 30 and corpo["dados"][0]["empresa"]["numero"] == "1001"
    nid = corpo["dados"][0]["id"]
    assert cliente.get(f"/api/v1/notas/{nid}", headers=_h(chave)).json()["chave"] in chaves.values()
    assert cliente.get(f"/api/v1/notas/{nid}/xml", headers=_h(chave)).content.startswith(b"<")
    assert cliente.get(f"/api/v1/notas/{nid}/pdf", headers=_h(chave)).content[:4] == b"%PDF"
    assert cliente.get("/api/v1/notas", params={"empresa": "9999"}, headers=_h(chave)).status_code == 404
    # NF-e de entrada (nenhuma neste cenário), resumo, buscas e fechamento
    assert cliente.get("/api/v1/nfe-entradas", headers=_h(chave)).json()["total"] == 0
    resumo = cliente.get("/api/v1/resumo", params={"mes": "2026-10"}, headers=_h(chave)).json()
    linha = next(e for e in resumo["empresas"] if e["numero"] == "1001")
    assert linha["nfse_prestadas"]["notas"] >= 27 and linha["nfse_tomadas"]["notas"] >= 11
    assert "ativas" in cliente.get("/api/v1/buscas", headers=_h(chave)).json()
    assert cliente.get("/api/v1/fechamento", params={"mes": "2026-10"}, headers=_h(chave)).status_code == 200
    # Exportação em lote: todas as empresas, pastas prestados|tomados/NFS-e/<número-nome>
    r = cliente.post("/api/v1/exportacoes", json={"inicio": "2026-10-01", "fim": "2026-10-31"}, headers=_h(chave))
    assert r.status_code == 202, r.text
    x = r.json()
    assert x["escopo"] == "todas" and x["status"] == "concluido"
    assert cliente.get(f"/api/v1/exportacoes/{x['id']}", headers=_h(chave)).json()["disponivel"]
    z = zipfile.ZipFile(io.BytesIO(cliente.get(f"/api/v1/exportacoes/{x['id']}/arquivo", headers=_h(chave)).content))
    nomes = z.namelist()
    assert any(n.startswith("prestados/NFS-e/1001-Ação/") for n in nomes)
    assert any(n.startswith("tomados/NFS-e/1001-Ação/") for n in nomes)
    # Várias empresas escolhidas pelo número e pelo CNPJ
    r = cliente.post("/api/v1/exportacoes", json={"empresas": ["1001", outra["cnpj"]], **OUTUBRO}, headers=_h(chave))
    assert r.status_code == 202 and r.json()["escopo"] == "selecionadas", r.text
    # Chave presa a uma empresa: só ela
    presa = _chave(cliente, empresa_id=outra["id"])
    assert cliente.get("/api/v1/notas", params={"empresa": "1001"}, headers=_h(presa)).status_code == 404
    assert cliente.get("/api/v1/empresas", headers=_h(presa)).json()["total"] == 1
    assert cliente.get(f"/api/v1/notas/{nid}", headers=_h(presa)).status_code == 404
    assert cliente.get("/api/v1/fechamento", headers=_h(presa)).status_code == 403
    assert cliente.get(f"/api/v1/exportacoes/{x['id']}", headers=_h(presa)).status_code == 404
    # Sem chave, nada
    assert cliente.get("/api/v1/notas").status_code == 401


def test_mcp_do_escritorio(cliente, emp, llm):
    eid, _ = emp
    _ligar(cliente)
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Agente"}).json()["token"]
    nomes = {t["name"] for t in _rpc(cliente, token, "tools/list").json()["result"]["tools"]}
    assert {"empresas_da_conta", "notas_capturadas", "exportar_notas", "ver_exportacao", "resumo_do_mes"} <= nomes
    assert "definir_numero_empresa" not in nomes  # só com o escopo configurar
    lista, _ = _chamar(cliente, token, "empresas_da_conta", {})
    assert lista["total"] == 2
    cliente.patch(f"/api/empresas/{eid}", json={"numero": "1001"})
    notas, _ = _chamar(cliente, token, "notas_capturadas", {"empresa": "1001", "tipo": "tomadas", **OUTUBRO})
    assert notas["total"] == 12
    nota, _ = _chamar(cliente, token, "ver_nota_capturada", {"nota_id": notas["dados"][0]["id"]})
    link = nota["link_xml"].split("://", 1)[1].split("/", 1)[1]
    assert cliente.get("/" + link).content.startswith(b"<")
    assert cliente.get("/" + link[:-3] + "abc").status_code == 404
    x, _ = _chamar(cliente, token, "exportar_notas", {"empresas": ["1001"], **OUTUBRO})
    assert x["status"] == "concluido", x
    pronta, _ = _chamar(cliente, token, "ver_exportacao", {"exportacao_id": x["id"]})
    z = cliente.get("/" + pronta["link_zip"].split("://", 1)[1].split("/", 1)[1])
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert any(n.startswith("prestados/NFS-e/1001-Ação/") for n in zipfile.ZipFile(io.BytesIO(z.content)).namelist())
    erro, raw = _chamar(cliente, token, "notas_capturadas", {"empresa": "9999"})
    assert raw["isError"] and "não encontrada" in erro["erro"]
