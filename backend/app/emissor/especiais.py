"""Grupos da DPS que dependem do código do serviço (Anexo I da NFS-e v1.02, de 08/12/2026).

- Obra (serv/obra), obrigatório nos subitens de construção civil (E0370) e proibido nos demais (E0372):
  identificação da obra pelo CNO (cObra), pelo Cadastro Imobiliário Brasileiro (cCIB) ou pelo endereço.
  O CEP da obra tem de ser do município do local da prestação (E0380).
- Atividade de evento (serv/atvEvento), obrigatório no item 12 (diversões, lazer, entretenimento) e no
  subitem 17.10 (feiras, exposições, congressos) (E0390); proibido nos demais (E0392). Nome, datas de
  início e fim e a identificação dada pelo município ou o endereço (o CEP também do local da prestação, E0398).
- Imóvel (IBSCBS/imovel), obrigatório quando o cIndOp é de operação com bem imóvel (02xxxx) e o código não
  é de obra (E0932); proibido nos códigos de obra (E0931). Só existe quando o grupo IBSCBS vai na DPS
  (empresa fora do Simples, e sempre no ISSNet do DF). No leiaute novo (NT 009) leva o município do imóvel
  e as unidades imobiliárias (E0938).

Os dados ficam guardados na nota como {"obra": {...}, "evento": {...}, "imovel": {...}}.
"""
from __future__ import annotations

import re
from datetime import date

# Subitens de construção civil (E0370): 07.02.01, 07.02.02, 07.04.01, 07.05.01, 07.05.02, 07.06.01,
# 07.06.02, 07.07.01, 07.08.01, 07.17.01, 07.19.01, 14.14.03 e 14.14.04
CODIGOS_OBRA = {"070201", "070202", "070401", "070501", "070502", "070601", "070602", "070701", "070801",
                "071701", "071901", "141403", "141404"}
# cIndOp de operação com bem imóvel (tabela de indicadores da operação, Anexo VII)
CINDOP_IMOVEL = {"020101", "020201", "020202", "020301", "020401"}
GRUPOS = ("obra", "evento", "imovel")


def pede_obra(ctribnac: str | None) -> bool:
    return (ctribnac or "") in CODIGOS_OBRA


def pede_evento(ctribnac: str | None) -> bool:
    c = ctribnac or ""
    return c.startswith("12") or c.startswith("1710")


def pede_imovel(ctribnac: str | None, cindop: str | None) -> bool:
    return (cindop or "") in CINDOP_IMOVEL and not pede_obra(ctribnac)


def grupos(ctribnac: str | None, cindop: str | None) -> list[str]:
    """Grupos que o código pede (o de imóvel só vale quando o grupo IBSCBS vai na DPS)."""
    return [g for g, pede in (("obra", pede_obra(ctribnac)), ("evento", pede_evento(ctribnac)),
                              ("imovel", pede_imovel(ctribnac, cindop))) if pede]


def _dig(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def _txt(v, maximo: int) -> str | None:
    v = " ".join(str(v or "").split())
    return v[:maximo] or None


def _codigo(v, maximo: int) -> str | None:
    """CNO, CIB, identificação do evento, inscrição imobiliária: letras e números, sem pontuação."""
    v = re.sub(r"[^0-9A-Za-z]", "", str(v or "")).upper()
    if len(v) > maximo:
        raise ValueError(f"O código {v} passa de {maximo} caracteres.")
    return v or None


def _endereco(e: dict | None, onde: str) -> dict | None:
    if not e or not any((e.get(k) or "") for k in ("cep", "logradouro", "numero", "bairro", "cod_municipio")):
        return None
    cep, mun = _dig(e.get("cep")), _dig(e.get("cod_municipio"))
    end = {"cep": cep, "cod_municipio": mun or None, "logradouro": _txt(e.get("logradouro"), 255),
           "numero": _txt(e.get("numero"), 60), "complemento": _txt(e.get("complemento"), 156),
           "bairro": _txt(e.get("bairro"), 60)}
    if len(cep) != 8:
        raise ValueError(f"Informe o CEP {onde} com 8 dígitos.")
    if mun and len(mun) != 7:
        raise ValueError(f"O código IBGE do município {onde} deve ter 7 dígitos.")
    if not (end["logradouro"] and end["numero"] and end["bairro"]):
        raise ValueError(f"Complete o endereço {onde}: logradouro, número e bairro.")
    return end


def _data(v, rotulo: str) -> str:
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except (TypeError, ValueError):
        raise ValueError(f"Informe a data de {rotulo} do evento.") from None


def _cib(v) -> str | None:
    cib = _codigo(v, 8)
    if cib and len(cib) != 8:
        raise ValueError("O CIB (Cadastro Imobiliário Brasileiro) tem 8 caracteres: 7 mais o dígito verificador (E0373).")
    return cib


def _obra(o: dict) -> dict | None:
    obra = {"cno": _codigo(o.get("cno"), 30), "cib": _cib(o.get("cib")),
            "inscricao_imobiliaria": _codigo(o.get("inscricao_imobiliaria"), 30),
            "endereco": _endereco(o.get("endereco"), "da obra")}
    if not (obra["cno"] or obra["cib"] or obra["endereco"]):
        return None
    return obra


def _evento(v: dict) -> dict | None:
    if not any(v.get(k) for k in ("nome", "inicio", "fim", "identificacao", "endereco")):
        return None
    nome = _txt(v.get("nome"), 255)
    if not nome:
        raise ValueError("Informe o nome do evento.")
    ev = {"nome": nome, "inicio": _data(v.get("inicio"), "início"), "fim": _data(v.get("fim"), "fim"),
          "identificacao": _codigo(v.get("identificacao"), 30), "endereco": _endereco(v.get("endereco"), "do evento")}
    if ev["fim"] < ev["inicio"]:
        raise ValueError("A data de fim do evento não pode ser anterior à de início.")
    return ev


def _imovel(i: dict) -> dict | None:
    im = {"cib": _cib(i.get("cib")), "inscricao_imobiliaria": _codigo(i.get("inscricao_imobiliaria"), 30),
          "endereco": _endereco(i.get("endereco"), "do imóvel")}
    mun = _dig(i.get("cod_municipio"))
    if mun and len(mun) != 7:
        raise ValueError("O código IBGE do município do imóvel deve ter 7 dígitos.")
    im["cod_municipio"] = mun or None
    if not (im["cib"] or im["endereco"]):
        return None
    return im


def normalizar(dados: dict | None, ctribnac: str | None, cindop: str | None) -> dict | None:
    """Limpa os grupos informados e guarda só os que o código pede (os demais seriam recusados pela Sefin).
    Erros de formato saem como ValueError com a mensagem para o usuário."""
    if not dados:
        return None
    pedidos = grupos(ctribnac, cindop)
    saida = {}
    for nome, fn in (("obra", _obra), ("evento", _evento), ("imovel", _imovel)):
        if nome in pedidos and dados.get(nome):
            g = fn(dados[nome])
            if g:
                saida[nome] = g
    return saida or None


def municipio_local(especiais: dict | None) -> str | None:
    """Município do endereço da obra ou do evento: é o local da prestação (o CEP tem de ser de lá)."""
    for g in ("obra", "evento"):
        mun = ((especiais or {}).get(g) or {}).get("endereco") or {}
        if mun.get("cod_municipio"):
            return mun["cod_municipio"]
    return None
