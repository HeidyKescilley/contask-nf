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

- Operação (IBSCBS/tpOper, gRefNFSe e tpEnteGov): o tipo da operação é obrigatório em compra de governo e nos
  subitens 10.05, 15.09, 17.12 e 25.05 (E0903) e proibido nos demais (E0904). Com tipo 2 ou 3, vai a chave da
  NFS-e da outra parte (E0905, E0906, E0907). Como o imóvel, só existe quando o grupo IBSCBS vai na DPS. No
  leiaute novo, 15.09 e 25.05 deixam de usar o tipo (NT 009, item 2.20): ver leva_operacao.

Os dados ficam guardados na nota como {"obra": {...}, "evento": {...}, "imovel": {...}, "operacao": {...}}.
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
# Subitens que exigem o tipo da operação mesmo sem compra de governo (LC 214/2025, art. 254, III e IV)
SUBITENS_OPERACAO = ("1005", "1509", "1712", "2505")
SUBITENS_OPERACAO_NT009 = ("1005", "1712")
TIPOS_OPERACAO = {
    "1": "Serviço prestado agora, pagamento depois",
    "2": "Pagamento recebido agora, serviço já prestado antes",
    "3": "Serviço prestado agora, pagamento já recebido antes",
    "4": "Pagamento recebido agora, serviço será prestado depois",
    "5": "Serviço e pagamento no mesmo momento",
}
ENTES_GOVERNAMENTAIS = {"1": "União", "2": "Estado", "3": "Distrito Federal", "4": "Município"}
TIPOS_COM_REFERENCIA = ("2", "3")


def pede_obra(ctribnac: str | None) -> bool:
    return (ctribnac or "") in CODIGOS_OBRA


def pede_evento(ctribnac: str | None) -> bool:
    c = ctribnac or ""
    return c.startswith("12") or c.startswith("1710")


def pede_imovel(ctribnac: str | None, cindop: str | None) -> bool:
    return (cindop or "") in CINDOP_IMOVEL and not pede_obra(ctribnac)


def pede_operacao(ctribnac: str | None, ente: str | None = None) -> bool:
    """tpOper obrigatório (E0903): compra de governo ou um dos subitens da lista."""
    return bool(ente) or (ctribnac or "")[:4] in SUBITENS_OPERACAO


def leva_operacao(ctribnac: str | None, ente: str | None, nt009: bool) -> bool:
    """O tpOper vai no XML? Na NT 009, cessão onerosa (25.05) e arrendamento (15.09) não usam mais o campo."""
    return bool(ente) or (ctribnac or "")[:4] in (SUBITENS_OPERACAO_NT009 if nt009 else SUBITENS_OPERACAO)


def chave_nfse_valida(chave: str) -> bool:
    """50 dígitos, com o verificador em módulo 11 (pesos 2 a 9 a partir da direita)."""
    if not re.fullmatch(r"[0-9]{50}", chave):
        return False
    resto = sum(int(c) * (2 + i % 8) for i, c in enumerate(reversed(chave[:49]))) % 11
    return int(chave[49]) == (0 if resto < 2 else 11 - resto)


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


def _operacao(o: dict, ctribnac: str | None) -> dict | None:
    tipo, ente = _txt(o.get("tipo"), 1), _txt(o.get("ente_governamental"), 1)
    if not pede_operacao(ctribnac, ente):
        return None
    if tipo and tipo not in TIPOS_OPERACAO:
        raise ValueError("Tipo da operação inválido: use de 1 a 5.")
    if ente and ente not in ENTES_GOVERNAMENTAIS:
        raise ValueError("Ente governamental inválido: use 1 (União), 2 (Estado), 3 (Distrito Federal) ou 4 (Município).")
    notas = list(dict.fromkeys(c for c in (_dig(n) for n in o.get("notas_referenciadas") or []) if c))
    if notas and tipo not in TIPOS_COM_REFERENCIA:
        raise ValueError("A nota de referência só vai com o tipo da operação 2 ou 3 (E0906).")
    if len(notas) > 99:
        raise ValueError("Informe até 99 notas de referência.")
    for c in notas:
        if not chave_nfse_valida(c):
            raise ValueError(f"A chave da nota de referência {c or '-'} não é válida: são 50 dígitos (E0907).")
    if not (tipo or ente):
        return None
    return {"tipo": tipo, "ente_governamental": ente, "notas_referenciadas": notas}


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
    if dados.get("operacao"):
        op = _operacao(dados["operacao"], ctribnac)
        if op:
            saida["operacao"] = op
    return saida or None


def municipio_local(especiais: dict | None) -> str | None:
    """Município do endereço da obra ou do evento: é o local da prestação (o CEP tem de ser de lá)."""
    for g in ("obra", "evento"):
        mun = ((especiais or {}).get(g) or {}).get("endereco") or {}
        if mun.get("cod_municipio"):
            return mun["cod_municipio"]
    return None
