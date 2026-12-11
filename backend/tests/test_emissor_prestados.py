"""Nota emitida entra nos Serviços Prestados na hora (inclusive as do ISSNet do DF, que não passam pelo ADN),
o cancelamento reflete pelo evento e os filtros de data usam a competência por padrão."""
from app.adn.cliente import DocDFe
from app.core.db import nova_sessao
from app.emissor.prestados import espelhar_pendentes
from app.jobs.sincronizador import ResultadoPagina, processar_documento
from app.models import Empresa, EventoNota, Nota
from tests.adn_simulado import evento_xml
from tests.test_emissor_issnet import _df_presumido, _nota, issnet  # noqa: F401  (fixture)
from tests.test_emissor_motor import sefin  # noqa: F401  (fixture)


def _prestadas(cliente, e, **filtros):
    q = "&".join(f"{k}={v}" for k, v in filtros.items())
    return cliente.get(f"/api/empresas/{e['id']}/notas?papel=prestada&{q}").json()


def test_nota_do_issnet_aparece_nos_prestados_na_hora_e_o_cancelamento_reflete(cliente, issnet):  # noqa: F811
    e, s = _df_presumido(cliente)
    n = cliente.post("/api/emissor/notas", json=_nota(e, s, competencia="2026-11-09")).json()
    assert n["situacao"] == "autorizada"
    lista = _prestadas(cliente, e)
    [p] = lista["itens"]
    assert p["chave"] == n["chave"] and p["origem"] == "emitida" and p["status"] == "autorizada"
    assert p["competencia"] and float(p["valor_servico"]) == 1.0  # competência lida do XML da NFS-e
    mes = p["competencia"][:7]
    ini, fim = f"{mes}-01", f"{mes}-28"
    # filtro por competência (padrão) e por emissão
    assert _prestadas(cliente, e, inicio=ini, fim=fim)["total"] == 1
    assert _prestadas(cliente, e, inicio="2030-01-01", fim="2030-01-31")["total"] == 0
    assert _prestadas(cliente, e, inicio="2030-01-01", fim="2030-01-31", campo_data="emissao")["total"] == 0
    # o emissor (competência da nota: 2026-11-09) não mostra a nota duas vezes (a do Contask e a dos prestados)
    emis = cliente.get(f"/api/emissor/empresas/{e['id']}/notas?inicio=2026-11-01&fim=2026-11-30").json()
    assert [i["id"] for i in emis["notas"]] == [n["id"]]
    assert cliente.get(f"/api/emissor/empresas/{e['id']}/notas?inicio=2026-11-01&fim=2026-11-30"
                       "&campo_data=emissao").json()["notas"] == []  # emitida hoje, não em novembro

    r = cliente.post(f"/api/emissor/notas/{n['id']}/cancelar", json={"motivo": "1", "justificativa": "Erro no valor do serviço"})
    assert r.status_code == 200, r.text
    [p] = _prestadas(cliente, e)["itens"]
    assert p["status"] == "cancelada"

    # o mesmo evento vindo depois pelo ADN só completa o NSU (não duplica)
    with nova_sessao() as db:
        emp = db.get(Empresa, e["id"])
        doc = DocDFe(nsu=77, chave=n["chave"], tipo_documento="EVENTO", tipo_evento="Cancelamento", gerado_em=None,
                     xml=evento_xml(n["chave"], "101101"))
        processar_documento(db, emp, doc, set(), ResultadoPagina())
        db.commit()
        evs = db.query(EventoNota).filter_by(empresa_id=emp.id, chave=n["chave"]).all()
        assert [(ev.codigo, ev.nsu) for ev in evs] == [("101101", 77)]


def test_homologacao_nao_entra_nos_prestados(cliente, sefin):  # noqa: F811
    from tests.test_emissor_lote import _pronta
    e, s = _pronta(cliente)
    r = cliente.post("/api/emissor/notas", json={"empresa_id": e["id"], "servico_id": s["id"], "valor": "10.00", "competencia": "2026-11-09",
                                                 "tomador": None})
    assert r.status_code == 201 and r.json()["situacao"] == "autorizada", r.text
    assert _prestadas(cliente, e)["total"] == 0


def test_notas_emitidas_antes_entram_ao_subir(cliente, issnet):  # noqa: F811
    e, s = _df_presumido(cliente)
    n = cliente.post("/api/emissor/notas", json=_nota(e, s)).json()
    with nova_sessao() as db:  # como se a nota fosse de antes desta função
        db.query(Nota).filter_by(chave=n["chave"]).delete()
        db.commit()
        assert espelhar_pendentes(db) == 1
        assert espelhar_pendentes(db) == 0
    assert _prestadas(cliente, e)["total"] == 1
