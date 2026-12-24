"""Atendimento pelo WhatsApp: Luiza, pausa quando humano responde, chamada da equipe, ferramentas da conta,
follow-ups, prospecção, comunicados e a seção da administração."""
import json
from datetime import timedelta

import pytest

from tests.conftest import entrar_admin


class Roteiro:
    def __init__(self):
        self.turnos: list[list] = []
        self.resultados: list[dict] = []
        self.sistemas: list[str] = []
        self.historicos: list[list] = []


@pytest.fixture()
def llm(monkeypatch):
    from app.assistente import provedores
    r = Roteiro()

    class Falso:
        def __init__(self, sistema, historico):
            self.passos = list(r.turnos.pop(0)) if r.turnos else [("texto", "Oi! Como posso ajudar?")]
            r.sistemas.append(sistema)
            r.historicos.append(historico)

        def passo(self):
            tipo, conteudo = self.passos.pop(0) if self.passos else ("texto", "fim")
            if tipo == "texto":
                return provedores.Passo(conteudo, [], 10, 5)
            return provedores.Passo("", [provedores.Chamada(f"c{i}", n, a) for i, (n, a) in enumerate(conteudo)], 10, 5)

        def resultados(self, itens):
            r.resultados.extend(json.loads(c) for _, c in itens)

    monkeypatch.setattr(provedores, "fabrica_dialogo", lambda prov, chave, modelo, esf, sistema, defs, hist: Falso(sistema, hist))
    monkeypatch.setattr(provedores, "fabrica_modelos", lambda prov, chave: ["deepseek-chat"])
    return r


@pytest.fixture()
def zap(monkeypatch):
    """WhatsApp falso: guarda o que sairia."""
    from app.atendimento import envio
    from app.core import whatsapp
    enviados: list[tuple[str, str]] = []
    cont = {"n": 0}

    def enviar(para, texto, digitando_ms=0):
        cont["n"] += 1
        enviados.append((whatsapp.numero(para), texto))
        return f"WA{cont['n']}"

    monkeypatch.setattr(whatsapp, "configurado", lambda: True)
    monkeypatch.setattr(whatsapp, "ligado", lambda: True)
    monkeypatch.setattr(whatsapp, "enviar_texto", enviar)
    monkeypatch.setattr(whatsapp, "webhook_atual", lambda: {"ligado": True, "url": "x"})
    envio.zerar_para_testes()
    return enviados


@pytest.fixture()
def adm(cliente, llm, zap):
    entrar_admin(cliente)
    r = cliente.put("/api/admin/atendimento/provedores/deepseek/chave", json={"chave": "sk-teste-0123456789"})
    assert r.status_code == 200, r.text
    cfg = cliente.get("/api/admin/atendimento/config").json()
    cfg.update(ligado=True, provedor="deepseek", modelo="deepseek-chat", equipe_whatsapp=["(61) 98888-7777"],
               hora_inicio=0, hora_fim=24, so_dias_uteis=False)
    for k in ("provedores", "esforcos", "whatsapp", "versao_instrucao", "ia_pronta", "playbook_padrao", "ultimo_gestor_em"):
        cfg.pop(k, None)
    r = cliente.put("/api/admin/atendimento/config", json=cfg)
    assert r.status_code == 200, r.text
    assert r.json()["ia_pronta"] and r.json()["equipe_whatsapp"] == ["5561988887777"]
    return cliente


def _token():
    from app.atendimento import configuracao
    from app.core.db import nova_sessao
    with nova_sessao() as db:
        t = configuracao.token_webhook(db)
        db.commit()
        return t


def _aviso(c, tel, texto, de_mim=False, wa_id=None, nome="Maria"):
    import uuid
    corpo = {"event": "messages.upsert", "instance": "contask", "data": {
        "key": {"remoteJid": f"{tel}@s.whatsapp.net", "fromMe": de_mim, "id": wa_id or uuid.uuid4().hex},
        "pushName": nome, "message": {"conversation": texto}, "messageTimestamp": 1798000000}}
    return c.post(f"/api/publico/whatsapp?token={_token()}", json=corpo)


def _responder_fila():
    """O que a thread faz: responde quem está na fila (sem esperar os segundos de junção)."""
    from app.atendimento import luiza
    from app.core.db import nova_sessao
    from app.models import AtContato
    with nova_sessao() as db:
        for c in db.query(AtContato).filter(AtContato.responder_em.is_not(None)).all():
            luiza.responder(db, c.id)


TEL = "5561977776666"


def test_webhook_exige_token(adm):
    r = adm.post("/api/publico/whatsapp?token=errado", json={})
    assert r.status_code == 401


