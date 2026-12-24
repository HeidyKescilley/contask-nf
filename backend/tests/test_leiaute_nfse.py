"""Checagem diária da documentação da NFS-e (jobs/leiaute_nfse.py), com o portal gov.br/nfse simulado."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.core.db import nova_sessao
from app.jobs import leiaute_nfse as vig
from app.models import VigiaLeiaute
from tests.conftest import entrar_admin

BASE = "https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica"
XSD = f"{BASE}/documentacao-atual/esquemas-xsd-v1.02-20261208.zip"
ANEXO = f"{BASE}/documentacao-atual/anexo-i-v1.02-20261210.xlsx"


class Portal:
    """Responde como a API de leitura do portal (++api++). Cada atributo é uma parte da documentação."""

    def __init__(self):
        self.itens = {"rtc": [("NT 008 v1.03.01", f"{BASE}/rtc/nt-008.pdf")],
                      "documentacao-atual": [("XSD 1.02", XSD), ("Anexo I", ANEXO)]}
        self.arquivos = {XSD: "2026-12-08T10:00:00+00:00", ANEXO: "2026-12-16T20:07:41+00:00",
                         f"{BASE}/rtc/nt-008.pdf": "2026-12-17T12:22:37+00:00"}
        self.zip = b"PK conteudo do xsd"
        self.cronograma = "Release 4 | 24/12/2026"
        self.noticias = [("Releases 1, 2 e 3 em produção", "https://www.gov.br/nfse/pt-br/noticias/r123")]
        self.chamadas: list[str] = []
        self.fora = False

    def __call__(self, url: str) -> bytes:
        self.chamadas.append(url)
        if self.fora:
            raise RuntimeError("portal fora do ar")
        if url.endswith("/@@download/file"):
            return self.zip
        if "@search?portal_type=File" in url:
            d = {"items": [{"@id": u, "title": u.rsplit("/", 1)[-1], "modified": m} for u, m in self.arquivos.items()]}
        elif "noticias/@search" in url:
            d = {"items": [{"@id": u, "title": t} for t, u in self.noticias]}
        elif url.endswith(vig.CRONOGRAMA):
            d = {"blocks_layout": {"items": ["a"]}, "blocks": {"a": {"@type": "html", "html": f"<td>{self.cronograma}</td>"}}}
        else:
            chave = next(k for k, (_, c) in vig.PAGINAS.items() if url.endswith(c))
            d = {"modified": "2026-12-18", "items": [{"@id": u, "title": t} for t, u in self.itens.get(chave, [])]}
        return json.dumps(d).encode()


@pytest.fixture()
def portal(cliente):
    return Portal()


def test_primeira_leitura_e_depois_nada_mudou(portal):
    with nova_sessao() as db:
        v = vig.conferir(db, portal)
        assert v.situacao == "primeira" and "3 arquivos" in v.resumo and "1 pacotes de XSD" in v.resumo
        assert vig.conferir(db, portal).situacao == "igual"
    # Só leitura: nenhuma chamada sai do portal público
    assert all(u.startswith("https://www.gov.br/nfse/") for u in portal.chamadas)


def test_nota_tecnica_nova_xsd_trocado_e_cronograma(portal, monkeypatch):
    avisos = []
    monkeypatch.setattr(vig, "avisar", lambda db, m: avisos.append(m) or 2)
    with nova_sessao() as db:
        vig.conferir(db, portal)
        portal.itens["rtc"].append(("Nota Técnica 012 v1.0", f"{BASE}/rtc/nt-012.pdf"))
        portal.arquivos[f"{BASE}/rtc/nt-012.pdf"] = "2026-12-24T10:00:00+00:00"
        portal.arquivos[ANEXO] = "2026-12-24T11:00:00+00:00"   # mesmo nome, arquivo trocado
        portal.zip = b"PK xsd novo"                              # mesmo nome, conteúdo novo
        portal.cronograma = "Release 4 | 15/01/2027"
        portal.noticias.insert(0, ("Release 4 adiada", "https://www.gov.br/nfse/pt-br/noticias/r4"))
        v = vig.conferir(db, portal)
    assert v.situacao == "mudou" and v.avisados == 2 and len(avisos) == 1
    tipos = {(m["tipo"], m["url"].rsplit("/", 1)[-1]) for m in v.mudancas}
    assert ("novo", "nt-012.pdf") in tipos and ("atualizado", ANEXO.rsplit("/", 1)[-1]) in tipos
    assert ("xsd", XSD.rsplit("/", 1)[-1]) in tipos and any(t == "cronograma" for t, _ in tipos)
    assert ("noticia", "r4") in tipos
    # A NT nova aparece uma vez só (na página e na lista de arquivos)
    assert sum(1 for m in v.mudancas if m["url"].endswith("nt-012.pdf")) == 1
    assert all(m["importante"] for m in v.mudancas if m["tipo"] in ("xsd", "cronograma"))
    assert next(m for m in v.mudancas if m["url"].endswith("nt-012.pdf"))["importante"]


def test_portal_fora_do_ar_registra_erro_e_compara_com_a_ultima_boa(portal):
    with nova_sessao() as db:
        vig.conferir(db, portal)
        portal.fora = True
        v = vig.conferir(db, portal)
        assert v.situacao == "erro" and "fora do ar" in v.resumo and v.assinatura is None
        portal.fora = False
        assert vig.conferir(db, portal).situacao == "igual"


def test_uma_vez_por_dia_depois_das_7h(portal):
    br = timezone(timedelta(hours=-3))
    with nova_sessao() as db:
        assert vig.vigiar(db, datetime(2026, 12, 24, 6, 30, tzinfo=br), portal) is None
        assert vig.vigiar(db, datetime(2026, 12, 24, 7, 5, tzinfo=br), portal) is not None
        db.query(VigiaLeiaute).update({"verificado_em": datetime(2026, 12, 24, 10, 5, tzinfo=timezone.utc)})
        db.commit()
        assert vig.vigiar(db, datetime(2026, 12, 24, 15, 0, tzinfo=br), portal) is None
        assert vig.vigiar(db, datetime(2026, 12, 25, 7, 30, tzinfo=br), portal).situacao == "igual"


def test_falha_dois_dias_seguidos_avisa_a_equipe_uma_vez(portal, monkeypatch):
    br = timezone(timedelta(hours=-3))
    avisos = []
    monkeypatch.setattr(vig, "_enviar", lambda db, assunto, texto, curto: avisos.append((assunto, curto)) or 1)
    with nova_sessao() as db:
        vig.vigiar(db, datetime(2026, 12, 24, 7, 5, tzinfo=br), portal)
        portal.fora = True
        # Primeiro dia de falha, várias tentativas: ainda não avisa
        assert vig.vigiar(db, datetime(2026, 12, 25, 7, 5, tzinfo=br), portal).avisados == 0
        assert vig.vigiar(db, datetime(2026, 12, 25, 11, 0, tzinfo=br), portal).avisados == 0
        assert avisos == []
        # Segundo dia seguido: avisa uma vez, com a data em que começou
        assert vig.vigiar(db, datetime(2026, 12, 26, 7, 5, tzinfo=br), portal).avisados == 1
        assert len(avisos) == 1 and "25/12/2026" in avisos[0][0] and "fora do ar" in avisos[0][1]
        # Continua caído: não repete
        vig.vigiar(db, datetime(2026, 12, 26, 11, 0, tzinfo=br), portal)
        vig.vigiar(db, datetime(2026, 12, 27, 7, 5, tzinfo=br), portal)
        assert len(avisos) == 1
        # Voltou e caiu de novo: é outra queda, só avisa depois de mais 2 dias
        portal.fora = False
        assert vig.vigiar(db, datetime(2026, 12, 27, 11, 0, tzinfo=br), portal).situacao == "igual"
        portal.fora = True
        vig.vigiar(db, datetime(2026, 12, 28, 7, 5, tzinfo=br), portal)
        assert len(avisos) == 1
        vig.vigiar(db, datetime(2026, 12, 29, 7, 5, tzinfo=br), portal)
        assert len(avisos) == 2


def test_aviso_vai_por_email_e_whatsapp_da_equipe(portal, monkeypatch):
    from app.atendimento import configuracao
    from app.core import email, whatsapp
    enviados = {"email": [], "wa": []}
    monkeypatch.setattr(email, "configurado", lambda: True)
    monkeypatch.setattr(email, "enviar", lambda para, assunto, texto, *a, **k: enviados["email"].append((para, assunto, texto)))
    monkeypatch.setattr(whatsapp, "configurado", lambda: True)
    monkeypatch.setattr(whatsapp, "enviar_texto", lambda para, texto, *a, **k: enviados["wa"].append((para, texto)))
    with nova_sessao() as db:
        from app.models import Usuario
        db.add(Usuario(nome="Adm", email="adm@contask.local", senha_hash="x", admin_sistema=True, ativo=True))
        configuracao.obter(db).equipe_whatsapp = ["5561999990000"]
        db.commit()
        n = vig.avisar(db, [vig._mud("Reforma tributária (RTC)", "novo", "Nota Técnica 012", f"{BASE}/rtc/nt-012.pdf")])
    assert n == 2
    assert enviados["email"][0][0] == ["adm@contask.local"] and "importante" in enviados["email"][0][1]
    assert enviados["wa"][0][0] == "5561999990000" and "Nota Técnica 012" in enviados["wa"][0][1]


def test_historico_na_administracao(cliente, monkeypatch):
    portal = Portal()
    monkeypatch.setattr(vig, "buscar_padrao", portal)
    monkeypatch.setattr(vig.conferir, "__defaults__", (portal, True, None))
    assert cliente.get("/api/admin/erros/leiaute").status_code == 401
    entrar_admin(cliente)
    assert cliente.get("/api/admin/erros/leiaute").json() == {"leituras": []}
    r = cliente.post("/api/admin/erros/leiaute/conferir")
    assert r.status_code == 200 and r.json()["situacao"] == "primeira"
    h = cliente.get("/api/admin/erros/leiaute").json()["leituras"]
    assert len(h) == 1 and h[0]["situacao"] == "primeira" and "assinatura" not in h[0]
    # As rotas do monitor de erros por código continuam funcionando
    assert cliente.get("/api/admin/erros").status_code == 200
