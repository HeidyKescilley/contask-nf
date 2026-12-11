"""Emissão em lote por planilha (.xlsx): cada linha é uma nota da empresa selecionada.

Dois modelos:
- "cadastrado": a linha cita um serviço já cadastrado na empresa (a aba Serviços lista os disponíveis);
- "codigos": a linha traz os códigos do serviço (tributação nacional, NBS, municipal e IBS/CBS).

A leitura não envia nada à Sefin: transforma cada linha no mesmo corpo da tela de emissão (EmissaoIn), confere
com as mesmas regras (validacao.validar) e devolve o resumo. A emissão usa a rota de sempre, nota a nota.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Empresa, NotaEmitida, ServicoEmissor

TIPOS = ("cadastrado", "codigos")
MAX_LINHAS = 500
MAX_BYTES = 5 * 1024 * 1024
MARCA_EXEMPLO = "APAGUE ESTA LINHA"
TRIB_ISS = {"1": "1 - Operação tributável", "2": "2 - Imunidade", "3": "3 - Exportação de serviço",
            "4": "4 - Não incidência"}

# (chave, título da coluna, largura, ajuda)
_COMUNS_INICIO = [
    ("competencia", "Competência", 13, "dd/mm/aaaa. Em branco: a data de hoje."),
]
_SERVICO_CADASTRADO = [
    ("servico", "Serviço cadastrado", 42, "Escolha na lista (aba Serviços). Com um serviço só na empresa, pode deixar em branco."),
]
_SERVICO_CODIGOS = [
    ("ctribnac", "Código de tributação nacional", 16, "6 dígitos, ex.: 01.07.01 (LC 116)."),
    ("cnbs", "NBS", 14, "9 dígitos, ex.: 1.1502.10.00."),
    ("ctribmun", "Código municipal", 12, "Opcional. No DF (ISSNet) é obrigatório."),
    ("cindop", "cIndOp (IBS/CBS)", 12, "Obrigatório fora do Simples ou no DF. 6 dígitos."),
    ("cclasstrib", "cClassTrib (IBS/CBS)", 12, "Obrigatório fora do Simples ou no DF. 6 dígitos."),
]
_COMUNS_FIM = [
    ("descricao", "Descrição do serviço", 46, "Em branco: a descrição do serviço cadastrado."),
    ("valor", "Valor do serviço", 14, "Obrigatório. Ex.: 1500,00"),
    ("desconto", "Desconto incondicionado", 13, "Opcional."),
    ("tomador_doc", "Tomador CPF/CNPJ", 20, "Em branco (e sem nome): nota sem tomador. CNPJ sem nome: dados da Receita."),
    ("tomador_nome", "Tomador nome", 36, "Obrigatório para CPF ainda não cadastrado."),
    ("tomador_email", "Tomador e-mail", 28, "Opcional."),
    ("cep", "CEP", 11, "Endereço opcional; se informar, preencha CEP, logradouro, número, bairro, município e UF."),
    ("logradouro", "Logradouro", 30, ""),
    ("numero", "Número", 9, ""),
    ("complemento", "Complemento", 16, ""),
    ("bairro", "Bairro", 18, ""),
    ("municipio", "Município", 22, "Nome do município, ex.: Brasília."),
    ("uf", "UF", 6, "Sigla, ex.: DF."),
    ("iss_retido", "ISS retido", 10, "Sim ou Não (em branco: Não). Exige o endereço do tomador."),
    ("aliquota_iss", "Alíquota ISS (%)", 11, "Só Simples Nacional com ISS retido: alíquota efetiva."),
    ("tributacao_iss", "Tributação do ISSQN", 24, "Em branco: automática (99.xx.xx = não incidência; os demais, tributável)."),
    ("ret_pis", "Retenção PIS", 11, "Valores retidos em R$. Em branco: zero."),
    ("ret_cofins", "Retenção COFINS", 11, ""),
    ("ret_csll", "Retenção CSLL", 11, ""),
    ("ret_irrf", "Retenção IRRF", 11, ""),
    ("ret_cp", "Retenção INSS", 11, ""),
    ("local_municipio", "Local da prestação (município)", 22, "Em branco: o município da empresa."),
    ("local_uf", "Local da prestação (UF)", 10, ""),
    ("info", "Informações complementares", 40, "Opcional (até 2.000 caracteres)."),
]


def colunas(tipo: str) -> list[tuple[str, str, int, str]]:
    meio = _SERVICO_CADASTRADO if tipo == "cadastrado" else _SERVICO_CODIGOS
    return _COMUNS_INICIO + meio + _COMUNS_FIM


def _norm(v) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


_TITULOS = {_norm(t): k for tipo in TIPOS for k, t, _, _ in colunas(tipo)}


def rotulo_servico(s: ServicoEmissor) -> str:
    from app.emissor.tabelas import formatar_ctribnac
    return f"{s.id} - {s.descricao[:60]} ({formatar_ctribnac(s.ctribnac)})"


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------

def modelo(db: Session, e: Empresa, tipo: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    servicos = list(db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == e.id, ServicoEmissor.ativo.is_(True))
                               .order_by(ServicoEmissor.descricao)))
    cols = colunas(tipo)
    wb = Workbook()
    ws = wb.active
    ws.title = "Notas"
    ws.append([t for _, t, _, _ in cols])
    cab = PatternFill("solid", fgColor="1F3A5F")
    for i, (chave, _, larg, ajuda) in enumerate(cols, start=1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = cab
        c.alignment = Alignment(wrap_text=True, vertical="center")
        if ajuda:
            c.comment = Comment(ajuda, "Contask NF")
        ws.column_dimensions[c.column_letter].width = larg
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"
    idx = {k: i for i, (k, _, _, _) in enumerate(cols, start=1)}

    def letra(k: str) -> str:
        return ws.cell(row=1, column=idx[k]).column_letter

    # Exemplos (a leitura recusa as linhas marcadas, para não virarem nota por engano)
    s0 = servicos[0] if servicos else None
    exemplos = [
        {"competencia": None, "descricao": f"Serviço prestado - {MARCA_EXEMPLO}", "valor": 1500, "tomador_doc": "00.000.000/0001-91",
         "tomador_nome": f"EXEMPLO TOMADOR LTDA - {MARCA_EXEMPLO}", "tomador_email": "financeiro@exemplo.com.br",
         "iss_retido": "Não"},
        {"competencia": date.today().replace(day=1), "descricao": f"Consultoria do mês - {MARCA_EXEMPLO}", "valor": 2350.5,
         "desconto": 50, "tomador_doc": "000.000.001-91", "tomador_nome": f"EXEMPLO PESSOA FÍSICA - {MARCA_EXEMPLO}",
         "cep": "70040-010", "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul", "municipio": "Brasília",
         "uf": "DF", "iss_retido": "Sim", "ret_irrf": 35.26},
    ]
    for ex in exemplos:
        if tipo == "cadastrado":
            ex["servico"] = rotulo_servico(s0) if s0 else "1 - Nome do serviço cadastrado"
        else:
            ex.update(ctribnac=s0.ctribnac if s0 else "010701", cnbs=s0.cnbs if s0 else "115021000",
                      ctribmun=(s0.ctribmun or "") if s0 else "", cindop=(s0.cindop or "") if s0 else "",
                      cclasstrib=(s0.cclasstrib or "") if s0 else "")
        ws.append([ex.get(k) for k, _, _, _ in cols])
    aviso = PatternFill("solid", fgColor="FFF4CC")
    for linha in ws.iter_rows(min_row=2, max_row=1 + len(exemplos)):
        for c in linha:
            c.fill = aviso
    ultima = MAX_LINHAS + 1
    for k in ("competencia",):
        for r in range(2, ultima + 1):
            ws[f"{letra(k)}{r}"].number_format = "DD/MM/YYYY"
    for k in ("valor", "desconto", "ret_pis", "ret_cofins", "ret_csll", "ret_irrf", "ret_cp"):
        for r in range(2, ultima + 1):
            ws[f"{letra(k)}{r}"].number_format = "#,##0.00"
    for k in ("tomador_doc", "cep") + (("ctribnac", "cnbs", "ctribmun", "cindop", "cclasstrib") if tipo == "codigos" else ()):
        for r in range(2, ultima + 1):
            ws[f"{letra(k)}{r}"].number_format = "@"  # texto: o Excel não apaga zeros à esquerda

    def lista(k: str, opcoes: str) -> None:
        dv = DataValidation(type="list", formula1=opcoes, allow_blank=True, showErrorMessage=True,
                            errorTitle="Valor inválido", error="Escolha um valor da lista.")
        ws.add_data_validation(dv)
        dv.add(f"{letra(k)}2:{letra(k)}{ultima}")

    lista("iss_retido", '"Sim,Não"')
    lista("tributacao_iss", '"' + ",".join(TRIB_ISS.values()) + '"')

    # Aba Serviços (modelo com serviço cadastrado): a lista do campo vem dela
    if tipo == "cadastrado":
        from app.emissor.tabelas import formatar_ctribnac, formatar_nbs
        sv = wb.create_sheet("Serviços")
        sv.append(["Escolha (copie para a coluna Serviço cadastrado)", "Descrição", "Código nacional", "NBS", "Código municipal"])
        for c in sv[1]:
            c.font = Font(bold=True)
        for s in servicos:
            sv.append([rotulo_servico(s), s.descricao, formatar_ctribnac(s.ctribnac), formatar_nbs(s.cnbs), s.ctribmun or ""])
        for col, w in zip("ABCDE", (60, 50, 16, 16, 16)):
            sv.column_dimensions[col].width = w
        if servicos:
            lista("servico", f"'Serviços'!$A$2:$A${len(servicos) + 1}")

    inst = wb.create_sheet("Instruções")
    textos = [
        f"Emissão em lote de NFS-e - {e.razao_social} (CNPJ {e.cnpj})",
        "",
        "Cada linha da aba Notas é uma nota. Apague as duas linhas amarelas de exemplo antes de importar.",
        "Competência: dd/mm/aaaa. Em branco, a nota sai com a data de hoje.",
        ("Serviço: escolha um serviço cadastrado na coluna Serviço cadastrado (a lista está na aba Serviços). "
         "Os códigos vêm do cadastro." if tipo == "cadastrado" else
         "Serviço: informe os códigos em cada linha (tributação nacional e NBS; código municipal e IBS/CBS quando a "
         "empresa exige)."),
        "Tomador: CNPJ sem nome busca os dados na Receita; CPF novo precisa do nome. Sem documento e sem nome: nota sem tomador.",
        "Endereço do tomador: opcional, mas obrigatório com ISS retido. Use o nome do município e a UF.",
        "Valores: use vírgula para os centavos (1500,00). Retenções em R$; em branco, zero.",
        "Depois de importar, o Contask NF confere todas as linhas e mostra o resumo. Nada é emitido antes da sua confirmação.",
        "Tomador no exterior, obra, evento e imóvel: emita pela tela Emitir nota.",
        f"Até {MAX_LINHAS} notas por planilha.",
    ]
    for t in textos:
        inst.append([t])
    inst["A1"].font = Font(bold=True, size=13)
    inst.column_dimensions["A"].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------

class ErroLinha(ValueError):
    pass


def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _decimal(v, campo: str) -> Decimal | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return Decimal(str(round(v, 2))).quantize(Decimal("0.01"))
    s = re.sub(r"[R$\s]", "", str(v))
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ErroLinha(f"{campo}: valor inválido ({v}). Use o formato 1.234,56.") from None


def competencia(v, hoje: date) -> date:
    """Data da competência; em branco, hoje. Aceita data do Excel, dd/mm/aaaa, mm/aaaa e aaaa-mm-dd."""
    if v is None or v == "":
        return hoje
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _texto(v)
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})/(\d{4})", s)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1)
    raise ErroLinha(f"Competência inválida ({s}): use dd/mm/aaaa.")


def _documento(v) -> str:
    d = re.sub(r"\D", "", _texto(v))
    if not d:
        return ""
    if len(d) <= 11:
        return d.zfill(11)  # o Excel apaga zeros à esquerda de número
    return d.zfill(14)


def _sim(v) -> bool:
    return _norm(v) in ("sim", "s", "x", "1", "true", "verdadeiro", "yes")


def ler(conteudo: bytes) -> tuple[str, list[tuple[int, dict]]]:
    """Linhas preenchidas da aba Notas: (tipo do modelo, [(número da linha, {chave: valor})])."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(conteudo), data_only=True, read_only=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "Não foi possível abrir a planilha. Envie o arquivo .xlsx baixado do Contask NF.") from None
    ws = wb["Notas"] if "Notas" in wb.sheetnames else wb.worksheets[0]
    linhas = ws.iter_rows(values_only=True)
    cab = next(linhas, None) or ()
    chaves = [_TITULOS.get(_norm(t)) for t in cab]
    if "valor" not in chaves:
        raise HTTPException(422, "A planilha não tem a coluna Valor do serviço. Use um dos modelos do Contask NF.")
    tipo = "codigos" if "ctribnac" in chaves else "cadastrado"
    saida = []
    for n, valores in enumerate(linhas, start=2):
        d = {k: v for k, v in zip(chaves, valores) if k and v not in (None, "")}
        if not d:
            continue
        saida.append((n, d))
        if len(saida) > MAX_LINHAS:
            raise HTTPException(422, f"A planilha tem mais de {MAX_LINHAS} notas. Divida em planilhas menores.")
    wb.close()
    if not saida:
        raise HTTPException(422, "A planilha não tem nenhuma nota preenchida.")
    return tipo, saida


