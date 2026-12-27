"""Calculadora de preços do site: o resultado só vai por e-mail e WhatsApp, e o pedido vira lead e contato."""
import pytest

from app.core.db import nova_sessao
from app.models import AtContato, AtMensagem, Lead

SITE = "https://contasknf.com.br"
PEDIDO = {
    "perfil": "empresa", "regime": "presumido", "aproveita_icms": True,
    "produto": {"descricao": "Pastilha de freio dianteira", "ncm": "87083090", "cclasstrib": "000001", "tipo": "mercadoria",
                "preco": 180, "aliquota": 20, "custo": 100, "icms_compra": 12},
    "nome": "Ana Souza", "empresa": "Autopeças Exemplo", "email": "Ana@Exemplo.com.br", "telefone": "(61) 98888-7777",
    "aceite": True, "origem": "/calculadora-reforma/?utm_source=google",
}


@pytest.fixture()
def envios(monkeypatch):
    """E-mail do sistema configurado e WhatsApp do Contask conectado; nada sai de verdade."""
    monkeypatch.setenv("CONTASK_SITE_URL", SITE)
    monkeypatch.setenv("CONTASK_SMTP_HOST", "smtp.exemplo")
    monkeypatch.setenv("CONTASK_SMTP_SENHA", "senha-da-caixa")
    monkeypatch.setenv("CONTASK_EMAIL_REMETENTE", "notas@contasknf.com.br")
    saida = {"email": [], "zap": []}
    from app.core import email as correio
    from app.core import whatsapp
    monkeypatch.setattr(correio, "enviar", lambda para, assunto, texto, html=None, **k: saida["email"].append(
        {"para": para, "assunto": assunto, "texto": texto, "html": html}))
    monkeypatch.setattr(whatsapp, "ligado", lambda: True)
    monkeypatch.setattr(whatsapp, "enviar_texto", lambda para, texto, digitando_ms=0: saida["zap"].append(
        {"para": para, "texto": texto}) or "wa-1")
    return saida


def _pedir(cliente, **extra):
    cliente.cookies.clear()
    corpo = {**PEDIDO, **extra}
    return cliente.post("/api/publico/precificacao", json=corpo, headers={"Origin": SITE})


def test_resultado_vai_por_email_e_whatsapp_e_nunca_para_a_tela(envios, cliente):
    r = _pedir(cliente)
    assert r.status_code == 201, r.text
    assert r.json() == {"situacao": "enviado", "email": "ana@exemplo.com.br", "whatsapp": True}
    assert "187" not in r.text and "nota" not in r.text  # nenhum número do resultado na resposta
    (email,) = envios["email"]
    assert email["para"] == "ana@exemplo.com.br" and "Pastilha de freio" in email["assunto"]
    assert "R$ 187,79" in email["texto"] and "01/03/2027" in email["texto"] and "Se o fornecedor baixar" in email["texto"]
    assert "R$ 187,79" in email["html"] and "reforma-tributaria/#teste" in email["html"]
    (zap,) = envios["zap"]
    assert zap["para"] == "5561988887777" and "R$ 187,79" in zap["texto"] and "por e-mail" in zap["texto"]
    # a regra da base do ICMS vai junto, no e-mail e no WhatsApp
    assert all("sem a CBS e o IBS na base" in x for x in (email["texto"], email["html"], zap["texto"]))
    with nova_sessao() as db:
        lead = db.query(Lead).one()
        assert (lead.campanha, lead.resultado, lead.email_status, lead.segmento) == ("precificacao", "calculadora", "enviado", "nenhum")
        assert (lead.nome, lead.contato, lead.telefone, lead.aceita_whatsapp) == ("Autopeças Exemplo", "Ana Souza", "61988887777", True)
        assert lead.calculo["whatsapp"] == "enviado" and lead.calculo["resultado"]["mantem"]["nota"] == 187.79
        c = db.query(AtContato).one()
        assert (c.telefone, c.origem, c.lead_id, c.nome, c.email) == ("5561988887777", "calculadora", lead.id, "Ana Souza", "ana@exemplo.com.br")
        m = db.query(AtMensagem).one()
        assert (m.autor, m.origem, m.direcao) == ("sistema", "calculadora", "saida")


def test_whatsapp_desconectado_manda_so_o_email(envios, cliente, monkeypatch):
    from app.core import whatsapp
    monkeypatch.setattr(whatsapp, "ligado", lambda: False)
    assert _pedir(cliente).status_code == 201
    assert len(envios["email"]) == 1 and envios["zap"] == []
    with nova_sessao() as db:
        assert db.query(Lead).one().calculo["whatsapp"] == "sem_whatsapp"


