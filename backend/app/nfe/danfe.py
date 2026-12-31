"""DANFE (retrato) da NF-e modelo 55, gerado a partir do XML autorizado (nfeProc) ou do NFe assinado.

Leiaute conforme o Manual de Orientação do Contribuinte (anexo II, DANFE): canhoto, quadro do emitente com a
identificação do DANFE e a chave em código de barras CODE-128C, natureza e protocolo, destinatário, fatura,
cálculo do imposto, transportador e volumes, dados dos produtos e dados adicionais. Homologação sai com a marca
"SEM VALOR FISCAL"; nota cancelada, com a marca CANCELADA.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from io import BytesIO

from lxml import etree
from reportlab.graphics.barcode import code128
from reportlab.lib.colors import Color, black
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

NS = {"n": "http://www.portalfiscal.inf.br/nfe"}
MODALIDADES = {"0": "0 - Emitente (CIF)", "1": "1 - Destinatário (FOB)", "2": "2 - Terceiros",
               "3": "3 - Próprio remetente", "4": "4 - Próprio destinatário", "9": "9 - Sem frete"}
FORMAS = {"01": "Dinheiro", "02": "Cheque", "03": "Cartão de crédito", "04": "Cartão de débito", "05": "Crédito loja",
          "15": "Boleto", "16": "Depósito", "17": "PIX", "90": "Sem pagamento", "99": "Outros"}

LARG, ALT = A4
MARGEM = 7 * mm
UTIL = LARG - 2 * MARGEM
FONTE, NEGRITO = "Helvetica", "Helvetica-Bold"


def _t(no, caminho: str) -> str:
    if no is None:
        return ""
    r = no.find(caminho, NS)
    return (r.text or "").strip() if r is not None and r.text else ""


def _dec(v: str) -> Decimal:
    try:
        return Decimal(v or "0")
    except InvalidOperation:
        return Decimal("0")


def _moeda(v: str) -> str:
    q = _dec(v).quantize(Decimal("0.01"))
    inteiro, _, cent = f"{q:.2f}".partition(".")
    neg = inteiro.startswith("-")
    inteiro = inteiro.lstrip("-")
    grupos = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.insert(0, inteiro)
    return ("-" if neg else "") + ".".join(grupos) + "," + cent


def _qtd(v: str) -> str:
    d = _dec(v).normalize()
    txt = f"{d:f}"
    return txt.replace(".", ",")


def _doc(d: str) -> str:
    d = "".join(c for c in d if c.isalnum())
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d


def _data(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) >= 10 else ""


def _hora(iso: str) -> str:
    return iso[11:19] if len(iso) >= 19 else ""


def _cep(c: str) -> str:
    return f"{c[:5]}-{c[5:]}" if len(c) == 8 else c


def _chave_fmt(c: str) -> str:
    return " ".join(c[i:i + 4] for i in range(0, len(c), 4))


class _Pagina:
    def __init__(self, c: canvas.Canvas):
        self.c = c

    def caixa(self, x, y, w, h, rotulo: str, valor: str = "", tam: float = 8, alinhar: str = "esq", negrito=False):
        """Caixa com rótulo pequeno em cima e o valor embaixo. (x, y) é o canto superior esquerdo."""
        c = self.c
        c.setLineWidth(0.5)
        c.rect(x, y - h, w, h)
        c.setFont(FONTE, 5.5)
        c.drawString(x + 1.2, y - 6, rotulo.upper())
        fonte = NEGRITO if negrito else FONTE
        texto = self._cabe(valor, fonte, tam, w - 3)
        c.setFont(fonte, tam)
        base = y - h + 2.6
        if alinhar == "dir":
            c.drawRightString(x + w - 1.5, base, texto)
        elif alinhar == "centro":
            c.drawCentredString(x + w / 2, base, texto)
        else:
            c.drawString(x + 1.5, base, texto)

    @staticmethod
    def _cabe(texto: str, fonte: str, tam: float, largura: float) -> str:
        texto = texto or ""
        while texto and stringWidth(texto, fonte, tam) > largura:
            texto = texto[:-1]
        return texto

    def titulo(self, x, y, texto):
        self.c.setFont(NEGRITO, 6.5)
        self.c.drawString(x, y - 7, texto.upper())
        return y - 8.5

    def linhas(self, x, y, largura, texto: str, fonte=FONTE, tam=7.0, entre=8.5, maximo=99) -> float:
        self.c.setFont(fonte, tam)
        for paragrafo in (texto or "").split("\n"):
            palavras, atual = paragrafo.split(), ""
            for p in palavras:
                prova = f"{atual} {p}".strip()
                if stringWidth(prova, fonte, tam) > largura and atual:
                    self.c.drawString(x, y, atual)
                    y -= entre
                    maximo -= 1
                    atual = p
                    if maximo <= 0:
                        return y
                else:
                    atual = prova
            if atual:
                self.c.drawString(x, y, atual)
                y -= entre
                maximo -= 1
            if maximo <= 0:
                return y
        return y


def gerar(xml: bytes, cancelada: bool = False, logo: bytes | None = None) -> bytes:
    raiz = etree.fromstring(xml)
    inf = raiz.find(".//n:infNFe", NS)
    if inf is None:
        raise ValueError("XML sem infNFe")
    prot = raiz.find(".//n:protNFe/n:infProt", NS)
    ide, emit, dest = inf.find("n:ide", NS), inf.find("n:emit", NS), inf.find("n:dest", NS)
    tot = inf.find("n:total/n:ICMSTot", NS)
    transp = inf.find("n:transp", NS)
    chave = (inf.get("Id") or "")[3:]
    homologacao = _t(ide, "n:tpAmb") == "2"
    dets = inf.findall("n:det", NS)

    imagem_logo = None
    if logo:
        from reportlab.lib.utils import ImageReader
        try:
            imagem_logo = ImageReader(BytesIO(logo))
        except Exception:  # noqa: BLE001 - logo ilegível não impede o DANFE
            imagem_logo = None

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"DANFE {_t(ide, 'n:nNF')}")
    pg = _Pagina(c)


    def cabecalho(y: float, folha: int, total: int) -> float:
        ex = emit.find("n:enderEmit", NS)
        # Quadro do emitente (esquerda), DANFE (meio), chave (direita)
        h = 33 * mm
        w_emit, w_danfe = UTIL * 0.40, UTIL * 0.17
        w_chave = UTIL - w_emit - w_danfe
        c.setLineWidth(0.5)
        c.rect(MARGEM, y - h, w_emit, h)
        c.setFont(FONTE, 5.5)
        c.drawString(MARGEM + 1.2, y - 6, "IDENTIFICAÇÃO DO EMITENTE")
        # Logo do emitente (opcional, MOC anexo II): à esquerda do quadro, sem deformar
        tx = MARGEM + 3
        if imagem_logo is not None:
            lw, lh = imagem_logo.getSize()
            caixa_w, caixa_h = 26 * mm, h - 12
            esc = min(caixa_w / lw, caixa_h / lh)
            dw, dh = lw * esc, lh * esc
            c.drawImage(imagem_logo, MARGEM + 3 + (caixa_w - dw) / 2, y - 9 - caixa_h + (caixa_h - dh) / 2, dw, dh,
                        mask="auto")
            tx = MARGEM + 3 + caixa_w + 3
        larg_txt = MARGEM + w_emit - 3 - tx
        yy = y - 16
        yy = pg.linhas(tx, yy, larg_txt, _t(emit, "n:xNome"), NEGRITO, 9 if imagem_logo is None else 8, 10, 2)
        end = f"{_t(ex, 'n:xLgr')}, {_t(ex, 'n:nro')}" + (f" {_t(ex, 'n:xCpl')}" if _t(ex, "n:xCpl") else "")
        pg.linhas(tx, yy - 2, larg_txt,
                  f"{end}\n{_t(ex, 'n:xBairro')} - CEP {_cep(_t(ex, 'n:CEP'))}\n{_t(ex, 'n:xMun')} - {_t(ex, 'n:UF')}"
                  + (f"\nFone: {_t(ex, 'n:fone')}" if _t(ex, "n:fone") else ""), FONTE, 7, 8.5, 5)

        x = MARGEM + w_emit
        c.rect(x, y - h, w_danfe, h)
        c.setFont(NEGRITO, 13)
        c.drawCentredString(x + w_danfe / 2, y - 13, "DANFE")
        c.setFont(FONTE, 6)
        c.drawCentredString(x + w_danfe / 2, y - 20, "Documento Auxiliar da")
        c.drawCentredString(x + w_danfe / 2, y - 26, "Nota Fiscal Eletrônica")
        c.setFont(FONTE, 7)
        c.drawString(x + 4, y - 37, "0 - ENTRADA")
        c.drawString(x + 4, y - 45, "1 - SAÍDA")
        c.rect(x + w_danfe - 16, y - 46, 11, 12)
        c.setFont(NEGRITO, 10)
        c.drawCentredString(x + w_danfe - 10.5, y - 43, _t(ide, "n:tpNF"))
        c.setFont(NEGRITO, 8)
        c.drawCentredString(x + w_danfe / 2, y - 60, f"Nº {int(_t(ide, 'n:nNF') or 0):09,d}".replace(",", "."))
        c.drawCentredString(x + w_danfe / 2, y - 69, f"SÉRIE {int(_t(ide, 'n:serie') or 0):03d}")
        c.setFont(FONTE, 7)
        c.drawCentredString(x + w_danfe / 2, y - 79, f"Folha {folha}/{total}")

        x2 = x + w_danfe
        c.rect(x2, y - h, w_chave, h)
        barras = code128.Code128(chave, barHeight=12 * mm, barWidth=0.72, quiet=False)
        bx = x2 + (w_chave - barras.width) / 2
        barras.drawOn(c, bx, y - 3 - 12 * mm)
        c.line(x2, y - 15 * mm, x2 + w_chave, y - 15 * mm)
        c.setFont(FONTE, 5.5)
        c.drawString(x2 + 1.2, y - 15 * mm - 6, "CHAVE DE ACESSO")
        c.setFont(NEGRITO, 8)
        c.drawCentredString(x2 + w_chave / 2, y - 15 * mm - 15, _chave_fmt(chave))
        c.line(x2, y - 22 * mm, x2 + w_chave, y - 22 * mm)
        c.setFont(FONTE, 7)
        pg.linhas(x2 + 3, y - 22 * mm - 9, w_chave - 6,
                  "Consulta de autenticidade no portal nacional da NF-e www.nfe.fazenda.gov.br/portal "
                  "ou no site da Sefaz autorizadora", FONTE, 7, 8.5, 3)
        y -= h
        # Natureza da operação e protocolo
        pg.caixa(MARGEM, y, UTIL * 0.57, 7.5 * mm, "Natureza da operação", _t(ide, "n:natOp"))
        protocolo = (f"{_t(prot, 'n:nProt')} {_data(_t(prot, 'n:dhRecbto'))} {_hora(_t(prot, 'n:dhRecbto'))}"
                     if prot is not None else "Sem protocolo de autorização")
        pg.caixa(MARGEM + UTIL * 0.57, y, UTIL * 0.43, 7.5 * mm, "Protocolo de autorização de uso", protocolo,
                 alinhar="centro")
        y -= 7.5 * mm
        q = UTIL / 3
        pg.caixa(MARGEM, y, q, 7.5 * mm, "Inscrição estadual", _t(emit, "n:IE"))
        pg.caixa(MARGEM + q, y, q, 7.5 * mm, "Inscrição estadual do subst. tributário", _t(emit, "n:IEST"))
        pg.caixa(MARGEM + 2 * q, y, q, 7.5 * mm, "CNPJ", _doc(_t(emit, "n:CNPJ") or _t(emit, "n:CPF")))
        return y - 7.5 * mm

    def corpo_primeira(y: float) -> float:
        h = 7.5 * mm
        # Destinatário
        y = pg.titulo(MARGEM, y, "Destinatário / remetente")
        ed = dest.find("n:enderDest", NS) if dest is not None else None
        doc = _doc(_t(dest, "n:CNPJ") or _t(dest, "n:CPF") or _t(dest, "n:idEstrangeiro"))
        emissao = _t(ide, "n:dhEmi")
        saida = _t(ide, "n:dhSaiEnt")
        pg.caixa(MARGEM, y, UTIL * 0.55, h, "Nome / razão social", _t(dest, "n:xNome"))
        pg.caixa(MARGEM + UTIL * 0.55, y, UTIL * 0.25, h, "CNPJ / CPF", doc)
        pg.caixa(MARGEM + UTIL * 0.80, y, UTIL * 0.20, h, "Data da emissão", _data(emissao), alinhar="centro")
        y -= h
        pg.caixa(MARGEM, y, UTIL * 0.45, h, "Endereço",
                 f"{_t(ed, 'n:xLgr')}, {_t(ed, 'n:nro')} {_t(ed, 'n:xCpl')}".strip(", ") if ed is not None else "")
        pg.caixa(MARGEM + UTIL * 0.45, y, UTIL * 0.23, h, "Bairro / distrito", _t(ed, "n:xBairro"))
        pg.caixa(MARGEM + UTIL * 0.68, y, UTIL * 0.12, h, "CEP", _cep(_t(ed, "n:CEP")), alinhar="centro")
        pg.caixa(MARGEM + UTIL * 0.80, y, UTIL * 0.20, h, "Data da saída / entrada", _data(saida), alinhar="centro")
        y -= h
        pg.caixa(MARGEM, y, UTIL * 0.38, h, "Município", _t(ed, "n:xMun"))
        pg.caixa(MARGEM + UTIL * 0.38, y, UTIL * 0.07, h, "UF", _t(ed, "n:UF"), alinhar="centro")
        pg.caixa(MARGEM + UTIL * 0.45, y, UTIL * 0.17, h, "Fone / fax", _t(ed, "n:fone"))
        pg.caixa(MARGEM + UTIL * 0.62, y, UTIL * 0.18, h, "Inscrição estadual", _t(dest, "n:IE"))
        pg.caixa(MARGEM + UTIL * 0.80, y, UTIL * 0.20, h, "Hora da saída", _hora(saida), alinhar="centro")
        y -= h + 1
        # Pagamento
        pags = inf.findall("n:pag/n:detPag", NS)
        if pags:
            y = pg.titulo(MARGEM, y, "Pagamento")
            larg = UTIL / max(len(pags), 4)
            for i, p in enumerate(pags[:6]):
                forma = FORMAS.get(_t(p, "n:tPag"), _t(p, "n:tPag"))
                pg.caixa(MARGEM + i * larg, y, larg, h, forma, _moeda(_t(p, "n:vPag")), alinhar="dir")
            y -= h + 1
        # Cálculo do imposto
        y = pg.titulo(MARGEM, y, "Cálculo do imposto")
        campos1 = [("Base de cálc. do ICMS", "vBC"), ("Valor do ICMS", "vICMS"), ("Base de cálc. ICMS ST", "vBCST"),
                   ("Valor do ICMS ST", "vST"), ("Valor do FCP", "vFCP"), ("V. total dos produtos", "vProd")]
        campos2 = [("Valor do frete", "vFrete"), ("Valor do seguro", "vSeg"), ("Desconto", "vDesc"),
                   ("Outras despesas", "vOutro"), ("Valor do IPI", "vIPI"), ("V. total da nota", "vNF")]
        larg = UTIL / 6
        for linha in (campos1, campos2):
            for i, (rot, tag) in enumerate(linha):
                pg.caixa(MARGEM + i * larg, y, larg, h, rot, _moeda(_t(tot, f"n:{tag}")), alinhar="dir",
                         negrito=tag == "vNF")
            y -= h
        y -= 1
        # Transportador
        y = pg.titulo(MARGEM, y, "Transportador / volumes transportados")
        tr = transp.find("n:transporta", NS) if transp is not None else None
        vei = transp.find("n:veicTransp", NS) if transp is not None else None
        mod = _t(transp, "n:modFrete")
        pg.caixa(MARGEM, y, UTIL * 0.30, h, "Nome / razão social", _t(tr, "n:xNome"))
        pg.caixa(MARGEM + UTIL * 0.30, y, UTIL * 0.17, h, "Frete por conta", MODALIDADES.get(mod, mod))
        pg.caixa(MARGEM + UTIL * 0.47, y, UTIL * 0.10, h, "Código ANTT", _t(vei, "n:RNTC"))
        pg.caixa(MARGEM + UTIL * 0.57, y, UTIL * 0.11, h, "Placa do veículo", _t(vei, "n:placa"))
        pg.caixa(MARGEM + UTIL * 0.68, y, UTIL * 0.06, h, "UF", _t(vei, "n:UF"), alinhar="centro")
        pg.caixa(MARGEM + UTIL * 0.74, y, UTIL * 0.26, h, "CNPJ / CPF", _doc(_t(tr, "n:CNPJ") or _t(tr, "n:CPF")))
        y -= h
        pg.caixa(MARGEM, y, UTIL * 0.47, h, "Endereço", _t(tr, "n:xEnder"))
        pg.caixa(MARGEM + UTIL * 0.47, y, UTIL * 0.21, h, "Município", _t(tr, "n:xMun"))
        pg.caixa(MARGEM + UTIL * 0.68, y, UTIL * 0.06, h, "UF", _t(tr, "n:UF"), alinhar="centro")
        pg.caixa(MARGEM + UTIL * 0.74, y, UTIL * 0.26, h, "Inscrição estadual", _t(tr, "n:IE"))
        y -= h
        vol = transp.find("n:vol", NS) if transp is not None else None
        larg = UTIL / 6
        for i, (rot, tag, f) in enumerate([("Quantidade", "qVol", _qtd), ("Espécie", "esp", str), ("Marca", "marca", str),
                                           ("Numeração", "nVol", str), ("Peso bruto", "pesoB", _qtd),
                                           ("Peso líquido", "pesoL", _qtd)]):
            v = _t(vol, f"n:{tag}")
            pg.caixa(MARGEM + i * larg, y, larg, h, rot, f(v) if v else "", alinhar="dir" if f is _qtd else "esq")
        return y - h - 1

    COLS = [("Código", 0.10, "esq"), ("Descrição do produto / serviço", 0.30, "esq"), ("NCM/SH", 0.07, "centro"),
            ("CSOSN", 0.05, "centro"), ("CFOP", 0.05, "centro"), ("Un.", 0.04, "centro"), ("Quant.", 0.08, "dir"),
            ("Valor unit.", 0.09, "dir"), ("Desconto", 0.07, "dir"), ("Valor total", 0.09, "dir"),
            ("Alíq. ICMS", 0.06, "dir")]

    def cab_produtos(y: float) -> float:
        y = pg.titulo(MARGEM, y, "Dados dos produtos / serviços")
        x = MARGEM
        c.setFont(NEGRITO, 5.5)
        for rot, frac, _ in COLS:
            w = UTIL * frac
            c.rect(x, y - 9, w, 9)
            c.drawCentredString(x + w / 2, y - 6.3, rot.upper())
            x += w
        return y - 9

    def linha_produto(y: float, det) -> float:
        prod = det.find("n:prod", NS)
        icms = det.find("n:imposto/n:ICMS", NS)
        csosn = ""
        if icms is not None and len(icms):
            csosn = _t(icms[0], "n:orig") + (_t(icms[0], "n:CSOSN") or _t(icms[0], "n:CST"))
        valores = [_t(prod, "n:cProd"), _t(prod, "n:xProd"), _t(prod, "n:NCM"), csosn, _t(prod, "n:CFOP"),
                   _t(prod, "n:uCom"), _qtd(_t(prod, "n:qCom")), _moeda(_t(prod, "n:vUnCom")),
                   _moeda(_t(prod, "n:vDesc")), _moeda(_t(prod, "n:vProd")), "0,00"]
        # Descrição quebra em até 3 linhas
        larg_desc = UTIL * COLS[1][1] - 3
        partes, atual = [], ""
        for p in valores[1].split():
            prova = f"{atual} {p}".strip()
            if stringWidth(prova, FONTE, 6.5) > larg_desc and atual:
                partes.append(atual)
                atual = p
            else:
                atual = prova
        partes.append(atual)
        partes = partes[:3]
        h = 3 + 7.5 * len(partes)
        x = MARGEM
        c.setFont(FONTE, 6.5)
        for i, (_, frac, alinhar) in enumerate(COLS):
            w = UTIL * frac
            c.setLineWidth(0.3)
            c.line(x, y, x, y - h)
            if i == 1:
                for k, parte in enumerate(partes):
                    c.drawString(x + 1.5, y - 7 - 7.5 * k, parte)
            else:
                v = _Pagina._cabe(valores[i], FONTE, 6.5, w - 3)
                if alinhar == "dir":
                    c.drawRightString(x + w - 1.5, y - 7, v)
                elif alinhar == "centro":
                    c.drawCentredString(x + w / 2, y - 7, v)
                else:
                    c.drawString(x + 1.5, y - 7, v)
            x += w
        c.line(x, y, x, y - h)
        c.line(MARGEM, y - h, MARGEM + UTIL, y - h)
        return y - h

    def adicionais(y_base: float):
        h = 30 * mm
        y = y_base + h + 8.5
        y = pg.titulo(MARGEM, y, "Dados adicionais")
        w1 = UTIL * 0.65
        c.setLineWidth(0.5)
        c.rect(MARGEM, y - h, w1, h)
        c.rect(MARGEM + w1, y - h, UTIL - w1, h)
        c.setFont(FONTE, 5.5)
        c.drawString(MARGEM + 1.2, y - 6, "INFORMAÇÕES COMPLEMENTARES")
        c.drawString(MARGEM + w1 + 1.2, y - 6, "RESERVADO AO FISCO")
        texto = "\n".join(x for x in (_t(inf, "n:infAdic/n:infAdFisco"), _t(inf, "n:infAdic/n:infCpl")) if x)
        ref = inf.findall("n:ide/n:NFref/n:refNFe", NS)
        if ref:
            texto = (texto + "\n" if texto else "") + "NF-e referenciada: " + ", ".join(r.text or "" for r in ref)
        pg.linhas(MARGEM + 2, y - 14, w1 - 4, texto, FONTE, 6.5, 7.8, 12)

    def canhoto(y: float) -> float:
        h = 15 * mm
        w_num = UTIL * 0.17
        c.setLineWidth(0.5)
        c.rect(MARGEM, y - h, UTIL - w_num, h)
        c.rect(MARGEM + UTIL - w_num, y - h, w_num, h)
        c.setFont(FONTE, 5.5)
        texto = (f"RECEBEMOS DE {_t(emit, 'n:xNome').upper()} OS PRODUTOS CONSTANTES DA NOTA FISCAL INDICADA AO "
                 f"LADO. VALOR TOTAL: R$ {_moeda(_t(tot, 'n:vNF'))}. DESTINATÁRIO: {_t(dest, 'n:xNome').upper()}")
        pg.linhas(MARGEM + 1.5, y - 6, UTIL - w_num - 3, texto, FONTE, 5.5, 6.5, 2)
        meio = y - h / 2 - 2
        c.line(MARGEM, meio, MARGEM + UTIL - w_num, meio)
        c.line(MARGEM + (UTIL - w_num) * 0.25, meio, MARGEM + (UTIL - w_num) * 0.25, y - h)
        c.drawString(MARGEM + 1.2, meio - 6, "DATA DE RECEBIMENTO")
        c.drawString(MARGEM + (UTIL - w_num) * 0.25 + 1.2, meio - 6, "IDENTIFICAÇÃO E ASSINATURA DO RECEBEDOR")
        x = MARGEM + UTIL - w_num
        c.setFont(NEGRITO, 10)
        c.drawCentredString(x + w_num / 2, y - 12, "NF-e")
        c.setFont(NEGRITO, 8)
        c.drawCentredString(x + w_num / 2, y - 24, f"Nº {int(_t(ide, 'n:nNF') or 0):09,d}".replace(",", "."))
        c.drawCentredString(x + w_num / 2, y - 34, f"SÉRIE {int(_t(ide, 'n:serie') or 0):03d}")
        c.setDash(2, 2)
        c.line(MARGEM, y - h - 3, MARGEM + UTIL, y - h - 3)
        c.setDash()
        return y - h - 6

    def marca(texto: str, cor: Color):
        c.saveState()
        c.setFillColor(cor)
        c.setFont(NEGRITO, 46)
        c.translate(LARG / 2, ALT / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, texto)
        c.restoreState()

    rodape_y = MARGEM + 4
    limite_1 = rodape_y + 6 + 30 * mm + 10  # acima dos dados adicionais
    limite_n = MARGEM + 6

    def desenhar(total: int) -> int:
        folha, restantes = 1, list(dets)
        while True:
            y = canhoto(ALT - MARGEM) if folha == 1 else ALT - MARGEM
            y = cabecalho(y, folha, total)
            if folha == 1:
                y = corpo_primeira(y - 1)
            y = cab_produtos(y)
            limite = limite_1 if folha == 1 else limite_n
            primeira_linha = True
            while restantes:
                det = restantes[0]
                prova = _medir(det)
                if y - prova < limite and not primeira_linha:
                    break
                y = linha_produto(y, det)
                restantes.pop(0)
                primeira_linha = False
            if folha == 1:
                adicionais(rodape_y + 6)
            c.setFont(FONTE, 5.5)
            c.drawRightString(LARG - MARGEM, MARGEM - 2, "Gerado pelo Contask NF")
            if homologacao:
                marca("SEM VALOR FISCAL", Color(0.85, 0.2, 0.2, alpha=0.18))
                c.setFont(NEGRITO, 7)
                c.setFillColor(black)
                c.drawString(MARGEM, MARGEM - 2, "NF-E EMITIDA EM AMBIENTE DE HOMOLOGAÇÃO - SEM VALOR FISCAL")
            if cancelada:
                marca("CANCELADA", Color(0.8, 0.1, 0.1, alpha=0.25))
            c.showPage()
            if not restantes:
                return folha
            folha += 1

    def _medir(det) -> float:
        desc = _t(det.find("n:prod", NS), "n:xProd")
        larg = UTIL * COLS[1][1] - 3
        n, atual = 1, ""
        for p in desc.split():
            prova = f"{atual} {p}".strip()
            if stringWidth(prova, FONTE, 6.5) > larg and atual:
                n += 1
                atual = p
            else:
                atual = prova
        return 3 + 7.5 * min(n, 3)

    # Primeira passada só mede quantas folhas são; a segunda desenha com "Folha x/total" certo
    real = c
    c = canvas.Canvas(BytesIO(), pagesize=A4)
    pg.c = c
    total = desenhar(1)
    c = real
    pg.c = c
    desenhar(total)
    c.save()
    return buf.getvalue()
