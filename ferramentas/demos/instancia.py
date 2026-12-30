"""Contask NF com empresas fictícias, para gravar as demonstrações do site (ver LEIA-ME.md).

Banco novo a cada início, numa pasta temporária. ADN, Sefin, BrasilAPI e IA são simulados, e a rede fica
bloqueada (só 127.0.0.1): nada sai deste computador. Os CNPJs têm dígito verificador errado de propósito,
para não serem de ninguém.
"""
from __future__ import annotations

import base64, datetime as dt, gzip, json, os, pathlib, random, re, secrets, shutil, socket, sys, tempfile

from cryptography.fernet import Fernet

RAIZ = pathlib.Path(__file__).resolve().parents[2]
PASTA = pathlib.Path(os.environ.get("DEMOS_DIR") or pathlib.Path(tempfile.gettempdir()) / "contask-demos")
PORTA = int(os.environ.get("DEMOS_PORTA", "8799"))
shutil.rmtree(PASTA / "dados", ignore_errors=True)
PASTA.mkdir(parents=True, exist_ok=True)
os.environ.update({
    "HF_HUB_OFFLINE": "1",  # o modelo de transcrição já está no cache; a instância não usa a rede
    "CONTASK_DADOS_DIR": str(PASTA / "dados"), "CONTASK_CHAVE_MESTRA": Fernet.generate_key().decode(),
    "CONTASK_FILA_ATIVA": "false", "CONTASK_PORTA": str(PORTA), "CONTASK_EMISSOR_PRODUCAO": "true",
    "CONTASK_FRONTEND_DIST": str(RAIZ / "frontend" / "dist"), "CONTASK_HOSTS": "", "CONTASK_TESTE": "false",
    "CONTASK_APP_URL": "https://app.contasknf.com.br", "CONTASK_SMTP_HOST": "", "CONTASK_EMAIL_REMETENTE": "", "CONTASK_DANFSE_URL": "", "CONTASK_LIMITE_XMLS_MES": "0",
})
sys.path.insert(0, str(RAIZ / "backend"))

# --- rede bloqueada ---------------------------------------------------------------------------------------
_resolver = socket.getaddrinfo
def _so_local(host, *a, **k):
    if host not in ("127.0.0.1", "localhost", None, "::1", b"127.0.0.1"):
        raise OSError("rede bloqueada na instância de demonstração")
    return _resolver(host, *a, **k)
socket.getaddrinfo = _so_local

import httpx  # noqa: E402
from fastapi import Request  # noqa: E402
from fastapi.responses import RedirectResponse  # noqa: E402
from lxml import etree  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402

from app.core import autenticacao as auth, brasilapi, cripto, ibge, status_nfse  # noqa: E402
from app.core.db import nova_sessao  # noqa: E402
from app.emissor import motor, municipio  # noqa: E402
from app.emissor.sefin import ClienteSefin  # noqa: E402
from app.fiscal import documentos  # noqa: E402
from app.main import criar_app, migrar  # noqa: E402
from app.models import (  # noqa: E402
    AceiteTermo, BuscaJob, IssnetSync, Empresa, EmissorEmpresa, Escritorio, IaConfig, IaProvedor, NfeEntrada, NfeSync, Nota,
    NotaEmitida, ReformaSimulacao, ServicoEmissor, SyncEstado, TermoVersao, Tomador, Usuario,
)
from app.assistente import provedores  # noqa: E402
from tests.adn_simulado import ADNSimulado, evento_xml  # noqa: E402
from tests.certs import criar_pfx  # noqa: E402

# WhatsApp simulado: o número do Contask aparece conectado e nada sai deste computador
from app.core import whatsapp as _zap  # noqa: E402
ZAP_ENVIADOS: list[dict] = []
_zap.ligado = lambda: True
_zap.perfil = lambda: {"numero": "5561900000000", "nome": "Contask NF"}
_zap.enviar_texto = lambda para, texto, digitando_ms=0: ZAP_ENVIADOS.append({"para": para, "texto": texto}) or "demo"
_zap.enviar_documento = lambda para, conteudo, nome, legenda, mimetype="application/pdf": ZAP_ENVIADOS.append({"para": para, "arquivo": nome}) or "demo"
_zap.enviar_midia = lambda para, conteudo, nome, mimetype, legenda="": ZAP_ENVIADOS.append({"para": para, "arquivo": nome}) or "demo"
TELEFONE_DEMO = "5561988887777"  # o "celular" da pessoa nas gravações

# CNPJ fictício tem dígito errado: aqui a conferência aceita qualquer número com 14 posições
documentos.cnpj_valido.__code__ = (lambda valor: len(limpar_cnpj(valor)) == 14).__code__  # noqa: F821

NS = "http://www.sped.fazenda.gov.br/nfse"
HOJE = dt.date.today()
AGORA = dt.datetime.now(dt.timezone.utc)
MES = HOJE.replace(day=1)
def mes_atras(n: int) -> dt.date:
    a, m = divmod(MES.year * 12 + MES.month - 1 - n, 12)
    return dt.date(a, m + 1, 1)

def cnpj(n: int) -> str:
    return f"00000{n:03d}000100"

