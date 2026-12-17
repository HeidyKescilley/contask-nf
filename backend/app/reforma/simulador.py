"""Simulador 2027: o movimento de um ano (2026) refeito com a CBS e o IBS, comparado com o PIS e a COFINS.

Passos:
1. Montar: itens das notas do ano. Para empresa do Contask, vêm do sistema (NFS-e prestadas e tomadas do ADN,
   NF-e de entrada da SEFAZ); qualquer pessoa pode enviar XMLs (vendas em NF-e/NFC-e, por exemplo).
2. Classificar: o CFOP decide as vendas, devoluções e remessas; nas compras, a regra parte do setor da empresa
   (comércio revende, indústria usa como insumo, serviço usa e consome) e a IA, se a pessoa pedir, sugere o uso
   de cada item. A pessoa revisa por grupo de itens iguais.
3. Calcular: hoje (PIS/COFINS pelo regime) x reforma (CBS e IBS com as alíquotas de 2027, crédito amplo nas
   compras, menos o que vem de fornecedor do Simples), mês a mês, com projeção para 2027 e pontos de atenção.

É uma simulação: não substitui o contador, e as alíquotas de 2027 são a projeção usada na consulta tributária.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session

from app.consulta import tributaria
from app.core.config import config
from app.models import Empresa, NfeEntrada, Nota, ReformaItem, ReformaSimulacao
from app.reforma import produtos
from app.reforma.xmls import ItemNota, ler

AVISO = ("Simulação feita com as notas fiscais do período e com as alíquotas projetadas para 2027 (CBS de 11,2% e IBS de "
         "0,1%, a confirmar pelo Senado). Não considera receitas sem nota, regimes específicos não identificados nem "
         "decisões que só um contador pode tomar. Use como ponto de partida e confirme com o contador.")

CLASSES = {
    "venda": "Venda tributada", "venda_ativo": "Venda de bem do ativo", "exportacao": "Exportação",
    "devolucao": "Devolução", "revenda": "Compra para revenda", "insumo": "Insumo", "ativo": "Ativo imobilizado",
    "uso_consumo": "Uso e consumo", "uso_pessoal": "Uso pessoal (sem crédito)", "ignorar": "Não entra no cálculo",
}
CLASSES_VENDA = {"venda", "venda_ativo", "exportacao", "devolucao", "ignorar"}
CLASSES_COMPRA = {"revenda", "insumo", "ativo", "uso_consumo", "uso_pessoal", "devolucao", "ignorar"}
REGIMES = {"simples": "Simples Nacional", "presumido": "Lucro Presumido", "real": "Lucro Real"}

# PIS + COFINS dentro do DAS (média da repartição das faixas 2 a 5 de cada anexo da LC 123/2006)
PARTE_PIS_COFINS_DAS = {"I": 15.5, "II": 14.0, "III": 17.1, "IV": 18.0, "V": 17.2}
PREMISSAS_PADRAO = {
    "crescimento_2027": 0.0,       # % sobre o movimento de 2026
    "credito_simples": 1.0,        # % do valor da compra que vira crédito quando o fornecedor é do Simples
    "das_aliquota": 6.0,           # alíquota efetiva do DAS (só Simples)
    "das_anexo": None,             # I a V (só Simples); vazio = pelo setor
}
SEM_PIS_COFINS = {"04", "05", "06", "07", "08", "09"}  # monofásico, ST, alíquota zero, isenta, sem incidência, suspensa
ZERO = Decimal("0")


def _hoje() -> date:
    return datetime.now(timezone.utc).date()


def _norm(v: str) -> str:
    s = unicodedata.normalize("NFKD", v or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def setor(atividade: str | None) -> str:
    """comercio | industria | servico, pelo CNAE (os 2 primeiros dígitos do texto da atividade)."""
    m = re.match(r"\D*(\d{2})", atividade or "")
    if not m:
        return "servico"
    div = int(m.group(1))
    if 45 <= div <= 47:
        return "comercio"
    if 5 <= div <= 33:
        return "industria"
    return "servico"


def _cfop(cfop: str | None) -> tuple[int, int]:
    c = re.sub(r"\D", "", cfop or "")
    return (int(c[0]), int(c[1:])) if len(c) == 4 else (0, 0)


def _venda(n: int) -> bool:
    return 101 <= n <= 125 or 401 <= n <= 405 or 651 <= n <= 668 or n in (932, 933)


def _devolucao(n: int) -> bool:
    return 201 <= n <= 210 or 410 <= n <= 413 or n in (553, 556, 660, 661, 662)


def _classe_compra(item: ItemNota, st: str) -> tuple[str, str]:
    cod = item.codigo or ""
    if item.documento != "nfse" and cod[:2] in {"84", "85", "87", "90", "94"} and item.valor >= 1200:
        return "ativo", "regra"
    if st == "comercio" and item.documento != "nfse":
        return "revenda", "regra"
    if st == "industria" and item.documento != "nfse":
        return "insumo", "regra"
    return "uso_consumo", "regra"


def papel_e_classe(item: ItemNota, cnpj: str, st: str) -> tuple[str, str, str] | None:
    """(papel, classe, origem) do item para a empresa, ou None se a nota não é dela."""
    emitente, destinatario = item.emitente_doc == cnpj, item.destinatario_doc == cnpj
    if item.documento == "nfse":
        if emitente:
            return "venda", "venda", "cfop"
        if destinatario:
            return ("compra", *_classe_compra(item, st))
        return None
    f, n = _cfop(item.cfop)
    if emitente and item.saida:
        if f == 7:
            return "venda", "exportacao", "cfop"
        if _venda(n):
            return "venda", "venda", "cfop"
        if n in (551, 552):
            return "venda", "venda_ativo", "cfop"
        if _devolucao(n):
            return "compra", "devolucao", "cfop"
        return "venda", "ignorar", "cfop"
    if emitente and not item.saida:
        if _devolucao(n):
            return "venda", "devolucao", "cfop"
        if 101 <= n <= 102:  # nota de entrada emitida pela empresa (ex.: compra de produtor rural)
            return ("compra", *_classe_compra(item, st))
        return "compra", "ignorar", "cfop"
    if destinatario:
        if _devolucao(n):
            return "venda", "devolucao", "cfop"
        if n in (551, 552):
            return "compra", "ativo", "cfop"
        if _venda(n):
            return ("compra", *_classe_compra(item, st))
        return "compra", "ignorar", "cfop"
    return None


def _grupo(papel: str, classe: str, item: ItemNota) -> str:
    chave = f"{papel}|{classe if classe in ('ignorar', 'devolucao', 'exportacao') else ''}|{item.codigo or ''}|{_norm(item.descricao)[:40]}"
    return hashlib.sha1(chave.encode()).hexdigest()[:32]


def _reducao_da_nota(cclasstrib: str | None) -> float | None:
    if not cclasstrib:
        return None
    c = tributaria.base()["cclasstrib"].get(cclasstrib)
    if c is None:
        return None
    if c["cst"] in tributaria.CSTS_SEM_TRIBUTO:
        return 100.0
    return float((c.get("reducao") or {}).get("cbs") or 0)


# ---------------------------------------------------------------------------------------------------------------
# Montagem
# ---------------------------------------------------------------------------------------------------------------

def _chaves(db: Session, sim: ReformaSimulacao) -> set[str]:
    return set(db.scalars(select(ReformaItem.chave).where(ReformaItem.simulacao_id == sim.id).distinct()))


def adicionar(db: Session, sim: ReformaSimulacao, itens: list[ItemNota], origem: str, vistas: set[str]) -> int:
    """Grava os itens das notas do ano que são da empresa; nota repetida (mesma chave) entra uma vez só."""
    st, n = setor(sim.atividade), 0
    por_nota: dict[str, list[ItemNota]] = defaultdict(list)
    for it in itens:
        por_nota[it.chave].append(it)
    for chave, lista in por_nota.items():
        if chave in vistas:
            continue
        vistas.add(chave)
        for it in lista:
            if it.data.year != sim.ano:
                continue
            pc = papel_e_classe(it, sim.cnpj, st)
            if pc is None:
                continue
            papel, classe, origem_classe = pc
            outro_doc = it.destinatario_doc if papel == "venda" and it.emitente_doc == sim.cnpj else it.emitente_doc
            outro_nome = it.destinatario_nome if papel == "venda" and it.emitente_doc == sim.cnpj else it.emitente_nome
            red = _reducao_da_nota(it.cclasstrib)
            db.add(ReformaItem(
                simulacao_id=sim.id, origem=origem, documento=it.documento, papel=papel, chave=it.chave[:50], data=it.data,
                contraparte_doc=outro_doc, contraparte_nome=(outro_nome or "")[:200] or None,
                contraparte_simples=it.emitente_simples if papel == "compra" else None,
                codigo=it.codigo, descricao=it.descricao[:200], cfop=it.cfop, cst_pis=it.cst_pis,
                cclasstrib=it.cclasstrib, valor=it.valor.quantize(Decimal("0.01")), grupo=_grupo(papel, classe, it),
                classe=classe, classe_origem=origem_classe, reducao=red, reducao_origem="nota" if red is not None else None))
            n += 1
    sim.situacao = "revisao"
    db.commit()
    return n


def _ler_arquivo(caminho: str | None) -> bytes | None:
    if not caminho:
        return None
    p = config().dados_dir / caminho
    try:
        return p.read_bytes() if p.is_file() else None
    except OSError:
        return None


def importar_do_sistema(db: Session, sim: ReformaSimulacao) -> dict:
    """Notas que o Contask já tem da empresa (mesmo CNPJ, no escritório da simulação)."""
    empresas = list(db.scalars(select(Empresa).where(Empresa.escritorio_id == sim.escritorio_id, Empresa.cnpj == sim.cnpj)))
    vistas, itens, sem_xml = _chaves(db, sim), [], 0
    inicio, fim = date(sim.ano, 1, 1), date(sim.ano, 12, 31)
    for e in empresas:
        for n in db.scalars(select(Nota).where(Nota.empresa_id == e.id, Nota.status == "autorizada",
                                               Nota.papel.in_(("prestada", "tomada")))):
            dia = n.competencia or (n.data_emissao.date() if n.data_emissao else None)
            if dia is None or not inicio <= dia <= fim:
                continue
            xml = _ler_arquivo(n.xml_path)
            if xml is None:
                sem_xml += 1
                continue
            itens += ler(xml)
        for n in db.scalars(select(NfeEntrada).where(NfeEntrada.empresa_id == e.id, NfeEntrada.situacao == "autorizada")):
            if n.data_emissao is None or not inicio <= n.data_emissao.date() <= fim:
                continue
            xml = _ler_arquivo(n.xml_path) if n.completa else None
            if xml is None:
                sem_xml += 1
                continue
            itens += ler(xml)
    gravados = adicionar(db, sim, itens, "sistema", vistas)
    return {"itens": gravados, "notas_sem_xml": sem_xml, "empresas": len(empresas)}


def importar_arquivos(db: Session, sim: ReformaSimulacao, arquivos: list[tuple[str, bytes]]) -> dict:
    from app.fiscal.importacao import _Contador, extrair
    vistas, itens, lidos, ignorados = _chaves(db, sim), [], 0, 0
    cont = _Contador()
    for nome, dados in arquivos:
        for _n, xml in extrair(nome, dados, 0, cont):
            lidos += 1
            achados = ler(xml)
            if not achados:
                ignorados += 1
            itens += achados
    gravados = adicionar(db, sim, itens, "arquivo", vistas)
    return {"itens": gravados, "xmls": lidos, "ignorados": ignorados}


# ---------------------------------------------------------------------------------------------------------------
# Revisão
# ---------------------------------------------------------------------------------------------------------------

def grupos(db: Session, sim: ReformaSimulacao) -> list[dict]:
    linhas = db.execute(select(
        ReformaItem.grupo, ReformaItem.papel, ReformaItem.classe, ReformaItem.classe_origem, ReformaItem.documento,
        func.min(ReformaItem.descricao), func.min(ReformaItem.codigo), func.min(ReformaItem.cfop),
        func.count(), func.sum(ReformaItem.valor), func.max(ReformaItem.reducao), func.max(ReformaItem.reducao_origem),
        func.sum(case((ReformaItem.contraparte_simples.is_(True), 1), else_=0)),
        func.count(func.distinct(ReformaItem.contraparte_doc)),
    ).where(ReformaItem.simulacao_id == sim.id).group_by(ReformaItem.grupo, ReformaItem.papel, ReformaItem.classe,
                                                            ReformaItem.classe_origem, ReformaItem.documento)).all()
    saida = []
    for (g, papel, classe, origem, doc, desc, cod, cfop, qtd, total, red, red_origem, simples, contrapartes) in linhas:
        sugestao = None
        if papel == "venda" and cod and len(cod) == 8 and doc != "nfse" and red_origem != "pessoa" and not red:
            r = produtos.reducao_provavel(cod)
            if r and r["reducao_cbs"] > 0:
                sugestao = {"reducao": r["reducao_cbs"], "cclasstrib": r["cclasstrib"],
                            "anexo": f"Anexo {r['anexo']}, item {r['item_anexo']}" if r["anexo"] else None,
                            "condicao": (r["condicao"] or "")[:400]}
        saida.append({"grupo": g, "papel": papel, "classe": classe, "classe_origem": origem, "documento": doc,
                      "descricao": desc, "codigo": cod, "codigo_formatado": produtos.ncm_fmt(cod) if cod and len(cod) == 8 else cod,
                      "cfop": cfop, "itens": qtd, "valor": float(total or 0), "reducao": red, "reducao_origem": red_origem,
                      "fornecedores_simples": int(simples or 0), "contrapartes": contrapartes, "sugestao": sugestao})
    saida.sort(key=lambda x: (x["papel"] != "venda", -x["valor"]))
    return saida


def alterar_grupo(db: Session, sim: ReformaSimulacao, grupo: str, classe: str | None, reducao: float | None,
                  limpar_reducao: bool = False) -> int:
    itens = list(db.scalars(select(ReformaItem).where(ReformaItem.simulacao_id == sim.id, ReformaItem.grupo == grupo)))
    for it in itens:
        if classe is not None:
            permitidas = CLASSES_VENDA if it.papel == "venda" else CLASSES_COMPRA
            if classe not in permitidas:
                raise ValueError("Classe que não vale para este tipo de item.")
            it.classe, it.classe_origem = classe, "pessoa"
        if limpar_reducao:
            it.reducao, it.reducao_origem = None, None
        elif reducao is not None:
            it.reducao, it.reducao_origem = max(0.0, min(100.0, float(reducao))), "pessoa"
    sim.situacao = "revisao"
    db.commit()
    return len(itens)


def para_ia(db: Session, sim: ReformaSimulacao, limite: int = 120) -> list[dict]:
    """Grupos de compra decididos só pela regra do setor (os que a IA pode melhorar), dos maiores para os menores."""
    linhas = db.execute(select(ReformaItem.grupo, func.min(ReformaItem.descricao), func.min(ReformaItem.codigo),
                               func.min(ReformaItem.contraparte_nome), func.sum(ReformaItem.valor))
                        .where(ReformaItem.simulacao_id == sim.id, ReformaItem.papel == "compra",
                               ReformaItem.classe_origem == "regra")
                        .group_by(ReformaItem.grupo).order_by(func.sum(ReformaItem.valor).desc()).limit(limite)).all()
    return [{"id": g, "descricao": d, "codigo": c, "fornecedor": f} for g, d, c, f, _v in linhas]


def aplicar_ia(db: Session, sim: ReformaSimulacao, classes: dict[str, str]) -> int:
    n = 0
    for it in db.scalars(select(ReformaItem).where(ReformaItem.simulacao_id == sim.id, ReformaItem.grupo.in_(list(classes)),
                                                   ReformaItem.classe_origem == "regra")):
        it.classe, it.classe_origem = classes[it.grupo], "ia"
        n += 1
    db.commit()
    return n


# ---------------------------------------------------------------------------------------------------------------
# Cálculo
# ---------------------------------------------------------------------------------------------------------------

def aliquotas_reforma(ano: int = 2027) -> dict:
    a = tributaria.aliquotas(tributaria.base(), ano)
    ibs = round(a["ibs_uf"] + a["ibs_mun"], 4)
    return {"ano": ano, "cbs": a["cbs"], "ibs": ibs, "total": round(a["cbs"] + ibs, 4), "fonte": a["fonte"]}


def _r(v) -> float:
    return round(float(v or 0), 2)


def _anexo(sim: ReformaSimulacao, prem: dict) -> str:
    if prem.get("das_anexo") in PARTE_PIS_COFINS_DAS:
        return prem["das_anexo"]
    return {"comercio": "I", "industria": "II"}.get(setor(sim.atividade), "III")


def calcular(db: Session, sim: ReformaSimulacao) -> dict:
    prem = {**PREMISSAS_PADRAO, **(sim.premissas or {})}
    aliq = aliquotas_reforma()
    total_pct = aliq["total"] / 100
    itens = list(db.scalars(select(ReformaItem).where(ReformaItem.simulacao_id == sim.id)))
    mes = lambda: {"receita": 0.0, "atual_debito": 0.0, "atual_credito": 0.0, "ref_debito": 0.0, "ref_credito": 0.0}  # noqa: E731
    meses = defaultdict(mes)
    t = defaultdict(float)
    compras = defaultdict(float)
    simples_compras = 0.0
    b2b = 0.0
    monofasico = 0.0
    regime = sim.regime
    pis_cofins = {"presumido": 0.0365, "real": 0.0925}.get(regime, 0.0)
    cred_simples = float(prem["credito_simples"]) / 100
    # a devolução segue a redução do produto vendido (mesmo código)
    red_venda = {it.codigo: it.reducao for it in itens
                 if it.papel == "venda" and it.classe == "venda" and it.codigo and it.reducao is not None}
    for it in itens:
        v, m = float(it.valor), meses[it.data.month]
        reducao = it.reducao
        if reducao is None and it.papel == "venda" and it.classe == "devolucao":
            reducao = red_venda.get(it.codigo)
        red = (reducao or 0) / 100
        if it.papel == "venda":
            sinal = -1 if it.classe == "devolucao" else 1
            if it.classe in ("ignorar",):
                continue
            if it.classe == "exportacao":
                t["exportacao"] += v
                continue
            if it.classe in ("venda", "devolucao"):
                m["receita"] += sinal * v
                t["receita"] += sinal * v
                if it.cst_pis in SEM_PIS_COFINS:
                    monofasico += sinal * v
                elif regime != "simples":
                    m["atual_debito"] += sinal * v * pis_cofins
                if it.contraparte_doc and len(it.contraparte_doc) == 14:
                    b2b += sinal * v
            if it.classe == "venda_ativo":
                t["venda_ativo"] += v
            m["ref_debito"] += sinal * v * total_pct * (1 - red)
        else:
            if it.classe in ("ignorar", "uso_pessoal"):
                if it.classe == "uso_pessoal":
                    compras["uso_pessoal"] += v
                continue
            sinal = -1 if it.classe == "devolucao" else 1
            if it.classe != "devolucao":
                compras[it.classe] += v
            if it.contraparte_simples:
                simples_compras += sinal * v
                m["ref_credito"] += sinal * v * cred_simples
            else:
                m["ref_credito"] += sinal * v * total_pct * (1 - red)
            if regime == "real" and it.classe in ("revenda", "insumo", "ativo", "devolucao") and it.cst_pis not in SEM_PIS_COFINS:
                m["atual_credito"] += sinal * v * pis_cofins
    receita = t["receita"]
    das = None
    if regime == "simples":
        anexo = _anexo(sim, prem)
        parte = PARTE_PIS_COFINS_DAS[anexo] / 100
        das = {"anexo": anexo, "aliquota_efetiva": float(prem["das_aliquota"]), "parte_pis_cofins": PARTE_PIS_COFINS_DAS[anexo]}
        for m in meses.values():
            m["atual_debito"] = m["receita"] * float(prem["das_aliquota"]) / 100 * parte
    lista_meses, saldo = [], 0.0
    for numero in range(1, 13):
        m = meses.get(numero) or mes()
        atual = max(m["atual_debito"] - m["atual_credito"], 0.0)
        liquido = m["ref_debito"] - m["ref_credito"] - saldo
        pagar = max(liquido, 0.0)
        saldo = max(-liquido, 0.0)
        lista_meses.append({"mes": numero, "receita": _r(m["receita"]), "atual": _r(atual),
                            "atual_debito": _r(m["atual_debito"]), "atual_credito": _r(m["atual_credito"]),
                            "reforma_debito": _r(m["ref_debito"]), "reforma_credito": _r(m["ref_credito"]),
                            "reforma": _r(pagar), "saldo_credor": _r(saldo)})
    atual_total = sum(x["atual"] for x in lista_meses)
    reforma_total = sum(x["reforma"] for x in lista_meses)
    debito = sum(x["reforma_debito"] for x in lista_meses)
    credito = sum(x["reforma_credito"] for x in lista_meses)
    cresc = 1 + float(prem["crescimento_2027"]) / 100
    total_compras = sum(compras.values())
    resultado = {
        "ano": sim.ano, "regime": regime, "regime_nome": REGIMES.get(regime, regime), "aliquotas": aliq,
        "premissas": prem, "das": das, "aviso": AVISO, "gerado_em": datetime.now(timezone.utc).isoformat(),
        "itens": len(itens), "notas": len({i.chave for i in itens}),
        "totais": {
            "receita": _r(receita), "exportacao": _r(t["exportacao"]), "venda_ativo": _r(t["venda_ativo"]),
            "vendas_para_empresas": _r(b2b), "vendas_para_empresas_pct": round(b2b / receita * 100, 1) if receita > 0 else 0,
            "compras": {k: _r(v) for k, v in compras.items()}, "compras_total": _r(total_compras),
            "compras_de_simples": _r(simples_compras), "monofasico": _r(monofasico),
            "atual": _r(atual_total), "reforma_debito": _r(debito), "reforma_credito": _r(credito),
            "reforma": _r(reforma_total), "saldo_credor_final": lista_meses[-1]["saldo_credor"],
            "diferenca": _r(reforma_total - atual_total),
            "carga_atual_pct": round(atual_total / receita * 100, 2) if receita > 0 else 0,
            "carga_reforma_pct": round(reforma_total / receita * 100, 2) if receita > 0 else 0,
        },
        "meses": lista_meses,
        "projecao_2027": {"crescimento": float(prem["crescimento_2027"]), "receita": _r(receita * cresc),
                          "reforma": _r(reforma_total * cresc), "atual_equivalente": _r(atual_total * cresc)},
    }
    if regime == "simples":
        resultado["simples"] = {
            "no_das": _r(atual_total),
            "por_fora": _r(reforma_total),
            "credito_para_clientes_no_das": _r(receita * cred_simples),
            "credito_para_clientes_por_fora": _r(debito),
        }
    resultado["pontos"] = pontos_de_atencao(db, sim, resultado, aliq)
    sim.resultado, sim.situacao = resultado, "pronta"
    db.commit()
    return resultado


def _cnae(sim: ReformaSimulacao) -> str:
    return re.sub(r"\D", "", sim.atividade or "")[:7]


def pontos_de_atencao(db: Session, sim: ReformaSimulacao, res: dict, aliq: dict) -> list[dict]:
    t, pontos, pct = res["totais"], [], aliq["total"] / 100
    uso = t["compras"].get("uso_consumo", 0)
    if uso > 0 and sim.regime != "simples":
        pontos.append({"tipo": "economia", "titulo": "Uso e consumo passa a dar crédito",
                       "texto": f"As compras de uso e consumo do ano somam R$ {_br(uso)}. Com a CBS e o IBS, elas dão crédito "
                                f"(hoje não dão no PIS e na COFINS): cerca de R$ {_br(uso * pct)} no ano.",
                       "valor": _r(uso * pct)})
    if t["compras_de_simples"] > 0:
        perda = t["compras_de_simples"] * (pct - float(res["premissas"]["credito_simples"]) / 100)
        pontos.append({"tipo": "atencao", "titulo": "Fornecedores do Simples geram menos crédito",
                       "texto": f"R$ {_br(t['compras_de_simples'])} em compras vieram de fornecedores do Simples. Se eles "
                                f"ficarem com tudo no DAS, o crédito é bem menor: cerca de R$ {_br(perda)} a menos no ano. "
                                "Vale perguntar a eles se vão recolher a CBS e o IBS por fora e usar o Check-up de fornecedor.",
                       "valor": _r(perda)})
    if t["monofasico"] > 0:
        pontos.append({"tipo": "atencao", "titulo": "Produtos monofásicos deixam de ter tratamento especial",
                       "texto": f"R$ {_br(t['monofasico'])} em vendas hoje saem sem PIS e COFINS (monofásico, ST ou alíquota "
                                "zero). Na CBS, em geral a venda é tributada e o crédito vem da compra. Confira esses produtos.",
                       "valor": _r(t["monofasico"])})
    # vendas de NCM com regime diferenciado sem redução aplicada
    potenciais = []
    for g in grupos(db, sim):
        if g["papel"] == "venda" and g["sugestao"] and g["classe"] == "venda":
            potenciais.append((g["valor"] * pct * g["sugestao"]["reducao"] / 100, g))
    potenciais.sort(key=lambda x: -x[0])
    if potenciais:
        total = sum(x[0] for x in potenciais)
        exemplos = "; ".join(f"{g['descricao'][:40]} (NCM {g['codigo_formatado']}, até {g['sugestao']['reducao']:g}%)"
                             for _, g in potenciais[:3])
        pontos.append({"tipo": "economia", "titulo": "Produtos que podem ter redução ou alíquota zero",
                       "texto": f"{len(potenciais)} produtos vendidos têm NCM nos anexos da LC 214/2025, com redução se cumprirem "
                                f"a condição do anexo. Exemplos: {exemplos}. Se todos se enquadrarem, a economia seria de "
                                f"cerca de R$ {_br(total)} no ano. A simulação não aplicou essas reduções: marque na revisão "
                                "os que se enquadram.", "valor": _r(total)})
    cnae = _cnae(sim)
    if cnae.startswith(("5611", "5612")):
        pontos.append({"tipo": "oportunidade", "titulo": "Regime específico de bares e restaurantes",
                       "texto": "A atividade é de alimentação. A LC 214/2025 tem um regime específico para bares e restaurantes, "
                                "com redução de 40% nas alíquotas do IBS e da CBS. Confira com o contador se a empresa se enquadra."})
    if cnae.startswith(("1091", "4721")):
        pontos.append({"tipo": "oportunidade", "titulo": "Padaria e confeitaria",
                       "texto": "O pão francês está na cesta básica nacional (alíquota zero, Anexo I) e outros produtos de padaria "
                                "podem ter redução de 60% (Anexo VII). Se há consumo no local, o regime de bares e restaurantes "
                                "(redução de 40%) também pode valer para essa parte. Confira com o contador."})
    if cnae[:2] in {"69", "71", "73", "74", "75"} or cnae.startswith(("8630", "8650")):
        pontos.append({"tipo": "oportunidade", "titulo": "Profissão intelectual regulamentada",
                       "texto": "Serviços de profissões intelectuais regulamentadas (contabilidade, advocacia, engenharia, "
                                "arquitetura, medicina e outras) podem ter redução de 30% na CBS e no IBS, conforme a LC 214/2025, "
                                "desde que cumpram as condições. Confira com o contador."})
    if cnae[:2] == "86":
        pontos.append({"tipo": "oportunidade", "titulo": "Serviços de saúde",
                       "texto": "Serviços de saúde listados na LC 214/2025 têm redução de 60% nas alíquotas. Confira se os "
                                "serviços da empresa estão na lista (NBS do anexo)."})
    if cnae[:2] == "85":
        pontos.append({"tipo": "oportunidade", "titulo": "Serviços de educação",
                       "texto": "Serviços de educação listados na LC 214/2025 têm redução de 60% nas alíquotas. Confira se os "
                                "cursos da empresa estão na lista."})
    if sim.regime == "simples" and res.get("simples"):
        s = res["simples"]
        pontos.append({"tipo": "decisao", "titulo": "Ficar com tudo no DAS ou recolher CBS e IBS por fora",
                       "texto": f"{t['vendas_para_empresas_pct']:g}% das vendas foram para empresas (CNPJ). No DAS, a empresa "
                                f"paga cerca de R$ {_br(s['no_das'])} de CBS e IBS no ano e os clientes só aproveitam cerca de "
                                f"R$ {_br(s['credito_para_clientes_no_das'])} de crédito. Por fora, pagaria cerca de "
                                f"R$ {_br(s['por_fora'])} (já descontados os créditos das compras) e os clientes aproveitariam "
                                f"R$ {_br(s['credito_para_clientes_por_fora'])}. Quanto mais vende para empresas, mais pesa essa "
                                "escolha. Decida com o contador."})
    if t["saldo_credor_final"] > 0:
        pontos.append({"tipo": "atencao", "titulo": "Crédito acumulado",
                       "texto": f"No fim do ano sobraram R$ {_br(t['saldo_credor_final'])} de crédito (mais compras que vendas "
                                "tributadas, ou exportação). A LC 214/2025 prevê ressarcimento: vale planejar o pedido.",
                       "valor": t["saldo_credor_final"]})
    meses_vazios = [m["mes"] for m in res["meses"] if not m["receita"] and not m["reforma_credito"]]
    if meses_vazios and len(meses_vazios) < 12:
        pontos.append({"tipo": "dados", "titulo": "Meses sem notas",
                       "texto": "Não há notas em " + ", ".join(MESES[m - 1] for m in meses_vazios) +
                                ". Se houve movimento, envie os XMLs desses meses para a simulação ficar completa."})
    return pontos


MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]


def _br(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def limpar_itens(db: Session, sim: ReformaSimulacao, origem: str | None = None) -> None:
    q = delete(ReformaItem).where(ReformaItem.simulacao_id == sim.id)
    if origem:
        q = q.where(ReformaItem.origem == origem)
    db.execute(q)
    sim.resultado, sim.situacao = None, "montando"
    db.commit()
