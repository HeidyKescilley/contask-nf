"""Um token do produto para todos os escritórios, e as rotas da empresa."""
import httpx
from fastapi.testclient import TestClient

from app.core import config as cfgmod
from app.core import cripto
from app.core.config import config
from app.core.db import nova_sessao
from app.dominio import token as token_mod
from app.models import DominioEmpresa, DominioEnvio, Nota
from tests.certs import criar_pfx, dv_cnpj

SENHA = "Senha-Forte-123"
SEGREDO = "segredo-super-secreto"
CHAVE_INTERNA = "chave-interna-contask"
CONTAB = dv_cnpj("112223330001")
EMP = dv_cnpj("114447770001")
CHAVE = "chave-do-contador"


def _ligar_emissor(monkeypatch):
    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_ID", "erp")
    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_SECRET", SEGREDO)
    monkeypatch.setenv("CONTASK_DOMINIO_TOKEN_CHAVE", CHAVE_INTERNA)
    cfgmod.config.cache_clear()
    token_mod.limpar()


def _mock_onvio(cnpj: str):
    pedidos = {"oauth": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "auth.thomsonreuters.com":
            pedidos["oauth"] += 1
            assert request.headers.get("cookie") is None
            return httpx.Response(200, json={"access_token": "tok-dia", "expires_in": 86400})
        if request.url.path.endswith("/activation/info"):
            assert request.headers.get("x-integration-key") == CHAVE
            return httpx.Response(200, json={
                "accountantOfficeName": "Contabilidade Silva",
                "clientName": "Padaria",
                "clientCnpj": cnpj,
            })
        if request.url.path.endswith("/activation/enable"):
            assert request.headers.get("x-integration-key") == CHAVE
            return httpx.Response(200, json={"integrationKey": "ik-da-empresa"})
        return httpx.Response(404, json={"message": "nao"})

    token_mod.definir_cliente_para_testes(httpx.Client(transport=httpx.MockTransport(handler)))
    return pedidos


def _empresa(c: TestClient) -> int:
    r = c.post("/api/contabilidade", data={"cnpj": CONTAB, "razao_social": "Contab", "senha": "S3nh@-Teste!"},
               files={"arquivo": ("c.pfx", criar_pfx("Contab", cnpj=CONTAB), "application/x-pkcs12")})
    assert r.status_code == 200, r.text
    r = c.post("/api/empresas", data={"cnpj": EMP, "razao_social": "Padaria", "modo_certificado": "contabilidade"})
    assert r.status_code == 201, r.text
    return r.json()["empresa"]["id"]


def test_header_interno_errado_nao_pede_token(app_teste, monkeypatch):
    _ligar_emissor(monkeypatch)
    pedidos = {"oauth": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        pedidos["oauth"] += 1
        return httpx.Response(200, json={"access_token": "tok-dia", "expires_in": 86400})

    token_mod.definir_cliente_para_testes(httpx.Client(transport=httpx.MockTransport(handler)))
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        ruim = c.get("/api/dominio/token", headers={"Authorization": "Bearer errada"})
        assert ruim.status_code == 401
        assert pedidos["oauth"] == 0
        ok = c.get("/api/dominio/token", headers={"Authorization": f"Bearer {CHAVE_INTERNA}"})
        assert ok.status_code == 200, ok.text
        assert ok.json()["access_token"] == "tok-dia"
        assert SEGREDO not in ok.text
        de_novo = c.get("/api/dominio/token", headers={"Authorization": f"Bearer {CHAVE_INTERNA}"})
        assert de_novo.status_code == 200
        assert pedidos["oauth"] == 1


def test_sem_segredo_a_rota_de_token_nao_existe(app_teste, monkeypatch):
    monkeypatch.setenv("CONTASK_DOMINIO_TOKEN_CHAVE", CHAVE_INTERNA)
    cfgmod.config.cache_clear()
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        r = c.get("/api/dominio/token", headers={"Authorization": f"Bearer {CHAVE_INTERNA}"})
        assert r.status_code == 404


def test_conferir_sem_configuracao_explica_e_nao_grava(cliente):
    emp = _empresa(cliente)
    r = cliente.post(f"/api/empresas/{emp}/dominio/conferir", json={"chave": CHAVE})
    assert r.status_code == 503
    assert "não está configurada" in r.json()["detail"]
    assert cliente.get(f"/api/empresas/{emp}/dominio").json()["ligada"] is False


def test_ativar_grava_cifrado_e_o_outro_escritorio_recebe_404(app_teste, monkeypatch):
    _ligar_emissor(monkeypatch)
    _mock_onvio(EMP)
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as a:
        a.post("/api/auth/cadastrar", json={"nome": "A", "email": "a@contask.local", "senha": SENHA})
        emp = _empresa(a)
        _mock_onvio("00000000000000")
        outro = a.post(f"/api/empresas/{emp}/dominio/conferir", json={"chave": CHAVE})
        assert outro.status_code == 422
        with nova_sessao() as db:
            assert db.get(DominioEmpresa, emp) is None
        _mock_onvio(EMP)
        painel = a.post(f"/api/empresas/{emp}/dominio/ativar", json={"chave": CHAVE, "boxe": False})
        assert painel.status_code == 200, painel.text
        corpo = painel.json()
        assert corpo["ligada"] is True
        assert corpo["nome_contabilidade"] == "Contabilidade Silva"
        assert corpo["cnpj_confirmado"] == EMP
        assert CHAVE not in painel.text and "ik-da-empresa" not in painel.text and SEGREDO not in painel.text
        bruto = (config().dados_dir / "contask.db").read_bytes()
        assert CHAVE.encode() not in bruto
        assert b"ik-da-empresa" not in bruto
        with nova_sessao() as db:
            lig = db.get(DominioEmpresa, emp)
            assert cripto.decifrar_texto(lig.integration_key_cifrada) == "ik-da-empresa"
            assert cripto.decifrar_texto(lig.chave_contador_cifrada) == CHAVE
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as b:
        b.post("/api/auth/cadastrar", json={"nome": "B", "email": "b@contask.local", "senha": SENHA})
        assert b.get(f"/api/empresas/{emp}/dominio").status_code == 404
        assert b.post(f"/api/empresas/{emp}/dominio/conferir", json={"chave": CHAVE}).status_code == 404
        assert b.post(f"/api/empresas/{emp}/dominio/ativar", json={"chave": CHAVE}).status_code == 404


def test_desligar_apaga_a_chave_e_deixa_o_historico(app_teste, monkeypatch):
    _ligar_emissor(monkeypatch)
    _mock_onvio(EMP)
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        c.post("/api/auth/cadastrar", json={"nome": "A", "email": "a@contask.local", "senha": SENHA})
        emp = _empresa(c)
        assert c.post(f"/api/empresas/{emp}/dominio/ativar", json={"chave": CHAVE}).status_code == 200
        with nova_sessao() as db:
            nota = Nota(empresa_id=emp, chave="1" * 50, papel="prestada", status="autorizada")
            db.add(nota)
            db.flush()
            db.add(DominioEnvio(empresa_id=emp, nota_id=nota.id, status="armazenado", mensagem="Arquivo armazenado na API"))
            db.commit()
        r = c.post(f"/api/empresas/{emp}/dominio/desligar")
        assert r.status_code == 200
        assert r.json()["ligada"] is False
        assert r.json()["contagens"]["armazenado"] == 1
        with nova_sessao() as db:
            lig = db.get(DominioEmpresa, emp)
            assert lig.ativada_em is None and lig.integration_key_cifrada is None
