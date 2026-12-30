"""Assistente (chat e MCP) e monitor de erros: LLM falsa, isolamento, trava do "sim", escopo do token e chaves."""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests.conftest import entrar_admin
from tests.test_emissor_motor import _emissao, _pronta, sefin  # noqa: F401 (fixture)
from tests.test_empresas import CLIENTE


# ---------------------------------------------------------------------------
# LLM falsa: cada turno segue um roteiro de passos ("ferramentas", [(nome, args)]) ou ("texto", "...")
# ---------------------------------------------------------------------------

class Roteiro:
    def __init__(self):
        self.turnos: list[list] = []
        self.resultados: list[dict] = []
        self.sistemas: list[str] = []
        self.historicos: list[list] = []


@pytest.fixture()
def llm(monkeypatch):
    import json
    from app.assistente import conversa, provedores
    r = Roteiro()

    class Falso:
        def __init__(self, sistema, historico):
            self.passos = list(r.turnos.pop(0)) if r.turnos else [("texto", "ok")]
            r.sistemas.append(sistema)
            r.historicos.append(historico)

        def passo(self):
            tipo, conteudo = self.passos.pop(0) if self.passos else ("texto", "fim")
            if tipo == "texto":
                return provedores.Passo(conteudo, [], 10, 5)
            return provedores.Passo("", [provedores.Chamada(f"c{i}", n, a) for i, (n, a) in enumerate(conteudo)], 10, 5)

        def resultados(self, itens):
            r.resultados.extend(json.loads(c) for _, c in itens)

    monkeypatch.setattr(provedores, "fabrica_dialogo",
                        lambda prov, chave, modelo, esf, sistema, defs, hist: Falso(sistema, hist))
    monkeypatch.setattr(provedores, "fabrica_modelos", lambda prov, chave: ["claude-opus-5-5", "claude-sonnet-5-5"])
    conversa.zerar_limites()
    from app.core import chaves_api
    chaves_api.zerar_limites()
    return r


CHAVE_SECRETA = "sk-ant-teste-1234567890-SEGREDO"


def _ligar(cliente, **extra):
    entrar_admin(cliente)
    r = cliente.put("/api/admin/assistente/provedores/anthropic/chave", json={"chave": CHAVE_SECRETA})
    assert r.status_code == 200 and r.json()["final_chave"] == "REDO" and CHAVE_SECRETA not in r.text
    corpo = {"ligado": True, "provedor": "anthropic", "modelo": "claude-opus-5-5", "esforco": "low",
             "liberar_todos": True, "liberar_teste": True, "escritorios": [],
             "limites": {"mensagens_minuto": 50, "mensagens_dia": 500, "tokens_mes_escritorio": 1000000,
                         "caracteres_mensagem": 2000, "ferramentas_mensagem": 8}, **extra}
    r = cliente.put("/api/admin/assistente", json=corpo)
    assert r.status_code == 200, r.text
    return r.json()


def _conversa(cliente) -> int:
    r = cliente.post("/api/assistente/conversas")
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _msg(cliente, cid, texto):
    r = cliente.post(f"/api/assistente/conversas/{cid}/mensagens", json={"texto": texto})
    assert r.status_code == 200, r.text
    return r.json()["mensagens"]


def _preparo(e, **extra):
    return ("ferramentas", [("preparar_nota", {"cnpj_prestador": e["cnpj"], "valor": 150.5,
                                               "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda",
                                               **extra})])


# ---------------------------------------------------------------------------
# Administração
# ---------------------------------------------------------------------------

def test_admin_assistente_chave_cifrada_e_so_para_admin(cliente, llm):
    # Sessão do sistema não abre a administração
    assert cliente.get("/api/admin/assistente").status_code == 401
    r = _ligar(cliente)
    assert CHAVE_SECRETA not in str(r)
    prov = next(p for p in r["provedores"] if p["id"] == "anthropic")
    assert prov["tem_chave"] and prov["final_chave"] == "REDO"
    assert r["instrucao"]["texto"].startswith("Você é o Assistente de Emissão")
    t = cliente.post("/api/admin/assistente/provedores/anthropic/testar").json()
    assert t["teste_ok"] and "claude-opus-5-5" in t["modelos"]
    # A chave está cifrada no banco
    from app.core.db import nova_sessao
    from app.models import IaProvedor
    with nova_sessao() as db:
        p = db.get(IaProvedor, "anthropic")
        assert CHAVE_SECRETA not in p.chave_cifrada
    # Ligar sem chave do provedor é recusado; provedor desconhecido também
    corpo = {"ligado": True, "provedor": "openai", "modelo": "gpt-x", "limites": r["limites"]}
    assert cliente.put("/api/admin/assistente", json=corpo).status_code == 422
    assert cliente.put("/api/admin/assistente/provedores/zzz/chave", json={"chave": "x" * 20}).status_code == 404
    # O provedor principal ligado não perde a chave
    assert cliente.delete("/api/admin/assistente/provedores/anthropic/chave").status_code == 409


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

