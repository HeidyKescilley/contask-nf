"""Prefeitura de São Paulo: mensagens, assinatura do RPS, cliente SOAP e o canal no motor (Prefeitura simulada)."""
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

import httpx
import pytest
from lxml import etree

from app.core.db import nova_sessao
from app.emissor import motor
from app.emissor.assinatura import carregar_chave
from app.emissor.saopaulo import envio, mensagens, rps as R, soap
from app.models import EmissorEmpresa, NotaEmitida
from tests.certs import criar_pfx
from tests.test_emissor_cadastros import OUTRO
from tests.test_empresas import CLIENTE, SENHA

NS = soap.NS


def _chave():
    return carregar_chave(criar_pfx("EMPRESA PROPRIA LTDA", cnpj=OUTRO), SENHA)


def _rps(**campos):
    base = dict(inscricao_prestador="75155923", serie="1", numero=7, emissao=date(2026, 12, 24),
                codigo_servico="02919", aliquota=Decimal("2.9"), valor=Decimal("100"), discriminacao="Serviço",
                nbs="115022000", cindop="100301", cclasstrib="000001",
                tomador=R.TomadorSP(documento=CLIENTE, nome="Tomador", cod_municipio="3550308", uf="SP", cep="01001000"))
    return R.RpsSP(**{**base, **campos})


# ---------------------------------------------------------------------------
# Mensagens
# ---------------------------------------------------------------------------

def test_texto_da_assinatura_do_rps_segue_o_manual():
    # exemplo do manual 4.3.2 (CCM 31000000, série OL03, RPS 1, CNPJ do tomador)
    r = _rps(inscricao_prestador="31000000", serie="OL03", numero=1, emissao=date(2007, 1, 1),
             valor=Decimal("20500"), deducoes=Decimal("5000"), codigo_servico="2658",
             tomador=R.TomadorSP(documento="13167474254"))
    assert R.texto_assinatura(r) == ("000031000000OL03 00000000000120070101TNN" + "000000002050000" + "000000000500000"
                                     + "02658" + "1" + "00013167474254")
    sem = _rps(tomador=None, iss_retido=True)
    assert R.texto_assinatura(sem).endswith("S" + "000000000010000" + "000000000000000" + "02919" + "3" + "0" * 14)


def test_rps_versao_2_no_formato_aceito_pela_producao():
    chave, cert = _chave()
    ped = R.pedido_lote(OUTRO, _rps(), chave)
    assert ped.tag == f"{{{NS}}}PedidoEnvioLoteRPS" and ped.nsmap == {"p1": NS}
    cab, rps = ped[0], ped[1]
    assert cab.get("Versao") == "2" and cab.find("CPFCNPJRemetente/CNPJ").text == OUTRO
    assert [e.tag for e in cab][1:] == ["transacao", "dtInicio", "dtFim", "QtdRPS"]
    nomes = [e.tag for e in rps]
    assert nomes[:3] == ["Assinatura", "ChaveRPS", "TipoRPS"] and rps.find("Assinatura").text
    assert "ValorFinalCobrado" in nomes and "ValorInicialCobrado" not in nomes  # erro 640 na produção
    assert nomes.index("Discriminacao") < nomes.index("ValorFinalCobrado") < nomes.index("NBS") < nomes.index("IBSCBS")
    assert rps.find("AliquotaServicos").text == "0.029" and rps.find("CodigoServico").text == "2919"
    ib = rps.find("IBSCBS")
    assert [e.tag for e in ib] == ["finNFSe", "indFinal", "cIndOp", "indDest", "valores"]
    assert ib.find("valores/trib/gIBSCBS/cClassTrib").text == "000001"
    soap.assinar(ped, chave, cert)
    assert soap.conferir(ped)


