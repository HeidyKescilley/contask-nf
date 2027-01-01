"""Exportação: o ZIP bate com a prévia e com o relatório; "Autorizadas" não leva cancelada nem rejeitada."""
import io
import zipfile

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.core.db import nova_sessao
from app.jobs.exportador import Exportador
from app.jobs.sincronizador import Contexto, executar_job
from app.models import BuscaJob, Exportacao, Nota
from tests.adn_simulado import ADNSimulado, chave_fake, evento_xml, nfse_xml
from tests.certs import criar_pfx, dv_cnpj

SENHA = "S3nh@-Teste!"
CONTAB = dv_cnpj("112223330001")
EMP = dv_cnpj("114447770001")
OUTRA = "33000167000101"


@pytest.fixture()
def emp(cliente):
    cliente.post("/api/contabilidade", data={"cnpj": CONTAB, "razao_social": "Contab", "senha": SENHA},
                 files={"arquivo": ("c.pfx", criar_pfx("CONTAB", cnpj=CONTAB), "application/x-pkcs12")})
    eid = cliente.post("/api/empresas", data={"cnpj": EMP, "razao_social": "Empresa Ação & Cia", "apelido": "Ação",
                                              "modo_certificado": "contabilidade"}).json()["empresa"]["id"]
    adn = ADNSimulado()
    seq = iter(range(1, 10_000))
    chaves = {}

    def nota(nome, prest, toma, valor, dh):
        ch = chave_fake(next(seq), EMP)
        adn.adicionar(EMP, "NFSE", ch, nfse_xml(ch, prest=prest, toma=toma, valor=valor, dh=dh))
        chaves[nome] = ch

    for i in range(30):
        nota(f"p{i}", EMP, OUTRA, f"{100 + i}.00", f"2026-10-{1 + i % 28:02d}T10:00:00-03:00")
    for i in range(12):
        nota(f"t{i}", OUTRA, EMP, f"{50 + i}.00", f"2026-10-{1 + i:02d}T10:00:00-03:00")
    nota("fora", EMP, OUTRA, "999.00", "2026-09-15T10:00:00-03:00")
    for nome, cod in (("p3", "101101"), ("p7", "105102"), ("t2", "101101"), ("p9", "203206"), ("p11", "101103")):
        adn.adicionar(EMP, "EVENTO", chaves[nome], evento_xml(chaves[nome], cod, dh="2026-10-29T10:00:00-03:00"), "X")
    with nova_sessao() as db:
        jid = db.query(BuscaJob.id).filter(BuscaJob.empresa_id == eid, BuscaJob.status == "fila").scalar()
    executar_job(jid, nova_sessao, Contexto(fabrica=adn.fabrica, pausa=0, dormir=lambda s: None, publicar=lambda e: None))
    return eid, chaves


OUTUBRO = {"inicio": "2026-10-01", "fim": "2026-10-31", "campo_data": "competencia"}


def _exportar(cliente, eid, **filtros):
    previa = cliente.post(f"/api/empresas/{eid}/exportacoes/previa", json=filtros)
    assert previa.status_code == 200, previa.text
    r = cliente.post(f"/api/empresas/{eid}/exportacoes", json=filtros)
    assert r.status_code == 201, r.text
    x = r.json()
    assert x["status"] == "concluido", x
    z = cliente.get(f"/api/exportacoes/{x['id']}/arquivo")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    return previa.json(), x, z, zipfile.ZipFile(io.BytesIO(z.content))


def _status_por_chave(eid):
    with nova_sessao() as db:
        return {n.chave: n.status for n in db.query(Nota).filter(Nota.empresa_id == eid)}


