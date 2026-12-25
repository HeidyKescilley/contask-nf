"""API pública (/api/v1): chaves, emissão com padrões, idempotência, PDF/XML, e-mail, envio mensal e documentação."""
import io
import re
import zipfile
from datetime import date
from pathlib import Path

import pytest

from tests.test_emissor_motor import _pronta, sefin  # noqa: F401 (fixture)
from tests.test_empresas import CLIENTE
from tests.test_envio_email import caixa  # noqa: F401 (fixture)

DOC = Path(__file__).resolve().parents[2] / "frontend" / "src" / "features" / "desenvolvedor" / "conteudoApi.ts"


@pytest.fixture(autouse=True)
def _limites_zerados():
    from app.core import chaves_api
    chaves_api.zerar_limites()
    yield
    chaves_api.zerar_limites()


def _chave(cliente, **corpo) -> str:
    r = cliente.post("/api/desenvolvedor/chaves", json={"nome": "Sistema de vendas", **corpo})
    assert r.status_code == 201, r.text
    return r.json()["chave"]


def _h(chave: str) -> dict:
    return {"Authorization": f"Bearer {chave}"}


def _padrao(cliente, e, s, **extra):
    r = cliente.put(f"/api/desenvolvedor/empresas/{e['id']}/padroes", json={"servico_id": s["id"], **extra})
    assert r.status_code == 200, r.text


def test_chave_aparece_uma_vez_e_pode_ser_revogada(cliente, sefin):
    e, _ = _pronta(cliente)
    chave = _chave(cliente)
    assert chave.startswith("cnf_prod_") and len(chave) > 40
    lista = cliente.get("/api/desenvolvedor/chaves").json()
    assert lista[0]["prefixo"] == chave[:13] and "chave" not in lista[0]
    # Sem chave, chave errada e chave na URL não entram
    assert cliente.get("/api/v1/conta").status_code == 401
    assert cliente.get("/api/v1/conta", headers=_h("cnf_prod_errada")).status_code == 401
    r = cliente.get("/api/v1/conta", headers={"X-API-Key": chave})
    assert r.status_code == 200 and r.json()["chave"]["ambiente"] == "producao"
    assert [x["cnpj"] for x in r.json()["empresas"]] == [e["cnpj"]]
    # A API não usa a sessão: sem chave, mesmo logado, recusa
    assert cliente.get("/api/v1/nfse").status_code == 401
    cliente.delete(f"/api/desenvolvedor/chaves/{lista[0]['id']}")
    assert cliente.get("/api/v1/conta", headers=_h(chave)).status_code == 401


