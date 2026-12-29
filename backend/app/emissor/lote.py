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
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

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
    ("tomador_doc", "Tomador CPF/CNPJ", 20, "Em branco (e sem nome): nota sem tomador. Com CNPJ, o resto do tomador "
                                           "(nome, endereço, e-mail) vem da Receita quando fica em branco."),
    ("tomador_nome", "Tomador nome", 36, "CNPJ: opcional (vem da Receita). CPF ainda não cadastrado: obrigatório."),
    ("tomador_email", "Tomador e-mail", 28, "Opcional."),
    ("cep", "CEP", 11, "Endereço opcional (CNPJ: vem da Receita). Com o CEP, rua, bairro e município são completados sozinhos."),
    ("logradouro", "Logradouro", 30, ""),
    ("numero", "Número", 9, ""),
    ("complemento", "Complemento", 16, ""),
    ("bairro", "Bairro", 18, ""),
    ("municipio", "Município", 22, "Nome do município, ex.: Brasília (com o CEP, pode deixar em branco)."),
    ("uf", "UF", 6, "Sigla, ex.: DF."),
    ("iss_retido", "ISS retido", 10, "Sim ou Não (em branco: Não). Exige o endereço do tomador."),
    ("aliquota_iss", "Alíquota ISS (%)", 11, "Só Simples Nacional com ISS retido: alíquota efetiva."),
    ("tributacao_iss", "Tributação do ISSQN", 24, "Em branco: automática (99.xx.xx = não incidência; os demais, tributável)."),
    ("aliq_pis", "PIS retido (%)", 11, "Alíquota sobre o valor do serviço, ex.: 0,65. O valor em R$ é calculado. Em branco: sem retenção."),
    ("aliq_cofins", "COFINS retido (%)", 11, "Ex.: 3."),
    ("aliq_csll", "CSLL retido (%)", 11, "Ex.: 1."),
    ("aliq_irrf", "IRRF retido (%)", 11, "Ex.: 1,5."),
    ("aliq_cp", "INSS retido (%)", 11, "Ex.: 11."),
    ("local_municipio", "Local da prestação (município)", 22, "Em branco: o município da empresa."),
    ("local_uf", "Local da prestação (UF)", 10, ""),
    ("info", "Informações complementares", 40, "Opcional (até 2.000 caracteres)."),
]


def _endereco_cols(g: str, nome: str) -> list[tuple[str, str, int, str]]:
    return [
        (f"{g}_cep", f"{nome}: CEP", 11, f"Endereço {('da ' if g == 'obra' else 'do ') + nome.lower()}. Com o CEP, rua, "
                                         "bairro e município são completados sozinhos; o número é obrigatório."),
        (f"{g}_logradouro", f"{nome}: logradouro", 26, ""),
        (f"{g}_numero", f"{nome}: número", 9, ""),
        (f"{g}_complemento", f"{nome}: complemento", 14, ""),
        (f"{g}_bairro", f"{nome}: bairro", 16, ""),
        (f"{g}_municipio", f"{nome}: município", 18, ""),
        (f"{g}_uf", f"{nome}: UF", 7, ""),
    ]