def test_zip_bate_com_previa_e_relatorio(cliente, emp):
    eid, chaves = emp
    previa, x, z, zf = _exportar(cliente, eid, tipo="ambos", status="todas", incluir_eventos=True, **OUTUBRO)
    nomes = zf.namelist()
    xml_notas = [n for n in nomes if n.endswith(".xml") and "/NFS-e/" in n and not n.startswith("eventos/")]
    xml_eventos = [n for n in nomes if n.startswith("eventos/NFS-e/Ação/")]
    assert previa["total"] == 42 and previa["prestadas"] == 30 and previa["tomadas"] == 12
    assert len(xml_notas) == previa["total"] and len(xml_eventos) == previa["eventos"] == 5
    assert previa["arquivos_xml"] == len(xml_notas) + len(xml_eventos)
    # raiz > prestados|tomados > tipo de nota > pasta da empresa (sem número: só o nome)
    assert len([n for n in xml_notas if n.startswith("prestados/NFS-e/Ação/")]) == 30
    assert len([n for n in xml_notas if n.startswith("tomados/NFS-e/Ação/")]) == 12
    assert chaves["fora"] + ".xml" not in " ".join(nomes)
    wb = load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))
    linhas = list(wb["Notas"].iter_rows(min_row=2, values_only=True))
    assert len(linhas) == previa["total"] == x["total_notas"]
    assert {l[3] for l in linhas} == {n.split("/")[-1][:-4] for n in xml_notas}
    resumo = {r[0]: r[1] for r in wb["Resumo"].iter_rows(values_only=True) if r and r[0]}
    assert resumo["Total"] == 42 and resumo["Arquivos XML no ZIP"] == 47
    assert resumo["Cancelada"] == 3 and resumo["Rejeitada"] == 1 and resumo["Autorizada"] == 38
    assert "Gerado em" in str(wb["Resumo"]["A3"].value)
    assert wb["Eventos"].max_row == 6
    # Nome do arquivo e histórico
    assert 'filename="Contask_NF_Acao_2026-10-01_a_2026-10-31.zip"' in z.headers["content-disposition"]
    hist = cliente.get(f"/api/empresas/{eid}/exportacoes").json()
    assert hist[0]["id"] == x["id"] and hist[0]["disponivel"] is True


def test_autorizadas_nao_leva_cancelada_nem_rejeitada(cliente, emp):
    eid, chaves = emp
    previa, _, _, zf = _exportar(cliente, eid, tipo="ambos", status="autorizada", **OUTUBRO)
    status = _status_por_chave(eid)
    no_zip = [n.split("/")[-1][:-4] for n in zf.namelist() if n.endswith(".xml")]
    assert len(no_zip) == previa["total"] == 38
    assert all(status[c] == "autorizada" for c in no_zip)
    for nome in ("p3", "p7", "t2", "p9"):
        assert chaves[nome] not in no_zip
    assert chaves["p11"] in no_zip  # só solicitação de análise fiscal: continua autorizada
    linhas = list(load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))["Notas"].iter_rows(min_row=2, values_only=True))
    assert {l[13] for l in linhas} == {"Autorizada"}
    assert previa["por_status"]["cancelada"]["quantidade"] == 0 and previa["por_status"]["rejeitada"]["quantidade"] == 0


def test_so_prestados_e_relatorio_pdf(cliente, emp):
    eid, _ = emp
    previa, _, _, zf = _exportar(cliente, eid, tipo="prestados", status="cancelada", relatorio="pdf", **OUTUBRO)
    nomes = zf.namelist()
    assert "relatorio.pdf" in nomes and "relatorio.xlsx" not in nomes
    assert not any(n.startswith("tomados/") for n in nomes)
    assert len([n for n in nomes if n.endswith(".xml")]) == previa["total"] == 2
    texto = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(zf.read("relatorio.pdf"))).pages)
    assert "Relatório de NFS-e" in texto and "XMLs no ZIP" in texto and "Canceladas" in texto


def test_so_relatorio_sem_xml(cliente, emp):
    eid, _ = emp
    previa, _, _, zf = _exportar(cliente, eid, tipo="tomados", status="todas", incluir_xml=False, **OUTUBRO)
    assert previa["arquivos_xml"] == 0 and zf.namelist() == ["relatorio.xlsx"]


