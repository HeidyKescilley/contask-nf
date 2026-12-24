"""Mensalidade pelo Asaas: contratar, webhook, bloqueio que se resolve pagando e mensalidade em aberto.
O Asaas é simulado: nenhum teste sai para a internet."""
from datetime import date, timedelta

import pytest

from app.core import escritorios, planos
from app.core.db import nova_sessao
from app.models import Assinatura, Escritorio, EscritorioEvento
from app.pagamento import asaas, cobranca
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
            self._nova(corpo["customer"], corpo["value"], corpo["nextDueDate"], corpo["billingType"], sid)
            return {"id": sid}
        if metodo == "POST" and caminho == "/payments":
            return dict(self._nova(corpo["customer"], corpo["value"], corpo["dueDate"], corpo["billingType"], None,
                                   corpo["description"]))
        if metodo == "GET" and partes[0] == "payments":
            return self.cobrancas[partes[1]]
        if metodo == "DELETE" and partes[0] == "payments":
            self.cobrancas[partes[1]]["deleted"] = True
            return {"deleted": True}
        if metodo == "PUT" and partes[0] == "subscriptions":
            self.assinaturas[partes[1]].update(corpo)
            if corpo.get("updatePendingPayments") and "value" in corpo:
                for p in self.cobrancas.values():
                    if p["subscription"] == partes[1] and p["status"] == "PENDING" and not p.get("deleted"):
                        p["value"] = corpo["value"]
            return {"id": partes[1]}
        if metodo == "PUT" and partes[0] == "payments":
            self.cobrancas[partes[1]].update(corpo)
            return self.cobrancas[partes[1]]
        if metodo == "DELETE" and partes[0] == "subscriptions":
            self.assinaturas[partes[1]]["status"] = "DELETED"
            return {"deleted": True, "id": partes[1]}
        if metodo == "GET" and partes[0] == "subscriptions" and partes[2] == "payments":
            return {"data": [p for p in self.cobrancas.values() if p["subscription"] == partes[1] and not p.get("deleted")]}
        raise AssertionError(f"chamada inesperada {metodo} {caminho}")

    def _nova(self, cliente, valor, venc, forma, sid, descricao=None):
        pid = f"pay_{len(self.cobrancas) + 1}"
        self.cobrancas[pid] = {"id": pid, "customer": cliente, "subscription": sid, "status": "PENDING", "value": valor,
                               "dueDate": venc, "billingType": forma, "description": descricao,
                               "invoiceUrl": f"https://sandbox.asaas.com/i/{pid}",
                               "bankSlipUrl": f"https://sandbox.asaas.com/b/pdf/{pid}"}
        return self.cobrancas[pid]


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
    assert a["vencimento"] == cobranca.dia_15(e.teste_ate + timedelta(days=1)).isoformat()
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
    assert e.proximo_vencimento == escritorios.mes_seguinte(venc, 15) and e.proximo_vencimento.day == 15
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
    assert r.status_code == 200 and r.json()["assinatura"]["vencimento"] == cobranca.dia_15(escritorios.hoje()).isoformat()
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


# ---------------------------------------------------------------------------
# Vencimento no dia 15, gestão de cobranças na administração e e-mails
# ---------------------------------------------------------------------------

def test_vencimento_sempre_no_dia_15():
    assert cobranca.dia_15(date(2026, 12, 16)) == date(2027, 1, 15)
    assert cobranca.dia_15(date(2026, 12, 15)) == date(2026, 12, 15)
    assert cobranca.dia_15(date(2026, 12, 1)) == date(2026, 12, 15)
    assert cobranca.dia_15(date(2027, 1, 31)) == date(2027, 2, 15)


@pytest.fixture()
def emails(monkeypatch):
    enviados = []
    from app.core import email
    monkeypatch.setattr(email, "configurado", lambda: True)
    monkeypatch.setattr(email, "enviar", lambda para, assunto, texto, *a, **k: enviados.append((para, assunto, texto)))
    return enviados


def _admin(cliente):
    from tests.conftest import entrar_admin
    entrar_admin(cliente)


