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
REGIMES = {"presumido": "Lucro Presumido", "real": "Lucro Real"}
# Até 5 cálculos por IP por hora e 5 por e-mail ou WhatsApp por dia
limite_ip = auth.Limitador(maximo=5, janela=60 * 60)
limite_contato = auth.Limitador(maximo=5, janela=24 * 60 * 60)


class ProdutoCalc(BaseModel):
    descricao: str = Field(min_length=2, max_length=200)
    ncm: str | None = Field(default=None, pattern=r"^\d{8}$")
    cclasstrib: str | None = Field(default=None, pattern=r"^\d{6}$")
    tipo: Literal["mercadoria", "servico"] = "mercadoria"
    preco: Decimal = Field(gt=0, le=100_000_000)  # preço de venda de hoje, com ICMS ou ISS dentro
    aliquota: Decimal = Field(ge=0, le=60)  # ICMS ou ISS da venda, %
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
    if p.regime == "simples":
        raise HTTPException(422, "Para empresas do Simples Nacional o cálculo é diferente: a CBS e o IBS continuam "
                                 "dentro do DAS. Fale com o seu contador.")
    pr = p.produto
    avisos = []
    cclass = pr.cclasstrib
    if cclass and motor.classe(cclass) is None:
        raise HTTPException(422, "Classificação do produto não encontrada. Busque o produto de novo.")
    if not cclass:
        cclass = "000001"
        avisos.append("Sem a classificação do produto, usamos a tributação cheia (sem redução).")
    v = motor.Venda(preco=pr.preco, aliquota=pr.aliquota / CEM, tipo=pr.tipo, sem_pis_cofins=pr.sem_pis_cofins,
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
                calculo={"entrada": motor.serializar(p.model_dump(include={"perfil", "regime", "aproveita_icms", "produto"})),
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
    obs = "".join(f'<p style="margin:0 0 6px;color:#5b5b76;font-size:13px">{_esc(a)}</p>' for a in r.get("avisos", []))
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
    nome = (lead.contato or lead.nome).split()[0]
    partes = [f"Oi, {nome}! Aqui é do Contask NF. Este é o cálculo que você fez na calculadora de preços para "
              f"*{e['produto']['descricao']}* ({REGIMES[r['regime']]}).",
              f"Preço de hoje: {moeda(r['preco_hoje'])}\nA partir de {_data(r['parametros']['inicio'])}, para manter o lucro em reais:"]
    for titulo, c in _cenarios(r):
        partes.append(f"*{titulo}*\nPreço do produto: {moeda(c['ps'])}\nCBS: {moeda(c['cbs'])}\nIBS: {moeda(c['ibs'])}\n"
                      f"*Total da nota: {moeda(c['nota'])}*")
    email = " Mandei os detalhes também por e-mail." if lead.email_status == "enviado" else ""
    partes.append("É uma estimativa com os valores que você informou; confira com o seu contador antes de mudar a "
                  f"tabela.{email}\n\nQuer calcular todos os produtos com as suas notas? "
                  f"O teste do Contask Reforma é grátis por 14 dias: {LINK_TESTE}")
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