def test_emissao_minima_com_os_padroes_da_empresa(cliente, sefin):
    e, s = _pronta(cliente)
    h = _h(_chave(cliente))
    corpo = {"valor": 1500.5, "tomador": {"documento": CLIENTE, "nome": "Tomador Teste Ltda"}}
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 422 and "serviço padrão" in r.json()["detail"]
    _padrao(cliente, e, s)
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["situacao"] == "autorizada" and n["ambiente"] == "homologacao" and n["chave_acesso"]
    assert n["servico"]["id"] == s["id"] and n["servico"]["descricao"] == "Honorários contábeis"
    assert n["valores"]["servico"] == 1500.5 and n["prestador"]["cnpj"] == e["cnpj"]
    pdf = cliente.get(n["links"]["pdf"], headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    xml = cliente.get(n["links"]["xml"], headers=h)
    assert xml.status_code == 200 and b"<NFSe" in xml.content
    assert cliente.get(f"/api/v1/nfse/{n['id']}", headers=h).json()["id"] == n["id"]
    # Tomador já salvo: basta o documento
    r = cliente.post("/api/v1/nfse", json={"valor": 10, "tomador": {"documento": CLIENTE}}, headers=h)
    assert r.status_code == 201 and r.json()["tomador"]["nome"] == "Tomador Teste Ltda"
    # Serviço informado na requisição vale no lugar do padrão
    r = cliente.post("/api/v1/nfse", headers=h, json={"valor": 10, "descricao": "Consultoria avulsa",
                                                       "servico": {"ctribnac": "171901", "cnbs": "113022100"}})
    assert r.status_code == 201 and r.json()["servico"]["id"] is None and r.json()["servico"]["descricao"] == "Consultoria avulsa"
    lista = cliente.get("/api/v1/nfse", headers=h).json()
    assert lista["total"] == 3 and lista["dados"][0]["id"] == r.json()["id"]


def test_lista_servicos_e_emite_com_o_escolhido_e_a_descricao_da_nota(cliente, sefin):
    """Dois serviços cadastrados: o sistema do cliente lista, escolhe um e manda a descrição da nota.
    A descrição vale só para a nota; os códigos são os do serviço escolhido e o cadastro não muda."""
    e, s1 = _pronta(cliente)
    r = cliente.put(f"/api/emissor/servicos/{s1['id']}", json={
        "nome": "Exame e consulta", "descricao": "Consulta e exames", "ctribnac": "171901", "cnbs": "113022100"})
    assert r.status_code == 200 and r.json()["nome"] == "Exame e consulta"
    s2 = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos", json={
        "nome": "Procedimento cirúrgico", "descricao": "Procedimento cirúrgico ambulatorial",
        "ctribnac": "171701", "cnbs": "113011000"}).json()
    _padrao(cliente, e, s1)
    h = _h(_chave(cliente))
    lista = cliente.get("/api/v1/servicos", headers=h)
    assert lista.status_code == 200, lista.text
    assert [(x["id"], x["nome"], x["padrao"]) for x in lista.json()] == [
        (s1["id"], "Exame e consulta", True), (s2["id"], "Procedimento cirúrgico", False)]
    assert lista.json()[1]["ctribnac"] == "171701" and lista.json()[1]["descricao"] == "Procedimento cirúrgico ambulatorial"
    assert cliente.get(f"/api/v1/servicos?prestador_cnpj={e['cnpj']}", headers=h).json() == lista.json()
    assert cliente.get(f"/api/v1/empresas/{e['cnpj']}/servicos", headers=h).json() == lista.json()
    assert cliente.get("/api/v1/servicos?prestador_cnpj=00000000000191", headers=h).status_code == 404
    r = cliente.post("/api/v1/nfse", headers=h, json={
        "valor": 1800, "servico_id": s2["id"], "descricao": "Exérese de lesão de pele em 10/12/2026",
        "tomador": {"documento": CLIENTE, "nome": "Tomador Teste Ltda"}})
    assert r.status_code == 201, r.text
    sv = r.json()["servico"]
    assert sv["id"] == s2["id"] and sv["nome"] == "Procedimento cirúrgico"
    assert sv["descricao"] == "Exérese de lesão de pele em 10/12/2026"
    assert (sv["ctribnac"], sv["cnbs"]) == ("171701", "113011000")
    # O cadastro continua com a descrição dele
    assert cliente.get("/api/v1/servicos", headers=h).json()[1]["descricao"] == "Procedimento cirúrgico ambulatorial"
    # Sem descrição: vai a do cadastro; serviço desativado não é aceito
    r = cliente.post("/api/v1/nfse", headers=h, json={"valor": 50, "servico_id": s2["id"], "tomador": {"documento": CLIENTE}})
    assert r.status_code == 201 and r.json()["servico"]["descricao"] == "Procedimento cirúrgico ambulatorial"
    cliente.put(f"/api/emissor/servicos/{s2['id']}", json={
        "nome": "Procedimento cirúrgico", "descricao": "Procedimento cirúrgico ambulatorial",
        "ctribnac": "171701", "cnbs": "113011000", "ativo": False})
    assert [x["id"] for x in cliente.get("/api/v1/servicos", headers=h).json()] == [s1["id"]]
    r = cliente.post("/api/v1/nfse", headers=h, json={"valor": 50, "servico_id": s2["id"], "tomador": {"documento": CLIENTE}})
    assert r.status_code == 404


