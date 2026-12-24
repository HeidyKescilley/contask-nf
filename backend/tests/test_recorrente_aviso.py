"""Assunto do e-mail (manual e recorrente, com variáveis) e aviso de nota recorrente emitida (e-mail e WhatsApp)."""
from datetime import date

import httpx

from tests.test_emissor_diferenciais import _recorrente
from tests.test_emissor_motor import _pronta, sefin  # noqa: F401 (fixture)
from tests.test_envio_email import _emitida, caixa  # noqa: F401 (fixture)


def _rodar(rid, dia=date(2026, 11, 5)):
    from app.core.db import nova_sessao
    from app.emissor import recorrencia
    from app.models import NotaRecorrente
    with nova_sessao() as db:
        db.get(NotaRecorrente, rid).proxima_em = dia
        db.commit()
        return recorrencia.executar_pendentes(db, dia)


def test_assunto_proprio_no_envio_manual(cliente, sefin, caixa):
    _, _, n = _emitida(cliente)
    url = f"/api/emissor/notas/{n['id']}/email"
    assert cliente.post(url, json={"para": "a@x.com", "assunto": "  Sua nota   de novembro "}).status_code == 200
    assert caixa.enviados[0]["assunto"] == "Sua nota de novembro"
    assert cliente.post(url, json={"para": "a@x.com", "assunto": ""}).status_code == 200
    assert caixa.enviados[1]["assunto"].startswith("NFS-e nº")  # vazio: o padrão de sempre


def test_recorrente_assunto_e_mensagem_com_variaveis(cliente, sefin, caixa):
    e, s = _pronta(cliente)
    corpo = _recorrente(e, s, email_enviar=True, email_para="fin@tomador.com.br",
                        email_assunto="Honorários {mes_anterior}", email_mensagem="Vence em {ultimo_dia_mes_atual}.")
    r = cliente.post("/api/emissor/recorrentes", json={**corpo, "email_assunto": "Nota {mes_errado}"})
    assert r.status_code == 422 and "{mes_errado}" in r.json()["detail"]
    r = cliente.post("/api/emissor/recorrentes", json=corpo)
    assert r.status_code == 201 and r.json()["email_assunto"] == "Honorários {mes_anterior}", r.text
    assert len(_rodar(r.json()["id"])) == 1
    m = caixa.enviados[0]
    assert m["assunto"] == "Honorários 10/2026" and "Vence em 30/11/2026." in m["texto"]


def test_aviso_por_email_com_a_nota_anexa(cliente, sefin, caixa):
    e, s = _pronta(cliente)
    corpo = _recorrente(e, s, aviso={"ativo": True, "email": "eu@escritorio.com.br", "anexo": True})
    r = cliente.post("/api/emissor/recorrentes", json={**corpo, "aviso": {"ativo": True}})
    assert r.status_code == 422 and "e-mail ou um WhatsApp" in r.json()["detail"]
    r = cliente.post("/api/emissor/recorrentes", json=corpo)
    assert r.status_code == 201 and r.json()["aviso"]["email"] == "eu@escritorio.com.br", r.text
    assert len(_rodar(r.json()["id"])) == 1
    assert len(caixa.enviados) == 1  # só o aviso: o e-mail ao tomador está desligado
    m = caixa.enviados[0]
    assert m["para"] == ["eu@escritorio.com.br"] and m["assunto"].startswith("Nota recorrente emitida")
    assert m["anexos"][0][1][:4] == b"%PDF"


def test_aviso_pelo_whatsapp_pela_evolution_api(cliente, sefin, caixa, monkeypatch):
    from app.core import whatsapp
    from app.core.config import config
    from app.core.db import nova_sessao
    from app.models import NotaRecorrente
    e, s = _pronta(cliente)
    assert cliente.get("/api/emissor/avisos/canais").json() == {"email": True, "whatsapp": False}
    r = cliente.post("/api/emissor/recorrentes", json=_recorrente(e, s, aviso={"ativo": True, "whatsapp": "123"}))
    assert r.status_code == 422 and "WhatsApp inválido" in r.json()["detail"]
    r = cliente.post("/api/emissor/recorrentes", json=_recorrente(e, s, aviso={"ativo": True, "whatsapp": "(61) 99999-0000"}))
    assert r.status_code == 201 and r.json()["aviso"]["whatsapp"] == "5561999990000"
    rid = r.json()["id"]
    # Sem a Evolution API configurada: a nota sai e o erro do aviso fica na recorrência
    _rodar(rid)
    with nova_sessao() as db:
        assert "WhatsApp" in db.get(NotaRecorrente, rid).ultimo_erro
    # Com a Evolution API: vai o PDF como documento
    pedidos = []

    def pedir(metodo, url, json=None, params=None, timeout=None, headers=None):
        pedidos.append((url, json, headers))
        return httpx.Response(201, json={"key": {"id": "x"}})

    c = config()
    monkeypatch.setattr(c, "evolution_url", "http://evolution:8080")
    monkeypatch.setattr(c, "evolution_instancia", "")  # vazia: usa a instância padrão "contask"
    from pydantic import SecretStr
    monkeypatch.setattr(c, "evolution_chave", SecretStr("chave-teste"))
    monkeypatch.setattr(whatsapp.httpx, "request", pedir)
    assert whatsapp.configurado()
    _rodar(rid, date(2026, 12, 5))
    url, corpo, cab = pedidos[0]
    assert url == "http://evolution:8080/message/sendMedia/contask" and cab == {"apikey": "chave-teste"}
    assert corpo["number"] == "5561999990000" and corpo["mediatype"] == "document" and corpo["fileName"].endswith(".pdf")
    assert "Nota recorrente emitida" in corpo["caption"]


