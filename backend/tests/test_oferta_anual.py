"""Primeiros passos do teste, oferta de 30% no fim do teste e plano anual (12 meses pelo preço de 10)."""
from datetime import date, timedelta
from decimal import Decimal

from app import primeiros_passos
from app.core import escritorios
from app.core.db import nova_sessao
from app.models import Assinatura, DescontoAssinatura, Escritorio
from app.pagamento import desconto, oferta
from tests.test_assinatura import CPF, TOKEN, _esc, _esc_id, _mudar, _webhook, asaas_ligado  # noqa: F401


def test_primeiros_passos_do_teste(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    r = cliente.get("/api/uso/primeiros-passos").json()
    ids = [p["id"] for p in r["passos"]]
    assert ids[0] == "certificado" and "busca" in ids and "emissao" in ids and r["feitos"] == 0
    assert r["concluido"] is False
    with nova_sessao() as db:
        assert primeiros_passos.travou_em(db, db.get(Escritorio, esc)).id == "certificado"
    # conta paga: o cartão some
    _mudar(esc, situacao="ativo")
    assert cliente.get("/api/uso/primeiros-passos").json()["passos"] == []


def test_oferta_so_na_janela_do_fim_do_teste(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    hoje = escritorios.hoje()
    _mudar(esc, teste_ate=hoje + timedelta(days=10))
    assert cliente.get("/api/assinatura").json()["oferta"] is None
    _mudar(esc, teste_ate=hoje + timedelta(days=2))
    of = cliente.get("/api/assinatura").json()["oferta"]
    assert of["percentual"] == 30
    assert cliente.get("/api/uso").json()["periodo_teste"]["oferta"]["percentual"] == 30
    # conta de demonstração nunca recebe a oferta
    _mudar(esc, demonstracao=True)
    assert cliente.get("/api/assinatura").json()["oferta"] is None


def test_oferta_vira_desconto_de_uma_mensalidade_ao_assinar(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    _mudar(esc, teste_ate=escritorios.hoje() + timedelta(days=1))
    r = cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "PIX", "cpf_cnpj": CPF})
    assert r.status_code == 200, r.text
    assert r.json()["assinatura"]["valor_aberto"] == round(59.9 * 0.7, 2)
    with nova_sessao() as db:
        d = db.get(DescontoAssinatura, esc)
        assert d.meses == 1 and Decimal(d.valor) == 30 and d.motivo == oferta.MOTIVO
    # depois de assinar, não aparece de novo
    assert r.json()["oferta"] is None


def test_plano_anual_nao_soma_desconto_e_cobre_12_meses(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    _mudar(esc, teste_ate=escritorios.hoje() + timedelta(days=1))  # oferta vigente, mas o anual não soma
    r = cliente.post("/api/assinatura", json={"plano": "contador_basic", "forma": "PIX", "cpf_cnpj": CPF,
                                              "ciclo": "anual"})
    assert r.status_code == 200, r.text
    a = r.json()["assinatura"]
    assert a["ciclo"] == "anual" and a["valor"] == 599.0
    sub = next(iter(asaas_ligado.assinaturas.values()))
    assert sub["cycle"] == "YEARLY" and sub["value"] == 599.0
    with nova_sessao() as db:
        assert db.get(DescontoAssinatura, esc) is None
    pag = dict(next(iter(asaas_ligado.cobrancas.values())), status="RECEIVED")
    assert _webhook(cliente, "PAYMENT_RECEIVED", pag, "evt_anual").status_code == 200
    e = _esc(esc)
    venc = date.fromisoformat(pag["dueDate"])
    assert e.situacao == "ativo" and float(e.mensalidade) == round(599 / 12, 2)
    assert e.proximo_vencimento == desconto.somar_meses(venc, 12, 15)
    # resultados: o anual entra dividido por 12 no MRR
    from app import resultados
    with nova_sessao() as db:
        assert resultados._valor_assinatura(db.get(Assinatura, esc)) == Decimal("49.92")


def test_emails_do_fim_do_teste(asaas_ligado, cliente):
    esc = _esc_id(cliente)
    hoje = escritorios.hoje()
    _mudar(esc, teste_ate=hoje + timedelta(days=2))
    with nova_sessao() as db:
        avisos = oferta.avisos_do_teste(db, hoje)
    assert len(avisos) == 1 and avisos[0][4] == f"teste:{esc}:faltam3" and "30%" in avisos[0][1]
    with nova_sessao() as db:
        # 1 dia depois de vencer (ou no dia seguinte, se o servidor estava parado)
        assert oferta.avisos_do_teste(db, hoje + timedelta(days=3))[0][4] == f"teste:{esc}:vencido1"
        assert oferta.avisos_do_teste(db, hoje + timedelta(days=4))[0][4] == f"teste:{esc}:vencido1"
        assert oferta.avisos_do_teste(db, hoje + timedelta(days=5)) == []
        assert oferta.avisos_do_teste(db, hoje + timedelta(days=9))[0][4] == f"teste:{esc}:vencido7"
        assert oferta.avisos_do_teste(db, hoje + timedelta(days=20)) == []