# Grupos que o código do serviço exige (ver emissor.especiais): só aparecem quando algum serviço pede
GRUPOS_COLUNAS = {
    "obra": [("obra_cno", "Obra: CNO", 18, "Construção civil: CNO, CIB ou o endereço da obra."),
             ("obra_cib", "Obra: CIB", 12, "Cadastro Imobiliário Brasileiro (8 caracteres)."),
             ("obra_inscricao", "Obra: inscrição imobiliária", 16, "Opcional.")] + _endereco_cols("obra", "Obra"),
    "evento": [("evento_nome", "Evento: nome", 26, "Item 12 e 17.10: nome, datas e a identificação do município ou o endereço."),
               ("evento_inicio", "Evento: início", 12, "dd/mm/aaaa."),
               ("evento_fim", "Evento: fim", 12, "dd/mm/aaaa."),
               ("evento_identificacao", "Evento: identificação", 16, "Dada pelo município (opcional se houver endereço).")]
              + _endereco_cols("evento", "Evento"),
    "imovel": [("imovel_cib", "Imóvel: CIB", 12, "Locação e outras operações com imóvel: CIB ou o endereço do imóvel."),
               ("imovel_inscricao", "Imóvel: inscrição imobiliária", 16, "Opcional.")] + _endereco_cols("imovel", "Imóvel"),
    # Itens 7.02 e 7.05: materiais fornecidos pelo prestador saem da base do ISS (só o valor total na planilha)
    "materiais": [("materiais_valor", "Materiais (fora da base do ISS)", 18, "Itens 7.02 e 7.05: valor dos materiais "
                   "fornecidos pelo prestador, em R$. Sai só da base do ISS. Deixe em branco se não houver.")],
    # Só fora do Simples ou no ISSNet do DF (grupo IBS/CBS)
    "operacao": [("operacao_tipo", "Tipo da operação (IBS/CBS)", 26, "Obrigatório nos serviços 10.05, 15.09, 17.12 e 25.05 e "
                  "em compra de governo: escolha na lista. Nos demais, deixe em branco."),
                 ("operacao_ente", "Compra de governo: ente", 18, "Só quando o tomador é órgão público, autarquia ou fundação pública."),
                 ("operacao_notas", "Notas de referência (chaves)", 54, "Só nos tipos 2 e 3: a chave da NFS-e anterior (50 dígitos). "
                  "Mais de uma: separe com ponto e vírgula.")],
}


def colunas(tipo: str, grupos: list[str] | tuple[str, ...] = ()) -> list[tuple[str, str, int, str]]:
    meio = _SERVICO_CADASTRADO if tipo == "cadastrado" else _SERVICO_CODIGOS
    extra = [c for g in GRUPOS_COLUNAS if g in grupos for c in GRUPOS_COLUNAS[g]]
    return _COMUNS_INICIO + meio + _COMUNS_FIM + extra


# O Excel limita a lista a 255 caracteres e separa por vírgula
TIPOS_OPERACAO_CURTOS = {"1": "1 - Serviço agora e pagamento depois", "2": "2 - Pagamento agora e serviço antes",
                         "3": "3 - Serviço agora e pagamento antes", "4": "4 - Pagamento agora e serviço depois",
                         "5": "5 - Serviço e pagamento juntos"}


def leva_ibscbs(db: Session, e: Empresa) -> bool:
    """O grupo IBS/CBS vai na nota desta empresa (fora do Simples ou ISSNet do DF)."""
    from app.emissor.motor import SEM_HOMOLOGACAO, canal
    from app.models import EmissorEmpresa
    cfg = db.get(EmissorEmpresa, e.id)
    return cfg is not None and (cfg.op_simples == "1" or canal(cfg) in SEM_HOMOLOGACAO)


def grupos_da_empresa(servicos: list[ServicoEmissor]) -> list[str]:
    from app.emissor import especiais
    pedidos = {g for s in servicos for g in especiais.grupos(s.ctribnac, s.cindop)}
    if any(especiais.aceita_materiais(s.ctribnac) for s in servicos):
        pedidos.add("materiais")
    return [g for g in (*especiais.GRUPOS, "materiais") if g in pedidos]


def _norm(v) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