# ---------------------------------------------------------------------------
# Conferência
# ---------------------------------------------------------------------------

def _servico_da_linha(d: dict, servicos: list[ServicoEmissor]) -> ServicoEmissor:
    txt = _texto(d.get("servico"))
    if not txt:
        if len(servicos) == 1:
            return servicos[0]
        raise ErroLinha("Escolha o serviço cadastrado (a lista está na aba Serviços)." if servicos
                        else "A empresa não tem serviço cadastrado: cadastre um ou use o modelo com códigos.")
    m = re.match(r"^\s*(\d+)\s*(-|$)", txt)
    if m:
        s = next((s for s in servicos if s.id == int(m.group(1))), None)
        if s is not None:
            return s
    s = next((s for s in servicos if _norm(s.descricao) == _norm(txt)), None)
    if s is None:
        raise ErroLinha(f"Serviço não encontrado entre os cadastrados da empresa: {txt[:60]}.")
    return s


def _municipio(nome, uf, campo: str) -> str | None:
    from app.core import ibge
    nome, uf = _texto(nome), _texto(uf).upper()
    if not nome and not uf:
        return None
    if len(re.sub(r"\D", "", nome)) == 7:
        return re.sub(r"\D", "", nome)
    if not nome or len(uf) != 2:
        raise ErroLinha(f"{campo}: informe o nome do município e a UF.")
    cod = ibge.codigo(uf, nome)
    if not cod:
        raise ErroLinha(f"{campo}: município {nome}/{uf} não encontrado no IBGE.")
    return cod


