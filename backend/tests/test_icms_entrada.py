"""ICMS na entrada (DF): fórmulas portadas do contask-precificacao, ST destacada, manifesto em lote, réplica por NCM,
só contribuinte do ICMS e isolamento entre escritórios. Dados fictícios."""
from datetime import datetime, timezone
from decimal import Decimal as D

from app.core.config import config
from app.core.db import nova_sessao
from app.fiscal.nfe_itens import Item, Nota, ler
from app.icms import calculo as c
from app.icms import regras
from app.models import Empresa, NfeEntrada
from tests.certs import dv_cnpj
from tests.test_assistente import llm  # noqa: F401 (fixture)

EMPRESA = dv_cnpj("112223330001")
FORNECEDOR = dv_cnpj("998887770001")
NS = "http://www.portalfiscal.inf.br/nfe"
Z = D(0)


def nota(**k) -> Nota:
    b = dict(chave="c", numero="1", modelo="55", data=None, tipo="1", finalidade="1", emitente_doc=FORNECEDOR,
             emitente_nome="F", emitente_uf="SP", emitente_crt="3", destinatario_doc=EMPRESA, destinatario_nome="E",
             destinatario_uf="DF", destinatario_ie="0712345600112", ind_ie_dest="1")
    b.update(k)
    return Nota(**b)


def item(**k) -> Item:
    b = dict(n_item=1, codigo="", ean="", descricao="PECA", ncm="85114000", cest="0107600", cfop="6102", unidade="UN",
             quantidade=D(1), v_prod=D(1000), v_frete=Z, v_seg=Z, v_outro=Z, v_desc=Z, orig="0", cst="00", v_icms=D(70),
             p_icms=D(7), v_bc_st=Z, v_icms_st=Z, v_fcp_st=Z, v_st_retido=Z, v_ipi=Z, cst_pis="", cclasstrib="", servico=False)
    b.update(k)
    return Item(**b)


P = c.Perfil("DF", [], False, False)


def analisar(dest="revenda", perfil=P, n=None, aj=None, **k):
    return c.analisar_item(n or nota(), item(**k), perfil, dest, aj)


# ---------------------------------------------------------------------------------------------------------------
# Tabela e fórmulas (os mesmos números dos testes do contask-precificacao)
# ---------------------------------------------------------------------------------------------------------------

def test_tabela_carrega_as_511_regras_com_cest_e_origem():
    t = regras.tabela()
    assert len(t) == 511
    assert all(r.cest and all(len(x) == 7 for x in r.cest) and not (r.origem and r.origem.ilegivel) for r in t)
    assert regras.ler_origem("exceto SP") == regras.Origem(exceto=("SP",))
    assert regras.ler_origem("ver subitem 40.16").ilegivel


def test_aliquotas_e_mva_ajustada():
    assert [c.aliquota_interestadual(u, o) for u, o in [("SP", "0"), ("ES", "0"), ("SP", "2"), ("GO", "0")]] == \
        [D("0.07"), D("0.12"), D("0.04"), D("0.12")]
    assert [c.aliquota_interna(n)[0] for n in ["94012000", "94013000", "22030000", "62034200"]] == \
        [D("0.2"), D("0.12"), D("0.29"), D("0.12")]
    assert c.mva_ajustada(D("0.7178"), D("0.07"), D("0.2")) == D("0.9969")
    assert c.mva_ajustada(D("0.3"), D("0.12"), D("0.12")) == D("0.3")


def test_st_que_falta_e_fornecedor_do_simples():
    r = analisar()
    assert (r.st.resposta, r.st.valor) == ("sim", D("329.38"))
    s = analisar(n=nota(emitente_crt="1"), v_icms=Z)
    assert s.st.valor == D("273.56") and s.st.calculo["mva"] == D("0.7178") and s.st.calculo["icms_proprio"] == D("70.00")


def test_difal_base_dupla_exemplo_da_cotri_31_2024():
    r = analisar("uso_consumo", ncm="84719012", cest="")
    assert (r.difal.resposta, r.difal.valor, r.difal.calculo["base"]) == ("sim", D("162.50"), D("1162.50"))
    assert r.st.resposta == "nao"