def test_chat_desligado_ate_a_liberacao(cliente, llm):
    assert cliente.get("/api/assistente/estado").json()["disponivel"] is False
    assert cliente.post("/api/assistente/conversas").status_code == 403
    _ligar(cliente, liberar_todos=False)
    assert cliente.get("/api/assistente/estado").json()["motivo"].startswith("O assistente ainda não foi liberado")
    _ligar(cliente)
    assert cliente.get("/api/assistente/estado").json()["disponivel"] is True
    # O usuário pode desligar para si
    cliente.put("/api/perfil/assistente", json={"ligado": False})
    assert cliente.get("/api/assistente/estado").json()["disponivel"] is False


def test_emissao_so_com_sim_depois_do_resumo(cliente, llm, sefin):
    e, s = _pronta(cliente)
    _ligar(cliente)
    cid = _conversa(cliente)
    # Turno 1: prepara e tenta emitir no mesmo turno (sem o "sim" do usuário): recusado
    llm.turnos.append([_preparo(e), ("ferramentas", [("emitir_nota", {})]), ("texto", "Confira o resumo.")])
    novas = _msg(cliente, cid, "Emite uma nota de 150,50 para o tomador")
    assert [m["papel"] for m in novas] == ["resumo", "assistente"]
    resumo = novas[0]["texto"]
    assert "R$ 150,50" in resumo and "Tomador Teste Ltda" in resumo and "Homologação" in resumo
    assert llm.resultados[0]["pronta"] is True
    assert "confirmação" in llm.resultados[1]["erro"]
    assert sefin.recebidas == []
    # Turno 2: resposta que não é confirmação clara (pede mudança): recusado
    llm.turnos.append([("ferramentas", [("emitir_nota", {})]), ("texto", "Certo, vou ajustar.")])
    _msg(cliente, cid, "sim, mas muda o valor para 200")
    assert "confirmação" in llm.resultados[-1]["erro"] and sefin.recebidas == []
    # Turno 3: "sim": emite, e o PDF fica ligado à resposta
    llm.turnos.append([("ferramentas", [("emitir_nota", {})]), ("texto", "Nota emitida.")])
    novas = _msg(cliente, cid, "Sim, pode emitir")
    assert llm.resultados[-1]["situacao"] == "autorizada" and len(sefin.recebidas) == 1
    nota_id = novas[-1]["dados"]["notas"][0]["nota_id"]
    assert cliente.get(f"/api/emissor/notas/{nota_id}").json()["valor_servico"] == 150.5
    # O mesmo "sim" não vale para outra emissão
    llm.turnos.append([("ferramentas", [("emitir_nota", {})]), ("texto", "...")])
    _msg(cliente, cid, "sim")
    assert "já foi usado" in llm.resultados[-1]["erro"] and len(sefin.recebidas) == 1
    # A conversa guarda tudo; o resumo vai para a LLM como resumo do sistema
    msgs = cliente.get(f"/api/assistente/conversas/{cid}").json()["mensagens"]
    assert msgs[0]["papel"] == "usuario" and msgs[1]["papel"] == "resumo"
    assert any("[Resumo mostrado pelo sistema]" in t for _, t in llm.historicos[-1])
    # Auditoria registra cada ferramenta
    from app.core.db import nova_sessao
    from app.models import IaAuditoria, IaUso
    with nova_sessao() as db:
        aud = [a.ferramenta for a in db.query(IaAuditoria).order_by(IaAuditoria.id)]
        assert aud[:2] == ["preparar_nota", "emitir_nota"] and aud.count("emitir_nota") == 4
        assert db.query(IaUso).count() == 4


