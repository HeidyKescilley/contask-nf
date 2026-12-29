"""Atendimento pelo WhatsApp: Luiza, pausa quando humano responde, chamada da equipe, ferramentas da conta,
follow-ups, prospecção, comunicados e a seção da administração."""
import json
from datetime import timedelta

import pytest

from tests.conftest import entrar_admin
from tests.test_emissor_motor import sefin  # noqa: F401 (fixture)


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
                                                        "etapa": "qualificado"})]),
                   ("texto", "Oi, Maria! Tudo bem?\n\nVocês cuidam de quantos CNPJs hoje?")]]
    assert _aviso(adm, TEL, "Oi, quero saber do sistema").json()["feito"] == "recebida"
    _responder_fila()
    para_ela = [t for n, t in zap if n == TEL]
    assert para_ela == ["Oi, Maria! Tudo bem?\n\nVocês cuidam de quantos CNPJs hoje?"] or len(para_ela) in (1, 2)
    assert "Luiza" in llm.sistemas[0] and "Base de conhecimento" in llm.sistemas[0]
    lista = adm.get("/api/admin/atendimento/contatos").json()["contatos"]
    assert lista[0]["empresa"] == "Contábil Sol" and lista[0]["etapa"] == "qualificado" and lista[0]["tipo"] == "lead"
    det = adm.get(f"/api/admin/atendimento/contatos/{lista[0]['id']}").json()
    assert [m["autor"] for m in det["mensagens"]][0] == "contato"
    assert any(m["autor"] == "luiza" for m in det["mensagens"])
    # A mensagem da Luiza voltando pelo webhook (fromMe) não é confundida com humano
    assert _aviso(adm, TEL, para_ela[0], de_mim=True, wa_id="WA1").json()["feito"] in ("nossa", "repetida")


def test_nome_do_perfil_invalido_faz_a_luiza_perguntar(adm, llm, zap):
    """Perfil com traços, símbolos ou emojis no lugar do nome: a Luiza não usa e pergunta como chamar."""
    from app.atendimento import contatos
    assert contatos.nome_perfil("---") is None and contatos.nome_perfil("💼📈") is None
    assert contatos.nome_perfil("5561999998888") is None and contatos.nome_perfil(". . .") is None
    assert contatos.nome_perfil("🌸 Maria ✨") == "Maria" and contatos.nome_perfil("- Lucas -") == "Lucas"
    assert contatos.nome_perfil("Dra. Paula 🩺") == "Dra. Paula" and contatos.nome_perfil("Ana-Clara") == "Ana-Clara"

    tel = "5561955554444"
    llm.turnos = [[("texto", "Oi! Como você gosta de ser chamado?")], [("texto", "Prazer, Lucas!")]]
    _aviso(adm, tel, "Oi", nome="---")
    _responder_fila()
    assert "o perfil não tem um nome que dê para usar" in llm.sistemas[0]
    assert "pergunte com naturalidade como ela gosta de ser chamada" in llm.sistemas[0]
    c = [x for x in adm.get("/api/admin/atendimento/contatos").json()["contatos"] if x["telefone"] == tel][0]
    assert c["nome_whatsapp"] is None

    # depois a pessoa põe um nome de verdade no perfil (com emoji): passa a valer, limpo
    _aviso(adm, tel, "Voltei", nome="Lucas 🚀")
    _responder_fila()
    c = [x for x in adm.get("/api/admin/atendimento/contatos").json()["contatos"] if x["telefone"] == tel][0]
    assert c["nome_whatsapp"] == "Lucas"
    assert "nome no WhatsApp: Lucas" in llm.sistemas[-1]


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
    # Número da equipe também conversa com a Luiza (testes, notas pelo WhatsApp): gravado e respondido, marcado como
    # equipe no contexto e fora da cadência
    llm.turnos = [[("texto", "Oi! Tudo certo por aqui.")]]
    assert _aviso(adm, "5561988887777", "Oi Luiza, teste").json()["feito"] == "recebida"
    _responder_fila()
    assert "Este número é da equipe do Contask" in llm.sistemas[-1]
    assert ("5561988887777", "Oi! Tudo certo por aqui.") in zap
    from app.atendimento import cadencia, contatos
    from app.core.db import nova_sessao
    from app.models import AtContato
    with nova_sessao() as db:
        eq = db.query(AtContato).filter_by(telefone="5561988887777").one()
        assert contatos.da_equipe(db, eq) and not cadencia._pode(db, eq, set())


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


