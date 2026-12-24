"""Tipo da operação do IBS/CBS (tpOper, tpEnteGov e gRefNFSe): E0903 a E0907."""
import io

import pytest
from openpyxl import Workbook, load_workbook

from app.emissor import catalogo_erros
from app.emissor import especiais as esp
from app.emissor import lote
from app.emissor.dps import NT009, PRODUCAO, RESTRITA, DpsInvalida, montar, montar_issnet, validar_xsd
from tests.test_emissor_ibscbs import _presumido, _regular
from tests.test_emissor_issnet import _dados_issnet
from tests.test_emissor_motor import CLIENTE, NS, _assinada, _dados, _emissao, sefin  # noqa: F401


def _chave(base: str = "5300108") -> str:
    b = (base * 8)[:49]
    r = sum(int(c) * (2 + i % 8) for i, c in enumerate(reversed(b))) % 11
    return b + str(0 if r < 2 else 11 - r)


CHAVE = _chave()


def _op(d, ctribnac, tipo=None, ente=None, notas=()):
    d.ctribnac = ctribnac
    d.operacao = (esp.normalizar({"operacao": {"tipo": tipo, "ente_governamental": ente, "notas_referenciadas": list(notas)}},
                                 ctribnac, d.cindop) or {}).get("operacao")
    return d


def _ib(raiz):
    return raiz[0].find("n:IBSCBS", NS)


def _tags(ib):
    return [x.tag.split("}")[1] for x in ib]


@pytest.mark.parametrize("amb", [RESTRITA, PRODUCAO])
def test_tipo_e_notas_de_referencia_passam_no_xsd(amb):
    raiz = _assinada(_op(_regular(amb), "100501", "2", notas=[CHAVE, CHAVE, _chave("3550308")]))
    validar_xsd(raiz, amb)
    ib = _ib(raiz)
    t = _tags(ib)
    assert t[t.index("cIndOp") + 1:][:2] == ["tpOper", "gRefNFSe"] and "tpEnteGov" not in t
    assert [x.text for x in ib.findall("n:gRefNFSe/n:refNFSe", NS)] == [CHAVE, _chave("3550308")]  # sem repetir


@pytest.mark.parametrize("amb", [RESTRITA, PRODUCAO])
def test_compra_de_governo_vale_para_qualquer_servico(amb):
    raiz = _assinada(_op(_regular(amb), "171901", "1", ente="4"))
    validar_xsd(raiz, amb)
    ib = _ib(raiz)
    assert ib.findtext("n:tpOper", namespaces=NS) == "1" and ib.findtext("n:tpEnteGov", namespaces=NS) == "4"


@pytest.mark.parametrize("cod", ["100501", "100502", "150901", "171201", "250501"])
def test_servicos_da_lista_exigem_o_tipo(cod):
    with pytest.raises(DpsInvalida, match="E0903"):
        montar(_op(_regular(PRODUCAO), cod))
    assert _ib(montar(_op(_regular(PRODUCAO), cod, "5"))).findtext("n:tpOper", namespaces=NS) == "5"


def test_arrendamento_e_cessao_saem_do_tipo_no_leiaute_novo():
    for cod in ("150901", "250501"):
        d = _op(_regular(PRODUCAO), cod, "5")
        assert _ib(montar(d, leiaute=NT009)).find("n:tpOper", NS) is None
        d = _op(_regular(PRODUCAO), cod, "5", ente="1")
        assert _ib(montar(d, leiaute=NT009)).findtext("n:tpOper", namespaces=NS) == "5"


def test_nao_vai_quando_nao_se_aplica():
    assert _op(_regular(PRODUCAO), "171901", "5").operacao is None  # E0904
    d = _op(_dados(PRODUCAO, op="3"), "100501")  # Simples: sem o grupo IBS/CBS, nada a exigir
    assert _ib(montar(d)) is None


