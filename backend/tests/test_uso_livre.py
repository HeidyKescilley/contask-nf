"""Uso livre: conta gratuita e sem limites (criadores e sócios), ligada só pela administração."""
from datetime import timedelta

from app.core import escritorios, planos
from app.core.db import nova_sessao
from app.models import Escritorio
from tests.conftest import entrar_admin


def _conta(cliente, nome="Sócios Ltda", email="socio@exemplo.com", **plano) -> int:
    r = cliente.post("/api/admin/escritorios", json={"nome": nome, "email": email, "tipo": "empresa", **plano})
    assert r.status_code == 201, r.text
    return r.json()["usuario"]["escritorio_id"]


def test_uso_livre_tira_limites_teste_e_mensalidade(cliente):
    entrar_admin(cliente)
    vencido = (escritorios.hoje() - timedelta(days=3)).isoformat()
    eid = _conta(cliente, situacao="teste", teste_ate=vencido, plano="empresa_individual")
    with nova_sessao() as db:
        e = db.get(Escritorio, eid)
        assert escritorios.motivo_bloqueio(e) is not None  # teste vencido fecha o acesso
    edicao = {"nome": "Sócios Ltda", "situacao": "teste", "teste_ate": vencido, "plano": "empresa_individual",
              "mensalidade": 29.9, "dia_vencimento": 15, "limite_xmls_mes": 100, "uso_livre": True}
    r = cliente.put(f"/api/admin/escritorios/{eid}", json=edicao)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["uso_livre"] is True and d["situacao"] == "ativo" and d["plano"] is None
    assert d["mensalidade"] is None and d["teste_ate"] is None and d["proximo_vencimento"] is None and d["bloqueio"] is None
    with nova_sessao() as db:
        e = db.get(Escritorio, eid)
        assert escritorios.motivo_bloqueio(e) is None and escritorios.periodo_de_teste(db, eid) is None
        assert not escritorios.em_teste(db, eid) and escritorios.limite_xmls(db, eid) == 0
        assert planos.motivo_sem_ia(e) is None and planos.varios_cnpjs(e) and planos.limite_cnds(e) >= 1000
        planos.exigir_vaga_cnpj(db, eid, novas=500)  # sem limite de CNPJs
        escritorios.exigir_conta_contador(db, eid)  # conta de empresa cadastra outros CNPJs
    # A suspensão continua valendo
    r = cliente.put(f"/api/admin/escritorios/{eid}", json={"nome": "Sócios Ltda", "situacao": "suspenso"})
    assert r.status_code == 200 and r.json()["uso_livre"] is True and r.json()["bloqueio"]
    # Desligar volta às regras normais (o campo ausente não muda nada)
    r = cliente.put(f"/api/admin/escritorios/{eid}", json={"nome": "Sócios Ltda", "situacao": "ativo", "uso_livre": False})
    assert r.status_code == 200 and r.json()["uso_livre"] is False
    with nova_sessao() as db:
        assert planos.limite_cnds(db.get(Escritorio, eid)) == planos.CNDS_SEM_PLANO


def test_uso_livre_nao_contrata_nem_entra_nos_resultados(cliente):
    from fastapi import HTTPException
    import pytest
    from app.pagamento import cobranca
    from app import resultados
    entrar_admin(cliente)
    eid = _conta(cliente, uso_livre=True)
    with nova_sessao() as db:
        e = db.get(Escritorio, eid)
        assert e.uso_livre and e.mensalidade is None
        with pytest.raises(HTTPException) as erro:
            cobranca.contratar(db, e, None, "empresa_individual", "PIX", "00000000000191")
        assert erro.value.status_code == 409
        assert eid not in resultados.contas(db)
