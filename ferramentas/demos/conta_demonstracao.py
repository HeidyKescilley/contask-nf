"""Cria a conta de demonstração do Contask NF (contador) no servidor, com dados fictícios.

Uso, dentro do contêiner do sistema (o banco é o do próprio servidor):
    docker cp conta_demonstracao.py contask-app:/tmp/ && docker exec contask-app python /tmp/conta_demonstracao.py

- A conta nasce marcada como demonstração (`escritorio.demonstracao`, core/demonstracao.py): sem buscas no ADN,
  na SEFAZ e no ISSNet, emissão pela Sefin simulada, sem e-mail a tomadores, sem certidão e sem cobrança.
- Durante a montagem a rede fica bloqueada (só 127.0.0.1) e nenhum e-mail sai.
- Os CNPJs têm o dígito verificador errado de propósito, para não serem de ninguém. Certificados gerados aqui.
- Se a conta já existir, nada é feito. A senha de acesso sai só na tela, uma vez.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import secrets
import socket
import sys

os.environ["CONTASK_FILA_ATIVA"] = "false"
for p in ("/app/backend", os.path.join(os.path.dirname(__file__), "..", "..", "backend")):
    if os.path.isdir(p):
        sys.path.insert(0, os.path.abspath(p))

EMAIL = os.environ.get("DEMO_EMAIL", "demonstracao@contasknf.com.br")
NOME_ESC = "Modelo Contabilidade (demonstração)"

# --- rede bloqueada durante a montagem ---------------------------------------------------------------------
_resolver = socket.getaddrinfo


def _so_local(host, *a, **k):
    if host not in ("127.0.0.1", "localhost", None, "::1", b"127.0.0.1", "testserver"):
        raise OSError(f"rede bloqueada na montagem da demonstração ({host})")
    return _resolver(host, *a, **k)


socket.getaddrinfo = _so_local

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core import autenticacao as auth, brasilapi, email as email_sistema, ibge  # noqa: E402
from app.core.config import config  # noqa: E402
from app.core.db import nova_sessao  # noqa: E402
from app.emissor import municipio  # noqa: E402
from app.fiscal import documentos  # noqa: E402
from app.main import criar_app, migrar  # noqa: E402
from app.models import (  # noqa: E402
    AceiteTermo, EmissorEmpresa, Empresa, Escritorio, IaConfig, NfeEntrada, NfeSync, Nota, ServicoEmissor, SyncEstado,
    TermoVersao, Tomador, Usuario,
)

# CNPJ fictício tem dígito errado: só neste processo a conferência aceita qualquer número com 14 posições
documentos.cnpj_valido.__code__ = (lambda valor: len(limpar_cnpj(valor)) == 14).__code__  # noqa: F821


def _sem_email(*a, **k):
    return None


email_sistema.enviar = _sem_email

NS = "http://www.sped.fazenda.gov.br/nfse"
HOJE = dt.date.today()
AGORA = dt.datetime.now(dt.timezone.utc)
MES = HOJE.replace(day=1)
random.seed(2026)


def mes_atras(n: int) -> dt.date:
    a, m = divmod(MES.year * 12 + MES.month - 1 - n, 12)
    return dt.date(a, m + 1, 1)


def cnpj(n: int) -> str:
    return f"00000{n:03d}000100"


CONTAB = cnpj(100)
EMPRESAS = [
    ("CLINICA BEM ESTAR LTDA", "Clínica Bem Estar"), ("ALFA ENGENHARIA E OBRAS LTDA", "Alfa Engenharia e Obras"),
    ("STUDIO CRIATIVO LTDA", "Studio Criativo"), ("TRANSPORTES ROTA SUL LTDA", "Transportes Rota Sul"),
    ("PADARIA PAO DOURADO LTDA", "Padaria Pão Dourado"), ("ESCOLA PRIMEIROS PASSOS LTDA", "Escola Primeiros Passos"),
    ("OFICINA DO MOTOR LTDA", "Oficina do Motor"), ("LABORATORIO ANALISE CERTA LTDA", "Laboratório Análise Certa"),
    ("ACADEMIA CORPO ATIVO LTDA", "Academia Corpo Ativo"), ("AGENCIA HORIZONTE DIGITAL LTDA", "Agência Horizonte Digital"),
    ("HOTEL VISTA DA SERRA LTDA", "Hotel Vista da Serra"), ("DISTRIBUIDORA BOA MESA LTDA", "Distribuidora Boa Mesa"),
]
EMISSORAS = (0, 1, 2, 5, 9)  # empresas que emitem pelo Contask
TOMADORES = [("HORIZONTE COMERCIO DE MOVEIS LTDA", 201), ("CONDOMINIO JARDIM DAS ACACIAS", 202),
             ("MERCADO BOM PRECO LTDA", 203), ("CONSTRUTORA PEDRA FIRME LTDA", 204), ("INSTITUTO SABER E ARTE", 205),
             ("RESTAURANTE TEMPERO DA CASA LTDA", 206)]
FORNECEDORES = [("ATACADO CENTRAL DE ALIMENTOS LTDA", 301, "GO"), ("DISTRIBUIDORA MEDICA VIDA LTDA", 302, "SP"),
                ("PAPELARIA E SUPRIMENTOS NORTE LTDA", 303, "DF"), ("MOVEIS PLANEJADOS IPE LTDA", 304, "MG"),
                ("TECNOLOGIA E EQUIPAMENTOS SUL LTDA", 305, "PR"), ("HIGIENE E LIMPEZA TOTAL LTDA", 306, "GO")]
NOMES = {CONTAB: "MODELO CONTABILIDADE LTDA", **{cnpj(101 + i): n for i, (n, _) in enumerate(EMPRESAS)},
         **{cnpj(n): nome for nome, n in TOMADORES}, **{cnpj(n): nome for nome, n, _ in FORNECEDORES}}
BRUTO = {"opcao_pelo_simples": True, "codigo_municipio_ibge": 5300108}
EMAIL_TOMADOR = "financeiro@exemplo.invalid"  # domínio reservado: nunca entrega (e a demonstração nem envia)


# --- consultas externas simuladas (só neste processo) -----------------------------------------------------
def _consultar(doc, cliente=None):
    nome = NOMES.get(doc, "EMPRESA EXEMPLO LTDA")
    return {"cnpj": doc, "razao_social": nome, "nome_fantasia": None, "uf": "DF", "municipio": "Brasilia",
            "situacao_cadastral": "ATIVA",
            "bruto": {**BRUTO, "razao_social": nome, "cep": "70000000", "logradouro": "AVENIDA MODELO", "numero": "100",
                      "bairro": "CENTRO", "municipio": "BRASILIA", "uf": "DF", "email": EMAIL_TOMADOR,
                      "descricao_situacao_cadastral": "ATIVA"}}


brasilapi.consultar = _consultar
brasilapi.consultar_cep = lambda cep, cliente=None: {"logradouro": "Avenida Modelo", "bairro": "Centro",
                                                      "municipio": "Brasília", "uf": "DF"}
ibge._baixar_lista = lambda uf: None
ibge._baixar = lambda uf, cliente=None: {"DF": {"BRASILIA": "5300108"}}.get(uf)
municipio._consultar_cnpj = lambda e: None

# --- certificado fictício (formato ICP-Brasil, emissor "AC Demonstracao") ----------------------------------
_CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _octet(texto: str) -> bytes:
    b = texto.encode("latin-1")
    return bytes([0x04, len(b)]) + b


def criar_pfx(nome: str, doc: str, senha: str) -> bytes:
    sujeito = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{nome}:{doc}")])
    emissor = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AC Demonstracao Contask (ficticia)")])
    cert = (x509.CertificateBuilder().subject_name(sujeito).issuer_name(emissor).public_key(_CHAVE.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(AGORA - dt.timedelta(days=30)).not_valid_after(AGORA + dt.timedelta(days=330))
            .add_extension(x509.SubjectAlternativeName([
                x509.OtherName(x509.ObjectIdentifier("2.16.76.1.3.3"), _octet(doc)),
                x509.OtherName(x509.ObjectIdentifier("2.16.76.1.3.2"), _octet("RESPONSAVEL DEMONSTRACAO"))]), critical=False)
            .sign(_CHAVE, hashes.SHA256()))
    return pkcs12.serialize_key_and_certificates(b"demo", _CHAVE, cert, None, BestAvailableEncryption(senha.encode()))


def nfse(chave, numero, prest, nome_prest, toma, nome_toma, valor, data, descricao="Serviços prestados") -> bytes:
    dh = f"{data:%Y-%m-%d}T10:00:00-03:00"
    return (f'<?xml version="1.0" encoding="utf-8"?><NFSe versao="1.00" xmlns="{NS}"><infNFSe Id="NFS{chave}">'
            f"<xLocEmi>Brasília</xLocEmi><xLocPrestacao>Brasília</xLocPrestacao><nNFSe>{numero}</nNFSe><cStat>100</cStat>"
            f"<dhProc>{dh}</dhProc><emit><CNPJ>{prest}</CNPJ><xNome>{nome_prest}</xNome><enderNac><UF>DF</UF></enderNac></emit>"
            f"<valores><vLiq>{valor}</vLiq><vISSQN>0.00</vISSQN></valores><DPS versao=\"1.00\"><infDPS Id=\"DPS1\">"
            f"<dhEmi>{dh}</dhEmi><serie>1</serie><nDPS>{numero}</nDPS><dCompet>{data:%Y-%m-%d}</dCompet>"
            f"<prest><CNPJ>{prest}</CNPJ></prest><toma><CNPJ>{toma}</CNPJ><xNome>{nome_toma}</xNome></toma>"
            f"<serv><cServ><xDescServ>{descricao}</xDescServ></cServ></serv>"
            f"<valores><vServPrest><vServ>{valor}</vServ></vServPrest></valores></infDPS></DPS></infNFSe></NFSe>").encode()


def montar() -> None:
    app = criar_app()
    migrar()
    senha, senha_pfx = "Demo-" + secrets.token_urlsafe(10) + "9a", secrets.token_urlsafe(12)
    with nova_sessao() as db:
        if db.scalar(select(Usuario).where(Usuario.email == EMAIL)):
            print(f"A conta {EMAIL} já existe. Nada foi feito.")
            return
        u = auth.criar_usuario(db, EMAIL, "Ana Modelo", senha, trocar_senha=False, novo_escritorio=NOME_ESC, tipo="contador")
        esc = db.get(Escritorio, u.escritorio_id)
        esc.nome, esc.demonstracao, esc.situacao, esc.teste_ate = NOME_ESC, True, "ativo", None
        esc.observacoes = "Conta de demonstração (dados fictícios). Criada por ferramentas/demos/conta_demonstracao.py."
        for t in db.scalars(select(TermoVersao)):
            db.add(AceiteTermo(versao_id=t.id, usuario_id=u.id, escritorio_id=esc.id, nome=u.nome, email=u.email,
                               hash=t.hash or "demonstracao"))
        cfg = db.get(IaConfig, 1)
        if cfg is not None and not cfg.liberar_todos and esc.id not in (cfg.escritorios or []):
            cfg.escritorios = [*(cfg.escritorios or []), esc.id]
        db.commit()
        esc_id = esc.id
    dados_dir = config().dados_dir

    with TestClient(app, base_url=config().app_url.rstrip("/") or "http://127.0.0.1:8765") as c:
        assert c.post("/api/auth/entrar", json={"email": EMAIL, "senha": senha}).status_code == 200
        r = c.post("/api/contabilidade", data={"cnpj": CONTAB, "razao_social": NOMES[CONTAB], "senha": senha_pfx, "uf": "DF",
                                               "municipio": "Brasilia"},
                   files={"arquivo": ("c.pfx", criar_pfx(NOMES[CONTAB], CONTAB, senha_pfx), "application/x-pkcs12")})
        assert r.status_code == 200, r.text
        for i in EMISSORAS:  # com certificado próprio
            doc = cnpj(101 + i)
            r = c.post("/api/empresas", data={"cnpj": doc, "razao_social": NOMES[doc], "modo_certificado": "proprio",
                                              "senha": senha_pfx, "uf": "DF", "municipio": "Brasilia",
                                              "dados_brasilapi": json.dumps(BRUTO)},
                       files={"arquivo": ("e.pfx", criar_pfx(NOMES[doc], doc, senha_pfx), "application/x-pkcs12")})
            assert r.status_code in (200, 201), r.text

        # Empresas por procuração, notas de 6 meses, emissor, tomadores e NF-e de entrada
        ids = {}
        with nova_sessao() as db:
            k = 0
            for i, (nome, apelido) in enumerate(EMPRESAS):
                doc = cnpj(101 + i)
                e = db.scalar(select(Empresa).where(Empresa.escritorio_id == esc_id, Empresa.cnpj == doc))
                if e is None:
                    e = Empresa(escritorio_id=esc_id, cnpj=doc, razao_social=nome, uf="DF", municipio="Brasilia",
                                dados_brasilapi=BRUTO, ativa=True)
                    db.add(e)
                e.apelido, e.situacao_cadastral, e.emite_nfse = apelido, "ATIVA", i in EMISSORAS
                db.flush()
                ids[i] = e.id
                sy = db.get(SyncEstado, e.id) or SyncEstado(empresa_id=e.id, ultimo_nsu=0)
                sy.situacao = "sem_procuracao" if i == 7 else "em_dia"
                sy.ultima_busca_em = AGORA - dt.timedelta(minutes=12 + i * 3)
                db.add(sy)
                if i == 7:
                    continue
                for atras in range(6):
                    base = mes_atras(atras)
                    ult = max(1, min(28, HOJE.day - 1)) if atras == 0 else 28
                    for papel, q in (("prestada", random.randint(9, 17) - atras), ("tomada", random.randint(5, 11) - atras // 2)):
                        for _ in range(max(2, q)):
                            k += 1
                            v = round(random.choice([380, 650, 890, 1200, 1500, 2400, 3200, 4800, 7600]) * random.uniform(.9, 1.25), 2)
                            ret = papel == "tomada" and v > 1000 and random.random() < .5
                            st = "cancelada" if random.random() < .05 else "autorizada"
                            d = base.replace(day=random.randint(1, ult))
                            outro, nd = random.choice(TOMADORES)
                            p_doc, p_nome, t_doc, t_nome = (doc, nome, cnpj(nd), outro) if papel == "prestada" else (cnpj(nd), outro, doc, nome)
                            chave = f"530010822{p_doc}{900000000 + esc_id * 100000 + k:027d}"
                            rel = f"demonstracao/{esc_id}/{chave}.xml"
                            (dados_dir / rel).parent.mkdir(parents=True, exist_ok=True)
                            (dados_dir / rel).write_bytes(nfse(chave, k, p_doc, p_nome, t_doc, t_nome, f"{v:.2f}", d))
                            rt = (lambda a, v=v, ret=ret: round(v * a, 2) if ret else None)
                            db.add(Nota(empresa_id=e.id, chave=chave, papel=papel, status=st, numero=str(1000 + k), serie="1",
                                        competencia=d, data_emissao=dt.datetime(d.year, d.month, d.day, 13, tzinfo=dt.timezone.utc),
                                        valor_servico=v, valor_liquido=round(v * .9385, 2) if ret else v, valor_iss=round(v * .02, 2),
                                        ret_pis=rt(.0065), ret_cofins=rt(.03), ret_csll=rt(.01), ret_irrf=rt(.015),
                                        emitente_nome=p_nome, emitente_doc=p_doc, prestador_doc=p_doc, emitente_uf="DF",
                                        tomador_nome=t_nome, tomador_doc=t_doc, municipio="Brasília", c_stat="100", xml_path=rel))
            for i in EMISSORAS:  # homologação: a nota de demonstração sai "sem valor fiscal"
                db.merge(EmissorEmpresa(empresa_id=ids[i], inscricao_municipal=None, op_simples="3", reg_ap_trib_sn="1",
                                        reg_esp_trib="0", serie="900", proximo_numero=128, cod_municipio="5300108",
                                        percentual_tributos=6, producao_liberada=False, regime_tributario="simples"))
                db.add(ServicoEmissor(empresa_id=ids[i], nome="Consultoria mensal", descricao="Consultoria em saúde ocupacional"
                                      if i == 0 else "Consultoria mensal", ctribnac="170101", cnbs="114011100"))
                if i == 0:
                    db.add(ServicoEmissor(empresa_id=ids[i], nome="Treinamento", descricao="Treinamento de equipe",
                                          ctribnac="080201", cnbs="122051900"))
            propria = db.scalar(select(Empresa).where(Empresa.escritorio_id == esc_id, Empresa.cnpj == CONTAB))
            if propria:
                propria.apelido = "Modelo Contabilidade"
            for nome, n in TOMADORES:
                db.add(Tomador(escritorio_id=esc_id, documento=cnpj(n), nome=nome, cep="70000000", cod_municipio="5300108",
                               municipio="Brasília", uf="DF", logradouro="Avenida Modelo", numero=str(n), bairro="Centro",
                               email=EMAIL_TOMADOR))
            e = db.get(Empresa, ids[0])
            e.captura_nfe = True
            db.add(NfeSync(empresa_id=e.id, ultimo_nsu=40, situacao="em_dia", ultima_consulta_em=AGORA - dt.timedelta(minutes=18),
                           proxima_consulta_em=AGORA + dt.timedelta(minutes=42)))
            for j in range(9):
                nome, n, uf = FORNECEDORES[j % len(FORNECEDORES)]
                d = AGORA - dt.timedelta(days=j * 3, hours=j + 1)
                v = round(random.uniform(320, 9400), 2)
                db.add(NfeEntrada(empresa_id=e.id, chave=f"53{d:%y%m}{cnpj(n)}55001{4100 + j * 37:09d}1{esc_id * 100 + j:08d}0",
                                  completa=j != 1, emitente_doc=cnpj(n), emitente_nome=nome, emitente_uf=uf,
                                  destinatario_doc=cnpj(101), numero=str(4100 + j * 37), serie="1", modelo="55",
                                  natureza="VENDA DE MERCADORIA", tipo_operacao="1", data_emissao=d, valor_total=v,
                                  valor_produtos=v, situacao="autorizada", manifestacao="210210",
                                  ciencia_em=d + dt.timedelta(hours=1)))
            db.commit()
            servicos = {i: db.scalar(select(ServicoEmissor.id).where(ServicoEmissor.empresa_id == ids[i])
                                     .order_by(ServicoEmissor.id)) for i in EMISSORAS}

        # Notas emitidas pelo Contask (Sefin simulada) e recorrentes, pelas rotas do sistema
        for j in range(14):
            i = EMISSORAS[j % len(EMISSORAS)]
            tn, td = TOMADORES[j % len(TOMADORES)]
            comp = mes_atras(j % 2).replace(day=min(5 + j, 28))
            corpo = {"empresa_id": ids[i], "servico_id": servicos[i], "competencia": comp.isoformat(),
                     "valor": f"{random.choice([890, 1250, 1800, 2400, 3150, 4600]):.2f}",
                     "tomador": {"documento": cnpj(td), "nome": tn}, "descricao": f"Serviços de {comp:%m/%Y}"}
            if j % 4 == 0:
                corpo.update(ret_irrf=f"{float(corpo['valor']) * .015:.2f}")
            r = c.post("/api/emissor/notas", json=corpo)
            assert r.status_code == 201 and r.json()["situacao"] == "autorizada", r.text
        for nome, dia, t, v, desc in (("Saúde ocupacional Horizonte", 5, 0, "2400.00", "Consultoria em saúde ocupacional {mes_anterior}"),
                                      ("Plano mensal Instituto", 10, 4, "1250.00", "Plano de atendimento {mes_anterior}"),
                                      ("Atendimento Condomínio", 20, 1, "890.00", "Atendimento aos funcionários {mes_anterior}")):
            tn, td = TOMADORES[t]
            r = c.post("/api/emissor/recorrentes", json={
                "empresa_id": ids[0], "nome": nome, "dia": dia, "competencia": "anterior", "email_enviar": False,
                "email_para": "", "dados": {"servico_id": servicos[0], "tomador": {"documento": cnpj(td), "nome": tn},
                                            "valor": v, "descricao": desc}})
            assert r.status_code == 201, r.text
        # Fechamento: os dois meses anteriores concluídos em parte das empresas
        for atras, quais in ((2, list(ids.values())), (1, [ids[i] for i in (0, 1, 2, 3, 4)])):
            r = c.post("/api/fechamento/concluir", json={"mes": f"{mes_atras(atras):%Y-%m}", "empresas": quais})
            assert r.status_code == 200, r.text

    print("Conta de demonstração criada.")
    print(f"  E-mail: {EMAIL}")
    print(f"  Senha:  {senha}")


if __name__ == "__main__":
    montar()