CONTAB = cnpj(100)
EMPRESAS = [  # nome, apelido, cidade, uf
    ("CLINICA BEM ESTAR LTDA", "Clínica Bem Estar"), ("ALFA ENGENHARIA E OBRAS LTDA", "Alfa Engenharia e Obras"),
    ("STUDIO CRIATIVO LTDA", "Studio Criativo"), ("TRANSPORTES ROTA SUL LTDA", "Transportes Rota Sul"),
    ("PADARIA PAO DOURADO LTDA", "Padaria Pão Dourado"), ("ESCOLA PRIMEIROS PASSOS LTDA", "Escola Primeiros Passos"),
    ("OFICINA DO MOTOR LTDA", "Oficina do Motor"), ("LABORATORIO ANALISE CERTA LTDA", "Laboratório Análise Certa"),
    ("ACADEMIA CORPO ATIVO LTDA", "Academia Corpo Ativo"), ("AGENCIA HORIZONTE DIGITAL LTDA", "Agência Horizonte Digital"),
    ("HOTEL VISTA DA SERRA LTDA", "Hotel Vista da Serra"), ("DISTRIBUIDORA BOA MESA LTDA", "Distribuidora Boa Mesa"),
]
TOMADORES = [("HORIZONTE COMERCIO DE MOVEIS LTDA", 201), ("CONDOMINIO JARDIM DAS ACACIAS", 202), ("MERCADO BOM PRECO LTDA", 203),
             ("CONSTRUTORA PEDRA FIRME LTDA", 204), ("INSTITUTO SABER E ARTE", 205), ("RESTAURANTE TEMPERO DA CASA LTDA", 206)]
FORNECEDORES = [("ATACADO CENTRAL DE ALIMENTOS LTDA", 301, "GO"), ("DISTRIBUIDORA MEDICA VIDA LTDA", 302, "SP"),
                ("PAPELARIA E SUPRIMENTOS NORTE LTDA", 303, "DF"), ("MOVEIS PLANEJADOS IPE LTDA", 304, "MG"),
                ("TECNOLOGIA E EQUIPAMENTOS SUL LTDA", 305, "PR"), ("HIGIENE E LIMPEZA TOTAL LTDA", 306, "GO")]
NOMES = {cnpj(100): "MODELO CONTABILIDADE LTDA", **{cnpj(101 + i): n for i, (n, _) in enumerate(EMPRESAS)},
         **{cnpj(n): nome for nome, n in TOMADORES}, **{cnpj(n): nome for nome, n, _ in FORNECEDORES}}
BRUTO = {"opcao_pelo_simples": True, "codigo_municipio_ibge": 5300108}

# --- BrasilAPI e IBGE -------------------------------------------------------------------------------------
def _consultar(doc, cliente=None):
    nome = NOMES.get(doc, "EMPRESA EXEMPLO LTDA")
    return {"cnpj": doc, "razao_social": nome, "nome_fantasia": None, "uf": "DF", "municipio": "Brasilia", "situacao_cadastral": "ATIVA",
            "bruto": {**BRUTO, "razao_social": nome, "cep": "70000000", "logradouro": "AVENIDA MODELO", "numero": "100", "bairro": "CENTRO",
                      "municipio": "BRASILIA", "uf": "DF", "email": "financeiro@exemplo.com.br", "descricao_situacao_cadastral": "ATIVA"}}
brasilapi.consultar = _consultar
brasilapi.consultar_cep = lambda cep, cliente=None: {"logradouro": "Avenida Modelo", "bairro": "Centro", "municipio": "Brasília", "uf": "DF"}
ibge._baixar_lista = lambda uf: None
ibge._baixar = lambda uf, cliente=None: {"DF": {"BRASILIA": "5300108"}}.get(uf)
municipio._consultar_cnpj = lambda e: None

# --- Sefin Nacional ---------------------------------------------------------------------------------------
def nfse(chave, numero, prest, nome_prest, toma, nome_toma, valor, data, iss="0.00", trib="", descricao="Serviços prestados"):
    t = f"<toma><CNPJ>{toma}</CNPJ><xNome>{nome_toma}</xNome></toma>" if toma else ""
    dh = f"{data:%Y-%m-%d}T10:00:00-03:00"
    return (f'<?xml version="1.0" encoding="utf-8"?><NFSe versao="1.00" xmlns="{NS}"><infNFSe Id="NFS{chave}">'
            f"<xLocEmi>Brasília</xLocEmi><xLocPrestacao>Brasília</xLocPrestacao><nNFSe>{numero}</nNFSe><cStat>100</cStat><dhProc>{dh}</dhProc>"
            f"<emit><CNPJ>{prest}</CNPJ><xNome>{nome_prest}</xNome><enderNac><UF>DF</UF></enderNac></emit>"
            f"<valores><vLiq>{valor}</vLiq><vISSQN>{iss}</vISSQN></valores><DPS versao=\"1.00\"><infDPS Id=\"DPS1\"><dhEmi>{dh}</dhEmi>"
            f"<serie>1</serie><nDPS>{numero}</nDPS><dCompet>{data:%Y-%m-%d}</dCompet><prest><CNPJ>{prest}</CNPJ></prest>{t}"
            f"<serv><cServ><xDescServ>{descricao}</xDescServ></cServ></serv>"
            f"<valores><vServPrest><vServ>{valor}</vServ></vServPrest>{trib}</valores></infDPS></DPS></infNFSe></NFSe>").encode()

