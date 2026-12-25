"""Teste grátis de 14 dias: segunda etapa do formulário, clique do anúncio, pesquisa do 7º dia (20% por 3 meses),
marcos da cadência contados do fim do teste e follow-ups com a IA (lote e resgate)."""
import json
from datetime import date, timedelta

from app.core import escritorios
from app.core.db import nova_sessao
from app.models import Escritorio, Lead
from tests.test_atendimento import adm, llm, zap  # noqa: F401 (fixtures)
from tests.test_leads import PEDIDO, SITE, _senha, site  # noqa: F401 (fixture)


def _pedir(cliente, **extra):
    cliente.cookies.clear()
    return cliente.post("/api/publico/teste", json={**PEDIDO, **extra}, headers={"Origin": SITE})


def test_formulario_em_duas_etapas_e_clique_do_anuncio(site, cliente):
    r = _pedir(cliente, clique="gclid=Abc-123_x")
    assert r.status_code == 201, r.text
    corpo = r.json()
    assert corpo["perfil"] == "contador" and len(corpo["chave"]) > 20
    assert date.fromisoformat(corpo["teste_ate"]) == escritorios.hoje() + timedelta(days=13)
    respostas = {"empresas": "21_50", "certificado": "ainda_nao", "dor": "emitir", "sistema": "inventado",
                 "como_conheceu": "instagram", "regime": "mei"}  # opção que não existe e pergunta de outro perfil saem
    assert cliente.post("/api/publico/teste/qualificacao", json={"chave": "x" * 30, "respostas": respostas}).status_code == 404
    r = cliente.post("/api/publico/teste/qualificacao", json={"chave": corpo["chave"], "respostas": respostas})
    assert r.status_code == 200, r.text
    with nova_sessao() as db:
        lead = db.query(Lead).one()
        assert lead.clique == "gclid=Abc-123_x"
        assert lead.qualificacao["respostas"] == {"empresas": "21_50", "certificado": "ainda_nao", "dor": "emitir"}
        assert lead.qualificacao["como_conheceu"] == "instagram"
        assert lead.qualificacao_chave != corpo["chave"]  # só o hash fica no banco
        from app.atendimento import base
        from app.models import AtContato
        base.sincronizar(db)
        db.commit()
        c = db.query(AtContato).one()
        assert c.porte == "21 a 50 empresas" and c.dor == "emitir as notas dos clientes" and c.como_conheceu == "google"  # a utm vale mais que a resposta
        assert "Formulário do teste" in c.observacoes and "ainda não tem" in c.observacoes


def test_clique_com_caracteres_estranhos_nao_e_guardado(site, cliente):
    assert _pedir(cliente, clique="gclid=<script>").status_code == 201
    with nova_sessao() as db:
        assert db.query(Lead).one().clique is None


def _entrar_no_teste(site, cliente) -> int:
    assert _pedir(cliente).status_code == 201
    senha = _senha(site[-1]["texto"])
    cliente.post("/api/auth/entrar", json={"email": PEDIDO["email"].lower(), "senha": senha})
    assert cliente.post("/api/auth/senha", json={"senha_atual": senha, "senha_nova": "Outra-Senha-2026"}).status_code == 200
    return cliente.get("/api/auth/eu").json()["escritorio"]["id"]


def test_pesquisa_do_setimo_dia_da_20_por_cento_por_3_meses(site, cliente):
    from app import pesquisa_teste
    from app.models import DescontoAssinatura, agora
    from app.pagamento import oferta
    esc_id = _entrar_no_teste(site, cliente)
    assert cliente.get("/api/uso/pesquisa-teste").json() == {"mostrar": False}  # antes do 7º dia
    with nova_sessao() as db:
        db.get(Escritorio, esc_id).criado_em = agora() - timedelta(days=7, hours=1)
        db.commit()
        assert len(pesquisa_teste.convites(db)) == 1  # e-mail do 7º dia
    p = cliente.get("/api/uso/pesquisa-teste").json()
    assert p["mostrar"] and p["percentual"] == 20 and p["meses"] == 3
    assert cliente.get("/api/uso/pesquisa").json() == {"mostrar": False}  # a de 90 dias não aparece no teste
    base = {"nps": 9, "pretende": "talvez", "motivo": "preco", "gostou": ["emissor", "nao_existe"], "facilidade": 4}
    r = cliente.post("/api/uso/pesquisa-teste", json=base)
    assert r.status_code == 422  # sem dificuldade, melhoria nem função nova não vale o desconto
    r = cliente.post("/api/uso/pesquisa-teste", json=base | {"nova_funcao": "Emitir NF-e de produto"})
    assert r.status_code == 201, r.text
    assert r.json()["desconto"] == "dado" and "20%" in r.json()["mensagem"]
    assert cliente.post("/api/uso/pesquisa-teste", json=base | {"melhorias": "x"}).status_code == 409
    assert cliente.get("/api/uso/pesquisa-teste").json() == {"mostrar": False}
    with nova_sessao() as db:
        d = db.get(DescontoAssinatura, esc_id)
        assert (d.tipo, float(d.valor), d.meses) == ("percentual", 20.0, 3)
        esc = db.get(Escritorio, esc_id)
        assert oferta.vigente(db, esc) is None  # o desconto da pesquisa substitui os 30% do fim do teste
        assert pesquisa_teste.convites(db) == []
        linha = pesquisa_teste.linha_da_conta(db, esc_id)
        assert "nota 9/10" in linha and "Emissor de NFS-e" in linha and "NF-e de produto" in linha