def test_referencia_evita_nota_em_dobro_e_corrige_a_rejeitada(cliente, sefin):
    e, s = _pronta(cliente)
    _padrao(cliente, e, s)
    h = _h(_chave(cliente))
    corpo = {"referencia": "PED-1001", "valor": 100, "tomador": {"documento": CLIENTE, "nome": "Tomador Teste Ltda"}}
    sefin.modo = "rejeita"
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 422 and "E0160" in r.json()["detail"]
    rejeitada = r.json()["nota"]
    assert rejeitada["situacao"] == "rejeitada" and rejeitada["referencia"] == "PED-1001"
    # Mesma referência depois da correção: reenvia a MESMA DPS (mesmo número)
    sefin.modo = "ok"
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["id"] == rejeitada["id"] and r.json()["dps"] == rejeitada["dps"]
    # Repetir a chamada não emite outra nota
    enviadas = len(sefin.recebidas)
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 200 and r.headers["Idempotent-Replayed"] == "true" and r.json()["id"] == rejeitada["id"]
    assert len(sefin.recebidas) == enviadas
    assert cliente.get("/api/v1/nfse", params={"referencia": "PED-1001"}, headers=h).json()["total"] == 1
    # Sem resposta da Sefin: fica pendente; repetir a chamada confere na Sefin e conclui, com o mesmo número
    sefin.modo = "cai_antes"
    r = cliente.post("/api/v1/nfse", json={**corpo, "referencia": "PED-1002"}, headers=h)
    assert r.status_code == 202 and r.json()["situacao"] == "pendente"
    sefin.modo = "ok"
    geradas = len(sefin.notas)
    r2 = cliente.post("/api/v1/nfse", json={**corpo, "referencia": "PED-1002"}, headers=h)
    assert r2.status_code == 201 and r2.json()["id"] == r.json()["id"] and r2.json()["dps"] == r.json()["dps"]
    assert len(sefin.notas) == geradas + 1


def test_empresa_da_chave_e_chave_de_homologacao(cliente, sefin):
    e, s = _pronta(cliente)
    _padrao(cliente, e, s)
    presa = _h(_chave(cliente, empresa_id=e["id"], ambiente="homologacao"))
    r = cliente.post("/api/v1/nfse", headers=presa,
                     json={"prestador_cnpj": CLIENTE, "valor": 10, "tomador": {"documento": CLIENTE, "nome": "X"}})
    assert r.status_code == 403 and e["cnpj"] in r.json()["detail"]
    r = cliente.post("/api/v1/nfse", headers=presa, json={"valor": 10, "tomador": {"documento": CLIENTE, "nome": "X"}})
    assert r.status_code == 201 and r.json()["ambiente"] == "homologacao"
    assert cliente.get("/api/v1/conta", headers=presa).json()["chave"]["empresa_cnpj"] == e["cnpj"]
    servs = cliente.get(f"/api/v1/empresas/{e['cnpj']}/servicos", headers=presa).json()
    assert servs[0]["id"] == s["id"] and servs[0]["padrao"]


def test_erros_claros_e_registro_das_chamadas(cliente, sefin):
    e, s = _pronta(cliente)
    h = _h(_chave(cliente))
    r = cliente.post("/api/v1/nfse", headers=h, json={"valor": 0, "tomador": {"documento": CLIENTE}})
    assert r.status_code == 422 and "valor" in r.json()["detail"]
    r = cliente.post("/api/v1/nfse", headers=h, json={"valor": 5, "servico_id": s["id"], "tomador": {"documento": "123"}})
    assert r.status_code == 422 and "CNPJ ou CPF" in r.json()["detail"]
    assert cliente.get("/api/v1/nfse/999", headers=h).status_code == 404
    reg = cliente.get("/api/desenvolvedor/requisicoes").json()
    assert [x["status"] for x in reg] == [404, 422, 422]
    assert reg[0]["chave"] == "Sistema de vendas" and "não encontrada" in reg[0]["erro"]
    assert cliente.get("/api/desenvolvedor/requisicoes", params={"erros": True}).json()[0]["status"] == 404


def test_limite_de_chamadas(cliente, sefin, monkeypatch):
    from app.core import chaves_api
    _pronta(cliente)
    h = _h(_chave(cliente))
    monkeypatch.setattr(chaves_api, "LIMITE_POR_MINUTO", 2)
    assert cliente.get("/api/v1/conta", headers=h).status_code == 200
    assert cliente.get("/api/v1/conta", headers=h).status_code == 200
    r = cliente.get("/api/v1/conta", headers=h)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_envia_ao_tomador_quando_pedido_ou_por_padrao(cliente, sefin, caixa):
    e, s = _pronta(cliente)
    h = _h(_chave(cliente))
    _padrao(cliente, e, s, enviar_email=True)
    r = cliente.post("/api/v1/nfse", headers=h, json={
        "valor": 10, "tomador": {"documento": CLIENTE, "nome": "Tomador", "email": "fin@tomador.com.br"}})
    assert r.status_code == 201 and r.json()["email"]["situacao"] == "enviado"
    assert caixa.enviados[0]["para"] == ["fin@tomador.com.br"]
    nid = r.json()["id"]
    # Pedido explícito sem destino: recusa antes de emitir
    enviadas = len(sefin.recebidas)
    r = cliente.post("/api/v1/nfse", headers=h, json={"valor": 10, "enviar_email": True,
                                                       "tomador": {"documento": e["cnpj"], "nome": "Sem e-mail"}})
    assert r.status_code == 422 and "email_para" in r.json()["detail"] and len(sefin.recebidas) == enviadas
    r = cliente.post(f"/api/v1/nfse/{nid}/email", headers=h, json={"para": "outro@x.com"})
    assert r.status_code == 200 and caixa.enviados[-1]["para"] == ["outro@x.com"]