class Sefin:
    def __init__(self): self.numero, self.notas = 127, {}
    def __call__(self, req):
        import time
        n = {"n": NS}
        if req.method == "POST" and req.url.path.endswith("/nfse"):
            time.sleep(0.7)
            inf = etree.fromstring(gzip.decompress(base64.b64decode(json.loads(req.content)["dpsXmlGZipB64"])))[0]
            self.numero += 1
            p = inf.findtext("n:prest/n:CNPJ", namespaces=n); t = inf.find("n:toma", n)
            chave = f"530010822{p}{self.numero:027d}"
            self.notas[chave] = nfse(chave, self.numero, p, NOMES.get(p, ""), t.findtext("n:CNPJ", namespaces=n) if t is not None else None,
                t.findtext("n:xNome", namespaces=n) if t is not None else None, inf.findtext(".//n:vServ", namespaces=n),
                dt.date.fromisoformat(inf.findtext("n:dCompet", namespaces=n)), descricao=inf.findtext(".//n:xDescServ", namespaces=n))
            return httpx.Response(201, json={"chaveAcesso": chave, "nfseXmlGZipB64": base64.b64encode(gzip.compress(self.notas[chave])).decode()})
        if req.method == "POST" and req.url.path.endswith("/eventos"):
            ch = req.url.path.split("/")[-2]
            return httpx.Response(201, json={"eventoXmlGZipB64": base64.b64encode(gzip.compress(evento_xml(ch, "101101"))).decode()})
        return httpx.Response(404, json={"erro": {"codigo": "E404"}})
SEFIN = Sefin()
motor.fabrica_cliente = lambda amb, pfx, senha: ClienteSefin(ambiente=amb, transport=httpx.MockTransport(SEFIN))
from app.nfe import motor as motor_nfe, simulada as sefaz_nfe  # noqa: E402
_SEFAZ_NFE = sefaz_nfe.SefazSimulada()
motor_nfe.fabrica_cliente = lambda amb, modelo, uf, pfx, senha: sefaz_nfe.cliente(amb, modelo, uf, _SEFAZ_NFE, pfx, senha)

# --- IA: só escolhe a ferramenta; o resumo, a trava do "sim" e a emissão são os do sistema -----------------
class Roteiro:
    def __init__(self, hist): self.pedido = hist[-1][1].lower(); self.etapa = 0; self.res = None
    def passo(self):
        import time
        self.etapa += 1
        C, P = provedores.Chamada, provedores.Passo
        if self.etapa == 1:
            time.sleep(1.0)
            if self.pedido.strip(" .!") in ("sim", "pode emitir"): return P("", [C("1", "emitir_nota", {})], 1, 1)
            v = re.search(r"r\$\s*([\d.]+(?:,\d\d)?)", self.pedido)
            if v:
                alvo = next((d for d, n in NOMES.items() if any(x in self.pedido for x in (n.lower().split()[0],)) and d >= cnpj(200)), cnpj(201))
                return P("", [C("1", "preparar_nota", {"cnpj_prestador": cnpj(101), "tomador_documento": alvo, "servico_id": SERVICO,
                    "valor": float(v[1].replace(".", "").replace(",", ".")), "descricao": f"Consultoria em saúde ocupacional {MES:%m/%Y}"})], 1, 1)
            return P("", [C("1", "consultar_notas", {})], 1, 1)
        r = json.loads(self.res)
        if r.get("erro"): return P(r["erro"], [], 1, 1)
        if "numero_nfse" in self.res and "rascunho_id" not in r:
            return P(f"Pronto! A nota nº {SEFIN.numero} foi autorizada. O PDF está aqui embaixo.", [], 1, 1)
        return P("Preparei a nota. Confira o resumo acima e responda sim para emitir.", [], 1, 1)
    def resultados(self, itens): self.res = itens[0][1]
provedores.fabrica_dialogo = lambda prov, chave, modelo, esf, sistema, defs, hist: Roteiro(hist)

# --- dados ------------------------------------------------------------------------------------------------
app = criar_app(); migrar()
SENHA, SENHA_PFX = secrets.token_urlsafe(12) + "Aa1", secrets.token_urlsafe(12)  # o final garante a regra da senha (maiúscula, minúscula e número)
ADN = ADNSimulado(atraso=0.5, lote=50)
D2 = lambda v: round(v, 2)  # noqa: E731