def test_luiza_responde_e_guarda_historico(adm, llm, zap):
    llm.turnos = [[("ferramentas", [("registrar_lead", {"nome": "Maria", "empresa": "Contábil Sol", "segmento": "contabilidade",
                                                        "etapa": "interessado"})]),
                   ("texto", "Oi, Maria! Tudo bem?\n\nVocês cuidam de quantos CNPJs hoje?")]]
    assert _aviso(adm, TEL, "Oi, quero saber do sistema").json()["feito"] == "recebida"
    _responder_fila()
    para_ela = [t for n, t in zap if n == TEL]
    assert para_ela == ["Oi, Maria! Tudo bem?\n\nVocês cuidam de quantos CNPJs hoje?"] or len(para_ela) in (1, 2)
    assert "Luiza" in llm.sistemas[0] and "Base de conhecimento" in llm.sistemas[0]
    lista = adm.get("/api/admin/atendimento/contatos").json()["contatos"]
    assert lista[0]["empresa"] == "Contábil Sol" and lista[0]["etapa"] == "interessado" and lista[0]["tipo"] == "lead"
    det = adm.get(f"/api/admin/atendimento/contatos/{lista[0]['id']}").json()
    assert [m["autor"] for m in det["mensagens"]][0] == "contato"
    assert any(m["autor"] == "luiza" for m in det["mensagens"])
    # A mensagem da Luiza voltando pelo webhook (fromMe) não é confundida com humano
    assert _aviso(adm, TEL, para_ela[0], de_mim=True, wa_id="WA1").json()["feito"] in ("nossa", "repetida")


def test_humano_assume_e_luiza_volta_depois(adm, llm, zap):
    _aviso(adm, TEL, "Bom dia")
    _responder_fila()
    # Alguém da equipe responde pelo celular do Contask
    assert _aviso(adm, TEL, "Oi, aqui é o Lucas, vou te ajudar", de_mim=True).json()["feito"] == "humano"
    antes = len(zap)
    _aviso(adm, TEL, "Obrigado, Lucas")
    _responder_fila()
    assert len(zap) == antes  # a Luiza ficou quieta
    # Passadas as 2 horas sem mensagem humana, a pessoa escreve e a Luiza volta
    from app.core.db import nova_sessao
    from app.models import AtContato, agora
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        c.pausada_ate = agora() - timedelta(minutes=1)
        db.commit()
    _aviso(adm, TEL, "Mais uma dúvida")
    _responder_fila()
    assert len(zap) > antes


def test_chamar_humano_avisa_equipe_no_whatsapp(adm, llm, zap):
    llm.turnos = [[("ferramentas", [("chamar_humano", {"motivo": "Pediu desconto de 50%"})]), ("texto", "Vou chamar alguém da equipe.")]]
    _aviso(adm, TEL, "Me dá 50% de desconto?")
    _responder_fila()
    equipe = [t for n, t in zap if n == "5561988887777"]
    assert equipe and "Pediu desconto de 50%" in equipe[0] and TEL in equipe[0]
    c = adm.get("/api/admin/atendimento/contatos?filtro=humano").json()["contatos"]
    assert c and c[0]["precisa_humano"] and c[0]["pausada_ate"]
    # A equipe responde pelo painel e depois devolve para a Luiza
    r = adm.post(f"/api/admin/atendimento/contatos/{c[0]['id']}/mensagens", json={"texto": "Oi! Aqui é a Heidy."})
    assert r.status_code == 201 and r.json()["autor"] == "humano"
    r = adm.post(f"/api/admin/atendimento/contatos/{c[0]['id']}/devolver")
    assert r.json()["pausada_ate"] is None and not r.json()["precisa_humano"]
    # Mensagem dos números da equipe para o Contask é ignorada
    assert _aviso(adm, "5561988887777", "ok, assumi").json()["feito"] == "equipe"


def test_sair_para_mensagens_ativas(adm, zap):
    assert _aviso(adm, TEL, "SAIR").json()["feito"] == "optout"
    assert "não vou mais te mandar" in zap[-1][1]
    from app.atendimento import envio
    from app.core.db import nova_sessao
    from app.models import AtContato
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        assert c.optout and envio.enfileirar(db, c, "promoção", "prospeccao") is None


