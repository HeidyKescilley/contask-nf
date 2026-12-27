"""Gera `rtc.json` (base da Consulta tributária) a partir da calculadora oficial da Receita Federal.

Fonte: https://github.com/ReceitaFederal/calculadora-rtc-regime-regular (licença MIT). O banco da
calculadora é montado pelas migrações Flyway do repositório (flyway/sql); aqui elas são aplicadas num
SQLite temporário e só as tabelas da NFS-e são exportadas:

- LISTA_SERVICOS_LC_116 e NBS (descrições)
- CLASSIF_NBS_INDOP_LC: correlação item da LC 116 x NBS x indicador da operação (cIndOp) x cClassTrib
  (o Anexo VIII da NFS-e, com vigência)
- INDICADOR_OPERACAO_IBS_CBS: cIndOp, tipo de operação e local de incidência
- CLASSIFICACAO_TRIBUTARIA (+ situação tributária, reduções, fundamentação legal) e NBS_APLICAVEL
- ALIQUOTA_REFERENCIA (CBS, IBS UF e IBS municipal por período)

Uso (atualizar a base quando a Receita publicar nova versão):
    git clone --depth 1 https://github.com/ReceitaFederal/calculadora-rtc-regime-regular.git <pasta>
    python -m app.consulta.gerar_rtc <pasta>
"""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

DESTINO = Path(__file__).with_name("rtc.json")
DESTINO_PRODUTOS = Path(__file__).with_name("rtc_produtos.json")
TRIBUTOS = {2: "cbs", 3: "ibs_uf", 4: "ibs_mun"}
# Situações tributárias só do Imposto Seletivo: os cClassTrib delas repetem códigos do IBS/CBS (000001, 200003...)
# e ficam de fora, senão a descrição e a alíquota de um substituem as do outro.
SO_SELETIVO = "select TRST_SITR_ID from TRIBUTO_SITUACAO_TRIBUTARIA where TRST_TBTO_ID = 1"


def montar_banco(repo: Path, destino: Path) -> None:
    sql = repo / "flyway" / "sql"
    arqs = [sql / "criacao" / "beforeMigrate.sql", sql / "criacao" / "B0001__sistema_tributario_completo.sql"]
    arqs += sorted((sql / "manutencao").glob("V*.sql"), key=lambda p: int(re.match(r"V(\d+)", p.name).group(1)))
    c = sqlite3.connect(destino)
    c.isolation_level = None
    for a in arqs:
        c.execute("PRAGMA foreign_keys=OFF")  # cada migração roda inteira; a integridade é conferida no fim
        c.executescript(a.read_text(encoding="utf-8"))
    if c.execute("PRAGMA foreign_key_check").fetchall():
        raise SystemExit("O banco da calculadora ficou com chaves estrangeiras quebradas.")
    c.close()


