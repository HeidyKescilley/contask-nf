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
    for nome in ("CONTASK_DOMINIO_CLIENT_ID", "CONTASK_DOMINIO_CLIENT_SECRET",
                 "CONTASK_DOMINIO_TOKEN_CHAVE", "CONTASK_DOMINIO_TOKEN_URL"):
        monkeypatch.setenv(nome, "")
    from app.core import config as cfgmod, cripto, db
    cfgmod.config.cache_clear()
    db.reiniciar_para_testes()
    cripto.definir_chave_para_testes(Fernet.generate_key())
    from app.main import criar_app
    from app.dominio import token as token_dominio
    token_dominio.limpar()
    token_dominio.definir_cliente_para_testes(None)
    yield criar_app()
    db.reiniciar_para_testes()
    cripto.definir_chave_para_testes(None)
    token_dominio.limpar()
    token_dominio.definir_cliente_para_testes(None)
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
