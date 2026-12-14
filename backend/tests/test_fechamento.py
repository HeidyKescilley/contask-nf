"""Fechamento do mês, avisos por e-mail, poda dos backups e captura de NF-e em lote. Dados fictícios."""
import io
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import select

from app import fechamento
from app.core import email
from app.core.db import nova_sessao
from app.jobs import alertas
from app.models import AvisoEnviado, Empresa, Escritorio, Nota, SyncEstado, Usuario
from app.tools import backup
from tests.test_busca import C1, C3, base  # noqa: F401 (fixture)

MES = "2026-10"


@pytest.fixture(autouse=True)
def _hoje(monkeypatch):
    monkeypatch.setattr(fechamento, "hoje", lambda: date(2026, 11, 5))


def _nota(empresa_id: int, n: int, papel: str = "prestada", status: str = "autorizada", valor: str = "100.00", **k) -> None:
    with nova_sessao() as db:
        db.add(Nota(empresa_id=empresa_id, chave=f"{empresa_id:06d}{n:044d}", papel=papel, status=status, numero=str(n),
                    valor_servico=Decimal(valor), valor_liquido=Decimal(valor), **{"competencia": date(2026, 10, 10), **k}))
        db.commit()


def _em_dia(empresa_id: int, quando: datetime = datetime(2026, 11, 4, tzinfo=timezone.utc)) -> None:
    with nova_sessao() as db:
        s = db.get(SyncEstado, empresa_id)
        if s is None:
            s = SyncEstado(empresa_id=empresa_id, ultimo_nsu=1)
            db.add(s)
        s.situacao, s.ultima_busca_em = "em_dia", quando
        db.commit()


def _item(cliente, empresa_id: int, mes: str = MES) -> dict:
    r = cliente.get(f"/api/fechamento?mes={mes}")
    assert r.status_code == 200, r.text
    return next(i for i in r.json()["empresas"] if i["empresa_id"] == empresa_id)


def _codigos(i: dict) -> set[str]:
    return {p["codigo"] for p in i["pendencias"]}


def test_totais_do_mes_so_com_autorizadas(base, cliente):
    e = base[C1]
    _em_dia(e)
    _nota(e, 1, valor="1000.00", valor_iss=Decimal("20.00"))
    _nota(e, 2, valor="500.00", status="cancelada")
    _nota(e, 3, papel="tomada", valor="300.00", ret_iss=Decimal("15.00"), ret_irrf=Decimal("4.50"), ret_pis=Decimal("1.95"),
          ret_cofins=Decimal("9.00"), ret_csll=Decimal("3.00"), ret_cp=Decimal("33.00"))
    _nota(e, 4, valor="999.00", competencia=date(2026, 9, 30))
    _nota(e, 5, valor="999.00", competencia=date(2026, 11, 1))
    i = _item(cliente, e)
    p, t = i["prestadas"], i["tomadas"]
    assert (p["quantidade"], float(p["valor"]), p["canceladas"], float(p["iss"])) == (1, 1000.0, 1, 20.0)
    assert {k: float(v) for k, v in t["retencoes"].items()} == {"iss": 15.0, "irrf": 4.5, "crf": 13.95, "inss": 33.0}
    d = cliente.get(f"/api/fechamento?mes={MES}").json()
    assert float(d["totais"]["prestadas"]["valor"]) == 1000.0 and d["contagem"]["total"] == len(d["empresas"])


def test_mes_padrao_e_o_anterior_e_futuro_nao_existe(base, cliente):
    assert cliente.get("/api/fechamento").json()["mes"] == "2026-10"
    assert cliente.get("/api/fechamento?mes=2026-12").status_code == 422
    assert cliente.get("/api/fechamento?mes=2026-13").status_code == 422
    assert cliente.get("/api/fechamento?mes=2026-11").json()["em_andamento"] is True


def test_pendencias(base, cliente):
    e = base[C1]
    with nova_sessao() as db:
        s = db.get(SyncEstado, e)
        if s is not None:
            db.delete(s)
            db.commit()
    i = _item(cliente, e)
    assert i["situacao"] == "pendente" and "nunca_buscada" in _codigos(i)
    _em_dia(e, datetime(2026, 10, 20, tzinfo=timezone.utc))
    _nota(e, 1, competencia=date(2026, 8, 5))
    i = _item(cliente, e)
    assert {"busca_antiga", "sem_notas"} <= _codigos(i)
    _em_dia(e)
    _nota(e, 2)
    i = _item(cliente, e)
    assert not {"busca_antiga", "sem_notas", "nunca_buscada"} & _codigos(i)