def test_validacao_do_rps():
    for campos, trecho in (({"inscricao_prestador": ""}, "CCM"), ({"codigo_servico": ""}, "código de serviço"),
                           ({"nbs": ""}, "NBS"), ({"cindop": None}, "IBS/CBS"), ({"valor": Decimal("0")}, "valor"),
                           ({"aliquota": Decimal("6")}, "alíquota")):
        with pytest.raises(R.RpsInvalido, match=trecho):
            R.montar_rps(_rps(**campos))


def test_cancelamento_e_consultas():
    chave, _ = _chave()
    c = R.pedido_cancelamento(OUTRO, "75155923", 123, chave)
    assert c[0].find("transacao").text == "true"  # "Transacao" dá erro de esquema
    assert c.find("Detalhe/ChaveNFe/NumeroNFe").text == "123" and c.find("Detalhe/AssinaturaCancelamento").text
    p = mensagens.pedido_por_rps(OUTRO, "75155923", "1", 7)
    assert [e.tag for e in p.find("Detalhe/ChaveRPS")] == ["InscricaoPrestador", "SerieRPS", "NumeroRPS"]
    with pytest.raises(ValueError):
        mensagens.pedido_periodo(OUTRO, OUTRO, "1", date(2026, 1, 1), date(2026, 3, 1))


# ---------------------------------------------------------------------------
# Prefeitura simulada
# ---------------------------------------------------------------------------

def _retorno(raiz: str, corpo: str, sucesso=True) -> str:
    return (f'<{raiz} xmlns="{NS}"><Cabecalho xmlns="" Versao="1"><Sucesso>{"true" if sucesso else "false"}'
            f'</Sucesso></Cabecalho>{corpo}</{raiz}>')


class PrefeituraSimulada:
    def __init__(self):
        self.modo = "ok"
        self.notas: dict[tuple, int] = {}   # (série, número do RPS) -> número da NFS-e
        self.cancelamentos: list[int] = []
        self.metodos: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        env = etree.fromstring(req.content)
        metodo = etree.QName(env[0][0]).localname.removesuffix("Request")
        self.metodos.append(metodo)
        ped = etree.fromstring(env[0][0].find(f"{{{NS}}}MensagemXML").text.encode())
        assert soap.conferir(ped)
        if metodo == "EnvioLoteRPS":
            if self.modo == "cai_antes":
                raise httpx.ConnectError("caiu")
            rps = ped.find("RPS")
            if self.modo == "rejeita":
                return self._ok(_retorno("RetornoEnvioLoteRPS",
                                         "<Erro xmlns=''><Codigo>307</Codigo><Descricao>Código de serviço inválido</Descricao></Erro>", False))
            k = (rps.find("ChaveRPS/SerieRPS").text, int(rps.find("ChaveRPS/NumeroRPS").text))
            num = self.notas.setdefault(k, 100 + len(self.notas))
            if self.modo == "cai_depois":
                raise httpx.ReadTimeout("caiu")
            return self._ok(_retorno("RetornoEnvioLoteRPS", self._chave(k, num)))
        if metodo == "ConsultaNFe":
            ch = ped.find("Detalhe/ChaveRPS")
            k = (ch.find("SerieRPS").text, int(ch.find("NumeroRPS").text))
            if k not in self.notas:
                return self._ok(_retorno("RetornoConsulta", ""))
            n = self.notas[k]
            return self._ok(_retorno("RetornoConsulta",
                                     f"<NFe xmlns=''><ChaveNFe><InscricaoPrestador>75155923</InscricaoPrestador>"
                                     f"<NumeroNFe>{n}</NumeroNFe><CodigoVerificacao>ABCD1234</CodigoVerificacao>"
                                     f"<ChaveNotaNacional>{'3' * 50}</ChaveNotaNacional></ChaveNFe><StatusNFe>N</StatusNFe></NFe>"))
        if metodo == "CancelamentoNFe":
            self.cancelamentos.append(int(ped.find("Detalhe/ChaveNFe/NumeroNFe").text))
            return self._ok(_retorno("RetornoCancelamentoNFe", ""))
        if metodo == "ConsultaCNPJ":
            return self._ok(_retorno("RetornoConsultaCNPJ",
                                     "<Detalhe xmlns=''><InscricaoMunicipal>75155923</InscricaoMunicipal>"
                                     "<EmiteNFe>true</EmiteNFe></Detalhe>"))
        raise AssertionError(metodo)

    @staticmethod
    def _chave(k, num):
        return (f"<ChaveNFeRPS xmlns=''><ChaveNFe><InscricaoPrestador>75155923</InscricaoPrestador><NumeroNFe>{num}"
                f"</NumeroNFe><CodigoVerificacao>ABCD1234</CodigoVerificacao><ChaveNotaNacional>{'3' * 50}"
                f"</ChaveNotaNacional></ChaveNFe><ChaveRPS><InscricaoPrestador>75155923</InscricaoPrestador>"
                f"<SerieRPS>{k[0]}</SerieRPS><NumeroRPS>{k[1]}</NumeroRPS></ChaveRPS></ChaveNFeRPS>")

    @staticmethod
    def _ok(retorno: str) -> httpx.Response:
        return httpx.Response(200, content=(
            f'<soap:Envelope xmlns:soap="{soap.NS_SOAP}"><soap:Body><R xmlns="{NS}"><RetornoXML>{escape(retorno)}'
            f'</RetornoXML></R></soap:Body></soap:Envelope>').encode())


