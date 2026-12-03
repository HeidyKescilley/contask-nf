"""Fila: um token, duas empresas, e a nota antiga fica de fora."""
from datetime import date, datetime, timezone

import httpx
from fastapi.testclient import TestClient

from app.core import config as cfgmod
from app.core import cripto
from app.core.config import config
from app.core.db import nova_sessao
from app.dominio import token as token_mod
from app.dominio.entrada import considerar_notas
from app.jobs.dominio import passagem
from app.models import DominioEmpresa, DominioEnvio, Empresa, Escritorio, Nota

SEGREDO = "segredo-super-secreto"


def _preparar(monkeypatch, handler):
    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_ID", "erp")
    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_SECRET", SEGREDO)
    monkeypatch.setenv("CONTASK_DOMINIO_TOKEN_URL", "")
    cfgmod.config.cache_clear()
    token_mod.limpar()
    token_mod.definir_cliente_para_testes(httpx.Client(transport=httpx.MockTransport(handler)))


def _empresa(db, nome: str, cnpj: str) -> Empresa:
    esc = Escritorio(nome=nome)
    db.add(esc)
    db.flush()
    empresa = Empresa(escritorio_id=esc.id, cnpj=cnpj, razao_social=nome)
    db.add(empresa)
    db.flush()
    return empresa


def _ligar(db, empresa: Empresa, integration: str) -> None:
    db.add(DominioEmpresa(
        empresa_id=empresa.id,
        chave_contador_cifrada=cripto.cifrar_texto("contador-" + integration),
        integration_key_cifrada=cripto.cifrar_texto(integration),
        ativada_em=datetime.now(timezone.utc),
        cnpj_confirmado=empresa.cnpj,
    ))


def _nota(db, empresa: Empresa, chave: str, competencia: date, status: str = "autorizada") -> Nota:
    xml = f"<NFSe>{chave}</NFSe>".encode()
    caminho = config().dados_dir / "empresas" / empresa.cnpj / "xml" / f"{chave}.xml"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(xml)
    nota = Nota(
        empresa_id=empresa.id, chave=chave, papel="prestada", status=status,
        competencia=competencia, xml_path=caminho.relative_to(config().dados_dir).as_posix(),
    )
    db.add(nota)
    db.flush()
    return nota


def _banco(app):
    with TestClient(app):
        pass


def test_nota_anterior_a_ativacao_nao_entra(app_teste):
    _banco(app_teste)
    with nova_sessao() as db:
        empresa = _empresa(db, "Silva", "11111111000191")
        _ligar(db, empresa, "ik-silva")
        _nota(db, empresa, "A" * 44, date(2020, 1, 1))
        db.commit()
        assert considerar_notas(db, empresa.id) == 0
        assert db.scalar(httpx_select(empresa.id)) is None


def httpx_select(empresa_id: int):
    from sqlalchemy import select
    return select(DominioEnvio.id).where(DominioEnvio.empresa_id == empresa_id)