def exportar(db: Path, repo: Path) -> dict:
    c = sqlite3.connect(db)
    q = lambda s, *a: c.execute(s, a).fetchall()  # noqa: E731
    versao = q("select VRBD_VERSAO_BASE_DADO, VRBD_DATA from VERSAO_BASE_DADO order by VRBD_ID desc limit 1")
    try:
        commit = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%h %cs"], capture_output=True,
                                text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None

    lc116 = {cd: desc for cd, desc in q("select LSLC_CD, LSLC_DESCRICAO from LISTA_SERVICOS_LC_116 "
                                        "where LSLC_FIM_VIGENCIA is null")}
    nbs = {cd: desc for cd, desc in q("select NBS_CD, NBS_DESCRICAO from NBS where NBS_FIM_VIGENCIA is null")}

    cindop = {}
    for cd, local, ini, fim, tipo in q("select IOIC_CD, IOIC_LOCAL_INCIDENCIA, IOIC_INICIO_VIGENCIA, IOIC_FIM_VIGENCIA, "
                                       "IOIC_TIPO_OPERACAO from INDICADOR_OPERACAO_IBS_CBS"):
        cindop.setdefault(cd, []).append({"tipo": " ".join((tipo or "").split()), "local": local, "ini": ini, "fim": fim})

    reducoes: dict[int, dict] = {}
    for cltr, tbto, valor, ini, fim in q("select PERE_CLTR_ID, PERE_TBTO_ID, PERE_VALOR, PERE_INICIO_VIGENCIA, "
                                         "PERE_FIM_VIGENCIA from PERCENTUAL_REDUCAO where PERE_FIM_VIGENCIA is null"):
        if tbto in TRIBUTOS:
            reducoes.setdefault(cltr, {})[TRIBUTOS[tbto]] = valor
    fundamentos: dict[int, list] = {}
    for cltr, curto, texto in q("select f.FDCL_CLTR_ID, l.FDLG_TEXTO_CURTO, l.FDLG_TEXTO from FUNDAMENTACAO_CLASSIFICACAO f "
                                "join FUNDAMENTACAO_LEGAL l on l.FDLG_ID = f.FDCL_FDLG_ID where f.FDCL_FIM_VIGENCIA is null"):
        fundamentos.setdefault(cltr, []).append({"curto": curto, "texto": (texto or "").replace("\\n", "\n").strip()})
    # Alíquota própria da classificação (ex.: 221001, locação com alíquota sobre a receita bruta)
    fixas: dict[int, list] = {}
    for cltr, tbto, valor, ini, fim in q("select AADV_CLTR_ID, AADV_TBTO_ID, AADV_VALOR, AADV_INICIO_VIGENCIA, "
                                         "AADV_FIM_VIGENCIA from ALIQUOTA_AD_VALOREM where AADV_CLTR_ID is not null"):
        if tbto in TRIBUTOS:
            fixas.setdefault(cltr, []).append({"tributo": TRIBUTOS[tbto], "valor": valor, "ini": ini, "fim": fim})
    # Tratamento (cálculo): a base reduzida aparece na expressão da base de cálculo (ex.: "baseCalculoInformada*0.5")
    tratamentos: dict[int, dict] = {}
    for cltr, desc, expr_base in q("select t.TRCL_CLTR_ID, r.TRTR_DESCRICAO, r.TRTR_EXPRESSAO_BASE_CALCULO "
                                   "from TRATAMENTO_CLASSIFICACAO t join TRATAMENTO_TRIBUTARIO r on r.TRTR_ID = t.TRCL_TRTR_ID "
                                   "where t.TRCL_FIM_VIGENCIA is null"):
        fator = None
        if expr_base and "*" in expr_base:
            try:
                fator = float(expr_base.rsplit("*", 1)[1])
            except ValueError:
                fator = None
        tratamentos[cltr] = {"descricao": desc, "fator_base": fator}
    cclass, por_id = {}, {}
    for (cid, cd, desc, sitr_cd, sitr_desc, tipo_aliq, nomencl, ini, fim, cred_cbs, cred_ibs, cred_ant) in q(
            "select t.CLTR_ID, t.CLTR_CD, t.CLTR_DESCRICAO, s.SITR_CD, s.SITR_DESCRICAO, t.CLTR_TIPO_ALIQUOTA, "
            "t.CLTR_NOMENCLATURA, t.CLTR_INICIO_VIGENCIA, t.CLTR_FIM_VIGENCIA, "
            "t.CLTR_IN_APROPRIACAO_CREDITOS_ADQUIRENTES_CBS, t.CLTR_IN_APROPRIACAO_CREDITOS_ADQUIRENTES_IBS, "
            "t.CLTR_CREDITO_OPERACAO_ANTECEDENTE "
            "from CLASSIFICACAO_TRIBUTARIA t join SITUACAO_TRIBUTARIA s on s.SITR_ID = t.CLTR_SITR_ID "
            "where (t.CLTR_FIM_VIGENCIA is null or t.CLTR_FIM_VIGENCIA > t.CLTR_INICIO_VIGENCIA) "
            f"and t.CLTR_SITR_ID not in ({SO_SELETIVO})"):
        por_id[cid] = cd
        cclass[cd] = {"descricao": " ".join(desc.split()), "cst": sitr_cd, "cst_descricao": sitr_desc,
                      "tipo_aliquota": tipo_aliq, "nomenclatura": nomencl, "ini": ini, "fim": fim,
                      "reducao": reducoes.get(cid, {}), "credito_adquirente": bool(cred_cbs or cred_ibs),
                      "credito_antecedente": cred_ant, "fundamentos": fundamentos.get(cid, []),
                      "tratamento": tratamentos.get(cid), "fixas": fixas.get(cid, [])}

    correlacao = []
    vistos = set()
    for item, nbs_cd, ind, cltr, ini, fim, onerosa, exterior in q(
            "select x.CNIL_LSLC_CD, x.CNIL_NBS_CD, i.IOIC_CD, x.CNIL_CLTR_ID, x.CNIL_INICIO_VIGENCIA, x.CNIL_FIM_VIGENCIA, "
            "x.CNIL_IN_PS_ONEROSA, x.CNIL_IN_ADQ_EXTERIOR from CLASSIF_NBS_INDOP_LC x "
            "join INDICADOR_OPERACAO_IBS_CBS i on i.IOIC_ID = x.CNIL_IOIC_ID order by x.CNIL_ID"):
        linha = (item, nbs_cd, ind, por_id.get(cltr), ini, fim, int(bool(onerosa)), int(bool(exterior)))
        if linha[3] and linha not in vistos:
            vistos.add(linha)
            correlacao.append(list(linha))

    aplicaveis: dict[str, list[str]] = {}
    for nbs_cd, cltr in q("select NBSA_NBS_CD, NBSA_CLTR_ID from NBS_APLICAVEL where NBSA_FIM_VIGENCIA is null"):
        if por_id.get(cltr):
            aplicaveis.setdefault(nbs_cd, []).append(por_id[cltr])

    aliquotas = [{"tributo": TRIBUTOS[t], "valor": v, "ini": ini, "fim": fim}
                 for v, ini, fim, t in q("select ALRE_VALOR, ALRE_INICIO_VIGENCIA, ALRE_FIM_VIGENCIA, ALRE_TBTO_ID "
                                         "from ALIQUOTA_REFERENCIA") if t in TRIBUTOS]
    c.close()
    return {
        "fonte": {"repositorio": "https://github.com/ReceitaFederal/calculadora-rtc-regime-regular",
                  "commit": commit, "versao_base": versao[0][0] if versao else None,
                  "data_base": versao[0][1][:10] if versao else None,
                  "licenca": "MIT, Receita Federal do Brasil"},
        "lc116": lc116, "nbs": nbs, "cindop": cindop, "cclasstrib": cclass, "correlacao": correlacao,
        "nbs_aplicaveis": aplicaveis, "aliquotas": aliquotas,
    }


