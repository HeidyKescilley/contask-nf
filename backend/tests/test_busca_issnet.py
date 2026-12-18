"""Busca das NFS-e direto no ISSNet do DF, contra um ISSNet simulado que imita o da produção (12/12/2026):
período devolve uma nota só, faixa devolve tudo, sem autorização dá L090 e inscrição errada dá E043."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from lxml import etree
from sqlalchemy import select

from app.core.db import nova_sessao
from app.emissor.dps import validar_xsd_issnet
from app.emissor.issnet.soap import NS_NFSE, ClienteIssnet
from app.jobs import issnet
from app.jobs.fila import enfileirar
from app.models import Empresa, EventoNota, IssnetSync, NfeEntrada, Nota, SyncEstado
from tests.adn_simulado import ADNSimulado, evento_xml, nfse_xml
from tests.test_busca import C1, C2, C3, _rodar, base  # noqa: F401
from tests.test_emissor_issnet import _dados_do_pedido, _soap

IM = {C1: "0712345600100", C2: "0798765400155"}
FORA = "33000167000101"
N = f"{{{NS_NFSE}}}"


def _chave(prest: str, numero: int) -> str:
    return f"53001081{prest}{numero:028d}"


@dataclass
class IssnetSimulado:
    notas: list[dict] = field(default_factory=list)
    negadas: set[str] = field(default_factory=set)   # sem autorização (L090)
    chamadas: list[str] = field(default_factory=list)
    corrigido: bool = False                          # consulta por período devolvendo tudo

    def nota(self, prest, toma, numero, dia, *, cancelada=False, im=None, valor="100.00"):
        self.notas.append({"prest": prest, "toma": toma, "numero": numero, "dia": dia, "cancelada": cancelada,
                           "im": im, "valor": valor, "chave": _chave(prest, numero)})
        return self.notas[-1]

    def _comp(self, n) -> str:
        xml = nfse_xml(n["chave"], prest=n["prest"], toma=n["toma"], numero=n["numero"], valor=n["valor"],
                       dh=f"{n['dia']}T10:00:00-03:00").decode().split("?>", 1)[1]
        if n["im"]:
            xml = xml.replace(f"<prest><CNPJ>{n['prest']}</CNPJ>", f"<prest><CNPJ>{n['prest']}</CNPJ><IM>{n['im']}</IM>")
        ev = evento_xml(n["chave"], "101101").decode().split("?>", 1)[1] if n["cancelada"] else ""
        return f"<CompNfse>{xml}{f'<ListaEvento>{ev}</ListaEvento>' if ev else ''}</CompNfse>"

    def responder(self, req: httpx.Request) -> httpx.Response:
        metodo, dados = _dados_do_pedido(req)
        validar_xsd_issnet(etree.fromstring(etree.tostring(dados)))  # o pedido segue o esquema oficial
        self.chamadas.append(metodo)
        t = lambda c, el=dados: el.findtext(".//" + "/".join(N + p for p in c.split("/")))  # noqa: E731

        def erro(cod):
            return f"<ListaMensagemRetorno><MensagemRetorno><Codigo>{cod}</Codigo><Mensagem>erro</Mensagem></MensagemRetorno></ListaMensagemRetorno>"
        doc = t("Consulente/CNPJ") or t("Prestador/CNPJ")
        pagina = int(t("Pagina"))
        if doc in self.negadas:
            corpo = erro("L090")
        elif metodo != "ConsultarNfseServicoTomado" and t("Prestador/IM") != IM.get(doc):
            corpo = erro("E043")
        else:
            tomado = metodo == "ConsultarNfseServicoTomado"
            lista = [n for n in self.notas if n["toma" if tomado else "prest"] == doc]
            if tomado and t("Prestador/CNPJ"):
                lista = [n for n in lista if n["prest"] == t("Prestador/CNPJ")]
            if metodo == "ConsultarNfsePorFaixa":
                de, ate = int(t("Faixa/NumeroNfseInicial")), int(t("Faixa/NumeroNfseFinal"))
                lista = sorted((n for n in lista if de <= n["numero"] <= ate), key=lambda n: n["numero"])
                lista = lista[(pagina - 1) * 50: pagina * 50]
            elif t("NumeroNfse"):
                lista = [n for n in lista if n["numero"] == int(t("NumeroNfse"))]
            else:
                ini, fim = t("DataInicial"), t("DataFinal")
                assert date.fromisoformat(fim) - date.fromisoformat(ini) <= timedelta(days=31), "E135"
                lista = [n for n in lista if ini <= n["dia"] <= fim]
                if not self.corrigido:
                    lista = lista[-1:] if pagina == 1 else []
            corpo = f"<ListaNfse>{''.join(map(self._comp, lista))}<Pagina>{pagina}</Pagina></ListaNfse>" if lista \
                else erro("E319" if pagina > 1 else "E212")
        return httpx.Response(200, content=_soap(metodo, f"<{metodo}Resposta>{corpo}</{metodo}Resposta>"))

    def fabrica(self, pfx, senha):
        return ClienteIssnet(ambiente=1, transport=httpx.MockTransport(self.responder))


@pytest.fixture()
def pronto(base, cliente, monkeypatch):  # noqa: F811
    """C1 e C2 (DF) com o acesso confirmado pelo ADN; hoje = 12/12/2026."""
    monkeypatch.setattr(issnet, "hoje", lambda: date(2026, 12, 12))
    # O relógio acompanha o "hoje" do teste: com o real, a folga dos tomados passava dele depois de alguns dias
    folga = datetime.now(timezone.utc) - datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(issnet, "agora", lambda: datetime.now(timezone.utc) - folga)
    adn = ADNSimulado()
    for c in (C1, C2):
        assert _rodar(adn, base[c]) == "concluido"
    with nova_sessao() as db:
        for c in (C1, C2):
            db.get(Empresa, base[c]).uf = "DF"
        db.commit()
    return base


def _buscar(sim, empresa_id):
    with nova_sessao() as db:
        s = issnet.buscar(db, db.get(Empresa, empresa_id), sim.fabrica, pausa=0, dormir=lambda t: None)
        db.refresh(s)
        db.expunge(s)
        return s


def _informar(cliente, empresa_id, cnpj):
    r = cliente.put(f"/api/empresas/{empresa_id}/issnet", json={"inscricao": IM[cnpj]})
    assert r.status_code == 200, r.text


def _notas(empresa_id, papel="prestada"):
    with nova_sessao() as db:
        return {n.numero: n for n in db.scalars(select(Nota).where(Nota.empresa_id == empresa_id, Nota.papel == papel))}


def test_prestados_vem_todos_pela_faixa_desde_outubro(pronto, cliente):
    sim = IssnetSimulado()
    for i in range(1, 61):
        sim.nota(C1, FORA, i, "2026-09-10")      # antes do período
    for i in range(61, 181):
        sim.nota(C1, FORA, i, f"2026-{10 + (i - 61) // 60}-{(i % 28) + 1:02d}", cancelada=i == 70)
    _informar(cliente, pronto[C1], C1)
    s = _buscar(sim, pronto[C1])
    assert (s.situacao, s.ultimo_numero, s.falta_inscricao) == ("em_dia", 180, False)
    notas = _notas(pronto[C1])
    assert {str(i) for i in range(61, 181)} == set(notas)  # as de antes de 10/2026 ficam de fora
    assert {n.origem for n in notas.values()} == {"issnet"}
    assert notas["70"].status == "cancelada" and notas["71"].status == "autorizada"
    # rodada seguinte: só o que veio depois, com poucas consultas
    sim.nota(C1, FORA, 181, "2026-12-12")
    sim.chamadas.clear()
    s = _buscar(sim, pronto[C1])
    assert "181" in _notas(pronto[C1]) and s.ultimo_numero == 181
    assert sim.chamadas.count("ConsultarNfsePorFaixa") <= 3


def test_cancelamento_posterior_chega_na_releitura_diaria(pronto, cliente):
    sim = IssnetSimulado()
    n = sim.nota(C1, FORA, 5, "2026-11-05")
    _informar(cliente, pronto[C1], C1)
    _buscar(sim, pronto[C1])
    n["cancelada"] = True
    with nova_sessao() as db:
        db.get(IssnetSync, pronto[C1]).conferida_em = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    _buscar(sim, pronto[C1])
    assert _notas(pronto[C1])["5"].status == "cancelada"


def test_periodo_sem_nota_no_issnet_termina_em_dia(pronto, cliente):
    _informar(cliente, pronto[C1], C1)
    s = _buscar(IssnetSimulado(), pronto[C1])
    assert (s.situacao, s.ultimo_numero, s.falta_inscricao, s.notas_novas) == ("em_dia", None, False, 0)


@pytest.mark.parametrize("corrigido", [False, True])
def test_tomados_dividem_o_periodo_e_olham_as_vizinhas(pronto, corrigido):
    """Uma nota por consulta: dias diferentes, duas seguidas no mesmo dia e outro prestador no mesmo dia."""
    outro = "00000000000191"
    sim = IssnetSimulado(corrigido=corrigido)
    sim.nota(FORA, C2, 10, "2026-10-01")
    sim.nota(FORA, C2, 20, "2026-11-05")
    sim.nota(FORA, C2, 21, "2026-11-05")          # seguida, mesmo dia
    sim.nota(FORA, C2, 22, "2026-11-30")
    sim.nota(outro, C2, 7, "2026-11-05", cancelada=True)  # o prestador aparece noutro dia
    sim.nota(FORA, C2, 30, "2026-11-05")          # encobre a 20, a 21 e a do outro prestador
    sim.nota(outro, C2, 9, "2026-12-01")
    s = _buscar(sim, pronto[C2])
    notas = _notas(pronto[C2], "tomada")
    assert {"7", "9", "10", "22", "30"} <= set(notas)
    assert notas["7"].status == "cancelada"
    assert s.notas_novas == len(notas)
    assert s.situacao == "em_dia" and s.falta_inscricao  # prestados esperam a inscrição


def test_vizinha_seguida_do_mesmo_prestador(pronto):
    sim = IssnetSimulado()
    for i in (40, 41, 42):
        sim.nota(FORA, C2, i, "2026-11-05")
    _buscar(sim, pronto[C2])
    assert set(_notas(pronto[C2], "tomada")) == {"40", "41", "42"}


def test_nota_do_adn_nao_e_trocada_e_o_adn_assume_a_do_issnet(pronto, cliente):
    sim = IssnetSimulado()
    sim.nota(C1, FORA, 1, "2026-11-05")
    _informar(cliente, pronto[C1], C1)
    _buscar(sim, pronto[C1])
    assert _notas(pronto[C1])["1"].origem == "issnet"
    adn = ADNSimulado()
    adn.adicionar_nota(C1, _chave(C1, 1), numero=1)
    cliente.post(f"/api/empresas/{pronto[C1]}/buscas", json={"tipo": "incremental"})
    _rodar(adn, pronto[C1])
    notas = _notas(pronto[C1])
    assert len(notas) == 1 and notas["1"].origem is None
    _buscar(sim, pronto[C1])
    assert _notas(pronto[C1])["1"].origem is None


def test_nota_entre_duas_empresas_do_escritorio_entra_nas_duas(pronto, cliente):
    sim = IssnetSimulado()
    sim.nota(C1, C2, 1, "2026-11-05", cancelada=True)
    _informar(cliente, pronto[C1], C1)
    _buscar(sim, pronto[C1])
    assert _notas(pronto[C2], "tomada")["1"].status == "cancelada"
    with nova_sessao() as db:  # o evento é gravado uma vez por empresa, mesmo relendo
        _buscar(sim, pronto[C2])
        assert len(db.scalars(select(EventoNota)).all()) == 2


def test_inscricao_descoberta_no_xml_da_propria_empresa(pronto):
    """A empresa tomou serviço... e é prestadora numa nota já guardada, com a inscrição no XML."""
    sim = IssnetSimulado()
    sim.nota(C1, C2, 1, "2026-10-05", im=IM[C1])
    sim.nota(C1, FORA, 2, "2026-10-06", im=IM[C1])
    _buscar(sim, pronto[C2])            # traz a nota 1 para a C2 (tomada) e para a C1 (prestada)
    s = _buscar(sim, pronto[C1])
    assert s.inscricao == IM[C1] and not s.falta_inscricao
    assert set(_notas(pronto[C1])) == {"1", "2"}


def test_inscricao_errada_pede_de_novo_sem_perder_os_tomados(pronto, cliente):
    sim = IssnetSimulado()
    sim.nota(FORA, C1, 3, "2026-11-05")
    r = cliente.put(f"/api/empresas/{pronto[C1]}/issnet", json={"inscricao": "07.999.999/001-00"})
    assert r.status_code == 200 and r.json()["inscricao"] == "0799999900100"
    s = _buscar(sim, pronto[C1])
    assert s.falta_inscricao and "3" in _notas(pronto[C1], "tomada")
    painel = cliente.get("/api/issnet").json()
    assert [i["empresa_id"] for i in painel["sem_inscricao"]] == [pronto[C1]] and painel["notas_novas"] == 1


def test_sem_autorizacao_no_issnet_nao_insiste(pronto):
    sim = IssnetSimulado(negadas={C1})
    s = _buscar(sim, pronto[C1])
    assert s.situacao == "sem_autorizacao" and "autorização" in s.ultimo_erro
    assert len(sim.chamadas) == 1 and not s.pendente


def test_sem_acesso_confirmado_no_adn_nem_consulta(base, cliente):  # noqa: F811
    """Regra de acesso: sem procuração confirmada, nenhuma chamada ao ISSNet."""
    sim = IssnetSimulado()
    with nova_sessao() as db:
        assert issnet.acesso(db, db.get(Empresa, base[C1])) is None  # ainda não buscou no ADN
    adn = ADNSimulado(sem_procuracao={C1})
    _rodar(adn, base[C1])
    s = _buscar(sim, base[C1])
    assert s.situacao == "sem_autorizacao" and sim.chamadas == []


def test_outra_empresa_do_escritorio_sem_acesso_nao_recebe(pronto, cliente):
    with nova_sessao() as db:
        db.get(SyncEstado, pronto[C2]).situacao = "sem_procuracao"
        db.commit()
    sim = IssnetSimulado()
    sim.nota(C1, C2, 1, "2026-11-05")
    _informar(cliente, pronto[C1], C1)
    _buscar(sim, pronto[C1])
    assert "1" in _notas(pronto[C1]) and _notas(pronto[C2], "tomada") == {}


def test_inscricao_validada_e_so_da_propria_conta(pronto, cliente):
    url = f"/api/empresas/{pronto[C1]}/issnet"
    for ruim in ("123", "", "1234567890123"):
        assert cliente.put(url, json={"inscricao": ruim}).status_code == 422
    assert cliente.get("/api/empresas/99999/issnet").status_code == 404
    with nova_sessao() as db:
        db.get(Empresa, pronto[C2]).uf = "GO"
        db.commit()
    assert cliente.put(f"/api/empresas/{pronto[C2]}/issnet", json={"inscricao": IM[C2]}).status_code == 409


def test_agendador_atende_na_propria_agenda(pronto, monkeypatch):
    atendidas = []
    monkeypatch.setattr(issnet, "buscar", lambda db, e, *a, **k: atendidas.append(e.id))
    ag = issnet.Agendador(nova_sessao, lambda p, s: None, pausa=0)
    ag.iniciar()
    # A C3 tem certificado próprio: não espera o ADN. A contabilidade também.
    assert ag.despachar() == 3
    ag.parar()
    assert {pronto[C1], pronto[C2], pronto[C3]} - set(atendidas) <= {pronto[C3]}


def test_consulta_que_o_issnet_nao_aguenta_e_dividida(pronto, cliente):
    """E232 numa faixa grande: a faixa é dividida até passar."""
    sim = IssnetSimulado()
    for i in range(1, 11):
        sim.nota(C1, FORA, i, "2026-11-05")
    original = sim.responder

    def limitado(req):
        _, dados = _dados_do_pedido(req)
        de, ate = dados.findtext(f".//{N}NumeroNfseInicial"), dados.findtext(f".//{N}NumeroNfseFinal")
        if de and int(ate) - int(de) > 3:
            corpo = ("<ConsultarNfseFaixaResposta><ListaMensagemRetorno><MensagemRetorno><Codigo>E232</Codigo>"
                     "<Mensagem>erro</Mensagem></MensagemRetorno></ListaMensagemRetorno></ConsultarNfseFaixaResposta>")
            return httpx.Response(200, content=_soap("ConsultarNfsePorFaixa", corpo))
        return original(req)
    sim.responder = limitado
    _informar(cliente, pronto[C1], C1)
    assert _buscar(sim, pronto[C1]).situacao == "em_dia"
    assert len(_notas(pronto[C1])) == 10


def test_falha_fixa_nos_tomados_nao_impede_os_prestados(pronto, cliente):
    sim = IssnetSimulado()
    sim.nota(C1, FORA, 1, "2026-11-05")
    original = sim.responder

    def falho(req):
        metodo, _ = _dados_do_pedido(req)
        if metodo == "ConsultarNfseServicoTomado":
            return httpx.Response(200, content=_soap(metodo, "<r><ListaMensagemRetorno><MensagemRetorno><Codigo>E232</Codigo>"
                                                     "<Mensagem>erro</Mensagem></MensagemRetorno></ListaMensagemRetorno></r>"))
        return original(req)
    sim.responder = falho
    _informar(cliente, pronto[C1], C1)
    s = _buscar(sim, pronto[C1])
    assert s.situacao == "erro" and "recebidas" in s.ultimo_erro and s.ultima_busca_em is None
    assert "1" in _notas(pronto[C1])


def test_issnet_e_adn_nao_se_travam(pronto):
    """Erro de um não mexe no outro: cada busca tem a própria fila, agenda e situação."""
    with nova_sessao() as db:
        sy = db.get(SyncEstado, pronto[C1])
        sy.situacao = "erro_certificado"  # ex.: falha de TLS no ADN
        enfileirar(db, pronto[C1], "incremental")
        assert db.get(IssnetSync, pronto[C1]) is None  # a fila do ADN não mexe na do ISSNet
        db.commit()
    sim = IssnetSimulado()
    sim.nota(FORA, C1, 3, "2026-11-05")
    assert _buscar(sim, pronto[C1]).situacao == "em_dia" and "3" in _notas(pronto[C1], "tomada")
    sim.responder = lambda req: (_ for _ in ()).throw(httpx.ConnectTimeout("fora"))
    s = _buscar(sim, pronto[C1])
    assert s.situacao == "erro" and s.tentativas == 1
    adn = ADNSimulado()
    adn.adicionar_nota(C1, _chave(C1, 900), numero=900)
    assert _rodar(adn, pronto[C1]) == "concluido"
    assert "900" in _notas(pronto[C1])


def test_erro_tenta_de_novo_sozinho_cada_vez_mais_espacado(pronto):
    sim = IssnetSimulado()
    sim.responder = lambda req: httpx.Response(503, content=b"fora")
    esperas = []
    for _ in range(6):
        s = _buscar(sim, pronto[C1])
        esperas.append(round((issnet._utc(s.proxima_em) - issnet.agora()).total_seconds() / 60))
    assert esperas == [30, 60, 120, 240, 360, 360]
    sim.responder = IssnetSimulado().responder
    s = _buscar(sim, pronto[C1])
    assert s.situacao == "em_dia" and s.tentativas == 0


def test_fila_descansa_com_o_issnet_fora_do_ar(pronto):
    ag = issnet.Agendador(nova_sessao, lambda p, s: None, pausa=0)
    for _ in range(issnet.FALHAS_SEGUIDAS):
        ag._anotar(True)
    assert ag.despachar() == 0
    ag._descanso_ate = issnet.agora() - timedelta(seconds=1)
    ag._fabrica = IssnetSimulado().fabrica
    assert ag.despachar() > 0
    ag.parar()


def test_numero_pulado_e_pedido_de_novo(pronto, cliente):
    """A faixa deixou uma nota de fora: a conferência da sequência pede o número sozinho."""
    sim = IssnetSimulado()
    for i in range(1, 9):
        sim.nota(C1, FORA, i, "2026-11-05")
    original, sumidas = sim.responder, {4, 6}

    def falho(req):
        metodo, dados = _dados_do_pedido(req)
        de, ate = dados.findtext(f".//{N}NumeroNfseInicial"), dados.findtext(f".//{N}NumeroNfseFinal")
        todas = sim.notas
        if de:
            sim.notas = [n for n in todas if n["numero"] != 6 and (de == ate or n["numero"] not in sumidas)]
        try:
            return original(req)
        finally:
            sim.notas = todas
    sim.responder = falho
    _informar(cliente, pronto[C1], C1)
    s = _buscar(sim, pronto[C1])
    assert set(_notas(pronto[C1])) == {"1", "2", "3", "4", "5", "7", "8"}
    assert s.numeros_faltando == "6"
    assert cliente.get(f"/api/empresas/{pronto[C1]}/issnet").json()["numeros_faltando"] == "6"
    sim.responder = original
    s = _buscar(sim, pronto[C1])  # rodada comum: relê os últimos 50 e completa
    assert s.numeros_faltando is None and "6" in _notas(pronto[C1])


def test_contraprova_com_a_ultima_nota_informada(pronto, cliente):
    """Salto maior que 50 na numeração: a última nota informada pelo ISSNet mostra que ainda há o que ler."""
    sim = IssnetSimulado()
    sim.nota(C1, FORA, 10, "2026-11-05")
    _informar(cliente, pronto[C1], C1)
    _buscar(sim, pronto[C1])
    sim.nota(C1, FORA, 90, "2026-12-11")
    with nova_sessao() as db:
        db.get(IssnetSync, pronto[C1]).conferida_em = None
        db.commit()
    s = _buscar(sim, pronto[C1])
    assert s.ultimo_numero == 90 and set(_notas(pronto[C1])) == {"10", "90"}


def test_numero_que_ja_veio_pelo_adn_nao_aparece_como_faltando(pronto, cliente):
    """O ISSNet não devolve a nota 2, mas o Portal Nacional já trouxe: não há o que avisar."""
    with nova_sessao() as db:
        enfileirar(db, pronto[C1], "incremental")
        db.commit()
    adn = ADNSimulado()
    adn.adicionar_nota(C1, _chave(C1, 2), numero=2)
    assert _rodar(adn, pronto[C1]) == "concluido"
    sim = IssnetSimulado()
    for i in (1, 3):
        sim.nota(C1, FORA, i, "2026-11-05")
    _informar(cliente, pronto[C1], C1)
    s = _buscar(sim, pronto[C1])
    assert {"1", "2", "3"} <= set(_notas(pronto[C1])) and s.numeros_faltando is None


def _guardar_nota(sim, dona, n):
    """Nota já guardada no sistema, como se tivesse vindo do ISSNet ou do Portal Nacional."""
    xml = sim._comp(n).encode()
    raiz = etree.fromstring(xml)
    nf = next(x for x in raiz.iter() if etree.QName(x).localname == "NFSe")
    xml = etree.tostring(nf)
    with nova_sessao() as db:
        issnet._gravar_nota(db, db.get(Empresa, dona), issnet.parse_nfse(xml), xml)
        db.commit()


def test_inscricao_da_nota_emitida_mais_recente_e_o_padrao(pronto, cliente):
    """Mesmo com outra inscrição salva, vale a da última nota emitida; a numeração recomeça do zero."""
    sim = IssnetSimulado()
    sim.nota(C1, FORA, 7, "2026-11-05", im=IM[C1])
    _guardar_nota(sim, pronto[C1], sim.notas[0])
    sim.nota(C1, FORA, 2, "2026-10-05", im=IM[C1])
    with nova_sessao() as db:
        s = issnet.marcar(db, pronto[C1])
        s.inscricao, s.ultimo_numero = "0799999900100", 900
        assert issnet.inscricoes_candidatas(db, db.get(Empresa, pronto[C1]), s) == [IM[C1], "0799999900100"]
        db.commit()
    s = _buscar(sim, pronto[C1])
    assert (s.inscricao, s.ultimo_numero, s.falta_inscricao) == (IM[C1], 7, False)
    assert set(_notas(pronto[C1])) == {"2", "7"}


def test_inscricao_vem_da_nfe_de_entrada(pronto):
    """No DF, a inscrição estadual do destinatário é o próprio CF/DF."""
    rel = "nfe-teste.xml"
    (issnet.config().dados_dir / rel).write_text(
        f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe><dest><CNPJ>{C1}</CNPJ>'
        f"<IE>{IM[C1]}</IE></dest></infNFe></NFe></nfeProc>", encoding="utf-8")
    with nova_sessao() as db:
        db.add(NfeEntrada(empresa_id=pronto[C1], chave="5" * 44, completa=True, destinatario_doc=C1, xml_path=rel))
        db.commit()
    sim = IssnetSimulado()
    sim.nota(C1, FORA, 1, "2026-11-05")
    s = _buscar(sim, pronto[C1])
    assert s.inscricao == IM[C1] and "1" in _notas(pronto[C1])


def test_pendencias_aparecem_na_central(pronto, cliente):
    _buscar(IssnetSimulado(negadas={C1}), pronto[C1])
    _buscar(IssnetSimulado(), pronto[C2])
    d = cliente.get("/api/issnet").json()
    assert [i["empresa_id"] for i in d["sem_autorizacao"]] == [pronto[C1]]
    assert [i["empresa_id"] for i in d["sem_inscricao"]] == [pronto[C2]]
    assert d["com_erro"] == [] and d["com_numeros_faltando"] == []