def test_cliente_le_retorno_e_trata_falhas():
    sim = PrefeituraSimulada()
    chave, cert = _chave()
    with soap.ClienteSaoPaulo(transport=httpx.MockTransport(sim), chave=chave, cert=cert) as cli:
        r = cli.chamar("ConsultaCNPJ", mensagens.pedido_cnpj(OUTRO, OUTRO))
        assert r.ok and mensagens.inscricoes(r) == [("75155923", True)]
    with pytest.raises(soap.ErroSaoPaulo):
        soap.ler_resposta(b"<html>")
    with pytest.raises(ValueError):
        soap.envelope("ApagarTudo", "<x/>", 1)


@pytest.fixture()
def prefeitura(monkeypatch):
    sim = PrefeituraSimulada()
    monkeypatch.setattr(motor, "producao_disponivel", lambda: True)
    chave, cert = _chave()
    monkeypatch.setattr(envio, "fabrica",
                        lambda pfx, senha: soap.ClienteSaoPaulo(transport=httpx.MockTransport(sim), chave=chave, cert=cert))
    monkeypatch.setattr(envio, "_xml_nacional", lambda *a: None)  # a nota ainda não chegou ao ADN
    monkeypatch.setattr(motor, "fabrica_cliente", lambda *a: pytest.fail("não pode chamar a Sefin"))
    return sim


def _sp(cliente, ccm="75155923", ctribmun="02919"):
    from tests.test_emissor_issnet import _config
    from tests.test_emissor_motor import _pronta
    e, _ = _pronta(cliente)
    with nova_sessao() as db:
        db.get(EmissorEmpresa, e["id"]).cod_municipio = "3550308"
        db.commit()
    _config(cliente, e, op_simples="1", reg_ap_trib_sn=None, inscricao_municipal=ccm, regime_tributario="presumido")
    s = cliente.post(f"/api/emissor/empresas/{e['id']}/servicos",
                     json={"descricao": "Licença de software", "ctribnac": "010501", "cnbs": "115022000",
                           "ctribmun": ctribmun, "cindop": "100301", "cclasstrib": "000001"}).json()
    return e, s


def _nota(e, s):
    return {"empresa_id": e["id"], "servico_id": s["id"], "competencia": "2026-12-24", "valor": "100.00",
            "aliquota_iss": "2.9", "tomador": {"documento": CLIENTE, "nome": "Tomador Teste Ltda", "cep": "01001000",
                                               "cod_municipio": "3550308", "logradouro": "Praça da Sé", "numero": "S/N", "bairro": "Sé"}}


