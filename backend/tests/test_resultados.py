"""Administração > Resultados: custo da IA separado por uso, planilha da DeepSeek, saldo, funil, CAC/LTV e metas.
Nada sai para a internet: o saldo da DeepSeek é lido por um leitor falso."""
import io
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app import custos_ia, resultados
from app.assistente.provedores import tokens_em_cache
from app.core.db import nova_sessao
from app.models import AtUso, Assinatura, Cobranca, IaUso
from tests.test_assinatura import _admin, _esc_id

BRT = timezone(timedelta(hours=-3))


def test_preco_oficial_com_cache_e_fora_do_pico():
    # quarta-feira 15h em Brasília = 18h UTC: fora do pico, metade do preço
    tarde = datetime(2026, 12, 23, 15, tzinfo=BRT)
    v = custos_ia.custo_linha("deepseek", "deepseek-flash", tarde, 1_000_000, 800_000, 100_000)
    assert v == pytest.approx(0.5 * (800_000 * 0.006 + 200_000 * 0.30 + 100_000 * 1.20) / 1_000_000)
    # quarta-feira 4h em Brasília = 7h UTC: pico, preço cheio
    madrugada = datetime(2026, 12, 23, 4, tzinfo=BRT)
    assert custos_ia.pico(madrugada) and not custos_ia.pico(tarde)
    assert custos_ia.custo_linha("deepseek", "deepseek-flash", madrugada, 1_000_000, 0, 0) == pytest.approx(0.30)
    # sábado nunca é pico
    assert not custos_ia.pico(datetime(2026, 12, 26, 4, tzinfo=BRT))
    # modelo fora da tabela usa o preço informado; sem preço, None
    assert custos_ia.custo_linha("openai", "gpt-x", tarde, 1_000_000, None, 0, {"gpt-x": [2, 8]}) == pytest.approx(2)
    assert custos_ia.custo_linha("openai", "gpt-y", tarde, 10, None, 10, {}) is None


def test_cache_informado_pelos_provedores():
    assert tokens_em_cache(SimpleNamespace(prompt_cache_hit_tokens=700, prompt_tokens_details=None)) == 700
    det = SimpleNamespace(cached_tokens=50)
    assert tokens_em_cache(SimpleNamespace(prompt_tokens_details=det)) == 50
    assert tokens_em_cache(SimpleNamespace(prompt_tokens_details=None)) is None
    assert tokens_em_cache(None) is None


def test_uso_de_cada_chamada():
    assert custos_ia.uso_de(IaUso(canal="chat")) == "assistente"
    assert custos_ia.uso_de(IaUso(canal="reforma")) == "reforma"
    assert custos_ia.uso_de(AtUso(agente="notas")) == "assistente"  # emissão pelo WhatsApp
    assert custos_ia.uso_de(AtUso(agente="luiza")) == "atendimento"
    assert custos_ia.uso_de(AtUso(agente="gestor")) == "atendimento"


def test_chamada_antiga_sem_cache_usa_a_proporcao_das_novas():
    t = datetime(2026, 12, 23, 15, tzinfo=BRT)
    linhas = [IaUso(canal="chat", provedor="deepseek", modelo="deepseek-flash", tokens_entrada=1000, tokens_cache=800,
                    tokens_saida=0, criado_em=t),
              IaUso(canal="chat", provedor="deepseek", modelo="deepseek-flash", tokens_entrada=1000, tokens_cache=None,
                    tokens_saida=0, criado_em=t)]
    c = custos_ia.somar(linhas)
    assert c.estimado and c.cache == 1600
    assert c.usd == pytest.approx(2 * 0.5 * (800 * 0.006 + 200 * 0.30) / 1_000_000)


def _planilha(linhas: list[tuple[str, str, str, float, int]], periodo="2026-12-01_2026-12-24") -> bytes:
    cab = "user_id,start_time_iso,end_time_iso,model,name,api_key_name,api_key,type,price,amount,project_id,project_name\n"
    corpo = "".join(f"u,{d}T00:00:00-03:00,{d}T23:59:59-03:00,deepseek-flash,deepseek-flash,{k},sk-***,{t},{p},{a},p,D\n"
                    for d, k, t, p, a in linhas)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"amount-{periodo}.csv", "\ufeff" + cab + corpo)
        z.writestr(f"cost-{periodo}.csv", "user_id,cost\n")
    return buf.getvalue()


