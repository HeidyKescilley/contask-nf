"""Assistente e MCP configurando empresas emissoras: resumo do servidor, trava do "sim" e escopo do token."""
from __future__ import annotations

import pytest

from tests.certs import dv_cnpj
from tests.test_assistente import _chamar, _conversa, _ligar, _msg, _rpc, llm  # noqa: F401 (fixture)
from tests.test_emissor_motor import _pronta
from tests.test_empresas import _contabilidade

NOVA = dv_cnpj("223334440001")
SERVICO = {"descricao": "Honorários contábeis", "ctribnac": "17.19.01", "cnbs": "1.1302.21.00"}


@pytest.fixture()
def receita(monkeypatch):
    from app.core import brasilapi

    def consultar(cnpj, cliente=None):
        if cnpj != NOVA:
            raise brasilapi.BrasilApiErro("CNPJ não encontrado na BrasilAPI.", nao_encontrado=True)
        return {"cnpj": cnpj, "razao_social": "PADARIA EXEMPLO LTDA", "nome_fantasia": None, "uf": "DF",
                "municipio": "Brasilia", "situacao_cadastral": "ATIVA",
                "bruto": {"opcao_pelo_simples": True, "opcao_pelo_mei": False, "codigo_municipio_ibge": 5300108}}
    monkeypatch.setattr(brasilapi, "consultar", consultar)


def test_confirmacao_de_configuracao():
    from app.assistente.confirmacao import eh_confirmacao
    assert eh_confirmacao("sim", "configuracao") and eh_confirmacao("pode salvar", "configuracao")
    assert not eh_confirmacao("emite", "configuracao") and not eh_confirmacao("salva", "emissao")


def test_cadastra_cnpj_novo_so_depois_do_sim(cliente, llm, receita):
    assert _contabilidade(cliente).status_code == 200
    _ligar(cliente)
    cid = _conversa(cliente)
    preparo = ("ferramentas", [("preparar_configuracao", {"cnpj": NOVA, "servicos": [SERVICO]})])
    # Prepara e tenta salvar no mesmo turno: recusado
    llm.turnos.append([("ferramentas", [("consultar_cnpj", {"cnpj": NOVA})]), preparo,
                       ("ferramentas", [("salvar_configuracao", {})]), ("texto", "Confira o resumo.")])
    novas = _msg(cliente, cid, "Configura a Padaria Exemplo para emitir")
    assert llm.resultados[0]["ja_cadastrada"] is False and llm.resultados[0]["simples"] is True
    resumo = novas[0]["texto"]
    assert novas[0]["papel"] == "resumo" and "Cadastrar a empresa" in resumo and "PADARIA EXEMPLO" in resumo
    assert "Simples Nacional (ME/EPP" in resumo and "Brasília / DF" in resumo and "17.19.01" in resumo
    assert "confirmação" in llm.resultados[-1]["erro"]
    assert all(e["cnpj"] != NOVA for e in cliente.get("/api/empresas").json())
    # "Emite" não confirma configuração
    llm.turnos.append([("ferramentas", [("salvar_configuracao", {})]), ("texto", "...")])
    _msg(cliente, cid, "emite")
    assert "confirmação" in llm.resultados[-1]["erro"]
    # A LLM prepara de novo depois do "sim": o mesmo resumo vale
    llm.turnos.append([preparo, ("texto", "Confere?")])
    _msg(cliente, cid, "Configura de novo")
    llm.turnos.append([preparo, ("ferramentas", [("salvar_configuracao", {})]), ("texto", "Salvo.")])
    _msg(cliente, cid, "sim, pode salvar")
    res = llm.resultados[-1]
    assert res["salvo"] and res["empresa_cadastrada"] and res["servicos_criados"] == 1, res
    e = next(x for x in cliente.get("/api/empresas").json() if x["cnpj"] == NOVA)
    assert e["emite_nfse"] and e["modo_certificado"] == "contabilidade"
    emi = cliente.get(f"/api/emissor/empresas/{e['id']}").json()
    assert emi["config"]["op_simples"] == "3" and emi["config"]["reg_ap_trib_sn"] == "1"
    assert emi["config"]["cod_municipio"] == "5300108" and emi["config"]["regime_tributario"] == "simples"
    serv = cliente.get(f"/api/emissor/empresas/{e['id']}/servicos").json()
    assert [(s["ctribnac"], s["cnbs"]) for s in serv] == [("171901", "113022100")]
    # O mesmo "sim" não grava de novo
    llm.turnos.append([("ferramentas", [("salvar_configuracao", {})]), ("texto", "...")])
    _msg(cliente, cid, "sim")
    assert "já foi usado" in llm.resultados[-1]["erro"]