def test_xml_ausente_aparece_no_relatorio(cliente, emp, tmp_path):
    eid, chaves = emp
    alvo = next((tmp_path / "dados").rglob(f"{chaves['p0']}.xml"))
    alvo.unlink()
    previa, x, _, zf = _exportar(cliente, eid, tipo="prestados", status="todas", **OUTUBRO)
    assert len([n for n in zf.namelist() if n.endswith(".xml")]) == previa["total"] - 1
    assert "1 XML(s) não encontrado(s)" in x["erro"]
    resumo = [r for r in load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))["Resumo"].iter_rows(values_only=True)]
    assert any(r[1] == chaves["p0"] for r in resumo if r and len(r) > 1)


def test_validacoes(cliente, emp):
    eid, _ = emp
    r = cliente.post(f"/api/empresas/{eid}/exportacoes/previa", json={"inicio": "2026-10-10", "fim": "2026-10-01"})
    assert r.status_code == 422 and "data inicial" in r.json()["detail"]
    r = cliente.post(f"/api/empresas/{eid}/exportacoes", json={"inicio": "2030-01-01", "fim": "2030-01-31"})
    assert r.status_code == 422 and "Nenhuma nota" in r.json()["detail"]
    assert cliente.post(f"/api/empresas/{eid}/exportacoes/previa", json={"tipo": "x"}).status_code == 422
    assert cliente.get("/api/exportacoes/999/arquivo").status_code == 404


def test_geracao_em_segundo_plano(cliente, emp):
    eid, _ = emp
    with nova_sessao() as db:
        x = Exportacao(empresa_id=eid, filtros={"tipo": "ambos", "status": "autorizada", **OUTUBRO}, status="fila")
        db.add(x); db.commit(); xid = x.id
    ex = Exportador(nova_sessao)
    ex.enfileirar(xid).result(timeout=30)
    ex.parar()
    with nova_sessao() as db:
        x = db.get(Exportacao, xid)
        assert x.status == "concluido" and x.total_notas == 38
    assert cliente.get(f"/api/exportacoes/{xid}/arquivo").status_code == 200


# --- Todas as empresas num único ZIP ------------------------------------------------------------