def _texto_ncm(v: str | None) -> str:
    v = re.sub(r"<[^>]+>", "", v or "")
    return " ".join(v.split()).strip()


def exportar_produtos(db: Path) -> dict:
    """Base da consulta de produtos (Reforma tributária): NCM com descrição, NCMs dos anexos da LC 214/2025
    (NCM_APLICAVEL, por prefixo, com as exceções), o texto de cada item dos anexos e o Imposto Seletivo por NCM.

    Um NCM pode estar em mais de uma classificação (ex.: alíquota zero da cesta básica e redução de 60%), e a
    maioria depende de uma condição do anexo: a consulta mostra todas e a tributação integral como alternativa.
    """
    c = sqlite3.connect(db)
    q = lambda s, *a: c.execute(s, a).fetchall()  # noqa: E731
    ncm = {cd: _texto_ncm(desc) for cd, desc in q("select NCM_CD, NCM_DESCRICAO from NCM where NCM_FIM_VIGENCIA >= date('now')"
                                                    " or NCM_FIM_VIGENCIA is null")}
    excecoes: dict[int, list[str]] = {}
    for cd, ncma in q("select ENCM_NCM_CD, ENCM_NCMA_ID from EXCECAO_NCM_APLICAVEL where ENCM_FIM_VIGENCIA is null"):
        excecoes.setdefault(ncma, []).append(cd)
    anexos: dict[str, str] = {}
    aplicaveis = []
    for nid, cd, cls, anx, item, texto, ini in q(
            "select a.NCMA_ID, a.NCMA_NCM_CD, t.CLTR_CD, x.ANXO_NUMERO, x.ANXO_NUMERO_ITEM, x.ANXO_TEXTO_ITEM, a.NCMA_INICIO_VIGENCIA "
            "from NCM_APLICAVEL a join CLASSIFICACAO_TRIBUTARIA t on t.CLTR_ID = a.NCMA_CLTR_ID "
            "left join ANEXO x on x.ANXO_ID = a.NCMA_ANXO_ID where a.NCMA_FIM_VIGENCIA is null "
            f"and t.CLTR_SITR_ID not in ({SO_SELETIVO}) order by a.NCMA_ID"):
        ref = f"{anx}-{item}" if anx else None
        if ref:
            anexos[ref] = " ".join((texto or "").split())
        aplicaveis.append([cd, cls, ref, sorted(excecoes.get(nid, [])), ini])
    # Imposto Seletivo. As alíquotas vêm por período (cerveja 3% em 2027 e 2028, 5% em 2029...): todas entram, com
    # início e fim; filtrar "sem fim de vigência" deixava de fora quase todas (refrigerante, bebidas, fumo, carros).
    seletivo: dict[str, list] = {}
    for cd, valor, ini, fim in q("select p.AAVP_NCM_CD, v.AADV_VALOR, p.AAVP_INICIO_VIGENCIA, p.AAVP_FIM_VIGENCIA "
                                 "from ALIQUOTA_AD_VALOREM_PRODUTO p join ALIQUOTA_AD_VALOREM v on v.AADV_ID = p.AAVP_AADV_ID "
                                 "where v.AADV_TBTO_ID = 1 order by p.AAVP_NCM_CD, p.AAVP_INICIO_VIGENCIA"):
        seletivo.setdefault(cd, []).append([valor, ini, fim])
    # Parte específica (R$ por unidade), que se soma à ad valorem (cigarros: por vintena)
    seletivo_ad_rem: dict[str, list] = {}
    for cd, valor, sigla, unidade, ini, fim in q(
            "select p.AARP_NCM_CD, r.AARE_VALOR, u.UNMD_SIGLA, u.UNMD_NOME, p.AARP_INICIO_VIGENCIA, p.AARP_FIM_VIGENCIA "
            "from ALIQUOTA_AD_REM_PRODUTO p join ALIQUOTA_AD_REM r on r.AARE_ID = p.AARP_AARE_ID "
            "join UNIDADE_MEDIDA u on u.UNMD_ID = r.AARE_UNMD_ID where r.AARE_TBTO_ID = 1 "
            "order by p.AARP_NCM_CD, p.AARP_INICIO_VIGENCIA"):
        seletivo_ad_rem.setdefault(cd, []).append([valor, (unidade or sigla or "").lower(), ini, fim])
    # Quem está sujeito ao IS (por prefixo do NCM, com as exceções): vale também para o NCM ainda sem alíquota na tabela
    seletivo_ncm = []
    for nid, cd, ini in q("select a.NCMA_ID, a.NCMA_NCM_CD, a.NCMA_INICIO_VIGENCIA from NCM_APLICAVEL a "
                          "join CLASSIFICACAO_TRIBUTARIA t on t.CLTR_ID = a.NCMA_CLTR_ID "
                          "where t.CLTR_CD = '000001' and a.NCMA_FIM_VIGENCIA is null "
                          f"and t.CLTR_SITR_ID in ({SO_SELETIVO}) order by a.NCMA_NCM_CD"):
        seletivo_ncm.append([cd, ini, sorted(excecoes.get(nid, []))])
    c.close()
    return {"ncm": ncm, "aplicaveis": aplicaveis, "anexos": anexos, "seletivo": seletivo,
            "seletivo_ad_rem": seletivo_ad_rem, "seletivo_ncm": seletivo_ncm}


def main(repo: str) -> None:
    repo_p = Path(repo)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "calculadora.db"
        montar_banco(repo_p, db)
        dados = exportar(db, repo_p)
        produtos = exportar_produtos(db)
    produtos["fonte"] = dados["fonte"]
    DESTINO_PRODUTOS.write_text(json.dumps(produtos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    DESTINO.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{DESTINO.name}: {len(dados['correlacao'])} correlações, {len(dados['cclasstrib'])} cClassTrib, "
          f"{len(dados['nbs'])} NBS ({DESTINO.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1])
