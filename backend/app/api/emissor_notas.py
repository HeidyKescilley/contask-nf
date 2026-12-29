"""Emissor de NFS-e: lista de notas da empresa (com filtros), duplicar, rascunhos e notas recorrentes."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from lxml import etree
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.emissor import EmissaoIn, _dig, _empresa, _entrada, _nota_out, config_prestador
from app.api.escopo import escritorio_atual
from app.core.config import config
from app.core.db import sessao
from app.emissor import tabelas, textos
from app.emissor.dps import BRASILIA, PRODUCAO
from app.emissor.issnet import ctribmun_df
from app.emissor.motor import ISSNET_DF, ambiente, canal
from app.models import EmissorEmpresa, Empresa, Nota, NotaEmitida, NotaRascunho, NotaRecorrente, ServicoEmissor, Tomador

router = APIRouter(prefix="/api/emissor", tags=["emissor"])

SITUACOES = {"autorizada", "cancelada", "rejeitada", "pendente", "enviando"}


# ---------------------------------------------------------------------------
# Lista da empresa: notas do Contask + notas prestadas que vieram do ADN
# ---------------------------------------------------------------------------

def _com_fuso(dt: datetime | None, fuso) -> datetime | None:
    """O SQLite devolve sem fuso: as notas do Contask são gravadas em UTC; as do ADN, no horário do XML (Brasília)."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=fuso)


def _dia(dt: datetime | None) -> date | None:
    return dt.astimezone(BRASILIA).date() if dt else None


def _nota_adn(n: Nota) -> dict:
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    return {
        "origem": "adn", "id": n.id, "empresa_id": n.empresa_id, "data": _com_fuso(n.data_emissao, BRASILIA), "chave": n.chave,
        "numero_nfse": n.numero, "serie": n.serie, "numero": int(n.n_dps) if (n.n_dps or "").isdigit() else None,
        "competencia": n.competencia, "tomador": {"documento": n.tomador_doc, "nome": n.tomador_nome} if n.tomador_doc or n.tomador_nome else None,
        "valor_servico": f(n.valor_servico), "valor_liquido": f(n.valor_liquido), "situacao": n.status,
        "homologacao": False, "descricao": None, "mensagem": n.status_detalhe, "tem_xml": bool(n.xml_path),
    }


def _confere(item: dict, q: str, numero: str, situacao: str) -> bool:
    if situacao and item["situacao"] != situacao:
        return False
    if numero:
        alvos = {str(item.get("numero_nfse") or ""), str(item.get("numero") or "")}
        if not any(numero == a.lstrip("0") or numero == a for a in alvos if a):
            return False
    if q:
        t = item.get("tomador") or {}
        texto = " ".join(filter(None, [t.get("nome"), item.get("descricao")])).lower()
        dig = _dig(q)
        if q.lower() not in texto and not (dig and dig in (t.get("documento") or "")):
            return False
    return True