def test_equipe_envia_arquivo_e_audio(adm, zap, monkeypatch):
    from app.core import whatsapp
    saiu = []
    monkeypatch.setattr(whatsapp, "enviar_midia", lambda para, conteudo, nome, mime, legenda="": saiu.append((nome, mime, legenda, len(conteudo))) or "WAM1")
    _aviso(adm, TEL, "oi")
    cid = adm.get("/api/admin/atendimento/contatos").json()["contatos"][0]["id"]
    r = adm.post(f"/api/admin/atendimento/contatos/{cid}/arquivos", files={"arquivo": ("boleto.pdf", b"%PDF-1.4 x", "application/pdf")},
                 data={"legenda": "Segue o boleto"})
    assert r.status_code == 201, r.text
    assert r.json()["tipo"] == "documento" and r.json()["texto"].startswith("[Arquivo: boleto.pdf]")
    r = adm.post(f"/api/admin/atendimento/contatos/{cid}/arquivos", files={"arquivo": ("audio.webm", b"OggS....", "audio/webm;codecs=opus")})
    assert r.status_code == 201 and r.json()["tipo"] == "audio"
    assert saiu[0] == ("boleto.pdf", "application/pdf", "Segue o boleto", 10) and saiu[1][1] == "audio/webm"
    c = adm.get(f"/api/admin/atendimento/contatos/{cid}").json()["contato"]
    assert c["pausada_ate"]  # mandar arquivo também pausa a Luiza
    assert whatsapp.tipo_midia("image/png") == "image" and whatsapp.tipo_midia("application/vnd.ms-excel") == "document"


def _verificar(adm, llm, monkeypatch, tel=TEL):
    """Liga o número ao usuário de teste pelo código do e-mail."""
    import re
    from app.core import email as correio
    codigos = []
    monkeypatch.setattr(correio, "configurado", lambda: True)
    monkeypatch.setattr(correio, "enviar", lambda para, assunto, texto, html=None: codigos.append(texto))
    llm.turnos = [[("ferramentas", [("verificar_cliente", {"email": "teste@contask.local"})]), ("texto", "Mandei um código.")]]
    _aviso(adm, tel, "Sou cliente, meu e-mail é teste@contask.local")
    _responder_fila()
    codigo = re.search(r"\b(\d{6})\b", codigos[-1]).group(1)
    llm.turnos = [[("ferramentas", [("confirmar_codigo", {"codigo": codigo})]), ("texto", "Pronto, confirmado!")]]
    _aviso(adm, tel, codigo)
    _responder_fila()
    assert "usuário" in llm.resultados[-1]["ok"]


