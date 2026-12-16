"""Links rastreados: link curto com UTM padronizado, clique contado sem IP e resultado por link."""
from urllib.parse import parse_qs, urlsplit

from app.core.db import nova_sessao
from app.models import LinkClique
from tests.test_leads import PEDIDO, SITE, site  # noqa: F401 - fixture
from tests.conftest import entrar_admin

NAVEGADOR = "Mozilla/5.0 (Linux; Android 14) Chrome/131.0 Mobile Safari/537.36"


def _criar(cliente, **extra):
    corpo = {"nome": "Bio do Instagram", "destino": "/30-dias-gratis/", "origem": "Instagram", "meio": "Bio",
             "campanha": "Lançamento Dezembro"} | extra
    return cliente.post("/api/admin/links", json=corpo)


def test_cria_link_com_parametros_padronizados(site, cliente):  # noqa: F811
    entrar_admin(cliente)
    r = _criar(cliente)
    assert r.status_code == 201, r.text
    l = r.json()
    assert (l["origem"], l["meio"], l["campanha"]) == ("instagram", "bio", "lancamento-dezembro")
    assert l["codigo"] == "instagram-bio" and l["url_curta"] == f"{SITE}/l/instagram-bio"
    q = parse_qs(urlsplit(l["url_final"]).query)
    assert q == {"utm_source": ["instagram"], "utm_medium": ["bio"], "utm_campaign": ["lancamento-dezembro"],
                 "utm_content": ["instagram-bio"]}
    assert _criar(cliente).json()["codigo"] == "instagram-bio-2"  # código livre automático
    assert _criar(cliente, codigo="instagram-bio").status_code == 409
    assert _criar(cliente, destino="https://site-malicioso.com/").status_code == 422  # sem redirecionamento aberto
    assert _criar(cliente, destino="https://app.contasknf.com.br/entrar", codigo="app").status_code == 201


def test_clique_conta_e_redireciona_e_lead_volta_para_o_link(site, cliente):  # noqa: F811
    entrar_admin(cliente)
    l = _criar(cliente).json()
    cliente.cookies.clear()
    r = cliente.get("/l/instagram-bio", headers={"User-Agent": NAVEGADOR, "X-Forwarded-For": "10.9.9.9"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == l["url_final"]
    cliente.get("/l/instagram-bio", headers={"User-Agent": NAVEGADOR, "X-Forwarded-For": "10.9.9.9"}, follow_redirects=False)
    cliente.get("/l/instagram-bio", headers={"User-Agent": "facebookexternalhit/1.1"}, follow_redirects=False)  # robô
    assert cliente.get("/l/nao-existe", follow_redirects=False).headers["location"] == SITE + "/"
    with nova_sessao() as db:
        assert db.query(LinkClique).count() == 2
    # visita no site e pedido de teste vindos do link
    cliente.post("/api/publico/visita", json={"pagina": "/30-dias-gratis/" + l["url_final"].split("/30-dias-gratis/")[1], "largura": 390},
                 headers={"Origin": SITE, "User-Agent": NAVEGADOR, "X-Forwarded-For": "10.9.9.9"})
    origem = "/30-dias-gratis/?utm_source=instagram&utm_medium=bio&utm_campaign=lancamento-dezembro&utm_content=instagram-bio"
    assert cliente.post("/api/publico/teste", json=PEDIDO | {"origem": origem}, headers={"Origin": SITE}).status_code in (200, 201)
    entrar_admin(cliente)
    d = cliente.get("/api/admin/links?dias=7").json()
    est = next(x for x in d["links"] if x["codigo"] == "instagram-bio")["estatisticas"]
    assert (est["cliques"], est["pessoas"], est["celular"], est["visitas"], est["leads"], est["contas"]) == (2, 1, 2, 1, 1, 1)
    assert len(est["por_dia"]) == 7 and est["por_dia"][-1]["cliques"] == 2
    # com cliques, não apaga (desativa); desativado, não conta e vai para a página inicial
    assert cliente.delete(f"/api/admin/links/{l['id']}").status_code == 409
    corpo = {k: l[k] for k in ("nome", "destino", "origem", "meio", "campanha")} | {"ativo": False}
    assert cliente.put(f"/api/admin/links/{l['id']}", json=corpo).json()["codigo"] == "instagram-bio"
    cliente.cookies.clear()
    assert cliente.get("/l/instagram-bio", headers={"User-Agent": NAVEGADOR}, follow_redirects=False).headers["location"] == SITE + "/"
    with nova_sessao() as db:
        assert db.query(LinkClique).count() == 2


def test_links_so_na_administracao(cliente):
    assert cliente.get("/api/admin/links").status_code == 401
