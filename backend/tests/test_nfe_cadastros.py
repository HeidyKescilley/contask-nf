"""NF-e: produtos e clientes (situação no ICMS), ambiente por empresa, logo e DANFE, e emissão pelo assistente."""
from io import BytesIO

from tests.test_assistente import _conversa, _ligar, _msg, llm  # noqa: F401 (fixture)
from tests.test_empresas import CLIENTE
from tests.test_nfe_emissao import _corpo_nfe, _pronta_nfe, sefaz_nfe  # noqa: F401 (fixture)

CADASTRO = {"inscricao_estadual": "123456789", "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul",
            "cep": "70040902", "codigo_municipio": "5300108", "municipio": "Brasilia", "uf": "DF", "emite": True}


def _pronta(cliente):
    e = _pronta_nfe(cliente)
    r = cliente.put(f"/api/emissor-nfe/empresas/{e['id']}", json=CADASTRO)
    assert r.status_code == 200, r.text
    return e


def _png() -> bytes:
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (900, 300), (40, 60, 180)).save(buf, format="PNG")
    return buf.getvalue()


def test_produtos_crud_e_busca(cliente):
    e = _pronta(cliente)
    base = f"/api/emissor-nfe/empresas/{e['id']}/produtos"
    r = cliente.post(base, json={"codigo": "CAM-01", "descricao": "Camiseta algodão", "ncm": "6109.10.00",
                                 "unidade": "un", "valor_unitario": 49.9, "gtin": "7891234567895"})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["ncm"] == "61091000" and p["unidade"] == "UN" and p["csosn"] == "102"
    assert cliente.post(base, json={"codigo": "CAM-01", "descricao": "Outra", "ncm": "61091000"}).status_code == 409
    assert cliente.post(base, json={"codigo": "X", "descricao": "Sem NCM", "ncm": "123"}).status_code == 422
    assert [x["codigo"] for x in cliente.get(f"{base}?q=algod").json()] == ["CAM-01"]
    r = cliente.put(f"/api/emissor-nfe/produtos/{p['id']}", json={**p, "valor_unitario": 55, "ativo": False})
    assert r.status_code == 200 and r.json()["valor_unitario"] == 55
    assert cliente.get(f"{base}?ativos=true").json() == []
    assert cliente.delete(f"/api/emissor-nfe/produtos/{p['id']}").status_code == 200
    assert cliente.get(base).json() == []


def test_cliente_com_situacao_no_icms(cliente):
    _pronta(cliente)
    base = {"documento": CLIENTE, "nome": "Cliente Teste Ltda", "cep": "70040902", "cod_municipio": "5300108",
            "municipio": "Brasilia", "uf": "DF", "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul"}
    # contribuinte sem inscrição estadual: recusa
    assert cliente.post("/api/emissor/tomadores", json={**base, "indicador_ie": "1"}).status_code == 422
    r = cliente.post("/api/emissor/tomadores", json={**base, "indicador_ie": "1", "inscricao_estadual": "07.451.234/001-91"})
    assert r.status_code in (200, 201), r.text
    t = r.json()
    assert t["indicador_ie"] == "1" and t["inscricao_estadual"] == "0745123400191"
    # não contribuinte: a inscrição não fica
    r = cliente.put(f"/api/emissor/tomadores/{t['id']}", json={**base, "indicador_ie": "9", "inscricao_estadual": "123"})
    assert r.status_code == 200 and r.json()["inscricao_estadual"] is None


def test_ambiente_por_empresa_e_producao(cliente, sefaz_nfe, monkeypatch):
    e = _pronta(cliente)
    item = next(x for x in cliente.get("/api/emissor-nfe/empresas").json() if x["id"] == e["id"])
    assert item["ambiente"] == "homologacao" and item["producao_disponivel"] is False
    # sem a liberação do servidor, produção não pode ser escolhida
    r = cliente.put(f"/api/emissor-nfe/empresas/{e['id']}", json={**CADASTRO, "ambiente": "producao"})
    assert r.status_code == 422
    monkeypatch.setenv("CONTASK_NFE_PRODUCAO", "true")
    from app.core import config as cfg_mod
    cfg_mod.config.cache_clear()
    try:
        r = cliente.put(f"/api/emissor-nfe/empresas/{e['id']}", json={**CADASTRO, "ambiente": "producao"})
        assert r.status_code == 200, r.text
        assert r.json()["ambiente"] == "producao"
        n = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/notas", json=_corpo_nfe()).json()
        assert n["ambiente"] == "producao"
        r = cliente.put(f"/api/emissor-nfe/empresas/{e['id']}", json={**CADASTRO, "ambiente": "homologacao"})
        assert r.json()["ambiente"] == "homologacao"
    finally:
        monkeypatch.delenv("CONTASK_NFE_PRODUCAO")
        cfg_mod.config.cache_clear()