def test_excecao_de_sp_da_observacao_28_19():
    assert "vinda de SP" in analisar(ncm="70071100", cest="0101500").st.motivo
    assert analisar(n=nota(emitente_uf="MG"), ncm="70071100", cest="0101500").st.resposta == "sim"


# ---------------------------------------------------------------------------------------------------------------
# ST destacada: não recolhe, mas confere o valor pago
# ---------------------------------------------------------------------------------------------------------------

def test_st_destacada_que_confere_nao_recolhe_e_mostra_o_valor():
    r = analisar(v_icms_st=D("329.38"), cst="10")
    assert r.st_na_nota["tipo"] == "destacada" and r.st_na_nota["valor"] == D("329.38")
    assert r.st.resposta == "nao" and "não precisa recolher" in r.st.motivo


def test_st_destacada_a_menos_pede_o_complemento_e_a_mais_vai_para_conferencia():
    menos = analisar(v_icms_st=D(300), cst="10")
    assert (menos.st.resposta, menos.st.valor) == ("sim", D("29.38")) and "complemento" in menos.st.motivo
    assert analisar(v_icms_st=D(400), cst="10").st.resposta == "conferir"


def test_st_recolhida_antes_cst_60():
    r = analisar(cst="60", v_icms=Z, v_st_retido=D(50))
    assert r.st_na_nota["tipo"] == "retida_antes" and r.st.resposta == "nao"


def test_uso_e_consumo_desconta_a_st_destacada_do_difal():
    r = analisar("uso_consumo", ncm="84719012", cest="", v_icms_st=D(100))
    assert (r.difal.resposta, r.difal.valor) == ("sim", D("62.50"))


# ---------------------------------------------------------------------------------------------------------------
# Destinação do manifesto e tributação escolhida no item
# ---------------------------------------------------------------------------------------------------------------

def test_sem_manifesto_nao_calcula():
    r = c.analisar_item(nota(), item(), P, None, None)
    assert r.st.resposta == "conferir" and "manifesto" in r.st.motivo


def test_industrializacao_nao_tem_st_nem_difal():
    r = analisar("industrializacao")
    assert r.st.resposta == "nao" and r.difal.resposta == "nao"


def test_ativo_e_insumo_de_servico_vao_para_o_difal():
    for d in ("ativo", "insumo_servico"):
        assert analisar(d, ncm="84719012", cest="").difal.resposta == "sim"


def test_antecipacao_so_para_empresa_marcada_e_revenda_sem_st():
    sem = analisar(ncm="84719012", cest="")
    assert sem.antecipacao.resposta == "nao"
    com = analisar(perfil=c.Perfil("DF", [], False, True), ncm="84719012", cest="")
    assert (com.antecipacao.resposta, com.antecipacao.valor) == ("sim", D("130.00"))
    # mercadoria da ST não tem antecipação parcial
    assert analisar(perfil=c.Perfil("DF", [], False, True)).antecipacao.resposta == "nao"


def test_tratamento_escolhido_no_item_passa_por_cima_da_destinacao():
    r = analisar("revenda", aj=c.Ajuste(tratamento="difal"), ncm="84719012", cest="")
    assert r.difal.resposta == "sim" and r.st.motivo == "Tributação escolhida no item"
    n = analisar(aj=c.Ajuste(tratamento="nenhum"))
    assert n.st.resposta == n.difal.resposta == n.antecipacao.resposta == "nao"
    # destinação do item vale mais que a da nota
    u = analisar("revenda", aj=c.Ajuste(destinacao="uso_consumo"), ncm="84719012", cest="")
    assert u.destinacao == "uso_consumo" and u.destinacao_origem == "item" and u.difal.resposta == "sim"


def test_mva_e_aliquota_informadas_no_item():
    r = analisar(aj=c.Ajuste(mva=D("0.5")))
    assert r.st.calculo["mva"] == D("0.5")