def test_emissao_pelo_whatsapp_com_resumo_sim_e_pdf(cliente, adm, llm, zap, monkeypatch, sefin):
    from app.core import whatsapp
    from tests.test_assistente import _ligar
    from tests.test_emissor_motor import _pronta
    from tests.test_empresas import CLIENTE
    pdfs = []
    monkeypatch.setattr(whatsapp, "enviar_midia", lambda para, conteudo, nome, mime, legenda="": pdfs.append((nome, conteudo[:4], legenda)) or "WAP")
    e, s = _pronta(cliente)
    # Sem verificar o número, as ferramentas de nota não aparecem
    _aviso(adm, TEL, "oi")
    _responder_fila()
    assert "Notas pelo WhatsApp" not in llm.sistemas[-1] or "indisponíveis" in llm.sistemas[-1]
    _verificar(adm, llm, monkeypatch)
    # Assistente desligado na conta: continua indisponível
    _aviso(adm, TEL, "quero emitir uma nota")
    _responder_fila()
    assert "Notas pelo WhatsApp: indisponíveis" in llm.sistemas[-1]
    _ligar(cliente)
    preparo = ("ferramentas", [("preparar_nota", {"cnpj_prestador": e["cnpj"], "valor": 150.5, "tomador_documento": CLIENTE,
                                                  "tomador_nome": "Tomador Teste Ltda"})])
    llm.turnos = [[preparo, ("ferramentas", [("emitir_nota", {})]), ("texto", "Confere o resumo e me responde sim?")]]
    _aviso(adm, TEL, "Emite uma nota de 150,50 para o Tomador Teste")
    _responder_fila()
    assert "Sua única função" not in llm.sistemas[-1] and "Configurar empresas" in llm.sistemas[-1] and "Notas fiscais pelo WhatsApp" in llm.sistemas[-1]
    assert "confirmação" in llm.resultados[-1]["erro"] and sefin.recebidas == []  # sem o "sim", não emite
    para_ele = [t for n, t in zap if n == TEL]
    assert "R$ 150,50" in para_ele[-2] and para_ele[-1] == "Confere o resumo e me responde sim?"  # resumo antes
    # "sim, mas..." não vale
    llm.turnos = [[("ferramentas", [("emitir_nota", {})]), ("texto", "Ok, ajusto.")]]
    _aviso(adm, TEL, "sim, mas muda o valor")
    _responder_fila()
    assert "confirmação" in llm.resultados[-1]["erro"] and sefin.recebidas == []
    llm.turnos = [[preparo, ("texto", "Confere de novo?")]]
    _aviso(adm, TEL, "deixa 150,50 mesmo")
    _responder_fila()
    llm.turnos = [[("ferramentas", [("emitir_nota", {})]), ("texto", "Nota emitida!")]]
    _aviso(adm, TEL, "Sim")
    _responder_fila()
    assert llm.resultados[-1]["situacao"] == "autorizada" and len(sefin.recebidas) == 1
    assert pdfs and pdfs[-1][0].startswith("NFSe_") and pdfs[-1][1] == b"%PDF"
    # Tudo fica na conversa do usuário no assistente, com auditoria
    from app.core.db import nova_sessao
    from app.models import AtContato, IaAuditoria, IaConversa, IaMensagem
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        conv = db.get(IaConversa, c.ia_conversa_id)
        assert conv.canal == "whatsapp" and conv.usuario_id == c.usuario_id
        textos = [m.texto for m in db.query(IaMensagem).filter_by(conversa_id=conv.id, papel="usuario")]
        assert textos[-1] == "Sim" and not any(t.isdigit() for t in textos)  # o código não entra
        assert db.query(IaAuditoria).filter_by(ferramenta="emitir_nota").count() == 3
        nota_id = llm.resultados[-1]["nota_id"]
        from app.models import AtMensagem, agora
        for m in db.query(AtMensagem).filter_by(contato_id=c.id, origem="nota"):
            m.criado_em = agora() - timedelta(hours=3)  # o PDF da emissão saiu há mais tempo
        db.commit()
    assert "autorizada" in pdfs[-1][2]
    # Nota usada como base: vai uma vez, dizendo que é só para conferir, mesmo consultada em duas respostas
    antes = len(pdfs)
    for pedido in ("Faz uma igual a essa última", "O tomador é outro"):
        llm.turnos = [[("ferramentas", [("ver_nota", {"nota_id": nota_id})]), ("texto", "Vou repetir essa nota.")]]
        _aviso(adm, TEL, pedido)
        _responder_fila()
    base = pdfs[antes:]
    assert len(base) == 1 and "Só para conferir" in base[0][2] and "autorizada" not in base[0][2]
    # Cancelamento confirmado: a nota volta em PDF, como cancelada
    llm.turnos = [[("ferramentas", [("preparar_cancelamento", {"nota_id": nota_id, "motivo": "1",
                                                               "justificativa": "Valor informado errado na nota"})]),
                   ("texto", "Confere o cancelamento e responde sim?")]]
    _aviso(adm, TEL, "Cancela essa nota")
    _responder_fila()
    antes = len(pdfs)
    llm.turnos = [[("ferramentas", [("cancelar_nota", {})]), ("texto", "Cancelada!")]]
    _aviso(adm, TEL, "Sim")
    _responder_fila()
    assert llm.resultados[-1]["situacao"] == "cancelada", llm.resultados[-1]
    cancelada = pdfs[antes:]
    assert len(cancelada) == 1 and cancelada[0][1] == b"%PDF" and "cancelada" in cancelada[0][2]


def test_numero_so_do_cadastro_nao_emite(adm, llm, zap):
    """Número ligado à conta só pelo telefone do lead (sem o código do e-mail) não ganha as ferramentas de nota."""
    from app.atendimento import notas
    from app.core.db import nova_sessao
    from app.models import AtContato, Escritorio
    _aviso(adm, TEL, "oi")
    _responder_fila()
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        c.escritorio_id = db.query(Escritorio).first().id
        db.commit()
        assert "código" in notas.motivo(db, c) and notas.abrir(db, c) is None


