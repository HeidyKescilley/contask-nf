"""Captura de NF-e de entrada contra uma SEFAZ simulada: NSU, intervalo de 1 hora, ciência automática,
XML completo, eventos, autXML e isolamento entre escritórios. Dados fictícios."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.db import nova_sessao
from app.jobs import entradas
from app.models import Empresa, NfeEntrada, NfeEvento, NfeSync
from app.sefaz.distribuicao import (
    ConsumoIndevido, DocZip, ErroSefaz, RetornoDist, RetornoEvento,
)
from tests.certs import dv_cnpj
from tests.test_busca import C1, C3, CONTAB, base  # noqa: F401 (fixture)
from tests.test_sefaz_entradas import NS_NFE

FORNECEDOR = dv_cnpj("998887770001")
OUTRO = dv_cnpj("776665550001")  # empresa de outro escritório


def chave(n: int) -> str:
    return f"5326121122233300018155001{n:09d}1{n:08d}"[:44].ljust(44, "0")


def res_nfe(ch: str, situacao: str = "1") -> bytes:
    return (f'<resNFe xmlns="{NS_NFE}" versao="1.01"><chNFe>{ch}</chNFe><CNPJ>{FORNECEDOR}</CNPJ>'
            f"<xNome>Fornecedor</xNome><dhEmi>2026-12-01T10:00:00-03:00</dhEmi><tpNF>1</tpNF><vNF>100.00</vNF>"
            f"<nProt>1</nProt><cSitNFe>{situacao}</cSitNFe></resNFe>").encode()


def proc_nfe(ch: str, dest: str) -> bytes:
    return (f'<nfeProc xmlns="{NS_NFE}" versao="4.00"><NFe><infNFe Id="NFe{ch}" versao="4.00"><ide><mod>55</mod>'
            f"<serie>1</serie><nNF>7</nNF><dhEmi>2026-12-01T10:00:00-03:00</dhEmi><tpNF>1</tpNF></ide>"
            f"<emit><CNPJ>{FORNECEDOR}</CNPJ><xNome>Fornecedor</xNome></emit><dest><CNPJ>{dest}</CNPJ></dest>"
            f"<total><ICMSTot><vProd>100.00</vProd><vNF>100.00</vNF></ICMSTot></total></infNFe></NFe>"
            f"<protNFe><infProt><chNFe>{ch}</chNFe><nProt>1</nProt></infProt></protNFe></nfeProc>").encode()


def cancelamento(ch: str) -> bytes:
    return (f'<resEvento xmlns="{NS_NFE}" versao="1.01"><CNPJ>{FORNECEDOR}</CNPJ><chNFe>{ch}</chNFe>'
            f"<dhEvento>2026-12-02T09:00:00-03:00</dhEvento><tpEvento>110111</tpEvento><nSeqEvento>1</nSeqEvento>"
            f"<xEvento>Cancelamento</xEvento><nProt>2</nProt></resEvento>").encode()


class SefazSimulada:
    def __init__(self):
        self.filas: dict[str, list[DocZip]] = {}
        self.chamadas: list[tuple] = []
        self.ciencias: list[tuple[str, str]] = []
        self.bloquear = False
        self.resposta_ciencia = "135"
        self.antigas: dict[str, str] = {}  # chave -> destinatário: notas sem NSU (antes do 1º uso da distribuição)
        self.manifestadas: set[str] = set()

    def publicar(self, cnpj: str, schema: str, xml: bytes) -> None:
        fila = self.filas.setdefault(cnpj, [])
        fila.append(DocZip(nsu=len(fila) + 1, schema=schema, xml=xml))

    def fabrica(self, pfx, senha):
        return _Cliente(self)


class _Cliente:
    def __init__(self, s: SefazSimulada):
        self.s = s

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def distribuicao(self, *, uf, doc, ult_nsu=None, chave=None):
        self.s.chamadas.append((doc, chave or ult_nsu))
        if self.s.bloquear:
            raise ConsumoIndevido("Consumo indevido", 3)
        if chave:
            if self.s.antigas.get(chave) != doc:
                return RetornoDist("137", "Nenhum documento", 0, 0)
            xml, schema = ((proc_nfe(chave, doc), "procNFe_v4.00.xsd") if chave in self.s.manifestadas
                           else (res_nfe(chave), "resNFe_v1.01.xsd"))
            return RetornoDist("138", "Documento localizado", 0, 0, [DocZip(nsu=None, schema=schema, xml=xml)])
        fila = self.s.filas.get(doc, [])
        docs = [d for d in fila if d.nsu > (ult_nsu or 0)][:2]  # páginas pequenas para testar a paginação
        maximo = len(fila)
        if not docs:
            return RetornoDist("137", "Nenhum documento", ult_nsu or 0, maximo)
        return RetornoDist("138", "Documentos localizados", docs[-1].nsu, maximo, docs)

    def ciencia(self, *, doc, chave):
        self.s.ciencias.append((doc, chave))
        self.s.manifestadas.add(chave)
        if self.s.resposta_ciencia == "135":
            # Depois da ciência, a SEFAZ coloca o XML completo na fila do destinatário
            self.s.publicar(doc, "procNFe_v4.00.xsd", proc_nfe(chave, doc))
        if self.s.resposta_ciencia == "erro":
            raise ErroSefaz("999 - falha", "999")
        return RetornoEvento(self.s.resposta_ciencia, "x", "891" if self.s.resposta_ciencia == "135" else None, b"")


    def manifestar(self, *, doc, chave, tipo, justificativa=None):
        self.s.conclusivas = getattr(self.s, "conclusivas", []) + [(chave, tipo, justificativa)]
        return RetornoEvento("135", "Evento registrado", "892", b"<retEvento/>")


class Relogio:
    def __init__(self):
        self.t = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t


def _ligar(empresa_id: int, ligar: bool = True) -> None:
    with nova_sessao() as db:
        db.get(Empresa, empresa_id).captura_nfe = ligar
        db.commit()


def _rodar(sefaz, empresa_id, relogio):
    with nova_sessao() as db:
        return entradas.capturar(db, db.get(Empresa, empresa_id), sefaz.fabrica, momento=relogio)


def _notas(empresa_id):
    with nova_sessao() as db:
        return {n.chave: (n.completa, n.situacao, n.manifestacao, n.ciencia_em is not None)
                for n in db.scalars(select(NfeEntrada).where(NfeEntrada.empresa_id == empresa_id))}


def test_desligada_nao_consulta(base):
    s = SefazSimulada()
    r = _rodar(s, base[C3], Relogio())
    assert s.chamadas == [] and r.mensagem == "Captura desligada."


def test_procuracao_nao_vale_sem_certificado_da_mesma_raiz(base):
    # C1 usa o certificado da contabilidade (outra raiz): a SEFAZ não aceitaria
    s = SefazSimulada()
    _ligar(base[C1])
    r = _rodar(s, base[C1], Relogio())
    assert s.chamadas == [] and r.situacao == "sem_certificado"


def test_fluxo_completo_resumo_ciencia_xml_e_intervalo(base):
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    for n in (1, 2, 3):
        s.publicar(C3, "resNFe_v1.01.xsd", res_nfe(chave(n)))
    r = _rodar(s, base[C3], rel)
    assert r.situacao == "em_dia" and r.notas_novas == 3 and r.ciencias == 3
    assert {c for _, c in s.ciencias} == {chave(1), chave(2), chave(3)}
    assert all(v == (False, "autorizada", "210210", True) for v in _notas(base[C3]).values())
    with nova_sessao() as db:
        sync = db.get(NfeSync, base[C3])
        assert sync.ultimo_nsu == 3
        ev = db.scalars(select(NfeEvento).where(NfeEvento.empresa_id == base[C3])).all()
        assert {(e.codigo, e.origem) for e in ev} == {("210210", "contask")}

    # Antes de 1 hora: não consulta de novo (regra da SEFAZ)
    antes = len(s.chamadas)
    rel.t += timedelta(minutes=59)
    assert _rodar(s, base[C3], rel).mensagem == "Aguardando o intervalo da SEFAZ."
    assert len(s.chamadas) == antes

    # Depois de 1 hora: chegam os XMLs completos, partindo do NSU salvo (exclusivo)
    rel.t += timedelta(minutes=2)
    r = _rodar(s, base[C3], rel)
    assert s.chamadas[antes] == (C3, 3)
    assert r.xmls_completos == 3 and r.ciencias == 0
    assert all(v[0] for v in _notas(base[C3]).values())


def test_cancelamento_vem_do_evento_e_cancelada_nao_recebe_ciencia(base):
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    s.publicar(C3, "resNFe_v1.01.xsd", res_nfe(chave(9)))
    s.publicar(C3, "resEvento_v1.01.xsd", cancelamento(chave(9)))
    r = _rodar(s, base[C3], rel)
    assert _notas(base[C3])[chave(9)][1] == "cancelada"
    assert r.ciencias == 0 and s.ciencias == []


def test_656_bloqueia_por_uma_hora_sem_perder_o_nsu(base):
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    s.bloquear = True
    r = _rodar(s, base[C3], rel)
    assert r.situacao == "bloqueada" and "outro sistema" in r.mensagem
    with nova_sessao() as db:
        sync = db.get(NfeSync, base[C3])
        assert sync.ultimo_nsu == 0
        assert entradas._utc(sync.proxima_consulta_em) == rel.t + timedelta(hours=1)


def test_autxml_so_fica_se_o_destinatario_for_do_escritorio(base):
    """A contabilidade recebe pelo autXML notas de clientes: ficam na empresa certa ou são descartadas."""
    s, rel = SefazSimulada(), Relogio()
    _ligar(base["contab"])
    s.publicar(CONTAB, "procNFe_v4.00.xsd", proc_nfe(chave(21), C1))  # cliente do escritório
    s.publicar(CONTAB, "procNFe_v4.00.xsd", proc_nfe(chave(22), OUTRO))  # fora do cadastro
    r = _rodar(s, base["contab"], rel)
    assert r.descartados == 1
    assert chave(21) in _notas(base[C1])
    with nova_sessao() as db:
        todas = db.scalars(select(NfeEntrada.chave)).all()
    assert chave(22) not in todas


def test_rejeicao_definitiva_da_ciencia_nao_repete(base):
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    s.resposta_ciencia = "596"
    s.publicar(C3, "resNFe_v1.01.xsd", res_nfe(chave(30)))
    _rodar(s, base[C3], rel)
    rel.t += timedelta(hours=2)
    _rodar(s, base[C3], rel)
    assert len(s.ciencias) == 1
    with nova_sessao() as db:
        n = db.scalar(select(NfeEntrada).where(NfeEntrada.chave == chave(30)))
        assert n.ciencia_em is None and n.ciencia_erro.startswith("596")


def test_agendador_roda_so_as_empresas_ligadas(base):
    s = SefazSimulada()
    _ligar(base[C3])
    ag = entradas.Agendador(nova_sessao, s.fabrica)
    assert ag.rodada() == 1
    assert {doc for doc, _ in s.chamadas} == {C3}


def test_api_liga_captura_so_com_certificado_da_empresa(base, cliente):
    r = cliente.put(f"/api/empresas/{base[C1]}/entradas/captura", json={"ligar": True})
    assert r.status_code == 422 and "Procuração não vale" in r.json()["detail"]
    r = cliente.put(f"/api/empresas/{base[C3]}/entradas/captura", json={"ligar": True})
    assert r.status_code == 200 and r.json()["ligada"] and r.json()["certificado"]["ok"]
    assert cliente.get(f"/api/empresas/{base[C3]}/entradas/captura").json()["situacao"] == "nunca"


def test_listagem_de_empresas_mostra_a_captura(base, cliente):
    """A listagem traz se a captura está ligada e se dá para ligar (certificado da mesma raiz)."""
    _ligar(base[C3])
    por_id = {e["id"]: e for e in cliente.get("/api/empresas").json()}
    assert por_id[base[C3]]["captura_nfe"] and por_id[base[C3]]["captura_nfe_disponivel"]
    assert not por_id[base[C1]]["captura_nfe"] and not por_id[base[C1]]["captura_nfe_disponivel"]
    cliente.put(f"/api/empresas/{base[C3]}/entradas/captura", json={"ligar": False})
    assert not cliente.get(f"/api/empresas/{base[C3]}").json()["captura_nfe"]


def test_api_lista_detalhe_xml_e_isolamento(base, cliente):
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    s.publicar(C3, "resNFe_v1.01.xsd", res_nfe(chave(40)))
    _rodar(s, base[C3], rel)
    d = cliente.get(f"/api/empresas/{base[C3]}/entradas").json()
    assert d["total"] == 1 and d["totais"]["sem_xml"] == 1
    item = d["itens"][0]
    assert item["manifestacao"] == "210210" and item["ciencia_em"] and item["dias_para_prazo"] is not None
    assert cliente.get(f"/api/empresas/{base[C3]}/entradas", params={"q": "Fornecedor"}).json()["total"] == 1
    assert cliente.get(f"/api/empresas/{base[C3]}/entradas", params={"q": "100,00"}).json()["total"] == 1
    assert cliente.get(f"/api/empresas/{base[C3]}/entradas", params={"situacao": "cancelada"}).json()["total"] == 0
    det = cliente.get(f"/api/entradas/{item['id']}").json()
    assert [e["origem"] for e in det["eventos"]] == ["contask"]
    x = cliente.get(f"/api/entradas/{item['id']}/xml")
    assert x.status_code == 200 and b"resNFe" in x.content

    # Outro escritório não enxerga a nota nem a empresa
    cliente.post("/api/auth/sair")
    r = cliente.post("/api/auth/cadastrar", json={"nome": "Outro", "email": "outro@contask.local", "senha": "Senha-Forte-123"})
    assert r.status_code == 201, r.text
    assert cliente.get(f"/api/entradas/{item['id']}").status_code == 404
    assert cliente.get(f"/api/entradas/{item['id']}/xml").status_code == 404
    assert cliente.get(f"/api/empresas/{base[C3]}/entradas").status_code == 404
    assert cliente.put(f"/api/empresas/{base[C3]}/entradas/captura", json={"ligar": False}).status_code == 404


def test_segundo_656_seguido_espera_so_1_hora(base):
    """Bloqueio seguido: espera só a hora pedida pela SEFAZ e tenta de novo (decisão de 27/12/2026)."""
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    s.bloquear = True
    _rodar(s, base[C3], rel)
    rel.t += timedelta(hours=1, minutes=1)
    r = _rodar(s, base[C3], rel)
    assert r.situacao == "bloqueada" and "1 hora" in r.mensagem and "outro sistema" in r.mensagem
    with nova_sessao() as db:
        assert entradas._utc(db.get(NfeSync, base[C3]).proxima_consulta_em) == rel.t + entradas.ESPERA_SEM_DOCUMENTOS
    s.bloquear = False
    rel.t += entradas.ESPERA_SEM_DOCUMENTOS + timedelta(minutes=1)
    assert _rodar(s, base[C3], rel).situacao == "em_dia"


def test_busca_pela_chave_traz_notas_antigas_com_ciencia_e_xml(base):
    """Notas anteriores ao 1º uso da distribuição não têm NSU: vêm pela chave, com ciência e XML completo."""
    s, relogio = SefazSimulada(), Relogio()
    _ligar(base[C3])
    a, b, de_outro = chave(501), chave(502), chave(503)
    s.antigas = {a: C3, b: C3, de_outro: OUTRO}
    with nova_sessao() as db:
        e = db.get(Empresa, base[C3])
        r = entradas.buscar_por_chave(db, e, s.fabrica, [a, b, de_outro, "123"], momento=relogio)
    assert r.ciencias == 2 and r.xmls_completos == 2
    assert {ch for _, ch in s.ciencias} == {a, b}
    notas = _notas(base[C3])
    assert set(notas) == {a, b} and all(v[0] and v[3] for v in notas.values())
    assert len(s.chamadas) == 5  # 3 chaves + 2 depois da ciência


def test_busca_pela_chave_respeita_o_limite_e_o_bloqueio(base):
    s, relogio = SefazSimulada(), Relogio()
    _ligar(base[C3])
    chaves = [chave(600 + i) for i in range(30)]
    s.antigas = {c: C3 for c in chaves}
    with nova_sessao() as db:
        entradas.buscar_por_chave(db, db.get(Empresa, base[C3]), s.fabrica, chaves, momento=relogio, limite=20)
    assert len(s.chamadas) == 20
    s2 = SefazSimulada()
    s2.bloquear = True
    with nova_sessao() as db:
        r = entradas.buscar_por_chave(db, db.get(Empresa, base[C3]), s2.fabrica, [chave(700)], momento=relogio)
        assert "bloqueou" in r.mensagem
        assert db.get(NfeSync, base[C3]).situacao == "bloqueada"
        r = entradas.buscar_por_chave(db, db.get(Empresa, base[C3]), s2.fabrica, [chave(701)], momento=relogio)
    assert len(s2.chamadas) == 1  # bloqueado: nem tenta de novo antes de 1 hora


def proc_cancelamento(ch: str) -> bytes:
    return (f'<procEventoNFe xmlns="{NS_NFE}" versao="1.00"><evento versao="1.00"><infEvento Id="ID110111{ch}01">'
            f"<cOrgao>53</cOrgao><tpAmb>1</tpAmb><CNPJ>{FORNECEDOR}</CNPJ><chNFe>{ch}</chNFe>"
            f"<dhEvento>2026-12-02T09:00:00-03:00</dhEvento><tpEvento>110111</tpEvento><nSeqEvento>1</nSeqEvento>"
            f"<verEvento>1.00</verEvento><detEvento versao=\"1.00\"><descEvento>Cancelamento</descEvento></detEvento>"
            f"</infEvento></evento><retEvento versao=\"1.00\"><infEvento><cStat>135</cStat><nProt>9</nProt>"
            f"<chNFe>{ch}</chNFe><tpEvento>110111</tpEvento></infEvento></retEvento></procEventoNFe>").encode()


def test_envio_unico_de_xml_reconhece_nfe_de_entrada(base, cliente):
    """O mesmo Enviar XML das NFS-e reconhece NF-e: só as destinadas a empresas do escritório, sem ciência, e
    completa resumos já capturados."""
    import io
    import zipfile
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    s.publicar(C3, "resNFe_v1.01.xsd", res_nfe(chave(80)))
    s.resposta_ciencia = "596"  # a ciência falha: a nota fica só com o resumo
    _rodar(s, base[C3], rel)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.xml", proc_nfe(chave(81), C3))
        z.writestr("pasta/b.xml", proc_nfe(chave(82), C3))
        z.writestr("outro.xml", proc_nfe(chave(83), OUTRO))
        z.writestr("canc.xml", proc_cancelamento(chave(82)))
        z.writestr("leia.txt", b"ignorar")
    arquivos = [("arquivos", ("notas.zip", buf.getvalue(), "application/zip")),
                ("arquivos", ("completa.xml", proc_nfe(chave(80), C3), "application/xml")),
                ("arquivos", ("repetida.xml", proc_nfe(chave(81), C3), "application/xml")),
                ("arquivos", ("lixo.xml", b"<html>nada</html>", "application/xml"))]
    r = cliente.post("/api/notas/importar", files=arquivos)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["nfe_novas"], d["nfe_completadas"], d["duplicadas"], d["sem_empresa"], d["nao_nfse"]) == (2, 1, 1, 1, 1)
    assert d["notas_novas"] == 0 and d["eventos_novos"] == 1
    assert [e["entradas"] for e in d["empresas"]] == [2]
    notas = _notas(base[C3])
    assert set(notas) == {chave(80), chave(81), chave(82)} and all(v[0] for v in notas.values())
    assert notas[chave(82)][1] == "cancelada"
    assert not notas[chave(81)][3]  # importada: sem ciência
    with nova_sessao() as db:  # a importada fica marcada; a que veio da SEFAZ e só foi completada, não
        origens = {n.chave: n.origem for n in db.query(NfeEntrada).filter(NfeEntrada.empresa_id == base[C3])}
    assert origens == {chave(80): None, chave(81): "importada", chave(82): "importada"}
    # Outro escritório não grava nas empresas deste: a nota fica como "de outra empresa"
    cliente.post("/api/auth/sair")
    assert cliente.post("/api/auth/cadastrar", json={"nome": "Outro", "email": "o2@contask.local",
                                                     "senha": "Senha-Forte-123"}).status_code == 201
    d = cliente.post("/api/notas/importar",
                     files=[("arquivos", ("a.xml", proc_nfe(chave(90), C3), "application/xml"))]).json()
    assert d["nfe_novas"] == 0 and d["sem_empresa"] == 1
    assert chave(90) not in _notas(base[C3])


def test_manifestacao_conclusiva_so_com_confirmacao_e_justificativa(base, cliente, monkeypatch):
    s, rel = SefazSimulada(), Relogio()
    _ligar(base[C3])
    s.publicar(C3, "resNFe_v1.01.xsd", res_nfe(chave(60)))
    s.publicar(C3, "resNFe_v1.01.xsd", res_nfe(chave(61)))
    _rodar(s, base[C3], rel)
    ids = [i["id"] for i in cliente.get(f"/api/empresas/{base[C3]}/entradas").json()["itens"]]
    monkeypatch.setattr(entradas, "fabrica_padrao", lambda amb: s.fabrica)
    # Sem a confirmação da pessoa, nada sai
    r = cliente.post("/api/entradas/manifestacao", json={"notas": ids, "tipo": "210200"})
    assert r.status_code == 400 and not getattr(s, "conclusivas", [])
    # Operação não realizada exige justificativa
    r = cliente.post("/api/entradas/manifestacao", json={"notas": ids[:1], "tipo": "210240", "confirmado": True})
    assert r.status_code == 400
    r = cliente.post("/api/entradas/manifestacao", json={"notas": ids, "tipo": "210200", "confirmado": True})
    assert r.status_code == 200 and r.json()["registradas"] == 2
    assert {t for _, t, _ in s.conclusivas} == {"210200"}
    assert {v[2] for v in _notas(base[C3]).values()} == {"210200"}
    r = cliente.post("/api/entradas/manifestacao", json={"notas": ids[:1], "tipo": "210240", "confirmado": True,
                                                         "justificativa": "Mercadoria devolvida por avaria"})
    assert r.json()["registradas"] == 1 and s.conclusivas[-1][2] == "Mercadoria devolvida por avaria"
    # Tipo que não é conclusivo é recusado
    assert cliente.post("/api/entradas/manifestacao", json={"notas": ids, "tipo": "210210", "confirmado": True}).status_code == 422