def test_devolucao_e_destinatario_sem_ie():
    assert analisar(n=nota(finalidade="4")).st.resposta == "nao"
    assert analisar("uso_consumo", n=nota(ind_ie_dest="9"), ncm="84719012", cest="").difal.resposta == "nao"


def test_sugestao_pelo_cnae():
    assert c.finalidade_sugerida(c.Perfil("DF", ["4530703"], False, False), "28")[0] == "revenda"
    assert c.finalidade_sugerida(c.Perfil("DF", ["8630503"], False, False), None)[0] == "uso_consumo"
    assert c.finalidade_sugerida(c.Perfil("DF", ["1091102"], False, False), None)[0] == "industrializacao"


def test_sugestao_pelo_segmento_do_ncm():
    """O NCM diz o ramo da mercadoria; comparado com os CNAEs da empresa, sugere a destinação."""
    def sug(cnaes, ncm):
        return c.finalidade_sugerida(c.Perfil("DF", cnaes, False, False), None, "6102", ncm)[0]
    cosmeticos = ["4646002"]
    assert sug(cosmeticos, "33059000") == "revenda"
    assert sug(cosmeticos, "84713012") == "ativo"  # computador fora do ramo
    assert sug(cosmeticos, "84439933") == "uso_consumo"  # toner
    assert sug(cosmeticos, "34022000") == "uso_consumo"  # detergente
    assert sug(["9602501"], "33051000") == "insumo_servico"  # salão de beleza e xampu
    assert sug(["8630503"], "90183119") == "insumo_servico"  # clínica e seringa
    assert sug(["8630503"], "90221200") == "ativo"  # clínica e raio-x
    assert sug(["4520001"], "87083090") == "insumo_servico"  # oficina e pastilha de freio
    assert sug(["1091102"], "11010010") == "industrializacao"  # padaria industrial e farinha
    assert sug(["1091102"], "48191000") == "industrializacao"  # embalagem para quem produz
    assert sug(["4711302"], "85167100") == "revenda"  # supermercado revende de tudo
    assert sug(["6920601"], "94013000") == "ativo"  # escritório e cadeira
    assert sug(["4772500", "4761003"], "48025610") == "revenda"  # CNAE secundário de papelaria
    assert sug(cosmeticos, "99999999") == ""  # NCM sem segmento: não sugere


def test_sugestao_pelo_cfop_do_fornecedor():
    p = c.Perfil("DF", ["4530703"], False, False)
    assert c.finalidade_sugerida(p, "28", "6152")[0] == "transferencia"
    assert c.finalidade_sugerida(p, "28", "5202")[0] == "devolucao"
    assert c.finalidade_sugerida(p, "28", "6915")[0] == "remessa"
    # Bonificação (5910), amostra (5911) e outras saídas (5949) não dizem a destinação: vale o NCM contra o CNAE
    for cfop in ("5910", "6911", "5949", "6102"):
        assert c.finalidade_sugerida(p, "28", cfop)[0] == "revenda"
    assert "bonificacao" not in c.DESTINACOES


# ---------------------------------------------------------------------------------------------------------------
# API: só contribuinte, manifesto em lote, réplica por NCM e isolamento
# ---------------------------------------------------------------------------------------------------------------

def _xml(ch: str, itens: list[tuple[str, str, str, str]], dest_ie: str = "0712345600112") -> bytes:
    dets = "".join(
        f'<det nItem="{n}"><prod><cProd>P{n}</cProd><cEAN>SEM GTIN</cEAN><xProd>{desc}</xProd><NCM>{ncm}</NCM>'
        f"<CFOP>6102</CFOP><uCom>UN</uCom><qCom>1</qCom><vProd>1000.00</vProd></prod><imposto>"
        f"<ICMS><ICMS{'10' if st != '0' else '00'}><orig>0</orig><CST>{'10' if st != '0' else '00'}</CST><vICMS>70.00</vICMS>"
        f"<vICMSST>{st}</vICMSST></ICMS{'10' if st != '0' else '00'}></ICMS></imposto></det>"
        for n, (desc, ncm, st, _) in enumerate(itens, 1))
    return (f'<nfeProc xmlns="{NS}"><NFe><infNFe Id="NFe{ch}" versao="4.00"><ide><mod>55</mod><nNF>77</nNF>'
            f"<dhEmi>2026-12-10T10:00:00-03:00</dhEmi><tpNF>1</tpNF><finNFe>1</finNFe></ide>"
            f"<emit><CNPJ>{FORNECEDOR}</CNPJ><xNome>Fornecedor SP</xNome><enderEmit><UF>SP</UF></enderEmit><CRT>3</CRT></emit>"
            f"<dest><CNPJ>{EMPRESA}</CNPJ><xNome>Empresa DF</xNome><enderDest><UF>DF</UF></enderDest>"
            f"<indIEDest>1</indIEDest><IE>{dest_ie}</IE></dest>{dets}</infNFe></NFe></nfeProc>").encode()


