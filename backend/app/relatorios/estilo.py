"""Visual dos relatórios em PDF do Contask NF: cabeçalho, cartões de totais, tabelas e rodapé."""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, PageTemplate, Paragraph, Table, TableStyle

COR = {k: colors.HexColor(v) for k, v in {
    "marca": "#1d4ed8", "escuro": "#0d1a2b", "claro": "#b9c6d6", "texto": "#0e1621", "texto2": "#566373",
    "borda": "#e0e5eb", "zebra": "#f7f9fb", "fundo": "#f3f5f8", "ok": "#157a3c", "ok_suave": "#e4f3e9",
    "erro": "#b42318", "erro_suave": "#fcebe9", "alerta": "#a85a06", "alerta_suave": "#fcf1e1",
    "marca_suave": "#e8eefd", "neutro": "#566373", "neutro_suave": "#edf0f4",
}.items()}
BRASILIA = timezone(timedelta(hours=-3))  # o servidor roda em UTC
PAGINA = landscape(A4)
MARGEM = 1.2 * cm
LARGURA = PAGINA[0] - 2 * MARGEM
ALTURA_FAIXA = 1.9 * cm


def estilo(nome: str, **k) -> ParagraphStyle:
    return ParagraphStyle(nome, **{**dict(fontName="Helvetica", fontSize=7.6, leading=9.4, textColor=COR["texto"]), **k})


CELULA = estilo("celula")
MIUDO = estilo("miudo", fontSize=6.2, leading=7.6, textColor=COR["texto2"])
FORTE = estilo("forte", fontName="Helvetica-Bold")
CABECALHO = estilo("cabecalho", fontName="Helvetica-Bold", fontSize=7, leading=8.6, textColor=COR["texto2"])
CABECALHO_DIR = estilo("cabecalho_dir", fontName="Helvetica-Bold", fontSize=7, leading=8.6, textColor=COR["texto2"],
                       alignment=TA_RIGHT)
TITULO = estilo("titulo", fontName="Helvetica-Bold", fontSize=12, leading=15)
APOIO = estilo("apoio", fontSize=8, leading=11, textColor=COR["texto2"])


def moeda(v, vazio: str = "—") -> str:
    if v is None:
        return vazio
    return "R$ " + f"{Decimal(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def inteiro(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def documento(d: str | None) -> str:
    if d and len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if d and len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d or ""


def p(texto, est: ParagraphStyle = CELULA) -> Paragraph:
    """Texto comum numa célula (sempre escapado: nomes vêm das notas)."""
    return Paragraph(escape(str(texto if texto is not None else "—")), est)


def duas_linhas(principal: str | None, apoio: str | None) -> Paragraph:
    baixo = f'<br/><font size="6.6" color="#566373">{escape(apoio)}</font>' if apoio else ""
    return Paragraph(escape(principal or "—") + baixo, CELULA)


class Cartoes(Flowable):
    """Fila de cartões com rótulo, número grande e apoio: [(rótulo, valor, apoio, cor)]."""

    def __init__(self, itens: list[tuple[str, str, str, str]], altura: float = 1.75 * cm):
        super().__init__()
        self.itens, self.altura = itens, altura

    def wrap(self, largura, _altura):
        self.largura = largura
        return largura, self.altura + 4 * mm

    def draw(self):
        c, vao = self.canv, 3 * mm
        w = (self.largura - vao * (len(self.itens) - 1)) / len(self.itens)
        y = 4 * mm
        for i, (rotulo, valor, apoio, cor) in enumerate(self.itens):
            x = i * (w + vao)
            c.setFillColor(colors.white)
            c.setStrokeColor(COR["borda"])
            c.setLineWidth(0.7)
            c.roundRect(x, y, w, self.altura, 5, stroke=1, fill=1)
            c.setFillColor(COR[cor])
            c.circle(x + 4 * mm, y + self.altura - 4.5 * mm, 1 * mm, stroke=0, fill=1)
            c.setFillColor(COR["texto2"])
            c.setFont("Helvetica", 7.4)
            c.drawString(x + 6.4 * mm, y + self.altura - 5.4 * mm, rotulo)
            tamanho = 14.0
            while tamanho > 8 and stringWidth(valor, "Helvetica-Bold", tamanho) > w - 6 * mm:
                tamanho -= 0.5
            c.setFillColor(COR["texto"])
            c.setFont("Helvetica-Bold", tamanho)
            c.drawString(x + 3 * mm, y + 6.2 * mm, valor)
            c.setFillColor(COR["texto2"])
            c.setFont("Helvetica", 6.8)
            c.drawString(x + 3 * mm, y + 2.5 * mm, apoio)