def test_todas_as_empresas_num_unico_zip(cliente, emp):
    eid, _ = emp
    B, C, INATIVA = dv_cnpj("223334440001"), dv_cnpj("556667770001"), dv_cnpj("667778880001")
    ids = {}
    for cnpj, nome in ((B, "EMPRESA B: SERVIÇOS/LTDA."), (C, "EMPRESA C SEM NOTAS"), (INATIVA, "EMPRESA INATIVA")):
        ids[cnpj] = cliente.post("/api/empresas", data={"cnpj": cnpj, "razao_social": nome, "modo_certificado": "contabilidade"}).json()["empresa"]["id"]
    adn = ADNSimulado()
    for i in range(1, 8):
        ch = chave_fake(i, B)
        adn.adicionar(B, "NFSE", ch, nfse_xml(ch, prest=B, toma=OUTRA, valor="10.00", dh=f"2026-10-{i:02d}T10:00:00-03:00"))
    for cnpj in (B, INATIVA):
        with nova_sessao() as db:
            jid = db.query(BuscaJob.id).filter(BuscaJob.empresa_id == ids[cnpj], BuscaJob.status == "fila").scalar()
        executar_job(jid, nova_sessao, Contexto(fabrica=adn.fabrica, pausa=0, dormir=lambda s: None, publicar=lambda e: None))
    cliente.patch(f"/api/empresas/{ids[INATIVA]}", json={"ativa": False})

    assert cliente.patch(f"/api/empresas/{eid}", json={"numero": "1001"}).json()["numero"] == "1001"
    assert cliente.patch(f"/api/empresas/{ids[B]}", json={"numero": "1001"}).status_code == 409  # número repetido
    previa, x, z, zf = _exportar(cliente, eid, escopo="todas", tipo="ambos", status="autorizada", **OUTUBRO)
    assert previa["total"] == 38 + 7 and previa["empresas_com_notas"] == 2
    assert {e["cnpj"] for e in previa["empresas"]} == {CONTAB, EMP, B, C}  # só ativas; a inativa fica fora
    nomes = zf.namelist()
    pasta_emp, pasta_b = "1001-Ação", "EMPRESA B SERVIÇOS LTDA"  # {número-nome}; sem número, só o nome
    assert any(n.startswith(f"prestados/NFS-e/{pasta_emp}/") for n in nomes)
    assert len([n for n in nomes if f"/NFS-e/{pasta_emp}/" in n and n.endswith(".xml")]) == 38
    assert len([n for n in nomes if n.startswith(f"prestados/NFS-e/{pasta_b}/")]) == 7
    assert f"relatorios/{pasta_emp}.xlsx" in nomes and f"relatorios/{pasta_b}.xlsx" in nomes
    assert {n.split("/")[0] for n in nomes} == {"prestados", "tomados", "relatorios", "resumo_empresas.xlsx"}
    assert not any("SEM NOTAS" in n or "INATIVA" in n or "Contab" in n for n in nomes)  # sem notas: sem pasta
    assert len([n for n in nomes if n.endswith(".xml")]) == previa["arquivos_xml"] == x["total_notas"] == 45
    assert "resumo_empresas.xlsx" in nomes
    ws = load_workbook(io.BytesIO(zf.read("resumo_empresas.xlsx")))["Empresas"]
    linhas = [r for r in ws.iter_rows(values_only=True) if r and r[1] in (CONTAB, EMP, B, C)]
    assert len(linhas) == 4 and sum(r[3] for r in linhas) == 45
    assert [r for r in ws.iter_rows(values_only=True) if r and r[0] == "Total"][0][11] == 45
    assert 'filename="Contask_NF_Todas_as_empresas_2026-10-01_a_2026-10-31.zip"' in z.headers["content-disposition"]
    # Fica no histórico do escritório, não no de cada empresa (nem no da empresa que pediu)
    assert x["id"] in [h["id"] for h in cliente.get("/api/exportacoes").json()]
    assert x["id"] not in [h["id"] for h in cliente.get(f"/api/empresas/{ids[B]}/exportacoes").json()]
    assert x["id"] not in [h["id"] for h in cliente.get(f"/api/empresas/{eid}/exportacoes").json()]
    rel = cliente.get(f"/api/exportacoes/{x['id']}/relatorio")
    assert rel.status_code == 200 and rel.content[:2] == b"PK" and "_relatorio.xlsx" in rel.headers["content-disposition"]
    # Resumo em PDF quando o relatório escolhido é PDF
    _, _, _, zf2 = _exportar(cliente, eid, escopo="todas", relatorio="pdf", **OUTUBRO)
    assert "resumo_empresas.pdf" in zf2.namelist() and f"relatorios/{pasta_b}.pdf" in zf2.namelist()


def test_pdfs_das_notas_no_zip(cliente, emp):
    eid, chaves = emp
    previa, x, _, zf = _exportar(cliente, eid, tipo="ambos", status="autorizada", incluir_xml=False, incluir_pdf=True, **OUTUBRO)
    nomes = zf.namelist()
    pdfs = [n for n in nomes if n.endswith(".pdf") and "/PDF/" in n]
    assert previa["arquivos_pdf"] == len(pdfs) == previa["total"] == 38 and x["erro"] is None
    assert not any(n.endswith(".xml") for n in nomes)
    assert len([n for n in pdfs if n.startswith("prestados/NFS-e/Ação/PDF/")]) == 27
    assert f"prestados/NFS-e/Ação/PDF/{chaves['p0']}.pdf" in pdfs
    assert zf.read(pdfs[0]).startswith(b"%PDF")
    resumo = {r[0]: r[1] for r in load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))["Resumo"].iter_rows(values_only=True) if r and r[0]}
    assert resumo["PDFs (DANFSe) no ZIP"] == 38 and "PDFs das notas (DANFSe)" in resumo["Conteúdo"]
    # sem marcar, nenhum PDF
    previa, _, _, zf = _exportar(cliente, eid, tipo="prestados", status="autorizada", **OUTUBRO)
    assert previa["arquivos_pdf"] == 0 and not any("/PDF/" in n for n in zf.namelist())