def _preparar(cliente, uf="DF"):
    esc = cliente.get("/api/auth/eu").json()["escritorio"]["id"]
    pasta = config().dados_dir / "entradas"
    pasta.mkdir(parents=True, exist_ok=True)
    ids = []
    with nova_sessao() as db:
        e = Empresa(escritorio_id=esc, cnpj=EMPRESA, razao_social="Empresa DF", uf=uf,
                    dados_brasilapi={"cnae_fiscal": 8630503})
        db.add(e)
        db.flush()
        for k, itens in enumerate([[("PARAFUSO", "84719012", "0", ""), ("PARAFUSO B", "84719012", "0", ""),
                                    ("PECA", "85114000", "329.38", "")], [("MESA", "84719012", "0", "")]]):
            ch = f"53261299888777000155550010000000{k + 1}1000000{k + 1}"[:44].ljust(44, "0")
            (pasta / f"{ch}.xml").write_bytes(_xml(ch, itens))
            n = NfeEntrada(empresa_id=e.id, chave=ch, completa=True, numero=str(77 + k), situacao="autorizada", modelo="55",
                           emitente_nome="Fornecedor SP", emitente_uf="SP",
                           data_emissao=datetime(2026, 12, 10, 13, tzinfo=timezone.utc), xml_path=f"entradas/{ch}.xml")
            db.add(n)
            db.flush()
            ids.append(n.id)
        db.commit()
        return e.id, ids


def test_le_o_xml_com_st_destacada():
    x = ler(_xml("1" * 44, [("PECA", "85114000", "329.38", "")]))
    assert x.itens[0].v_st == D("329.38") and x.itens[0].ean == "" and x.ind_ie_dest == "1"


def test_so_contribuinte_do_icms_calcula(cliente):
    emp, _ = _preparar(cliente)
    cfg = cliente.get(f"/api/empresas/{emp}/icms/config").json()
    assert cfg["liberado"] is False and cfg["sugestao_contribuinte"]["sugestao"] is True
    assert cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12").status_code == 409
    r = cliente.put(f"/api/empresas/{emp}/icms/config", json={"contribuinte": False})
    assert r.json()["liberado"] is False and "não é contribuinte" in r.json()["motivo"]
    assert cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12").status_code == 409
    assert cliente.put(f"/api/empresas/{emp}/icms/config", json={"contribuinte": True}).json()["liberado"] is True


def test_fora_do_df_nao_calcula(cliente):
    emp, _ = _preparar(cliente, uf="GO")
    r = cliente.put(f"/api/empresas/{emp}/icms/config", json={"contribuinte": True})
    assert r.json()["liberado"] is False and "Distrito Federal" in r.json()["motivo"]


