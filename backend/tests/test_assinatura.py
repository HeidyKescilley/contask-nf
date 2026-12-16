"""Mensalidade pelo Asaas: contratar, webhook, bloqueio que se resolve pagando e mensalidade em aberto.
O Asaas é simulado: nenhum teste sai para a internet."""
from datetime import date, timedelta

import pytest

from app.core import escritorios
from app.core.db import nova_sessao
from app.models import Assinatura, Escritorio, EscritorioEvento
from app.pagamento import asaas
from tests.conftest import SENHA_TESTE

TOKEN = "token-do-webhook-de-teste-com-mais-de-32-caracteres"
CPF = "52998224725"


class AsaasFalso:
    def __init__(self):
        self.clientes, self.assinaturas, self.cobrancas, self.chamadas = {}, {}, {}, []

    def __call__(self, metodo, caminho, corpo=None, params=None):
        self.chamadas.append((metodo, caminho, corpo))
        partes = caminho.strip("/").split("/")
        if metodo == "POST" and caminho == "/customers":
            cid = f"cus_{len(self.clientes) + 1}"
            self.clientes[cid] = corpo
            return {"id": cid}
        if metodo == "PUT" and partes[0] == "customers":
            self.clientes[partes[1]].update(corpo)
            return {"id": partes[1]}
        if metodo == "POST" and caminho == "/subscriptions":
            sid = f"sub_{len(self.assinaturas) + 1}"
            self.assinaturas[sid] = dict(corpo, status="ACTIVE")
            pid = f"pay_{len(self.cobrancas) + 1}"
            self.cobrancas[pid] = {"id": pid, "subscription": sid, "status": "PENDING", "value": corpo["value"],
                                   "dueDate": corpo["nextDueDate"], "billingType": corpo["billingType"],
                                   "invoiceUrl": f"https://sandbox.asaas.com/i/{pid}"}
            return {"id": sid}
        if metodo == "PUT" and partes[0] == "subscriptions":
            self.assinaturas[partes[1]].update(corpo)
            return {"id": partes[1]}
        if metodo == "DELETE" and partes[0] == "subscriptions":
            self.assinaturas[partes[1]]["status"] = "DELETED"
            return {"deleted": True, "id": partes[1]}
        if metodo == "GET" and partes[0] == "subscriptions" and partes[2] == "payments":
            return {"data": [p for p in self.cobrancas.values() if p["subscription"] == partes[1]]}
        raise AssertionError(f"chamada inesperada {metodo} {caminho}")


@pytest.fixture()
def asaas_ligado(monkeypatch):
    """Servidor online com o Asaas configurado (sandbox simulado) e teste de 30 dias no cadastro."""
    monkeypatch.setenv("CONTASK_CADASTRO", "aberto")
    monkeypatch.setenv("CONTASK_CADASTRO_TESTE_DIAS", "30")
    monkeypatch.setenv("CONTASK_TESTE_COMPLETO", "true")
    monkeypatch.setenv("CONTASK_ASAAS_CHAVE", "chave-falsa-de-teste")
    monkeypatch.setenv("CONTASK_ASAAS_WEBHOOK_TOKEN", TOKEN)
    falso = AsaasFalso()
    monkeypatch.setattr(asaas, "_requisicao", falso)
    return falso


def _esc_id(cliente) -> int:
    return cliente.get("/api/auth/eu").json()["escritorio"]["id"]


def _mudar(esc_id: int, **campos) -> None:
    with nova_sessao() as db:
        e = db.get(Escritorio, esc_id)
        for k, v in campos.items():
            setattr(e, k, v)
        db.commit()


def _esc(esc_id: int) -> Escritorio:
    with nova_sessao() as db:
        e = db.get(Escritorio, esc_id)
        db.expunge(e)
        return e


def _webhook(cliente, evento: str, pagamento: dict, ev_id: str, token: str = TOKEN):
    return cliente.post("/api/publico/asaas", json={"id": ev_id, "event": evento, "payment": pagamento},
                        headers={"asaas-access-token": token})


