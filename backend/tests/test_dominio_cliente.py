"""Cliente HTTP da Onvio, sem rede."""
import httpx
import pytest

from app.dominio.cliente import (
    AUDIENCE, AUTH_URL, DominioErro, ativar, consultar_ativacao, consultar_lote, corpo_de, enviar_xml, pedir_token,
)


SEGREDO = "segredo-super-secreto"
CHAVE_CONTADOR = "chave-que-o-contador-colou"
INTEGRATION = "integration-key-do-envio"


def _cliente(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_token_vai_no_formulario_e_sem_cookie():
    visto = {}

    def handler(request: httpx.Request) -> httpx.Response:
        visto["url"] = str(request.url)
        visto["cookie"] = request.headers.get("cookie")
        visto["corpo"] = corpo_de(request)
        return httpx.Response(200, json={"access_token": "tok-dia", "expires_in": 86400})

    token, expira = pedir_token("erp", SEGREDO, _cliente(handler))
    assert token == "tok-dia" and expira == 86400
    assert visto["url"] == AUTH_URL
    assert visto["cookie"] is None
    assert visto["corpo"] == {
        "grant_type": "client_credentials",
        "client_id": "erp",
        "client_secret": SEGREDO,
        "audience": AUDIENCE,
    }


def test_erro_de_token_nao_devolve_o_segredo():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error_description": f"recusado {SEGREDO}"})

    with pytest.raises(DominioErro) as erro:
        pedir_token("erp", SEGREDO, _cliente(handler))
    assert SEGREDO not in str(erro.value)


def test_conferencia_e_ativacao_usam_a_chave_do_contador():
    chaves = []

    def handler(request: httpx.Request) -> httpx.Response:
        chaves.append((request.url.path, request.headers.get("x-integration-key")))
        if request.url.path.endswith("/activation/info"):
            return httpx.Response(200, json={
                "accountantOfficeName": "Contabilidade Silva",
                "clientName": "Padaria",
                "clientCnpj": "11444777000162",
            })
        return httpx.Response(200, json={"integrationKey": INTEGRATION})

    c = _cliente(handler)
    nomes = consultar_ativacao("tok", CHAVE_CONTADOR, c)
    assert nomes == ("Contabilidade Silva", "Padaria", "11444777000162")
    assert ativar("tok", CHAVE_CONTADOR, c) == INTEGRATION
    assert chaves == [
        ("/dominio/integration/v1/activation/info", CHAVE_CONTADOR),
        ("/dominio/integration/v1/activation/enable", CHAVE_CONTADOR),
    ]


def test_lote_usa_a_integration_key_e_boxe_desligado():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-integration-key") == INTEGRATION
        assert CHAVE_CONTADOR.encode() not in request.content
        assert b'"boxeFile":false' in request.content
        assert b"<NFSe" in request.content
        return httpx.Response(202, json={
            "id": "LOTE1",
            "status": {"message": "Aguardando processamento. Por favor aguarde o arquivo ser processado."},
        })

    lote, mensagem = enviar_xml("tok", INTEGRATION, b"<NFSe/>", False, "nota.xml", _cliente(handler))
    assert lote == "LOTE1"
    assert "Aguardando processamento" in mensagem


def test_consulta_so_armazena_com_a_mensagem_de_sucesso():
    mensagens = iter([
        "Aguardando processamento. Por favor aguarde o arquivo ser processado.",
        "Arquivo armazenado na API",
        "XML recusado pelo leiaute.",
    ])

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": {"message": next(mensagens)}})

    c = _cliente(handler)
    assert consultar_lote("tok", INTEGRATION, "LOTE1", c)[0] is False
    assert consultar_lote("tok", INTEGRATION, "LOTE1", c) == (True, "Arquivo armazenado na API")
    ok, mensagem = consultar_lote("tok", INTEGRATION, "LOTE1", c)
    assert ok is False and mensagem == "XML recusado pelo leiaute."