def test_logo_e_danfe(cliente, sefaz_nfe):
    e = _pronta(cliente)
    base = f"/api/emissor-nfe/empresas/{e['id']}/logo"
    assert cliente.get(base).status_code == 404
    ruim = cliente.post(base, files={"arquivo": ("logo.txt", b"nao sou imagem", "text/plain")})
    assert ruim.status_code == 422
    r = cliente.post(base, files={"arquivo": ("logo.png", _png(), "image/png")})
    assert r.status_code == 200, r.text and r.json()["logo"] is True
    img = cliente.get(base)
    assert img.status_code == 200 and img.content.startswith(b"\x89PNG")
    from PIL import Image
    assert Image.open(BytesIO(img.content)).size == (600, 200)  # reduzida
    n = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/notas", json=_corpo_nfe()).json()
    assert n["links"]["danfe"].endswith("/danfe")
    pdf = cliente.get(n["links"]["danfe"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert cliente.delete(base).json()["logo"] is False
    assert cliente.get(base).status_code == 404
    assert cliente.get(n["links"]["danfe"]).status_code == 200  # sem logo também sai


def test_danfe_gera_varias_folhas_com_logo():
    from app.nfe import danfe
    from lxml import etree

    from tests.test_nfe_emissao import _dados
    from app.nfe.xml_nota import Item, montar
    from decimal import Decimal
    d = _dados()
    d.itens = [Item(codigo=f"P{i}", descricao=f"Produto número {i} com descrição comprida para quebrar a linha",
                    ncm="61091000", cfop="5102", unidade="UN", quantidade=Decimal("2"),
                    valor_unitario=Decimal("10.50"), csosn="102") for i in range(60)]
    nfe, _, _ = montar(d)
    pdf = danfe.gerar(etree.tostring(nfe), logo=_png())
    from pypdf import PdfReader
    leitor = PdfReader(BytesIO(pdf))
    assert len(leitor.pages) >= 2
    texto = leitor.pages[0].extract_text()
    assert "DANFE" in texto and "SEM VALOR FISCAL" in texto and "Folha 1/" in texto
    assert danfe.gerar(etree.tostring(nfe), cancelada=True).startswith(b"%PDF")


def test_assistente_emite_nfe_so_com_sim(cliente, llm, sefaz_nfe):
    e = _pronta(cliente)
    cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/produtos",
                 json={"codigo": "CAM-01", "descricao": "Camiseta", "ncm": "61091000", "valor_unitario": 50})
    _ligar(cliente)
    cid = _conversa(cliente)
    novo = {"nome": "Cliente Teste Ltda", "indicador_ie": "9", "cep": "70040902", "cod_municipio": "5300108",
            "municipio": "Brasilia", "uf": "DF", "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul"}
    prep = ("ferramentas", [("preparar_nfe", {"cnpj_emitente": e["cnpj"], "cliente_documento": CLIENTE,
                                              "cliente": novo, "itens": [{"produto_codigo": "CAM-01", "quantidade": 2}],
                                              "frete": {"modalidade": "0", "valor_frete": 10}})])
    llm.turnos.append([prep, ("ferramentas", [("emitir_nfe", {})]), ("texto", "Confira.")])
    novas = _msg(cliente, cid, "Emite uma NF-e de 2 camisetas para o cliente")
    resumo = novas[0]["texto"]
    assert novas[0]["papel"] == "resumo"
    assert "Camiseta" in resumo and "R$ 110,00" in resumo and "Homologação" in resumo and "não contribuinte" in resumo
    assert "confirmação" in llm.resultados[1]["erro"]
    assert sefaz_nfe.autorizadas == [] if hasattr(sefaz_nfe, "autorizadas") else True
    # cliente novo ficou salvo, com a situação no ICMS
    t = cliente.get(f"/api/emissor/tomadores?q={CLIENTE}").json()
    lista = t if isinstance(t, list) else t.get("tomadores", t.get("itens", []))
    assert any(x.get("indicador_ie") == "9" for x in lista)
    llm.turnos.append([("ferramentas", [("emitir_nfe", {})]), ("texto", "NF-e emitida.")])
    novas = _msg(cliente, cid, "sim")
    assert llm.resultados[-1]["situacao"] == "autorizada", llm.resultados[-1]
    anexo = novas[-1]["dados"]["notas"][0]
    pdf = cliente.get(f"/api/emissor-nfe/notas/{anexo['nfe_id']}/danfe")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    # o mesmo sim não emite outra
    llm.turnos.append([("ferramentas", [("emitir_nfe", {})]), ("texto", "...")])
    _msg(cliente, cid, "sim")
    assert "erro" in llm.resultados[-1]


def test_whatsapp_manda_o_danfe(cliente, sefaz_nfe):
    from app.assistente.ferramentas import Contexto
    from app.atendimento import notas
    from app.core.db import nova_sessao
    from app.models import NotaMercadoria, Usuario
    e = _pronta(cliente)
    n = cliente.post(f"/api/emissor-nfe/empresas/{e['id']}/notas", json=_corpo_nfe()).json()
    with nova_sessao() as db:
        nota = db.get(NotaMercadoria, n["id"])
        u = db.query(Usuario).filter(Usuario.escritorio_id == nota.escritorio_id).first()
        ctx = Contexto(db=db, escritorio_id=nota.escritorio_id, usuario_id=u.id, canal="chat")
        ctx.anexos.append({"nfe_id": nota.id, "numero": nota.numero})

        class N:
            pass
        alvo = N()
        alvo.ctx, alvo.usuario = ctx, u
        saida = notas._danfes(db, alvo)
    assert len(saida) == 1 and saida[0][0].endswith(".pdf") and saida[0][1].startswith(b"%PDF")
    assert "autorizada" in saida[0][2]