def test_sem_asaas_a_tela_avisa_e_nada_muda(cliente):
    r = cliente.get("/api/assinatura")
    assert r.status_code == 200 and r.json()["disponivel"] is False
    assert cliente.post("/api/assinatura", json={"plano": "contador_basic", "cpf_cnpj": CPF}).status_code == 503
    assert cliente.get("/api/auth/eu").json()["pagamento_pendente"] is None
    # webhook sem token configurado: recusado
    assert _webhook(cliente, "PAYMENT_RECEIVED", {}, "evt_0").status_code == 401


def test_contratar_no_teste_vence_depois_do_teste(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    e = _esc(esc)
    assert e.situacao == "teste"
    r = cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "PIX", "cpf_cnpj": "529.982.247-25"})
    assert r.status_code == 200, r.text
    d = r.json()
    a = d["assinatura"]
    assert a["situacao"] == "aguardando" and a["valor"] == 59.9 and a["link_pagamento"].startswith("https://")
    assert a["vencimento"] == (e.teste_ate + timedelta(days=1)).isoformat()
    sub = next(iter(asaas_ligado.assinaturas.values()))
    assert sub["cycle"] == "MONTHLY" and sub["billingType"] == "PIX" and sub["value"] == 59.9
    assert next(iter(asaas_ligado.clientes.values()))["notificationDisabled"] is True
    assert _esc(esc).situacao == "teste"  # só o pagamento libera


def test_validacoes_de_contratar(asaas_ligado, cliente):
    assert cliente.post("/api/assinatura", json={"plano": "empresa_pro", "cpf_cnpj": CPF}).status_code == 422
    assert cliente.post("/api/assinatura", json={"plano": "contador_basic", "cpf_cnpj": "11111111111"}).status_code == 422
    assert cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "TED", "cpf_cnpj": CPF}).status_code == 422
    assert asaas_ligado.chamadas == []


def test_pagamento_confirmado_libera_e_nao_conta_duas_vezes(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    cliente.post("/api/assinatura", json={"plano": "contador_plus", "forma": "BOLETO", "cpf_cnpj": CPF})
    pag = dict(next(iter(asaas_ligado.cobrancas.values())), status="RECEIVED")
    assert _webhook(cliente, "PAYMENT_RECEIVED", pag, "evt_1", token="errado").status_code == 401
    assert _esc(esc).situacao == "teste"
    assert _webhook(cliente, "PAYMENT_RECEIVED", pag, "evt_1").status_code == 200
    e = _esc(esc)
    venc = date.fromisoformat(pag["dueDate"])
    assert e.situacao == "ativo" and e.plano == "contador_plus" and float(e.mensalidade) == 79.9
    assert e.proximo_vencimento == escritorios.mes_seguinte(venc, venc.day)
    # repetido (mesmo evento) e confirmado depois (outro evento da mesma cobrança): uma vez só
    assert _webhook(cliente, "PAYMENT_RECEIVED", pag, "evt_1").status_code == 200
    assert _webhook(cliente, "PAYMENT_CONFIRMED", pag, "evt_2").status_code == 200
    assert _esc(esc).proximo_vencimento == e.proximo_vencimento
    with nova_sessao() as db:
        n = db.query(EscritorioEvento).filter_by(escritorio_id=esc, tipo="pagamento").count()
    assert n == 1
    assert cliente.get("/api/assinatura").json()["assinatura"]["situacao"] == "ativa"


def test_teste_vencido_entra_so_na_tela_de_pagamento(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    _mudar(esc, teste_ate=escritorios.hoje() - timedelta(days=1))
    r = cliente.get("/api/uso")
    assert r.status_code == 402 and r.json()["codigo"] == "pagamento_pendente"
    cliente.post("/api/auth/sair")
    r = cliente.post("/api/auth/entrar", json={"email": "teste@contask.local", "senha": SENHA_TESTE})
    assert r.status_code == 200, r.text
    assert "período de teste" in cliente.get("/api/auth/eu").json()["pagamento_pendente"]
    assert cliente.get("/api/empresas").status_code == 402
    r = cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "CREDIT_CARD", "cpf_cnpj": CPF})
    assert r.status_code == 200 and r.json()["assinatura"]["vencimento"] == escritorios.hoje().isoformat()
    # "Já paguei": confere no Asaas sem esperar o webhook
    for p in asaas_ligado.cobrancas.values():
        p["status"] = "CONFIRMED"
    assert cliente.post("/api/assinatura/atualizar").json()["conta"]["situacao"] == "ativo"
    assert cliente.get("/api/uso").status_code == 200
    assert cliente.get("/api/auth/eu").json()["pagamento_pendente"] is None