def test_preparar_de_novo_depois_do_sim_nao_pede_outra_confirmacao(cliente, llm, sefin):
    """A LLM às vezes refaz a preparação depois do "sim": com os mesmos dados, vale o resumo já confirmado."""
    e, s = _pronta(cliente)
    _ligar(cliente)
    cid = _conversa(cliente)
    llm.turnos.append([_preparo(e), ("texto", "Confira.")])
    _msg(cliente, cid, "Emite igual à penúltima")
    llm.turnos.append([_preparo(e), ("ferramentas", [("emitir_nota", {})]), ("texto", "Nota emitida.")])
    novas = _msg(cliente, cid, "Sim")
    assert llm.resultados[-2]["ja_confirmado"] is True
    assert llm.resultados[-1].get("situacao") == "autorizada", llm.resultados[-1]
    assert len(sefin.recebidas) == 1
    assert [m["papel"] for m in novas] == ["assistente"]  # nenhum resumo novo
    # Com dados diferentes, o "sim" não vale: aparece um resumo novo
    llm.turnos.append([_preparo(e), ("texto", "Confira.")])
    _msg(cliente, cid, "Outra igual")
    llm.turnos.append([_preparo(e, valor=999), ("ferramentas", [("emitir_nota", {})]), ("texto", "...")])
    novas = _msg(cliente, cid, "sim")
    assert "ja_confirmado" not in llm.resultados[-2] and "confirmação" in llm.resultados[-1]["erro"]
    assert novas[0]["papel"] == "resumo" and len(sefin.recebidas) == 1


def test_rascunho_vencido_ou_alterado_nao_emite(cliente, llm, sefin):
    e, s = _pronta(cliente)
    _ligar(cliente)
    cid = _conversa(cliente)
    llm.turnos.append([_preparo(e), ("texto", "Confira.")])
    _msg(cliente, cid, "Emite 150,50")
    from app.core.db import nova_sessao
    from app.models import IaRascunho
    with nova_sessao() as db:
        r = db.query(IaRascunho).one()
        r.criado_em = r.criado_em - timedelta(minutes=11)
        db.commit()
    llm.turnos.append([("ferramentas", [("emitir_nota", {})]), ("texto", "...")])
    _msg(cliente, cid, "sim")
    assert "venceu" in llm.resultados[-1]["erro"]
    # Dados alterados depois do resumo
    llm.turnos.append([_preparo(e), ("texto", "Confira.")])
    _msg(cliente, cid, "De novo, 150,50")
    with nova_sessao() as db:
        r = db.query(IaRascunho).order_by(IaRascunho.id.desc()).first()
        r.dados = {**r.dados, "valor": "99999.00"}
        db.commit()
    llm.turnos.append([("ferramentas", [("emitir_nota", {})]), ("texto", "...")])
    _msg(cliente, cid, "sim")
    assert "mudaram" in llm.resultados[-1]["erro"] and sefin.recebidas == []


def test_isolamento_de_empresas_e_conversas(cliente, app_teste, llm, sefin):
    from fastapi.testclient import TestClient
    e, s = _pronta(cliente)
    _ligar(cliente)
    cid = _conversa(cliente)
    # CNPJ que não é do escritório, e empresa sem emissão marcada
    llm.turnos.append([("ferramentas", [("listar_empresas", {}),
                                        ("preparar_nota", {"cnpj_prestador": "11222333000181", "valor": 10}),
                                        ("listar_servicos", {"cnpj_prestador": "11.222.333/0001-81"})]),
                       ("texto", "...")])
    _msg(cliente, cid, "Quais empresas?")
    lista, prep, serv = llm.resultados
    assert [x["cnpj"].replace(".", "").replace("/", "").replace("-", "") for x in lista["empresas"]] == [e["cnpj"]]
    assert "não encontrada" in prep["erro"] and "não encontrada" in serv["erro"]
    # Outro escritório não vê a conversa nem as notas
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as outro:
        assert outro.post("/api/auth/cadastrar", json={"nome": "Outro", "email": "outro@x.local",
                                                       "senha": "Senha-Forte-123"}).status_code == 201
        assert outro.get(f"/api/assistente/conversas/{cid}").status_code == 404
        assert outro.post(f"/api/assistente/conversas/{cid}/mensagens", json={"texto": "oi"}).status_code == 404
        cid2 = outro.post("/api/assistente/conversas").json()["id"]
        llm.turnos.append([("ferramentas", [("listar_empresas", {}),
                                            ("preparar_nota", {"cnpj_prestador": e["cnpj"], "valor": 10}),
                                            ("consultar_notas", {})]), ("texto", "...")])
        outro.post(f"/api/assistente/conversas/{cid2}/mensagens", json={"texto": "emite"})
        lista, prep, notas = llm.resultados[-3:]
        assert lista["empresas"] == [] and "não encontrada" in prep["erro"] and notas["notas"] == []


