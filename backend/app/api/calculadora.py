"""Calculadora de preços da reforma no site (página /calculadora-reforma/, sem login).

A pessoa preenche o produto, o regime e os valores; só no fim deixa nome, e-mail e WhatsApp. O resultado NUNCA volta
para a tela: vai por e-mail e pelo WhatsApp do Contask, para o contato deixado ser verdadeiro. O pedido vira um lead
(campanha "precificacao", resultado "calculadora") com o cálculo guardado, e um contato do atendimento com a mensagem
enviada, para a Luiza e a equipe saberem do que se trata quando a pessoa responder.

A conta é a mesma da precificação do sistema (reforma/precificacao.py), com os padrões de quem não tem empresa
cadastrada: redução do fornecedor no padrão do Presumido e a classificação escolhida pela consulta de produtos.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.auth import ip_cliente
from app.api.leads import WHATSAPP_SUPORTE, _clique, _esc, _telefone
from app.core import autenticacao as auth
from app.core import email as correio
from app.core.db import nova_sessao, sessao
from app.models import Lead, agora
from app.reforma import precificacao as motor

log = logging.getLogger(__name__)
publico = APIRouter(prefix="/api/publico", tags=["site"])

D, CEM = Decimal, Decimal(100)
LINK_TESTE = "https://contasknf.com.br/reforma-tributaria/#teste"
REGIMES = {"simples": "Simples Nacional", "presumido": "Lucro Presumido", "real": "Lucro Real"}
ANEXOS = ("I", "II", "III", "IV", "V")
# Até 5 cálculos por IP por hora e 5 por e-mail ou WhatsApp por dia
limite_ip = auth.Limitador(maximo=5, janela=60 * 60)
limite_contato = auth.Limitador(maximo=5, janela=24 * 60 * 60)


class ProdutoCalc(BaseModel):
    descricao: str = Field(min_length=2, max_length=200)
    ncm: str | None = Field(default=None, pattern=r"^\d{8}$")
    cclasstrib: str | None = Field(default=None, pattern=r"^\d{6}$")
    tipo: Literal["mercadoria", "servico"] = "mercadoria"
    preco: Decimal = Field(gt=0, le=100_000_000)  # preço de venda de hoje, com ICMS ou ISS dentro
    aliquota: Decimal | None = Field(default=None, ge=0, le=60)  # ICMS ou ISS da venda, % (fora do Simples)
    sem_pis_cofins: bool = False  # monofásico, alíquota zero, isento
    custo: Decimal | None = Field(default=None, ge=0, le=100_000_000)  # quanto paga ao fornecedor, por unidade
    icms_compra: Decimal = Field(default=D(0), ge=0, le=60)  # % destacado na nota de compra
    ipi: Decimal = Field(default=D(0), ge=0, le=100_000_000)  # R$ por unidade
    st: Decimal = Field(default=D(0), ge=0, le=100_000_000)  # R$ por unidade
    frete: Decimal = Field(default=D(0), ge=0, le=100_000_000)  # R$ por unidade
    fornecedor_simples: bool = False


class PedidoCalculadora(BaseModel):
    perfil: Literal["empresa", "contabilidade"]
    regime: Literal["simples", "presumido", "real"]
    aproveita_icms: bool = True
    das_aliquota: Decimal | None = Field(default=None, gt=0, lt=40)  # Simples: alíquota efetiva do DAS de hoje, %
    anexo: Literal["I", "II", "III", "IV", "V"] | None = None  # Simples: anexo da LC 123/2006
    produto: ProdutoCalc
    nome: str = Field(min_length=2, max_length=200)
    empresa: str | None = Field(default=None, max_length=200)
    email: str = Field(max_length=200)
    telefone: str = Field(max_length=30)
    aceite: bool = False
    origem: str | None = Field(default=None, max_length=300)
    clique: str | None = Field(default=None, max_length=300)
    site: str | None = None  # campo escondido: só robô preenche


def calcular(p: PedidoCalculadora) -> dict:
    """O cálculo, com as recusas do motor viradas em 422 (a mensagem aparece na tela; o resultado, não)."""
    pr = p.produto
    simples = p.regime == "simples"
    if simples and (p.das_aliquota is None or p.anexo is None):
        raise HTTPException(422, "Informe a alíquota efetiva do DAS e o anexo do Simples Nacional.")
    if not simples and pr.aliquota is None:
        raise HTTPException(422, f"Informe o {'ISS' if pr.tipo == 'servico' else 'ICMS'} da venda.")
    avisos = []
    cclass = pr.cclasstrib
    if cclass and motor.classe(cclass) is None:
        raise HTTPException(422, "Classificação do produto não encontrada. Busque o produto de novo.")
    if not cclass:
        cclass = "000001"
        avisos.append("Sem a classificação do produto, usamos a tributação cheia (sem redução).")
    v = motor.Venda(preco=pr.preco, aliquota=(pr.aliquota or D(0)) / CEM, tipo=pr.tipo, sem_pis_cofins=pr.sem_pis_cofins,
                    cclasstrib=cclass)
    c = None
    if pr.custo:
        c = motor.Compra(preco=pr.custo, frete=pr.frete, ipi=pr.ipi, st=pr.st, icms=pr.custo * pr.icms_compra / CEM,
                         tipo=pr.tipo, simples=pr.fornecedor_simples, credito_simples=D(0), cclasstrib=cclass)
    else:
        avisos.append("Sem o custo da compra, o cálculo considera que o fornecedor mantém o preço.")
    if c and c.simples:
        avisos.append("Fornecedor do Simples: até as notas de 2027 mostrarem a CBS e o IBS, tratamos a compra como "
                      "dentro do DAS, sem crédito.")
    reducao = D(str(motor.parametros()["reducao_fornecedor"]["presumido"]))
    o = motor.Opcoes(regime=p.regime, aproveita_icms=p.aproveita_icms, reducao_fornecedor=reducao)
    try:
        if simples:
            r = motor.serializar(motor.calcular_simples(v, c, motor.Simples(p.das_aliquota / CEM, p.anexo, reducao)))
        else:
            r = motor.serializar(motor.calcular(v, c, o))
    except motor.Recusa as ex:
        raise HTTPException(422, ex.mensagem) from None
    r["avisos"] = avisos
    r["classe"] = {"codigo": cclass, "descricao": (motor.classe(cclass) or {}).get("descricao")}
    r["regime"] = p.regime
    return r


@publico.post("/precificacao", status_code=201)
def pedir_calculo(p: PedidoCalculadora, request: Request, tarefas: BackgroundTasks, db: Session = Depends(sessao)):
    if p.site:  # robô
        return {"situacao": "enviado", "email": auth.normalizar_email(p.email), "whatsapp": True}
    ip = ip_cliente(request)
    if limite_ip.bloqueado(ip):
        raise HTTPException(429, "Muitos cálculos feitos daqui na última hora. Tente de novo mais tarde.")
    if not p.aceite:
        raise HTTPException(422, "Para receber o resultado, marque que aceita o envio por e-mail e WhatsApp.")
    email = auth.normalizar_email(p.email)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Informe um e-mail válido.")
    telefone = _telefone(p.telefone)
    if limite_contato.bloqueado(email, telefone):
        raise HTTPException(429, "Você já fez vários cálculos hoje. Para calcular sem limite, use o teste grátis.")
    resultado = calcular(p)
    limite_ip.falhou(ip)
    limite_contato.falhou(email, telefone)
    nome = " ".join(p.nome.split())
    empresa = " ".join((p.empresa or "").split())
    lead = Lead(nome=empresa or nome, contato=nome, segmento="contabilidade" if p.perfil == "contabilidade" else "nenhum",
                email=email, telefone=telefone, ip=ip, campanha="precificacao", resultado="calculadora",
                email_status="pendente", aceita_whatsapp=True, clique=_clique(p.clique),
                origem=(p.origem or request.headers.get("referer") or "")[:300] or None,
                calculo={"entrada": motor.serializar(p.model_dump(include={"perfil", "regime", "aproveita_icms", "das_aliquota",
                                                                            "anexo", "produto"})),
                         "resultado": resultado, "whatsapp": "pendente"})
    db.add(lead)
    db.commit()
    tarefas.add_task(enviar_resultado, lead.id)
    return {"situacao": "enviado", "email": email, "whatsapp": True}


# ---------------------------------------------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------------------------------------------

def moeda(x) -> str:
    s = f"{float(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def pct(x, casas: int = 1) -> str:
    return f"{float(x) * 100:.{casas}f}".replace(".", ",") + "%"


def _data(iso: str) -> str:
    a, m, d = iso.split("-")
    return f"{d}/{m}/{a}"


def _classe(r: dict) -> str:
    c = r["classe"]
    txt = f"{c['codigo']}" + (f", {c['descricao'].rstrip('.')}" if c.get("descricao") else "")
    if r["reducao_cbs"] or r["reducao_ibs"]:
        txt += f" (redução de {pct(r['reducao_cbs'], 0)} na CBS e de {pct(r['reducao_ibs'], 0)} no IBS)"
    return txt


def _cenarios(r: dict) -> list[tuple[str, dict]]:
    out = [("Se o fornecedor mantiver o preço", r["mantem"])]
    if r.get("baixa"):
        out.append(("Se o fornecedor baixar o preço", r["baixa"]))
    return out


AVISO = ("É uma estimativa com as regras publicadas até hoje e os valores que você informou. Não considera "
         "regimes específicos nem o adicional do IRPJ. Confira com o seu contador antes de mudar a tabela de preços.")


def texto_email(lead: Lead) -> tuple[str, str, str]:
    r, e = lead.calculo["resultado"], lead.calculo["entrada"]
    if r["regime"] == "simples":
        return email_simples(lead)
    produto = e["produto"]["descricao"]
    inicio = _data(r["parametros"]["inicio"])
    nome = (lead.contato or lead.nome).split()[0]
    assunto = f"Seu preço para 2027: {produto}"[:150]
    linhas = [f"Olá, {nome}!", "", f"Este é o cálculo que você fez na calculadora de preços do Contask NF para {produto} "
              f"({REGIMES[r['regime']]}).", "", f"Preço de hoje: {moeda(r['preco_hoje'])}", "",
              f"A partir de {inicio}, para manter o lucro em reais:"]
    for titulo, c in _cenarios(r):
        linhas += ["", titulo + ":", f"- Preço do produto: {moeda(c['ps'])}", f"- CBS: {moeda(c['cbs'])}",
                   f"- IBS: {moeda(c['ibs'])}", f"- Total da nota: {moeda(c['nota'])}"]
    linhas += ["", f"Classificação usada: {_classe(r)}."] + [f"Obs.: {a}" for a in r.get("avisos", [])]
    if r.get("nota_base"):
        linhas.append(f"Obs.: {r['nota_base']}")
    linhas += ["", AVISO, "", "Quer calcular todos os produtos com as suas notas de venda e de compra? "
               f"Teste o Contask Reforma por 14 dias grátis: {LINK_TESTE}", "",
               f"Dúvidas? Responda este e-mail ou chame no WhatsApp {WHATSAPP_SUPORTE}.", "", "Equipe Contask NF"]
    texto = "\n".join(linhas)

    def bloco(titulo: str, c: dict, principal: bool) -> str:
        fundo = "#eef2ff" if principal else "#ffffff"
        linhas_html = "".join(
            f'<tr><td style="padding:3px 0;color:#5b5b76">{_esc(k)}</td><td align="right" style="padding:3px 0;font-variant-numeric:tabular-nums">{_esc(v)}</td></tr>'
            for k, v in (("Preço do produto", moeda(c["ps"])), ("CBS", moeda(c["cbs"])), ("IBS", moeda(c["ibs"]))))
        return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{fundo};border:1px solid #e4e4f0;border-radius:12px;margin:0 0 12px">'
                f'<tr><td style="padding:14px 16px">'
                f'<div style="font-size:13px;font-weight:bold">{_esc(titulo)}</div>'
                f'<div style="font-size:26px;font-weight:bold;margin:4px 0 0;font-variant-numeric:tabular-nums">{moeda(c["nota"])}</div>'
                f'<div style="font-size:12px;color:#5b5b76;margin:0 0 8px">total da nota, com CBS e IBS por fora</div>'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:14px">{linhas_html}</table>'
                f'</td></tr></table>')

    blocos = "".join(bloco(t, c, i == 0) for i, (t, c) in enumerate(_cenarios(r)))
    obs = "".join(f'<p style="margin:0 0 6px;color:#5b5b76;font-size:13px">{_esc(a)}</p>'
                  for a in [*r.get("avisos", []), *([r["nota_base"]] if r.get("nota_base") else [])])
    html = f"""<!doctype html><html lang="pt-BR"><body style="margin:0;background:#f7f7fc;font-family:'DM Sans',Arial,Helvetica,sans-serif;color:#1e1b4b">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border:1px solid #e4e4f0;border-radius:16px">