# --- playbook comercial: base, cadência, agenda e funil ---------------------------------------------

def _lead_do_site(tel="61977776666", **extra):
    from app.core.db import nova_sessao
    from app.models import Lead
    with nova_sessao() as db:
        lead = Lead(nome="Contábil Estrela", segmento="contabilidade", email="estrela@exemplo.com", telefone=tel,
                    origem="/30-dias-gratis/?utm_source=instagram", resultado="oferta", email_status="sem_envio",
                    contato="Rita", **extra)
        db.add(lead)
        db.commit()
        return lead.id


def test_lead_do_site_vira_contato_com_primeiro_contato_para_aprovar(adm, llm, zap):
    from app.atendimento import cadencia
    from app.core.db import nova_sessao
    from app.models import AtContato, AtFollowup
    _lead_do_site()
    llm.turnos = [[("texto", "Oi, Rita! Aqui é a Luiza, do Contask NF. Ficou alguma dúvida?")]]
    with nova_sessao() as db:
        r = cadencia.rodar(db)
        assert r["sincronizados"] == 1 and r["primeiro_contato"] == 1
        c = db.query(AtContato).filter_by(telefone="5561977776666").one()
        assert c.origem == "site" and c.como_conheceu == "instagram" and c.nome == "Rita"
        f = db.query(AtFollowup).filter_by(contato_id=c.id).one()
        assert f.situacao == "sugerido" and f.origem == "cadencia" and "Rita" in f.texto  # espera aprovação
        # uma vez só: nem contato repetido nem segundo primeiro contato
        assert cadencia.rodar(db) == {"sincronizados": 0, "primeiro_contato": 0, "leads": 0, "marcos": 0}
    assert zap == []  # nada saiu sem aprovação


def test_cadencia_de_lead_d1_d3_d7_e_frio(adm, llm, zap):
    from app.atendimento import cadencia
    from app.core.db import nova_sessao
    from app.models import AtContato, AtFollowup, agora
    _aviso(adm, TEL, "oi")
    _responder_fila()
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        assert db.get(type(c), c.id).etapa == "conversando"
        c.ultima_saida_em = agora() - timedelta(hours=20)
        c.ultima_entrada_em = agora() - timedelta(hours=21)
        db.commit()
        assert cadencia.leads(db) == 0  # ainda não fez 1 dia
        c.ultima_saida_em = agora() - timedelta(days=1, hours=1)
        c.ultima_entrada_em = agora() - timedelta(days=1, hours=2)
        db.commit()
        assert cadencia.leads(db) == 1
        # sem resposta depois das 3 retomadas: frio
        db.query(AtFollowup).update({"situacao": "enviado"})
        c.followups_seguidos, c.ultima_saida_em, c.ultima_entrada_em = 3, agora() - timedelta(days=9), agora() - timedelta(days=10)
        db.commit()
        assert cadencia.leads(db) == 0 and db.get(AtContato, c.id).etapa == "frio"


def test_marcos_do_teste_e_ativacao(adm, llm, zap):
    from app.atendimento import cadencia
    from app.core.db import nova_sessao
    from app.models import AtContato, AtFollowup, Escritorio, agora
    with nova_sessao() as db:
        esc = db.query(Escritorio).first()
        esc.situacao, esc.criado_em = "teste", agora() - timedelta(days=7, hours=2)
        esc.teste_ate = (agora() + timedelta(days=23)).date()
        c = AtContato(telefone="5561966665555", nome="Bia", escritorio_id=esc.id, etapa="teste", origem="site",
                      optout=False, precisa_humano=False, followups_seguidos=0)
        db.add(c)
        db.commit()
        assert cadencia.marcos_do_teste(db) == 1  # D+7 (o D+1, que já passou, não sai atrasado)
        f = db.query(AtFollowup).filter_by(contato_id=c.id).one()
        assert "D+7" in f.motivo and set(c.pendente["marcos"]) == {"d1", "d2", "d4", "d7"}  # os passados ficam marcados (D+2 e D+4 só para quem travou)
        assert cadencia.marcos_do_teste(db) == 0
        # uso do monitoramento no contexto
        from app.atendimento import base
        u = base.uso_da_conta(db, esc.id)
        assert u["ativada"] is False and "ainda não ativou" in base.texto_uso(u)
        assert base.proximo_passo(u)