def test_canal_de_sao_paulo():
    cfg = EmissorEmpresa(cod_municipio="3550308", op_simples="1")
    assert motor.canal(cfg) == motor.PREFEITURA_SP
    assert motor.canal(EmissorEmpresa(cod_municipio="3550308", op_simples="3")) == motor.NACIONAL  # Simples: nacional
    assert motor.nome_canal(motor.PREFEITURA_SP) == "Prefeitura de São Paulo"


def test_emissao_pela_prefeitura_e_cancelamento(cliente, prefeitura):
    e, s = _sp(cliente)
    item = cliente.get(f"/api/emissor/empresas/{e['id']}").json()
    assert item["canal"] == "sao_paulo" and item["pronta"], item["pendencias"]
    r = cliente.post("/api/emissor/notas", json=_nota(e, s))
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["situacao"] == "autorizada" and n["canal"] == "sao_paulo" and n["numero_nfse"] == "100"
    assert n["chave"] == "3" * 50 and "Ambiente Nacional" in n["mensagem"]
    assert cliente.post("/api/emissor/notas", json=_nota(e, s)).json()["numero"] == n["numero"] + 1
    r = cliente.post(f"/api/emissor/notas/{n['id']}/cancelar", json={"motivo": "1", "justificativa": "Erro no valor do serviço"})
    assert r.status_code == 200, r.text
    assert r.json()["situacao"] == "cancelada" and prefeitura.cancelamentos == [100]


def test_rejeicao_e_falha_de_rede_conferem_antes_de_reenviar(cliente, prefeitura):
    e, s = _sp(cliente)
    prefeitura.modo = "rejeita"
    n = cliente.post("/api/emissor/notas", json=_nota(e, s)).json()
    assert n["situacao"] == "rejeitada" and "307" in n["mensagem"]
    prefeitura.modo = "cai_depois"  # gerou a nota, a resposta não chegou: a consulta pelo RPS acha
    n2 = cliente.post("/api/emissor/notas", json=_nota(e, s)).json()
    assert n2["situacao"] == "autorizada" and len(prefeitura.notas) == 1
    prefeitura.modo = "cai_antes"
    n3 = cliente.post("/api/emissor/notas", json=_nota(e, s)).json()
    assert n3["situacao"] == "pendente" and "pode reenviar" in n3["mensagem"]
    prefeitura.modo = "ok"
    r = cliente.post(f"/api/emissor/notas/{n3['id']}/reenviar")
    assert r.status_code == 200, r.text
    assert r.json()["situacao"] == "autorizada" and len(prefeitura.notas) == 2


def test_pendencias_de_sao_paulo(cliente, prefeitura):
    e, s = _sp(cliente, ccm=None)
    with nova_sessao() as db:  # sem certificado próprio: procuração não vale na Prefeitura
        from app.models import Empresa
        emp = db.get(Empresa, e["id"])
        emp.modo_certificado, emp.certificado_id = "contabilidade", None
        db.commit()
    item = cliente.get(f"/api/emissor/empresas/{e['id']}").json()
    assert not item["pronta"] and any("própria" in p for p in item["pendencias"])
    assert prefeitura.metodos == []


def test_ccm_e_descoberto_pelo_cnpj(cliente, prefeitura):
    e, s = _sp(cliente, ccm=None)
    r = cliente.post("/api/emissor/notas", json=_nota(e, s))
    assert r.status_code == 201, r.text
    assert prefeitura.metodos[0] == "ConsultaCNPJ" and r.json()["situacao"] == "autorizada"
    with nova_sessao() as db:
        assert db.get(EmissorEmpresa, e["id"]).inscricao_municipal == "75155923"
        assert db.query(NotaEmitida).count() == 1


def test_sao_paulo_e_sempre_producao(cliente, prefeitura):
    e, _ = _sp(cliente)
    r = cliente.put(f"/api/emissor/empresas/{e['id']}/producao", json={"liberada": False})
    assert r.status_code == 409 and "homologação" in r.json()["detail"]