def test_planilha_da_deepseek_vale_o_custo_exato_e_separa_as_chaves(cliente):
    esc = _esc_id(cliente)
    with nova_sessao() as db:
        t = datetime(2026, 12, 10, 15, tzinfo=BRT)
        db.add(IaUso(escritorio_id=esc, canal="chat", provedor="deepseek", modelo="deepseek-flash", tokens_entrada=1000,
                     tokens_saida=100, criado_em=t))
        db.add(AtUso(agente="luiza", provedor="deepseek", modelo="deepseek-flash", tokens_entrada=3000, tokens_saida=0,
                     criado_em=t))
        db.add(AtUso(agente="notas", provedor="deepseek", modelo="deepseek-flash", tokens_entrada=1000, tokens_saida=0,
                     criado_em=t))
        db.commit()
    _admin(cliente)
    arq = _planilha([("2026-12-10", "Contask NF", "input_cache_miss_tokens", 0.00000015, 1_000_000),
                     ("2026-12-10", "Contask Atendimento", "input_cache_miss_tokens", 0.00000015, 2_000_000),
                     ("2026-12-10", "Contask Atendimento", "request_count", "", 5)])
    r = cliente.post("/api/admin/resultados/planilha-ia", files={"arquivo": ("uso.zip", arq, "application/zip")})
    assert r.status_code == 200, r.text
    assert r.json()["custo_usd"] == pytest.approx(0.45)
    assert r.json()["inicio"] == "2026-12-01" and r.json()["fim"] == "2026-12-24"
    painel = cliente.get("/api/admin/resultados?mes=2026-12").json()
    ia = painel["custos"]["ia"]
    dolar = painel["custos"]["dolar"]
    # chave do sistema (0,15) inteira no assistente; chave do atendimento (0,30) dividida 3:1 entre Luiza e notas
    assert ia["atendimento"]["valor"] == pytest.approx(0.30 * 0.75 * dolar, abs=0.01)
    assert ia["assistente"]["valor"] == pytest.approx((0.15 + 0.30 * 0.25) * dolar, abs=0.01)
    assert ia["assistente"]["fonte"] == "planilha" and ia["atendimento"]["fonte"] == "planilha"
    assert {c["nome"]: c["uso"] for c in painel["custos"]["ia_planilha"]["chaves"]} == {
        "Contask NF": "assistente", "Contask Atendimento": "atendimento"}
    # importar de novo o mesmo período substitui, não soma
    cliente.post("/api/admin/resultados/planilha-ia", files={"arquivo": ("uso.zip", arq, "application/zip")})
    assert cliente.get("/api/admin/resultados?mes=2026-12").json()["custos"]["ia"]["atendimento"]["valor"] == \
        ia["atendimento"]["valor"]
    # planilha errada
    r = cliente.post("/api/admin/resultados/planilha-ia", files={"arquivo": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    assert r.status_code == 422


def test_gasto_informado_vale_mais_que_a_estimativa(cliente):
    _admin(cliente)
    r = cliente.post("/api/admin/resultados/custos", json={"categoria": "ia_atendimento", "descricao": "Painel DeepSeek",
                                                           "valor": "3.20", "inicio": "2026-12", "recorrente": True})
    assert r.status_code == 200 and r.json()["recorrente"] is False  # gasto real da IA é sempre do mês
    cliente.post("/api/admin/resultados/custos", json={"categoria": "operacao", "descricao": "Servidor",
                                                       "valor": "100", "inicio": "2026-11", "recorrente": True})
    p = cliente.get("/api/admin/resultados?mes=2026-12").json()
    assert p["custos"]["ia"]["atendimento"]["valor"] == 3.2 and p["custos"]["ia"]["atendimento"]["fonte"] == "informado"
    assert p["custos"]["lancados"]["operacao"] == 100
    assert p["custos"]["total"] >= 103.2
    itens = cliente.get("/api/admin/resultados/custos").json()["itens"]
    assert cliente.delete(f"/api/admin/resultados/custos/{itens[0]['id']}").status_code == 200


def test_saldo_da_conta_lido_sem_guardar_a_chave(cliente, monkeypatch):
    from app.assistente import configuracao as ia_cfg
    from app.atendimento import configuracao as at_cfg
    monkeypatch.setattr(ia_cfg, "chave", lambda db, p: "sk-teste-sistema" if p == "deepseek" else None)
    monkeypatch.setattr(at_cfg, "chave", lambda db, p: "sk-teste-sistema" if p == "deepseek" else None)
    saldos = iter(["10.00", "9.40", "9.40"])
    lidas = []

    def leitor(chave):
        lidas.append(chave)
        return {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": next(saldos),
                                                          "granted_balance": "0", "topped_up_balance": "0"}]}
    monkeypatch.setattr(custos_ia, "leitor_saldo", leitor)
    with nova_sessao() as db:
        assert custos_ia.ler_saldos(db) == 1  # a mesma chave nos dois lugares é lida uma vez
        custos_ia.ler_saldos(db)
        from app.models import IaSaldo
        linhas = list(db.query(IaSaldo))
        assert linhas[0].usos == "assistente,atendimento"
        assert all("sk-" not in s.chave for s in linhas)
        ini = datetime.now(timezone.utc) - timedelta(days=1)
        real = custos_ia.gasto_real(db, ini, datetime.now(timezone.utc) + timedelta(minutes=1))
        assert real["valor"] == pytest.approx(0.60) and real["moeda"] == "USD"
    _admin(cliente)
    assert cliente.post("/api/admin/resultados/saldo-ia").status_code == 200