def test_nota_de_referencia():
    for tipo in "23":
        with pytest.raises(DpsInvalida, match="E0905"):
            montar(_op(_regular(PRODUCAO), "100501", tipo))
    for tipo in "145":
        with pytest.raises(ValueError, match="E0906"):
            _op(_regular(PRODUCAO), "100501", tipo, notas=[CHAVE])
    errada = CHAVE[:49] + str((int(CHAVE[49]) + 1) % 10)
    for c in (errada, CHAVE[:49]):
        with pytest.raises(ValueError, match="E0907"):
            _op(_regular(PRODUCAO), "100501", "2", notas=[c])


def test_compra_de_governo_exige_tomador_com_cnpj():
    d = _op(_regular(PRODUCAO), "171901", "1", ente="1")
    d.tomador.documento = "52998224725"
    with pytest.raises(DpsInvalida, match="órgão público"):
        montar(d)


def test_issnet_leva_o_tipo_ate_do_simples():
    d = _dados_issnet()
    with pytest.raises(DpsInvalida, match="E0903"):
        montar_issnet(_op(d, "100501"))
    ib = _ib(montar_issnet(_op(d, "100501", "3", ente="3", notas=[CHAVE])))
    t = _tags(ib)
    i = t.index("cIndOp")
    assert t[i:i + 5] == ["cIndOp", "tpOper", "gRefNFSe", "tpEnteGov", "indDest"]


def test_catalogo_tem_solucao_na_tela():
    for cod in ("E0903", "E0904", "E0905", "E0907"):
        assert catalogo_erros.CATALOGO[cod]["quem"] == "cliente"


TOMADOR = {"documento": CLIENTE, "nome": "Prefeitura Teste", "cep": "01310100", "cod_municipio": "3550308",
           "logradouro": "Avenida Paulista", "numero": "1000", "bairro": "Bela Vista"}


def _empresa(cliente):
    e, s = _presumido(cliente)
    r = cliente.put(f"/api/emissor/servicos/{s['id']}", json={"descricao": "Intermediação de imóveis", "ctribnac": "100501",
                                                              "cnbs": "113022100", "cindop": "100301", "cclasstrib": "000001"})
    assert r.status_code == 200, r.text
    return e, s


def test_emite_pela_tela_guarda_e_le_de_volta_do_xml(cliente, sefin):
    e, s = _empresa(cliente)
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, tomador=TOMADOR))
    assert r.status_code == 422 and "E0903" in r.json()["detail"] and sefin.recebidas == []
    op = {"tipo": "2", "ente_governamental": "4", "notas_referenciadas": [CHAVE]}
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, tomador=TOMADOR, operacao=op))
    assert r.status_code == 201, r.text
    assert r.json()["operacao"] == op
    from app.api.emissor_notas import modelo_do_xml
    assert modelo_do_xml(sefin.recebidas[-1])["operacao"] == op


def test_recorrencia_nao_aceita_tipo_que_cita_outra_nota(cliente, sefin):
    e, s = _empresa(cliente)
    dados = {k: v for k, v in _emissao(e, s, tomador=TOMADOR).items() if k not in ("empresa_id", "competencia")}
    corpo = {"empresa_id": e["id"], "nome": "Mensal", "dia": 5, "competencia": "atual", "dados": {
        **dados, "descricao": "Intermediação", "operacao": {"tipo": "2", "notas_referenciadas": [CHAVE]}}}
    r = cliente.post("/api/emissor/recorrentes", json=corpo)
    assert r.status_code == 422 and "nota anterior" in r.json()["detail"]
    corpo["dados"]["operacao"] = {"tipo": "5"}
    assert cliente.post("/api/emissor/recorrentes", json=corpo).status_code == 201