def test_pesquisa_adiada_volta_depois_e_nao_soma_com_outro_desconto(site, cliente):
    from decimal import Decimal
    from app.models import DescontoAssinatura, PesquisaTeste, agora
    esc_id = _entrar_no_teste(site, cliente)
    with nova_sessao() as db:
        db.get(Escritorio, esc_id).criado_em = agora() - timedelta(days=8)
        db.add(DescontoAssinatura(escritorio_id=esc_id, tipo="percentual", valor=Decimal("10"), meses=6, motivo="equipe"))
        db.commit()
    assert cliente.post("/api/uso/pesquisa-teste", json={"adiada": True}).status_code == 201
    assert cliente.get("/api/uso/pesquisa-teste").json() == {"mostrar": False}
    with nova_sessao() as db:
        db.query(PesquisaTeste).update({"momento": agora() - timedelta(days=3)})
        db.commit()
    assert cliente.get("/api/uso/pesquisa-teste").json()["mostrar"]
    r = cliente.post("/api/uso/pesquisa-teste", json={"nps": 6, "pretende": "nao", "dificuldade": "certificado"})
    assert r.json()["desconto"] == "ja_tinha"
    with nova_sessao() as db:
        assert float(db.get(DescontoAssinatura, esc_id).valor) == 10.0


def test_marcos_contados_do_fim_valem_para_14_e_30_dias():
    from app.atendimento import cadencia
    from app.models import agora
    esc = Escritorio(nome="X", criado_em=agora())
    hoje = agora().astimezone(escritorios.BRASILIA).date()
    esc.teste_ate = hoje + timedelta(days=13)
    chaves = [k for _, k, _ in cadencia.marcos_da_conta(esc)]
    assert chaves == ["d1", "d2", "d4", "d7", "faltam4", "ultimo"]  # 14 dias: sem o "faltam 10"
    esc.teste_ate = hoje + timedelta(days=29)
    chaves = [k for _, k, _ in cadencia.marcos_da_conta(esc)]
    assert chaves == ["d1", "d2", "d4", "d7", "faltam10", "faltam4", "ultimo"]
    assert cadencia.APELIDOS == {"d20": "faltam10", "d27": "faltam4"}  # marcos antigos já enviados contam


def test_aprovacao_em_lote_e_sugestoes_com_a_ia(adm, llm, zap):
    from app.atendimento import sugestoes
    from app.models import AtContato, AtFollowup, agora
    with nova_sessao() as db:
        esc = db.query(Escritorio).first()
        esc.situacao, esc.criado_em = "teste", agora() - timedelta(days=40)
        esc.teste_ate = (agora() - timedelta(days=10)).date()  # teste antigo, nunca contatado: resgate
        c = AtContato(telefone="5561955554444", nome="Rui", escritorio_id=esc.id, etapa="teste", origem="site",
                      optout=False, precisa_humano=False, followups_seguidos=0)
        db.add(c)
        db.commit()
        cid = c.id
    llm.turnos.append([("texto", json.dumps({"enviar": True, "motivo": "teste antigo", "dias": 0,
                                              "mensagem": "Oi, Rui! Aqui é a Luiza, da equipe do Contask NF."}))])
    with nova_sessao() as db:
        r = sugestoes.atualizar(db)
    assert r["criados"] == 1
    sistema = llm.sistemas[-1]
    assert "da equipe do Contask NF" in sistema and "Teste até" in llm.historicos[-1][0][1]
    with nova_sessao() as db:
        f = db.query(AtFollowup).filter_by(contato_id=cid, situacao="sugerido").one()
        assert f.origem == "resgate" and f.motivo.startswith("Resgate: ")
        outra = AtFollowup(contato_id=cid, quando=agora(), motivo="x", texto="y", origem="equipe", situacao="sugerido")
        db.add(outra)
        db.commit()
        ids = [f.id, outra.id]
    r = adm.post("/api/admin/atendimento/followups/lote", json={"ids": ids[:1], "acao": "aprovar"})
    assert r.status_code == 200 and r.json() == {"feitos": 1, "ignorados": 0}
    r = adm.post("/api/admin/atendimento/followups/lote", json={"ids": ids, "acao": "descartar"})
    assert r.json()["feitos"] >= 1
    with nova_sessao() as db:
        assert db.get(AtFollowup, ids[1]).situacao == "descartado"
    assert adm.get("/api/admin/atendimento/followups/sugestoes-ia").status_code == 200


def test_luiza_se_apresenta_como_da_equipe():
    from app.atendimento import cadencia, prompt
    assert cadencia.APRESENTACAO == "Aqui é a {nome}, da equipe do Contask NF"
    p = prompt.luiza("Luiza", None, None, "")
    assert "Aqui é a Luiza, da equipe do Contask NF" in p and "Não se apresente como assistente virtual" in p
    assert "Nunca diga que é humana" in p  # perguntada diretamente, não nega ser IA


