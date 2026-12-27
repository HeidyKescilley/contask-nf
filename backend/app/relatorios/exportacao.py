"""PDFs da exportação: o relatório de uma empresa e o resumo de todas."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from reportlab.platypus import KeepTogether, Spacer

from app.relatorios import estilo as e

STATUS = {"autorizada": ("Autorizada", "ok"), "cancelada": ("Cancelada", "erro"), "rejeitada": ("Rejeitada", "alerta")}
ZERO = Decimal("0.00")
FEDERAIS = ("ret_pis", "ret_cofins", "ret_csll", "ret_irrf", "ret_cp")


def _periodo(f) -> str:
    d = lambda x: x.strftime("%d/%m/%Y")  # noqa: E731
    if f.inicio and f.fim:
        return f"{d(f.inicio)} a {d(f.fim)}"
    if f.inicio:
        return f"Desde {d(f.inicio)}"
    return f"Até {d(f.fim)}" if f.fim else "Todo o período"


def _soma(notas: list, *campos: str) -> Decimal:
    return sum((getattr(n, c) or ZERO for n in notas for c in campos), ZERO)


def _autorizadas(notas: list, papel: str | None = None) -> list:
    return [n for n in notas if n.status == "autorizada" and papel in (None, n.papel)]


def _secao(titulo: str, notas: list, contraparte: str) -> list:
    """Prestadas mostram o tomador; tomadas mostram o prestador."""
    linhas, vermelhas = [], set()
    for i, n in enumerate(notas):
        nome, doc = (n.tomador_nome, n.tomador_doc) if contraparte == "Tomador" else (n.emitente_nome, n.emitente_doc)
        if n.status == "cancelada":
            vermelhas.add(i)
        federais = _soma([n], *FEDERAIS)
        linhas.append([
            e.duas_linhas(n.numero, f"série {n.serie}" if n.serie else None),
            e.duas_linhas(n.data_emissao.strftime("%d/%m/%Y") if n.data_emissao else None,
                          f"comp. {n.competencia:%m/%Y}" if n.competencia else None),
            e.duas_linhas(nome or "Não informado", e.documento(doc)), e.p(n.chave, e.MIUDO), e.moeda(n.valor_servico),
            e.moeda(n.valor_iss), e.moeda(n.ret_iss or None), e.moeda(federais or None), e.moeda(n.valor_liquido),
            e.Selo(*STATUS.get(n.status, (n.status, "neutro"))),
        ])
    aut = _autorizadas(notas)
    total = [e.inteiro(len(aut)), "", "Total das autorizadas", "", e.moeda(_soma(aut, "valor_servico")),
             e.moeda(_soma(aut, "valor_iss")), e.moeda(_soma(aut, "ret_iss")), e.moeda(_soma(aut, *FEDERAIS)),
             e.moeda(_soma(aut, "valor_liquido")), ""]
    cabecalho = ["Número", "Emissão", contraparte, "Chave de acesso", "Valor do serviço", "ISSQN", "ISS retido",
                 "Ret. federais", "Valor líquido", "Situação"]
    return [Spacer(1, 8), e.p(titulo, e.TITULO), Spacer(1, 5),
            e.tabela(cabecalho, linhas, [1.6, 1.75, 5, 3.9, 2.4, 1.95, 1.95, 2.05, 2.4, 1.9], direita={4, 5, 6, 7, 8},
                     total=total, vermelhas=vermelhas)]


def _cartoes(notas: list) -> e.Cartoes:
    aut = _autorizadas(notas)
    prest, tom = _autorizadas(notas, "prestada"), _autorizadas(notas, "tomada")
    canc = [n for n in notas if n.status == "cancelada"]

    def quantas(lista: list) -> str:
        return "1 nota autorizada" if len(lista) == 1 else f"{e.inteiro(len(lista))} notas autorizadas"

    return e.Cartoes([
        ("Serviços prestados", e.moeda(_soma(prest, "valor_servico")), quantas(prest), "marca"),
        ("Serviços tomados", e.moeda(_soma(tom, "valor_servico")), quantas(tom), "ok"),
        ("ISS retido", e.moeda(_soma(aut, "ret_iss")), "nas notas autorizadas", "alerta"),
        ("Retenções federais", e.moeda(_soma(aut, *FEDERAIS)), "PIS, COFINS, CSLL, IRRF e INSS", "alerta"),
        ("Canceladas", e.inteiro(len(canc)), f"somam {e.moeda(_soma(canc, 'valor_servico'))}", "erro"),
    ])


def _filtros(pares: list[tuple[str, str]]) -> list:
    return [Spacer(1, 12), KeepTogether([e.p("Filtros e arquivos", e.TITULO), Spacer(1, 3), e.ficha(pares)])]


def relatorio(r) -> bytes:
    """r: Resumo do exportador (empresa, filtros, notas, eventos e o que foi para o ZIP)."""
    f = r.filtros
    corpo: list = [_cartoes(r.notas)]
    for papel, titulo, outro in (("prestada", "Serviços prestados", "Tomador"), ("tomada", "Serviços tomados", "Prestador")):
        notas = [n for n in r.notas if n.papel == papel]
        if notas:
            corpo += _secao(titulo, notas, outro)
    if not r.notas:
        corpo += [Spacer(1, 14), e.p("Nenhuma nota com estes filtros.", e.APOIO)]
    pares = f.descricao() + [("XMLs no ZIP", e.inteiro(r.xml_no_zip))]
    if f.incluir_pdf:
        pares.append(("PDFs no ZIP", e.inteiro(r.pdf_no_zip)))
    if f.incluir_eventos:
        pares.append(("Eventos", e.inteiro(len(r.eventos))))
    corpo += _filtros(pares)
    for titulo, lista in (("XMLs não encontrados", r.ausentes), ("NF-e aguardando o XML completo da SEFAZ", r.aguardando), ("Eventos sem XML próprio (não é falta)", r.sem_xml_proprio),
                         ("PDFs que não puderam ser gerados", r.pdf_ausentes)):
        if lista:
            corpo += [Spacer(1, 8), e.p(f"{titulo} ({len(lista)})", e.FORTE)] + [e.p(x) for x in lista]
    if getattr(r, "issnet", None) is not None:
        conf = r.issnet
        corpo += [Spacer(1, 10), e.p("Conferência do ISSNet (DF)", e.TITULO), Spacer(1, 3),
                  e.p("Pode haver nota faltando: veja os pontos abaixo." if conf.tem_risco
                      else "Nenhuma falta encontrada.", e.FORTE)]
        corpo += [e.p(x) for x in conf.linhas()]
        if conf.so_issnet:
            corpo += [Spacer(1, 4), e.p("Notas só no ISSNet (fora do Portal Nacional e da API nacional)", e.FORTE)]
            corpo += [e.p(f"Nº {n.numero} · {n.data_emissao:%d/%m/%Y} · {n.chave}" if n.data_emissao else
                          f"Nº {n.numero} · {n.chave}", e.MIUDO) for n in conf.so_issnet]
    return e.montar(corpo, titulo="Relatório de NFS-e", periodo=_periodo(f), gerado_em=r.gerado_em,
                    quem=f"{r.empresa.razao_social} · CNPJ {e.documento(r.empresa.cnpj)}")


def _linha_empresa(nome, notas: list, xmls: int) -> list:
    aut, prest, tom = _autorizadas(notas), _autorizadas(notas, "prestada"), _autorizadas(notas, "tomada")
    return [nome, e.inteiro(len(prest)), e.moeda(_soma(prest, "valor_servico")), e.inteiro(len(tom)),
            e.moeda(_soma(tom, "valor_servico")), e.moeda(_soma(aut, "ret_iss")), e.moeda(_soma(aut, *FEDERAIS)),
            e.inteiro(sum(n.status == "cancelada" for n in notas)), e.inteiro(xmls)]


def resumo_empresas(resumos: list, f, gerado_em: datetime) -> bytes:
    notas = [n for r in resumos for n in r.notas]
    com, sem = [r for r in resumos if r.notas], [r for r in resumos if not r.notas]
    linhas = [_linha_empresa(e.duas_linhas(r.empresa.razao_social, e.documento(r.empresa.cnpj)), r.notas, r.xml_no_zip)
              for r in com]
    total = _linha_empresa(f"{len(com)} empresa(s) com notas", notas, sum(r.xml_no_zip for r in resumos))
    cabecalho = ["Empresa", "Prestadas", "Valor prestado", "Tomadas", "Valor tomado", "ISS retido", "Ret. federais",
                 "Canceladas", "XMLs"]
    corpo = [_cartoes(notas), Spacer(1, 6), e.p("Empresas com notas", e.TITULO), Spacer(1, 5),
             e.tabela(cabecalho, linhas, [7, 1.7, 2.7, 1.6, 2.7, 2.2, 2.2, 1.9, 1.3], direita=set(range(1, 9)), total=total)]
    corpo += _filtros(f.descricao())
    risco = [r for r in resumos if getattr(r, "issnet", None) is not None and r.issnet.tem_risco]
    so = sum(len(r.issnet.so_issnet) for r in resumos if getattr(r, "issnet", None) is not None)
    if risco or so:
        corpo += [Spacer(1, 10), e.p("Conferência do ISSNet (DF)", e.TITULO), Spacer(1, 3),
                  e.p(f"{e.inteiro(so)} nota(s) só vieram pelo ISSNet: não estão no Portal Nacional nem na API "
                      "nacional (estão no ZIP como as demais).", e.APOIO)]
        if risco:
            corpo += [e.p(f"Empresas em que pode faltar nota ({len(risco)}), detalhes no relatório de cada uma:",
                          e.FORTE), e.p(" · ".join(r.empresa.razao_social for r in risco), e.APOIO)]
    if sem:
        corpo += [Spacer(1, 10), e.p(f"Empresas sem notas neste filtro ({len(sem)})", e.TITULO), Spacer(1, 3),
                  e.p(" · ".join(r.empresa.razao_social for r in sem), e.APOIO)]
    return e.montar(corpo, titulo="Exportação de todas as empresas", quem=f"{len(resumos)} empresas",
                    periodo=_periodo(f), gerado_em=gerado_em)