def test_concluir_avisa_o_que_mudou_e_reabre(base, cliente):
    e = base[C1]
    _em_dia(e)
    _nota(e, 1)
    r = cliente.post("/api/fechamento/concluir", json={"mes": MES, "empresas": [e], "observacao": " guias enviadas "})
    assert r.status_code == 200 and r.json()["concluidas"] == 1
    i = _item(cliente, e)
    assert i["situacao"] == "concluida" and i["fechamento"]["observacao"] == "guias enviadas" and i["fechamento"]["por"]
    _nota(e, 2)
    with nova_sessao() as db:
        db.scalar(select(Nota).where(Nota.empresa_id == e, Nota.numero == "1")).status = "cancelada"
        db.commit()
    i = _item(cliente, e)
    assert i["situacao"] == "mudou"
    assert i["fechamento"]["mudancas"] == ["1 nota cancelada em prestadas", "1 nota a mais em prestadas"]
    cliente.post("/api/fechamento/concluir", json={"mes": MES, "empresas": [e]})  # concluir de novo atualiza a foto
    i = _item(cliente, e)
    assert i["situacao"] == "concluida" and i["fechamento"]["observacao"] == "guias enviadas"
    assert cliente.post("/api/fechamento/reabrir", json={"mes": MES, "empresas": [e]}).json()["reabertas"] == 1
    assert _item(cliente, e)["fechamento"] is None


def test_nao_conclui_mes_em_andamento_nem_empresa_de_outro_escritorio(base, cliente):
    assert cliente.post("/api/fechamento/concluir", json={"mes": "2026-11", "empresas": [base[C1]]}).status_code == 409
    with nova_sessao() as db:
        esc = Escritorio(nome="Outro")
        db.add(esc)
        db.flush()
        alheia = Empresa(escritorio_id=esc.id, cnpj=C1, razao_social="Alheia")
        db.add(alheia)
        db.commit()
        alheia_id = alheia.id
    for rota in ("concluir", "reabrir"):
        assert cliente.post(f"/api/fechamento/{rota}", json={"mes": MES, "empresas": [base[C1], alheia_id]}).status_code == 404
    assert cliente.put("/api/entradas/captura", json={"ligar": True, "empresas": [alheia_id]}).status_code == 404
    assert alheia_id not in [i["empresa_id"] for i in cliente.get(f"/api/fechamento?mes={MES}").json()["empresas"]]
    assert alheia_id not in [i["empresa_id"] for i in cliente.get("/api/entradas/captura").json()["empresas"]]


def test_exige_login(app_teste):
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/fechamento").status_code == 401
        assert c.put("/api/entradas/captura", json={"ligar": True, "empresas": [1]}).status_code in (401, 403)