def test_funil_receita_e_metas(cliente):
    esc = _esc_id(cliente)
    hoje = datetime.now(resultados.BRASILIA).date()
    with nova_sessao() as db:
        db.add(Assinatura(escritorio_id=esc, plano="contador_plus", valor=Decimal("79.90"), forma="PIX",
                          cpf_cnpj="00000000000", cliente_asaas="cus_1", situacao="ativa"))
        db.add(Cobranca(escritorio_id=esc, tipo="mensalidade", valor=Decimal("79.90"), vencimento=hoje,
                        situacao="RECEIVED", pago_em=hoje, id="pay_1"))
        db.commit()
    _admin(cliente)
    p = cliente.get("/api/admin/resultados").json()
    assert p["receita"]["pagantes"] == 1 and p["receita"]["mrr"] == 79.9 and p["receita"]["recebido"] == 79.9
    assert p["funil"]["novos_pagantes"] == 1 and p["conversoes"][0]["valor"] == 79.9
    assert len(p["serie"]) == 6
    assert any("Amostra pequena" in a for a in p["avisos"])
    mes = hoje.isoformat()[:7]
    sug = cliente.get(f"/api/admin/resultados/metas/sugestao?inicio={mes}&meses=3").json()["itens"]
    assert {x["indicador"] for x in sug} == set(resultados.INDICADORES_META)
    r = cliente.put("/api/admin/resultados/metas", json={"itens": [{"mes": mes, "indicador": "novos_pagantes", "valor": 2},
                                                                   {"mes": mes, "indicador": "mrr", "valor": 500}]})
    assert r.status_code == 200
    metas = {m["indicador"]: m for m in cliente.get("/api/admin/resultados").json()["metas"]}
    assert metas["novos_pagantes"]["meta"] == 2 and metas["novos_pagantes"]["progresso"] == 50
    assert metas["mrr"]["falta"] == pytest.approx(420.1)
    assert cliente.put("/api/admin/resultados/metas", json={"itens": [{"mes": mes, "indicador": "xx", "valor": 1}]}
                       ).status_code == 422


def test_so_a_administracao_ve_os_resultados(cliente):
    assert cliente.get("/api/admin/resultados").status_code in (401, 403)
    assert cliente.get("/api/admin/resultados/config").status_code in (401, 403)


def test_custos_fixos_gastos_unicos_e_troca_de_plano(cliente):
    _admin(cliente)
    url = "/api/admin/resultados/custos"
    vps = cliente.post(url, json={"categoria": "operacao", "descricao": "Servidor (VPS)", "valor": "60",
                                  "inicio": "2026-10", "recorrente": True}).json()
    fiscal = cliente.post(url, json={"categoria": "operacao", "descricao": "FiscalAPI: plano Starter", "valor": "50",
                                     "inicio": "2026-12", "recorrente": True}).json()
    cliente.post(url, json={"categoria": "implantacao", "descricao": "Logo", "valor": "300", "inicio": "2026-09"})
    # FiscalAPI passa para o Pro em fevereiro: dezembro e janeiro continuam no Starter
    novo = cliente.post(f"{url}/{fiscal['id']}/reajuste", json={"valor": "130", "a_partir": "2027-02"}).json()
    assert novo["inicio"] == "2027-02" and novo["valor"] == 130
    jan = resultados.lancados(nova_sessao(), date(2027, 1, 1))
    fev = resultados.lancados(nova_sessao(), date(2027, 2, 1))
    assert jan["operacao"] == Decimal("110") and fev["operacao"] == Decimal("190")
    # servidor encerrado em janeiro deixa de contar em fevereiro
    assert cliente.put(f"{url}/{vps['id']}", json={"encerrar": True, "fim": "2027-01"}).json()["fim"] == "2027-01"
    assert resultados.lancados(nova_sessao(), date(2027, 2, 1))["operacao"] == Decimal("130")
    resumo = resultados.resumo_custos(nova_sessao(), date(2026, 12, 10))
    assert resumo["fixo_mensal"] == 110.0
    assert resumo["gasto_total"] == 60 * 3 + 50 + 300  # out, nov, dez do servidor + dez da FiscalAPI + logo
    assert cliente.get(url).json()["resumo"]["mes"]
    assert cliente.post(f"{url}/999/reajuste", json={"valor": "1", "a_partir": "2027-01"}).status_code == 404
