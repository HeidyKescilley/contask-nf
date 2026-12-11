"""Planos: número de CNPJs, conta de empresa com mais de um CNPJ e assistente de IA/MCP por plano."""
from app.core.db import nova_sessao
from app.models import Empresa, Escritorio
from tests.conftest import entrar_admin
from tests.test_empresas import CLIENTE, OUTRA_RAIZ, _contabilidade, _empresa
from tests.test_empresas import dv_cnpj


def _definir(cliente, plano: str | None, tipo: str | None = None, situacao: str = "ativo") -> int:
    esc = cliente.get("/api/auth/eu").json()["escritorio"]["id"]
    with nova_sessao() as db:
        e = db.get(Escritorio, esc)
        e.plano, e.situacao = plano, situacao
        if tipo:
            e.tipo = tipo
        db.commit()
    return esc


def test_sem_plano_nada_muda(cliente):
    assert cliente.get("/api/auth/eu").json()["escritorio"]["plano"] is None
    assert _contabilidade(cliente).status_code == 200
    assert _empresa(cliente).status_code == 201


def test_limite_de_cnpjs_no_cadastro_e_na_reativacao(cliente, monkeypatch):
    from app.core import planos
    monkeypatch.setitem(planos.PLANOS, "contador_basic", planos.Plano("contador_basic", "Contador Basic", "contador", 2, False, planos.Decimal("59.90")))
    _definir(cliente, "contador_basic")
    assert _contabilidade(cliente).status_code == 200
    r = _empresa(cliente)
    assert r.status_code == 201, r.text
    # a contabilidade conta: 2 de 2
    r = _empresa(cliente, cnpj=OUTRA_RAIZ)
    assert r.status_code == 403 and "vai até 2 CNPJs" in r.json()["detail"]
    r = cliente.post("/api/importacao/empresas", json={"linhas": [{"cnpj": OUTRA_RAIZ}]})
    assert r.status_code == 403
    eu = cliente.get("/api/auth/eu").json()["escritorio"]["plano"]
    assert eu["nome"] == "Contador Basic" and eu["cnpjs"] == 2 and eu["max_cnpjs"] == 2
    # desativar libera a vaga; reativar passa pelo limite
    emp = next(e for e in cliente.get("/api/empresas").json() if not e["is_contabilidade"])
    assert cliente.patch(f"/api/empresas/{emp['id']}", json={"ativa": False}).status_code == 200
    assert _empresa(cliente, cnpj=OUTRA_RAIZ).status_code == 201
    r = cliente.patch(f"/api/empresas/{emp['id']}", json={"ativa": True})
    assert r.status_code == 403


def test_teste_gratis_usa_as_regras_do_teste(cliente, monkeypatch):
    from app.core import planos
    monkeypatch.setitem(planos.PLANOS, "contador_basic", planos.Plano("contador_basic", "Contador Basic", "contador", 1, False, planos.Decimal("59.90")))
    _definir(cliente, "contador_basic", situacao="teste")
    assert _contabilidade(cliente).status_code == 200
    assert _empresa(cliente).status_code == 201


def test_empresa_plus_cadastra_ate_tres_cnpjs(cliente):
    esc = _definir(cliente, "empresa_plus", tipo="empresa")
    assert _contabilidade(cliente).status_code == 200
    assert _empresa(cliente).status_code == 201
    assert _empresa(cliente, cnpj=OUTRA_RAIZ).status_code == 201
    r = _empresa(cliente, cnpj=dv_cnpj("776665550001"))
    assert r.status_code == 403 and "Empresa Plus" in r.json()["detail"]
    with nova_sessao() as db:
        assert db.query(Empresa).filter(Empresa.escritorio_id == esc).count() == 3
    # Empresa Individual: um CNPJ só, como antes
    _definir(cliente, "empresa_individual")
    r = _empresa(cliente, cnpj=dv_cnpj("776665550001"))
    assert r.status_code == 403 and "um CNPJ só" in r.json()["detail"]


def test_ia_e_mcp_so_nos_planos_com_ia(cliente):
    from app.assistente import configuracao
    esc = _definir(cliente, "contador_basic")
    with nova_sessao() as db:
        c = configuracao.obter(db)
        c.liberar_todos = True
        db.commit()
        assert "Contador Plus" in configuracao.escritorio_liberado(db, c, esc)
    _definir(cliente, "contador_plus")
    with nova_sessao() as db:
        assert configuracao.escritorio_liberado(db, configuracao.obter(db), esc) is None
    _definir(cliente, "contador_basic", situacao="teste")  # no teste vale a liberação do teste
    with nova_sessao() as db:
        c = configuracao.obter(db)
        c.liberar_teste = True
        db.commit()
        assert configuracao.escritorio_liberado(db, c, esc) is None


def test_admin_escolhe_o_plano(cliente):
    entrar_admin(cliente)
    assert {p["codigo"] for p in cliente.get("/api/admin/planos").json()} >= {"empresa_pro", "contador_pro"}
    meu = cliente.get("/api/auth/eu").json()["escritorio"]["id"]
    r = cliente.put(f"/api/admin/escritorios/{meu}", json={"nome": "Meu", "plano": "empresa_pro"})
    assert r.status_code == 422 and "conta de empresa" in r.json()["detail"]
    assert cliente.put(f"/api/admin/escritorios/{meu}", json={"nome": "Meu", "plano": "xyz"}).status_code == 422
    r = cliente.put(f"/api/admin/escritorios/{meu}", json={"nome": "Meu", "plano": "contador_plus"})
    assert r.status_code == 200, r.text
    assert r.json()["plano"] == "contador_plus" and r.json()["mensalidade"] == 79.9
    # conta de contador com 2 CNPJs vira conta de empresa no Empresa Plus, não no Individual
    assert _contabilidade(cliente).status_code == 200 and _empresa(cliente).status_code == 201
    r = cliente.put(f"/api/admin/escritorios/{meu}", json={"nome": "Meu", "tipo": "empresa", "plano": "empresa_individual"})
    assert r.status_code == 409
    r = cliente.put(f"/api/admin/escritorios/{meu}", json={"nome": "Meu", "tipo": "empresa", "plano": "empresa_plus"})
    assert r.status_code == 200 and r.json()["tipo"] == "empresa" and r.json()["cnpjs_ativos"] == 2
    hist = cliente.get(f"/api/admin/escritorios/{meu}/historico").json()
    assert any("Plano:" in h["descricao"] for h in hist)
