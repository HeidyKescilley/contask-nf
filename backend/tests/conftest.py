import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient


@pytest.fixture()
def app_teste(tmp_path, monkeypatch):
    """App com pasta de dados temporária e chave-mestra de teste (não lê o .env real)."""
    monkeypatch.setenv("CONTASK_DADOS_DIR", str(tmp_path / "dados"))
    monkeypatch.setenv("CONTASK_FRONTEND_DIST", str(tmp_path / "dist"))
    monkeypatch.setenv("CONTASK_FILA_ATIVA", "false")
    monkeypatch.setenv("CONTASK_EMISSOR_PRODUCAO", "false")  # nunca herdar a produção do .env real
    monkeypatch.setenv("CONTASK_NFE_PRODUCAO", "false")
    monkeypatch.setenv("CONTASK_LEIAUTE_PRODUCAO", "nt004")
    from app.core import config as cfgmod, cripto, db, termos
    cfgmod.config.cache_clear()
    termos.limpar_cache()  # cada teste tem banco novo: a versão vigente dos termos não passa de um para outro
    db.reiniciar_para_testes()
    cripto.definir_chave_para_testes(Fernet.generate_key())
    from app.main import criar_app
    yield criar_app()
    db.reiniciar_para_testes()
    cripto.definir_chave_para_testes(None)
    cfgmod.config.cache_clear()


SENHA_TESTE = "Senha-Forte-123"


@pytest.fixture()
def cliente(app_teste):
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        r = c.post("/api/auth/cadastrar", json={
            "nome": "Escritório Teste", "email": "teste@contask.local", "senha": SENHA_TESTE,
        })
        assert r.status_code == 201, r.text
        yield c


@pytest.fixture(autouse=True)
def _limite_de_cadastro_zerado():
    """Todo teste se cadastra do mesmo IP: o limite de cadastros por hora começa zerado."""
    from app.api.auth import limitador_cadastro
    from app.api.acessos import limitador_visitas
    from app.api.leads import limitador_leads
    from app.api.calculadora import limite_contato, limite_ip
    limites = (limitador_cadastro, limitador_leads, limitador_visitas, limite_ip, limite_contato)
    for lim in limites:
        lim._erros.clear()
    yield
    for lim in limites:
        lim._erros.clear()


@pytest.fixture(autouse=True)
def _sem_rede_prefeitura_sp(monkeypatch):
    """Testes nunca chamam a Prefeitura de São Paulo de verdade (os do canal usam a Prefeitura simulada)."""
    from app.emissor.saopaulo import envio

    def _bloqueada(*_a, **_k):
        raise AssertionError("teste tentou chamar a Prefeitura de São Paulo de verdade")
    monkeypatch.setattr(envio, "fabrica", _bloqueada)
    monkeypatch.setattr(envio, "_xml_nacional", lambda *a: None)


@pytest.fixture(autouse=True)
def _sem_rede_deepseek(monkeypatch):
    """Testes nunca leem o saldo da DeepSeek de verdade."""
    from app import custos_ia

    def _bloqueada(*_a, **_k):
        raise AssertionError("teste tentou ler o saldo da DeepSeek de verdade")
    monkeypatch.setattr(custos_ia, "leitor_saldo", _bloqueada)


@pytest.fixture(autouse=True)
def _sem_rede_ibge(monkeypatch):
    """Testes nunca saem para a internet atrás de municípios."""
    from app.core import ibge
    from app.emissor import municipio
    ibge._cache.clear()
    ibge._falhas.clear()
    ibge._listas.clear()
    ibge._listas_falha.clear()
    monkeypatch.setattr(ibge, "_baixar_lista", lambda uf: None)  # usa a cópia local da tabela do IBGE
    municipio._consultados.clear()
    monkeypatch.setattr(ibge, "_baixar", lambda uf, cliente=None: {"DF": {"BRASILIA": "5300108"},
                                                                    "SP": {"SAO PAULO": "3550308"}}.get(uf))
    monkeypatch.setattr(municipio, "_consultar_cnpj", lambda e: None)


@pytest.fixture(autouse=True)
def _sem_rede_sefaz_nfe(monkeypatch):
    """Testes nunca chamam a SEFAZ de NF-e/NFC-e de verdade (os da emissão usam a SEFAZ simulada)."""
    from app.nfe import motor

    def _bloqueada(*_a, **_k):
        raise AssertionError("teste tentou chamar a SEFAZ de NF-e de verdade")
    monkeypatch.setattr(motor, "fabrica_cliente", _bloqueada)


def entrar_admin(c, email: str = "teste@contask.local", senha: str = SENHA_TESTE) -> None:
    """Concede o papel pelo servidor e entra na administração (login e cookie separados do sistema)."""
    from app.tools import usuarios
    usuarios.main(["admin", email])
    r = c.post("/api/admin/auth/entrar", json={"email": email, "senha": senha})
    assert r.status_code == 200, r.text