def _corpo(db: Session, esc: int, e: Empresa, tipo: str, d: dict, servicos: list[ServicoEmissor], hoje: date,
           tomadores: dict) -> tuple[dict, ServicoEmissor | None]:
    from app.api.publica import EnderecoApiIn, TomadorApiIn, _tomador
    for k in ("descricao", "tomador_nome"):
        if MARCA_EXEMPLO.lower() in _texto(d.get(k)).lower():
            raise ErroLinha("Linha de exemplo do modelo: apague-a antes de importar.")
    valor = _decimal(d.get("valor"), "Valor do serviço")
    if valor is None or valor <= 0:
        raise ErroLinha("Informe o valor do serviço.")
    corpo: dict = {"empresa_id": e.id, "competencia": competencia(d.get("competencia"), hoje).isoformat(),
                   "valor": str(valor), "desconto": str(_decimal(d.get("desconto"), "Desconto") or Decimal("0")),
                   "salvar_tomador": True, "texto_simples": True, "texto_procon": True, "texto_fixo": True}
    s = None
    if tipo == "cadastrado":
        s = _servico_da_linha(d, servicos)
        corpo["servico_id"] = s.id
    else:
        cod = {k: re.sub(r"\D", "", _texto(d.get(k))) or None for k in ("ctribnac", "cnbs", "ctribmun", "cindop", "cclasstrib")}
        if not cod["ctribnac"] or not cod["cnbs"]:
            raise ErroLinha("Informe o código de tributação nacional e o NBS.")
        cod["ctribnac"] = cod["ctribnac"].zfill(6)
        corpo["servico"] = cod
        corpo["cindop"], corpo["cclasstrib"] = cod["cindop"], cod["cclasstrib"]
    desc = _texto(d.get("descricao"))
    if not desc and s is None:
        raise ErroLinha("Informe a descrição do serviço.")
    corpo["descricao"] = desc or None
    # Tomador
    doc, nome = _documento(d.get("tomador_doc")), _texto(d.get("tomador_nome"))
    if doc or nome:
        if not doc:
            raise ErroLinha("Informe o CPF ou CNPJ do tomador (ou deixe nome e documento em branco para nota sem tomador).")
        mun = _municipio(d.get("municipio"), d.get("uf"), "Endereço do tomador")
        end = None
        if any(_texto(d.get(k)) for k in ("cep", "logradouro", "numero", "bairro")) or mun:
            end = EnderecoApiIn(cep=_texto(d.get("cep")) or None, codigo_municipio=mun,
                                logradouro=_texto(d.get("logradouro")) or None, numero=_texto(d.get("numero")) or None,
                                complemento=_texto(d.get("complemento")) or None, bairro=_texto(d.get("bairro")) or None)
        chave = (doc, nome, end.model_dump_json() if end else "", _texto(d.get("tomador_email")))
        if chave not in tomadores:  # CNPJ repetido na planilha consulta a Receita uma vez só
            try:
                t = _tomador(db, esc, TomadorApiIn(documento=doc, nome=nome or None,
                                                   email=_texto(d.get("tomador_email")) or None, endereco=end))
            except HTTPException as ex:
                raise ErroLinha(str(ex.detail)) from None
            tomadores[chave] = t.model_dump(mode="json") if t is not None else None
        corpo["tomador"] = tomadores[chave]
    else:
        corpo["tomador"] = None
    corpo["iss_retido"] = _sim(d.get("iss_retido"))
    aliq = _decimal(d.get("aliquota_iss"), "Alíquota do ISS")
    corpo["aliquota_iss"] = str(aliq) if aliq else None
    trib = _texto(d.get("tributacao_iss"))[:1]
    if trib and trib not in TRIB_ISS:
        raise ErroLinha("Tributação do ISSQN: escolha 1, 2, 3 ou 4 na lista.")
    corpo["tributacao_iss"] = trib or None
    for k, nome_ret in (("ret_pis", "PIS"), ("ret_cofins", "COFINS"), ("ret_csll", "CSLL"), ("ret_irrf", "IRRF"),
                        ("ret_cp", "INSS")):
        corpo[k] = str(_decimal(d.get(k), f"Retenção {nome_ret}") or Decimal("0"))
    corpo["cod_municipio_prestacao"] = _municipio(d.get("local_municipio"), d.get("local_uf"), "Local da prestação")
    info = _texto(d.get("info"))
    if len(info) > 2000:
        raise ErroLinha("Informações complementares: até 2.000 caracteres.")
    corpo["info_complementar"] = info or None
    return corpo, s