@router.get("/empresas/{empresa_id}/notas")
def notas_da_empresa(empresa_id: int, inicio: date | None = None, fim: date | None = None, q: str = "",
                     numero: str = "", situacao: str = "",
                     campo_data: str = Query("competencia", pattern="^(emissao|competencia)$"),
                     db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Notas do ambiente em que a empresa emite. Em produção, inclui as prestadas que vieram do ADN
    (emitidas fora do Contask), para consultar e duplicar. O período vale pela competência (padrão) ou
    pela data de emissão."""
    e = _empresa(db, empresa_id, esc)
    cfg = config_prestador(db, e)
    amb = ambiente(cfg)
    if inicio and fim and inicio > fim:
        raise HTTPException(422, "A data inicial é maior que a final.")
    if situacao and situacao not in SITUACOES:
        raise HTTPException(422, "Situação inválida.")
    q, numero = q.strip(), _dig(numero).lstrip("0")

    def no_periodo(d: date | None) -> bool:
        return d is not None and (not inicio or d >= inicio) and (not fim or d <= fim)

    from app.emissor.situacao import conciliar_com_adn
    if conciliar_com_adn(db, e.id):
        db.commit()
    itens = []
    chaves = set()
    for n in db.scalars(select(NotaEmitida).where(NotaEmitida.empresa_id == e.id, NotaEmitida.ambiente == amb)):
        if n.chave:
            chaves.add(n.chave)
        item = _nota_out(db, n)
        item["data"] = _com_fuso(n.autorizado_em or n.criado_em, timezone.utc)
        ref = n.competencia if campo_data == "competencia" else _dia(item["data"])
        if no_periodo(ref) and _confere(item, q, numero, situacao):
            itens.append(item)
    if amb == PRODUCAO:
        stmt = select(Nota).where(Nota.empresa_id == e.id, Nota.papel == "prestada")
        if campo_data == "competencia":
            if inicio:
                stmt = stmt.where(Nota.competencia >= inicio)
            if fim:
                stmt = stmt.where(Nota.competencia <= fim)
        else:
            if inicio:  # margem de um dia por causa do fuso; o filtro exato é feito abaixo
                stmt = stmt.where(Nota.data_emissao >= datetime.combine(inicio - timedelta(days=1), time.min))
            if fim:
                stmt = stmt.where(Nota.data_emissao < datetime.combine(fim + timedelta(days=2), time.min))
        for n in db.scalars(stmt):
            if n.chave in chaves:
                continue  # já está na lista como nota do Contask
            item = _nota_adn(n)
            ref = n.competencia if campo_data == "competencia" else _dia(item["data"])
            if no_periodo(ref) and _confere(item, q, numero, situacao):
                itens.append(item)

    itens.sort(key=lambda i: i["data"] or datetime.min.replace(tzinfo=BRASILIA), reverse=True)
    autorizadas = [i for i in itens if i["situacao"] == "autorizada"]
    return {
        "ambiente": amb,
        "notas": itens,
        "totais": {"quantidade": len(itens), "autorizadas": len(autorizadas),
                   "valor_autorizado": round(sum(i["valor_servico"] or 0 for i in autorizadas), 2)},
    }


# ---------------------------------------------------------------------------
# Duplicar nota do ADN: lê o XML e devolve os campos do formulário de emissão
# ---------------------------------------------------------------------------

N = {"n": "http://www.sped.fazenda.gov.br/nfse"}
PADRAO_PISCOFINS = {"pis": Decimal("0.65"), "cofins": Decimal("3"), "csll": Decimal("1")}
# tpRetPisCofins -> quais contribuições foram retidas (inverso de Retencoes.tp_ret_pis_cofins)
RETIDAS = {"3": ("pis", "cofins", "csll"), "4": ("pis", "cofins"), "5": ("pis",), "6": ("cofins",),
           "7": ("cofins", "csll"), "8": ("csll",), "9": ("pis", "csll")}


def _t(el, caminho: str) -> str | None:
    if el is None:
        return None
    x = el.find(caminho, N)
    return x.text.strip() if x is not None and x.text else None


def _num(v: str | None) -> float:
    try:
        return float(Decimal(v)) if v else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def modelo_do_xml(xml: bytes, fixo: str | None = None) -> dict:
    raiz = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    dps = raiz.find(".//n:infDPS", N)
    if dps is None:
        raise HTTPException(422, "O XML desta nota não tem a DPS.")
    toma = dps.find("n:toma", N)
    tomador = None
    if toma is not None:
        nac = toma.find("n:end/n:endNac", N)
        ext = toma.find("n:end/n:endExt", N)
        tomador = {
            "documento": _t(toma, "n:CNPJ") or _t(toma, "n:CPF") or "", "nome": _t(toma, "n:xNome") or "",
            "inscricao_municipal": _t(toma, "n:IM"), "cep": _t(nac, "n:CEP"), "cod_municipio": _t(nac, "n:cMun"),
            "logradouro": _t(toma, "n:end/n:xLgr"), "numero": _t(toma, "n:end/n:nro"),
            "complemento": _t(toma, "n:end/n:xCpl"), "bairro": _t(toma, "n:end/n:xBairro"),
            "telefone": _t(toma, "n:fone"), "email": _t(toma, "n:email"), "municipio": None, "uf": None,
            # tomador no exterior
            "pais": _t(ext, "n:cPais"), "nif": _t(toma, "n:NIF"), "nao_nif": _t(toma, "n:cNaoNIF"),
            "cod_postal": _t(ext, "n:cEndPost"), "cidade": _t(ext, "n:xCidade"), "estado_provincia": _t(ext, "n:xEstProvReg"),
        }
    ce = dps.find("n:serv/n:comExt", N)
    comercio_exterior = None
    if ce is not None:
        comercio_exterior = {
            "moeda": _t(ce, "n:tpMoeda") or "220", "valor_moeda": _num(_t(ce, "n:vServMoeda")),
            "modo": _t(ce, "n:mdPrestacao") or "1", "vinculo": _t(ce, "n:vincPrest") or "0",
            "mec_prestador": _t(ce, "n:mecAFComexP") or "01", "mec_tomador": _t(ce, "n:mecAFComexT") or "01",
            "mov_temp_bens": _t(ce, "n:movTempBens") or "1", "mdic": _t(ce, "n:mdic") or "0",
            "exportacao": _t(dps, "n:valores/n:trib/n:tribMun/n:tribISSQN") == "3",
        }
    cs = dps.find("n:serv/n:cServ", N)
    trib = dps.find("n:valores/n:trib", N)
    fed = trib.find("n:tribFed", N) if trib is not None else None
    ret = {"ret_pis": 0.0, "ret_cofins": 0.0, "ret_csll": 0.0}
    contrib = Decimal(str(_num(_t(fed, "n:vRetCSLL"))))
    retidas = RETIDAS.get(_t(fed, "n:piscofins/n:tpRetPisCofins") or "", ())
    vpis, vcofins = _t(fed, "n:piscofins/n:vPis"), _t(fed, "n:piscofins/n:vCofins")
    if retidas and contrib > 0:
        if vpis or vcofins:
            p = Decimal(vpis or "0") if "pis" in retidas else Decimal("0")
            c = Decimal(vcofins or "0") if "cofins" in retidas else Decimal("0")
            ret.update(ret_pis=float(p), ret_cofins=float(c), ret_csll=float(max(contrib - p - c, Decimal("0"))))
        else:  # só a soma: reparte pelas alíquotas padrão (0,65 / 3 / 1)
            peso = sum(PADRAO_PISCOFINS[k] for k in retidas)
            acum = Decimal("0")
            for i, k in enumerate(retidas):
                v = contrib - acum if i == len(retidas) - 1 else (contrib * PADRAO_PISCOFINS[k] / peso).quantize(Decimal("0.01"))
                acum += v
                ret[f"ret_{k}"] = float(v)
    elif contrib > 0:
        ret["ret_csll"] = float(contrib)
    info, tem_simples, tem_procon = textos.separar(_t(dps, "n:serv/n:infoCompl/n:xInfComp"), fixo)
    ibs = dps.find("n:IBSCBS", N)
    # Apuração própria do PIS/COFINS (fora do Simples): CST e alíquotas, como na original
    cst = _t(fed, "n:piscofins/n:CST")
    ap, ac = _t(fed, "n:piscofins/n:pAliqPis"), _t(fed, "n:piscofins/n:pAliqCofins")
    piscofins = None
    if cst and (cst != "00" or ap or ac):
        piscofins = {"cst": cst, "aliq_pis": _num(ap) if ap and ac else None, "aliq_cofins": _num(ac) if ap and ac else None}
    return {
        "tomador": tomador, "descricao": _t(cs, "n:xDescServ") or "", "ctribnac": _t(cs, "n:cTribNac"),
        "cnbs": _t(cs, "n:cNBS"), "ctribmun": _t(cs, "n:cTribMun"), "cindop": _t(ibs, "n:cIndOp"),
        # NT 004 (produção até a troca de leiaute): trib/gIBSCBS/cClassTrib; NT 009: trib/cClassTrib
        "cclasstrib": _t(ibs, "n:valores/n:trib/n:gIBSCBS/n:cClassTrib") or _t(ibs, "n:valores/n:trib/n:cClassTrib"),
        "cod_municipio_prestacao": _t(dps, "n:serv/n:locPrest/n:cLocPrestacao"),
        "valor_servico": _num(_t(dps, "n:valores/n:vServPrest/n:vServ")),
        "desconto": _num(_t(dps, "n:valores/n:vDescCondIncond/n:vDescIncond")),
        "iss_retido": _t(trib, "n:tribMun/n:tpRetISSQN") in ("2", "3"),
        "aliquota_iss": _num(_t(trib, "n:tribMun/n:pAliq")) or None,
        "ret_irrf": _num(_t(fed, "n:vRetIRRF")), "ret_cp": _num(_t(fed, "n:vRetCP")), **ret,
        "info_usuario": info, "texto_simples": tem_simples, "texto_procon": tem_procon,
        "texto_fixo": textos.tem_fixo(_t(dps, "n:serv/n:infoCompl/n:xInfComp"), fixo),
        "comercio_exterior": comercio_exterior, "piscofins": piscofins, **_especiais_do_xml(dps, ibs),
        "tributacao_iss": _t(trib, "n:tribMun/n:tribISSQN") or "1",
        "tipo_imunidade": _t(trib, "n:tribMun/n:tpImunidade"),
    }


def _end_do_xml(el) -> dict | None:
    """Endereço da obra, do evento ou do imóvel (nacional: CEP direto; ISSNet: endNac com o município)."""
    if el is None:
        return None
    cep = _t(el, "n:CEP") or _t(el, "n:endNac/n:CEP")
    if not cep:
        return None
    return {"cep": cep, "cod_municipio": _t(el, "n:endNac/n:cMun"), "logradouro": _t(el, "n:xLgr") or "",
            "numero": _t(el, "n:nro") or "", "complemento": _t(el, "n:xCpl"), "bairro": _t(el, "n:xBairro") or ""}


def _especiais_do_xml(dps, ibs) -> dict:
    """obra, evento, imovel e tipo da operação da nota original, para a cópia sair igual."""
    o, v = dps.find("n:serv/n:obra", N), dps.find("n:serv/n:atvEvento", N)
    im = ibs.find("n:imovel", N) if ibs is not None else None
    un = im.find("n:gUnidImob", N) if im is not None else None  # NT 009
    base = un if un is not None else im
    tipo, ente = _t(ibs, "n:tpOper"), _t(ibs, "n:tpEnteGov")
    return {
        "operacao": {"tipo": tipo, "ente_governamental": ente, "notas_referenciadas": [
            c.text.strip() for c in ibs.findall("n:gRefNFSe/n:refNFSe", N) if c.text]} if tipo or ente else None,
        "obra": {"cno": _t(o, "n:cObra"), "cib": _t(o, "n:cCIB"), "inscricao_imobiliaria": _t(o, "n:inscImobFisc"),
                 "endereco": _end_do_xml(o.find("n:end", N))} if o is not None else None,
        "evento": {"nome": _t(v, "n:xNome") or "", "inicio": _t(v, "n:dtIni") or "", "fim": _t(v, "n:dtFim") or "",
                   "identificacao": _t(v, "n:idAtvEvt"), "endereco": _end_do_xml(v.find("n:end", N))}
        if v is not None else None,
        "imovel": {"cib": _t(base, "n:cCIB"), "inscricao_imobiliaria": _t(base, "n:inscImobFisc"),
                   "cod_municipio": _t(im, "n:cMun"), "endereco": _end_do_xml(base.find("n:end", N))}
        if base is not None else None,
        "materiais": _materiais_do_xml(dps),
    }


def _materiais_do_xml(dps) -> dict | None:
    """Materiais da obra (tipo 2) da nota original: vDedRed (NT 004) ou vAjusteBC (NT 009)."""
    valor = _t(dps, "n:valores/n:vDedRed/n:vDR") or _t(dps, "n:valores/n:vAjusteBC/n:vAjusteBCISSQN")
    docs = []
    for x in dps.findall("n:valores/n:vDedRed/n:documentos/n:docDedRed", N):
        if _t(x, "n:tpDedRed") != "2":
            continue
        chave_nfe, chave_nfse, ndoc = _t(x, "n:chNFe"), _t(x, "n:chNFSe"), _t(x, "n:nDoc") or _t(x, "n:nDocFisc")
        if not (chave_nfe or chave_nfse or ndoc):
            continue
        docs.append({"tipo": "nfe" if chave_nfe else "nfse" if chave_nfse else "outro", "chave": chave_nfe or chave_nfse,
                     "numero": ndoc, "descricao": ndoc, "data": _t(x, "n:dtEmiDoc"),
                     "valor_total": _t(x, "n:vDedutivelRedutivel"), "valor_usado": _t(x, "n:vDeducaoReducao"),
                     "fornecedor_documento": _t(x, "n:fornec/n:CNPJ") or _t(x, "n:fornec/n:CPF"),
                     "fornecedor_nome": _t(x, "n:fornec/n:xNome")})
    for x in dps.findall("n:valores/n:vAjusteBC/n:documentos/n:docAjusteBC", N):
        if _t(x, "n:tpAjusteBC") != "2":
            continue
        tipo_chave, chave = _t(x, "n:dFeNacional/n:tipoChaveDFe"), _t(x, "n:dFeNacional/n:chaveDFe")
        if chave and tipo_chave not in ("1", "2"):
            continue
        docs.append({"tipo": {"1": "nfse", "2": "nfe"}.get(tipo_chave or "", "outro"), "chave": chave,
                     "numero": _t(x, "n:docOutro/n:nDoc"), "descricao": _t(x, "n:docOutro/n:xDoc"),
                     "data": _t(x, "n:dtEmiDoc"), "valor_total": _t(x, "n:vTotDoc"), "valor_usado": _t(x, "n:vAjusteAplic"),
                     "fornecedor_documento": _t(x, "n:fornec/n:CNPJ") or _t(x, "n:fornec/n:CPF"),
                     "fornecedor_nome": _t(x, "n:fornec/n:xNome")})
    if docs:
        return {"documentos": docs}
    return {"valor": valor, "documentos": []} if valor else None


@router.get("/empresas/{empresa_id}/notas/adn/{nota_id}/modelo")
def modelo_nota_adn(empresa_id: int, nota_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    e = _empresa(db, empresa_id, esc)
    n = db.get(Nota, nota_id)
    if n is None or n.empresa_id != e.id or n.papel != "prestada":
        raise HTTPException(404, "Nota não encontrada.")
    if not n.xml_path or not (config().dados_dir / n.xml_path).is_file():
        raise HTTPException(404, "O XML desta nota não está no computador: rode a busca de novo para baixá-lo.")
    cfg = db.get(EmissorEmpresa, e.id)
    m = modelo_do_xml((config().dados_dir / n.xml_path).read_bytes(), cfg.texto_fixo if cfg else None)
    if m["tomador"] and m["tomador"]["documento"]:
        salvo = db.scalar(select(Tomador).where(Tomador.escritorio_id == esc, Tomador.documento == m["tomador"]["documento"]))
        if salvo:  # completa município/UF e o que faltar com o cadastro salvo
            for k, v in m["tomador"].items():
                if not v and getattr(salvo, k, None):
                    m["tomador"][k] = getattr(salvo, k)
    if not m.get("ctribmun") and canal(cfg) == ISSNET_DF:
        m["ctribmun"] = ctribmun_df_da_nota(db, e.id, m)
    serv = servico_igual(db, e.id, m)
    return {**m, **_rotulos(m), "servico_id": serv.id if serv else None, "numero_nfse": n.numero, "empresa_id": e.id,
            "competencia": n.competencia or m.get("competencia"), "chave": n.chave, "situacao": n.status}


def ctribmun_df_da_nota(db: Session, empresa_id: int, m: dict) -> str | None:
    """Código municipal do DF de uma nota emitida direto no ISSNet: o ISSNet não o leva ao XML nacional (só o
    cTribNac). Vem, nessa ordem, do serviço cadastrado com os mesmos códigos, da última nota do Contask com o
    mesmo cTribNac ou do código principal da tabela do DF para o cTribNac (04.01.01 -> 401)."""
    ctribnac = m.get("ctribnac") or ""
    if not ctribnac:
        return None
    mesmos = ("cnbs", "cindop", "cclasstrib")
    for s in db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == empresa_id, ServicoEmissor.ativo,
                                                     ServicoEmissor.ctribnac == ctribnac, ServicoEmissor.ctribmun.is_not(None))
                        .order_by(ServicoEmissor.id)):
        if all((getattr(s, k) or None) == (m.get(k) or None) for k in mesmos):
            return s.ctribmun
    anterior = db.scalar(select(NotaEmitida.ctribmun).where(
        NotaEmitida.empresa_id == empresa_id, NotaEmitida.ctribnac == ctribnac, NotaEmitida.ctribmun.is_not(None),
        NotaEmitida.canal == ISSNET_DF, NotaEmitida.situacao.in_(("autorizada", "cancelada"))).order_by(NotaEmitida.id.desc()).limit(1))
    if anterior:
        return anterior
    principal = str(int(ctribnac[:4])) if ctribnac[:4].isdigit() and int(ctribnac[:4]) else ""
    item = ctribmun_df.item(principal) if principal else None
    return principal if item and ctribnac in item["ctribnac"] else None


def servico_igual(db: Session, empresa_id: int, m: dict) -> ServicoEmissor | None:
    """Serviço cadastrado com exatamente os mesmos códigos da nota (senão a nota duplicada usa os códigos dela)."""
    chave = lambda x: tuple((x.get(k) if isinstance(x, dict) else getattr(x, k)) or None  # noqa: E731
                            for k in ("ctribnac", "cnbs", "ctribmun", "cindop", "cclasstrib"))
    alvo = chave(m)
    for s in db.scalars(select(ServicoEmissor).where(ServicoEmissor.empresa_id == empresa_id, ServicoEmissor.ativo,
                                                     ServicoEmissor.ctribnac == m.get("ctribnac"))
                        .order_by(ServicoEmissor.id)):
        if chave(s) == alvo:
            return s
    return None


def _rotulos(m: dict) -> dict:
    serv = tabelas.servico(m.get("ctribnac") or "")
    return {"ctribnac_formatado": tabelas.formatar_ctribnac(m["ctribnac"]) if m.get("ctribnac") else None,
            "ctribnac_descricao": serv["descricao"] if serv else None,
            "cnbs_formatado": tabelas.formatar_nbs(m["cnbs"]) if m.get("cnbs") else None,
            "cnbs_descricao": tabelas.nbs_descricao(m["cnbs"]) if m.get("cnbs") else None}


# ---------------------------------------------------------------------------
# Última nota da empresa: dados do prestador e do serviço para pré-preencher a configuração do emissor
# ---------------------------------------------------------------------------

def prestador_do_xml(xml: bytes) -> dict:
    raiz = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    dps = raiz.find(".//n:infDPS", N)
    if dps is None:
        raise ValueError("XML sem DPS")
    rt = dps.find("n:prest/n:regTrib", N)
    numero = _t(dps, "n:nDPS")
    return {
        "inscricao_municipal": _t(dps, "n:prest/n:IM"), "op_simples": _t(rt, "n:opSimpNac"),
        "reg_ap_trib_sn": _t(rt, "n:regApTribSN"), "reg_esp_trib": _t(rt, "n:regEspTrib"),
        "cod_municipio": _t(dps, "n:cLocEmi"), "serie": (_t(dps, "n:serie") or "").lstrip("0") or None,
        "numero_dps": int(numero) if numero and numero.isdigit() else None,
    }


@router.get("/empresas/{empresa_id}/ultima-nota")
def ultima_nota(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    """Última NFS-e prestada que veio do ADN (com XML): regime, IM, município e serviço, para pré-preencher."""
    e = _empresa(db, empresa_id, esc)
    pasta = config().dados_dir
    notas = db.scalars(select(Nota).where(Nota.empresa_id == e.id, Nota.papel == "prestada", Nota.xml_path.is_not(None))
                       .order_by(Nota.data_emissao.desc(), Nota.id.desc()).limit(20))
    for n in notas:
        arq = pasta / n.xml_path
        if not arq.is_file():
            continue
        try:
            xml = arq.read_bytes()
            prest, m = prestador_do_xml(xml), modelo_do_xml(xml)
        except (ValueError, etree.XMLSyntaxError, HTTPException):
            continue
        servico = {k: m.get(k) for k in ("descricao", "ctribnac", "cnbs", "ctribmun", "cindop", "cclasstrib")}
        do_contask = db.scalar(select(NotaEmitida.id).where(NotaEmitida.chave == n.chave)) is not None if n.chave else False
        return {
            "nota_id": n.id, "numero_nfse": n.numero, "data": _com_fuso(n.data_emissao, BRASILIA), "chave": n.chave,
            "emitida_pelo_contask": do_contask, "prestador": prest,
            "servico": {**servico, **_rotulos(servico)} if servico["ctribnac"] and servico["cnbs"] else None,
            "servico_cadastrado": bool(servico["ctribnac"]) and servico_igual(db, e.id, servico) is not None,
        }
    return None


# ---------------------------------------------------------------------------
# Rascunhos
# ---------------------------------------------------------------------------

class RascunhoIn(BaseModel):
    empresa_id: int
    dados: dict


def _validar_dados(dados: dict) -> dict:
    if len(json.dumps(dados, ensure_ascii=False, default=str)) > 50_000:
        raise HTTPException(422, "Dados grandes demais para um rascunho.")
    return {k: v for k, v in dados.items() if k in EmissaoIn.model_fields and k not in ("empresa_id", "rascunho_id")}


def _rascunho_out(r: NotaRascunho) -> dict:
    d = r.dados or {}
    t = d.get("tomador") or {}
    return {"id": r.id, "empresa_id": r.empresa_id, "dados": d, "tomador_nome": t.get("nome") or None,
            "tomador_documento": t.get("documento") or None, "valor": d.get("valor"), "descricao": d.get("descricao") or "",
            "validacao": r.validacao,
            "criado_em": _com_fuso(r.criado_em, timezone.utc), "atualizado_em": _com_fuso(r.atualizado_em, timezone.utc)}


def _rascunho(db: Session, rid: int, esc: int) -> NotaRascunho:
    r = db.get(NotaRascunho, rid)
    if r is None or r.escritorio_id != esc:
        raise HTTPException(404, "Rascunho não encontrado.")
    return r


@router.get("/empresas/{empresa_id}/rascunhos")
def listar_rascunhos(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    _empresa(db, empresa_id, esc)
    return [_rascunho_out(r) for r in db.scalars(select(NotaRascunho).where(NotaRascunho.empresa_id == empresa_id)
                                                 .order_by(NotaRascunho.atualizado_em.desc()))]


@router.get("/rascunhos/{rascunho_id}")
def obter_rascunho(rascunho_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    return _rascunho_out(_rascunho(db, rascunho_id, esc))


@router.post("/rascunhos", status_code=201)
def criar_rascunho(dados: RascunhoIn, request: Request, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    _empresa(db, dados.empresa_id, esc)
    u = getattr(request.state, "usuario", None)
    r = NotaRascunho(escritorio_id=esc, empresa_id=dados.empresa_id, usuario_id=u.id if u else None,
                     dados=_validar_dados(dados.dados))
    db.add(r)
    db.commit()
    return _rascunho_out(r)


@router.put("/rascunhos/{rascunho_id}")
def salvar_rascunho(rascunho_id: int, dados: RascunhoIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    r = _rascunho(db, rascunho_id, esc)
    if dados.empresa_id != r.empresa_id:
        raise HTTPException(422, "O rascunho é de outra empresa.")
    novos = _validar_dados(dados.dados)
    if novos != r.dados:
        r.validacao = None  # mudou: a validação anterior não vale mais
    r.dados = novos
    db.commit()
    return _rascunho_out(r)


@router.delete("/rascunhos/{rascunho_id}", status_code=204)
def excluir_rascunho(rascunho_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    db.delete(_rascunho(db, rascunho_id, esc))
    db.commit()


# ---------------------------------------------------------------------------
# Notas recorrentes
# ---------------------------------------------------------------------------

class AvisoIn(BaseModel):
    ativo: bool = False
    email: str | None = Field(None, max_length=1200)
    whatsapp: str | None = Field(None, max_length=30)
    anexo: bool = True  # PDF e XML da nota junto do aviso


class RecorrenteIn(BaseModel):
    empresa_id: int
    nome: str = Field(min_length=1, max_length=120)
    dia: int = Field(ge=1, le=31)
    competencia: str = "atual"
    ativa: bool = True
    dados: dict
    # Envio da nota por e-mail assim que for autorizada (vazio = e-mail do tomador)
    email_enviar: bool = False
    email_para: str | None = Field(None, max_length=1200)
    email_mensagem: str | None = Field(None, max_length=2000)
    email_assunto: str | None = Field(None, max_length=200)  # vazio = assunto padrão; aceita as variáveis
    # Envio do DANFSe ao tomador pelo WhatsApp do Contask (vazio = telefone do tomador)
    whatsapp_enviar: bool = False
    whatsapp_para: str | None = Field(None, max_length=30)
    aviso: AvisoIn | None = None


def _validar_whatsapp_recorrente(d: "RecorrenteIn", dados: dict) -> tuple[bool, str | None]:
    from app.core import whatsapp
    para = (d.whatsapp_para or "").strip()
    if not d.whatsapp_enviar:
        return False, para or None
    alvo = para or ((dados.get("tomador") or {}).get("telefone") or "")
    if not alvo.strip():
        raise HTTPException(422, "Para enviar pelo WhatsApp, informe o número ou cadastre o telefone do tomador.")
    try:
        numero = whatsapp.numero(alvo)
    except whatsapp.ErroWhatsapp as ex:
        raise HTTPException(422, str(ex)) from None
    return True, numero if para else None


def _variaveis_ok(texto: str | None, campo: str) -> None:
    x = textos.desconhecidas(texto)
    if x:
        validas = ", ".join("{" + v + "}" for v in textos.VARIAVEIS)
        raise HTTPException(422, f"Variável desconhecida {campo}: {', '.join('{' + v + '}' for v in x)}. Use: {validas}.")


def _validar_aviso(a: AvisoIn | None) -> dict | None:
    """Aviso de nota emitida: e-mail e/ou WhatsApp de quem cuida da recorrência. Vazio = desligado."""
    from app.core import whatsapp
    from app.emissor import envio_email
    if a is None or not a.ativo:
        return None
    email = (a.email or "").strip() or None
    zap = (a.whatsapp or "").strip() or None
    if not email and not zap:
        raise HTTPException(422, "Para avisar quando a nota sair, informe um e-mail ou um WhatsApp.")
    try:
        if email:
            email = ", ".join(envio_email.destinatarios(email))
        if zap:
            zap = whatsapp.numero(zap)
    except (envio_email.ErroEnvio, whatsapp.ErroWhatsapp) as ex:
        raise HTTPException(422, str(ex)) from None
    return {"email": email, "whatsapp": zap, "anexo": bool(a.anexo)}


def _validar_email_recorrente(d: RecorrenteIn, dados: dict) -> tuple[bool, str | None, str | None]:
    from app.emissor import envio_email
    _variaveis_ok(d.email_assunto, "no assunto")
    _variaveis_ok(d.email_mensagem, "na mensagem do e-mail")
    if not d.email_enviar:
        return False, (d.email_para or "").strip() or None, (d.email_mensagem or "").strip() or None
    para = (d.email_para or "").strip()
    try:
        envio_email.destinatarios(para or ((dados.get("tomador") or {}).get("email") or ""))
    except envio_email.ErroEnvio as ex:
        if not para:
            raise HTTPException(422, "Para enviar por e-mail, informe o destinatário ou cadastre o e-mail do tomador.") from None
        raise HTTPException(422, str(ex)) from None
    return True, para or None, (d.email_mensagem or "").strip() or None


@router.get("/variaveis")
def variaveis():
    hoje = datetime.now(BRASILIA).date()
    ex = textos.valores(hoje)
    return [{"nome": k, "descricao": v, "exemplo": ex[k]} for k, v in textos.VARIAVEIS.items()]


@router.get("/avisos/canais")
def canais_de_aviso():
    """Canais para o aviso de nota recorrente emitida. O WhatsApp liga quando a Evolution API estiver no ar."""
    from app.core import email as email_sistema, whatsapp
    return {"email": email_sistema.configurado(), "whatsapp": whatsapp.ligado()}


def _validar_recorrente(db: Session, d: RecorrenteIn) -> dict:
    from app.emissor.recorrencia import hoje_brasilia
    if d.competencia not in ("atual", "anterior"):
        raise HTTPException(422, "Competência inválida: use o mês da emissão ou o mês anterior.")
    dados = _validar_dados(d.dados)
    for campo in ("descricao", "info_complementar"):
        x = textos.desconhecidas(dados.get(campo))
        if x:
            validas = ", ".join("{" + v + "}" for v in textos.VARIAVEIS)
            raise HTTPException(422, f"Variável desconhecida: {', '.join('{' + v + '}' for v in x)}. Use: {validas}.")
    if ((dados.get("operacao") or {}).get("tipo")) in ("2", "3"):
        raise HTTPException(422, "Este tipo de operação cita a chave de uma nota anterior, que muda a cada mês: emita essas "
                                 "notas uma a uma ou escolha outro tipo.")
    hoje = hoje_brasilia()
    # Valida como uma emissão de hoje (tomador, valores, serviço da empresa)
    try:
        exemplo = {**dados, "descricao": textos.aplicar(dados.get("descricao"), hoje),
                   "info_complementar": textos.aplicar(dados.get("info_complementar"), hoje) or None}
        _entrada(EmissaoIn(**exemplo, empresa_id=d.empresa_id, competencia=hoje))
    except HTTPException:
        raise
    except ValueError as ex:
        raise HTTPException(422, f"Dados da nota incompletos: {ex}") from None
    serv = db.get(ServicoEmissor, dados.get("servico_id") or 0)
    if dados.get("servico_id") and (serv is None or serv.empresa_id != d.empresa_id):
        raise HTTPException(422, "Escolha um serviço desta empresa.")
    if serv is None and not dados.get("servico"):
        raise HTTPException(422, "Escolha um serviço desta empresa.")
    if not (dados.get("descricao") or "").strip():
        raise HTTPException(422, "Informe a descrição da nota.")
    return dados


def _recorrente_out(db: Session, r: NotaRecorrente) -> dict:
    from app.emissor.recorrencia import competencia_para
    d = r.dados or {}
    t = d.get("tomador") or {}
    ultima = db.get(NotaEmitida, r.ultima_nota_id) if r.ultima_nota_id else None
    prox = r.proxima_em
    return {
        "id": r.id, "empresa_id": r.empresa_id, "nome": r.nome, "dia": r.dia, "competencia": r.competencia,
        "ativa": r.ativa, "dados": d, "proxima_em": prox, "ultima_em": _com_fuso(r.ultima_em, timezone.utc), "ultimo_erro": r.ultimo_erro,
        "email_enviar": bool(r.email_enviar), "email_para": r.email_para, "email_mensagem": r.email_mensagem,
        "email_assunto": r.email_assunto, "aviso": r.aviso,
        "whatsapp_enviar": bool(r.whatsapp_enviar), "whatsapp_para": r.whatsapp_para,
        "whatsapp_tomador": t.get("telefone") or None,
        "email_tomador": t.get("email") or None,
        "tomador_nome": t.get("nome") or None, "tomador_documento": t.get("documento") or None, "valor": d.get("valor"),
        "previa": None if prox is None else {
            "data": prox, "competencia": competencia_para(r, prox), "descricao": textos.aplicar(d.get("descricao"), prox),
        },
        "ultima_nota": None if ultima is None else {"id": ultima.id, "numero_nfse": ultima.numero_nfse,
                                                    "situacao": ultima.situacao, "mensagem": ultima.mensagem},
        "criado_em": _com_fuso(r.criado_em, timezone.utc),
    }


def _recorrente(db: Session, rid: int, esc: int) -> NotaRecorrente:
    r = db.get(NotaRecorrente, rid)
    if r is None or r.escritorio_id != esc:
        raise HTTPException(404, "Recorrência não encontrada.")
    return r


@router.get("/empresas/{empresa_id}/recorrentes")
def listar_recorrentes(empresa_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    _empresa(db, empresa_id, esc)
    return [_recorrente_out(db, r) for r in db.scalars(select(NotaRecorrente).where(NotaRecorrente.empresa_id == empresa_id)
                                                      .order_by(NotaRecorrente.ativa.desc(), NotaRecorrente.nome))]


@router.post("/recorrentes", status_code=201)
def criar_recorrente(d: RecorrenteIn, request: Request, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.core.escritorios import exigir_plano
    from app.emissor.recorrencia import calcular_proxima, hoje_brasilia
    _empresa(db, d.empresa_id, esc)
    from app.core.escritorios import CONTRATE
    exigir_plano(db, esc, f"As notas recorrentes não fazem parte do teste grátis. {CONTRATE}")
    dados = _validar_recorrente(db, d)
    u = getattr(request.state, "usuario", None)
    r = NotaRecorrente(escritorio_id=esc, empresa_id=d.empresa_id, usuario_id=u.id if u else None, nome=d.nome.strip(),
                       dados=dados, dia=d.dia, competencia=d.competencia, ativa=d.ativa)
    r.email_enviar, r.email_para, r.email_mensagem = _validar_email_recorrente(d, dados)
    r.whatsapp_enviar, r.whatsapp_para = _validar_whatsapp_recorrente(d, dados)
    r.email_assunto, r.aviso = (d.email_assunto or "").strip() or None, _validar_aviso(d.aviso)
    r.proxima_em = calcular_proxima(r, hoje_brasilia()) if d.ativa else None
    db.add(r)
    db.commit()
    return _recorrente_out(db, r)


@router.put("/recorrentes/{recorrente_id}")
def editar_recorrente(recorrente_id: int, d: RecorrenteIn, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    from app.emissor.recorrencia import calcular_proxima, hoje_brasilia
    r = _recorrente(db, recorrente_id, esc)
    if d.empresa_id != r.empresa_id:
        raise HTTPException(422, "A recorrência é de outra empresa.")
    r.dados = _validar_recorrente(db, d)
    r.email_enviar, r.email_para, r.email_mensagem = _validar_email_recorrente(d, r.dados)
    r.whatsapp_enviar, r.whatsapp_para = _validar_whatsapp_recorrente(d, r.dados)
    r.email_assunto, r.aviso = (d.email_assunto or "").strip() or None, _validar_aviso(d.aviso)
    r.nome, r.dia, r.competencia, r.ativa = d.nome.strip(), d.dia, d.competencia, d.ativa
    r.proxima_em = calcular_proxima(r, hoje_brasilia()) if d.ativa else None
    r.ultimo_erro = None
    db.commit()
    return _recorrente_out(db, r)


@router.delete("/recorrentes/{recorrente_id}", status_code=204)
def excluir_recorrente(recorrente_id: int, db: Session = Depends(sessao), esc: int = Depends(escritorio_atual)):
    db.delete(_recorrente(db, recorrente_id, esc))
    db.commit()


# ---------------------------------------------------------------------------
# Emissão em lote por planilha
# ---------------------------------------------------------------------------

@router.get("/empresas/{empresa_id}/lote/modelo")
def modelo_lote(empresa_id: int, tipo: str = Query("cadastrado"), db: Session = Depends(sessao),
                esc: int = Depends(escritorio_atual)):
    """Planilha .xlsx de exemplo: "cadastrado" (cita o serviço da empresa) ou "codigos" (códigos em cada linha)."""
    from fastapi import Response
    from app.emissor import lote
    if tipo not in lote.TIPOS:
        raise HTTPException(422, "Modelo inválido: use cadastrado ou codigos.")
    e = _empresa(db, empresa_id, esc)
    nome = "notas_em_lote_servico_cadastrado.xlsx" if tipo == "cadastrado" else "notas_em_lote_com_codigos.xlsx"
    return Response(lote.modelo(db, e, tipo), headers={"Content-Disposition": f'attachment; filename="{nome}"'},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/empresas/{empresa_id}/lote/analisar")
async def analisar_lote(empresa_id: int, arquivo: UploadFile | None = File(None), db: Session = Depends(sessao),
                        esc: int = Depends(escritorio_atual)):
    """Confere a planilha linha a linha, sem enviar nada à Sefin, e devolve o resumo e o corpo de cada nota."""
    from fastapi.concurrency import run_in_threadpool
    from app.emissor import lote
    if arquivo is None:
        raise HTTPException(422, "Selecione a planilha (.xlsx).")
    conteudo = await arquivo.read()
    if len(conteudo) > lote.MAX_BYTES:
        raise HTTPException(422, "Arquivo grande demais (máximo 5 MB).")
    if not (arquivo.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(422, "Envie a planilha no formato .xlsx (baixe um dos modelos).")
    e = _empresa(db, empresa_id, esc)
    return await run_in_threadpool(lote.analisar, db, esc, e, conteudo)