def test_envio_mensal_dos_xmls(cliente, sefin, caixa):
    from app.core.db import nova_sessao
    from app.emissor import envio_mensal
    from app.models import NotaEmitida
    e, s = _pronta(cliente)
    _padrao(cliente, e, s)
    h = _h(_chave(cliente))
    ids = [cliente.post("/api/v1/nfse", headers=h, json={"valor": v, "tomador": {"documento": CLIENTE, "nome": "T"}}).json()["id"]
           for v in (100, 250)]
    with nova_sessao() as db:  # as notas do teste saem na homologação; o envio mensal leva só as de produção
        for i in ids:
            db.get(NotaEmitida, i).ambiente = 1
        db.commit()
    r = cliente.put(f"/api/desenvolvedor/empresas/{e['id']}/envio-mensal", json={"ativo": True, "para": "sem-arroba"})
    assert r.status_code == 422
    r = cliente.put(f"/api/desenvolvedor/empresas/{e['id']}/envio-mensal",
                    json={"ativo": True, "para": "contador@escritorio.com.br"})
    assert r.status_code == 200, r.text
    mes = f"{envio_mensal.hoje():%Y-%m}"
    assert r.json()["proximo"]["mes"] == mes  # ligado hoje: o primeiro envio é o deste mês, no dia 1º seguinte
    ano, m = (int(x) for x in mes.split("-"))
    dia1 = date(ano + (m == 12), m % 12 + 1, 1)
    with nova_sessao() as db:
        assert envio_mensal.processar(db, envio_mensal.hoje()) == 0  # ainda não virou o mês
        assert envio_mensal.processar(db, dia1) == 1
        assert envio_mensal.processar(db, dia1) == 0  # não manda duas vezes
    m_ = caixa.enviados[0]
    assert m_["para"] == ["contador@escritorio.com.br"] and f"{m:02d}/{ano}" in m_["assunto"]
    nome, conteudo, tipo = m_["anexos"][0]
    assert tipo == "application/zip" and nome == f"NFS-e_{e['cnpj']}_{mes}.zip"
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    xmls = [n for n in z.namelist() if n.startswith("autorizadas/")]
    assert len(xmls) == 2 and "resumo.csv" in z.namelist()
    assert "350,00" in m_["texto"] and "Notas autorizadas: 2" in m_["texto"]
    hist = cliente.get("/api/desenvolvedor/empresas").json()[0]["envio_mensal"]["historico"]
    assert hist[0]["situacao"] == "enviado" and hist[0]["notas"] == 2 and hist[0]["automatico"]
    # Enviar agora um mês sem nota
    r = cliente.post(f"/api/desenvolvedor/empresas/{e['id']}/envio-mensal/enviar", json={"mes": "2026-01"})
    assert r.status_code == 200 and r.json()["notas"] == 0
    assert "Não houve NFS-e" in caixa.enviados[-1]["texto"]


def test_envio_mensal_tenta_de_novo_e_desiste(cliente, sefin, caixa):
    from app.core.db import nova_sessao
    from app.emissor import envio_mensal
    from app.models import EnvioMensal
    e, _ = _pronta(cliente)
    cliente.put(f"/api/desenvolvedor/empresas/{e['id']}/envio-mensal", json={"ativo": True, "para": "c@x.com"})
    caixa.falhar = True
    dia = date(2030, 1, 1)
    with nova_sessao() as db:
        for _ in range(envio_mensal.MAX_TENTATIVAS + 2):
            envio_mensal.processar(db, dia)
        cfg = db.get(EnvioMensal, e["id"])
        assert cfg.tentativas == envio_mensal.MAX_TENTATIVAS and cfg.ultimo_mes != "2029-12" and "SMTP" in cfg.ultimo_erro
        caixa.falhar = False
        assert envio_mensal.processar(db, date(2030, 2, 1)) == 1  # mês seguinte: tenta de novo do zero


