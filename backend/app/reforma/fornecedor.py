"""Check-up de fornecedor: nota de 0 a 100 (faixas A a E) para o risco de o fornecedor não gerar crédito de CBS.

A CBS só vira crédito para quem compra quando o fornecedor paga o imposto (apuração assistida, a partir de 2027).
Os fatores medem a chance de ele pagar em dia:

| Fator | Peso | Fonte |
| CND federal (Receita e PGFN) | 35 | informada pela pessoa (o site da Receita tem captcha) ou consulta contratada |
| Tempo de CNPJ | 25 | dados públicos do CNPJ (BrasilAPI) |
| Regime tributário | 15 | dados públicos do CNPJ e do Simples |
| Histórico de pagamento | 15 | apuração assistida, a partir de 2027 (ainda sem dados) |
| Capital social | 10 | dados públicos do CNPJ |

Eliminatórios (nota 0): situação cadastral diferente de ativa e sanção no CEIS ou no CNEP (Portal da Transparência).
Fator sem dado fica de fora e a nota é proporcional aos que existem ("nota parcial").
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Callable

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import brasilapi
from app.core.config import config
from app.models import Empresa, FornecedorCheckup, NfeEntrada, Nota

log = logging.getLogger(__name__)

PESOS = {"cnd": 35, "tempo": 25, "regime": 15, "historico": 15, "capital": 10}
FAIXAS = [(85, "A"), (70, "B"), (50, "C"), (30, "D"), (0, "E")]
SIGNIFICADO = {"A": "Baixo risco", "B": "Risco moderado", "C": "Atenção", "D": "Risco alto", "E": "Evitar"}
CND_RESULTADOS = {
    "negativa": ("Certidão negativa", 35),
    "positiva_efeito_negativa": ("Positiva com efeitos de negativa", 20),
    "positiva": ("Certidão positiva (com débitos)", 0),
    "nao_emitida": ("A certidão não sai pelo site", 0),
}
VALIDADE_CND_DIAS = 180
URL_EMITIR_CND = "https://servicos.receitafederal.gov.br/servico/certidoes/#/home/cnpj"
URL_TRANSPARENCIA = "https://api.portaldatransparencia.gov.br/api-de-dados/{base}"
REVISAR_DIAS = 30

# Injetáveis nos testes
consultar_cnpj: Callable[[str], dict] = brasilapi.consultar
# Consulta automática de CND contratada (Serpro ou intermediário): cnpj -> {"resultado", "validade", "fonte"}.
# None até haver contrato: a pessoa informa o resultado que viu no site da Receita.
consultar_cnd: Callable[[str], dict | None] | None = None


def faixa(nota: int) -> str:
    return next(f for limite, f in FAIXAS if nota >= limite)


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


def _cnd_vigente(cnd: dict | None, hoje: date) -> dict | None:
    if not cnd or cnd.get("resultado") not in CND_RESULTADOS:
        return None
    try:
        validade = date.fromisoformat(cnd.get("validade") or "")
    except ValueError:
        validade = None
    if validade and validade < hoje:
        return None
    return cnd


def avaliar(dados: dict, cnd: dict | None, sancoes: list[dict] | None, hoje: date) -> dict:
    fatores = []

    def fator(chave, nome, pontos, resultado, explicacao):
        fatores.append({"chave": chave, "nome": nome, "peso": PESOS.get(chave, 0), "pontos": pontos,
                        "resultado": resultado, "explicacao": explicacao})

    situacao = (dados.get("descricao_situacao_cadastral") or "").upper() or None
    eliminatorio = None
    if situacao and situacao != "ATIVA":
        eliminatorio = f"Situação cadastral {situacao.lower()}: a empresa não pode emitir nota válida."
    if sancoes:
        eliminatorio = eliminatorio or "Empresa com sanção no cadastro de inidôneas ou punidas (CEIS/CNEP)."

    vig = _cnd_vigente(cnd, hoje)
    if vig:
        nome, pts = CND_RESULTADOS[vig["resultado"]]
        quando = vig.get("data") and date.fromisoformat(vig["data"]).strftime("%d/%m/%Y")
        fonte = "informada por quem consultou" if vig.get("fonte") == "pessoa" else (vig.get("fonte") or "consulta")
        fator("cnd", "Certidão negativa federal (CND)", pts, nome,
              f"{nome}{f' em {quando}' if quando else ''} ({fonte}). Débito com a Receita é o maior sinal de que o "
              "fornecedor pode não pagar a CBS e o crédito não ser liberado.")
    else:
        fator("cnd", "Certidão negativa federal (CND)", None,
              "Vencida" if cnd else "Não consultada",
              "Emita a certidão no site da Receita e informe o resultado aqui. É o fator de maior peso.")

    anos = _anos(dados.get("data_inicio_atividade"), hoje)
    if anos is None:
        fator("tempo", "Tempo de CNPJ", None, "Sem data de abertura", "A data de abertura não veio nos dados públicos.")
    else:
        pts = 0 if anos < 0.5 else 8 if anos < 1 else 15 if anos < 2 else 22 if anos < 5 else 25
        texto = f"{int(anos * 12)} meses" if anos < 2 else f"{anos:.0f} anos".replace(".", ",")
        fator("tempo", "Tempo de CNPJ", pts, f"Aberto há {texto}",
              "Empresa com menos de 2 anos tem pouco histórico de pagamento e pede mais atenção." if anos < 2 else
              "Tempo de empresa reduz o risco de inadimplência.")

    mei, simples = dados.get("opcao_pelo_mei"), dados.get("opcao_pelo_simples")
    if mei:
        fator("regime", "Regime tributário", 3, "MEI", "MEI gera pouco crédito de CBS e IBS para quem compra.")
    elif simples:
        fator("regime", "Regime tributário", 6, "Simples Nacional",
              "No Simples, o crédito para quem compra é só o que o fornecedor recolhe no DAS, salvo se ele optar por "
              "recolher a CBS e o IBS por fora. Pergunte ao fornecedor.")
    elif simples is False:
        fator("regime", "Regime tributário", 15, "Regime regular (Lucro Presumido ou Real)",
              "Gera crédito integral da CBS e do IBS destacados na nota.")
    else:
        fator("regime", "Regime tributário", None, "Não informado", "Os dados públicos não informam o regime.")

    fator("historico", "Histórico de pagamento da CBS", None, "Começa em 2027",
          "Com a apuração assistida, o Contask vai mostrar se os débitos deste fornecedor foram pagos.")

    capital = dados.get("capital_social")
    if capital is None:
        fator("capital", "Capital social", None, "Não informado", "Os dados públicos não informam o capital.")
    else:
        capital = float(capital or 0)
        pts = 10 if capital >= 100_000 else 6 if capital >= 10_000 else 3 if capital > 0 else 0
        fator("capital", "Capital social", pts, f"R$ {capital:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
              "Capital baixo não é problema sozinho, mas reduz a garantia de quem compra.")

    if sancoes is None:
        fatores.append({"chave": "sancoes", "nome": "Sanções (CEIS e CNEP)", "peso": 0, "pontos": None,
                        "resultado": "Não consultado", "explicacao": "A consulta ao Portal da Transparência não está ligada."})
    else:
        fatores.append({"chave": "sancoes", "nome": "Sanções (CEIS e CNEP)", "peso": 0, "pontos": None,
                        "resultado": f"{len(sancoes)} sanção(ões)" if sancoes else "Nenhuma",
                        "explicacao": "; ".join(f"{s['cadastro']}: {s['tipo']} ({s['orgao']})" for s in sancoes[:3]) or
                                      "Sem registro de empresa inidônea ou punida."})

    com_dado = [f for f in fatores if f["peso"] and f["pontos"] is not None]
    peso_total = sum(f["peso"] for f in com_dado)
    nota = 0 if eliminatorio else round(sum(f["pontos"] for f in com_dado) / peso_total * 100) if peso_total else 0
    parcial = any(f["peso"] and f["pontos"] is None and f["chave"] != "historico" for f in fatores)
    f = faixa(nota)
    return {"nota": nota, "faixa": f, "significado": SIGNIFICADO[f], "parcial": parcial, "eliminatorio": eliminatorio,
            "fatores": fatores}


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


def checar(db: Session, escritorio_id: int, cnpj: str, usuario_id: int | None, hoje: date | None = None) -> FornecedorCheckup:
    hoje = hoje or datetime.now(timezone.utc).date()
    c = db.scalar(select(FornecedorCheckup).where(FornecedorCheckup.escritorio_id == escritorio_id,
                                                  FornecedorCheckup.cnpj == cnpj))
    bruto = consultar_cnpj(cnpj)["bruto"]  # BrasilApiErro sobe para a rota
    dados = _dados_publicos(bruto)
    if c is None:
        c = FornecedorCheckup(escritorio_id=escritorio_id, cnpj=cnpj, criado_por_id=usuario_id, historico=[])
        db.add(c)
    if consultar_cnd is not None:
        try:
            auto = consultar_cnd(cnpj)
            if auto:
                c.cnd = {**auto, "data": hoje.isoformat()}
        except Exception:  # noqa: BLE001 - a consulta contratada falhar não impede o check-up
            log.warning("Consulta automática de CND falhou para um fornecedor")
    sancoes = _sancoes(cnpj)
    dados["sancoes"] = sancoes
    dados["no_contask"] = _historico_local(db, escritorio_id, cnpj)
    _aplicar(c, dados, hoje)
    db.commit()
    return c


def _aplicar(c: FornecedorCheckup, dados: dict, hoje: date) -> None:
    r = avaliar(dados, c.cnd, dados.get("sancoes"), hoje)
    c.nome = (dados.get("razao_social") or c.nome or "")[:200] or None
    c.dados, c.fatores = dados, r["fatores"]
    c.nota, c.faixa, c.parcial = r["nota"], r["faixa"], r["parcial"]
    c.dados = {**dados, "eliminatorio": r["eliminatorio"]}
    hist = list(c.historico or [])
    if not hist or hist[-1]["data"] != hoje.isoformat():
        hist.append({"data": hoje.isoformat(), "nota": r["nota"]})
    else:
        hist[-1]["nota"] = r["nota"]
    c.historico = hist[-24:]
    c.consultado_em = datetime.now(timezone.utc)


def informar_cnd(db: Session, c: FornecedorCheckup, resultado: str, data_emissao: date, validade: date | None,
                 hoje: date | None = None) -> FornecedorCheckup:
    if resultado not in CND_RESULTADOS:
        raise ValueError("Resultado de certidão desconhecido.")
    hoje = hoje or datetime.now(timezone.utc).date()
    validade = validade or (data_emissao + timedelta(days=VALIDADE_CND_DIAS) if resultado != "nao_emitida" else hoje + timedelta(days=30))
    c.cnd = {"resultado": resultado, "data": data_emissao.isoformat(), "validade": validade.isoformat(), "fonte": "pessoa"}
    _aplicar(c, {k: v for k, v in (c.dados or {}).items() if k != "eliminatorio"}, hoje)
    db.commit()
    return c


def json_checkup(c: FornecedorCheckup) -> dict:
    d = c.dados or {}
    return {"id": c.id, "cnpj": c.cnpj, "nome": c.nome, "nome_fantasia": d.get("nome_fantasia"), "nota": c.nota,
            "faixa": c.faixa, "significado": SIGNIFICADO.get(c.faixa or "", ""), "parcial": c.parcial,
            "eliminatorio": d.get("eliminatorio"), "fatores": c.fatores or [], "cnd": c.cnd, "historico": c.historico or [],
            "vigiar": c.vigiar, "consultado_em": c.consultado_em.isoformat() if c.consultado_em else None,
            "situacao": d.get("descricao_situacao_cadastral"), "abertura": d.get("data_inicio_atividade"),
            "atividade": d.get("cnae_fiscal_descricao"), "cidade": " / ".join(x for x in (d.get("municipio"), d.get("uf")) if x),
            "no_contask": d.get("no_contask"), "url_cnd": URL_EMITIR_CND}


def fornecedores_das_notas(db: Session, escritorio_id: int, limite: int = 200) -> list[dict]:
    """Fornecedores que aparecem nas notas de entrada e nos serviços tomados do escritório, dos que mais venderam."""
    empresas = select(Empresa.id).where(Empresa.escritorio_id == escritorio_id)
    proprios = set(db.scalars(select(Empresa.cnpj).where(Empresa.escritorio_id == escritorio_id)))
    soma: dict[str, dict] = {}
    for doc, nome, n, v in db.execute(select(NfeEntrada.emitente_doc, func.max(NfeEntrada.emitente_nome), func.count(),
                                             func.sum(NfeEntrada.valor_total)).where(NfeEntrada.empresa_id.in_(empresas))
                                      .group_by(NfeEntrada.emitente_doc)):
        if doc and len(doc) == 14 and doc not in proprios:
            soma[doc] = {"cnpj": doc, "nome": nome, "notas": n, "valor": float(v or 0)}
    for doc, nome, n, v in db.execute(select(Nota.prestador_doc, func.max(Nota.emitente_nome), func.count(),
                                             func.sum(Nota.valor_servico)).where(
            Nota.empresa_id.in_(empresas), Nota.papel == "tomada", Nota.status == "autorizada").group_by(Nota.prestador_doc)):
        if doc and len(doc) == 14 and doc not in proprios:
            x = soma.setdefault(doc, {"cnpj": doc, "nome": nome, "notas": 0, "valor": 0.0})
            x["notas"] += n
            x["valor"] += float(v or 0)
    return sorted(soma.values(), key=lambda x: -x["valor"])[:limite]


def revisar_vigiados(db: Session, limite: int = 20) -> list[tuple[FornecedorCheckup, int | None]]:
    """Refaz o check-up dos fornecedores vigiados há mais de 30 dias. Devolve [(check-up, nota anterior)]."""
    corte = datetime.now(timezone.utc) - timedelta(days=REVISAR_DIAS)
    alvos = list(db.scalars(select(FornecedorCheckup).where(
        FornecedorCheckup.vigiar.is_(True), FornecedorCheckup.consultado_em < corte).limit(limite)))
    feitos = []
    for c in alvos:
        antes = c.nota
        try:
            checar(db, c.escritorio_id, c.cnpj, None)
            feitos.append((c, antes))
        except brasilapi.BrasilApiErro:
            db.rollback()
    return feitos