def test_registrar_lead_guarda_qualificacao_e_escritorio_grande(adm, llm, zap):
    from app.core.db import nova_sessao
    from app.models import AtContato
    llm.turnos = [[("ferramentas", [("registrar_lead", {"perfil": "escritorio", "porte": "80 clientes", "volume_mes": 300,
                                                        "dor": "perde tempo baixando nota", "municipio": "Brasília/DF",
                                                        "como_conheceu": "Instagram", "etapa": "qualificado"})]),
                   ("texto", "Entendi!")]]
    _aviso(adm, TEL, "somos um escritório com 80 clientes")
    _responder_fila()
    assert "chamar_humano" in llm.resultados[-1]["ok"]  # 80 >= 50: passa para a equipe depois do convite
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        assert (c.perfil, c.volume_mes, c.municipio, c.etapa) == ("escritorio", 300, "Brasília/DF", "qualificado")
    d = adm.get(f"/api/admin/atendimento/contatos/{c.id}").json()
    assert d["contato"]["qualificacao"]["dor"] == "perde tempo baixando nota"
    # a equipe edita a qualificação pelo painel
    r = adm.put(f"/api/admin/atendimento/contatos/{c.id}", json={"perfil": "pj", "volume_mes": 10})
    assert r.status_code == 200 and r.json()["qualificacao"]["perfil"] == "pj"
    assert adm.put(f"/api/admin/atendimento/contatos/{c.id}", json={"perfil": "xx"}).status_code == 422
    funil = adm.get("/api/admin/atendimento/painel").json()["funil"]["canais"]
    assert funil[0]["canal"] == "total" and funil[0]["qualificados"] == 1


def test_retorno_combinado_entra_na_agenda_e_no_ics(adm, llm, zap):
    from datetime import datetime
    from app.core.escritorios import BRASILIA
    quando = (datetime.now(BRASILIA) + timedelta(days=2)).replace(hour=10, minute=30)
    llm.turnos = [[("ferramentas", [("agendar_followup", {"quando": f"{quando:%d/%m/%Y %H:%M}", "motivo": "pediu para quinta",
                                                          "mensagem": "Oi! Combinamos de fazer o cadastro juntos hoje."})]),
                   ("texto", "Combinado!")]]
    _aviso(adm, TEL, "me chama depois de amanhã às 10h30")
    _responder_fila()
    assert "Retomada agendada para" in llm.resultados[-1]["ok"]
    ag = adm.get("/api/admin/atendimento/agenda").json()
    ev = [e for e in ag["eventos"] if e["tipo"] == "combinado"]
    assert len(ev) == 1 and "pediu para quinta" in ev[0]["detalhe"] and ag["link_criado"] is False
    # o link .ics: público só com o token certo
    url = adm.post("/api/admin/atendimento/agenda/link").json()["url"]
    caminho = url[url.index("/api/publico"):]
    r = adm.get(caminho)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "BEGIN:VEVENT" in r.text and "Retorno combinado" in r.text and "\r\n" in r.text
    assert adm.get("/api/publico/atendimento/agenda.ics?token=errado").status_code == 404
    novo = adm.post("/api/admin/atendimento/agenda/link?novo=true").json()["url"]
    assert novo != url and adm.get(caminho).status_code == 404  # o link antigo parou


def test_notas_no_whatsapp_seguem_as_instrucoes_do_assistente():
    """Toda regra do Assistente de Emissão chega à Luiza; sai só o que limita o assunto da conversa."""
    from app.assistente import instrucao
    from app.atendimento import notas
    texto = notas.instrucao_notas()
    fora = [x for x in instrucao.SISTEMA.split("\n") if x.strip() and x not in texto]
    assert len(fora) == 3, fora  # o primeiro parágrafo e as duas regras de escopo
    assert all(notas._fora(x) for x in fora)
    assert "consulta_tributaria" in texto and "Na emissão, use os serviços já cadastrados" in texto
    assert "Estilo" in texto and instrucao.VERSAO in texto