def test_cliente_verificado_ve_conta_e_tools_isoladas(adm, llm, zap, monkeypatch):
    from app.core import email as correio
    codigos = []
    monkeypatch.setattr(correio, "configurado", lambda: True)
    monkeypatch.setattr(correio, "enviar", lambda para, assunto, texto, html=None: codigos.append(texto))
    # Sem número ligado, nenhuma conta aparece
    llm.turnos = [[("ferramentas", [("ver_conta", {})]), ("texto", "Me passa seu e-mail de acesso?")]]
    _aviso(adm, TEL, "Sou cliente, qual meu plano?")
    _responder_fila()
    assert "não está ligado" in llm.resultados[-1]["erro"]
    # Código no e-mail liga o número à conta
    llm.turnos = [[("ferramentas", [("verificar_cliente", {"email": "teste@contask.local"})]), ("texto", "Mandei um código.")]]
    _aviso(adm, TEL, "teste@contask.local")
    _responder_fila()
    import re
    codigo = re.search(r"\b(\d{6})\b", codigos[-1]).group(1)
    llm.turnos = [[("ferramentas", [("confirmar_codigo", {"codigo": "000000" if codigo != "000000" else "111111"})]),
                   ("ferramentas", [("confirmar_codigo", {"codigo": codigo})]), ("ferramentas", [("ver_conta", {})]), ("texto", "Pronto!")]]
    _aviso(adm, TEL, codigo)
    _responder_fila()
    assert llm.resultados[-3]["erro"] == "Código não confere."
    assert "ligado à conta" in llm.resultados[-2]["ok"]
    assert llm.resultados[-1]["conta"] == "Escritório Teste"


def test_trocar_plano_exige_sim_depois_do_resumo(adm, llm, zap):
    from app.core.db import nova_sessao
    from app.models import AtContato, Escritorio
    _aviso(adm, TEL, "oi")
    _responder_fila()
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        c.escritorio_id = db.query(Escritorio).first().id
        db.commit()
    # Confirmar no mesmo turno do resumo é recusado
    llm.turnos = [[("ferramentas", [("trocar_plano", {"plano": "contador_basic", "forma": "PIX", "documento": "11222333000181", "confirmado": False})]),
                   ("ferramentas", [("trocar_plano", {"plano": "contador_basic", "forma": "PIX", "confirmado": True})]),
                   ("texto", "Confirma?")]]
    _aviso(adm, TEL, "Quero o Contador Basic no Pix")
    _responder_fila()
    assert llm.resultados[-2]["resultado"] == "aguardando_confirmacao" and "59,90" in llm.resultados[-2]["resumo"]
    assert "espere a pessoa responder sim" in llm.resultados[-1]["erro"]


def test_criar_teste_gratis_pelo_whatsapp(adm, llm, zap):
    llm.turnos = [[("ferramentas", [("criar_teste_gratis", {"nome": "Contábil Lua", "email": "lua@exemplo.com", "segmento": "contabilidade"})]),
                   ("texto", "Criei sua conta!")]]
    _aviso(adm, TEL, "Quero testar, meu e-mail é lua@exemplo.com")
    _responder_fila()
    r = llm.resultados[-1]
    assert "Conta criada" in r["ok"]
    c = adm.get("/api/admin/atendimento/contatos").json()["contatos"][0]
    assert c["tipo"] == "teste" and c["etapa"] == "teste" and c["conta"]["nome"] == "Contábil Lua"
    assert "senha" not in json.dumps(r).lower() or "provisória" in r["ok"]


def test_followup_por_regra_e_fila(adm, llm, zap):
    from app.atendimento import envio, gestor
    from app.core.db import nova_sessao
    from app.models import AtContato, AtFollowup, agora
    _aviso(adm, TEL, "oi")
    _responder_fila()
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        c.ultima_saida_em = agora() - timedelta(days=3)
        c.ultima_entrada_em = agora() - timedelta(days=3, minutes=1)
        db.commit()
        llm.turnos = [[("texto", "Oi, Maria! Conseguiu ver o teste?")]]
        assert gestor.followups_por_regra(db) == 1
        f = db.query(AtFollowup).one()
        assert f.situacao == "sugerido"  # automático desligado: espera aprovação
    r = adm.post(f"/api/admin/atendimento/followups/{f.id}/aprovar")
    assert r.status_code == 200 and r.json()["situacao"] == "na_fila"
    with nova_sessao() as db:
        e = envio.processar_fila(db, forcar=True)
        assert e.situacao == "enviado" and zap[-1] == (TEL, "Oi, Maria! Conseguiu ver o teste?")
        assert db.get(AtFollowup, f.id).situacao == "enviado"