def test_limites_do_chat(cliente, llm):
    _ligar(cliente, limites={"mensagens_minuto": 2, "mensagens_dia": 500, "tokens_mes_escritorio": 1000000,
                             "caracteres_mensagem": 100, "ferramentas_mensagem": 2})
    cid = _conversa(cliente)
    r = cliente.post(f"/api/assistente/conversas/{cid}/mensagens", json={"texto": "x" * 150})
    assert r.status_code == 422
    # Loop de ferramentas é cortado
    llm.turnos.append([("ferramentas", [("listar_empresas", {})])] * 5)
    novas = _msg(cliente, cid, "oi")
    assert "Não consegui concluir" in novas[-1]["texto"]
    _msg(cliente, cid, "oi")
    assert cliente.post(f"/api/assistente/conversas/{cid}/mensagens", json={"texto": "oi"}).status_code == 429


def test_uso_livre_nao_tem_limite_do_dia_nem_do_mes(cliente, llm):
    from app.core.db import nova_sessao
    from app.models import Escritorio
    _ligar(cliente, limites={"mensagens_minuto": 50, "mensagens_dia": 1, "tokens_mes_escritorio": 1000000,
                             "caracteres_mensagem": 2000, "ferramentas_mensagem": 8})
    cid = _conversa(cliente)
    _msg(cliente, cid, "oi")
    r = cliente.post(f"/api/assistente/conversas/{cid}/mensagens", json={"texto": "oi"})
    assert r.status_code == 429  # conta comum: limite
    with nova_sessao() as db:
        for e in db.query(Escritorio):
            e.uso_livre = True
        db.commit()
    _msg(cliente, cid, "oi de novo")  # uso livre: segue sem limite


def test_confirmacao_regra_fixa():
    from app.assistente.confirmacao import eh_confirmacao
    for t in ("sim", "Sim!", "pode emitir", "confirmo", "ok, pode", "isso mesmo, sim"):
        assert eh_confirmacao(t), t
    for t in ("não", "sim, mas troca o tomador", "sim 200", "cancela", "talvez", "pode emitir pro outro cliente",
              "o que é ISS?", ""):
        assert not eh_confirmacao(t), t
    assert eh_confirmacao("pode cancelar", "cancelamento") and not eh_confirmacao("pode emitir", "cancelamento")


# ---------------------------------------------------------------------------
# MCP
# ---------------------------------------------------------------------------

def _rpc(cliente, token, metodo, params=None, id_=1):
    return cliente.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": metodo, "params": params or {}},
                        headers={"Authorization": f"Bearer {token}"})


def _chamar(cliente, token, nome, args):
    import json
    r = _rpc(cliente, token, "tools/call", {"name": nome, "arguments": args})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    return json.loads(res["content"][0]["text"]), res