def test_pdf_que_nao_gera_vai_para_o_relatorio(cliente, emp, tmp_path):
    eid, chaves = emp
    next((tmp_path / "dados").rglob(f"{chaves['p0']}.xml")).unlink()
    _, x, _, zf = _exportar(cliente, eid, tipo="prestados", status="autorizada", incluir_xml=False, incluir_pdf=True,
                            relatorio="pdf", **OUTUBRO)
    assert f"prestados/NFS-e/Ação/PDF/{chaves['p0']}.pdf" not in zf.namelist()
    assert "1 PDF(s) não gerado(s)" in x["erro"]
    texto = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(zf.read("relatorio.pdf"))).pages)
    assert "PDFs que não puderam ser gerados (1)" in texto and "PDFs no ZIP" in texto


def test_nfe_separada_por_destinacao(cliente, emp):
    """Exportação só de NF-e: uma pasta por destinação do manifesto; sem manifesto vai para "Sem destinacao"."""
    import datetime as dt
    from decimal import Decimal

    from app.core.config import config
    from app.models import IcmsManifesto, NfeEntrada
    eid, _ = emp
    pasta = config().dados_dir / "nfe-teste"
    pasta.mkdir(parents=True, exist_ok=True)
    destinos = ["revenda", "revenda", "uso_consumo", None]
    with nova_sessao() as db:
        for k, d in enumerate(destinos):
            ch = f"53261011222333000181550010000{k:05d}1000000{k:02d}"[:44].ljust(44, "0")
            (pasta / f"{ch}.xml").write_bytes(b"<nfeProc/>")
            n = NfeEntrada(empresa_id=eid, chave=ch, completa=True, emitente_doc="11222333000181", emitente_nome="Fornecedor",
                           numero=str(k + 1), serie="1", modelo="55", data_emissao=dt.datetime(2026, 10, 5 + k, 13, tzinfo=dt.timezone.utc),
                           valor_total=Decimal("100.00"), situacao="autorizada", xml_path=f"nfe-teste/{ch}.xml")
            db.add(n)
            db.flush()
            if d:
                db.add(IcmsManifesto(nfe_entrada_id=n.id, empresa_id=eid, destinacao=d, data_chegada=dt.date(2026, 10, 10)))
        db.commit()
    previa, x, z, zf = _exportar(cliente, eid, documento="nfe", por_destinacao=True, status="autorizada", **OUTUBRO)
    assert previa["total"] == 0 and previa["nfe"] == 4
    assert previa["destinacoes"] == {"Revenda": 2, "Uso e consumo": 1, "Sem destinação": 1}
    nomes = [n for n in zf.namelist() if n.endswith(".xml")]
    assert len(nomes) == 4 and all(n.startswith("tomados/NF-e/Ação/") for n in nomes)  # nada de NFS-e
    pastas = sorted({n.split("/")[3] for n in nomes})
    assert pastas == ["Revenda", "Sem destinacao", "Uso e consumo"]
    assert x["documento"] == "NF-e" and x["referencia"] == "Entrada e saída"
    assert x["resumo"]["destinacoes"] == {"Revenda": 2, "Uso e consumo": 1, "Sem destinação": 1}
    assert "NF-e_" in z.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))["NF-e de entrada"]
    assert sorted(r[12] for r in ws.iter_rows(min_row=2, values_only=True)) == ["Revenda", "Revenda", "Sem destinação", "Uso e consumo"]
    # Exportação só de NFS-e não leva NF-e
    _, _, _, zf2 = _exportar(cliente, eid, documento="nfse", tipo="ambos", **OUTUBRO)
    assert not any("/NF-e/" in n for n in zf2.namelist())