def test_sem_email_configurado_o_whatsapp_nao_promete_o_email(envios, cliente, monkeypatch):
    from app.core import config as cfgmod
    monkeypatch.delenv("CONTASK_SMTP_HOST")
    cfgmod.config.cache_clear()
    assert _pedir(cliente).status_code == 201
    (zap,) = envios["zap"]
    assert "por e-mail" not in zap["texto"]
    with nova_sessao() as db:
        assert db.query(Lead).one().email_status == "sem_envio"


def test_simples_compara_o_tradicional_com_o_hibrido(envios, cliente):
    """Tradicional: nada muda (mesmo preço e DAS). Híbrido: DAS sem a parte da CBS, CBS e IBS por fora, preço novo."""
    produto = {k: v for k, v in PEDIDO["produto"].items() if k != "aliquota"}
    r = _pedir(cliente, regime="simples", das_aliquota=8, anexo="I", produto=produto)
    assert r.status_code == 201, r.text
    assert r.json() == {"situacao": "enviado", "email": "ana@exemplo.com.br", "whatsapp": True}
    (email,) = envios["email"]
    assert "Simples" in email["assunto"]
    t = email["texto"]
    assert "TRADICIONAL" in t and "nada muda" in t and "R$ 180,00, o mesmo de hoje" in t
    assert "HÍBRIDO" in t and "R$ 196,26" in t and "R$ 191,92" in t  # fornecedor mantém e baixa o preço
    assert "8,00% para 6,76%" in t and "art. 41" in t and "Crédito para o seu cliente: R$ 18,65" in t
    assert "R$ 196,26" in email["html"] and "Modelo tradicional" in email["html"]
    (zap,) = envios["zap"]
    assert "Tradicional (CBS e IBS dentro do DAS): nada muda" in zap["texto"] and "R$ 196,26" in zap["texto"]
    with nova_sessao() as db:
        lead = db.query(Lead).one()
        assert lead.calculo["entrada"]["anexo"] == "I" and lead.calculo["resultado"]["hibrido"]["mantem"]["nota"] == 196.26
    # o resumo do painel de leads usa o híbrido
    from app.api.leads import _resumo_calculo
    with nova_sessao() as db:
        assert _resumo_calculo(db.query(Lead).one().calculo)["preco_2027"] == 196.26


@pytest.mark.parametrize("extra, mensagem", [
    ({"regime": "simples"}, "alíquota efetiva do DAS"),
    ({"regime": "simples", "das_aliquota": 8}, "anexo"),
    ({"aceite": False}, "aceita"),
    ({"email": "sem-arroba"}, "e-mail"),
    ({"telefone": "123"}, "WhatsApp"),
    ({"regime": "real", "produto": {**PEDIDO["produto"], "custo": None}}, "custo é obrigatório"),
    ({"produto": {**PEDIDO["produto"], "custo": 500}}, "custo está maior"),
    ({"produto": {**PEDIDO["produto"], "cclasstrib": "999999"}}, "Classificação"),
])
def test_recusas_aparecem_na_tela_e_nao_viram_lead(envios, cliente, extra, mensagem):
    r = _pedir(cliente, **extra)
    assert r.status_code == 422 and mensagem in r.text, r.text
    assert envios["email"] == [] and envios["zap"] == []
    with nova_sessao() as db:
        assert db.query(Lead).count() == 0


def test_sem_classificacao_usa_a_tributacao_cheia_com_aviso(envios, cliente):
    assert _pedir(cliente, produto={**PEDIDO["produto"], "cclasstrib": None, "ncm": None}).status_code == 201
    assert "tributação cheia" in envios["email"][0]["texto"]


def test_robo_e_limite_por_contato(envios, cliente):
    assert _pedir(cliente, site="https://spam.exemplo").status_code == 201  # robô: parece certo, nada acontece
    with nova_sessao() as db:
        assert db.query(Lead).count() == 0
    from app.api.calculadora import limite_ip
    for _ in range(5):
        limite_ip._erros.clear()
        assert _pedir(cliente).status_code == 201
    limite_ip._erros.clear()
    r = _pedir(cliente)
    assert r.status_code == 429 and "teste grátis" in r.text


def test_painel_de_leads_mostra_o_calculo(envios, cliente):
    _pedir(cliente)
    from tests.conftest import entrar_admin
    cliente.cookies.clear()
    entrar_admin(cliente)
    (lead,) = [x for x in cliente.get("/api/admin/leads").json()["leads"] if x["campanha"] == "precificacao"]
    assert lead["campanha_rotulo"] == "Calculadora de preços"
    assert lead["calculo"] == {"produto": "Pastilha de freio dianteira", "regime": "presumido", "preco_hoje": 180.0,
                               "preco_2027": 187.79, "whatsapp": "enviado"}
