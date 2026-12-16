"""Termos de Uso e contrato: rascunho, publicação, aceite obrigatório, cadastro e controle na administração."""
from fastapi.testclient import TestClient

from app.core import termos

from tests.conftest import SENHA_TESTE, entrar_admin

TEXTO = {"titulo": "Termos de Uso e Contrato", "resumo": "Primeira versão.",
         "termos": "Estes termos valem para todo uso do sistema Contask NF.",
         "contrato": "Contrato de licença de uso do sistema Contask NF, por assinatura."}


def _publicar(c, texto=TEXTO) -> dict:
    v = c.post("/api/admin/termos", json=texto)
    assert v.status_code == 201, v.text
    r = c.post(f"/api/admin/termos/{v.json()['id']}/publicar")
    assert r.status_code == 200, r.text
    from app.core import termos
    termos.limpar_cache()
    return r.json()


def test_sem_versao_publicada_nada_muda(cliente):
    assert cliente.get("/api/termos/vigente").json() is None
    assert cliente.get("/api/auth/eu").json()["termos_pendentes"] is False
    assert cliente.get("/api/empresas").status_code == 200


def test_rascunho_com_campos_por_preencher_nao_publica(cliente):
    entrar_admin(cliente)
    modelo = cliente.get("/api/admin/termos").json()["modelo"]
    # o modelo do repositório identifica a empresa e já vem sem campos por preencher
    assert "VERTICE FOUR LTDA" in modelo["termos"] and "57.606.932/0001-08" in modelo["contrato"]
    assert "Cláusula 10: Inteligência artificial" in modelo["contrato"]
    assert termos.campos_pendentes(modelo["termos"], modelo["contrato"]) == []
    v = cliente.post("/api/admin/termos", json=dict(modelo, contrato=modelo["contrato"] + "\n[RAZÃO SOCIAL]\n")).json()
    assert "[RAZÃO SOCIAL]" in v["campos_pendentes"]
    r = cliente.post(f"/api/admin/termos/{v['id']}/publicar")
    assert r.status_code == 422 and "[RAZÃO SOCIAL]" in r.json()["detail"]
    # só um rascunho por vez; rascunho pode ser editado e apagado
    assert cliente.post("/api/admin/termos", json=TEXTO).status_code == 409
    assert cliente.put(f"/api/admin/termos/{v['id']}", json=TEXTO).status_code == 200
    assert cliente.delete(f"/api/admin/termos/{v['id']}").status_code == 204


def test_versao_publicada_bloqueia_ate_aceitar(cliente):
    entrar_admin(cliente)
    v = _publicar(cliente)
    assert v["vigente"] and v["hash"] and v["numero"] == 1
    # versão publicada não muda
    assert cliente.put(f"/api/admin/termos/{v['id']}", json=TEXTO).status_code == 409

    eu = cliente.get("/api/auth/eu").json()
    assert eu["termos_pendentes"] is True
    r = cliente.get("/api/empresas")
    assert r.status_code == 428 and r.json()["codigo"] == "termos_pendentes"
    assert cliente.get("/api/termos/vigente").json()["numero"] == 1
    # aceite de outra versão (texto desatualizado na tela) é recusado
    assert cliente.post("/api/termos/aceitar", json={"versao": 2}).status_code == 409
    r = cliente.post("/api/termos/aceitar", json={"versao": 1}, headers={"user-agent": "teste"})
    assert r.status_code == 200
    assert cliente.get("/api/auth/eu").json()["termos_pendentes"] is False
    assert cliente.get("/api/empresas").status_code == 200

    # administração: aceite registrado com quem, quando e de onde
    aceites = cliente.get(f"/api/admin/termos/{v['id']}/aceites").json()
    assert len(aceites) == 1 and aceites[0]["email"] == "teste@contask.local" and aceites[0]["origem"] == "sistema"
    esc = cliente.get("/api/admin/escritorios").json()
    [u] = [u for e in esc for u in e["usuarios"] if u["email"] == "teste@contask.local"]
    assert u["termos"]["versao"] == 1 and u["termos"]["aceite"]["aceito_em"]
    lista = cliente.get("/api/admin/termos").json()["versoes"]
    assert lista[0]["aceites"] == 1

    # versão nova: pede o aceite de novo
    _publicar(cliente, TEXTO | {"termos": TEXTO["termos"] + " Versão 2."})
    assert cliente.get("/api/empresas").status_code == 428


def test_cadastro_exige_e_registra_o_aceite(app_teste):
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/auth/cadastrar", json={"nome": "Admin", "email": "adm@contask.local",
                                                   "senha": SENHA_TESTE}).status_code == 201
        entrar_admin(c, "adm@contask.local")
        _publicar(c)
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as novo:
        dados = {"nome": "Escritório Novo", "email": "novo@contask.local", "senha": SENHA_TESTE}
        r = novo.post("/api/auth/cadastrar", json=dados)
        assert r.status_code == 400 and "aceite" in r.json()["detail"]
        r = novo.post("/api/auth/cadastrar", json=dados | {"aceite_termos": 1})
        assert r.status_code == 201, r.text
        assert r.json()["termos_pendentes"] is False
        assert novo.get("/api/empresas").status_code == 200


def test_rotas_de_termos_da_administracao_exigem_admin(cliente):
    assert cliente.get("/api/admin/termos").status_code == 401
    assert cliente.post("/api/termos/aceitar", json={"versao": 1}).status_code == 404