def test_conectar_o_whatsapp_pelo_perfil(adm, llm, zap, monkeypatch):
    """Meu perfil > WhatsApp: código de uso único, mensagem CONECTAR do próprio celular, aviso por e-mail, um número por usuário."""
    from app.atendimento import vinculo
    from app.core import email as correio
    from app.core import whatsapp
    from app.core.db import nova_sessao
    from app.models import AtContato
    avisos = []
    monkeypatch.setattr(correio, "configurado", lambda: True)
    monkeypatch.setattr(correio, "enviar", lambda para, assunto, texto, html=None: avisos.append((para, assunto)))
    monkeypatch.setattr(whatsapp, "perfil", lambda: {"numero": "5561900001111", "nome": "Contask"})
    monkeypatch.setattr(vinculo, "_numero_cache", (0.0, None))
    s = adm.get("/api/perfil/whatsapp").json()
    assert s["disponivel"] and s["numero_contask"] == "5561900001111" and s["conectado"] is None
    r = adm.post("/api/perfil/whatsapp/codigo").json()
    assert r["link"] == f"https://wa.me/5561900001111?text=CONECTAR%20{r['codigo']}" and len(r["codigo"]) == 6
    # código errado: não liga, não chama a IA
    _aviso(adm, TEL, "CONECTAR 000000" if r["codigo"] != "000000" else "CONECTAR 111111")
    assert "não vale mais" in zap[-1][1] and not llm.sistemas
    _aviso(adm, TEL, f"conectar {r['codigo']}")
    assert zap[-1][0] == TEL and "Seu WhatsApp está conectado" in zap[-1][1] and not llm.sistemas
    assert avisos and avisos[-1][1] == "Seu WhatsApp foi conectado ao Contask NF"
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        assert c.usuario_id and c.vinculado_em and c.pendente["notas_desde"]
    s = adm.get("/api/perfil/whatsapp").json()
    assert s["conectado"]["telefone"] == TEL
    # o código serve uma vez
    _aviso(adm, "5561955554444", f"CONECTAR {r['codigo']}")
    assert "não vale mais" in zap[-1][1]
    # um número por usuário: conectar outro desliga o primeiro
    r2 = adm.post("/api/perfil/whatsapp/codigo").json()
    _aviso(adm, "5561955554444", f"CONECTAR {r2['codigo']}")
    with nova_sessao() as db:
        assert db.query(AtContato).filter_by(telefone=TEL).one().usuario_id is None
        assert db.query(AtContato).filter_by(telefone="5561955554444").one().usuario_id
    # tentativas erradas demais no mesmo número
    for _ in range(6):
        _aviso(adm, "5561933332222", "CONECTAR 123450")
    assert "Muitas tentativas" in zap[-1][1]
    assert adm.delete("/api/perfil/whatsapp").status_code == 204
    assert adm.get("/api/perfil/whatsapp").json()["conectado"] is None
    # sem o WhatsApp do Contask ligado, não gera código
    monkeypatch.setattr(whatsapp, "ligado", lambda: False)
    monkeypatch.setattr(vinculo, "_numero_cache", (0.0, None))
    assert adm.post("/api/perfil/whatsapp/codigo").status_code == 409


def test_recupera_mensagens_que_o_aviso_nao_trouxe(adm, llm, zap, monkeypatch):
    """A Evolution guardou mensagens que não chegaram pelo aviso (sistema reiniciando): a conferência grava todas,
    inclusive as do número da equipe e as respostas dadas pelo celular do Contask, e a Luiza só responde quem ficou
    sem resposta."""
    import time as _t
    from app.atendimento import recebimento
    from app.core import whatsapp
    from app.core.db import nova_sessao
    from app.models import AtContato, AtMensagem
    agora_s = int(_t.time())

    def msg(tel, texto, ts, de_mim=False, wa=None, lid=False):
        chave = {"remoteJid": f"{tel}@s.whatsapp.net", "fromMe": de_mim, "id": wa}
        if lid:
            chave.update(remoteJid="99887766@lid", remoteJidAlt=f"{tel}@s.whatsapp.net")
        return {"key": chave, "pushName": "Ana", "message": {"conversation": texto}, "messageTimestamp": ts}

    guardadas = [
        msg("5561911112222", "Oi, alguém aí?", agora_s - 600, wa="R1", lid=True),        # sem resposta: a Luiza responde
        msg("5561988887777", "Teste da equipe", agora_s - 500, wa="R2"),                 # número da equipe: entra
        msg("5561933334444", "Quero um orçamento", agora_s - 400, wa="R3"),
        msg("5561933334444", "Oi! Aqui é a Heidy, já te mando", agora_s - 300, de_mim=True, wa="R4"),  # equipe pelo celular
        msg("5561955556666", "Antiga", agora_s - 20 * 3600, wa="R5"),                    # fora da janela
    ]
    monkeypatch.setattr(whatsapp, "recentes", lambda desde: [m for m in guardadas if m["messageTimestamp"] >= desde.timestamp()])
    with nova_sessao() as db:
        assert recebimento.recuperar_perdidas(db) == 4
        assert recebimento.recuperar_perdidas(db) == 0  # a segunda conferência não duplica
        por_tel = {c.telefone: c for c in db.query(AtContato).all()}
        assert "5561955556666" not in por_tel
        assert por_tel["5561911112222"].responder_em is not None
        assert por_tel["5561988887777"].responder_em is not None
        humano = por_tel["5561933334444"]
        assert humano.responder_em is None and humano.pausada_ate is not None  # a equipe já respondeu: a Luiza espera
        autores = [m.autor for m in db.query(AtMensagem).filter_by(contato_id=humano.id).order_by(AtMensagem.criado_em)]
        assert autores == ["contato", "humano"]


