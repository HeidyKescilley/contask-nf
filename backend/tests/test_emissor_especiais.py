"""Grupos que o código do serviço exige na DPS: obra (E0370), atividade de evento (E0390) e imóvel (E0932)."""
import pytest
from lxml import etree

from app.emissor import assinatura
from app.emissor import especiais as esp
from app.emissor.dps import (
    NT004, NT009, PRODUCAO, RESTRITA, DpsInvalida, montar, montar_issnet, validar_xsd, validar_xsd_issnet,
)
from app.emissor.issnet import mensagens as issnet_msg
from tests.certs import criar_pfx
from tests.test_emissor_cadastros import OUTRO
from tests.test_emissor_ibscbs import _regular
from tests.test_emissor_issnet import _dados_issnet
from tests.test_emissor_motor import NS, _assinada, _dados, _emissao, _pronta, sefin  # noqa: F401
from tests.test_empresas import SENHA

END = {"cep": "70040-010", "cod_municipio": "5300108", "logradouro": "SBS Quadra 2", "numero": "10",
       "bairro": "Asa Sul"}
EVENTO = {"nome": "Feira do Livro", "inicio": "2026-11-01", "fim": "2026-11-05", "endereco": END}


def _com(d, ctribnac, cindop=None, **grupos):
    d.ctribnac = ctribnac
    if cindop:
        d.cindop = cindop
    norm = esp.normalizar(grupos, d.ctribnac, d.cindop) or {}
    for g in esp.GRUPOS:
        setattr(d, g, norm.get(g))
    return d


def _filhos(el):
    return [c.tag.split("}")[1] for c in el]


def test_quais_codigos_pedem_cada_grupo():
    assert esp.grupos("070201", None) == ["obra"]
    assert esp.grupos("141404", "020201") == ["obra"]  # obra: o grupo imóvel é proibido (E0931)
    assert esp.grupos("120101", None) == ["evento"] and esp.grupos("171001", None) == ["evento"]
    assert esp.grupos("171901", "100301") == []
    assert esp.grupos("070901", "020201") == ["imovel"] and esp.grupos("100501", "020301") == ["imovel"]


def test_normalizar_limpa_e_descarta_o_que_o_codigo_nao_pede():
    n = esp.normalizar({"obra": {"cno": "51.234.56789/01", "endereco": END}, "evento": EVENTO}, "070201", None)
    assert set(n) == {"obra"} and n["obra"]["cno"] == "512345678901"
    assert n["obra"]["endereco"]["cep"] == "70040010"
    assert esp.normalizar({"evento": EVENTO}, "171901", None) is None
    for dados, msg in (({"obra": {"cib": "123"}}, "8 caracteres"),
                       ({"obra": {"endereco": {**END, "numero": ""}}}, "logradouro, número e bairro"),
                       ({"obra": {"endereco": {**END, "cep": "700"}}}, "CEP")):
        with pytest.raises(ValueError, match=msg):
            esp.normalizar(dados, "070201", None)
    with pytest.raises(ValueError, match="anterior"):
        esp.normalizar({"evento": {**EVENTO, "fim": "2026-10-01"}}, "120101", None)


@pytest.mark.parametrize("leiaute", [NT004, NT009])
@pytest.mark.parametrize("obra", [{"cno": "512345678901"}, {"cib": "1234567X", "inscricao_imobiliaria": "99"},
                                  {"endereco": END}])
def test_obra_nos_dois_leiautes(app_teste, leiaute, obra):
    d = _com(_dados(), "070201", obra=obra)
    raiz = montar(d, leiaute)
    chave, cert = assinatura.carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)
    assinatura.assinar(raiz, raiz[0], chave, cert)
    validar_xsd(raiz, RESTRITA, leiaute=leiaute)
    s = raiz[0].find("n:serv", NS)
    assert _filhos(s)[-1] == "obra"
    o = s.find("n:obra", NS)
    assert _filhos(o) == (["inscImobFisc"] if "inscricao_imobiliaria" in obra else []) + \
        [{"cno": "cObra", "cib": "cCIB", "endereco": "end"}[next(k for k in obra if k != "inscricao_imobiliaria")]]