class Selo(Flowable):
    """Etiqueta colorida (ex.: Autorizada)."""

    def __init__(self, texto: str, cor: str):
        super().__init__()
        self.texto, self.cor = texto, cor

    def wrap(self, _largura, _altura):
        self.w = stringWidth(self.texto, "Helvetica-Bold", 6.6) + 3.4 * mm
        return self.w, 3.9 * mm

    def draw(self):
        c = self.canv
        c.setFillColor(COR[f"{self.cor}_suave"])
        c.roundRect(0, 0, self.w, 3.9 * mm, 1.9 * mm, stroke=0, fill=1)
        c.setFillColor(COR[self.cor])
        c.setFont("Helvetica-Bold", 6.6)
        c.drawString(1.7 * mm, 1.25 * mm, self.texto)


def tabela(cabecalho: list[str], linhas: list[list], larguras: list[float], *, direita=frozenset(),
           total: list | None = None, vermelhas=frozenset()) -> Table:
    """Linhas finas, zebra leve e cabeçalho repetido em cada página. `larguras` são proporções da página."""
    fator = LARGURA / sum(larguras)

    def linha(valores, normal):
        # Números vão como texto simples: muito mais rápido que Paragraph em relatórios com milhares de notas
        return [x if isinstance(x, Flowable) or i in direita else p(x, normal) for i, x in enumerate(valores)]

    dados = [[p(x, CABECALHO_DIR if i in direita else CABECALHO) for i, x in enumerate(cabecalho)]]
    dados += [linha(x, CELULA) for x in linhas]
    comandos = [
        ("FONT", (0, 1), (-1, -1), "Helvetica", 7.6, 9.4), ("TEXTCOLOR", (0, 1), (-1, -1), COR["texto"]),
        *[("ALIGN", (i, 1), (i, -1), "RIGHT") for i in direita],
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, 0), COR["fundo"]),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COR["zebra"]]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, COR["borda"]), ("LINEBELOW", (0, 1), (-1, -1), 0.4, COR["borda"]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
    ]
    comandos += [("BACKGROUND", (0, i + 1), (-1, i + 1), COR["erro_suave"]) for i in vermelhas]
    if total is not None:
        dados.append(linha(total, FORTE))
        comandos += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 7.6, 9.4),
                     ("BACKGROUND", (0, -1), (-1, -1), COR["marca_suave"]),
                     ("LINEABOVE", (0, -1), (-1, -1), 0.8, COR["marca"])]
    t = Table(dados, repeatRows=1, colWidths=[w * fator for w in larguras])
    t.setStyle(TableStyle(comandos))
    return t