def test_mcp_token_escopo_e_limites(cliente, llm, sefin):
    e, s = _pronta(cliente)
    _ligar(cliente)
    r = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Claude Desktop"})
    assert r.status_code == 201
    token = r.json()["token"]
    assert token.startswith("cnf_mcp_")
    perfil = cliente.get("/api/perfil/assistente").json()
    assert perfil["mcp"]["url"].endswith("/mcp") and "token" not in perfil["tokens"][0]
    # Sem token, token errado
    assert cliente.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    assert _rpc(cliente, "cnf_mcp_errado", "ping").status_code == 401
    ini = _rpc(cliente, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                               "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    assert ini["protocolVersion"] == "2025-06-18" and ini["serverInfo"]["name"] == "contask-nf"
    nomes = [t["name"] for t in _rpc(cliente, token, "tools/list").json()["result"]["tools"]]
    assert "preparar_nota" in nomes and "emitir_nota" not in nomes
    # Sem o escopo "emitir": prepara, mas não emite
    prep, _ = _chamar(cliente, token, "preparar_nota", {"valor": 300, "tomador_documento": CLIENTE,
                                                        "tomador_nome": "Tomador Teste Ltda"})
    assert prep["pronta"] and "Para emitir" not in prep["resumo"]
    res, raw = _chamar(cliente, token, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
    assert raw["isError"] and sefin.recebidas == []
    # Liga o escopo com limites
    tid = perfil["tokens"][0]["id"]
    assert cliente.put(f"/api/perfil/mcp/tokens/{tid}", json={"emitir": True, "limite_dia": 1,
                                                               "valor_maximo": 500}).status_code == 200
    alto, _ = _chamar(cliente, token, "preparar_nota", {"valor": 900, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"})
    assert "rascunho_id" in alto, alto
    res, _ = _chamar(cliente, token, "emitir_nota", {"rascunho_id": alto["rascunho_id"]})
    assert "máximo" in res["erro"]
    prep, _ = _chamar(cliente, token, "preparar_nota", {"valor": 300, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"})
    res, raw = _chamar(cliente, token, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
    assert res["situacao"] == "autorizada" and not raw["isError"]
    pdf = next(c for c in raw["content"] if c["type"] == "resource")["resource"]
    assert pdf["mimeType"] == "application/pdf" and pdf["blob"]
    link = pdf["uri"].split("://", 1)[1].split("/", 1)[1]
    assert cliente.get("/" + link).content[:4] == b"%PDF"
    assert cliente.get("/mcp/pdf/1.9999999999.abc").status_code == 404
    # Rascunho usado não vale de novo; limite do dia
    res, _ = _chamar(cliente, token, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
    assert "já foi usado" in res["erro"]
    prep, _ = _chamar(cliente, token, "preparar_nota", {"valor": 100, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"})
    res, _ = _chamar(cliente, token, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
    assert "Limite de 1 notas" in res["erro"] and len(sefin.recebidas) == 1
    # Revogado: não entra mais
    assert cliente.delete(f"/api/perfil/mcp/tokens/{tid}").status_code == 204
    assert _rpc(cliente, token, "ping").status_code == 401


def test_mcp_rascunho_de_outro_token_nao_vale(cliente, llm, sefin):
    e, s = _pronta(cliente)
    _ligar(cliente)
    t1 = cliente.post("/api/perfil/mcp/tokens", json={"nome": "A", "emitir": True}).json()["token"]
    t2 = cliente.post("/api/perfil/mcp/tokens", json={"nome": "B", "emitir": True}).json()["token"]
    prep, _ = _chamar(cliente, t1, "preparar_nota", {"valor": 100, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"})
    res, _ = _chamar(cliente, t2, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
    assert "Não há nada preparado" in res["erro"] and sefin.recebidas == []


def test_repetir_nota_igual_a_anterior(cliente, llm, sefin):
    """ "Emita igual à última / à nº X": consultar_notas acha a nota e ver_nota devolve os dados para preparar_nota."""
    e, s = _pronta(cliente)
    _ligar(cliente)
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "A", "emitir": True}).json()["token"]
    for valor, desc in ((300, "Consultoria de outubro"), (450, "Consultoria de novembro")):
        prep, _ = _chamar(cliente, token, "preparar_nota", {
            "valor": valor, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda",
            "tomador_email": "fin@tomador.local", "descricao": desc, "retencoes": {"irrf": 4.5},
            "informacoes_complementares": "Pedido 77"})
        # retenção vem como alíquota: 4,5% de IRRF sobre o valor
        assert f"IRRF 4,5% = R$ {valor * 0.045:.2f}".replace(".", ",") in prep["resumo"], prep["resumo"]
        res, _ = _chamar(cliente, token, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
        assert res["situacao"] == "autorizada", res
    lista, _ = _chamar(cliente, token, "consultar_notas", {})
    ultima, penultima = lista["notas"][:2]
    assert ultima["valor"] == "R$ 450,00" and penultima["valor"] == "R$ 300,00"
    # Pelo número da NFS-e ("a nota 2"; o número vem gravado com zeros à esquerda ou não)
    from app.core.db import nova_sessao
    from app.models import NotaEmitida, ServicoEmissor
    with nova_sessao() as db:
        db.get(NotaEmitida, penultima["nota_id"]).numero_nfse = "2"
        db.commit()
    achada, _ = _chamar(cliente, token, "consultar_notas", {"numero_nfse": "nº 002"})
    assert [n["nota_id"] for n in achada["notas"]] == [penultima["nota_id"]]
    vista, _ = _chamar(cliente, token, "ver_nota", {"nota_id": penultima["nota_id"]})
    rep = vista["repetir"]
    assert rep["valor"] == 300 and rep["descricao"] == "Consultoria de outubro" and rep["retencoes"] == {"irrf": 4.5}
    assert rep["tomador_documento"] == CLIENTE and rep["tomador_email"] == "fin@tomador.local"
    assert rep["informacoes_complementares"] == "Pedido 77" and rep["servico_id"] == s["id"]
    # Os dados de repetir passam direto para preparar_nota
    prep, _ = _chamar(cliente, token, "preparar_nota", rep)
    assert prep["pronta"] and "R$ 300,00" in prep["resumo"] and "Consultoria de outubro" in prep["resumo"]
    # Serviço apagado: avisa em vez de trocar por outro
    with nova_sessao() as db:
        db.get(ServicoEmissor, s["id"]).ativo = False
        db.commit()
    vista, _ = _chamar(cliente, token, "ver_nota", {"nota_id": ultima["nota_id"]})
    assert "servico_id" not in vista["repetir"] and "não está mais cadastrado" in vista["repetir"]["aviso"]


def test_servico_de_evento_pede_os_dados_do_evento(cliente, llm, sefin):
    """Item 12 / 17.10: sem o evento a validação recusa (E0390); com ele, o resumo mostra e repetir devolve."""
    e, _ = _pronta(cliente)
    _ligar(cliente)
    s = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos",
                     json={"descricao": "Organização de feira", "ctribnac": "171001", "cnbs": "118066100"}).json()
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "A", "emitir": True}).json()["token"]
    base = {"valor": 800, "servico_id": s["id"], "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"}
    prep, _ = _chamar(cliente, token, "preparar_nota", base)
    assert not prep["pronta"] and "E0390" in " ".join(prep["problemas"])
    evento = {"nome": "Feira do Livro", "inicio": "01/11/2026", "fim": "05/11/2026",
              "endereco": {"cep": "70040-010", "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul"}}
    prep, _ = _chamar(cliente, token, "preparar_nota", {**base, "evento": evento, "obra": {"cno": "123"}})
    assert prep["pronta"], prep
    assert "Evento: Feira do Livro, 01/11/2026 a 05/11/2026, SBS Quadra 2, 10, Asa Sul, CEP 70040-010" in prep["resumo"]
    assert "Obra" not in prep["resumo"]  # o código não pede obra: não vai à nota
    res, _ = _chamar(cliente, token, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
    assert res["situacao"] == "autorizada", res
    vista, _ = _chamar(cliente, token, "ver_nota", {"nota_id": res["nota_id"]})
    assert vista["repetir"]["evento"]["nome"] == "Feira do Livro" and "obra" not in vista["repetir"]
    prep, _ = _chamar(cliente, token, "preparar_nota", vista["repetir"])
    assert prep["pronta"], prep


# ---------------------------------------------------------------------------
# Monitor de erros de emissão
# ---------------------------------------------------------------------------

def test_monitor_registra_rejeicao_e_resolve(cliente, sefin):
    e, s = _pronta(cliente)
    sefin.modo = "rejeita"
    n = cliente.post("/api/emissor/notas", json=_emissao(e, s)).json()
    assert n["situacao"] == "rejeitada" and isinstance(n["ajuda"], list)
    # Sessão do sistema não vê a aba
    assert cliente.get("/api/admin/erros").status_code == 401
    entrar_admin(cliente)
    g = cliente.get("/api/admin/erros").json()
    assert g["total"] == 1 and g["grupos"][0]["codigo"] == "E0160" and g["grupos"][0]["escritorios"] == 1
    assert g["grupos"][0]["catalogo"] is None and g["grupos"][0]["tendencia"][-1] == 1
    d = cliente.get("/api/admin/erros/E0160").json()
    assert d["ocorrencias"][0]["origem"] == "tela" and d["ocorrencias"][0]["resolvida_em"] is None
    assert "tomador" not in str(d["ocorrencias"][0]).lower() or "Tomador Teste" not in str(d)
    assert cliente.put("/api/admin/erros/E0160", json={"situacao": "analise", "anotacao": "Ver Simples"}).status_code == 200
    # Reenvio autorizado resolve o registro
    sefin.modo = "ok"
    assert cliente.post(f"/api/emissor/notas/{n['id']}/reenviar", json=_emissao(e, s)).json()["situacao"] == "autorizada"
    d = cliente.get("/api/admin/erros/E0160").json()
    assert d["ocorrencias"][0]["resolvida_em"] and d["situacao"] == "analise" and d["anotacao"] == "Ver Simples"


def test_catalogo_e_mascara():
    from app.emissor.catalogo_erros import ajuda, ajuda_da_nota
    from app.emissor.monitor_erros import mascarar
    assert ajuda("e0008")["quem"] == "contask" and ajuda("XYZ") is None
    assert [a["codigo"] for a in ajuda_da_nota([{"codigo": "E0235"}, {"codigo": "E0235"}, {"codigo": "Z"}])] == ["E0235"]
    m = mascarar("Tomador 12.345.678/0001-90 CPF 123.456.789-09 email a@b.com")
    assert "12.345" not in m and "123.456" not in m and "a@b.com" not in m


def test_dps_sem_tomador_no_diagnostico():
    from app.assistente.diagnostico import dps_sem_tomador
    xml = b'<DPS xmlns="http://www.sped.fazenda.gov.br/nfse"><infDPS><prest><CNPJ>1</CNPJ></prest><toma><CNPJ>2</CNPJ><xNome>Segredo</xNome></toma></infDPS></DPS>'
    t = dps_sem_tomador(xml)
    assert "Segredo" not in t and "<prest>" in t.replace("ns0:", "")


def test_servicos_pelo_nome_e_consulta_tributaria_no_chat_e_no_mcp(cliente, llm, sefin):
    e, s = _pronta(cliente)
    _ligar(cliente)
    cliente.post(f"/api/emissor/empresas/{e['id']}/servicos", json={
        "nome": "Procedimento cirúrgico", "descricao": "Procedimento cirúrgico ambulatorial",
        "ctribnac": "171701", "cnbs": "113011000"})
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Claude Desktop"}).json()["token"]
    nomes = [t["name"] for t in _rpc(cliente, token, "tools/list").json()["result"]["tools"]]
    assert "consulta_tributaria" in nomes and "listar_servicos" in nomes
    lista, _ = _chamar(cliente, token, "listar_servicos", {})
    assert [x["nome"] for x in lista["servicos"]] == ["Honorários contábeis", "Procedimento cirúrgico"]
    outro = lista["servicos"][1]["servico_id"]
    # Descrição só desta nota, códigos do serviço escolhido
    prep, _ = _chamar(cliente, token, "preparar_nota", {"valor": 300, "servico_id": outro, "descricao": "Exérese de lesão",
                                                        "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"})
    assert prep["pronta"] and "Exérese de lesão" in prep["resumo"]
    ct, raw = _chamar(cliente, token, "consulta_tributaria", {"servico": "contabilidade", "valor": 1000})
    assert not raw["isError"] and ct["reforma"] and ct["retencoes"] and "contador" in ct["aviso"]
    assert ct["reforma"][0]["item"] and ct["retencoes"][0]["ano_atual"]["tributos"]
    ct, _ = _chamar(cliente, token, "consulta_tributaria", {"servico": "x"})
    assert "erro" in ct


def test_resumo_mostra_retencoes_e_padrao_da_instrucao(cliente, llm, sefin):
    """Sem retenção, o resumo diz "nenhuma"; com as padrão, mostra alíquota, valor de cada uma e o líquido."""
    from app.assistente.instrucao import SISTEMA
    for regra in ("PIS 0,65%", "COFINS 3%", "CSLL 1%", "IRRF 1,5%", "2% a 5%", "não destacar retenção nenhuma"):
        assert regra in SISTEMA
    _pronta(cliente)
    _ligar(cliente)
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "A", "emitir": True}).json()["token"]
    base = {"valor": 1000, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"}
    prep, _ = _chamar(cliente, token, "preparar_nota", base)
    assert "Retenções: nenhuma" in prep["resumo"] and "Valor líquido" not in prep["resumo"]
    prep, _ = _chamar(cliente, token, "preparar_nota", {
        **base, "retencoes": {"pis": 0.65, "cofins": 3, "csll": 1, "irrf": 1.5}})
    assert prep["pronta"], prep
    r = prep["resumo"]
    for trecho in ("PIS 0,65% = R$ 6,50", "COFINS 3% = R$ 30,00", "CSLL 1% = R$ 10,00", "IRRF 1,5% = R$ 15,00",
                   "Valor líquido: R$ 938,50"):
        assert trecho in r, r


def test_mcp_emissor_empresas_e_conta(cliente, llm, sefin):
    e, s = _pronta(cliente)
    _ligar(cliente)
    so_leitura = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Leitura"}).json()["token"]
    nomes = {t["name"] for t in _rpc(cliente, so_leitura, "tools/list").json()["result"]["tools"]}
    assert {"tomadores", "notas_recorrentes", "ver_empresa", "issnet", "consumo_da_conta"} <= nomes
    assert not ({"reenviar_nota", "criar_recorrente", "editar_empresa", "ambiente_de_emissao"} & nomes)
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Tudo", "emitir": True, "configurar": True}).json()["token"]
    # Tomadores
    r, raw = _chamar(cliente, token, "salvar_tomador", {"documento": "11222333000181", "nome": "Cliente MCP Ltda",
                                                        "email": "cliente@exemplo.example"})
    assert not raw["isError"], r
    lista, _ = _chamar(cliente, token, "tomadores", {"busca": "MCP"})
    tid = next(t["id"] for t in lista["tomadores"] if t["nome"] == "Cliente MCP Ltda")
    erro, raw = _chamar(cliente, token, "apagar_tomador", {"tomador_id": tid, "confirmado": False})
    assert raw["isError"]
    _, raw = _chamar(cliente, token, "apagar_tomador", {"tomador_id": tid, "confirmado": True})
    assert not raw["isError"]
    # Emite, confere a situação; envio só com o sim
    prep, _ = _chamar(cliente, token, "preparar_nota", {"valor": 120, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"})
    nota, _ = _chamar(cliente, token, "emitir_nota", {"rascunho_id": prep["rascunho_id"]})
    assert nota["situacao"] == "autorizada", nota
    sit, raw = _chamar(cliente, token, "verificar_situacao_nota", {"nota_id": nota["nota_id"]})
    assert not raw["isError"], sit
    erro, raw = _chamar(cliente, token, "enviar_nota", {"origem": "emitida", "nota_id": nota["nota_id"], "canal": "email",
                                                       "para": "x@exemplo.example", "confirmado": False})
    assert raw["isError"] and "confirmado" in erro["erro"]
    # Recorrente a partir de um rascunho; pausa, retoma e apaga
    prep, _ = _chamar(cliente, token, "preparar_nota", {"valor": 80, "tomador_documento": CLIENTE, "tomador_nome": "Tomador Teste Ltda"})
    rec, raw = _chamar(cliente, token, "criar_recorrente", {"rascunho_id": prep["rascunho_id"], "nome": "Mensalidade",
                                                           "dia": 5, "confirmado": True})
    if not raw["isError"]:
        lista, _ = _chamar(cliente, token, "notas_recorrentes", {"empresa": e["cnpj"]})
        assert [x["nome"] for x in lista["recorrentes"]] == ["Mensalidade"]
        p, _ = _chamar(cliente, token, "pausar_recorrente", {"recorrente_id": rec["id"], "ativa": False})
        assert p["ativa"] is False
        _, raw = _chamar(cliente, token, "apagar_recorrente", {"recorrente_id": rec["id"], "confirmado": True})
        assert not raw["isError"]
    else:
        assert "teste grátis" in rec["erro"], rec
    # Empresa: ver e editar o apelido
    emp, raw = _chamar(cliente, token, "ver_empresa", {"empresa": e["cnpj"]})
    assert not raw["isError"] and emp["cnpj"] == e["cnpj"], emp
    r, raw = _chamar(cliente, token, "editar_empresa", {"empresa": e["cnpj"], "apelido": "Apelido MCP"})
    assert not raw["isError"] and r["apelido"] == "Apelido MCP", r
    # ISSNet, reforma e uso da conta
    for nome, args in (("issnet", {}), ("consumo_da_conta", {}), ("primeiros_passos", {}),
                       ("checkups_de_fornecedores", {}), ("produtos_da_reforma", {"busca": "22021000"})):
        r, raw = _chamar(cliente, token, nome, args)
        assert not raw["isError"], (nome, r)
    erro, raw = _chamar(cliente, token, "checkup_fornecedor", {"cnpj": "11222333000181", "confirmado": False})
    assert raw["isError"]