<tr><td style="padding:28px">
<img src="https://contasknf.com.br/brand/contasknf-logo-horizontal.png" alt="Contask NF" width="150" height="32" style="display:block;border:0;font-size:18px;font-weight:bold;color:#1e1b4b">
<h1 style="font-size:22px;margin:18px 0 8px">Olá, {_esc(nome)}!</h1>
<p style="margin:0 0 18px;color:#5b5b76;font-size:15px">Este é o cálculo que você fez para <b style="color:#1e1b4b">{_esc(produto)}</b> ({REGIMES[r['regime']]}).</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:15px;margin:0 0 16px"><tr><td style="color:#5b5b76">Preço de hoje</td><td align="right" style="font-weight:bold;font-variant-numeric:tabular-nums">{moeda(r['preco_hoje'])}</td></tr></table>
<p style="margin:0 0 10px;font-size:15px;font-weight:bold">A partir de {inicio}, para manter o lucro em reais:</p>
{blocos}
<p style="margin:4px 0 6px;color:#5b5b76;font-size:13px">Classificação usada: {_esc(_classe(r))}.</p>
{obs}
<p style="margin:14px 0 0;color:#5b5b76;font-size:12px;line-height:18px">{_esc(AVISO)}</p>
<p style="margin:22px 0 8px;font-size:15px">Quer calcular todos os produtos com as suas notas de venda e de compra?</p>
<p style="margin:0 0 22px"><a href="{LINK_TESTE}" style="display:inline-block;background:#4338ca;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:bold">Testar 14 dias grátis</a></p>
<p style="margin:0;color:#5b5b76;font-size:14px">Dúvidas? Responda este e-mail ou chame no WhatsApp {WHATSAPP_SUPORTE}.</p>
</td></tr></table></td></tr></table></body></html>"""
    return assunto, texto, html


def texto_whatsapp(lead: Lead) -> str:
    """O e-mail sai antes: a mensagem só fala dele quando ele saiu."""
    r, e = lead.calculo["resultado"], lead.calculo["entrada"]
    if r["regime"] == "simples":
        return whatsapp_simples(lead)
    nome = (lead.contato or lead.nome).split()[0]
    partes = [f"Oi, {nome}! Aqui é do Contask NF. Este é o cálculo que você fez na calculadora de preços para "
              f"*{e['produto']['descricao']}* ({REGIMES[r['regime']]}).",
              f"Preço de hoje: {moeda(r['preco_hoje'])}\nA partir de {_data(r['parametros']['inicio'])}, para manter o lucro em reais:"]
    for titulo, c in _cenarios(r):
        partes.append(f"*{titulo}*\nPreço do produto: {moeda(c['ps'])}\nCBS: {moeda(c['cbs'])}\nIBS: {moeda(c['ibs'])}\n"
                      f"*Total da nota: {moeda(c['nota'])}*")
    email = " Mandei os detalhes também por e-mail." if lead.email_status == "enviado" else ""
    if r.get("nota_base"):
        partes.append(r["nota_base"])
    partes.append("É uma estimativa com os valores que você informou; confira com o seu contador antes de mudar a "
                  f"tabela.{email}\n\nQuer calcular todos os produtos com as suas notas? "
                  f"O teste do Contask Reforma é grátis por 14 dias: {LINK_TESTE}")
    return "\n\n".join(partes)


# --- Simples Nacional: tradicional x híbrido -------------------------------------------------------------------

OPCAO = ("A escolha é semestral, feita no Portal do Simples Nacional antes de cada semestre (LC 214/2025, art. 41). "
         "Ela pesa mais para quem vende para outras empresas, que passam a olhar o crédito da compra.")
ATENCAO_TRADICIONAL = ("No tradicional a empresa não aproveita crédito das compras: se o fornecedor passar a cobrar a CBS "
                       "e o IBS por fora, o custo sobe e o preço precisa acompanhar.")


def _pct_br(x, casas: int = 2) -> str:
    return f"{float(x) * 100:.{casas}f}".replace(".", ",") + "%"


def _formatos(r: dict) -> tuple[list[str], list[str]]:
    """O formato de cada modelo, em frases: como se paga e o que aparece na nota."""
    t, a, ah = r["tradicional"], r["das"], r["das_hibrido"]
    tradicional = [
        "Tudo continua numa guia só, o DAS, com a mesma alíquota de hoje: a CBS ocupa o lugar do PIS e da Cofins.",
        "A nota não destaca a CBS e o IBS por fora.",
        f"O cliente que é empresa só aproveita como crédito a parte da CBS paga no DAS: cerca de {moeda(t['credito_cliente'])} nesta venda.",
    ]
    hibrido = [
        f"O DAS continua para os outros tributos, sem a parte da CBS: a alíquota cai de cerca de {_pct_br(a)} para {_pct_br(ah)}.",
        "A CBS e o IBS são apurados por fora, destacados na nota e pagos à parte, como nas empresas do Lucro Presumido e do Real.",
        "A empresa passa a aproveitar o crédito da CBS e do IBS que vêm nas notas de compra, e o cliente aproveita o crédito cheio.",
    ]
    return tradicional, hibrido


def email_simples(lead: Lead) -> tuple[str, str, str]:
    r, e = lead.calculo["resultado"], lead.calculo["entrada"]
    produto = e["produto"]["descricao"]
    inicio = _data(r["parametros"]["inicio"])
    nome = (lead.contato or lead.nome).split()[0]
    assunto = f"Seu preço para 2027 no Simples: {produto}"[:150]
    t = r["tradicional"]
    fmt_t, fmt_h = _formatos(r)
    linhas = [f"Olá, {nome}!", "", f"Este é o cálculo que você fez na calculadora de preços do Contask NF para {produto} "
              f"(Simples Nacional, Anexo {r['anexo']}, DAS de {_pct_br(r['das'])}).", "",
              f"Preço de hoje: {moeda(r['preco_hoje'])}", "", f"A partir de {inicio}, o Simples tem dois modelos:", "",
              "MODELO TRADICIONAL (CBS e IBS dentro do DAS): nada muda.", f"- Preço: {moeda(t['nota'])}, o mesmo de hoje."]
    linhas += [f"- {x}" for x in fmt_t] + ["", "MODELO HÍBRIDO (CBS e IBS por fora do DAS): o preço muda.",
                                           "Para manter o lucro em reais:"]
    for titulo, c in _cenarios_h(r):
        linhas += [f"{titulo}:", f"- Preço do produto: {moeda(c['ps'])}", f"- CBS: {moeda(c['cbs'])}",
                   f"- IBS: {moeda(c['ibs'])}", f"- Total da nota: {moeda(c['nota'])}",
                   f"- Crédito para o seu cliente: {moeda(c['credito_cliente'])}"]
    linhas += [f"- {x}" for x in fmt_h]
    linhas += ["", OPCAO, ATENCAO_TRADICIONAL, "", f"Classificação usada: {_classe(r)}."]
    linhas += [f"Obs.: {x}" for x in r.get("avisos", [])]
    linhas += ["", AVISO, "", "Quer comparar os dois modelos com todas as suas notas? O simulador 2027 do Contask Reforma "
               f"faz isso, 14 dias grátis: {LINK_TESTE}", "", f"Dúvidas? Responda este e-mail ou chame no WhatsApp {WHATSAPP_SUPORTE}.",
               "", "Equipe Contask NF"]
    texto = "\n".join(linhas)

    def lista(itens: list[str]) -> str:
        return "".join(f'<li style="margin:0 0 4px">{_esc(x)}</li>' for x in itens)

    def linhas_html(pares) -> str:
        return "".join(f'<tr><td style="padding:3px 0;color:#5b5b76">{_esc(k)}</td><td align="right" style="padding:3px 0;font-variant-numeric:tabular-nums">{_esc(v)}</td></tr>'
                       for k, v in pares)

    def caixa(titulo: str, selo: str, valor: str, legenda: str, pares, itens, principal: bool) -> str:
        fundo = "#eef2ff" if principal else "#ffffff"
        return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{fundo};border:1px solid #e4e4f0;border-radius:12px;margin:0 0 12px">'
                f'<tr><td style="padding:14px 16px">'
                f'<div style="font-size:13px;font-weight:bold">{_esc(titulo)} <span style="font-weight:normal;color:#5b5b76">· {_esc(selo)}</span></div>'
                f'<div style="font-size:26px;font-weight:bold;margin:4px 0 0;font-variant-numeric:tabular-nums">{valor}</div>'
                f'<div style="font-size:12px;color:#5b5b76;margin:0 0 8px">{_esc(legenda)}</div>'
                + (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:14px;margin:0 0 8px">{linhas_html(pares)}</table>' if pares else "")
                + f'<ul style="margin:0;padding-left:18px;font-size:13px;line-height:19px;color:#5b5b76">{lista(itens)}</ul>'
                f'</td></tr></table>')

    blocos = caixa("Modelo tradicional", "CBS e IBS dentro do DAS", moeda(t["nota"]), "nada muda: o mesmo preço de hoje",
                   None, fmt_t, False)
    for i, (titulo, c) in enumerate(_cenarios_h(r)):
        blocos += caixa("Modelo híbrido", titulo.lower(), moeda(c["nota"]), "total da nota, com CBS e IBS por fora",
                        (("Preço do produto", moeda(c["ps"])), ("CBS", moeda(c["cbs"])), ("IBS", moeda(c["ibs"])),
                         ("Crédito para o seu cliente", moeda(c["credito_cliente"]))), fmt_h if i == 0 else [], True)
    obs = "".join(f'<p style="margin:0 0 6px;color:#5b5b76;font-size:13px">{_esc(x)}</p>' for x in r.get("avisos", []))
    html = f"""<!doctype html><html lang="pt-BR"><body style="margin:0;background:#f7f7fc;font-family:'DM Sans',Arial,Helvetica,sans-serif;color:#1e1b4b">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border:1px solid #e4e4f0;border-radius:16px">