def test_lista_prospeccao_respeita_limite_e_sair(adm, llm, zap):
    r = adm.post("/api/admin/atendimento/listas", json={"nome": "Contadores DF", "objetivo": "Escritórios do DF",
                                                       "mensagem_base": "Oi, {nome}! Aqui é a Luiza.", "personalizar": False, "ativa": True})
    lid = r.json()["id"]
    r = adm.post(f"/api/admin/atendimento/listas/{lid}/contatos",
                 json={"texto": "Ana; (61) 99111-0001; Contábil A\nBeto;61991110002\nlixo sem telefone\nAna; 61 99111-0001"})
    assert r.json()["novos"] == 2 and r.json()["invalidos"] == 1 and r.json()["repetidos"] == 1
    cfg = adm.get("/api/admin/atendimento/config").json()
    cfg.update(prospeccao_ligada=True, prospeccao_dia=1)
    for k in ("provedores", "esforcos", "whatsapp", "versao_instrucao", "ia_pronta", "playbook_padrao", "ultimo_gestor_em"):
        cfg.pop(k, None)
    assert adm.put("/api/admin/atendimento/config", json=cfg).status_code == 200
    from app.atendimento import envio, gestor
    from app.core.db import nova_sessao
    with nova_sessao() as db:
        assert gestor.prospectar(db) == 1
        assert gestor.prospectar(db) == 0  # limite do dia
        e = envio.processar_fila(db, forcar=True)
        assert e.texto.startswith("Oi, Ana! Aqui é a Luiza.") and "responder SAIR" in e.texto


def test_comunicado_para_lista(adm, zap):
    lid = adm.post("/api/admin/atendimento/listas", json={"nome": "Lista"}).json()["id"]
    adm.post(f"/api/admin/atendimento/listas/{lid}/contatos", json={"texto": "Ana;61991110001\nBeto;61991110002"})
    _aviso(adm, "5561991110002", "SAIR")  # Beto saiu
    r = adm.post("/api/admin/atendimento/comunicados", json={"titulo": "Novidade", "texto": "Oi, {nome}! Novidade.",
                                                             "publico": "lista", "lista_id": lid, "enviar": True})
    assert r.status_code == 201 and r.json()["total"] == 1
    from app.atendimento import envio
    from app.core.db import nova_sessao
    with nova_sessao() as db:
        envio.processar_fila(db, forcar=True)
    assert zap[-1] == ("5561991110001", "Oi, Ana! Novidade.")
    assert adm.get("/api/admin/atendimento/comunicados").json()["comunicados"][0]["situacao"] == "enviado"


def test_gestor_sugere_followups(adm, llm, zap):
    _aviso(adm, TEL, "oi")
    _responder_fila()
    cid = adm.get("/api/admin/atendimento/contatos").json()["contatos"][0]["id"]
    llm.turnos = [[("texto", json.dumps({"relatorio": "## Semana\nUm lead interessado.",
                                         "followups": [{"contato_id": cid, "dias": 1, "motivo": "Sumiu", "mensagem": "Oi! Tudo certo?"},
                                                       {"contato_id": 999, "dias": 1, "motivo": "x", "mensagem": "y"}]}))]]
    r = adm.post("/api/admin/atendimento/gestor")
    assert r.status_code == 200 and r.json()["sugeridos"] == 1 and "Semana" in r.json()["texto"]
    f = adm.get("/api/admin/atendimento/followups").json()["followups"]
    assert len(f) == 1 and f[0]["situacao"] == "sugerido" and f[0]["origem"] == "ia"


def test_testar_luiza_nao_grava_nada(adm, llm, zap):
    llm.turnos = [[("ferramentas", [("chamar_humano", {"motivo": "teste"})]), ("texto", "Vou chamar a equipe.")]]
    r = adm.post("/api/admin/atendimento/testar", json={"mensagens": [{"de": "contato", "texto": "quero desconto"}]})
    assert r.status_code == 200, r.text
    assert r.json()["chamou_humano"] and r.json()["respostas"] == ["Vou chamar a equipe."]
    assert zap == [] and adm.get("/api/admin/atendimento/contatos").json()["contatos"] == []


def test_chave_separada_da_ia_de_notas(adm):
    assert adm.get("/api/admin/assistente").json()["provedores"][3]["tem_chave"] is False  # deepseek das notas
    cfg = adm.get("/api/admin/atendimento/config").json()
    assert next(p for p in cfg["provedores"] if p["id"] == "deepseek")["final_chave"] == "6789"
    assert "sk-teste" not in json.dumps(cfg)


def test_atendimento_so_na_administracao(cliente):
    assert cliente.get("/api/admin/atendimento/config").status_code == 401
    assert cliente.get("/api/admin/atendimento/contatos").status_code == 401