def _empresa_por_procuracao(cliente):
    from tests.test_empresas import _contabilidade, _empresa
    assert _contabilidade(cliente).status_code == 200
    e = _empresa(cliente, dados_brasilapi='{"opcao_pelo_simples": true, "codigo_municipio_ibge": 5300108}').json()["empresa"]
    cliente.put("/api/emissor/empresas/emissao", json={"empresa_ids": [e["id"]], "emite": True})
    s = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos",
                     json={"descricao": "Honorários", "ctribnac": "171901", "cnbs": "113022100"}).json()
    _padrao(cliente, e, s)
    return e


def test_procuracao_na_homologacao_e_certificado_proprio(cliente, sefin):
    from tests.certs import criar_pfx
    from tests.test_empresas import CONTAB, SENHA
    e = _empresa_por_procuracao(cliente)
    h = _h(_chave(cliente))
    corpo = {"valor": 10, "tomador": {"documento": CONTAB, "nome": "Tomador"}}
    # Procuração vale na API, mas a homologação da Sefin não reconhece procuração (E0718)
    conta = cliente.get("/api/v1/conta", headers=h).json()["empresas"][0]
    assert conta["certificado"]["procuracao"] is True and not conta["pronta"]
    assert any("E0718" in p for p in conta["pendencias"])
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 422 and "E0718" in r.json()["detail"] and not sefin.recebidas
    assert cliente.get("/api/desenvolvedor/empresas").json()[0]["certificado"]["procuracao"] is True
    # Certificado do contador (outra raiz) não entra como certificado próprio
    url = f"/api/desenvolvedor/empresas/{e['id']}/certificado"
    r = cliente.put(url, data={"senha": SENHA}, files={"arquivo": ("c.pfx", criar_pfx("CONTAB", cnpj=CONTAB), "application/x-pkcs12")})
    assert r.status_code == 422 and "própria empresa" in r.json()["detail"]
    # Com o e-CNPJ da própria empresa, a homologação também emite
    r = cliente.put(url, data={"senha": SENHA}, files={"arquivo": ("e.pfx", criar_pfx("CLIENTE", cnpj=e["cnpj"]), "application/x-pkcs12")})
    assert r.status_code == 200 and r.json()["titular_doc"] == e["cnpj"] and r.json()["procuracao"] is False
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 201, r.text


def test_procuracao_emite_e_cancela_em_producao(cliente, sefin, monkeypatch):
    from lxml import etree
    from app.core import config as cfgmod
    from tests.test_empresas import CONTAB
    e = _empresa_por_procuracao(cliente)
    monkeypatch.setenv("CONTASK_EMISSOR_PRODUCAO", "true")
    cfgmod.config.cache_clear()
    try:
        cliente.put(f"/api/emissor/empresas/{e['id']}/producao", json={"liberada": True})
        h = _h(_chave(cliente))
        conta = cliente.get("/api/v1/conta", headers=h).json()["empresas"][0]
        assert conta["pronta"] and conta["pendencias"] == [] and conta["certificado"]["procuracao"] is True
        r = cliente.post("/api/v1/nfse", json={"valor": 10, "tomador": {"documento": CONTAB, "nome": "Tomador"}}, headers=h)
        assert r.status_code == 201, r.text
        n = r.json()
        assert n["ambiente"] == "producao" and n["situacao"] == "autorizada"
        r = cliente.post(f"/api/v1/nfse/{n['id']}/cancelamento", headers=h,
                         json={"motivo": "1", "justificativa": "Valor informado errado na nota"})
        assert r.status_code == 200 and r.json()["situacao"] == "cancelada", r.text
        ped = etree.fromstring(sefin.pedidos_evento[-1])  # autor = prestador, assinado pelo procurador
        assert ped.find("{http://www.sped.fazenda.gov.br/nfse}infPedReg/{http://www.sped.fazenda.gov.br/nfse}CNPJAutor").text == e["cnpj"]
    finally:
        monkeypatch.setenv("CONTASK_EMISSOR_PRODUCAO", "false")
        cfgmod.config.cache_clear()


