"""Importação de certificados em lote: senha pelo nome do arquivo, empresa dona e filiais da mesma raiz."""
import json
import logging

import pytest

from app.api import importacao_certificados as imp
from app.core import brasilapi
from tests.certs import criar_pfx, dv_cnpj

CONTAB = dv_cnpj("112223330001")
MATRIZ = dv_cnpj("223334440001")
FILIAL = dv_cnpj("223334440002")
FILIAL2 = dv_cnpj("223334440003")
OUTRA = dv_cnpj("556667770001")
CPF = "52998224725"
TIPO = "application/x-pkcs12"


@pytest.fixture(autouse=True)
def _brasilapi(monkeypatch):
    def falsa(cnpj, cliente=None):
        return {"cnpj": cnpj, "razao_social": f"EMPRESA {cnpj[:8]} LTDA", "nome_fantasia": None, "uf": "DF",
                "municipio": "Brasilia", "situacao_cadastral": "ATIVA", "bruto": {}}
    monkeypatch.setattr(brasilapi, "consultar", falsa)
    monkeypatch.setattr(imp.time, "sleep", lambda s: None)


def _enviar(cliente, arquivos, senhas=None):
    files = [("arquivos", (nome, conteudo, TIPO)) for nome, conteudo in arquivos]
    data = {"senhas": json.dumps(senhas)} if senhas else {}
    return cliente.post("/api/importacao/certificados", files=files, data=data)


def _empresas(cliente):
    return {e["cnpj"]: e for e in cliente.get("/api/empresas").json()}


def _filial_por_procuracao(cliente, cnpj):
    pfx = criar_pfx("CONTAB TESTE LTDA", cnpj=CONTAB)
    cliente.post("/api/contabilidade", data={"cnpj": CONTAB, "razao_social": "Contab", "senha": "S3nh@-Teste!"},
                 files={"arquivo": ("c.pfx", pfx, TIPO)})
    r = cliente.post("/api/empresas", data={"cnpj": cnpj, "razao_social": "Filial", "modo_certificado": "contabilidade"})
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("nome, senha", [
    ("ACME LTDA senha Ab12.pfx", "Ab12"),
    ("acme_senha-Xy#9.pfx", "Xy#9"),
    ("ACME LTDA SENHA: 123456.p12", "123456"),
    ("22333444000190 Qw!7.pfx", "Qw!7"),
    ("ACME LTDA (Zz99).pfx", "Zz99"),
    ("ACME_LTDA_9876.pfx", "9876"),
])
def test_senha_tirada_do_nome(nome, senha):
    assert senha in imp.senhas_do_nome(nome)
    assert imp.nome_mascarado(nome, senha).count(imp.MASCARA) == 1 and senha not in imp.nome_mascarado(nome, senha)


def test_lote_cria_empresa_e_passa_o_certificado_as_filiais(cliente, caplog):
    _filial_por_procuracao(cliente, FILIAL)
    caplog.set_level(logging.DEBUG)
    r = _enviar(cliente, [
        ("MATRIZ LTDA senha Ab12.pfx", criar_pfx("MATRIZ LTDA", cnpj=MATRIZ, senha="Ab12")),
        ("OUTRA LTDA 7788.pfx", criar_pfx("OUTRA LTDA", cnpj=OUTRA, senha="7788")),
        ("SEM SENHA NO NOME.pfx", criar_pfx("SEM SENHA", cnpj=FILIAL2, senha="segredo-1")),
    ])
    assert r.status_code == 200, r.text
    d = r.json()
    a, b, c = d["itens"]
    assert a["situacao"] == "adicionado" and a["acao"] == "criada" and a["senha_do_nome"]
    assert a["arquivo"] == f"MATRIZ LTDA senha {imp.MASCARA}.pfx"
    assert [f["cnpj"] for f in a["filiais"]] == [FILIAL]
    assert b["situacao"] == "adicionado" and b["empresa"]["cnpj"] == OUTRA
    assert c["situacao"] == "precisa_senha" and c["empresa"] is None
    assert d["resumo"]["adicionado"] == 2 and d["resumo"]["precisa_senha"] == 1
    # nenhuma senha volta na resposta nem vai para o log
    assert "Ab12" not in r.text and "7788" not in r.text and "segredo-1" not in r.text
    assert "Ab12" not in caplog.text and "7788" not in caplog.text

    emp = _empresas(cliente)
    assert emp[MATRIZ]["razao_social"] == f"EMPRESA {MATRIZ[:8]} LTDA" and emp[MATRIZ]["acesso"] == "proprio"
    assert emp[FILIAL]["modo_certificado"] == "proprio" and emp[FILIAL]["acesso"] == "mesma_raiz"
    assert FILIAL2 not in emp

    # senha digitada (como na tela, quando o campo perde o foco): errada e depois certa
    arq = [("SEM SENHA NO NOME.pfx", criar_pfx("SEM SENHA", cnpj=FILIAL2, senha="segredo-1"))]
    errada = _enviar(cliente, arq, {"0": "nao-e"}).json()["itens"][0]
    assert errada["situacao"] == "senha_errada"
    certa = _enviar(cliente, arq, {"0": "segredo-1"}).json()["itens"][0]
    assert certa["situacao"] == "adicionado" and certa["acao"] == "criada"
    assert _empresas(cliente)[FILIAL2]["acesso"] == "proprio"


