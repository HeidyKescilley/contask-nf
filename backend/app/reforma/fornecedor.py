"""Check-up de fornecedor: nota de 0 a 100 (faixas A a E) para o risco de o fornecedor não pagar a CBS.

A CBS só vira crédito para quem compra quando o fornecedor paga o imposto (apuração assistida, a partir de 2027).
A nota só usa o que dá para comprovar em fonte pública:

| Critério | Pontos | Fonte |
| Certidão de débitos federais (CND) | 50 | Receita e PGFN, emitida na hora (app/reforma/cnd.py) |
| Tempo de CNPJ | 25 | cadastro do CNPJ |
| Cadastro estável | 15 | data da última mudança de situação no CNPJ |
| Capital social | 10 | cadastro do CNPJ (declarado pela empresa, por isso pesa pouco) |

Regras que impedem nota alta sem motivo:
- sem certidão válida não há nota: o resto sozinho não mostra se a empresa paga imposto;
- o que não foi informado vale zero, nunca é redistribuído para os outros critérios;
- tetos: certidão positiva, no máximo 25; certidão que a Receita não liberou, 40; positiva com
  efeitos de negativa, 75; empresa com menos de 6 meses,
  45; menos de 1 ano (ou sem data de abertura), 60;
- certidão dentro do prazo vale os pontos cheios, mesmo que a nova não tenha saído hoje pelo site da Receita. Só
  perde quando ela vence e a nova não sai (aí vira "não liberada");
- nota zero: situação cadastral diferente de ativa, ou sanção no CEIS ou no CNEP (Portal da Transparência).

O regime tributário não entra na nota: ele diz quanto crédito a compra gera, não se o fornecedor é confiável.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import brasilapi
from app.core import escritorios as regras
from app.core.config import config
from app.models import (
    CndConsulta, Empresa, FornecedorCheckup, FornecedorNota, NfeEntrada, Nota, ReformaItem, ReformaSimulacao,
)
from app.reforma import cnd

log = logging.getLogger(__name__)

PESOS = {"cnd": 50, "tempo": 25, "estabilidade": 15, "capital": 10}
FAIXAS = [(85, "A"), (70, "B"), (50, "C"), (30, "D"), (0, "E")]
SIGNIFICADO = {"A": "Baixo risco", "B": "Risco moderado", "C": "Atenção", "D": "Risco alto", "E": "Evitar"}
# resultado da certidão: (nome, pontos, teto da nota)
CND_RESULTADOS = {
    "negativa": ("Certidão negativa: sem débitos", 50, 100),
    "positiva_efeito_negativa": ("Positiva com efeitos de negativa: deve, mas está parcelado ou suspenso", 35, 75),
    "negativa_nao_renovada": ("Certidão negativa dentro do prazo: sem débitos", 50, 100),
    "efeito_negativa_nao_renovada": (
        "Positiva com efeitos de negativa dentro do prazo: deve, mas está parcelado ou suspenso", 35, 75),
    "positiva": ("Certidão positiva: com débitos", 0, 25),
    "nao_liberada": ("A Receita não liberou a certidão: há pendência", 0, 40),
}
REAPROVEITA_DIAS = 30  # check-up repetido usa a certidão deste prazo, sem gastar outra
URL_TRANSPARENCIA = "https://api.portaldatransparencia.gov.br/api-de-dados/{base}"
REVISAR_DIAS = 30

# Injetáveis nos testes
consultar_cnpj: Callable[[str], dict] = brasilapi.consultar


def faixa(nota: int) -> str:
    return next(f for limite, f in FAIXAS if nota >= limite)


def _encerrada(fim) -> bool:
    """Sanção com data de fim (dd/mm/aaaa) já passada não reprova o fornecedor."""
    try:
        return datetime.strptime(str(fim or ""), "%d/%m/%Y").date() < regras.hoje()
    except ValueError:
        return False


def _sancoes(cnpj: str) -> list[dict] | None:
    """Sanções no CEIS e no CNEP; None se a chave não está configurada ou a API não respondeu."""
    chave = config().transparencia_chave
    if not chave:
        return None
    achadas = []
    try:
        with httpx.Client(timeout=10, headers={"chave-api-dados": chave.get_secret_value(), "Accept": "application/json"}) as c:
            for base in ("ceis", "cnep"):
                r = c.get(URL_TRANSPARENCIA.format(base=base), params={"cnpjSancionado": cnpj, "pagina": 1})
                if r.status_code != 200:
                    return None
                for s in r.json() or []:
                    if _encerrada(s.get("dataFimSancao")):
                        continue
                    achadas.append({"cadastro": base.upper(),
                                    "tipo": ((s.get("tipoSancao") or {}).get("descricaoResumida") or "Sanção")[:120],
                                    "orgao": ((s.get("orgaoSancionador") or {}).get("nome") or "")[:120],
                                    "fim": s.get("dataFimSancao")})
    except (httpx.HTTPError, ValueError):
        return None
    return achadas


def _anos(inicio: str | None, hoje: date) -> float | None:
    try:
        d = date.fromisoformat((inicio or "")[:10])
    except ValueError:
        return None
    return (hoje - d).days / 365.25


def _iso(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _cnd_vigente(cert: dict | None, hoje: date) -> dict | None:
    """Só vale a certidão que o sistema consultou e que ainda está no prazo."""
    if not cert or cert.get("resultado") not in CND_RESULTADOS or not cert.get("consulta_id"):
        return None
    # A positiva e a não liberada não têm validade: vale como retrato do dia por 30 dias
    validade = _iso(cert.get("validade")) or (_iso(cert.get("data")) or hoje) + timedelta(days=REAPROVEITA_DIAS)
    return cert if validade >= hoje else None


def _reais(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _credito(dados: dict) -> dict:
    """Quanto crédito a compra deste fornecedor gera (não entra na nota)."""
    if dados.get("opcao_pelo_mei"):
        return {"nivel": "baixo", "regime": "MEI", "texto": "Compra de MEI gera pouco ou nenhum crédito de CBS e IBS."}
    if dados.get("opcao_pelo_simples"):
        return {"nivel": "parcial", "regime": "Simples Nacional",
                "texto": "O crédito é só o que o fornecedor recolhe no DAS, salvo se ele optar por pagar a CBS e o IBS por "
                         "fora. Pergunte ao fornecedor."}
    return {"nivel": "integral", "regime": "Fora do Simples",
            "texto": "O cadastro público não mostra opção pelo Simples: a compra gera crédito da CBS e do IBS destacados "
                     "na nota. Confirme o regime com o fornecedor."}


def avaliar(dados: dict, cert: dict | None, sancoes: list[dict] | None, hoje: date) -> dict:
    fatores, tetos = [], []

    def fator(chave, nome, pontos, resultado, explicacao):
        fatores.append({"chave": chave, "nome": nome, "peso": PESOS.get(chave, 0), "pontos": pontos,
                        "resultado": resultado, "explicacao": explicacao})

    situacao = (dados.get("descricao_situacao_cadastral") or "").upper() or None
    eliminatorio = None
    if situacao and situacao != "ATIVA":
        eliminatorio = f"Situação cadastral {situacao.lower()}: a empresa não pode emitir nota válida."
    if sancoes:
        eliminatorio = eliminatorio or "Empresa com sanção no cadastro de inidôneas ou punidas (CEIS/CNEP)."

    vig = _cnd_vigente(cert, hoje)
    if vig:
        nome, pts, teto = CND_RESULTADOS[vig["resultado"]]
        emitida, validade = _iso(vig.get("data")), _iso(vig.get("validade"))
        fator("cnd", "Certidão de débitos federais (CND)", pts, nome,
              f"{'Consultada na Receita e na' if vig['resultado'] == 'nao_liberada' else 'Emitida pela Receita e pela'} PGFN"
              f"{f' em {emitida:%d/%m/%Y}' if emitida else ''}. " + (
                  "A Receita informou que os dados são insuficientes para emitir a certidão pela internet. Pode ser "
                  "débito, declaração em atraso ou cadastro desatualizado: peça a certidão ao fornecedor antes de comprar."
                  if vig["resultado"] == "nao_liberada" else
                  f"Continua valendo{f' até {validade:%d/%m/%Y}' if validade else ''}. O site da Receita não emitiu uma nova "
                  "nesta consulta, e isso não tira pontos enquanto a atual estiver no prazo. Se ela vencer sem que a nova "
                  "saia, a nota cai."
                  if vig["resultado"] in cnd.RENOVACAO_RECUSADA.values() else
                  "Débito com a Receita é o maior sinal de que o fornecedor pode não pagar a CBS e o seu crédito não "
                  "ser liberado."))
        if teto < 100:
            tetos.append((teto, {"positiva": "empresa com débitos federais",
                                 "nao_liberada": "a Receita não liberou a certidão"}.get(
                                     vig["resultado"], "débitos federais parcelados ou suspensos")))
    else:
        fator("cnd", "Certidão de débitos federais (CND)", None,
              "Não consultada" if not cert or not cert.get("consulta_id") else
              "Vencida" if cert["resultado"] in CND_RESULTADOS else "A Receita não trata este CNPJ como contribuinte",
              "Sem a certidão não dá para saber se a empresa paga os impostos, então não há nota.")

    abertura = _iso(dados.get("data_inicio_atividade"))
    anos = _anos(dados.get("data_inicio_atividade"), hoje)
    if anos is None:
        fator("tempo", "Tempo de CNPJ", 0, "Sem data de abertura", "A data de abertura não veio no cadastro público.")
        tetos.append((60, "data de abertura desconhecida"))
    else:
        pts = 0 if anos < 0.5 else 5 if anos < 1 else 10 if anos < 2 else 17 if anos < 5 else 22 if anos < 10 else 25
        texto = f"{int(anos * 12)} meses" if anos < 2 else f"{int(anos)} anos"
        fator("tempo", "Tempo de CNPJ", pts, f"Aberta há {texto}",
              "Empresa com menos de 2 anos tem pouco histórico e pede mais atenção." if anos < 2 else
              "Quanto mais tempo em atividade, menor o risco. A pontuação máxima é a partir de 10 anos.")
        if anos < 1:
            tetos.append((45, "empresa aberta há menos de 6 meses") if anos < 0.5 else (60, "empresa aberta há menos de 1 ano"))

    desde, mudou = _iso(dados.get("data_situacao_cadastral")), _anos(dados.get("data_situacao_cadastral"), hoje)
    if desde is None:
        fator("estabilidade", "Cadastro estável", 0, "Sem informação", "O cadastro público não traz a data da situação atual.")
    elif abertura is not None and (desde - abertura).days <= 30:
        fator("estabilidade", "Cadastro estável", 15 if anos >= 1 else 5, "Ativa desde a abertura",
              "Sem mudança de situação no cadastro da Receita desde a abertura.")
    else:
        pts = 3 if mudou < 1 else 8 if mudou < 3 else 12 if mudou < 5 else 15
        fator("estabilidade", "Cadastro estável", pts, f"Situação atual desde {desde:%d/%m/%Y}",
              "A situação do CNPJ mudou há pouco tempo: pode ter sido reativado depois de suspenso ou inapto."
              if mudou < 3 else "Sem mudança recente na situação do CNPJ.")

    capital = float(dados.get("capital_social") or 0)
    if not capital:
        fator("capital", "Capital social", 0, "Não informado", "O cadastro público não informa capital social.")
    else:
        pts = 10 if capital >= 500_000 else 8 if capital >= 100_000 else 5 if capital >= 20_000 else 2
        fator("capital", "Capital social", pts, _reais(capital),
              "É declarado pela própria empresa, por isso pesa pouco. A pontuação máxima é a partir de R$ 500 mil.")

    if sancoes is None:
        fator("sancoes", "Sanções (CEIS e CNEP)", None, "Não consultado",
              "A consulta ao Portal da Transparência não está disponível agora. Não altera a nota.")
    else:
        fator("sancoes", "Sanções (CEIS e CNEP)", None, f"{len(sancoes)} sanção(ões)" if sancoes else "Nenhuma",
              "; ".join(f"{s['cadastro']}: {s['tipo']} ({s['orgao']})" for s in sancoes[:3]) or
              "Sem registro de empresa inidônea ou punida.")

    nota, limite = None, None
    if eliminatorio:
        nota = 0
    elif vig:
        nota = sum(f["pontos"] or 0 for f in fatores if f["peso"])
        if tetos and nota > min(tetos)[0]:
            teto, motivo = min(tetos)
            limite = f"Os critérios somam {nota}, mas a nota para em {teto}: {motivo}."
            nota = teto
    letra = faixa(nota) if nota is not None else None
    return {"nota": nota, "faixa": letra, "significado": SIGNIFICADO[letra] if letra else "Sem nota: falta a certidão",
            "parcial": nota is None, "limite_nota": limite, "eliminatorio": eliminatorio, "fatores": fatores,
            "credito": _credito(dados)}


def _historico_local(db: Session, escritorio_id: int, cnpj: str) -> dict:
    empresas = select(Empresa.id).where(Empresa.escritorio_id == escritorio_id)
    nfe = db.execute(select(func.count(), func.sum(NfeEntrada.valor_total)).where(
        NfeEntrada.empresa_id.in_(empresas), NfeEntrada.emitente_doc == cnpj)).one()
    nfse = db.execute(select(func.count(), func.sum(Nota.valor_servico)).where(
        Nota.empresa_id.in_(empresas), Nota.papel == "tomada", Nota.prestador_doc == cnpj, Nota.status == "autorizada")).one()
    return {"notas": int((nfe[0] or 0) + (nfse[0] or 0)), "valor": float((nfe[1] or 0) + (nfse[1] or 0))}


def _dados_publicos(bruto: dict) -> dict:
    campos = ("razao_social", "nome_fantasia", "descricao_situacao_cadastral", "data_situacao_cadastral",
              "data_inicio_atividade", "opcao_pelo_simples", "data_opcao_pelo_simples", "opcao_pelo_mei", "capital_social",
              "porte", "natureza_juridica", "cnae_fiscal", "cnae_fiscal_descricao", "municipio", "uf")
    return {k: bruto.get(k) for k in campos}


def checar(db: Session, escritorio_id: int, cnpj: str, usuario_id: int | None, hoje: date | None = None,
           empresa: str | None = None) -> FornecedorCheckup:
    """Atualiza os dados públicos e a nota. Não consulta a certidão (concluir_certidao): aqui nada tem custo."""
    hoje = hoje or regras.hoje()
    dados = _dados_publicos(consultar_cnpj(cnpj)["bruto"])  # BrasilApiErro sobe para a rota
    dados["sancoes"] = _sancoes(cnpj)
    dados["no_contask"] = _historico_local(db, escritorio_id, cnpj)
    c = db.scalar(select(FornecedorCheckup).where(FornecedorCheckup.escritorio_id == escritorio_id,
                                                  FornecedorCheckup.cnpj == cnpj))
    if c is None:
        c = FornecedorCheckup(escritorio_id=escritorio_id, cnpj=cnpj, criado_por_id=usuario_id, historico=[])
        db.add(c)
    if empresa and empresa not in (c.empresas or []):
        c.empresas = [*(c.empresas or []), empresa]
    _aplicar(c, dados, hoje)
    db.commit()
    return c


def _aplicar(c: FornecedorCheckup, dados: dict, hoje: date) -> None:
    r = avaliar(dados, c.cnd, dados.get("sancoes"), hoje)
    c.nome = (dados.get("razao_social") or c.nome or "")[:200] or None
    c.dados, c.fatores = dados, r["fatores"]
    c.nota, c.faixa, c.parcial = r["nota"], r["faixa"], r["parcial"]
    if r["nota"] is not None:
        antes = [h for h in (c.historico or []) if h["data"] != hoje.isoformat()]
        c.historico = [*antes, {"data": hoje.isoformat(), "nota": r["nota"]}][-24:]
    c.consultado_em = datetime.now(timezone.utc)


def precisa_certidao(c: FornecedorCheckup, forcar: bool = False) -> bool:
    """Não gasta certidão à toa: empresa já reprovada, certidão de hoje ou (sem forçar) dos últimos 30 dias."""
    d, hoje = c.dados or {}, regras.hoje()
    if d.get("sancoes") or (d.get("descricao_situacao_cadastral") or "ATIVA").upper() != "ATIVA":
        return False
    consultada = _iso((c.cnd or {}).get("consultada_em"))
    if consultada is None:
        return True
    return (hoje - consultada).days >= (1 if forcar else REAPROVEITA_DIAS)


def _certidoes_recentes(escritorio_id: int):
    return select(CndConsulta).where(CndConsulta.escritorio_id == escritorio_id, CndConsulta.situacao == "ok",
                                     CndConsulta.criado_em >= datetime.now(timezone.utc) - timedelta(days=REAPROVEITA_DIAS))


def raizes_com_certidao(db: Session, escritorio_id: int) -> set[str]:
    return {q.cnpj[:8] for q in db.scalars(_certidoes_recentes(escritorio_id))}


def aproveitar_certidao(db: Session, c: FornecedorCheckup) -> bool:
    """A certidão sai no CNPJ da matriz e vale para as filiais: usa a que a conta já pediu há menos de 30 dias."""
    q = db.scalar(_certidoes_recentes(c.escritorio_id).where(CndConsulta.cnpj.startswith(c.cnpj[:8]))
                  .order_by(CndConsulta.id.desc()).limit(1))
    if q is None:
        return False
    _guardar_certidao(c, q, q.criado_em.replace(tzinfo=timezone.utc).astimezone(regras.BRASILIA).date())
    db.commit()
    return True


def _guardar_certidao(c: FornecedorCheckup, q: CndConsulta, consultada: date) -> None:
    c.cnd = {"resultado": q.resultado, "data": (q.emissao or consultada).isoformat(), "consultada_em": consultada.isoformat(),
             "validade": q.validade.isoformat() if q.validade else None, "protocolo": q.protocolo,
             "consulta_id": q.id, "tem_pdf": q.tem_pdf}
    _aplicar(c, c.dados or {}, regras.hoje())


def concluir_certidao(db: Session, consulta_id: int) -> FornecedorCheckup | None:
    """Faz a consulta reservada e recalcula a nota (roda depois da resposta, em segundo plano)."""
    q = cnd.executar(db, consulta_id)
    if q is None:
        return None
    c = db.scalar(select(FornecedorCheckup).where(FornecedorCheckup.escritorio_id == q.escritorio_id,
                                                  FornecedorCheckup.cnpj == q.cnpj))
    if c is None or q.situacao != "ok":
        return c
    _guardar_certidao(c, q, regras.hoje())
    db.commit()
    return c


def situacao_atual(c: FornecedorCheckup) -> tuple[int | None, str | None]:
    """Nota e faixa de hoje: a certidão pode ter vencido depois do último check-up."""
    r = avaliar(c.dados or {}, c.cnd, (c.dados or {}).get("sancoes"), regras.hoje())
    return r["nota"], r["faixa"]


def json_checkup(c: FornecedorCheckup, consulta: CndConsulta | None = None) -> dict:
    d, hoje = c.dados or {}, regras.hoje()
    consultando = cnd.em_andamento(consulta)
    parou = consulta is not None and not consultando and consulta.situacao != "ok"
    cert = None
    if c.cnd and c.cnd.get("consulta_id"):
        nome = CND_RESULTADOS[c.cnd["resultado"]][0] if c.cnd["resultado"] in CND_RESULTADOS else "A Receita não trata este CNPJ como contribuinte"
        cert = {**c.cnd, "nome": nome, "vencida": c.cnd["resultado"] in CND_RESULTADOS and _cnd_vigente(c.cnd, hoje) is None}
    return {"id": c.id, "cnpj": c.cnpj, "nome": c.nome, "nome_fantasia": d.get("nome_fantasia"),
            **avaliar(d, c.cnd, d.get("sancoes"), hoje), "cnd": cert, "cnd_consultando": consultando,
            "cnd_erro": (consulta.erro or "A consulta da certidão foi interrompida. Tente de novo.") if parou else None,
            "historico": [{**h, "faixa": faixa(h["nota"])} for h in c.historico or []],
            "vigiar": c.vigiar, "consultado_em": c.consultado_em.isoformat() if c.consultado_em else None,
            "situacao": d.get("descricao_situacao_cadastral"), "abertura": d.get("data_inicio_atividade"),
            "atividade": d.get("cnae_fiscal_descricao"), "cidade": " / ".join(x for x in (d.get("municipio"), d.get("uf")) if x),
            "no_contask": d.get("no_contask")}


def _compra(xml: bytes) -> tuple | None:
    """(primeiro item, valor) da nota de compra de empresa para empresa. Nota para pessoa física, cupom sem CNPJ,
    devolução, remessa e evento devolvem None."""
    from app.reforma.simulador import papel_e_classe
    from app.reforma.xmls import ler
    itens = []
    for i in ler(xml):
        if len(i.emitente_doc or "") != 14 or len(i.destinatario_doc or "") != 14 or i.emitente_doc == i.destinatario_doc:
            return None
        papel, classe, _origem = papel_e_classe(i, i.destinatario_doc, "") or ("", "", "")
        if papel == "compra" and classe != "ignorar":
            itens.append(i)
    return (itens[0], sum((i.valor for i in itens), Decimal("0"))) if itens else None


def importar_xmls(db: Session, escritorio_id: int, arquivos: list[tuple[str, bytes]]) -> dict:
    """Fornecedores das notas de compra enviadas (XML, ZIP ou RAR). Guarda só fornecedor, comprador, data e valor."""
    from app.fiscal.importacao import _Contador, extrair
    vistas = set(db.scalars(select(FornecedorNota.chave).where(FornecedorNota.escritorio_id == escritorio_id)))
    antes = {f["cnpj"] for f in fornecedores_das_notas(db, escritorio_id, None)}
    db.commit()
    cont, lidos, repetidas, fora, novas = _Contador(), 0, 0, 0, []
    for nome, dados in arquivos:
        for _n, xml in extrair(nome, dados, 0, cont):
            lidos += 1
            achada = _compra(xml)
            if achada is None:
                fora += 1
                continue
            n, valor = achada
            if n.chave[:50] in vistas:
                repetidas += 1
                continue
            vistas.add(n.chave[:50])
            novas.append(FornecedorNota(escritorio_id=escritorio_id, chave=n.chave[:50], cnpj=n.emitente_doc,
                                        nome=(n.emitente_nome or "")[:200] or None, comprador=n.destinatario_doc,
                                        comprador_nome=(n.destinatario_nome or "")[:200] or None, data=n.data, valor=valor))
    db.add_all(novas)
    db.commit()
    depois = {f["cnpj"] for f in fornecedores_das_notas(db, escritorio_id, None)}
    return {"xmls": lidos, "notas": len(novas), "repetidas": repetidas, "ignorados": fora, "novos": len(depois - antes),
            "fornecedores": len({n.cnpj for n in novas} & depois), "compradores": sorted({n.comprador for n in novas})}


def compradores(db: Session, escritorio_id: int) -> list[dict]:
    """Empresas que compram nos XMLs enviados (aqui ou no simulador): a conta só da reforma escolhe entre elas."""
    nomes: dict[str, str | None] = {}
    for doc, nome in db.execute(select(ReformaSimulacao.cnpj, ReformaSimulacao.nome).where(ReformaSimulacao.escritorio_id == escritorio_id)):
        nomes.setdefault(doc, nome)
    for doc, nome in db.execute(select(FornecedorNota.comprador, func.max(FornecedorNota.comprador_nome)).where(
            FornecedorNota.escritorio_id == escritorio_id).group_by(FornecedorNota.comprador)):
        nomes[doc] = nomes.get(doc) or nome
    return sorted(({"cnpj": d, "nome": n} for d, n in nomes.items()), key=lambda x: x["nome"] or x["cnpj"])


def fornecedores_das_notas(db: Session, escritorio_id: int, limite: int | None = 500, empresa: str | None = None) -> list[dict]:
    """Fornecedores das notas de entrada, dos serviços tomados e dos XMLs enviados, dos que mais venderam.
    `empresa` (CNPJ): só as compras dela. Sem ela, as de todas as empresas da conta."""
    empresas = select(Empresa.id).where(Empresa.escritorio_id == escritorio_id)
    if empresa:
        empresas = empresas.where(Empresa.cnpj == empresa)
        # Outra empresa da conta pode ser fornecedora desta: só ela mesma fica de fora
        fora = {empresa}
    else:
        fora = set(db.scalars(select(Empresa.cnpj).where(Empresa.escritorio_id == escritorio_id)))
    soma: dict[str, dict] = {}
    for doc, nome, n, v in db.execute(select(NfeEntrada.emitente_doc, func.max(NfeEntrada.emitente_nome), func.count(),
                                             func.sum(NfeEntrada.valor_total)).where(NfeEntrada.empresa_id.in_(empresas))
                                      .group_by(NfeEntrada.emitente_doc)):
        if doc and len(doc) == 14 and doc not in fora:
            soma[doc] = {"cnpj": doc, "nome": nome, "notas": n, "valor": float(v or 0)}
    for doc, nome, n, v in db.execute(select(Nota.prestador_doc, func.max(Nota.emitente_nome), func.count(),
                                             func.sum(Nota.valor_servico)).where(
            Nota.empresa_id.in_(empresas), Nota.papel == "tomada", Nota.status == "autorizada").group_by(Nota.prestador_doc)):
        if doc and len(doc) == 14 and doc not in fora:
            x = soma.setdefault(doc, {"cnpj": doc, "nome": nome, "notas": 0, "valor": 0.0})
            x["notas"] += n
            x["valor"] += float(v or 0)
    # Compras dos XMLs enviados ao simulador: só quem ainda não apareceu nas notas do sistema
    do_sistema = set(soma)
    q = (select(ReformaItem.contraparte_doc, func.max(ReformaItem.contraparte_nome), func.count(func.distinct(ReformaItem.chave)),
                func.sum(ReformaItem.valor)).join(ReformaSimulacao, ReformaSimulacao.id == ReformaItem.simulacao_id)
         .where(ReformaSimulacao.escritorio_id == escritorio_id, ReformaItem.papel == "compra").group_by(ReformaItem.contraparte_doc))
    for doc, nome, n, v in db.execute(q.where(ReformaSimulacao.cnpj == empresa) if empresa else q):
        if doc and len(doc) == 14 and doc not in fora and doc not in do_sistema:
            soma[doc] = {"cnpj": doc, "nome": nome, "notas": n, "valor": float(v or 0)}
    # XMLs enviados na tela do check-up. Quem também compra nas notas enviadas é a própria empresa, não fornecedor
    da_conta = FornecedorNota.escritorio_id == escritorio_id
    if not empresa:
        fora |= set(db.scalars(select(FornecedorNota.comprador).where(da_conta).distinct()))
    q = select(FornecedorNota.cnpj, func.max(FornecedorNota.nome), func.count(), func.sum(FornecedorNota.valor)).where(da_conta)
    for doc, nome, n, v in db.execute((q.where(FornecedorNota.comprador == empresa) if empresa else q).group_by(FornecedorNota.cnpj)):
        if doc in fora:
            continue
        if doc not in soma:
            soma[doc] = {"cnpj": doc, "nome": nome, "notas": n, "valor": float(v or 0), "importado": True}
        elif doc not in do_sistema and float(v or 0) > soma[doc]["valor"]:
            soma[doc] |= {"notas": n, "valor": float(v or 0)}  # as mesmas notas podem estar no simulador: não soma
    return sorted(soma.values(), key=lambda x: -x["valor"])[:limite]


def revisar_vigiados(db: Session, limite: int = 20) -> list[tuple[FornecedorCheckup, int | None]]:
    """Refaz o check-up dos fornecedores vigiados há mais de 30 dias, com certidão nova (gasta 1 do plano).
    Devolve [(check-up, nota anterior)]. Conta bloqueada (teste vencido, mensalidade em aberto) não gasta nada."""
    corte = datetime.now(timezone.utc) - timedelta(days=REVISAR_DIAS)
    q = select(FornecedorCheckup).where(FornecedorCheckup.vigiar.is_(True), FornecedorCheckup.consultado_em < corte)
    fora = regras.ids_bloqueados(db)
    if fora:
        q = q.where(FornecedorCheckup.escritorio_id.not_in(fora))
    alvos = [(c.id, c.escritorio_id, c.cnpj, c.nota) for c in db.scalars(q.limit(limite))]
    db.commit()
    feitos = []
    for cid, esc_id, doc, antes in alvos:
        try:
            c = checar(db, esc_id, doc, None)
            if cnd.ligada() and precisa_certidao(c, forcar=True):
                try:
                    concluir_certidao(db, cnd.reservar(db, esc_id, doc, "vigilancia").id)
                except cnd.LimiteCnd as e:
                    cnd.registrar_falta(db, esc_id, doc, f"A certidão deste mês não foi renovada. {e}")
            feitos.append((db.get(FornecedorCheckup, cid), antes))
        except brasilapi.BrasilApiErro:
            db.rollback()
    return feitos