def test_base_de_conhecimento_da_equipe_entra_no_prompt(adm, llm, zap):
    from app.atendimento import prompt
    cfg = adm.get("/api/admin/atendimento/config").json()
    assert "Segurança" in cfg["base_arquivo"] and cfg["base_extra"] == ""
    assert "14 dias" in cfg["playbook_padrao"] and "30 dias" not in cfg["playbook_padrao"]
    for k in ("provedores", "esforcos", "whatsapp", "versao_instrucao", "ia_pronta", "playbook_padrao", "ultimo_gestor_em",
              "base_arquivo"):
        cfg.pop(k, None)
    cfg["base_extra"] = "Pergunta: emitem NF-e de produto?\nResposta: ainda não, só NFS-e."
    assert adm.put("/api/admin/atendimento/config", json=cfg).status_code == 200
    assert adm.get("/api/admin/atendimento/config").json()["base_extra"].startswith("Pergunta: emitem")
    p = prompt.luiza("Luiza", None, None, "", cfg["base_extra"])
    assert "Perguntas e respostas da equipe" in p and "só NFS-e" in p
    assert "Perguntas e respostas da equipe" not in prompt.luiza("Luiza", None, None, "")


def test_comunicado_encadeado_video_e_texto(adm, zap, monkeypatch):
    """Comunicado com vídeo: o vídeo sai antes do texto, com pausa curta; o arquivo some no fim do envio."""
    from app.atendimento import envio
    from app.core import whatsapp
    midias = []
    monkeypatch.setattr(whatsapp, "enviar_midia", lambda para, conteudo, nome, mime, legenda="":
                        midias.append((whatsapp.numero(para), nome, mime, legenda)) or "WAV1")
    monkeypatch.setattr(envio, "PAUSA_ENCADEAMENTO_S", (0, 0))
    lid = adm.post("/api/admin/atendimento/listas", json={"nome": "Natal"}).json()["id"]
    adm.post(f"/api/admin/atendimento/listas/{lid}/contatos", json={"texto": "Ana;61991110001"})
    c = adm.post("/api/admin/atendimento/comunicados", json={"titulo": "Natal", "texto": "Oi, {nome}! Feliz Natal.",
                                                             "publico": "lista", "lista_id": lid, "enviar": False}).json()
    assert c["situacao"] == "rascunho"
    # Tipo errado e arquivo grande são recusados
    assert adm.post(f"/api/admin/atendimento/comunicados/{c['id']}/midia",
                    files={"arquivo": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 422
    r = adm.post(f"/api/admin/atendimento/comunicados/{c['id']}/midia", files={"arquivo": ("natal.mp4", b"\x00\x00video", "video/mp4")})
    assert r.status_code == 200 and r.json()["midia_nome"] == "natal.mp4"
    arq = envio.pasta_comunicados() / str(c["id"])
    assert arq.is_file()
    assert adm.post(f"/api/admin/atendimento/comunicados/{c['id']}/enviar").json()["total"] == 1
    with nova_sessao() as db:
        envio.processar_fila(db, forcar=True)
    assert midias == [("5561991110001", "natal.mp4", "video/mp4", "")]
    assert zap[-1] == ("5561991110001", "Oi, Ana! Feliz Natal.")
    assert adm.get("/api/admin/atendimento/comunicados").json()["comunicados"][0]["situacao"] == "enviado"
    assert not arq.exists()  # o vídeo não fica guardado depois do envio
    # Depois de enviado, não dá para trocar o arquivo
    assert adm.post(f"/api/admin/atendimento/comunicados/{c['id']}/midia",
                    files={"arquivo": ("n.mp4", b"v", "video/mp4")}).status_code == 409


def test_comunicado_de_teste_vai_so_para_a_equipe(adm, zap, monkeypatch):
    from app.core import whatsapp
    midias = []
    monkeypatch.setattr(whatsapp, "enviar_midia", lambda para, conteudo, nome, mime, legenda="": midias.append(nome) or "WAV2")
    cfg = adm.get("/api/admin/atendimento/config").json()
    for k in ("provedores", "esforcos", "whatsapp", "versao_instrucao", "ia_pronta", "playbook_padrao", "ultimo_gestor_em",
              "base_arquivo"):
        cfg.pop(k, None)
    cfg["equipe_whatsapp"] = ["61999990000"]
    assert adm.put("/api/admin/atendimento/config", json=cfg).status_code == 200
    r = adm.post("/api/admin/atendimento/comunicados/teste", data={"texto": "Feliz Natal!"},
                 files={"arquivo": ("natal.mp4", b"video", "video/mp4")})
    assert r.status_code == 200 and r.json()["enviados"] == 1
    assert midias == ["natal.mp4"] and zap[-1] == ("5561999990000", "Feliz Natal!")


def test_publico_clientes_e_testes(adm):
    assert adm.get("/api/admin/atendimento/comunicados/publico?publico=contas").status_code == 200