def semear():
    from fastapi.testclient import TestClient
    with TestClient(app, base_url=f"http://127.0.0.1:{PORTA}") as c:
        r = c.post("/api/auth/cadastrar", json={"nome": "Modelo Contabilidade", "email": "ana@modelocontabilidade.exemplo", "senha": SENHA})
        assert r.status_code == 201, r.text
        with nova_sessao() as db:
            u = db.scalar(select(Usuario)); u.nome = "Ana Modelo"
            for t in db.scalars(select(TermoVersao)):
                if not db.scalar(select(AceiteTermo.id).where(AceiteTermo.versao_id == t.id)):
                    db.add(AceiteTermo(versao_id=t.id, usuario_id=u.id, escritorio_id=u.escritorio_id, nome=u.nome, email=u.email, hash=t.hash or "x"))
            db.commit()
        r = c.post("/api/contabilidade", data={"cnpj": CONTAB, "razao_social": NOMES[CONTAB], "senha": SENHA_PFX, "uf": "DF", "municipio": "Brasilia"},
                   files={"arquivo": ("c.pfx", criar_pfx(NOMES[CONTAB], cnpj=CONTAB, senha=SENHA_PFX), "application/x-pkcs12")})
        assert r.status_code == 200, r.text
        for doc in (cnpj(101), cnpj(105)):  # com certificado próprio: captura de NF-e de entrada
            r = c.post("/api/empresas", data={"cnpj": doc, "razao_social": NOMES[doc], "modo_certificado": "proprio", "senha": SENHA_PFX, "uf": "DF",
                       "municipio": "Brasilia", "dados_brasilapi": json.dumps(BRUTO)},
                       files={"arquivo": ("e.pfx", criar_pfx(NOMES[doc], cnpj=doc, senha=SENHA_PFX), "application/x-pkcs12")})
            assert r.status_code in (200, 201), r.text
    random.seed(11)
    with nova_sessao() as db:
        u = db.scalar(select(Usuario)); esc = u.escritorio_id
        db.get(Escritorio, esc).nome = "Modelo Contabilidade"
        ids, k = {}, 0
        for i, (nome, apelido) in enumerate(EMPRESAS):
            doc = cnpj(101 + i)
            e = db.scalar(select(Empresa).where(Empresa.cnpj == doc))
            if e is None:
                e = Empresa(escritorio_id=esc, cnpj=doc, razao_social=nome, uf="DF", municipio="Brasilia", dados_brasilapi=BRUTO, ativa=True); db.add(e)
            e.apelido, e.situacao_cadastral, e.emite_nfse = apelido, "ATIVA", i in (0, 1, 2, 5, 9); db.flush(); ids[i] = e.id
            sy = db.get(SyncEstado, e.id) or SyncEstado(empresa_id=e.id, ultimo_nsu=0)
            sy.situacao = "sem_procuracao" if i == 7 else "em_dia"; sy.tipo_consulta = "procuracao"
            sy.ultima_busca_em = AGORA - dt.timedelta(minutes=12 + i * 3); db.add(sy)
            if i == 7: continue
            if i in (1, 9):  # fora do Simples: parte das notas vem direto do ISSNet do DF
                db.add(IssnetSync(empresa_id=e.id, pendente=False, situacao="em_dia", inscricao="0700000000100", ultimo_numero=214,
                    ultima_busca_em=AGORA - dt.timedelta(minutes=25), conferida_em=AGORA, completa_em=AGORA, proxima_em=AGORA + dt.timedelta(hours=3), notas_novas=23))
            for atras in range(6):
                base = mes_atras(atras)
                ult = min(28, HOJE.day) if atras == 0 else 28
                for papel, q in (("prestada", random.randint(9, 17) - atras), ("tomada", random.randint(5, 11) - atras // 2)):
                    for _ in range(max(2, q)):
                        k += 1
                        v = D2(random.choice([380, 650, 890, 1200, 1500, 2400, 3200, 4800, 7600]) * random.uniform(.9, 1.25))
                        ret = papel == "tomada" and v > 1000 and random.random() < .5
                        st = "cancelada" if random.random() < .05 else "autorizada"
                        d = base.replace(day=random.randint(1, ult))
                        outro, nd = random.choice(TOMADORES)
                        p_doc, p_nome, t_doc, t_nome = (doc, nome, cnpj(nd), outro) if papel == "prestada" else (cnpj(nd), outro, doc, nome)
                        chave = f"530010822{p_doc}{k:027d}"
                        cam = PASTA / "dados" / "xml-demo" / f"{chave}.xml"; cam.parent.mkdir(parents=True, exist_ok=True)
                        cam.write_bytes(nfse(chave, k, p_doc, p_nome, t_doc, t_nome, f"{v:.2f}", d))
                        rt = lambda a: D2(v * a) if ret else None  # noqa: B023,E731
                        db.add(Nota(empresa_id=e.id, chave=chave, papel=papel, status=st, numero=str(1000 + k), serie="1", competencia=d,
                            data_emissao=dt.datetime(d.year, d.month, d.day, 13, tzinfo=dt.timezone.utc), valor_servico=v, valor_liquido=D2(v * .9385) if ret else v,
                            valor_iss=D2(v * .02), ret_pis=rt(.0065), ret_cofins=rt(.03), ret_csll=rt(.01), ret_irrf=rt(.015), emitente_nome=p_nome, emitente_doc=p_doc,
                            prestador_doc=p_doc, emitente_uf="DF", tomador_nome=t_nome, tomador_doc=t_doc, municipio="Brasília", c_stat="100",
                            xml_path=f"xml-demo/{chave}.xml",
                            origem="issnet" if i in (1, 9) and atras < 3 and random.random() < .45 else None))
        for i in (0, 1, 2, 5, 9):
            db.merge(EmissorEmpresa(empresa_id=ids[i], inscricao_municipal=None, op_simples="3", reg_ap_trib_sn="1", reg_esp_trib="0", serie="1",
                proximo_numero=128, cod_municipio="5300108", percentual_tributos=6, producao_liberada=True, regime_tributario="simples"))
            db.add(ServicoEmissor(empresa_id=ids[i], nome="Consultoria mensal", descricao="Consultoria em saúde ocupacional" if i == 0 else "Consultoria mensal",
                ctribnac="170101", cnbs="114011100"))
            if i == 0: db.add(ServicoEmissor(empresa_id=ids[i], nome="Treinamento", descricao="Treinamento de equipe", ctribnac="080201", cnbs="122051900"))
        propria = db.scalar(select(Empresa).where(Empresa.cnpj == CONTAB))
        if propria: propria.apelido = "Modelo Contabilidade"
        for nome, n in TOMADORES:
            db.add(Tomador(escritorio_id=esc, documento=cnpj(n), nome=nome, cep="70000000", cod_municipio="5300108", municipio="Brasília", uf="DF",
                logradouro="Avenida Modelo", numero=str(n), bairro="Centro", email="financeiro@exemplo.com.br"))
        # NF-e de entrada: a captura começa desligada na Padaria (a gravação liga) e já corre na Clínica
        for emp, qtd in ((4, 9), (0, 7)):
            e = db.get(Empresa, ids[emp]); e.captura_nfe = emp == 0
            db.add(NfeSync(empresa_id=e.id, ultimo_nsu=40, situacao="em_dia" if emp == 0 else "nunca", ultima_consulta_em=AGORA - dt.timedelta(minutes=18),
                           proxima_consulta_em=AGORA + dt.timedelta(minutes=42)))
            if emp != 0: continue
        db.commit()
        global IDS; IDS = ids
        for prov in ("anthropic",):
            db.add(IaProvedor(id=prov, chave_cifrada=cripto.cifrar_texto("demonstracao"), final_chave="0000"))
        db.merge(IaConfig(id=1, ligado=True, provedor="anthropic", modelo="claude-opus-5-5", liberar_todos=True, liberar_teste=True, escritorios=[]))
        db.commit()
    entradas(0, 7)

def extras():
    """Notas recorrentes e a planilha do lote, criadas pelas rotas e pelos formatos do próprio sistema."""
    from fastapi.testclient import TestClient
    from openpyxl import Workbook
    from app.emissor import lote
    e = IDS[0]
    with nova_sessao() as db:
        s = db.scalar(select(ServicoEmissor).where(ServicoEmissor.empresa_id == e).order_by(ServicoEmissor.id)); sid, serv = s.id, lote.rotulo_servico(s)
    global SERVICO; SERVICO = sid
    with TestClient(app, base_url=f"http://127.0.0.1:{PORTA}") as c:
        assert c.post("/api/auth/entrar", json={"email": "ana@modelocontabilidade.exemplo", "senha": SENHA}).status_code == 200
        for nome, dia, t, v, desc in (("Saúde ocupacional Horizonte", 5, 0, "2400.00", "Consultoria em saúde ocupacional {mes_anterior}"),
                                      ("Plano mensal Instituto", 10, 4, "1250.00", "Plano de atendimento {mes_anterior}"),
                                      ("Atendimento Condomínio", 20, 1, "890.00", "Atendimento aos funcionários {mes_anterior}")):
            tn, td = TOMADORES[t]
            r = c.post("/api/emissor/recorrentes", json={"empresa_id": e, "nome": nome, "dia": dia, "competencia": "anterior", "email_enviar": t == 0,
                "email_para": "financeiro@exemplo.com.br" if t == 0 else "", "dados": {"servico_id": sid, "tomador": {"documento": cnpj(td), "nome": tn},
                "valor": v, "descricao": desc}})
            assert r.status_code == 201, r.text
    cols = lote.colunas("cadastrado", ())
    wb = Workbook(); ws = wb.active; ws.title = "Notas"; ws.append([t for _, t, _, _ in cols])
    for (tn, td), v in zip(TOMADORES, (1250, 980.5, 2400, 3150, 760, 1890)):
        val = {"servico": serv, "tomador_doc": cnpj(td), "tomador_nome": tn, "valor": v, "descricao": f"Exames ocupacionais {MES:%m/%Y}"}
        ws.append([val.get(k) for k, *_ in cols])
    wb.save(PASTA / "notas-do-mes.xlsx"); print("colunas do lote:", [k for k, *_ in cols], flush=True)

def entradas(emp: int, qtd: int):
    with nova_sessao() as db:
        for j in range(qtd):
            nome, n, uf = FORNECEDORES[(j + emp) % len(FORNECEDORES)]
            d = AGORA - dt.timedelta(days=j, hours=3 * j + 1)
            v = D2(random.uniform(320, 9400)); comp = j != 1
            db.add(NfeEntrada(empresa_id=IDS[emp], chave=f"53{d:%y%m}{cnpj(n)}55001{4100 + j * 37 + emp:09d}1{j + emp * 10:08d}0", completa=comp, emitente_doc=cnpj(n),
                emitente_nome=nome, emitente_uf=uf, destinatario_doc=cnpj(101 + emp), numero=str(4100 + j * 37 + emp), serie="1", modelo="55", natureza="VENDA DE MERCADORIA",
                tipo_operacao="1", data_emissao=d, valor_total=v, valor_produtos=v, situacao="autorizada", manifestacao="210210", ciencia_em=d + dt.timedelta(hours=1)))
        db.commit()

def novas_no_adn():
    """Notas que a busca ao vivo traz: duas empresas com muitas páginas, para dar tempo de ver."""
    for i, q in ((2, 310),):
        doc = cnpj(101 + i)
        for j in range(q):
            nome, n = TOMADORES[j % len(TOMADORES)]
            ch = f"530010822{doc}{900000 + i * 1000 + j:027d}"
            ADN.adicionar(doc, "NFSE", ch, nfse(ch, 5000 + j, doc, NOMES[doc], cnpj(n), nome, f"{450 + j * 7}.00", HOJE - dt.timedelta(days=j % 150)))

def reforma():
    """Conta só da reforma (Padaria Pão Dourado): um ano de notas na simulação e a certidão simulada."""
    import io, time, zipfile
    from app.reforma import cnd, fornecedor, simulador
    eu, n = cnpj(105), {"k": 0}
    forn = {301: ("ATACADO CENTRAL DE ALIMENTOS LTDA", "3"), 307: ("MOINHO TRIGO BOM LTDA", "3"), 308: ("EMBALAGENS PRATICA LTDA", "1"),
            305: ("TECNOLOGIA E EQUIPAMENTOS SUL LTDA", "3")}
    # Só nos XMLs que a gravação importa na tela do check-up (/demo/compras.zip)
    novos = {311: ("LATICINIOS SERRA CLARA LTDA", 48200, "negativa"), 312: ("DISTRIBUIDORA BOM GRAO LTDA", 36900, "positiva"),
             313: ("GAS E ENERGIA PLANALTO LTDA", 21450, "positiva_efeito_negativa"), 314: ("FRIGORIFICO BOA MESA LTDA", 17300, "negativa"),
             315: ("LIMPEZA TOTAL PRODUTOS LTDA", 6240, "nao_liberada"), 316: ("GRAFICA CARTAZ E CIA LTDA", 3180, "negativa")}
    forn |= {k: (v[0], "3") for k, v in novos.items()}
    def nfe(emit, nome, dest, itens, dia, crt="3", mod="55"):
        n["k"] += 1
        det = "".join(f'<det nItem="{i}"><prod><cProd>{i}</cProd><xProd>{x}</xProd><NCM>{ncm}</NCM><CFOP>{cf}</CFOP><vProd>{v:.2f}</vProd></prod>'
                      f"<imposto><PIS><PISAliq><CST>01</CST></PISAliq></PIS></imposto></det>" for i, (x, ncm, cf, v) in enumerate(itens, 1))
        d = f"<dest><CNPJ>{dest}</CNPJ><xNome>CLIENTE EXEMPLO LTDA</xNome></dest>" if dest else ""
        return (f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe{n["k"]:044d}" versao="4.00"><ide><mod>{mod}</mod><tpNF>1</tpNF>'
                f"<dhEmi>{dia}T10:00:00-03:00</dhEmi></ide><emit><CNPJ>{emit}</CNPJ><xNome>{nome}</xNome><CRT>{crt}</CRT></emit>{d}{det}</infNFe></NFe></nfeProc>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for m in range(1, 12):
            g = 1 + m * .015
            notas = [nfe(eu, "PADARIA PAO DOURADO LTDA", None, [("PAO FRANCES KG", "19059090", "5101", 21400 * g), ("BOLO DE CENOURA", "19052090", "5101", 9800 * g),
                         ("CAFE COADO", "21011200", "5101", 7300 * g), ("REFRIGERANTE LATA", "22021000", "5102", 5200 * g)], f"2026-{m:02d}-10", mod="65"),
                     nfe(eu, "PADARIA PAO DOURADO LTDA", cnpj(206), [("SALGADOS PARA EVENTO", "19059090", "5101", 6900 * g)], f"2026-{m:02d}-18"),
                     nfe(cnpj(307), forn[307][0], eu, [("FARINHA DE TRIGO 25KG", "11010010", "5102", 7600 * g)], f"2026-{m:02d}-05"),
                     nfe(cnpj(301), forn[301][0], eu, [("MARGARINA 15KG", "15171000", "5102", 3900 * g), ("REFRIGERANTE LATA", "22021000", "5102", 3100 * g)], f"2026-{m:02d}-07"),
                     nfe(cnpj(308), forn[308][0], eu, [("SACO DE PAPEL PARA PAO", "48194000", "5102", 2100 * g)], f"2026-{m:02d}-09", crt="1")]
            if m == 4: notas.append(nfe(cnpj(305), forn[305][0], eu, [("FORNO TURBO ELETRICO", "84172000", "5102", 18900)], "2026-04-12"))
            for x in notas: z.writestr(f"{n['k']}-{len(z.namelist())}.xml", x)
    global COMPRAS; cb = io.BytesIO()
    with zipfile.ZipFile(cb, "w") as z:
        for k, (nome, valor, _r) in novos.items():
            for m in (9, 10, 11): z.writestr(f"compra-{k}-{m}.xml", nfe(cnpj(k), nome, eu, [("MERCADORIA PARA REVENDA", "21069090", "5102", round(valor / 3, 2))], f"2026-{m:02d}-14"))
    COMPRAS = cb.getvalue()
    dados = {"descricao_situacao_cadastral": "ATIVA", "data_inicio_atividade": "2012-03-10", "data_situacao_cadastral": "2012-03-10", "opcao_pelo_simples": False,
             "opcao_pelo_mei": False, "capital_social": 800000, "cnae_fiscal_descricao": "Comércio atacadista", "municipio": "GOIANIA", "uf": "GO"}
    publicos = {cnpj(308): {**dados, "opcao_pelo_simples": True, "capital_social": 20000, "data_inicio_atividade": "2024-06-01"}}
    fornecedor.consultar_cnpj = lambda d: {"bruto": {**publicos.get(d, dados), "razao_social": forn.get(int(d[5:8]), ("FORNECEDOR EXEMPLO LTDA",))[0]}}
    demora = {"s": 0}
    def certidao(d):
        time.sleep(demora["s"])  # no lote, 3 ao mesmo tempo
        res = {cnpj(k): v[2] for k, v in novos.items()}.get(d, "nao_liberada" if d == cnpj(301) else "negativa")
        if res == "nao_liberada": return cnd.Certidao(res, HOJE)
        if res == "positiva": return cnd.Certidao(res, HOJE, None, "F1E2.D3C4.B5A6.0798", b"%PDF-1.4 exemplo")
        if res != "negativa": return cnd.Certidao(res, HOJE, HOJE + dt.timedelta(days=180), "C3D4.E5F6.A7B8.C9D0", b"%PDF-1.4 exemplo")
        return cnd.Certidao("negativa", HOJE, HOJE + dt.timedelta(days=180), "A1B2.C3D4.E5F6.A7B8", b"%PDF-1.4 exemplo")
    cnd.consultar = certidao
    cnd.configurado = cnd.ligada = lambda: True
    with nova_sessao() as db:
        u = auth.criar_usuario(db, "reforma@padaria.exemplo", "Padaria Pão Dourado", SENHA, trocar_senha=False, tipo="contador")
        e = db.get(Escritorio, u.escritorio_id); e.produto, e.situacao, e.plano, e.teste_ate = "reforma", "ativo", "reforma_100", None
        for v in db.scalars(select(TermoVersao)):
            if not db.scalar(select(AceiteTermo.id).where(AceiteTermo.versao_id == v.id, AceiteTermo.usuario_id == u.id)):
                db.add(AceiteTermo(versao_id=v.id, usuario_id=u.id, escritorio_id=e.id, nome=u.nome, email=u.email, hash=v.hash or "x"))
        x = ReformaSimulacao(escritorio_id=e.id, cnpj=eu, nome="Padaria Pão Dourado", ano=2026, regime="real",
                             atividade="1091102 Fabricação de produtos de padaria e confeitaria", premissas={}, situacao="montando", criado_por_id=u.id)
        db.add(x); db.commit()
        print("itens da simulação:", simulador.importar_arquivos(db, x, [("notas.zip", buf.getvalue())]), flush=True)
        simulador.calcular(db, x); db.commit()
        global SIMULACAO; SIMULACAO = x.id
        c = fornecedor.checar(db, e.id, cnpj(307), u.id)
        fornecedor.concluir_certidao(db, cnd.reservar(db, e.id, cnpj(307), "pessoa").id); db.commit()
    demora["s"] = 1.6

def arquivos_do_assistente():
    """Contrato fictício (PDF) e um pedido falado (WAV, voz do Windows) para mostrar o assistente lendo arquivos."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(PASTA / "contrato-horizonte.pdf")); y = 780
    for linha in ["CONTRATO DE PRESTAÇÃO DE SERVIÇOS (EXEMPLO FICTÍCIO)", "", "Contratante: Horizonte Comércio de Móveis Ltda",
                  f"CNPJ {cnpj(201)}", "", "Objeto: consultoria em saúde ocupacional", "Valor mensal: R$ 3.200,00", "Vigência: 01/2026 a 12/2026"]:
        c.drawString(72, y, linha); y -= 20
    c.save()
    wav = PASTA / "pedido.wav"
    if not wav.exists() and shutil.which("powershell"):
        import subprocess
        fala = "Emite uma nota de dois mil e oitocentos reais para o Instituto Saber e Arte."
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        "$v=$s.GetInstalledVoices()|?{$_.VoiceInfo.Culture.Name -eq 'pt-BR'}|select -First 1; if($v){$s.SelectVoice($v.VoiceInfo.Name)}; "
                        f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('{fala}'); $s.Dispose()"], check=False, timeout=60)


semear(); extras(); reforma(); novas_no_adn(); arquivos_do_assistente()
with nova_sessao() as db:  # o cadastro agendou buscas; a gravação começa sem nenhuma
    db.execute(delete(BuscaJob)); db.commit()
app = criar_app()  # app novo: depois de iniciado, não aceita os atalhos abaixo
from app.jobs import definir_exportador, definir_gerenciador  # noqa: E402
from app.jobs.exportador import Exportador  # noqa: E402
from app.jobs.fila import Gerenciador  # noqa: E402
G = Gerenciador(nova_sessao, ADN.fabrica, max_total=2, pausa=0.4, intervalo_h=999, tick=0.3, buscar_ao_abrir=False)
from app.reforma import lote as _lote  # noqa: E402
_lote.Trabalhadores(nova_sessao, pausa_s=0.3).iniciar()
definir_gerenciador(G); G.iniciar(); definir_exportador(Exportador(nova_sessao))
status_nfse.verificar_todos(lambda s: (True, False, 120))

def conta_nova() -> str:
    """Cliente que acabou de começar o teste grátis da reforma: nada preenchido."""
    from app.core.escritorios import iniciar_teste
    email = f"novo-{secrets.token_hex(4)}@cliente.exemplo"
    with nova_sessao() as db:
        u = auth.criar_usuario(db, email, "Cliente Novo", SENHA, trocar_senha=False, tipo="contador")
        e = db.get(Escritorio, u.escritorio_id); e.produto = "reforma"; iniciar_teste(e, 7); db.commit()
    return email

ESCOLHA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Contask NF: ver como cliente</title>
<style>:root{color-scheme:light dark;--f:#f8f8fc;--t:#1c1844;--m:#5c5a78;--c:#fff;--b:#dcdbea;--p:#4338ca}@media(prefers-color-scheme:dark){:root{--f:#12101f;--t:#f1f0fa;--m:#aeabc6;--c:#1c1930;--b:#37334f;--p:#a5a0f5}}
body{margin:0;background:var(--f);color:var(--t);font:16px/1.55 "DM Sans",system-ui,sans-serif}main{max-width:680px;margin:0 auto;padding:48px 20px}h1{font-size:28px;margin:0 0 8px}p{margin:0;color:var(--m)}
a.o{display:block;margin-top:16px;padding:20px;background:var(--c);border:1px solid var(--b);border-radius:16px;color:inherit;text-decoration:none}a.o:hover,a.o:focus-visible{border-color:var(--p)}a.o b{color:var(--p);font-size:18px}footer{margin-top:28px;font-size:14px}footer a{color:var(--p)}</style>
<main><h1>Ver o sistema como cliente</h1><p>Empresas, notas e certidões são inventadas. Nada é consultado nem cobrado, e os dados voltam ao início quando você abre de novo.</p>
<a class="o" href="/demo/entrar?conta=reforma&para=/reforma"><b>Cliente só da reforma</b><p>Conta já em uso: simulação pronta e check-up feito.</p></a>
<a class="o" href="/demo/entrar?conta=nova&para=/reforma"><b>Cliente novo da reforma</b><p>Primeiro acesso no teste grátis de 14 dias, sem nada preenchido.</p></a>
<a class="o" href="/demo/entrar?para=/dashboard"><b>Escritório de contabilidade</b><p>O Contask NF completo, com várias empresas, e a reforma no menu.</p></a>
<footer><p>Para testar o check-up em lote, baixe os <a href="/demo/compras.zip" download="compras.zip">XMLs de compra de exemplo</a> e importe em Check-up de fornecedor. Para trocar de conta, volte a esta página.</p></footer></main></html>"""

@app.middleware("http")
async def atalhos(req: Request, prox):
    """Só na instância de demonstração: entra sem senha e faz aparecer as NF-e depois de ligar a captura."""
    if req.url.path == "/demo":
        from fastapi.responses import HTMLResponse
        return HTMLResponse(ESCOLHA)
    if req.url.path == "/demo/entrar":
        conta = req.query_params.get("conta")
        email = conta_nova() if conta == "nova" else "reforma@padaria.exemplo" if conta == "reforma" else "ana@modelocontabilidade.exemplo"
        with nova_sessao() as db: _, tok = auth.entrar(db, email, SENHA, "127.0.0.1"); db.commit()
        r = RedirectResponse(req.query_params.get("para", "/dashboard")); r.set_cookie(auth.COOKIE, tok, httponly=True, path="/"); return r
    if req.url.path == "/demo/contrato.pdf":
        from fastapi.responses import FileResponse
        return FileResponse(PASTA / "contrato-horizonte.pdf", media_type="application/pdf")
    if req.url.path == "/demo/compras.zip":
        from fastapi.responses import Response
        return Response(COMPRAS, media_type="application/zip")
    if req.url.path == "/demo/ids":
        from fastapi.responses import JSONResponse
        return JSONResponse({**{str(101 + i): v for i, v in IDS.items()}, "simulacao": SIMULACAO})
    if req.url.path == "/demo/whatsapp-conectar":
        # Faz o papel do celular: a mensagem CONECTAR chega como se viesse do WhatsApp da pessoa
        from fastapi.responses import JSONResponse
        from app.atendimento import contatos, vinculo
        with nova_sessao() as db:
            c = contatos.obter_ou_criar(db, TELEFONE_DEMO, "Ana")
            ok, resposta = vinculo.confirmar(db, c, req.query_params.get("codigo", ""), None); db.commit()
        return JSONResponse({"ok": ok, "resposta": resposta})
    if req.url.path == "/demo/entradas":
        with nova_sessao() as db:
            s = db.get(NfeSync, IDS[4]); s.situacao, s.ultima_consulta_em, s.proxima_consulta_em = "em_dia", dt.datetime.now(dt.timezone.utc), dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1); db.commit()
        entradas(4, 9)
        from fastapi.responses import JSONResponse
        return JSONResponse({"ok": True})
    return await prox(req)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORTA, log_level="warning")