def test_eventos_que_nao_vieram_pelo_adn_vao_para_o_zip(cliente, emp, monkeypatch):
    """Exportação #34: cancelamentos do ISSNet e do emissor gravados sem ligação com o arquivo ficavam de fora."""
    from app.core.config import config
    from app.jobs import xml_evento
    from app.models import EventoNota
    eid, chaves = emp
    pasta = config().dados_dir / "empresas" / EMP / "eventos" / "202610"
    pasta.mkdir(parents=True, exist_ok=True)
    antigo = pasta / f"{chaves['p0']}_101101_issnet.xml"  # gravado antes do campo xml_path
    antigo.write_bytes(evento_xml(chaves["p0"], "101101", dh="2026-10-29T10:00:00-03:00"))
    novo = pasta / f"{chaves['p1']}_101101_issnet.xml"
    novo.write_bytes(evento_xml(chaves["p1"], "101101", dh="2026-10-29T10:00:00-03:00"))
    consultas = []

    def sefin(db, ev):  # substituição feita no Contask: o XML só existe na Sefin
        consultas.append(ev.chave)
        p = pasta / f"{ev.chave}_{ev.codigo}_sefin.xml"
        p.write_bytes(evento_xml(ev.chave, ev.codigo, dh="2026-10-29T10:00:00-03:00"))
        return p

    monkeypatch.setattr(xml_evento, "_na_sefin", sefin)
    with nova_sessao() as db:
        db.add_all([
            EventoNota(empresa_id=eid, chave=chaves["p0"], codigo="101101"),
            EventoNota(empresa_id=eid, chave=chaves["p1"], codigo="101101",
                       xml_path=novo.relative_to(config().dados_dir).as_posix()),
            EventoNota(empresa_id=eid, chave=chaves["p2"], codigo="105102"),
        ])
        db.commit()
    previa, x, _, zf = _exportar(cliente, eid, tipo="ambos", status="todas", incluir_eventos=True, **OUTUBRO)
    eventos = [n for n in zf.namelist() if n.startswith("eventos/NFS-e/")]
    assert len(eventos) == 8 and previa["eventos"] == 8
    assert f"eventos/NFS-e/Ação/{chaves['p0']}_101101.xml" in eventos
    assert f"eventos/NFS-e/Ação/{chaves['p2']}_105102.xml" in eventos
    resumo = {r[0]: r[1] for r in load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))["Resumo"].iter_rows(values_only=True)
              if r and r[0]}
    assert "XMLs não encontrados no computador" not in resumo
    assert consultas == [chaves["p2"]]
    with nova_sessao() as db:  # o caminho achado fica gravado: a próxima exportação não procura de novo
        assert all(e.xml_path or e.documento_id for e in db.query(EventoNota).filter(EventoNota.empresa_id == eid))
    _exportar(cliente, eid, tipo="ambos", status="todas", incluir_eventos=True, **OUTUBRO)
    assert consultas == [chaves["p2"]]


def test_substituicao_no_issnet_nao_conta_como_xml_faltando(cliente, emp, monkeypatch):
    """O ISSNet cancela a nota substituída sem XML de evento: vai para o relatório com o motivo, não como falta."""
    from datetime import date
    from decimal import Decimal
    from app.jobs import xml_evento
    from app.models import EventoNota, NotaEmitida
    eid, chaves = emp
    monkeypatch.setattr(xml_evento, "_na_sefin", lambda db, ev: None)
    with nova_sessao() as db:
        base = dict(empresa_id=eid, ambiente=1, serie="1", competencia=date(2026, 10, 1), descricao="Serviço",
                    ctribnac="010101", cnbs="000000000", cod_municipio_prestacao="5300108", valor_servico=Decimal("10"))
        esc = db.get(__import__("app.models", fromlist=["Empresa"]).Empresa, eid).escritorio_id
        db.add_all([
            NotaEmitida(escritorio_id=esc, numero=1, id_dps="DPS1", situacao="cancelada", canal="issnet_df",
                        chave=chaves["p2"], **base),
            NotaEmitida(escritorio_id=esc, numero=2, id_dps="DPS2", situacao="autorizada", canal="issnet_df",
                        subst_chave=chaves["p2"], **base),
            EventoNota(empresa_id=eid, chave=chaves["p2"], codigo="105102"),
        ])
        db.commit()
    _, _, _, zf = _exportar(cliente, eid, tipo="ambos", status="todas", incluir_eventos=True, **OUTUBRO)
    resumo = {r[0]: r[1] for r in load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))["Resumo"].iter_rows(values_only=True)
              if r and r[0]}
    assert "XMLs não encontrados no computador" not in resumo
    assert resumo["Eventos sem XML próprio (não é falta)"] == 1