_TITULOS = {_norm(t): k for tipo in TIPOS for k, t, _, _ in colunas(tipo, tuple(GRUPOS_COLUNAS))}
# Modelos baixados antes de 22/12/2026 traziam as retenções em R$: continuam aceitos
RETENCOES = (("pis", "PIS"), ("cofins", "COFINS"), ("csll", "CSLL"), ("irrf", "IRRF"), ("cp", "INSS"))
_TITULOS.update({_norm(f"Retenção {nome}"): f"ret_{k}" for k, nome in RETENCOES})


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
    # Com serviço cadastrado: só os grupos que algum serviço da empresa pede; com códigos: todos, opcionais
    grupos = grupos_da_empresa(servicos) if tipo == "cadastrado" else list(GRUPOS_COLUNAS)
    if tipo == "cadastrado" and leva_ibscbs(db, e):
        grupos.append("operacao")
    cols = colunas(tipo, grupos)
    wb = Workbook()
    ws = wb.active
    ws.title = "Notas"
    ws.append([t for _, t, _, _ in cols])
    cab = PatternFill("solid", fgColor="1F3A5F")
    cab_grupo = PatternFill("solid", fgColor="5B3A8C")
    for i, (chave, _, larg, ajuda) in enumerate(cols, start=1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = cab_grupo if chave.split("_")[0] in GRUPOS_COLUNAS else cab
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
        # Tomador PJ: só o CNPJ (nome, endereço e e-mail vêm da Receita)
        {"competencia": None, "descricao": f"Serviço prestado - {MARCA_EXEMPLO}", "valor": 1500,
         "tomador_doc": "00.000.000/0001-91", "iss_retido": "Não"},
        {"competencia": date.today().replace(day=1), "descricao": f"Consultoria do mês - {MARCA_EXEMPLO}", "valor": 2350.5,
         "desconto": 50, "tomador_doc": "000.000.001-91", "tomador_nome": f"EXEMPLO PESSOA FÍSICA - {MARCA_EXEMPLO}",
         "cep": "70040-010", "numero": "10", "iss_retido": "Sim", "ret_irrf": 35.26},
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
    for k in ("competencia",) + (("evento_inicio", "evento_fim") if "evento" in grupos else ()):
        for r in range(2, ultima + 1):
            ws[f"{letra(k)}{r}"].number_format = "DD/MM/YYYY"
    for k in ("valor", "desconto"):
        for r in range(2, ultima + 1):
            ws[f"{letra(k)}{r}"].number_format = "#,##0.00"
    for k in ("aliq_pis", "aliq_cofins", "aliq_csll", "aliq_irrf", "aliq_cp"):
        for r in range(2, ultima + 1):
            ws[f"{letra(k)}{r}"].number_format = "0.00##"
    for k in (("tomador_doc", "cep") + tuple(f"{g}_cep" for g in grupos if g not in ("operacao", "materiais"))
              + (("operacao_notas",) if "operacao" in grupos else ())
              + (("ctribnac", "cnbs", "ctribmun", "cindop", "cclasstrib") if tipo == "codigos" else ())):
        for r in range(2, ultima + 1):
            ws[f"{letra(k)}{r}"].number_format = "@"  # texto: o Excel não apaga zeros à esquerda

    def lista(k: str, opcoes: str) -> None:
        dv = DataValidation(type="list", formula1=opcoes, allow_blank=True, showErrorMessage=True,
                            errorTitle="Valor inválido", error="Escolha um valor da lista.")
        ws.add_data_validation(dv)
        dv.add(f"{letra(k)}2:{letra(k)}{ultima}")

    lista("iss_retido", '"Sim,Não"')
    if "operacao" in grupos:
        from app.emissor.especiais import ENTES_GOVERNAMENTAIS
        lista("operacao_tipo", '"' + ",".join(TIPOS_OPERACAO_CURTOS.values()) + '"')
        lista("operacao_ente", '"' + ",".join(f"{k} - {v}" for k, v in ENTES_GOVERNAMENTAIS.items()) + '"')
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
        "Tomador pessoa jurídica: basta o CNPJ. Nome, endereço e e-mail em branco vêm da Receita (o que for preenchido vale).",
        "Tomador pessoa física: CPF e nome (o endereço é obrigatório com ISS retido). Sem documento e sem nome: nota sem tomador.",
        "Endereços: com o CEP, rua, bairro e município são completados sozinhos; informe o número.",
        "Valores: use vírgula para os centavos (1500,00). Retenções em R$; em branco, zero.",
        "Depois de importar, o Contask NF confere todas as linhas e mostra o resumo. Nada é emitido antes da sua confirmação.",
        ("Colunas roxas (obra, evento, imóvel): só para os serviços que exigem esses dados (construção civil; item 12 e "
         "17.10; locação e outras operações com imóvel). Nos demais, deixe em branco."
         if grupos else "Tomador no exterior: emita pela tela Emitir nota."),
        "Tomador no exterior: emita pela tela Emitir nota." if grupos else "",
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


def _aliquota(v, campo: str) -> Decimal | None:
    """Alíquota em %: "1,5", "1,5%" ou 1.5 (a célula com formato % do Excel já vem convertida por ler())."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        a = Decimal(str(v))
    else:
        s = re.sub(r"[%\s]", "", str(v))
        if not s:
            return None
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        try:
            a = Decimal(s)
        except InvalidOperation:
            raise ErroLinha(f"{campo}: alíquota inválida ({v}). Use o percentual, ex.: 1,5.") from None
    if a < 0 or a > 100:
        raise ErroLinha(f"{campo}: a alíquota deve ficar entre 0 e 100 ({v}).")
    return a if a else None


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


def _valor_celula(chave: str, c):
    """Valor da célula; alíquota digitada como "1,5%" no Excel vira 0,015 com formato %: volta para 1,5."""
    v = c.value
    if chave.startswith("aliq_") and isinstance(v, (int, float)) and "%" in (getattr(c, "number_format", "") or ""):
        return float(Decimal(str(v)) * 100)
    return v


def ler(conteudo: bytes) -> tuple[str, list[tuple[int, dict]]]:
    """Linhas preenchidas da aba Notas: (tipo do modelo, [(número da linha, {chave: valor})])."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(conteudo), data_only=True, read_only=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "Não foi possível abrir a planilha. Envie o arquivo .xlsx baixado do Contask NF.") from None
    ws = wb["Notas"] if "Notas" in wb.sheetnames else wb.worksheets[0]
    linhas = ws.iter_rows()
    cab = [c.value for c in (next(linhas, None) or ())]
    chaves = [_TITULOS.get(_norm(t)) for t in cab]
    if "valor" not in chaves:
        raise HTTPException(422, "A planilha não tem a coluna Valor do serviço. Use um dos modelos do Contask NF.")
    tipo = "codigos" if "ctribnac" in chaves else "cadastrado"
    saida = []
    for n, celulas in enumerate(linhas, start=2):
        d = {k: _valor_celula(k, c) for k, c in zip(chaves, celulas) if k and c.value not in (None, "")}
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


def _endereco(d: dict, prefixo: str, campo: str, completo: bool = False) -> dict | None:
    """Endereço da linha; com o CEP, rua, bairro e município em branco vêm da BrasilAPI.
    completo: obra, evento e imóvel exigem CEP, logradouro, número e bairro."""
    from app.core import brasilapi
    v = {k: _texto(d.get(f"{prefixo}{k}")) for k in ("cep", "logradouro", "numero", "complemento", "bairro", "municipio", "uf")}
    if not any(v[k] for k in ("cep", "logradouro", "numero", "bairro", "municipio")):
        return None
    cep = re.sub(r"\D", "", v["cep"]).zfill(8) if v["cep"] else ""
    if cep and not (v["logradouro"] and v["bairro"] and v["municipio"]):
        achado = brasilapi.consultar_cep(cep) or {}
        for k in ("logradouro", "bairro", "municipio", "uf"):
            if not v[k] and achado.get(k):
                v[k] = achado[k]
    mun = _municipio(v["municipio"], v["uf"], campo)
    falta = [n for n, k in (("CEP", cep), ("logradouro", v["logradouro"]), ("número", v["numero"]),
                            ("bairro", v["bairro"]), ("município", mun)) if not k]
    if falta and (completo or len(falta) < 5):
        raise ErroLinha(f"{campo}: informe {', '.join(falta)}" + (" (o CEP completa rua, bairro e município)." if cep else "."))
    return {"cep": cep or None, "cod_municipio": mun, "logradouro": v["logradouro"] or None, "numero": v["numero"] or None,
            "complemento": v["complemento"] or None, "bairro": v["bairro"] or None}


def _receita(doc: str, cache: dict) -> dict | None:
    """Dados do CNPJ na Receita (BrasilAPI), uma consulta por CNPJ no lote; None se não responder."""
    from app.api.emissor import tomador_da_brasilapi
    from app.core import brasilapi
    if doc not in cache:
        try:
            cache[doc] = {k: v for k, v in tomador_da_brasilapi(brasilapi.consultar(doc)["bruto"]).items() if v}
        except brasilapi.BrasilApiErro:
            cache[doc] = None
    return cache[doc]


def _tomador_da_linha(db: Session, esc: int, d: dict, tomadores: dict) -> dict | None:
    """CPF/CNPJ e o que veio na linha. Tomador PJ: nome, endereço e e-mail em branco vêm do cadastro de tomadores
    ou da Receita; o que a linha traz prevalece."""
    from app.api.publica import EnderecoApiIn, TomadorApiIn, _tomador
    from app.models import Tomador
    doc, nome = _documento(d.get("tomador_doc")), _texto(d.get("tomador_nome"))
    if not doc and not nome:
        return None
    if not doc:
        raise ErroLinha("Informe o CPF ou CNPJ do tomador (ou deixe nome e documento em branco para nota sem tomador).")
    end = _endereco(d, "", "Endereço do tomador")
    email = _texto(d.get("tomador_email")) or None
    if len(doc) == 14:
        salvo = db.scalar(select(Tomador).where(Tomador.escritorio_id == esc, Tomador.documento == doc))
        tem_salvo = salvo is not None and bool(salvo.nome) and bool(salvo.cep and salvo.cod_municipio)
        if not tem_salvo and not (nome and end):
            r = _receita(doc, tomadores.setdefault("_receita", {}))
            if r is None and not nome:
                raise ErroLinha("Não foi possível consultar o CNPJ do tomador na Receita agora. Informe o nome (e o "
                                "endereço, se o serviço exigir) ou tente de novo.")
            r = r or {}
            nome = nome or r.get("nome")
            email = email or r.get("email")
            if end is None and r.get("cep") and r.get("cod_municipio") and r.get("logradouro") and r.get("bairro"):
                end = {k: r.get(k) for k in ("cep", "cod_municipio", "logradouro", "numero", "complemento", "bairro")}
    chave = (doc, nome, repr(sorted((end or {}).items())), email)
    if chave not in tomadores:
        try:
            api_end = EnderecoApiIn(cep=end["cep"], codigo_municipio=end["cod_municipio"], logradouro=end["logradouro"],
                                    numero=end["numero"], complemento=end["complemento"], bairro=end["bairro"]) if end else None
            t = _tomador(db, esc, TomadorApiIn(documento=doc, nome=nome or None, email=email, endereco=api_end))
        except HTTPException as ex:
            raise ErroLinha(str(ex.detail)) from None
        tomadores[chave] = t.model_dump(mode="json") if t is not None else None
    return tomadores[chave]


def _data_evento(v, rotulo: str) -> str:
    if v in (None, ""):
        raise ErroLinha(f"Evento: informe a data de {rotulo}.")
    try:
        return competencia(v, date.today()).isoformat()
    except ErroLinha:
        raise ErroLinha(f"Evento: data de {rotulo} inválida ({_texto(v)}): use dd/mm/aaaa.") from None


def _grupos_da_linha(d: dict, pedidos: list[str]) -> dict:
    """obra, evento, imóvel (só os que o código do serviço pede) e tipo da operação preenchidos na linha."""
    from app.emissor import especiais
    preenchido = lambda g: any(_texto(v) for k, v in d.items() if k.startswith(f"{g}_"))  # noqa: E731
    saida: dict = {}
    if "obra" in pedidos and preenchido("obra"):
        saida["obra"] = {"cno": _texto(d.get("obra_cno")) or None, "cib": _texto(d.get("obra_cib")) or None,
                         "inscricao_imobiliaria": _texto(d.get("obra_inscricao")) or None,
                         "endereco": _endereco(d, "obra_", "Endereço da obra", completo=True)}
    if "evento" in pedidos and preenchido("evento"):
        nome = _texto(d.get("evento_nome"))
        if not nome:
            raise ErroLinha("Evento: informe o nome do evento.")
        saida["evento"] = {"nome": nome, "inicio": _data_evento(d.get("evento_inicio"), "início"),
                           "fim": _data_evento(d.get("evento_fim"), "fim"),
                           "identificacao": _texto(d.get("evento_identificacao")) or None,
                           "endereco": _endereco(d, "evento_", "Endereço do evento", completo=True)}
    if "imovel" in pedidos and preenchido("imovel"):
        end = _endereco(d, "imovel_", "Endereço do imóvel", completo=True)
        saida["imovel"] = {"cib": _texto(d.get("imovel_cib")) or None,
                           "inscricao_imobiliaria": _texto(d.get("imovel_inscricao")) or None,
                           "cod_municipio": end["cod_municipio"] if end else None, "endereco": end}
    if "materiais" in pedidos and _texto(d.get("materiais_valor")):
        valor = _decimal(d.get("materiais_valor"), "Materiais")
        if valor and valor > 0:
            saida["materiais"] = {"valor": str(valor), "documentos": []}
    if preenchido("operacao"):
        tipo, ente = _texto(d.get("operacao_tipo"))[:1], _texto(d.get("operacao_ente"))[:1]
        if tipo and tipo not in especiais.TIPOS_OPERACAO:
            raise ErroLinha("Tipo da operação: escolha de 1 a 5 na lista.")
        if ente and ente not in especiais.ENTES_GOVERNAMENTAIS:
            raise ErroLinha("Compra de governo: escolha o ente na lista (1 a 4).")
        notas = [c.strip() for c in re.split(r"[;,\n]+", _texto(d.get("operacao_notas"))) if c.strip()]
        saida["operacao"] = {"tipo": tipo or None, "ente_governamental": ente or None, "notas_referenciadas": notas}
    return saida


def _corpo(db: Session, esc: int, e: Empresa, tipo: str, d: dict, servicos: list[ServicoEmissor], hoje: date,
           tomadores: dict) -> tuple[dict, ServicoEmissor | None]:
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
    corpo["tomador"] = _tomador_da_linha(db, esc, d, tomadores)
    from app.emissor import especiais
    ctrib = s.ctribnac if s is not None else corpo["servico"]["ctribnac"]
    cindop = (s.cindop if s is not None else None) or corpo.get("cindop")
    pedidos = especiais.grupos(ctrib, cindop) + (["materiais"] if especiais.aceita_materiais(ctrib) else [])
    corpo.update(_grupos_da_linha(d, pedidos))
    corpo["iss_retido"] = _sim(d.get("iss_retido"))
    aliq = _decimal(d.get("aliquota_iss"), "Alíquota do ISS")
    corpo["aliquota_iss"] = str(aliq) if aliq else None
    trib = _texto(d.get("tributacao_iss"))[:1]
    if trib and trib not in TRIB_ISS:
        raise ErroLinha("Tributação do ISSQN: escolha 1, 2, 3 ou 4 na lista.")
    corpo["tributacao_iss"] = trib or None
    for k, nome_ret in RETENCOES:
        aliq = _aliquota(d.get(f"aliq_{k}"), f"{nome_ret} retido (%)")
        if aliq is not None:
            corpo[f"ret_{k}"] = str((valor * aliq / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        else:  # modelo antigo, em R$
            corpo[f"ret_{k}"] = str(_decimal(d.get(f"ret_{k}"), f"Retenção {nome_ret}") or Decimal("0"))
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