def test_dois_escritorios_um_token_e_cada_um_com_sua_chave(app_teste, monkeypatch):
    vistos = {"oauth": 0, "lotes": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "auth.thomsonreuters.com":
            vistos["oauth"] += 1
            return httpx.Response(200, json={"access_token": "tok-dia", "expires_in": 86400})
        vistos["lotes"].append(request.headers.get("x-integration-key"))
        assert b'"boxeFile":false' in request.content
        return httpx.Response(202, json={
            "id": "L" + str(len(vistos["lotes"])),
            "status": {"message": "Aguardando processamento. Por favor aguarde o arquivo ser processado."},
        })

    _preparar(monkeypatch, handler)
    _banco(app_teste)
    with nova_sessao() as db:
        a = _empresa(db, "Silva", "11111111000191")
        b = _empresa(db, "Norte", "22222222000191")
        _ligar(db, a, "ik-silva")
        _ligar(db, b, "ik-norte")
        _nota(db, a, "A" * 44, date(2099, 1, 1))
        _nota(db, b, "B" * 44, date(2099, 1, 1))
        db.commit()
        assert considerar_notas(db, a.id) == 1
        assert considerar_notas(db, b.id) == 1
        db.commit()
        assert passagem(db) is True
        db.commit()
        assert passagem(db) is True
        db.commit()
    assert vistos["oauth"] == 1
    assert sorted(vistos["lotes"]) == ["ik-norte", "ik-silva"]


def test_aguardando_nao_armazena_e_o_sucesso_grava_o_status(app_teste, monkeypatch):
    consultas = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "auth.thomsonreuters.com":
            return httpx.Response(200, json={"access_token": "tok-dia", "expires_in": 86400})
        if request.method == "POST":
            return httpx.Response(202, json={
                "id": "LOTE9",
                "status": {"message": "Aguardando processamento. Por favor aguarde o arquivo ser processado."},
            })
        consultas["n"] += 1
        mensagem = "Aguardando processamento. Por favor aguarde o arquivo ser processado." if consultas["n"] == 1 else "Arquivo armazenado na API"
        return httpx.Response(200, json={"status": {"message": mensagem}})

    _preparar(monkeypatch, handler)
    _banco(app_teste)
    with nova_sessao() as db:
        empresa = _empresa(db, "Silva", "11111111000191")
        _ligar(db, empresa, "ik-silva")
        nota = _nota(db, empresa, "C" * 44, date(2099, 1, 1))
        db.commit()
        considerar_notas(db, empresa.id)
        db.commit()
        passagem(db)
        db.commit()
        from sqlalchemy import select
        envio = db.scalar(select(DominioEnvio).where(DominioEnvio.nota_id == nota.id))
        assert envio.status == "enviado"
        passagem(db)
        db.commit()
        db.refresh(envio)
        assert envio.status == "enviado"
        passagem(db)
        db.commit()
        db.refresh(envio)
        assert envio.status == "armazenado"
        assert envio.status_nota == "autorizada"
        nota.status = "cancelada"
        db.commit()
        assert considerar_notas(db, empresa.id) == 1
        db.commit()
        assert envio.status == "pendente"
        antes = consultas["n"]
        passagem(db)
        db.commit()
        db.refresh(envio)
        assert envio.status == "enviado"
        passagem(db)
        db.commit()
        db.refresh(envio)
        assert envio.status == "armazenado" and envio.status_nota == "cancelada"
        lotes_antes = antes
        assert passagem(db) is False
        assert consultas["n"] == lotes_antes + 1


def test_token_indisponivel_deixa_a_nota_pendente(app_teste, monkeypatch):
    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_ID", "")
    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_SECRET", "")
    monkeypatch.setenv("CONTASK_DOMINIO_TOKEN_URL", "")
    cfgmod.config.cache_clear()
    token_mod.limpar()
    lotes = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "batches" in request.url.path:
            lotes["n"] += 1
        return httpx.Response(500, json={"message": "nao"})

    token_mod.definir_cliente_para_testes(httpx.Client(transport=httpx.MockTransport(handler)))
    _banco(app_teste)
    with nova_sessao() as db:
        empresa = _empresa(db, "Silva", "11111111000191")
        _ligar(db, empresa, "ik-silva")
        _nota(db, empresa, "D" * 44, date(2099, 1, 1))
        db.commit()
        considerar_notas(db, empresa.id)
        db.commit()
        assert passagem(db) is False
        db.commit()
        envio = db.scalar(httpx_select_envio(empresa.id))
        assert envio.status == "pendente"
    assert lotes["n"] == 0


def httpx_select_envio(empresa_id: int):
    from sqlalchemy import select
    return select(DominioEnvio).where(DominioEnvio.empresa_id == empresa_id)


def test_consumidor_nao_pede_token_a_thomson(app_teste, monkeypatch):
    vistos = {"oauth": 0, "interno": 0, "lotes": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "auth.thomsonreuters.com":
            vistos["oauth"] += 1
            return httpx.Response(500, json={"message": "nao devia"})
        if request.url.path == "/api/dominio/token":
            vistos["interno"] += 1
            assert request.headers.get("authorization") == "Bearer chave-interna-contask"
            return httpx.Response(200, json={"access_token": "tok-compartilhado", "expires_in": 86400})
        vistos["lotes"] += 1
        return httpx.Response(202, json={"id": "L1", "status": {"message": "Aguardando processamento."}})

    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_ID", "")
    monkeypatch.setenv("CONTASK_DOMINIO_CLIENT_SECRET", "")
    monkeypatch.setenv("CONTASK_DOMINIO_TOKEN_CHAVE", "chave-interna-contask")
    monkeypatch.setenv("CONTASK_DOMINIO_TOKEN_URL", "http://token.interno/api/dominio/token")
    cfgmod.config.cache_clear()
    token_mod.limpar()
    token_mod.definir_cliente_para_testes(httpx.Client(transport=httpx.MockTransport(handler)))
    _banco(app_teste)
    with nova_sessao() as db:
        a = _empresa(db, "Silva", "11111111000191")
        b = _empresa(db, "Norte", "22222222000191")
        _ligar(db, a, "ik-silva")
        _ligar(db, b, "ik-norte")
        _nota(db, a, "E" * 44, date(2099, 1, 1))
        _nota(db, b, "F" * 44, date(2099, 1, 1))
        considerar_notas(db, a.id)
        considerar_notas(db, b.id)
        db.commit()
        assert passagem(db) is True
        assert passagem(db) is True
        db.commit()
    assert vistos == {"oauth": 0, "interno": 1, "lotes": 2}


def test_apagar_empresa_remove_ligacao_e_envio(app_teste):
    _banco(app_teste)
    with nova_sessao() as db:
        empresa = _empresa(db, "Silva", "11111111000191")
        _ligar(db, empresa, "ik-silva")
        nota = _nota(db, empresa, "G" * 44, date(2099, 1, 1))
        db.flush()
        considerar_notas(db, empresa.id)
        eid, nid = empresa.id, nota.id
        db.commit()
        db.delete(db.get(Empresa, eid))
        db.commit()
    with nova_sessao() as db:
        assert db.get(DominioEmpresa, eid) is None
        assert db.get(Nota, nid) is None
        assert db.scalar(httpx_select(eid)) is None