def test_conferencia_do_issnet_na_exportacao(cliente, emp):
    """Notas só do ISSNet ganham aba própria e a fonte; número pulado e recebidas sem resposta vão para o resumo."""
    from datetime import date
    from app.jobs import conferencia_issnet
    from app.models import IssnetSync
    eid, chaves = emp
    with nova_sessao() as db:
        notas = {n.chave: n for n in db.query(Nota).filter(Nota.empresa_id == eid)}
        prest = sorted((chaves[f"p{i}"] for i in range(6)), key=str)
        for i, ch in enumerate(prest):  # numeração emitida no ISSNet: 101, 102 e 106 a 109 (faltam 103 a 105)
            n = notas[ch]
            n.chave = "53001081" + ch[8:]
            n.numero = str(101 + i if i < 2 else 104 + i)
        for ch, n in notas.items():  # as outras prestadas ficam sem número (não entram na sequência)
            if n.papel == "prestada" and ch not in prest:
                n.numero = None
        notas[chaves["t1"]].origem = "issnet"
        notas[chaves["p20"]].origem = "issnet"
        db.add(IssnetSync(empresa_id=eid, situacao="erro", numeros_faltando="104",
                          recebidas_falha_desde=date(2026, 12, 1)))
        db.commit()
    with nova_sessao() as db:
        from app.models import Empresa
        e = db.get(Empresa, eid)
        c = conferencia_issnet.conferir(db, e, db.query(Nota).filter(Nota.empresa_id == eid).all())
        assert c.aplica and len(c.so_issnet) == 2
        assert c.pulados_sem_nota == [104] and c.pulados_a_conferir == [103, 105]
        assert c.tem_risco and any("E232" in a for a in c.avisos)
    _, _, _, zf = _exportar(cliente, eid, tipo="ambos", status="todas", **OUTUBRO)
    wb = load_workbook(io.BytesIO(zf.read("relatorio.xlsx")))
    linhas = [r for r in wb["Resumo"].iter_rows(values_only=True) if r and (r[0] or r[1])]
    resumo = {r[0]: r[1] for r in linhas if r[0]}
    assert resumo["Notas só no ISSNet (fora do Portal Nacional)"] == 2
    assert resumo["Pode haver nota faltando?"] == "Sim, veja abaixo"
    textos = " ".join(str(r[1]) for r in linhas if not r[0])
    assert "103, 105" in textos and "E232" in textos
    assert wb["Só no ISSNet"].max_row == 4  # título, cabeçalho e as 2 notas
    fonte = [r[-1] for r in wb["Notas"].iter_rows(min_row=2, values_only=True)]
    assert fonte.count("Só no ISSNet (não está no Portal Nacional)") == 2
    # PDF também traz a conferência
    _, _, _, zp = _exportar(cliente, eid, tipo="ambos", status="todas", relatorio="pdf", **OUTUBRO)
    assert zp.read("relatorio.pdf").startswith(b"%PDF")


def test_empresa_sem_uf_que_emite_no_df_e_do_df(cliente, emp):
    """Cadastro sem a UF: quem já emitiu nota no DF tem as emitidas conferidas no ISSNet."""
    from app.jobs import issnet
    from app.models import Empresa
    eid, _ = emp
    with nova_sessao() as db:
        e = db.get(Empresa, eid)
        e.uf, e.dados_brasilapi = None, {}
        db.commit()
        assert not issnet.eh_do_df(e)
        assert issnet.eh_do_df(e, db)