def test_suporte_gera_assinatura_e_o_boleto_vai_por_email(asaas_ligado, cliente, emails):
    esc = _esc_id(cliente)
    _admin(cliente)
    r = cliente.post("/api/admin/cobrancas/assinatura", json={"escritorio_id": esc, "plano": "contador_plus", "cpf_cnpj": CPF})
    assert r.status_code == 200, r.text
    assert r.json()["enviados"] == 1
    sub = next(iter(asaas_ligado.assinaturas.values()))
    assert sub["billingType"] == "BOLETO" and sub["nextDueDate"].endswith("-15")
    assert next(iter(asaas_ligado.clientes.values()))["email"] == "teste@contask.local"
    para, assunto, texto = emails[0]
    assert para == ["teste@contask.local"] and "Boleto" in assunto and "/b/pdf/" in texto
    lista = cliente.get("/api/admin/cobrancas").json()
    assert lista["resumo"]["abertas"] == 1 and lista["cobrancas"][0]["tipo"] == "mensalidade"
    # o aviso do Asaas da mesma cobrança não manda o e-mail de novo
    pag = next(iter(asaas_ligado.cobrancas.values()))
    _webhook(cliente, "PAYMENT_CREATED", pag, "evt_c1")
    assert len(emails) == 1
    # reenviar pelo suporte
    assert cliente.post(f"/api/admin/cobrancas/{pag['id']}/reenviar").status_code == 200
    assert len(emails) == 2


def test_cobranca_avulsa_paga_nao_mexe_no_acesso(asaas_ligado, cliente, emails):
    esc = _esc_id(cliente)
    _admin(cliente)
    venc = (escritorios.hoje() + timedelta(days=10)).isoformat()
    r = cliente.post("/api/admin/cobrancas/avulsa", json={"escritorio_id": esc, "valor": "120.00", "vencimento": venc,
                                                          "descricao": "Implantação", "cpf_cnpj": CPF})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["tipo"] == "avulsa" and c["valor"] == 120.0 and c["boleto"]
    assert len(emails) == 1 and "Implantação" in emails[0][2]
    pag = dict(asaas_ligado.cobrancas[c["id"]], status="RECEIVED", paymentDate=escritorios.hoje().isoformat())
    assert _webhook(cliente, "PAYMENT_RECEIVED", pag, "evt_a1").status_code == 200
    assert _esc(esc).situacao == "teste"  # avulsa não ativa a conta
    pagas = cliente.get("/api/admin/cobrancas?situacao=pagas").json()["cobrancas"]
    assert pagas[0]["id"] == c["id"] and pagas[0]["pago_em"] == escritorios.hoje().isoformat()
    assert "Pagamento confirmado" in emails[-1][1]
    # validações
    assert cliente.post("/api/admin/cobrancas/avulsa", json={"escritorio_id": esc, "valor": "3", "vencimento": venc,
                                                             "cpf_cnpj": CPF}).status_code == 422
    ontem = (escritorios.hoje() - timedelta(days=1)).isoformat()
    assert cliente.post("/api/admin/cobrancas/avulsa", json={"escritorio_id": esc, "valor": "30", "vencimento": ontem,
                                                             "cpf_cnpj": CPF}).status_code == 422


def test_lembrete_no_dia_do_vencimento_uma_vez(asaas_ligado, cliente, emails, monkeypatch):
    esc = _esc_id(cliente)
    _admin(cliente)
    hoje = escritorios.hoje()
    cliente.post("/api/admin/cobrancas/avulsa", json={"escritorio_id": esc, "valor": "59.90", "vencimento": hoje.isoformat(),
                                                      "cpf_cnpj": CPF})
    emails.clear()
    from datetime import datetime as dt_real
    import app.pagamento.cobranca as mod

    class Relogio(dt_real):
        @classmethod
        def now(cls, tz=None):
            return dt_real(hoje.year, hoje.month, hoje.day, 9, 0, tzinfo=tz)
    monkeypatch.setattr(mod, "datetime", Relogio)
    from app.jobs import alertas
    with nova_sessao() as db:
        assert alertas.lembrar_cobrancas(db) == 1
        assert alertas.lembrar_cobrancas(db) == 0
    assert "vence hoje" in emails[0][1]