def test_toda_rota_publica_esta_na_documentacao():
    from app.api.publica import rotas_documentadas
    texto = re.sub(r"\{[a-z_]+\}", "{id}", DOC.read_text(encoding="utf-8"))
    faltando = [f"{m} {c}" for m, c in rotas_documentadas() if f"{m} {c}" not in texto]
    assert not faltando, f"Documente na área do desenvolvedor: {faltando}"


def test_nota_substituta_pela_api(cliente, sefin):
    """POST /nfse com substituicao: pelo id ou pela chave; a original fica cancelada e as duas ligadas."""
    from lxml import etree
    from tests.test_emissor_motor import NS
    e, s = _pronta(cliente)
    _padrao(cliente, e, s)
    h = _h(_chave(cliente))
    corpo = {"valor": 100, "tomador": {"documento": CLIENTE, "nome": "Tomador Teste Ltda"}}
    original = cliente.post("/api/v1/nfse", json={**corpo, "referencia": "P-1"}, headers=h).json()
    assert original["situacao"] == "autorizada" and original["substitui"] is None
    # Sem a nota, com as duas formas ou com motivo fora da tabela: 422, nada transmitido
    enviadas = len(sefin.recebidas)
    sub = {"motivo": 99, "justificativa": "Valor do servico informado errado."}
    for ruim in ({**sub}, {**sub, "nota_id": original["id"], "chave_acesso": original["chave_acesso"]},
                 {**sub, "nota_id": original["id"], "motivo": "07"}):
        r = cliente.post("/api/v1/nfse", json={**corpo, "substituicao": ruim}, headers=h)
        assert r.status_code == 422, r.text
    r = cliente.post("/api/v1/nfse", json={**corpo, "substituicao": {**sub, "nota_id": 99999}}, headers=h)
    assert r.status_code == 404
    assert len(sefin.recebidas) == enviadas
    # Pelo id (motivo como número vira "99")
    r = cliente.post("/api/v1/nfse", headers=h,
                     json={**corpo, "valor": 150, "referencia": "P-1-B", "substituicao": {**sub, "nota_id": original["id"]}})
    assert r.status_code == 201, r.text
    nova = r.json()
    assert nova["substitui"] == {"chave_acesso": original["chave_acesso"], "motivo": "99",
                                 "justificativa": "Valor do servico informado errado.", "nota_id": original["id"]}
    inf = etree.fromstring(sefin.recebidas[-1])[0]
    assert inf.find("n:subst/n:chSubstda", NS).text == original["chave_acesso"]
    o = cliente.get(f"/api/v1/nfse/{original['id']}", headers=h).json()
    assert o["situacao"] == "cancelada" and o["substituida_por"]["nota_id"] == nova["id"]
    assert o["cancelamento"]["justificativa"].startswith("Substituída pela NFS-e")
    # A original já foi substituída
    r = cliente.post("/api/v1/nfse", json={**corpo, "substituicao": {**sub, "nota_id": original["id"]}}, headers=h)
    assert r.status_code == 409
    # Pela chave de acesso, substituindo a substituta
    r = cliente.post("/api/v1/nfse", headers=h,
                     json={**corpo, "valor": 160, "substituicao": {**sub, "chave_acesso": nova["chave_acesso"]}})
    assert r.status_code == 201, r.text
    assert r.json()["substitui"]["nota_id"] == nova["id"]
    assert cliente.get(f"/api/v1/nfse/{nova['id']}", headers=h).json()["situacao"] == "cancelada"


def test_motivo_do_cancelamento_como_numero(cliente, sefin):
    e, s = _pronta(cliente)
    _padrao(cliente, e, s)
    h = _h(_chave(cliente))
    n = cliente.post("/api/v1/nfse", json={"valor": 10, "tomador": {"documento": CLIENTE, "nome": "Tomador"}},
                     headers=h).json()
    r = cliente.post(f"/api/v1/nfse/{n['id']}/cancelamento", headers=h,
                     json={"motivo": 5, "justificativa": "Valor informado errado na nota"})
    assert r.status_code == 422 and "motivo" in r.json()["detail"]
    r = cliente.post(f"/api/v1/nfse/{n['id']}/cancelamento", headers=h,
                     json={"motivo": 1, "justificativa": "Valor informado errado na nota"})
    assert r.status_code == 200 and r.json()["situacao"] == "cancelada", r.text
