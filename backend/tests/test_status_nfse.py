"""Bolinha do Sistema Nacional da NFS-e: regras de verde/amarelo/vermelho e rota pública."""
import pytest

from app.core import status_nfse as s


@pytest.fixture(autouse=True)
def limpo():
    s.zerar()
    yield
    s.zerar()


def _sonda(mapa):
    """mapa: id do serviço -> (ok, erro_servidor, ms); o que faltar responde ok."""
    return lambda serv: mapa.get(serv.id, (True, False, 100))


def test_comeca_verificando_e_fica_verde():
    assert s.situacao()["status"] == "cinza"
    r = s.verificar_todos(_sonda({}))
    assert r["status"] == "verde"
    assert {c["id"] for c in r["componentes"]} == {"adn", "sefin", "portal", "sefin_restrita"}
    assert r["desde"] and r["verificado_em"]


def test_uma_falha_amarelo_duas_seguidas_vermelho():
    s.verificar_todos(_sonda({}))
    r = s.verificar_todos(_sonda({"sefin": (False, False, 10000)}))
    assert r["status"] == "amarelo"
    r = s.verificar_todos(_sonda({"sefin": (False, False, 10000)}))
    assert r["status"] == "vermelho" and "fora do ar" in r["titulo"]
    sefin = next(c for c in r["componentes"] if c["id"] == "sefin")
    assert sefin["status"] == "vermelho"
    # voltou: amarelo enquanto a oscilação está nas últimas verificações, depois verde
    r = s.verificar_todos(_sonda({}))
    assert r["status"] == "amarelo"
    for _ in range(5):
        r = s.verificar_todos(_sonda({}))
    assert r["status"] == "verde"


def test_lento_e_erro_500_sao_amarelo():
    assert s.verificar_todos(_sonda({"adn": (True, False, 8000)}))["status"] == "amarelo"
    s.zerar()
    r = s.verificar_todos(_sonda({"adn": (False, True, 200)}))
    assert r["status"] == "amarelo"
    assert "erro do servidor" in next(c for c in r["componentes"] if c["id"] == "adn")["mensagem"]


def test_servico_secundario_so_leva_a_amarelo():
    for _ in range(3):
        r = s.verificar_todos(_sonda({"sefin_restrita": (False, False, 10000)}))
    assert r["status"] == "amarelo"
    assert "secundário" in r["mensagem"]


def test_chamadas_reais_falhando_deixam_instavel():
    s.verificar_todos(_sonda({}))
    for ok in (False, False, True, False):
        s.registrar_chamada("https://adn.nfse.gov.br/contribuintes/DFe/1", ok)
    s.registrar_chamada("https://outro.exemplo.com/x", False)  # host desconhecido é ignorado
    r = s.situacao()
    adn = next(c for c in r["componentes"] if c["id"] == "adn")
    assert adn["status"] == "amarelo" and "3 de 4" in adn["mensagem"]
    assert r["status"] == "amarelo"


def test_sonda_tls_host_inexistente_da_falha():
    ok, erro_servidor, _ = s._sondar_tls("host-que-nao-existe.invalid")
    assert ok is False and erro_servidor is False


def test_rota_publica_sem_login(app_teste):
    from fastapi.testclient import TestClient
    s.verificar_todos(_sonda({}))
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        r = c.get("/api/status-nfse")
        assert c.get("/api/uso").status_code == 401  # as outras continuam exigindo login
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "verde" and len(d["componentes"]) == 4