<tr><td style="padding:28px">
<img src="https://contasknf.com.br/brand/contasknf-logo-horizontal.png" alt="Contask NF" width="150" height="32" style="display:block;border:0;font-size:18px;font-weight:bold;color:#1e1b4b">
<h1 style="font-size:22px;margin:18px 0 8px">Olá, {_esc(nome)}!</h1>
<p style="margin:0 0 18px;color:#5b5b76;font-size:15px">Este é o cálculo que você fez para <b style="color:#1e1b4b">{_esc(produto)}</b> (Simples Nacional, Anexo {_esc(r['anexo'])}, DAS de {_pct_br(r['das'])}).</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:15px;margin:0 0 16px"><tr><td style="color:#5b5b76">Preço de hoje</td><td align="right" style="font-weight:bold;font-variant-numeric:tabular-nums">{moeda(r['preco_hoje'])}</td></tr></table>
<p style="margin:0 0 10px;font-size:15px;font-weight:bold">A partir de {inicio}, o Simples tem dois modelos:</p>
{blocos}
<p style="margin:4px 0 6px;color:#5b5b76;font-size:13px">{_esc(OPCAO)}</p>
<p style="margin:0 0 6px;color:#5b5b76;font-size:13px">{_esc(ATENCAO_TRADICIONAL)}</p>
<p style="margin:0 0 6px;color:#5b5b76;font-size:13px">Classificação usada: {_esc(_classe(r))}.</p>
{obs}
<p style="margin:14px 0 0;color:#5b5b76;font-size:12px;line-height:18px">{_esc(AVISO)}</p>
<p style="margin:22px 0 8px;font-size:15px">Quer comparar os dois modelos com todas as suas notas? O simulador 2027 do Contask Reforma faz isso.</p>
<p style="margin:0 0 22px"><a href="{LINK_TESTE}" style="display:inline-block;background:#4338ca;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:bold">Testar 14 dias grátis</a></p>
<p style="margin:0;color:#5b5b76;font-size:14px">Dúvidas? Responda este e-mail ou chame no WhatsApp {WHATSAPP_SUPORTE}.</p>
</td></tr></table></td></tr></table></body></html>"""
    return assunto, texto, html


def _cenarios_h(r: dict) -> list[tuple[str, dict]]:
    h = r["hibrido"]
    out = [("Se o fornecedor mantiver o preço", h["mantem"])]
    if h.get("baixa"):
        out.append(("Se o fornecedor baixar o preço", h["baixa"]))
    return out


def whatsapp_simples(lead: Lead) -> str:
    r, e = lead.calculo["resultado"], lead.calculo["entrada"]
    nome = (lead.contato or lead.nome).split()[0]
    t = r["tradicional"]
    partes = [f"Oi, {nome}! Aqui é do Contask NF. Este é o cálculo que você fez na calculadora de preços para "
              f"*{e['produto']['descricao']}* (Simples Nacional, Anexo {r['anexo']}).",
              f"Preço de hoje: {moeda(r['preco_hoje'])}\nA partir de {_data(r['parametros']['inicio'])}, o Simples tem dois modelos:",
              f"*Tradicional (CBS e IBS dentro do DAS): nada muda*\nPreço: {moeda(t['nota'])}, o mesmo de hoje. Tudo numa guia só, "
              f"o DAS, com a mesma alíquota. O cliente que é empresa só aproveita cerca de {moeda(t['credito_cliente'])} de crédito."]
    for titulo, c in _cenarios_h(r):
        partes.append(f"*Híbrido, {titulo.lower()}*\nPreço do produto: {moeda(c['ps'])}\nCBS: {moeda(c['cbs'])}\n"
                      f"IBS: {moeda(c['ibs'])}\n*Total da nota: {moeda(c['nota'])}*\nCrédito para o seu cliente: {moeda(c['credito_cliente'])}")
    partes.append(f"No híbrido o DAS cai de cerca de {_pct_br(r['das'])} para {_pct_br(r['das_hibrido'])}, a CBS e o IBS vão "
                  "destacados na nota e pagos à parte, e a empresa aproveita o crédito das compras. " + OPCAO)
    email = " Mandei os detalhes também por e-mail." if lead.email_status == "enviado" else ""
    partes.append("É uma estimativa com os valores que você informou; decida com o seu contador." + email +
                  f"\n\nQuer comparar os dois modelos com todas as suas notas? O teste do Contask Reforma é grátis por 14 dias: {LINK_TESTE}")
    return "\n\n".join(partes)


# ---------------------------------------------------------------------------------------------------------------
# Envio
# ---------------------------------------------------------------------------------------------------------------

def enviar_resultado(lead_id: int) -> None:
    """E-mail e WhatsApp, cada um com o seu resultado gravado no lead. Um não impede o outro."""
    with nova_sessao() as db:
        lead = db.get(Lead, lead_id)
        if lead is None or not lead.calculo:
            return
        assunto, texto, html = texto_email(lead)
        if not correio.configurado():
            lead.email_status, lead.email_erro = "sem_envio", "O e-mail do sistema não está configurado."
        else:
            try:
                correio.enviar(lead.email, assunto, texto, html)
                lead.email_status, lead.email_erro, lead.email_enviado_em = "enviado", None, agora()
            except correio.ErroEmail as ex:
                lead.email_status, lead.email_erro = "erro", str(ex)[:300]
        lead.calculo = {**lead.calculo, "whatsapp": _whatsapp(db, lead)}
        db.commit()


def _whatsapp(db: Session, lead: Lead) -> str:
    from app.atendimento import contatos, envio
    from app.core import whatsapp

    tel = contatos.telefone(lead.telefone)
    if tel is None:
        return "erro"
    c = contatos.obter_ou_criar(db, tel, origem="calculadora")
    c.lead_id = c.lead_id or lead.id
    c.nome = c.nome or lead.contato
    c.empresa = c.empresa or (lead.nome if lead.nome != lead.contato else None)
    c.email = c.email or lead.email
    c.segmento = c.segmento or lead.segmento
    if not whatsapp.ligado():
        db.flush()
        return "sem_whatsapp"
    try:
        m = envio.mandar(db, c, texto_whatsapp(lead), autor="sistema", origem="calculadora")
    except Exception:  # noqa: BLE001 - o e-mail já saiu; o erro fica no lead
        log.exception("Calculadora: falha ao mandar o resultado pelo WhatsApp (lead %s)", lead.id)
        return "erro"
    return "erro" if m.erro else "enviado"