def analisar(db: Session, esc: int, e: Empresa, conteudo: bytes) -> dict:
    from app.api.emissor import EmissaoIn, _entrada
    from app.core.config import config
    from app.core.escritorios import em_teste, emissoes_do_escritorio
    from app.emissor import motor, validacao
    from app.emissor.envio_mensal import hoje as hoje_br
    from app.emissor.tabelas import formatar_ctribnac

    tipo, linhas = ler(conteudo)
    hoje = hoje_br()
    servicos = list(db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == e.id, ServicoEmissor.ativo.is_(True))))
    tomadores: dict = {}
    vistas: dict[tuple, int] = {}
    saida = []
    ambiente_lote = None
    for n, d in linhas:
        item = {"linha": n, "situacao": "ok", "problemas": [], "alertas": [], "corpo": None,
                "competencia": None, "tomador": None, "tomador_doc": None, "servico": None, "valor": 0.0,
                "desconto": 0.0, "retencoes": 0.0, "iss_retido": False, "liquido": 0.0}
        try:
            corpo, s = _corpo(db, esc, e, tipo, d, servicos, hoje, tomadores)
            ent = _entrada(EmissaoIn(**corpo))
        except ErroLinha as ex:
            item["problemas"].append(str(ex))
        except HTTPException as ex:
            item["problemas"].append(str(ex.detail))
        except ValueError as ex:  # pydantic
            item["problemas"].append(_erro_pydantic(ex))
        else:
            res = validacao.validar(db, esc, ent, consultar_municipio=False)
            ambiente_lote = ambiente_lote or res.get("ambiente")
            for i in res["itens"]:
                if i["situacao"] == "erro" and i["id"] != "teste":  # o teste grátis vale para o lote inteiro
                    item["problemas"].append(i["detalhe"])
                elif i["situacao"] == "alerta":
                    item["alertas"].append(i["detalhe"])
            t = corpo.get("tomador") or {}
            ret = sum(Decimal(corpo[k]) for k in ("ret_pis", "ret_cofins", "ret_csll", "ret_irrf", "ret_cp"))
            valor, desconto = Decimal(corpo["valor"]), Decimal(corpo["desconto"])
            codigo = s.ctribnac if s is not None else corpo["servico"]["ctribnac"]
            item.update(corpo=corpo, competencia=corpo["competencia"], tomador=t.get("nome"), tomador_doc=t.get("documento"),
                        servico=f"{formatar_ctribnac(codigo)} {s.descricao if s is not None else ''}".strip(),
                        valor=float(valor), desconto=float(desconto), retencoes=float(ret),
                        iss_retido=bool(corpo["iss_retido"]), liquido=float(valor - desconto - ret))
            # Repetida na planilha ou já emitida (mesmo tomador, valor e competência)
            chave = (t.get("documento"), corpo["valor"], corpo["competencia"])
            if chave in vistas:
                item["alertas"].append(f"Igual à linha {vistas[chave]} (mesmo tomador, valor e competência).")
            else:
                vistas[chave] = n
            if t.get("documento") and _ja_emitida(db, e.id, t["documento"], valor, date.fromisoformat(corpo["competencia"])):
                item["alertas"].append("Já existe nota autorizada para este tomador com o mesmo valor e competência.")
        if item["problemas"]:
            item["situacao"], item["corpo"] = "erro", None
        elif item["alertas"]:
            item["situacao"] = "alerta"
        saida.append(item)

    validas = [i for i in saida if i["situacao"] != "erro"]
    avisos = []
    if em_teste(db, esc):
        restam = max(0, config().teste_max_emissoes - emissoes_do_escritorio(db, esc))
        if len(validas) > restam:
            avisos.append(f"No teste grátis {'resta' if restam == 1 else 'restam'} {restam} emissão(ões): "
                          f"só {'a primeira nota' if restam == 1 else f'as {restam} primeiras notas'} do lote "
                          "poderá(ão) ser emitida(s)." if restam else "A emissão do teste grátis já foi usada.")
    from app.models import EmissorEmpresa
    cfg = db.get(EmissorEmpresa, e.id)
    amb = ambiente_lote or (motor.ambiente(cfg) if cfg else None)
    soma = lambda k: round(sum(i[k] for i in validas), 2)  # noqa: E731
    competencias = sorted({i["competencia"] for i in validas})
    return {
        "tipo": tipo, "ambiente": amb, "avisos": avisos, "linhas": saida,
        "resumo": {
            "total": len(saida), "validas": len(validas), "com_erro": len(saida) - len(validas),
            "com_alerta": sum(1 for i in saida if i["situacao"] == "alerta"),
            "valor": soma("valor"), "desconto": soma("desconto"), "retencoes": soma("retencoes"),
            "liquido": soma("liquido"), "iss_retido": sum(1 for i in validas if i["iss_retido"]),
            "tomadores": len({i["tomador_doc"] or "" for i in validas}),
            "sem_tomador": sum(1 for i in validas if not i["tomador_doc"]),
            "competencias": competencias,
        },
    }


def _ja_emitida(db: Session, empresa_id: int, doc: str, valor: Decimal, comp: date) -> bool:
    return bool(db.scalar(select(func.count()).select_from(NotaEmitida).where(
        NotaEmitida.empresa_id == empresa_id, NotaEmitida.situacao == "autorizada", NotaEmitida.competencia == comp,
        NotaEmitida.valor_servico == valor, func.json_extract(NotaEmitida.tomador, "$.documento") == doc)))


def _erro_pydantic(ex: ValueError) -> str:
    erros = getattr(ex, "errors", None)
    if callable(erros):
        try:
            e0 = erros()[0]
            campo = ".".join(str(x) for x in e0.get("loc", ()))
            return f"Dado inválido em {campo}: {e0.get('msg')}"
        except Exception:  # noqa: BLE001
            pass
    return f"Dados inválidos: {ex}"