def test_admin_conecta_whatsapp(cliente, monkeypatch):
    """Administração > WhatsApp: situação, QR Code, teste e desconexão; o canal só aparece ligado conectado."""
    from pydantic import SecretStr

    from app.core import whatsapp
    from app.core.config import config
    from tests.conftest import entrar_admin

    _pronta(cliente)
    assert cliente.get("/api/admin/whatsapp").status_code in (401, 403)  # sessão do sistema não abre a administração
    estado = {"v": "sem_instancia"}
    feitos = []

    def pedir(metodo, url, json=None, params=None, timeout=None, headers=None):
        caminho = url.split(":8080/")[1]
        feitos.append((metodo, caminho))
        if caminho.startswith("instance/connectionState"):
            if estado["v"] == "sem_instancia":
                return httpx.Response(404, json={})
            return httpx.Response(200, json={"instance": {"state": estado["v"]}})
        if caminho == "instance/create":
            estado["v"] = "connecting"
            return httpx.Response(201, json={})
        if caminho.startswith("instance/connect/"):
            return httpx.Response(200, json={"base64": "data:image/png;base64,AAA", "pairingCode": None})
        if caminho == "instance/fetchInstances":
            return httpx.Response(200, json=[{"ownerJid": "5561988887777@s.whatsapp.net", "profileName": "Contask"}])
        if caminho.startswith("instance/logout"):
            estado["v"] = "close"
            return httpx.Response(200, json={})
        return httpx.Response(201, json={})

    c = config()
    monkeypatch.setattr(c, "evolution_url", "http://evolution:8080")
    monkeypatch.setattr(c, "evolution_chave", SecretStr("chave-teste"))
    monkeypatch.setattr(whatsapp.httpx, "request", pedir)
    whatsapp._cache.update(em=0.0, estado=None)

    entrar_admin(cliente)
    adm = cliente
    r = adm.get("/api/admin/whatsapp").json()
    assert r["estado"] == "sem_instancia" and r["instancia"] == "contask"
    r = adm.post("/api/admin/whatsapp/conectar", json={}).json()
    assert r["qr"].startswith("data:image/png") and ("POST", "instance/create") in feitos
    estado["v"] = "open"
    whatsapp._cache.update(em=0.0, estado=None)
    r = adm.get("/api/admin/whatsapp").json()
    assert r["estado"] == "open" and r["numero"] == "5561988887777"
    assert adm.post("/api/admin/whatsapp/teste", json={"numero": "(61) 98888-7777"}).status_code == 200
    assert adm.post("/api/admin/whatsapp/desconectar").json()["estado"] == "close"


def _zap_falso(monkeypatch):
    from app.core import whatsapp
    enviados = []

    def midia(para, conteudo, nome, mimetype, legenda=""):
        enviados.append({"para": whatsapp.numero(para), "nome": nome, "pdf": conteudo[:4], "legenda": legenda})
        return "WA1"

    monkeypatch.setattr(whatsapp, "ligado", lambda: True)
    monkeypatch.setattr(whatsapp, "configurado", lambda: True)
    monkeypatch.setattr(whatsapp, "enviar_midia", midia)
    monkeypatch.setattr(whatsapp, "enviar_documento", lambda para, conteudo, nome, legenda="": midia(para, conteudo, nome, "application/pdf", legenda))
    return enviados


def test_envio_manual_da_nota_pelo_whatsapp(cliente, sefin, caixa, monkeypatch):
    from app.core import whatsapp
    _, _, n = _emitida(cliente)
    url = f"/api/emissor/notas/{n['id']}/whatsapp"
    monkeypatch.setattr(whatsapp, "ligado", lambda: False)
    r = cliente.post(url, json={"para": "(61) 99999-0000"})
    assert r.status_code == 503 and "WhatsApp" in r.json()["detail"]  # sem número conectado nada sai
    enviados = _zap_falso(monkeypatch)
    assert cliente.post(url, json={"para": "123"}).status_code == 422
    r = cliente.post(url, json={"para": "(61) 99999-0000", "mensagem": "Segue a nota de novembro."})
    assert r.status_code == 200, r.text
    assert enviados[0]["para"] == "5561999990000" and enviados[0]["pdf"] == b"%PDF"
    assert "Segue a nota de novembro." in enviados[0]["legenda"]
    info = cliente.get(f"/api/emissor/notas/{n['id']}/email").json()
    assert info["whatsapp"] is True and any(x["para"] == "WhatsApp +5561999990000" for x in info["envios"]), info


def test_recorrente_envia_a_nota_ao_tomador_pelo_whatsapp(cliente, sefin, caixa, monkeypatch):
    from app.core.db import nova_sessao
    from app.models import NotaEnvio
    e, s = _pronta(cliente)
    corpo = _recorrente(e, s, whatsapp_enviar=True)
    corpo["dados"]["tomador"].pop("telefone", None)
    r = cliente.post("/api/emissor/recorrentes", json=corpo)
    assert r.status_code == 422 and "telefone do tomador" in r.json()["detail"]
    r = cliente.post("/api/emissor/recorrentes", json={**corpo, "whatsapp_para": "(61) 98888-1111"})
    assert r.status_code == 201 and r.json()["whatsapp_enviar"] and r.json()["whatsapp_para"] == "5561988881111", r.text
    enviados = _zap_falso(monkeypatch)
    assert len(_rodar(r.json()["id"])) == 1
    assert len(enviados) == 1 and enviados[0]["para"] == "5561988881111" and enviados[0]["pdf"] == b"%PDF"
    assert caixa.enviados == []  # o e-mail ao tomador está desligado
    with nova_sessao() as db:
        env = db.query(NotaEnvio).filter(NotaEnvio.para.like("WhatsApp%")).one()
        assert env.automatico and env.recorrente_id == r.json()["id"]
