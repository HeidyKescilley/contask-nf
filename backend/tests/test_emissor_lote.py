"""Emissão em lote por planilha: modelos .xlsx, leitura, conferência e emissão do corpo de cada linha."""
import io
from datetime import date

from openpyxl import Workbook, load_workbook

from app.emissor import lote
from app.emissor.envio_mensal import hoje
from tests.test_emissor_motor import CLIENTE, _pronta, sefin  # noqa: F401

CPF = "52998224725"


def _planilha(tipo: str, linhas: list[dict]) -> bytes:
    cols = lote.colunas(tipo)
    wb = Workbook()
    ws = wb.active
    ws.title = "Notas"
    ws.append([t for _, t, _, _ in cols])
    for d in linhas:
        ws.append([d.get(k) for k, _, _, _ in cols])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _analisar(cliente, e, conteudo: bytes, nome="lote.xlsx"):
    return cliente.post(f"/api/emissor/empresas/{e['id']}/lote/analisar",
                        files={"arquivo": (nome, conteudo, "application/octet-stream")})


def test_modelos_sao_planilhas_xlsx(cliente):
    e, s = _pronta(cliente)
    for tipo, abas in (("cadastrado", ["Notas", "Serviços", "Instruções"]), ("codigos", ["Notas", "Instruções"])):
        r = cliente.get(f"/api/emissor/empresas/{e['id']}/lote/modelo?tipo={tipo}")
        assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
        wb = load_workbook(io.BytesIO(r.content))
        assert wb.sheetnames == abas
        cab = [c.value for c in wb["Notas"][1]]
        assert cab[0] == "Competência" and "Valor do serviço" in cab
        assert ("Serviço cadastrado" in cab) == (tipo == "cadastrado")
        assert ("Código de tributação nacional" in cab) == (tipo == "codigos")
        if tipo == "cadastrado":
            assert wb["Serviços"]["A2"].value.startswith(f"{s['id']} - Honorários")
        # os exemplos do modelo não viram nota
        res = _analisar(cliente, e, r.content).json()
        assert res["resumo"]["validas"] == 0 and all("exemplo" in i["problemas"][0] for i in res["linhas"])
    assert cliente.get(f"/api/emissor/empresas/{e['id']}/lote/modelo?tipo=outro").status_code == 422


def test_analise_com_servico_cadastrado(cliente, sefin):
    e, s = _pronta(cliente)
    linhas = [
        {"valor": "1.500,00", "tomador_doc": CLIENTE, "tomador_nome": "Tomador Teste Ltda", "descricao": "Honorários"},
        {"competencia": date(2026, 11, 3), "valor": 800, "desconto": "50,00", "tomador_doc": CPF,
         "tomador_nome": "Maria da Silva", "ret_irrf": "12,00", "servico": f"{s['id']} - Honorários contábeis"},
        {"competencia": "10/2026", "valor": 300},  # sem tomador
        {"valor": "", "tomador_nome": "Sem valor"},  # erro: sem valor
        {"valor": 100, "tomador_doc": "12345678901", "tomador_nome": "CPF errado"},
        {"valor": 1500, "tomador_doc": CLIENTE, "tomador_nome": "Tomador Teste Ltda"},  # repete a 1ª
    ]
    r = _analisar(cliente, e, _planilha("cadastrado", linhas))
    assert r.status_code == 200, r.text
    res = r.json()
    por = {i["linha"]: i for i in res["linhas"]}
    assert por[2]["situacao"] == "ok" and por[2]["competencia"] == hoje().isoformat()  # em branco: hoje
    assert por[3]["competencia"] == "2026-11-03" and por[3]["liquido"] == 738.0 and por[3]["retencoes"] == 12.0
    assert por[4]["competencia"] == "2026-10-01" and por[4]["tomador"] is None
    assert por[5]["situacao"] == "erro" and "valor" in por[5]["problemas"][0]
    assert por[6]["situacao"] == "erro" and "inválido" in por[6]["problemas"][0]
    assert por[7]["situacao"] == "alerta" and "linha 2" in por[7]["alertas"][0]
    rs = res["resumo"]
    assert rs["total"] == 6 and rs["validas"] == 4 and rs["com_erro"] == 2 and rs["sem_tomador"] == 1
    assert rs["valor"] == 4100.0 and rs["desconto"] == 50.0 and rs["retencoes"] == 12.0
    assert res["ambiente"] == 2 and res["tipo"] == "cadastrado"
    # cada linha válida é emitida pela rota de sempre, com o corpo devolvido
    n = cliente.post("/api/emissor/notas", json=por[3]["corpo"])
    assert n.status_code == 201, n.text
    assert n.json()["situacao"] == "autorizada" and n.json()["competencia"] == "2026-11-03"
    assert n.json()["tomador"]["nome"] == "Maria da Silva"
    # a mesma linha de novo: avisa que já foi emitida
    again = _analisar(cliente, e, _planilha("cadastrado", [linhas[1]])).json()
    assert again["linhas"][0]["situacao"] == "alerta" and "Já existe" in again["linhas"][0]["alertas"][0]


def test_analise_com_codigos_e_servico_desconhecido(cliente, sefin):
    e, s = _pronta(cliente)
    res = _analisar(cliente, e, _planilha("codigos", [
        {"ctribnac": "17.19.01", "cnbs": "1.1302.21.00", "descricao": "Contabilidade", "valor": 200,
         "local_municipio": "5300108", "tributacao_iss": "1 - Operação tributável"},
        {"ctribnac": "", "cnbs": "", "descricao": "Sem código", "valor": 10},
        {"ctribnac": "990101", "cnbs": "113022100", "descricao": "Fora do ISS", "valor": 10,
         "tributacao_iss": "1 - Operação tributável"},
    ])).json()
    a, b, c = res["linhas"]
    assert a["situacao"] == "ok", a
    assert a["corpo"]["servico"]["ctribnac"] == "171901" and a["corpo"]["cod_municipio_prestacao"] == "5300108"
    assert b["situacao"] == "erro" and "NBS" in b["problemas"][0]
    assert c["situacao"] == "erro" and any("E0532" in p for p in c["problemas"])
    res = _analisar(cliente, e, _planilha("cadastrado", [{"valor": 10, "servico": "Serviço que não existe"}])).json()
    assert "não encontrado" in res["linhas"][0]["problemas"][0]


def test_arquivo_invalido(cliente):
    e, _ = _pronta(cliente)
    assert _analisar(cliente, e, b"nao e planilha").status_code == 422
    assert _analisar(cliente, e, b"x", nome="lote.csv").status_code == 422
    assert "nenhuma nota" in _analisar(cliente, e, _planilha("cadastrado", [])).text


def test_competencia():
    h = date(2026, 12, 11)
    assert lote.competencia(None, h) == h and lote.competencia("", h) == h
    assert lote.competencia("05/11/2026", h) == date(2026, 11, 5)
    assert lote.competencia("11/2026", h) == date(2026, 11, 1)
    assert lote.competencia("2026-11-05", h) == date(2026, 11, 5)