def test_suporte_cancela_cobranca_e_assinatura(asaas_ligado, cliente, emails):
    esc = _esc_id(cliente)
    _admin(cliente)
    cliente.post("/api/admin/cobrancas/assinatura", json={"escritorio_id": esc, "plano": "contador_basic", "cpf_cnpj": CPF})
    pid = next(iter(asaas_ligado.cobrancas))
    r = cliente.post(f"/api/admin/cobrancas/{pid}/cancelar")
    assert r.status_code == 200 and r.json()["situacao"] == "DELETED"
    assert asaas_ligado.cobrancas[pid]["deleted"] is True
    assert cliente.post(f"/api/admin/cobrancas/{pid}/cancelar").status_code == 409
    assert cliente.post(f"/api/admin/cobrancas/assinatura/{esc}/cancelar").status_code == 200
    assert cliente.post("/api/admin/cobrancas/atualizar").status_code == 200


def test_cobrancas_so_na_administracao(asaas_ligado, cliente):
    assert cliente.get("/api/admin/cobrancas").status_code == 401


def test_quem_escolheu_o_plano_usa_ate_o_primeiro_vencimento(asaas_ligado, cliente, monkeypatch):
    """Teste acabou, mas o primeiro boleto (dia 15) ainda não venceu: acesso continua."""
    esc = _esc_id(cliente)
    with nova_sessao() as db:
        e = db.get(Escritorio, esc)
        e.teste_ate = escritorios.hoje() - timedelta(days=1)
        db.commit()
    assert cliente.get("/api/empresas").status_code == 402
    assert cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "BOLETO", "cpf_cnpj": CPF}).status_code == 200
    with nova_sessao() as db:
        a = db.get(Assinatura, esc)
        a.vencimento = escritorios.hoje() + timedelta(days=10)
        db.commit()
    assert cliente.get("/api/empresas").status_code == 200
    with nova_sessao() as db:
        db.get(Assinatura, esc).vencimento = escritorios.hoje() - timedelta(days=6)
        db.commit()
    assert cliente.get("/api/empresas").status_code == 402


def test_suporte_muda_plano_e_dados_de_cobranca(asaas_ligado, cliente, emails):
    esc = _esc_id(cliente)
    _admin(cliente)
    r = cliente.put(f"/api/admin/cobrancas/assinatura/{esc}", json={"plano": "contador_basic", "cpf_cnpj": CPF,
                                                                    "nome_cobranca": "Fulano Contabilidade ME",
                                                                    "email_cobranca": "Financeiro@Exemplo.test"})
    assert r.status_code == 200, r.text
    assert r.json()["assinatura"]["email_cobranca"] == "financeiro@exemplo.test"
    cli = next(iter(asaas_ligado.clientes.values()))
    assert cli["name"] == "Fulano Contabilidade ME" and cli["email"] == "financeiro@exemplo.test"
    assert emails[-1][0] == ["financeiro@exemplo.test"]
    # troca de plano e de forma: o Asaas recebe o valor novo
    r = cliente.put(f"/api/admin/cobrancas/assinatura/{esc}", json={"plano": "contador_plus", "cpf_cnpj": CPF, "forma": "PIX",
                                                                    "nome_cobranca": "Fulano Contabilidade ME",
                                                                    "email_cobranca": "financeiro@exemplo.test"})
    assert r.status_code == 200 and r.json()["assinatura"]["plano"] == "contador_plus"
    sub = next(iter(asaas_ligado.assinaturas.values()))
    assert sub["billingType"] == "PIX" and sub["value"] == float(planos.PLANOS["contador_plus"].preco)
    # e-mail vazio volta para os usuários da conta
    cliente.put(f"/api/admin/cobrancas/assinatura/{esc}", json={"plano": "contador_plus", "cpf_cnpj": CPF, "forma": "PIX",
                                                                "email_cobranca": ""})
    with nova_sessao() as db:
        assert cobranca.emails_da_conta(db, esc) == ["teste@contask.local"]
    assert cliente.put(f"/api/admin/cobrancas/assinatura/{esc}", json={"plano": "contador_plus", "cpf_cnpj": CPF,
                                                                       "email_cobranca": "sem-arroba"}).status_code == 422


