"""Conta de demonstração: emissão pela Sefin simulada, sem buscas, sem e-mail, sem certidão e sem cobrança."""
from lxml import etree

from app.core.db import nova_sessao
from app.models import BuscaJob, Escritorio, Usuario
from app.emissor import motor
from sqlalchemy import select
from tests.test_emissor_motor import _emissao, _pronta
from tests.test_envio_email import caixa  # noqa: F401 (fixture)


def _demonstracao(ligada=True):
    with nova_sessao() as db:
        u = db.scalar(select(Usuario).where(Usuario.email == "teste@contask.local"))
        db.get(Escritorio, u.escritorio_id).demonstracao = ligada
        db.commit()


def _nada_sai(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("a conta de demonstração não pode chamar a Sefin de verdade")
    monkeypatch.setattr(motor, "fabrica_cliente", proibido)
    monkeypatch.setattr(motor, "fabrica_issnet", proibido)


def test_emissao_e_cancelamento_simulados(cliente, monkeypatch, caixa):  # noqa: F811
    e, s = _pronta(cliente)
    _demonstracao()
    _nada_sai(monkeypatch)
    assert cliente.get("/api/auth/eu").json()["escritorio"]["demonstracao"] is True
    corpo = _emissao(e, s, ret_irrf="15.00")
    corpo["tomador"]["email"] = "financeiro@tomador.local"
    r = cliente.post("/api/emissor/notas", json=corpo)
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["situacao"] == "autorizada" and len(n["chave"]) == 50 and n["numero_nfse"]
    xml = cliente.get(f"/api/emissor/notas/{n['id']}/xml")
    assert xml.status_code == 200
    raiz = etree.fromstring(xml.content)
    assert raiz.findtext(".//{*}vLiq") == "985.00" and raiz.find(".//{*}DPS") is not None
    assert cliente.get(f"/api/emissor/notas/{n['id']}/danfse").headers["content-type"] == "application/pdf"
    # E-mail ao tomador: registrado como enviado, mas nada sai
    r = cliente.post(f"/api/emissor/notas/{n['id']}/email", json={"para": "financeiro@tomador.local"})
    assert r.status_code == 200 and r.json()["situacao"] == "enviado", r.text
    assert caixa.enviados == []
    r = cliente.post(f"/api/emissor/notas/{n['id']}/cancelar", json={"motivo": "1", "justificativa": "Valor informado errado na nota"})
    assert r.status_code == 200 and r.json()["situacao"] == "cancelada", r.text


def test_buscas_certidao_e_plano_ficam_desligados(cliente, monkeypatch):
    e, _ = _pronta(cliente)
    _demonstracao()
    r = cliente.post(f"/api/empresas/{e['id']}/buscas", json={"tipo": "incremental"})
    assert r.status_code == 201, r.text
    with nova_sessao() as db:
        job = db.scalar(select(BuscaJob).where(BuscaJob.empresa_id == e["id"]).order_by(BuscaJob.id.desc()))
        assert job.status == "concluido" and "demonstração" in job.mensagem
    from app.jobs.fila import Gerenciador
    g = Gerenciador(nova_sessao, lambda pfx, senha: None)
    with nova_sessao() as db:
        antes = len(db.scalars(select(BuscaJob)).all())
    g.enfileirar_incrementais()
    with nova_sessao() as db:
        assert len(db.scalars(select(BuscaJob)).all()) == antes  # sem busca automática
    from app.reforma import cnd
    monkeypatch.setattr(cnd, "ligada", lambda: True)
    with nova_sessao() as db:
        u = db.scalar(select(Usuario).where(Usuario.email == "teste@contask.local"))
        try:
            cnd.reservar(db, u.escritorio_id, "11222333000181", "pessoa")
            raise AssertionError("deveria recusar")
        except Exception as ex:  # noqa: BLE001
            assert "demonstração" in str(getattr(ex, "detail", ex))
    r = cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "PIX", "cpf_cnpj": "11222333000181"})
    assert r.status_code == 403 and "demonstração" in r.json()["detail"]


def test_conta_normal_continua_igual(cliente, monkeypatch):
    e, s = _pronta(cliente)
    _nada_sai(monkeypatch)
    assert cliente.get("/api/auth/eu").json()["escritorio"]["demonstracao"] is False
    import pytest
    with pytest.raises(AssertionError, match="Sefin de verdade"):  # sem a marca, a fábrica real é usada
        cliente.post("/api/emissor/notas", json=_emissao(e, s))