def test_configura_empresa_da_conta_e_valida(cliente, llm, receita):
    e, _ = _pronta(cliente)
    _ligar(cliente)
    cid = _conversa(cliente)
    # Fora do Simples sem cIndOp/cClassTrib: recusado
    llm.turnos.append([("ferramentas", [("preparar_configuracao", {
        "cnpj": e["cnpj"], "regime_tributario": "presumido", "servicos": [SERVICO]})]), ("texto", "...")])
    _msg(cliente, cid, "Muda para lucro presumido")
    assert "cIndOp" in llm.resultados[-1]["erro"]
    # Os sugeridos vêm das tabelas oficiais
    llm.turnos.append([("ferramentas", [("buscar_codigo_servico", {"texto": "contabilidade", "ctribnac": "17.19.01"})]),
                       ("texto", "...")])
    _msg(cliente, cid, "Quais códigos?")
    cod = llm.resultados[-1]
    assert cod["servicos"][0]["ctribnac"] == "171901" and cod["cindop_sugeridos"] and cod["cclasstrib_sugeridos"]
    # Série e número da empresa que já emite por outro sistema
    llm.turnos.append([("ferramentas", [("preparar_configuracao", {
        "cnpj": e["cnpj"], "serie": "900", "proximo_numero": 57, "inscricao_municipal": "0745123"})]), ("texto", "...")])
    novas = _msg(cliente, cid, "Série 900, próximo número 57")
    assert "rascunho_id" in llm.resultados[-1], llm.resultados[-1]
    assert "Série da DPS: 900; próximo número: 57" in novas[0]["texto"] and "Configurar o emissor" in novas[0]["texto"]
    llm.turnos.append([("ferramentas", [("salvar_configuracao", {})]), ("texto", "Salvo.")])
    _msg(cliente, cid, "sim")
    assert llm.resultados[-1]["salvo"] and llm.resultados[-1]["empresa_cadastrada"] is False
    cfg = cliente.get(f"/api/emissor/empresas/{e['id']}").json()["config"]
    assert (cfg["serie"], cfg["proximo_numero"], cfg["inscricao_municipal"], cfg["op_simples"]) == ("900", 57, "0745123", "3")
    # CNPJ que não é da conta e não está na Receita: recusado
    llm.turnos.append([("ferramentas", [("preparar_configuracao", {"cnpj": dv_cnpj("776665550001")})]), ("texto", "...")])
    _msg(cliente, cid, "Configura outro")
    assert "Receita" in llm.resultados[-1]["erro"] or "BrasilAPI" in llm.resultados[-1]["erro"]


def test_conta_de_empresa_nao_cadastra_outro_cnpj(cliente, llm, receita):
    from app.core.db import nova_sessao
    from app.models import Escritorio
    assert _contabilidade(cliente).status_code == 200
    with nova_sessao() as db:
        for esc in db.query(Escritorio):
            esc.tipo = "empresa"
        db.commit()
    _ligar(cliente)
    cid = _conversa(cliente)
    llm.turnos.append([("ferramentas", [("preparar_configuracao", {"cnpj": NOVA, "servicos": [SERVICO]})]),
                       ("texto", "...")])
    _msg(cliente, cid, "Cadastra a padaria")
    assert "não cadastra outros CNPJs" in llm.resultados[-1]["erro"]


def test_mcp_so_salva_com_o_escopo_configurar(cliente, llm, receita):
    assert _contabilidade(cliente).status_code == 200
    _ligar(cliente)
    r = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Claude"})
    token, tid = r.json()["token"], r.json()["id"]
    assert r.json()["configurar"] is False
    nomes = [t["name"] for t in _rpc(cliente, token, "tools/list").json()["result"]["tools"]]
    assert "preparar_configuracao" in nomes and "salvar_configuracao" not in nomes
    prep, _ = _chamar(cliente, token, "preparar_configuracao", {"cnpj": NOVA, "servicos": [SERVICO]})
    res, raw = _chamar(cliente, token, "salvar_configuracao", {"rascunho_id": prep["rascunho_id"]})
    assert raw["isError"]
    assert cliente.put(f"/api/perfil/mcp/tokens/{tid}", json={"emitir": False, "configurar": True, "limite_dia": 5,
                                                               "valor_maximo": 100}).json()["configurar"] is True
    nomes = [t["name"] for t in _rpc(cliente, token, "tools/list").json()["result"]["tools"]]
    assert "salvar_configuracao" in nomes and "emitir_nota" not in nomes
    prep, _ = _chamar(cliente, token, "preparar_configuracao", {"cnpj": NOVA, "servicos": [SERVICO]})
    res, raw = _chamar(cliente, token, "salvar_configuracao", {"rascunho_id": prep["rascunho_id"]})
    assert res["salvo"] and res["empresa_cadastrada"] and not raw["isError"]
    res, _ = _chamar(cliente, token, "salvar_configuracao", {"rascunho_id": prep["rascunho_id"]})
    assert "já foi usado" in res["erro"]