def ficha(pares: list[tuple[str, str]]) -> Table:
    """Pares rótulo e valor em duas colunas (filtros e conferência)."""
    linhas = []
    for i in range(0, len(pares), 2):
        a, b = pares[i], pares[i + 1] if i + 1 < len(pares) else ("", "")
        linhas.append([p(a[0], APOIO), p(a[1]), p(b[0], APOIO), p(b[1])])
    t = Table(linhas, colWidths=[LARGURA * f for f in (0.13, 0.37, 0.13, 0.37)])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, COR["borda"]),
                           ("LEFTPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 3),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


class _CanvasNumerado(Canvas):
    """Guarda as páginas para escrever "Página 2 de 5" (o total só se sabe no fim)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._paginas: list[dict] = []

    def showPage(self):
        self._paginas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._paginas)
        for estado in self._paginas:
            self.__dict__.update(estado)
            self.setFont("Helvetica", 7)
            self.setFillColor(COR["texto2"])
            self.drawRightString(PAGINA[0] - MARGEM, 0.65 * cm, f"Página {self._pageNumber} de {total}")
            super().showPage()
        super().save()


def _marca(c, x: float, y: float, lado: float) -> None:
    """Ícone do Contask (o desenho de frontend/public/icone.svg, em grade de 32)."""
    c.saveState()
    c.translate(x, y)
    c.scale(lado / 32, lado / 32)
    c.setFillColor(COR["marca"])
    c.roundRect(0, 0, 32, 32, 8, stroke=0, fill=1)
    c.setStrokeColor(colors.white)
    c.setLineWidth(2)
    c.setLineJoin(1)
    c.setLineCap(1)
    folha = c.beginPath()
    folha.moveTo(10, 24)
    for ponto in ((18, 24), (23, 19), (23, 8), (21, 6), (10, 6), (8, 8), (8, 22)):
        folha.lineTo(*ponto)
    folha.close()
    c.drawPath(folha, stroke=1, fill=0)
    certo = c.beginPath()
    certo.moveTo(12, 15)
    certo.lineTo(15, 12)
    certo.lineTo(20, 18)
    c.drawPath(certo, stroke=1, fill=0)
    c.restoreState()


def _cortar(texto: str, tamanho: float, largura: float) -> str:
    if stringWidth(texto, "Helvetica", tamanho) <= largura:
        return texto
    while texto and stringWidth(texto + "...", "Helvetica", tamanho) > largura:
        texto = texto[:-1]
    return texto.rstrip() + "..."


def montar(conteudo: list, *, titulo: str, quem: str, periodo: str, gerado_em: datetime) -> bytes:
    """Faixa completa na primeira página; nas outras, uma linha com o nome e o período."""
    momento = f"Gerado em {gerado_em.astimezone(BRASILIA):%d/%m/%Y às %H:%M}"
    w, h = PAGINA

    def rodape(c):
        c.setStrokeColor(COR["borda"])
        c.setLineWidth(0.5)
        c.line(MARGEM, 1.05 * cm, w - MARGEM, 1.05 * cm)
        c.setFont("Helvetica", 7)
        c.setFillColor(COR["texto2"])
        c.drawString(MARGEM, 0.65 * cm, f"Contask NF · {momento}")

    def primeira(c, _doc):
        c.saveState()
        c.setFillColor(COR["escuro"])
        c.rect(0, h - ALTURA_FAIXA, w, ALTURA_FAIXA, stroke=0, fill=1)
        _marca(c, MARGEM, h - ALTURA_FAIXA + 0.5 * cm, 0.9 * cm)
        x = MARGEM + 1.25 * cm
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(x, h - 0.98 * cm, titulo)
        c.setFont("Helvetica-Bold", 10)
        c.drawRightString(w - MARGEM, h - 0.98 * cm, periodo)
        c.setFillColor(COR["claro"])
        c.setFont("Helvetica", 8.6)
        c.drawString(x, h - 1.44 * cm, _cortar(quem, 8.6, w * 0.6))
        c.setFont("Helvetica", 8)
        c.drawRightString(w - MARGEM, h - 1.44 * cm, momento)
        rodape(c)
        c.restoreState()

    def demais(c, _doc):
        c.saveState()
        c.setFont("Helvetica", 7.4)
        c.setFillColor(COR["texto2"])
        c.drawString(MARGEM, h - 0.8 * cm, _cortar(f"{titulo} · {quem}", 7.4, w * 0.65))
        c.drawRightString(w - MARGEM, h - 0.8 * cm, periodo)
        c.setStrokeColor(COR["borda"])
        c.setLineWidth(0.5)
        c.line(MARGEM, h - 1 * cm, w - MARGEM, h - 1 * cm)
        rodape(c)
        c.restoreState()

    def corpo(topo: float, nome: str) -> Frame:
        return Frame(MARGEM, 1.25 * cm, LARGURA, h - topo - 1.25 * cm, id=nome, leftPadding=0, rightPadding=0,
                     topPadding=0, bottomPadding=0)

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=PAGINA, title=titulo, author="Contask NF", subject=f"{quem} · {periodo}")
    doc.addPageTemplates([
        PageTemplate(id="primeira", frames=[corpo(ALTURA_FAIXA + 0.45 * cm, "a")], onPage=primeira,
                     autoNextPageTemplate="demais"),
        PageTemplate(id="demais", frames=[corpo(1.3 * cm, "b")], onPage=demais),
    ])
    doc.build(conteudo, canvasmaker=_CanvasNumerado)
    return buf.getvalue()