def test_followup_apresenta_a_luiza_sem_assistente_virtual():
    from app.atendimento.apresentacao import corrigir
    assert corrigir("Oi! Sou a Luiza, assistente virtual do Contask NF. Vi que você criou sua conta") == \
        "Oi! Sou a Luiza, do Contask NF. Vi que você criou sua conta"
    assert corrigir("Aqui é a Luiza, sua assistente virtual da equipe do Contask NF.") == \
        "Aqui é a Luiza, da equipe do Contask NF."
    assert corrigir("Oi! Eu sou a assistente virtual do Contask NF, tudo bem?") == "Oi! Eu sou a Luiza, do Contask NF, tudo bem?"
    # a função "assistente de IA" do sistema, citada na mensagem, fica como está
    texto = "Que tal pedir a nota pelo assistente de IA do Contask? Aqui é a Luiza, da equipe do Contask NF."
    assert corrigir(texto) == texto


def test_conta_de_empresa_conta_a_propria_empresa_no_uso(adm, llm, zap):
    """Conta de empresa: a própria empresa (marcada is_contabilidade) conta, e a Luiza não pede cadastro de clientes."""
    from app.atendimento import base
    from app.core.db import nova_sessao
    from app.models import Empresa, Escritorio
    with nova_sessao() as db:
        esc = db.query(Escritorio).first()
        esc.tipo = "empresa"
        db.query(Empresa).filter(Empresa.escritorio_id == esc.id).delete()
        db.add(Empresa(escritorio_id=esc.id, cnpj="11222333000181", razao_social="Própria", is_contabilidade=True, ativa=True))
        db.commit()
        u = base.uso_da_conta(db, esc.id)
        assert u["empresas"] == 1
        t = base.texto_uso(u)
        assert "empresa própria cadastrada" in t and "cliente(s) cadastrada(s)" not in t
        assert "empresa" not in base.proximo_passo(u) or "cliente" not in base.proximo_passo(u)
        assert "cadastrar" not in base.proximo_passo(u) or "certificado" in base.proximo_passo(u)


def test_proximo_horario_da_fila():
    from datetime import datetime
    from types import SimpleNamespace
    from app.atendimento import configuracao
    from app.core import escritorios as regras
    c = SimpleNamespace(hora_inicio=8, hora_fim=18, so_dias_uteis=True)
    br = regras.BRASILIA
    assert configuracao.proximo_horario(c, datetime(2026, 12, 29, 19, 10, tzinfo=br)) == datetime(2026, 12, 30, 8, 0, tzinfo=br)
    assert configuracao.proximo_horario(c, datetime(2026, 12, 29, 7, 0, tzinfo=br)) == datetime(2026, 12, 29, 8, 0, tzinfo=br)
    # sexta à noite: segunda às 8h
    assert configuracao.proximo_horario(c, datetime(2027, 1, 1, 19, 0, tzinfo=br)) == datetime(2027, 1, 4, 8, 0, tzinfo=br)
    agora = datetime(2026, 12, 29, 10, 0, tzinfo=br)
    assert configuracao.proximo_horario(c, agora) == agora