def test_relatorios(base, cliente):
    e = base[C1]
    _em_dia(e)
    for n in range(1, 4):
        _nota(e, n, valor="1234.56")
    with nova_sessao() as db:
        db.get(Empresa, e).razao_social = "=HIPERLINK <b>& Cia"
        db.commit()
    r = cliente.get(f"/api/fechamento/relatorio?mes={MES}&formato=xlsx")
    assert r.status_code == 200 and "Fechamento_2026-10.xlsx" in r.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(r.content)).active
    linha = next(x for x in ws.iter_rows(min_row=5) if x[0].value == "=HIPERLINK <b>& Cia")
    assert linha[0].data_type == "s" and linha[3].value == 3 and float(linha[4].value) == 3703.68
    r = cliente.get(f"/api/fechamento/relatorio?mes={MES}&formato=pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    texto = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "Fechamento do mês" in texto and "3.703,68" in texto and "Página 1 de" in texto


def test_captura_em_lote_liga_so_quem_tem_certificado(base, cliente):
    r = cliente.put("/api/entradas/captura", json={"ligar": True, "empresas": [base[C1], base[C3]]})
    assert r.status_code == 200, r.text
    assert r.json()["mudadas"] == 1 and [x["empresa_id"] for x in r.json()["sem_certificado"]] == [base[C1]]
    por_id = {i["empresa_id"]: i for i in cliente.get("/api/entradas/captura").json()["empresas"]}
    assert por_id[base[C3]]["ligada"] and not por_id[base[C1]]["ligada"] and not por_id[base[C1]]["certificado"]
    assert cliente.put("/api/entradas/captura", json={"ligar": False, "empresas": [base[C1], base[C3]]}).json()["mudadas"] == 1


# --- Avisos por e-mail --------------------------------------------------------------------

@pytest.fixture
def caixa(monkeypatch):
    enviados = []
    monkeypatch.setattr(email, "configurado", lambda: True)
    monkeypatch.setattr(email, "enviar", lambda para, assunto, texto, html=None, *a, **k: enviados.append((para, assunto, texto, html)))
    return enviados


SEGUNDA = datetime(2026, 11, 9, 12, tzinfo=timezone.utc)  # 9h de Brasília


def test_resumo_so_para_quem_pediu_e_uma_vez_por_dia(base, cliente, caixa):
    with nova_sessao() as db:
        assert alertas.enviar_resumos(db, SEGUNDA) == 0
    assert cliente.put("/api/fechamento/resumo-email", json={"frequencia": "semanal"}).json()["frequencia"] == "semanal"
    with nova_sessao() as db:
        assert alertas.enviar_resumos(db, SEGUNDA.replace(hour=10)) == 0        # 7h: cedo demais
        assert alertas.enviar_resumos(db, SEGUNDA + timedelta(days=1)) == 0     # terça, e é semanal
        assert alertas.enviar_resumos(db, SEGUNDA) == 1
        assert alertas.enviar_resumos(db, SEGUNDA) == 0
    assert "fechamento de 10/2026" in caixa[0][1] and "para resolver" in caixa[0][1]
    cliente.put("/api/fechamento/resumo-email", json={"frequencia": None})
    with nova_sessao() as db:
        assert alertas.enviar_resumos(db, SEGUNDA + timedelta(days=7)) == 0


def test_resumo_vazio_quando_nao_ha_nada_a_resolver():
    d = {"mes": MES, "empresas": [{"nome": "A", "situacao": "concluida", "pendencias": [], "fechamento": {"mudancas": []}}],
         "contagem": {"total": 1, "pendente": 0, "conferir": 0, "pronta": 0, "concluida": 1, "mudou": 0}}
    assert alertas.montar_resumo(d, "Ana", "https://x") is None


def test_vigia_do_backup(base, cliente, caixa, tmp_path, monkeypatch):
    pasta = tmp_path / "bk"
    pasta.mkdir()
    agora = datetime.now(timezone.utc)
    assert "nenhum backup" in alertas.problema_do_backup(pasta, agora)
    arq = pasta / "contask_backup_20261101_003000.zip"
    arq.write_bytes(b"x")
    assert alertas.problema_do_backup(pasta, agora) is None
    (pasta / "copia_externa.erro").touch()
    assert "cópia para fora" in alertas.problema_do_backup(pasta, agora)
    (pasta / "copia_externa.erro").unlink()
    velho = (agora - timedelta(hours=28)).timestamp()
    os.utime(arq, (velho, velho))
    assert "não rodou" in alertas.problema_do_backup(pasta, agora)

    cfg = alertas.config().model_copy(update={"backups_dir": pasta})
    monkeypatch.setattr(alertas, "config", lambda: cfg)
    with nova_sessao() as db:
        assert alertas.vigiar_backup(db, agora) is False  # ninguém é administrador ainda
        db.scalar(select(Usuario)).admin_sistema = True
        db.commit()
        assert alertas.vigiar_backup(db, agora) is True
        assert alertas.vigiar_backup(db, agora) is False
        assert db.scalar(select(AvisoEnviado.chave)).startswith("backup:")
    assert len(caixa) == 1


def test_poda_dos_backups(tmp_path):
    agora = datetime(2026, 12, 13, 12, 0)
    nomes = []
    for dias in range(0, 20):
        for hora in ("003000", "150000"):
            q = agora - timedelta(days=dias)
            n = f"contask_backup_{q:%Y%m%d}_{hora}.zip"
            (tmp_path / n).write_bytes(b"x")
            nomes.append(n)
    (tmp_path / "outro.zip").write_bytes(b"x")
    backup.podar(tmp_path, agora)
    restantes = sorted(p.name for p in tmp_path.glob("contask_backup_*.zip"))
    assert restantes[-1] == max(nomes) and (tmp_path / "outro.zip").exists()
    por_dia = {}
    for n in restantes:
        por_dia.setdefault(n[15:23], []).append(n)
    assert 14 <= len(por_dia) <= 15 and all(len(v) == 1 for d, v in por_dia.items() if d < "20261210")
    for p in list(tmp_path.glob("contask_backup_*.zip"))[1:]:
        p.unlink()
    backup.podar(tmp_path, agora + timedelta(days=90))
    assert len(list(tmp_path.glob("contask_backup_*.zip"))) == 1  # nunca apaga o último que resta


def test_catalogo_explica_os_erros_vistos_em_producao():
    from app.emissor.catalogo_erros import QUEM, ajuda
    for codigo in ("E232", "E0120", "EM028", "E0903", "EM013", "EM057", "EM059", "EM068", "E0932", "E0532", "E0540"):
        a = ajuda(codigo)
        assert a and a["solucao"] and a["quem"] in QUEM, codigo