@pytest.mark.parametrize("leiaute", [NT004, NT009])
def test_evento_nos_dois_leiautes(app_teste, leiaute):
    d = _com(_dados(), "171001", evento=EVENTO)
    raiz = montar(d, leiaute)
    chave, cert = assinatura.carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)
    assinatura.assinar(raiz, raiz[0], chave, cert)
    validar_xsd(raiz, RESTRITA, leiaute=leiaute)
    ev = raiz[0].find("n:serv/n:atvEvento", NS)
    assert _filhos(ev) == ["xNome", "dtIni", "dtFim", "end"]
    assert ev.find("n:end/n:CEP", NS).text == "70040010"
    # só com a identificação dada pelo município
    d = _com(_dados(), "120101", evento={**EVENTO, "endereco": None, "identificacao": "EVT-2026/77"})
    assert _filhos(montar(d, leiaute)[0].find("n:serv/n:atvEvento", NS))[-1] == "idAtvEvt"


@pytest.mark.parametrize("amb", [RESTRITA, PRODUCAO])
@pytest.mark.parametrize("imovel", [{"endereco": END}, {"cib": "1234567X"}])
def test_imovel_no_ibscbs(app_teste, amb, imovel):
    d = _com(_regular(amb, cindop="020201", cclasstrib="200046"), "070901", imovel=imovel)
    raiz = _assinada(d)
    validar_xsd(raiz, amb)
    im = raiz[0].find("n:IBSCBS/n:imovel", NS)
    if amb == RESTRITA:  # NT 009: município e unidade imobiliária
        assert im.find("n:cMun", NS).text == "5300108"
        assert im.find("n:gUnidImob", NS) is not None
    else:
        assert _filhos(im) == ["end" if "endereco" in imovel else "cCIB"]


def test_sem_os_grupos_a_sefin_recusaria(app_teste):
    with pytest.raises(DpsInvalida, match="E0370"):
        montar(_com(_dados(), "070201"))
    with pytest.raises(DpsInvalida, match="E0390"):
        montar(_com(_dados(), "120101"))
    with pytest.raises(DpsInvalida, match="E0932"):
        montar(_com(_regular(RESTRITA, cindop="020201", cclasstrib="200046"), "070901"))
    # Simples: o grupo IBSCBS não vai, então o imóvel não é pedido
    montar(_com(_dados(), "070901", cindop="020201"))
    # CEP da obra em outro município que o local da prestação (E0380)
    with pytest.raises(DpsInvalida, match="E0380"):
        montar(_com(_dados(), "070201", obra={"endereco": {**END, "cod_municipio": "5208707"}}))


def test_grupos_no_issnet(app_teste):
    d = _com(_dados_issnet(), "171001", evento=EVENTO)
    raiz = montar_issnet(d)
    chave, cert = assinatura.carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)
    assinatura.assinar(raiz, raiz[0], chave, cert, assinatura.ISSNET)
    validar_xsd_issnet(etree.fromstring(issnet_msg.gerar_nfse(raiz).encode("utf-8")))
    assert raiz[0].find("n:serv/n:atvEvento/n:end/n:endNac/n:cMun", NS).text == "5300108"
    # obra e imóvel
    d = _com(_dados_issnet(cindop="020201", cclasstrib="200046"), "070901", imovel={"endereco": END})
    raiz = montar_issnet(d)
    assinatura.assinar(raiz, raiz[0], chave, cert, assinatura.ISSNET)
    validar_xsd_issnet(etree.fromstring(issnet_msg.gerar_nfse(raiz).encode("utf-8")))
    # no ISSNet o endereço é obrigatório (sem a opção de CNO ou CIB)
    with pytest.raises(DpsInvalida, match="endereço da obra"):
        montar_issnet(_com(_dados_issnet(), "070201", obra={"cno": "512345678901"}))


def test_emissao_com_obra_pela_api(cliente, sefin):
    e, _ = _pronta(cliente)
    s = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos",
                     json={"descricao": "Reforma", "ctribnac": "070201", "cnbs": "101011100"}).json()
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s))
    assert r.status_code == 422 and "E0370" in r.text
    obra = {"cno": "51.234.56789/01", "endereco": {**END, "cod_municipio": None}}
    r = cliente.post("/api/emissor/notas", json=_emissao(e, s, obra=obra, evento=EVENTO))
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["obra"]["cno"] == "512345678901" and n["evento"] is None
    assert etree.fromstring(sefin.recebidas[-1])[0].find("n:serv/n:obra/n:cObra", NS).text == "512345678901"