def test_lote_tem_as_colunas_so_fora_do_simples(cliente, sefin):
    from tests.test_emissor_motor import _pronta
    from tests.test_emissor_lote import _analisar
    simples, _ = _pronta(cliente)
    url = f"/api/emissor/empresas/{simples['id']}/lote/modelo?tipo=cadastrado"
    cab = lambda: [c.value for c in load_workbook(io.BytesIO(cliente.get(url).content))["Notas"][1]]  # noqa: E731
    assert "Tipo da operação (IBS/CBS)" not in cab()
    cfg = cliente.get(f"/api/emissor/empresas/{simples['id']}").json()["config"]
    base = {k: cfg[k] for k in ("inscricao_municipal", "op_simples", "reg_ap_trib_sn", "reg_esp_trib", "serie", "proximo_numero")}
    cliente.put(f"/api/emissor/empresas/{simples['id']}/config",
                json={**base, "regime_tributario": "presumido", "cod_municipio": "3304557"})
    assert "Tipo da operação (IBS/CBS)" in cab()
    cols = lote.colunas("codigos", tuple(lote.GRUPOS_COLUNAS))
    linha = {"valor": 100, "tomador_doc": CLIENTE, "tomador_nome": "Prefeitura", "ctribnac": "100501", "cnbs": "113022100",
             "descricao": "Intermediação", "cindop": "030101", "cclasstrib": "000001",
             "operacao_tipo": lote.TIPOS_OPERACAO_CURTOS["2"], "operacao_ente": "4 - Município", "operacao_notas": f"{CHAVE}; {_chave('3550308')}"}
    wb = Workbook()
    wb.active.title = "Notas"
    wb.active.append([t for _, t, _, _ in cols])
    wb.active.append([linha.get(k) for k, _, _, _ in cols])
    buf = io.BytesIO()
    wb.save(buf)
    item = _analisar(cliente, simples, buf.getvalue()).json()["linhas"][0]
    assert item["corpo"], item["problemas"]
    assert item["corpo"]["operacao"] == {"tipo": "2", "ente_governamental": "4", "notas_referenciadas": [CHAVE, _chave("3550308")]}, item


def test_listas_da_planilha_cabem_no_excel():
    assert len(",".join(lote.TIPOS_OPERACAO_CURTOS.values())) <= 253
    assert not any("," in v for v in lote.TIPOS_OPERACAO_CURTOS.values())


def test_api_publica_emite_com_operacao(cliente, sefin):
    from tests.test_api_publica import _chave as chave_api, _h
    _, s = _empresa(cliente)
    h = _h(chave_api(cliente))
    corpo = {"valor": 100, "servico_id": s["id"], "tomador": {
        "documento": CLIENTE, "nome": "Prefeitura Teste", "endereco": {
            "cep": "01310100", "codigo_municipio": "3550308", "logradouro": "Avenida Paulista", "numero": "1000",
            "bairro": "Bela Vista"}}}
    r = cliente.post("/api/v1/nfse", json=corpo, headers=h)
    assert r.status_code == 422 and "E0903" in r.text
    op = {"tipo": "3", "ente_governamental": None, "notas_referenciadas": [CHAVE]}
    r = cliente.post("/api/v1/nfse", json={**corpo, "operacao": op}, headers=h)
    assert r.status_code in (200, 201), r.text
    assert r.json()["operacao"] == op


def test_simples_ignora_o_tipo_da_operacao(cliente, sefin):
    from tests.test_emissor_motor import _pronta
    e, s = _pronta(cliente)
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, operacao={"tipo": "5", "ente_governamental": "1"}))
    assert r.status_code == 201, r.text
    assert r.json()["operacao"] is None and b"tpOper" not in sefin.recebidas[-1]


def test_assistente_avisa_e_mostra_o_tipo_no_resumo(cliente, sefin):
    from sqlalchemy import select

    from app.assistente.ferramentas import Contexto, preparar_nota
    from app.core.db import nova_sessao
    from app.models import Usuario
    e, _ = _empresa(cliente)
    with nova_sessao() as db:
        u = db.scalar(select(Usuario).where(Usuario.escritorio_id.is_not(None)))
        ctx = Contexto(db, u.escritorio_id, u.id, "mcp")
        base = {"valor": 100, "cnpj_prestador": e["cnpj"], "tomador_documento": CLIENTE, "tomador_nome": "Prefeitura"}
        r = preparar_nota(ctx, **base)
        assert r["pronta"] is False and any("E0903" in p for p in r["problemas"])
        r = preparar_nota(ctx, **base, operacao={"tipo": "1", "ente_governamental": "4"})
        texto = str(r)
        assert "Compra de governo: Município" in texto or r["pronta"] is False, r
        assert not any("E0903" in p for p in r.get("problemas", []))