def test_suspenso_continua_fechado_mesmo_com_asaas(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    _mudar(esc, situacao="suspenso")
    assert cliente.get("/api/uso").status_code == 401
    r = cliente.post("/api/auth/entrar", json={"email": "teste@contask.local", "senha": SENHA_TESTE})
    assert r.status_code == 401 and "suspenso" in r.json()["detail"]


def test_mensalidade_em_aberto_trava_depois_da_tolerancia(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    hoje = escritorios.hoje()
    # Conta controlada à mão (sem Asaas) com vencimento passado: não trava sozinha
    _mudar(esc, situacao="ativo", teste_ate=None, proximo_vencimento=hoje - timedelta(days=30))
    assert cliente.get("/api/uso").status_code == 200
    cliente.post("/api/assinatura", json={"plano": "contador_basic", "cpf_cnpj": CPF})
    _mudar(esc, proximo_vencimento=hoje - timedelta(days=5))  # dentro da tolerância
    assert cliente.get("/api/uso").status_code == 200
    _mudar(esc, proximo_vencimento=hoje - timedelta(days=6))
    r = cliente.get("/api/uso")
    assert r.status_code == 402 and "mensalidade" in r.json()["detail"]
    pag = dict(next(iter(asaas_ligado.cobrancas.values())), status="OVERDUE")
    _webhook(cliente, "PAYMENT_OVERDUE", pag, "evt_9")
    assert cliente.get("/api/assinatura").json()["assinatura"]["situacao"] == "atrasada"
    _webhook(cliente, "PAYMENT_RECEIVED", dict(pag, status="RECEIVED", dueDate=(hoje - timedelta(days=6)).isoformat()), "evt_10")
    assert cliente.get("/api/uso").status_code == 200


def test_mudar_de_plano_e_cancelar(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    cliente.post("/api/assinatura", json={"plano": "contador_basic", "cpf_cnpj": CPF})
    pag = dict(next(iter(asaas_ligado.cobrancas.values())), status="RECEIVED")
    _webhook(cliente, "PAYMENT_RECEIVED", pag, "evt_1")
    r = cliente.post("/api/assinatura", json={"plano": "contador_pro", "forma": "PIX", "cpf_cnpj": CPF})
    assert r.status_code == 200, r.text
    assert len(asaas_ligado.assinaturas) == 1  # mesma assinatura, valor novo
    sub = next(iter(asaas_ligado.assinaturas.values()))
    assert sub["value"] == 99.9 and sub["updatePendingPayments"] is True
    assert _esc(esc).plano == "contador_pro"
    r = cliente.post("/api/assinatura/cancelar")
    assert r.status_code == 200 and r.json()["assinatura"]["situacao"] == "cancelada"
    assert sub["status"] == "DELETED"
    assert _esc(esc).situacao == "ativo"  # vale até o vencimento já pago
    assert cliente.post("/api/assinatura/cancelar").status_code == 409


def test_plano_menor_que_as_empresas_da_conta(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    from app.models import Empresa
    with nova_sessao() as db:
        for i in range(21):
            db.add(Empresa(escritorio_id=esc, cnpj=f"{i:014d}", razao_social=f"E{i}", ativa=True))
        db.commit()
    r = cliente.post("/api/assinatura", json={"plano": "contador_basic", "cpf_cnpj": CPF})
    assert r.status_code == 409 and "21 CNPJs" in r.json()["detail"]


def test_assinatura_removida_no_asaas(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    cliente.post("/api/assinatura", json={"plano": "contador_basic", "cpf_cnpj": CPF})
    sid = next(iter(asaas_ligado.assinaturas))
    r = cliente.post("/api/publico/asaas", json={"id": "evt_s", "event": "SUBSCRIPTION_DELETED", "subscription": {"id": sid}},
                     headers={"asaas-access-token": TOKEN})
    assert r.status_code == 200
    with nova_sessao() as db:
        assert db.get(Assinatura, esc).situacao == "cancelada"
