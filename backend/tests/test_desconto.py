"""Desconto na mensalidade por cliente (Administração > Cobranças): porcentagem ou reais, por N meses.
O Asaas é simulado: nenhum teste sai para a internet."""
from datetime import date

import pytest

from app.core import escritorios
from app.core.db import nova_sessao
from app.models import Assinatura, Cobranca, EscritorioEvento
from app.pagamento import asaas, desconto
from tests.test_assinatura import CPF, AsaasFalso, _admin, _esc_id, _webhook, asaas_ligado  # noqa: F401


class AsaasComValor(AsaasFalso):
    def gerar_proxima(self, sid: str) -> dict:
        """O que o Asaas faz sozinho: a mensalidade do mês seguinte, com o valor atual da assinatura."""
        sub = self.assinaturas[sid]
        ultima = max(p["dueDate"] for p in self.cobrancas.values() if p["subscription"] == sid)
        venc = escritorios.mes_seguinte(date.fromisoformat(ultima), 15).isoformat()
        return self._nova(sub["customer"], sub["value"], venc, sub["billingType"], sid)


@pytest.fixture()
def falso(asaas_ligado, monkeypatch):
    f = AsaasComValor()
    monkeypatch.setattr(asaas, "_requisicao", f)
    return f


def test_calculo_do_desconto():
    assert float(desconto.preco_com_desconto(59.90, "percentual", 20)) == 47.92
    assert float(desconto.preco_com_desconto(59.90, "valor", 10)) == 49.90
    assert float(desconto.preco_com_desconto(59.90, "valor", 58)) == 5.00  # nunca abaixo do mínimo do Asaas
    assert desconto.somar_meses(date(2027, 1, 15), 11, 15) == date(2027, 12, 15)


def test_desconto_antes_de_contratar_vale_nos_primeiros_meses(falso, cliente):
    esc = _esc_id(cliente)
    _admin(cliente)
    r = cliente.put(f"/api/admin/cobrancas/desconto/{esc}", json={"tipo": "percentual", "valor": "20", "meses": 3,
                                                                   "motivo": "Indicação"})
    assert r.status_code == 200, r.text
    assert r.json()["desconto"]["primeiro_vencimento"] is None  # começa na primeira mensalidade
    # o cliente vê o desconto e contrata
    tela = cliente.get("/api/assinatura").json()
    assert tela["desconto"]["descricao"] == "20% de desconto por 3 mensalidades"
    assert cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "PIX", "cpf_cnpj": CPF}).status_code == 200
    sid = next(iter(falso.assinaturas))
    assert falso.assinaturas[sid]["value"] == pytest.approx(47.92)
    primeira = next(iter(falso.cobrancas.values()))
    assert primeira["value"] == pytest.approx(47.92)
    # 2ª e 3ª com desconto; quando a 3ª é gerada, a assinatura volta ao preço cheio para a 4ª
    for n in (2, 3):
        p = falso.gerar_proxima(sid)
        assert _webhook(cliente, "PAYMENT_CREATED", p, f"evt_{n}").status_code == 200
        assert falso.cobrancas[p["id"]]["value"] == pytest.approx(47.92)
    assert falso.assinaturas[sid]["value"] == pytest.approx(59.90)
    quarta = falso.gerar_proxima(sid)
    _webhook(cliente, "PAYMENT_CREATED", quarta, "evt_4")
    assert falso.cobrancas[quarta["id"]]["value"] == pytest.approx(59.90)
    with nova_sessao() as db:
        assert float(db.get(Assinatura, esc).valor) == 59.90  # o preço do plano não muda


def test_mensalidade_gerada_com_desconto_depois_do_fim_e_corrigida(falso, cliente):
    esc = _esc_id(cliente)
    _admin(cliente)
    cliente.put(f"/api/admin/cobrancas/desconto/{esc}", json={"tipo": "valor", "valor": "10", "meses": 1})
    cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "BOLETO", "cpf_cnpj": CPF})
    sid = next(iter(falso.assinaturas))
    assert next(iter(falso.cobrancas.values()))["value"] == pytest.approx(49.90)
    assert falso.assinaturas[sid]["value"] == pytest.approx(59.90)  # a 2ª já sai cheia
    falso.assinaturas[sid]["value"] = 49.90  # Asaas gerou antes da mudança chegar
    p = falso.gerar_proxima(sid)
    _webhook(cliente, "PAYMENT_CREATED", p, "evt_x")
    assert falso.cobrancas[p["id"]]["value"] == pytest.approx(59.90)


def test_desconto_em_assinatura_ativa_e_remocao(falso, cliente):
    esc = _esc_id(cliente)
    _admin(cliente)
    assert cliente.post("/api/admin/cobrancas/assinatura", json={"escritorio_id": esc, "plano": "contador_basic",
                                                                 "cpf_cnpj": CPF}).status_code == 200
    sid = next(iter(falso.assinaturas))
    pid = next(iter(falso.cobrancas))
    r = cliente.put(f"/api/admin/cobrancas/desconto/{esc}", json={"tipo": "valor", "valor": "10", "meses": 12})
    assert r.status_code == 200, r.text
    d = r.json()["desconto"]
    assert d["primeiro_vencimento"] == falso.cobrancas[pid]["dueDate"]
    assert d["ultimo_vencimento"] == desconto.somar_meses(date.fromisoformat(d["primeiro_vencimento"]), 11, 15).isoformat()
    assert falso.cobrancas[pid]["value"] == pytest.approx(49.90) and falso.assinaturas[sid]["value"] == pytest.approx(49.90)
    lista = cliente.get("/api/admin/cobrancas?situacao=todas").json()
    conta = next(c for c in lista["contas"] if c["id"] == esc)
    assert conta["desconto"]["valor_com_desconto"] == pytest.approx(49.90)
    assert lista["cobrancas"][0]["valor"] == pytest.approx(49.90)
    # remover: volta tudo ao preço cheio
    assert cliente.delete(f"/api/admin/cobrancas/desconto/{esc}").status_code == 200
    assert falso.cobrancas[pid]["value"] == pytest.approx(59.90) and falso.assinaturas[sid]["value"] == pytest.approx(59.90)
    with nova_sessao() as db:
        assert float(db.get(Cobranca, pid).valor) == pytest.approx(59.90)
        textos = [e.descricao for e in db.query(EscritorioEvento).filter_by(escritorio_id=esc)]
    assert any("Desconto dado" in t for t in textos) and any("Desconto removido" in t for t in textos)


def test_validacoes_e_acesso(falso, cliente):
    esc = _esc_id(cliente)
    assert cliente.put(f"/api/admin/cobrancas/desconto/{esc}", json={"tipo": "valor", "valor": "10", "meses": 3}).status_code in (401, 403)
    _admin(cliente)
    cliente.post("/api/admin/cobrancas/assinatura", json={"escritorio_id": esc, "plano": "contador_basic", "cpf_cnpj": CPF})
    url = f"/api/admin/cobrancas/desconto/{esc}"
    assert cliente.put(url, json={"tipo": "valor", "valor": "58", "meses": 3}).status_code == 422  # abaixo de R$ 5
    assert cliente.put(url, json={"tipo": "percentual", "valor": "100", "meses": 3}).status_code == 422
    assert cliente.put(url, json={"tipo": "percentual", "valor": "20", "meses": 0}).status_code == 422
    assert cliente.put(url, json={"tipo": "percentual", "valor": "20", "meses": 37}).status_code == 422
    assert cliente.put(url, json={"tipo": "outro", "valor": "20", "meses": 3}).status_code == 422
    assert cliente.delete(url).status_code == 404
