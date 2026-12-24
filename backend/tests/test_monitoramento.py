"""Monitoramento do uso: coleta (eventos, gravação, pesquisa, suporte) e o painel do administrador."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import nova_sessao
from app.models import Gravacao, UsoEvento, Usuario

SESSAO = "aba-teste-0001"


def _lote(*eventos, sessao=SESSAO):
    return {"sessao": sessao, "eventos": list(eventos)}


def _cliente_ana(app_teste, cliente):
    """teste@contask.local vira admin; Ana (outro escritório, usuária comum) entra num cliente próprio."""
    from app.tools import usuarios
    from tests.conftest import entrar_admin; entrar_admin(cliente)
    r = cliente.post("/api/admin/escritorios", json={"nome": "Contábil Silva", "email": "ana@silva.com", "nome_usuario": "Ana"})
    assert r.status_code == 201, r.text
    senha = r.json()["senha_inicial"]
    with nova_sessao() as db:
        u = db.scalar(select(Usuario).where(Usuario.email == "ana@silva.com"))
        u.trocar_senha = False
        db.commit()
    ana = TestClient(app_teste, base_url="http://127.0.0.1:8765")
    assert ana.post("/api/auth/entrar", json={"email": "ana@silva.com", "senha": senha}).status_code == 200
    return ana


def test_eventos_normalizados_e_limpos(cliente):
    r = cliente.post("/api/uso/eventos", json=_lote(
        {"tipo": "pagina", "nome": "/empresas/123?aba=2"},
        {"tipo": "clique", "nome": "/empresas/123", "dados": {"x": 1.7, "y": 300, "w": 1280, "h": 2000, "alvo": "Salvar",
                                                             "cnpj": "11222333000181"}},
        {"tipo": "tempo", "nome": "/empresas/123", "dados": {"s": 15}},
        {"tipo": "hackear", "nome": "x"},
    ))
    assert r.status_code == 204
    with nova_sessao() as db:
        evs = list(db.scalars(select(UsoEvento).where(UsoEvento.sessao == SESSAO).order_by(UsoEvento.id)))
    assert [e.tipo for e in evs] == ["pagina", "clique", "tempo"]
    assert evs[0].nome == "/empresas/:id"
    assert evs[1].dados["x"] == 1 and "cnpj" not in evs[1].dados  # campo fora do esperado é descartado
    assert cliente.post("/api/uso/eventos", json=_lote(sessao="curta")).status_code == 422


def test_acoes_gravadas_pelo_servidor(cliente):
    cliente.post("/api/auth/entrar", json={"email": "teste@contask.local", "senha": "Senha-Forte-123"})
    from tests.test_empresas import _contabilidade
    assert _contabilidade(cliente).status_code == 200
    with nova_sessao() as db:
        nomes = [e.nome for e in db.scalars(select(UsoEvento).where(UsoEvento.tipo.in_(("login", "acao"))))]
    assert "login" in nomes and "contabilidade_cadastrada" in nomes


def test_gravacao_em_trechos(cliente):
    for i in range(3):
        r = cliente.post("/api/uso/gravacao", json={"sessao": SESSAO, "pagina": f"/empresas/{i}",
                                                    "eventos": [{"type": 3, "timestamp": i, "data": {}}]})
        assert r.status_code == 204
    from app.api.uso import ler_gravacao
    with nova_sessao() as db:
        g = db.scalar(select(Gravacao).where(Gravacao.sessao == SESSAO))
        assert [e["timestamp"] for e in ler_gravacao(g)] == [0, 1, 2]
        assert g.paginas == ["/empresas/:id"] and g.tamanho > 0


def test_pesquisa_so_depois_de_uso(cliente):
    assert cliente.get("/api/uso/pesquisa").json()["mostrar"] is False  # conta nova
    with nova_sessao() as db:
        u = db.scalar(select(Usuario).where(Usuario.email == "teste@contask.local"))
        u.criado_em = datetime.now(timezone.utc) - timedelta(days=20)
        for d in (1, 3, 5):
            db.add(UsoEvento(escritorio_id=u.escritorio_id, usuario_id=u.id, sessao=SESSAO, tipo="pagina", nome="/",
                             momento=datetime.now(timezone.utc) - timedelta(days=d)))
        db.commit()
    assert cliente.get("/api/uso/pesquisa").json()["mostrar"] is True
    assert cliente.post("/api/uso/pesquisa", json={"adiada": True}).status_code == 201
    assert cliente.get("/api/uso/pesquisa").json()["mostrar"] is False
    assert cliente.post("/api/uso/pesquisa", json={}).status_code == 422


def test_painel_so_para_admin_e_sem_o_proprio_admin(app_teste, cliente):
    assert cliente.get("/api/admin/monitoramento/resumo").status_code == 401
    cliente.post("/api/uso/eventos", json=_lote({"tipo": "pagina", "nome": "/dashboard"}))  # vira admin: fica de fora
    ana = _cliente_ana(app_teste, cliente)
    assert ana.get("/api/admin/monitoramento/resumo").status_code == 401
    ana.post("/api/uso/eventos", json=_lote(
        {"tipo": "pagina", "nome": "/dashboard"}, {"tipo": "tempo", "nome": "/dashboard", "dados": {"s": 120}},
        {"tipo": "pagina", "nome": "/exportacoes"},
        {"tipo": "clique", "nome": "/exportacoes", "dados": {"x": 0.5, "y": 200, "w": 1280, "h": 900, "alvo": "Texto", "morto": True}},
        {"tipo": "rolagem", "nome": "/exportacoes", "dados": {"p": 60}},
        {"tipo": "erro", "nome": "api", "dados": {"msg": "Erro 500", "rota": "/exportacoes"}},
        sessao="aba-ana-00001"))
    ana.post("/api/uso/gravacao", json={"sessao": "aba-ana-00001", "pagina": "/dashboard", "eventos": [{"type": 4, "timestamp": 1}]})
    assert ana.post("/api/uso/pesquisa", json={"decepcao": "muito", "horas": 10, "nps": 9, "comentario": "Ótimo"}).status_code == 201
    assert ana.post("/api/uso/suporte", json={"assunto": "buscas", "mensagem": "A busca não termina.", "pagina": "/empresas/4"}).status_code == 201
    assert ana.post("/api/uso/suporte", json={"assunto": "xyz", "mensagem": "Oi oi oi"}).status_code == 422

    r = cliente.get("/api/admin/monitoramento/resumo", params={"dias": 30})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ativacao"]["usuarios"] == 1  # só a Ana; o admin fica fora
    assert [x["nome"] for x in d["ativacao"]["escritorios"]] == ["Contábil Silva"]
    linha = d["uso"]["por_usuario"][0]
    assert linha["nome"] == "Ana" and linha["funcoes"]["dashboard"] == 1 and linha["funcoes"]["exportacao"] == 1
    assert "Emissor de notas" in linha["nao_usa"]
    assert d["frequencia"]["sessao_media_min"] == 2.0
    assert d["retencao"]["usaram"] == 1
    assert d["pesquisa"]["pct_muito"] == 100 and d["pesquisa"]["nps"] == 100
    assert d["erros"]["erros_tela"][0]["mensagem"] == "Erro 500"
    assert d["suporte"]["abertos"] == 1 and d["suporte"]["por_assunto"][0]["assunto"] == "Busca de notas"

    x = cliente.get("/api/admin/monitoramento/experiencia", params={"rota": "/exportacoes"}).json()
    assert x["transicoes"][0] == {"de": "/dashboard", "para": "/exportacoes", "vezes": 1}
    assert x["abandono"][0]["rota"] == "/exportacoes"
    assert x["cliques_mortos"][0]["alvo"] == "Texto"
    assert x["rota"]["rolagem"][6] == {"ate": 60, "pct": 100.0} and x["rota"]["rolagem"][7]["pct"] == 0

    gs = cliente.get("/api/admin/monitoramento/gravacoes").json()
    assert len(gs) == 1 and gs[0]["usuario"] == "Ana"
    # o fundo do mapa de calor vem da gravação (a tela do cliente não abre na sessão da administração)
    fundo = x["rota"]["fundo"]
    assert fundo["gravacao_id"] == gs[0]["id"] and fundo["momento_ms"] > 0
    assert cliente.get("/api/admin/monitoramento/experiencia", params={"rota": "/nunca"}).json()["rota"]["fundo"] is None
    assert cliente.get(f"/api/admin/monitoramento/gravacoes/{gs[0]['id']}").json()["eventos"] == [{"type": 4, "timestamp": 1}]
    pid = d["suporte"]["pedidos"][0]["id"]
    assert cliente.put(f"/api/admin/monitoramento/suporte/{pid}").json()["situacao"] == "resolvido"


def test_gravacao_do_admin_nao_e_guardada(cliente):
    from app.tools import usuarios
    usuarios.main(["admin", "teste@contask.local"])
    cliente.post("/api/uso/gravacao", json={"sessao": SESSAO, "pagina": "/", "eventos": [{"type": 4}]})
    with nova_sessao() as db:
        assert db.scalar(select(Gravacao)) is None


def test_limpeza_de_gravacoes_antigas(cliente):
    cliente.post("/api/uso/gravacao", json={"sessao": SESSAO, "pagina": "/", "eventos": [{"type": 4}]})
    from app.api.uso import limpar_antigos
    from app.core.config import config
    with nova_sessao() as db:
        g = db.scalar(select(Gravacao))
        arq = config().dados_dir / g.arquivo
        assert arq.is_file()
        g.iniciado_em = datetime.now(timezone.utc) - timedelta(days=31)
        db.commit()
        assert limpar_antigos(db) == 1
    assert not arq.exists()


def test_volume_por_escritorio_e_empresa(app_teste, cliente):
    from app.models import DocumentoDfe, Empresa, NotaEmitida
    assert cliente.get("/api/admin/volume").status_code == 401
    ana = _cliente_ana(app_teste, cliente)
    assert ana.get("/api/admin/volume").status_code == 401
    with nova_sessao() as db:
        u = db.scalar(select(Usuario).where(Usuario.email == "ana@silva.com"))
        emp = Empresa(escritorio_id=u.escritorio_id, cnpj="11222333000181", razao_social="Cliente Um Ltda")
        db.add(emp)
        db.flush()
        for nsu in (1, 2, 3):
            db.add(DocumentoDfe(empresa_id=emp.id, nsu=nsu, tipo_documento="NFSE"))
        for i, (amb, sit) in enumerate([(1, "autorizada"), (1, "cancelada"), (1, "rejeitada"), (2, "autorizada")]):
            db.add(NotaEmitida(escritorio_id=u.escritorio_id, empresa_id=emp.id, ambiente=amb, serie="1", numero=i + 1,
                               id_dps=f"DPS{i}", situacao=sit, competencia=datetime.now().date(), descricao="x",
                               ctribnac="171901", cnbs="113022100", cod_municipio_prestacao="5300108", valor_servico=1, autorizado_em=datetime.now(timezone.utc) if sit != "rejeitada" else None))
        db.commit()
    d = cliente.get("/api/admin/volume").json()
    assert d["totais"]["xmls"] == 3 and d["totais"]["emitidas"] == 2 and d["totais"]["homologacao"] == 1
    esc = next(e for e in d["escritorios"] if e["nome"] == "Contábil Silva")
    assert esc["xmls"] == 3 and esc["emitidas"] == 2 and esc["emitidas_mes"] == 2
    assert esc["empresas"] == 1  # só a quantidade: nome e CNPJ das empresas não aparecem
    assert "Cliente Um" not in str(d) and "11222333000181" not in str(d)


def test_toda_tela_e_acao_tem_funcao():
    """Tela ou ação nova sem função no painel some das métricas: este teste obriga a cadastrar."""
    import re
    from pathlib import Path
    from app.api.uso import ACOES
    from app.monitoramento import FUNCOES, FUNCOES_DO_CADASTRO, LANCADAS_EM, funcao_da_acao, funcao_da_rota
    main = (Path(__file__).resolve().parents[2] / "frontend/src/main.tsx").read_text(encoding="utf-8")
    telas = re.findall(r'path: "([^"]+)"', main[main.index('path: "dashboard"'):])
    assert "consulta" in telas and len(telas) > 20
    assert [t for t in telas if t != "*" and not funcao_da_rota("/" + t)] == []
    assert [a for *_, a in ACOES if not funcao_da_acao(a)] == []
    assert set(LANCADAS_EM) <= {f[0] for f in FUNCOES + FUNCOES_DO_CADASTRO}
    assert funcao_da_rota("/emissor/lote") == "lote" and funcao_da_rota("/emissor/empresas/:id") == "emissor"


def test_acoes_apontam_para_rotas_que_existem(app_teste):
    """A importação de empresas ficou sem contar por apontar para um endereço que não existe."""
    import re
    from app.api.uso import ACOES
    rotas = [(m.upper(), re.sub(r"{[^}]+}", "1", c)) for c, ms in app_teste.openapi()["paths"].items() for m in ms]
    assert [n for m, rx, n in ACOES if not any(m == mr and rx.match(c) for mr, c in rotas)] == []


def test_lote_separado_da_emissao():
    from app.api.uso import acao_da_rota
    assert acao_da_rota("POST", "/api/emissor/notas") == "emissao"
    assert acao_da_rota("POST", "/api/emissor/notas", "lote") == "emissao_lote"


def test_adocao_por_escritorio(app_teste, cliente):
    from app.models import ApiRequisicao, IaAuditoria, IaUso
    ana = _cliente_ana(app_teste, cliente)
    ana.post("/api/uso/eventos", json=_lote({"tipo": "pagina", "nome": "/consulta"}, {"tipo": "pagina", "nome": "/entradas"},
                                             {"tipo": "acao", "nome": "novidades", "dados": {"pagina": "consulta"}}))
    assert ana.get("/api/consulta/tributaria", params={"q": "17.19"}).status_code == 200
    with nova_sessao() as db:
        u = db.scalar(select(Usuario).where(Usuario.email == "ana@silva.com"))
        adm = db.scalar(select(Usuario).where(Usuario.admin_sistema.is_(True)))
        agora = datetime.now(timezone.utc)
        base = {"escritorio_id": u.escritorio_id}
        db.add_all([
            IaUso(**base, usuario_id=u.id, canal="chat"), IaUso(**base, usuario_id=u.id, canal="chat", criado_em=agora - timedelta(days=2)),
            IaUso(**base, usuario_id=u.id, canal="chat", erro="falhou"),
            IaAuditoria(**base, usuario_id=u.id, canal="mcp", ferramenta="listar_servicos", resultado="ok"),
            IaAuditoria(escritorio_id=adm.escritorio_id, usuario_id=adm.id, canal="mcp", ferramenta="listar_servicos", resultado="ok"),
            ApiRequisicao(**base, metodo="GET", caminho="/servicos", status=200, duracao_ms=5),
            ApiRequisicao(**base, metodo="GET", caminho="/servicos", status=401, duracao_ms=5),
        ])
        db.commit()
    d = cliente.get("/api/admin/monitoramento/resumo", params={"dias": 30}).json()
    f = {x["id"]: x for x in d["adocao"]["funcoes"]}
    assert d["adocao"]["escritorios_ativos"] == 1
    assert f["consulta"]["nova"] and (f["consulta"]["escritorios"], f["consulta"]["so_abriram"], f["consulta"]["usos"]) == (1, 0, 2)
    assert (f["entradas"]["escritorios"], f["entradas"]["so_abriram"]) == (0, 1)  # abriu e não usou
    assert (f["novidades"]["escritorios"], f["novidades"]["so_abriram"]) == (0, 1)
    assert (f["assistente"]["usos"], f["assistente"]["voltaram"], f["assistente"]["pct"]) == (2, 1, 100)
    assert f["mcp"]["usos"] == 1 and f["api"]["usos"] == 1 and f["api"]["pessoas"] == 0
    assert f["lote"]["escritorios"] == 0 and f["lote"]["ultimo_uso"] is None and f["lote"]["usos_antes"] is None
    assert f["consulta"]["quem"][0]["escritorio"] == "Contábil Silva"
    linha = d["uso"]["por_usuario"][0]
    assert linha["funcoes"]["assistente"] == 2 and linha["funcoes"]["mcp"] == 1


def test_funcoes_mais_usadas_sugestoes_e_consumo(cliente):
    cliente.post("/api/uso/eventos", json=_lote(
        {"tipo": "pagina", "nome": "/prestados"}, {"tipo": "pagina", "nome": "/tomados"},
        {"tipo": "pagina", "nome": "/emissor/recorrentes"}, {"tipo": "pagina", "nome": "/dashboard"}))
    r = cliente.get("/api/uso/funcoes")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["mais_usadas"][0] == {"id": "notas", "vezes": 2}
    assert "dashboard" not in [x["id"] for x in d["mais_usadas"]]
    ids = [x["id"] for x in d["sugeridas"]]
    assert ids[0] == "fechamento" and d["sugeridas"][0]["por"] == "notas"
    assert "notas" not in ids and "recorrentes" not in ids and len(ids) <= 4

    c = cliente.get("/api/uso/consumo")
    assert c.status_code == 200, c.text
    j = c.json()
    assert len(j["serie"]) == 6 and j["serie"][-1]["mes"] == j["mes"]
    assert "usados" in j["xmls"] and j["cnpjs"] >= 0
    assert "versao" not in j  # nada técnico para o cliente