def test_historico_de_cobranca_geral_e_por_cliente(cliente):
    """Cobrado pelo vencimento, recebido pela data do pagamento; cancelada não conta; filtro por cliente e CSV."""
    from decimal import Decimal

    from app.models import Cobranca
    assert cliente.get("/api/admin/cobrancas/historico?de=2026-01-01&ate=2026-12-31").status_code == 401
    eu = _esc_id(cliente)
    with nova_sessao() as db:
        outro = Escritorio(nome="Outra Contabilidade", situacao="ativo")
        db.add(outro)
        db.flush()
        outro_id = outro.id
        V = Decimal
        db.add_all([
            Cobranca(id="pay_1", escritorio_id=eu, valor=V("100"), vencimento=date(2026, 10, 15), situacao="RECEIVED", pago_em=date(2026, 10, 14)),
            Cobranca(id="pay_2", escritorio_id=eu, valor=V("100"), vencimento=date(2026, 11, 15), situacao="RECEIVED", pago_em=date(2026, 12, 2)),
            Cobranca(id="pay_3", escritorio_id=eu, valor=V("100"), vencimento=date(2026, 12, 15), situacao="PENDING"),
            Cobranca(id="pay_4", escritorio_id=outro_id, valor=V("50"), vencimento=date(2026, 11, 15), situacao="OVERDUE"),
            Cobranca(id="pay_5", escritorio_id=outro_id, valor=V("80"), vencimento=date(2026, 11, 20), situacao="DELETED", tipo="avulsa"),
            Cobranca(id="pay_6", escritorio_id=outro_id, valor=V("70"), vencimento=date(2025, 9, 15), situacao="RECEIVED", pago_em=date(2025, 9, 15)),
        ])
        db.commit()
    _admin(cliente)
    h = cliente.get("/api/admin/cobrancas/historico?de=2026-11-01&ate=2026-12-31").json()
    t = h["total"]
    assert (t["cobrado"], t["recebido"], t["cancelado"], t["vencido"]) == (250.0, 100.0, 80.0, 50.0 + (100.0 if date.today() > date(2026, 12, 15) else 0))
    assert [m["mes"] for m in h["meses"]] == ["2026-11", "2026-12"]
    assert h["meses"][0]["cobrado"] == 150.0 and h["meses"][1]["recebido"] == 100.0  # pago em dezembro, vencido em novembro
    assert {c["id"] for c in h["lancamentos"]} == {"pay_2", "pay_3", "pay_4", "pay_5"}
    assert {c["escritorio_id"] for c in h["clientes"]} == {eu, outro_id}
    # por cliente
    so = cliente.get(f"/api/admin/cobrancas/historico?de=2026-01-01&ate=2026-12-31&escritorio_id={eu}").json()
    assert so["total"]["recebido"] == 200.0 and so["total"]["pagamentos"] == 2 and so["total"]["pagos_em_dia"] == 50.0
    assert len(so["meses"]) == 12 and {c["id"] for c in so["lancamentos"]} == {"pay_1", "pay_2", "pay_3"}
    assert cliente.get("/api/admin/cobrancas/historico?de=2026-12-01&ate=2026-11-01").status_code == 422
    assert cliente.get("/api/admin/cobrancas/historico?de=2026-01-01&ate=2026-12-31&escritorio_id=99999").status_code == 404
    r = cliente.get("/api/admin/cobrancas/historico?de=2026-11-01&ate=2026-12-31&formato=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "Outra Contabilidade;Avulsa;;80,00;20/11/2026;;Cancelada" in r.text and "02/12/2026" in r.text