def test_manifesto_em_lote_chegada_e_replica_por_ncm(cliente):
    emp, ids = _preparar(cliente)
    cliente.put(f"/api/empresas/{emp}/icms/config", json={"contribuinte": True})
    lista = cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12").json()
    assert lista["resumo"]["sem_manifesto"] == 2

    # chegada antes da emissão é recusada
    r = cliente.put(f"/api/empresas/{emp}/icms/manifesto", json={"notas": ids, "destinacao": "uso_consumo", "data_chegada": "2026-12-01"})
    assert r.status_code == 422
    # chegada em janeiro: o fato gerador vai para janeiro
    r = cliente.put(f"/api/empresas/{emp}/icms/manifesto", json={"notas": ids, "destinacao": "uso_consumo", "data_chegada": "2027-01-05"})
    assert r.status_code == 200 and r.json()["notas"] == 2
    assert cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12").json()["notas"] == []
    jan = cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2027-01").json()
    assert len(jan["notas"]) == 2 and jan["resumo"]["sem_manifesto"] == 0
    # antes da análise o imposto é só previsto, e nenhuma guia é preparada
    assert jan["resumo"]["previsto"] > 0 and jan["resumo"]["a_recolher"] == 0 and jan["guias"] == []
    assert {n["situacao"] for n in jan["notas"]} == {"aguardando_analise"}

    d = cliente.get(f"/api/icms/notas/{ids[0]}").json()
    itens = d["itens_detalhe"]
    assert [i["st_na_nota"]["tipo"] for i in itens] == ["nenhuma", "nenhuma", "destacada"]
    assert all(i["destinacao"] == "uso_consumo" for i in itens)

    # tributação "nada a recolher" replicada aos itens com o mesmo NCM; depois um deles muda sozinho
    r = cliente.put(f"/api/icms/notas/{ids[0]}/itens/1", json={"tratamento": "nenhum", "mesmo_ncm": True})
    assert r.json()["itens"] == [1, 2]
    r = cliente.put(f"/api/icms/notas/{ids[0]}/itens/2", json={"tratamento": "difal"})
    assert r.json()["itens"] == [2]
    itens = cliente.get(f"/api/icms/notas/{ids[0]}").json()["itens_detalhe"]
    assert itens[0]["difal"]["resposta"] == "nao" and itens[1]["difal"]["resposta"] == "sim"
    assert itens[2]["ajuste"] is None  # NCM diferente: não foi replicado
    assert cliente.delete(f"/api/icms/notas/{ids[0]}/itens/2").status_code == 200
    assert cliente.get(f"/api/icms/notas/{ids[0]}").json()["itens_detalhe"][1]["ajuste"] is None

    # análise: cada item precisa de uma escolha; a sugestão do sistema é uma das opções
    assert cliente.post(f"/api/icms/notas/{ids[0]}/analise", json={}).status_code == 422
    for i in cliente.get(f"/api/icms/notas/{ids[0]}").json()["itens_detalhe"]:
        op = i["sugerida"]["opcao"] or "nenhum"
        assert cliente.put(f"/api/icms/notas/{ids[0]}/itens/{i['n_item']}/opcao", json={"opcao": op}).status_code == 200
    assert cliente.put(f"/api/icms/notas/{ids[0]}/itens/1/opcao", json={"opcao": "st:inexistente:a"}).status_code == 422
    r = cliente.post(f"/api/icms/notas/{ids[0]}/analise", json={"observacao": "Conferido"})
    assert r.status_code == 201 and r.json()["total"] > 0
    # analisada: travada para ajuste, opção e manifesto
    assert cliente.put(f"/api/icms/notas/{ids[0]}/itens/1", json={"tratamento": "nenhum"}).status_code == 409
    assert cliente.put(f"/api/icms/notas/{ids[0]}/itens/1/opcao", json={"opcao": "nenhum"}).status_code == 409
    assert cliente.put(f"/api/empresas/{emp}/icms/manifesto", json={"notas": [ids[0]], "destinacao": "revenda"}).status_code == 409
    d = cliente.get(f"/api/icms/notas/{ids[0]}").json()
    assert d["analise"]["observacao"] == "Conferido" and d["situacao"] == "aguardando_guia"

    # guia só das notas analisadas, com o valor guardado; emitida, tira os itens das próximas e a nota fica analisada
    jan = cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2027-01").json()
    assert jan["resumo"]["a_recolher"] == r.json()["total"]
    g = next(g for g in jan["guias"] if g["tipo"] == "difal")
    assert all(x.startswith(f"{ids[0]}-") for x in g["itens"])
    r = cliente.post(f"/api/empresas/{emp}/icms/guias", json={"tipo": "difal", "mes": g["mes"], "valor": g["valor"], "itens": g["itens"]})
    assert r.status_code == 201
    jan = cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2027-01").json()
    assert not any(x["tipo"] == "difal" for x in jan["guias"])
    assert next(n for n in jan["notas"] if n["id"] == ids[0])["situacao"] == "analisada"
    assert [n["id"] for n in cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2027-01&situacao=analisada").json()["notas"]] == [ids[0]]
    # com guia emitida a análise não pode ser cancelada; sem o registro da guia, pode
    assert cliente.delete(f"/api/icms/notas/{ids[0]}/analise").status_code == 409
    cliente.delete(f"/api/icms/guias/{r.json()['id']}")
    assert cliente.delete(f"/api/icms/notas/{ids[0]}/analise").status_code == 200

    # tirar o manifesto volta a nota para o mês da emissão
    cliente.put(f"/api/empresas/{emp}/icms/manifesto", json={"notas": [ids[1]], "destinacao": None})
    assert [n["id"] for n in cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12").json()["notas"]] == [ids[1]]


def test_outro_escritorio_nao_ve_as_notas(cliente, app_teste):
    emp, ids = _preparar(cliente)
    cliente.put(f"/api/empresas/{emp}/icms/config", json={"contribuinte": True})
    from fastapi.testclient import TestClient
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as outro:
        assert outro.post("/api/auth/cadastrar", json={"nome": "Outro", "email": "outro@contask.local",
                                                        "senha": "Senha-Forte-123"}).status_code == 201
        assert outro.get(f"/api/empresas/{emp}/icms/config").status_code == 404
        assert outro.get(f"/api/icms/notas/{ids[0]}").status_code == 404
        assert outro.put(f"/api/icms/notas/{ids[0]}/itens/1", json={"tratamento": "nenhum"}).status_code == 404


def test_destinacao_em_lote_na_lista_de_notas_vale_para_qualquer_empresa(cliente):
    """Tela NF-e de entrada: marcar notas e indicar a destinação, mesmo sem calcular o ICMS (separa a exportação)."""
    emp, ids = _preparar(cliente, uf="GO")  # fora do DF e sem confirmar contribuinte: não calcula
    with nova_sessao() as db:
        db.get(NfeEntrada, ids[1]).origem = "importada"
        db.commit()
    lista = cliente.get(f"/api/empresas/{emp}/entradas").json()
    assert lista["totais"]["sem_destinacao"] == 2 and all(i["manifesto"] is None for i in lista["itens"])
    assert {i["id"]: i["origem"] for i in lista["itens"]} == {ids[0]: None, ids[1]: "importada"}
    r = cliente.put(f"/api/empresas/{emp}/icms/manifesto", json={"notas": [ids[0]], "destinacao": "revenda"})
    assert r.status_code == 200
    lista = cliente.get(f"/api/empresas/{emp}/entradas").json()
    marcada = next(i for i in lista["itens"] if i["id"] == ids[0])
    assert marcada["manifesto"]["destinacao"] == "revenda" and marcada["manifesto"]["rotulo"]
    assert lista["totais"]["sem_destinacao"] == 1
    assert [i["id"] for i in cliente.get(f"/api/empresas/{emp}/entradas?destinacao=sem").json()["itens"]] == [ids[1]]
    assert [i["id"] for i in cliente.get(f"/api/empresas/{emp}/entradas?destinacao=revenda").json()["itens"]] == [ids[0]]
    assert cliente.get(f"/api/empresas/{emp}/entradas?destinacao=xyz").status_code == 422


def test_manifesto_por_item_opcoes_e_compra_interna(cliente):
    emp, ids = _preparar(cliente)
    cliente.put(f"/api/empresas/{emp}/icms/config", json={"contribuinte": True})
    m = cliente.get(f"/api/icms/notas/{ids[0]}/manifesto").json()
    assert [i["n_item"] for i in m["itens"]] == [1, 2, 3] and m["manifesto"] is None and not m["interna"]
    assert all(i["sugestao"] and i["motivo_sugestao"] for i in m["itens"])
    # falta item: recusado
    assert cliente.put(f"/api/icms/notas/{ids[0]}/manifesto", json={"itens": [{"n_item": 1, "destinacao": "revenda"}]}).status_code == 422
    r = cliente.put(f"/api/icms/notas/{ids[0]}/manifesto", json={"data_chegada": "2026-12-12", "itens": [
        {"n_item": 1, "destinacao": "revenda"}, {"n_item": 2, "destinacao": "revenda"}, {"n_item": 3, "destinacao": "uso_consumo"}]})
    assert r.json() == {"destinacao": "revenda", "data_chegada": "2026-12-12"}
    m = cliente.get(f"/api/icms/notas/{ids[0]}/manifesto").json()
    assert [i["destinacao"] for i in m["itens"]] == ["revenda", "revenda", "uso_consumo"]

    d = cliente.get(f"/api/icms/notas/{ids[0]}").json()
    peca = d["itens_detalhe"][2]
    assert peca["destinacao"] == "uso_consumo" and peca["destinacao_origem"] == "item"
    ind = {o["tipo"] for o in peca["opcoes"] if o["indicada"]}
    assert ind == {"difal", "nenhum"}  # uso e consumo: DIFAL, nunca ST
    revenda = {o["tipo"] for o in d["itens_detalhe"][0]["opcoes"] if o["indicada"]}
    assert "difal" not in revenda and "nenhum" in revenda
    # opção de ST traz a MVA ajustada e a original da mesma linha da tabela
    st = [o for o in peca["opcoes"] if o["tipo"] == "st"]
    assert st and {o["mva_tipo"] for o in st} <= {"Ajustada", "Original", "Tabela"}

    # a mesma opção para os itens com o mesmo NCM; mudar a destinação do item apaga a escolha
    r = cliente.put(f"/api/icms/notas/{ids[0]}/itens/1/opcao", json={"opcao": "nenhum", "mesmo_ncm": True})
    assert r.json()["itens"] == [1, 2]
    cliente.put(f"/api/icms/notas/{ids[0]}/manifesto", json={"itens": [
        {"n_item": 1, "destinacao": "uso_consumo"}, {"n_item": 2, "destinacao": "revenda"}, {"n_item": 3, "destinacao": "revenda"}]})
    itens = cliente.get(f"/api/icms/notas/{ids[0]}").json()["itens_detalhe"]
    assert itens[0]["escolha"] is None and itens[1]["escolha"] == "nenhum"

    # sem incidência na nota inteira: analisa com zero
    r = cliente.post(f"/api/icms/notas/{ids[0]}/analise", json={"sem_incidencia": True})
    assert r.status_code == 201 and r.json()["total"] == 0

    # compra dentro do DF fica fora do cálculo (não há ST, antecipação nem DIFAL na entrada)
    with nova_sessao() as db:
        db.get(NfeEntrada, ids[1]).emitente_uf = "DF"
        db.commit()
    lista = cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12").json()
    assert [n["id"] for n in lista["notas"]] == [ids[0]] and lista["resumo"]["internas"] == 1
    assert lista["notas"][0]["situacao"] == "analisada"
    assert cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12&q=parafuso").json()["notas"][0]["id"] == ids[0]
    assert cliente.get(f"/api/empresas/{emp}/icms/notas?mes=2026-12&q=inexistente").json()["notas"] == []


def test_compra_dentro_do_df_nao_tem_st():
    r = analisar(n=nota(emitente_uf="DF"))
    assert r.st.resposta == "nao" and "dentro do DF" in r.st.motivo


def test_icms_e_fechamento_pelo_mcp(cliente, llm):  # noqa: F811
    from tests.test_assistente import _chamar, _ligar, _rpc
    emp, ids = _preparar(cliente)
    cliente.put(f"/api/empresas/{emp}/icms/config", json={"contribuinte": True})
    _ligar(cliente)
    token = cliente.post("/api/perfil/mcp/tokens", json={"nome": "Agente"}).json()["token"]
    nomes = {t["name"] for t in _rpc(cliente, token, "tools/list").json()["result"]["tools"]}
    assert {"destinacao_nfe", "icms_do_mes", "ver_analise_icms", "escolher_tributacao_icms", "concluir_analise_icms",
            "concluir_fechamento", "captura_nfe", "controlar_busca", "painel_da_empresa"} <= nomes
    # Manifesto interno pela ferramenta
    r, raw = _chamar(cliente, token, "destinacao_nfe", {"empresa": EMPRESA, "notas": [ids[0]], "destinacao": "revenda",
                                                        "data_chegada": "2026-12-12"})
    assert not raw["isError"], r
    lista, _ = _chamar(cliente, token, "icms_do_mes", {"empresa": EMPRESA, "mes": "2026-12"})
    assert {n["id"]: n["situacao"] for n in lista["notas"]}[ids[0]] == "aguardando_analise"
    d, _ = _chamar(cliente, token, "ver_analise_icms", {"nfe_id": ids[0]})
    assert len(d["itens_detalhe"]) == 3
    r, _ = _chamar(cliente, token, "escolher_tributacao_icms", {"nfe_id": ids[0], "n_item": 1, "opcao": "nenhum", "mesmo_ncm": True})
    assert r["itens"] == [1, 2]
    _chamar(cliente, token, "escolher_tributacao_icms", {"nfe_id": ids[0], "n_item": 3, "opcao": "nenhum"})
    # Concluir só com o sim do usuário
    erro, raw = _chamar(cliente, token, "concluir_analise_icms", {"nfe_id": ids[0], "confirmado": False})
    assert raw["isError"] and "confirmado" in erro["erro"]
    r, raw = _chamar(cliente, token, "concluir_analise_icms", {"nfe_id": ids[0], "confirmado": True})
    assert not raw["isError"], r
    lista, _ = _chamar(cliente, token, "icms_do_mes", {"empresa": EMPRESA, "mes": "2026-12", "situacao": "analisada"})
    assert [n["id"] for n in lista["notas"]] == [ids[0]]
    r, raw = _chamar(cliente, token, "reabrir_analise_icms", {"nfe_id": ids[0]})
    assert not raw["isError"], r
    # Captura: consulta sem o escopo; mudar exige o escopo configurar
    cap, raw = _chamar(cliente, token, "captura_nfe", {"empresa": EMPRESA})
    assert not raw["isError"] and cap["ligada"] is False
    erro, raw = _chamar(cliente, token, "captura_nfe", {"empresa": EMPRESA, "ligar": True})
    assert raw["isError"] and "escopo" in erro["erro"]
    # Fechamento de novembro: concluir com o sim e reabrir
    erro, raw = _chamar(cliente, token, "concluir_fechamento", {"mes": "2026-11", "empresas": [EMPRESA], "confirmado": False})
    assert raw["isError"]
    r, raw = _chamar(cliente, token, "concluir_fechamento", {"mes": "2026-11", "empresas": [EMPRESA], "confirmado": True})
    assert not raw["isError"] and r["concluidas"] == 1, r
    r, _ = _chamar(cliente, token, "reabrir_fechamento", {"mes": "2026-11", "empresas": [EMPRESA]})
    assert r["reabertas"] == 1
    # Dashboard, histórico de exportações e uma busca que não existe
    painel, raw = _chamar(cliente, token, "painel_da_empresa", {"empresa": EMPRESA})
    assert not raw["isError"], painel
    hist, raw = _chamar(cliente, token, "exportacoes_feitas", {})
    assert not raw["isError"] and hist["exportacoes"] == []
    erro, raw = _chamar(cliente, token, "controlar_busca", {"busca_id": 999999, "acao": "pausar"})
    assert raw["isError"]
    erro, raw = _chamar(cliente, token, "destinacao_nfe", {"empresa": EMPRESA, "notas": [ids[0]], "destinacao": "xyz"})
    assert raw["isError"]
