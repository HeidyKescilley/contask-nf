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

    def post(url, json=None, timeout=None, headers=None):
        pedidos.append((url, json, headers))
        return httpx.Response(201, json={"key": {"id": "x"}})

    c = config()
    monkeypatch.setattr(c, "evolution_url", "http://evolution:8080")
    monkeypatch.setattr(c, "evolution_instancia", "contask")
    from pydantic import SecretStr
    monkeypatch.setattr(c, "evolution_chave", SecretStr("chave-teste"))
    monkeypatch.setattr(whatsapp.httpx, "post", post)
    assert whatsapp.configurado()
    _rodar(rid, date(2026, 12, 5))
    url, corpo, cab = pedidos[0]
    assert url == "http://evolution:8080/message/sendMedia/contask" and cab == {"apikey": "chave-teste"}
    assert corpo["number"] == "5561999990000" and corpo["mediatype"] == "document" and corpo["fileName"].endswith(".pdf")
    assert "Nota recorrente emitida" in corpo["caption"]