def test_certificado_proprio_da_filial_vence_o_da_matriz(cliente):
    _enviar(cliente, [("FILIAL senha f1.pfx", criar_pfx("FILIAL", cnpj=FILIAL, senha="f1"))])
    r = _enviar(cliente, [("MATRIZ senha m1.pfx", criar_pfx("MATRIZ", cnpj=MATRIZ, senha="m1"))]).json()["itens"][0]
    assert r["situacao"] == "adicionado" and r["filiais"] == []  # a filial já tem o dela
    emp = _empresas(cliente)
    assert emp[FILIAL]["acesso"] == "proprio" and emp[MATRIZ]["acesso"] == "proprio"


def test_mesmo_certificado_de_novo_e_renovacao(cliente):
    pfx = criar_pfx("MATRIZ", cnpj=MATRIZ, senha="m1", dias=100)
    _enviar(cliente, [("MATRIZ senha m1.pfx", pfx)])
    de_novo = _enviar(cliente, [("MATRIZ senha m1.pfx", pfx)]).json()["itens"][0]
    assert de_novo["situacao"] == "existente"
    mais_curto = _enviar(cliente, [("MATRIZ senha m2.pfx", criar_pfx("MATRIZ", cnpj=MATRIZ, senha="m2", dias=50))]).json()["itens"][0]
    assert mais_curto["situacao"] == "existente" and "já tem um certificado" in mais_curto["mensagem"]
    renovado = _enviar(cliente, [("MATRIZ senha m3.pfx", criar_pfx("MATRIZ", cnpj=MATRIZ, senha="m3", dias=400))]).json()["itens"][0]
    assert renovado["situacao"] == "adicionado" and renovado["acao"] == "atualizada"
    assert _empresas(cliente)[MATRIZ]["certificado"]["dias_restantes"] >= 398


def test_ecpf_vencido_e_arquivo_errado_nao_cadastram(cliente):
    d = _enviar(cliente, [
        ("CONTADOR senha c1.pfx", criar_pfx("CONTADOR", cpf=CPF, senha="c1")),
        ("VENCIDO senha v1.pfx", criar_pfx("VENCIDO", cnpj=OUTRA, senha="v1", dias=-1, inicio_dias=-400)),
        ("planilha.xlsx", b"nada"),
        ("quebrado senha x.pfx", b"nao sou certificado"),
    ]).json()
    assert [i["situacao"] for i in d["itens"]] == ["erro"] * 4
    assert "e-CPF" in d["itens"][0]["mensagem"] and "vencido" in d["itens"][1]["mensagem"].lower()
    assert _empresas(cliente) == {}


def test_respeita_o_limite_do_plano(cliente, monkeypatch):
    from fastapi import HTTPException

    def cheio(*a, **k):
        raise HTTPException(403, "O plano vai até 1 CNPJ.")
    monkeypatch.setattr(imp, "exigir_vaga_cnpj", cheio)
    item = _enviar(cliente, [("NOVA senha n1.pfx", criar_pfx("NOVA", cnpj=OUTRA, senha="n1"))]).json()["itens"][0]
    assert item["situacao"] == "erro" and "plano" in item["mensagem"]
    assert _empresas(cliente) == {}


def test_so_conta_de_contador(cliente):
    from tests.test_conta_empresa import _virar_empresa
    _virar_empresa(cliente)
    r = _enviar(cliente, [("X senha a.pfx", criar_pfx("X", cnpj=OUTRA, senha="a"))])
    assert r.status_code in (403, 409)
