"""Gera as páginas "Como emitir NFS-e em [cidade]" do site (site/nfse/<cidade>/) e atualiza o sitemap.

Só usa informação oficial e conferida:
- convenios.json: resultado da API Parâmetros Municipais do ADN (conferir_convenios.py, rodado em produção),
  que diz se o município usa o Emissor Nacional e se manda as notas ao Ambiente de Dados Nacional;
- os casos que o Contask conhece por experiência própria (DF com o ISSNet, São Paulo com a Prefeitura).
Nada de regra local de ISS, alíquota ou prazo: isso muda por município e não está aqui.

Uso: python ferramentas/seo/gerar_paginas.py   (depois confira site/nfse/ no navegador)
"""
from __future__ import annotations

import html
import json
import re
import sys
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent
SITE = AQUI.parent.parent / "site"
sys.path.insert(0, str(AQUI))
from capitais import CAPITAIS  # noqa: E402

DOMINIO = "https://contasknf.com.br"
WHATS = "5561996543664"
E = html.escape

SPRITE = """<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <symbol id="i-seta" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></symbol>
  <symbol id="i-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></symbol>
  <symbol id="i-zap" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/></symbol>
  <symbol id="i-search" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></symbol>
  <symbol id="i-repeat" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/></symbol>
  <symbol id="i-file" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 13h6M9 17h6"/></symbol>
  <symbol id="i-refresh" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 0 1-15.5 6.2L3 16"/><path d="M3 12a9 9 0 0 1 15.5-6.2L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/></symbol>
  <symbol id="i-whats" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.2-.4.7-1.4.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.5-.3z"/></symbol>
</svg>"""


def teste(slug: str) -> str:
    """Link do teste grátis com a origem marcada (o formulário guarda utm_* no lead)."""
    return f"/30-dias-gratis/?perfil=empresa&amp;utm_source=pagina-cidade&amp;utm_medium=organico&amp;utm_campaign=nfse-{slug}#teste"


def whats(texto: str) -> str:
    from urllib.parse import quote
    return f"https://wa.me/{WHATS}?text={quote(texto)}"


def br(d: str) -> str:
    return "/".join(reversed(d.split("-")))


def situacao(nome: str, uf: str, slug: str, conv: dict) -> dict:
    """O que a página diz sobre a cidade: emissão, captura e o aviso de cada caso."""
    nacional = conv.get("emissor_nacional") is True
    if uf == "DF":
        return {
            "resumo": "No Distrito Federal, as empresas do Simples Nacional e os MEI emitem a NFS-e pelo Emissor Nacional. "
                      "As demais empresas continuam emitindo pelo ISSNet do DF.",
            "emite": "Empresas do Simples Nacional e MEI emitem pelo Contask NF, que envia a nota direto ao Sistema Nacional.",
            "busca": "O Contask NF busca as notas no Ambiente de Dados Nacional e também no ISSNet do DF (em fase de teste), "
                     "porque muitas notas do ISSNet não chegam ao Nacional.",
            "pode_emitir": True,
        }
    if uf == "SP" and slug == "sao-paulo-sp":
        return {
            "resumo": "Em São Paulo, as empresas do Simples Nacional emitem pelo Emissor Nacional. As demais emitem pela "
                      "Prefeitura de São Paulo.",
            "emite": "O Contask NF emite nos dois casos: pelo Sistema Nacional, para o Simples, e pelo web service da "
                     "Prefeitura, com o certificado A1 da própria empresa, para quem está fora do Simples.",
            "busca": "As notas de São Paulo chegam completas ao Ambiente de Dados Nacional, e o Contask NF busca todas sozinho.",
            "pode_emitir": True,
        }
    if nacional:
        return {
            "resumo": f"{nome} usa o Emissor Nacional da NFS-e: a nota de serviço é emitida pelo Sistema Nacional, no "
                      "Padrão Nacional.",
            "emite": "O Contask NF envia a nota direto ao Sistema Nacional, sem abrir o portal, com o certificado digital "
                     "A1 da sua empresa.",
            "busca": "As notas emitidas e recebidas pela empresa chegam ao Ambiente de Dados Nacional, e o Contask NF busca "
                     "todas sozinho.",
            "pode_emitir": True,
        }
    return {
        "resumo": f"{nome} ainda não usa o Emissor Nacional: a NFS-e é emitida no sistema da prefeitura. As notas, porém, "
                  "são enviadas ao Ambiente de Dados Nacional.",
        "emite": f"A emissão pelo Contask NF ainda não está disponível para empresas de {nome}, porque a prefeitura não "
                 "recebe notas pelo Sistema Nacional. Avisamos quando isso mudar.",
        "busca": "Como as notas chegam ao Ambiente de Dados Nacional, o Contask NF já busca todas sozinho: as que a empresa "
                 "emitiu e as que ela recebeu, com PDF, XML e relatórios.",
        "pode_emitir": False,
    }


def pagina(cmun: str, nome: str, uf: str, slug: str, conv: dict, conferido: str) -> str:
    s = situacao(nome, uf, slug, conv)
    titulo = f"Como emitir NFS-e em {nome} ({uf})"
    desc = (f"{s['resumo']} Veja como emitir e guardar as notas de serviço da sua empresa em {nome} com o Contask NF. "
            "30 dias grátis.")
    url = f"{DOMINIO}/nfse/{slug}/"
    perguntas = [
        (f"{nome} usa o Emissor Nacional da NFS-e?", s["resumo"]),
        ("Dá para emitir pelo Contask NF?", s["emite"]),
        ("E as notas que a empresa recebe?", s["busca"]),
        ("Preciso de certificado digital?", "Sim. O certificado A1 (arquivo .pfx) do CNPJ da empresa, o e-CNPJ, assina as "
         "notas e libera a busca. Se quem cuida das notas é o seu contador, ele também pode usar uma procuração."),
        ("E a alíquota do ISS?", f"A alíquota e as regras do ISS são definidas pela prefeitura de {nome} e mudam por "
         "serviço. O Contask NF confere o código do serviço na tabela oficial antes de enviar e avisa quando algo não bate, "
         "mas a regra de cada serviço é da prefeitura."),
    ]
    faq_html = "\n".join(f"        <details>\n          <summary>{E(q)}</summary>\n          <p>{E(r)}</p>\n        </details>"
                         for q, r in perguntas)
    ld = {
        "@context": "https://schema.org", "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": r}}
                       for q, r in perguntas],
    }
    selo = "Usa o Emissor Nacional" if conv.get("emissor_nacional") else "Emissor próprio da prefeitura"
    passos = [
        ("Crie a conta grátis", "Informe o CNPJ: razão social, município e regime vêm sozinhos. Depois, envie o "
         "certificado e-CNPJ A1."),
        ("Cadastre o serviço" if s["pode_emitir"] else "Deixe a busca trabalhar",
         "Escolha o código oficial do serviço na lista. Fica salvo para as próximas notas." if s["pode_emitir"] else
         "O sistema busca todas as notas da empresa no Ambiente de Dados Nacional, emitidas e recebidas."),
        ("Emita e guarde" if s["pode_emitir"] else "Exporte para o contador",
         "Escolha o cliente pelo CNPJ, informe o valor e envie. PDF e XML ficam prontos na hora." if s["pode_emitir"] else
         "Baixe os XMLs e os relatórios de qualquer período num ZIP, prontos para o fechamento."),
    ]
    passos_html = "\n".join(f'        <div class="passo">\n          <div class="num">{i}</div>\n          <h3>{E(t)}</h3>\n'
                            f'          <p>{E(p)}</p>\n        </div>' for i, (t, p) in enumerate(passos, 1))
    acao = "Emitir notas em " + nome if s["pode_emitir"] else "Buscar as notas de " + nome
    return f"""<!doctype html>
<html lang="pt-BR" data-conta="empresa">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(titulo)} | Contask NF</title>
<meta name="description" content="{E(desc)}">
<meta property="og:title" content="{E(titulo)} | Contask NF">
<meta property="og:description" content="{E(desc)}">
<meta property="og:type" content="article">
<meta property="og:locale" content="pt_BR">
<link rel="canonical" href="{url}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="Contask NF">
<meta property="og:image" content="{DOMINIO}/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<script type="application/ld+json">
{json.dumps(ld, ensure_ascii=False)}
</script>
<meta name="color-scheme" content="light">
<link rel="icon" href="/icone.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/brand/contasknf-icone-app-180.png">
<meta name="theme-color" content="#0C3340">
<link rel="preload" href="/fontes/DMSans-variavel-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/estilo.css?v=8">
</head>
<body>
<!-- Página gerada por ferramentas/seo/gerar_paginas.py: não edite à mão. -->
<a class="pular" href="#conteudo">Pular para o conteúdo</a>

{SPRITE}

<header class="topo">
  <div class="container">
    <a class="marca" href="/emissor/" aria-label="Contask NF para empresas, início"><img src="/brand/contasknf-logo-horizontal.svg" alt="Contask NF" width="160" height="34"></a>
    <nav class="links" aria-label="Seções">
      <a href="#como-funciona">Como funciona</a>
      <a href="#duvidas">Dúvidas</a>
      <a href="/nfse/">Outras capitais</a>
      <a href="/emissor/">Emissor</a>
    </nav>
    <div class="acoes-topo">
      <a class="botao secundario" href="https://app.contasknf.com.br/entrar?perfil=empresa">Entrar</a>
      <a class="botao oferta" href="{teste(slug)}">30 dias grátis</a>
    </div>
  </div>
</header>

<main id="conteudo">
  <section class="hero">
    <div class="container">
      <div>
        <span class="selo"><svg width="14" height="14" aria-hidden="true"><use href="#i-zap"/></svg> {E(nome)} ({uf}) · {E(selo)}</span>
        <h1>{E(titulo).replace("NFS-e", '<span class="nb">NFS-e</span>')}</h1>
        <p class="lead">{E(s["resumo"])} {E(s["emite"])}</p>
        <div class="acoes">
          <a class="botao primario grande" href="{teste(slug)}">{E(acao)} <svg aria-hidden="true"><use href="#i-seta"/></svg></a>
          <a class="botao secundario grande" href="#como-funciona">Ver como funciona</a>
        </div>
        <ul class="garantias">
          <li><svg aria-hidden="true"><use href="#i-check"/></svg> 30 dias grátis</li>
          <li><svg aria-hidden="true"><use href="#i-check"/></svg> Sem cartão de crédito</li>
          <li><svg aria-hidden="true"><use href="#i-check"/></svg> Sem fidelidade</li>
        </ul>
        <p class="fonte-cidade"><small>Situação de {E(nome)} conferida em {br(conferido)} na consulta oficial de parâmetros municipais do Ambiente de Dados Nacional da NFS-e (código IBGE {cmun}).</small></p>
      </div>
    </div>
  </section>

  <section class="bloco" id="como-funciona" aria-labelledby="t-como">
    <div class="container">
      <div class="titulo-secao">
        <span class="sobre">Como funciona</span>
        <h2 id="t-como">{"Três passos e a primeira nota sai" if s["pode_emitir"] else "Três passos e as notas aparecem"}</h2>
        <p>{E(s["busca"])}</p>
      </div>
      <div class="passos">
{passos_html}
      </div>
    </div>
  </section>

  <section class="bloco alt" id="duvidas" aria-labelledby="t-faq">
    <div class="container">
      <div class="titulo-secao">
        <span class="sobre">Dúvidas</span>
        <h2 id="t-faq">NFS-e em {E(nome)}: perguntas frequentes</h2>
      </div>
      <div class="faq">
{faq_html}
      </div>
    </div>
  </section>

  <section class="final bloco" id="contato" aria-labelledby="t-final">
    <div class="container">
      <h2 id="t-final">{"Emita a próxima nota da sua empresa em " + E(nome) if s["pode_emitir"] else "Tenha todas as notas da sua empresa em " + E(nome) + " num lugar só"}</h2>
      <p>São 30 dias grátis, com tudo liberado e sem cartão de crédito. Na dúvida, conferimos o seu caso antes do teste.</p>
      <div class="acoes">
        <a class="botao primario" href="{teste(slug)}">Criar conta grátis <svg aria-hidden="true"><use href="#i-seta"/></svg></a>
        <a class="botao secundario" href="{E(whats(f"Olá! Tenho uma empresa em {nome} ({uf}) e quero saber como o Contask NF funciona para as minhas notas."))}" target="_blank" rel="noopener"><svg aria-hidden="true"><use href="#i-whats"/></svg> Falar no WhatsApp</a>
      </div>
    </div>
  </section>
</main>

<footer>
  <div class="container">
    <div><img class="logo-rodape" src="/brand/contasknf-logo-horizontal-dark.svg" alt="Contask NF" width="160" height="34">© 2026 Contask NF<br><small class="empresa-rodape">Contask NF é uma marca da VERTICE FOUR LTDA · CNPJ 57.606.932/0001-08 · Brasília/DF</small></div>
    <nav aria-label="Rodapé">
      <a href="/30-dias-gratis/">30 dias grátis</a>
      <a href="/emissor/">Emissor para empresas</a>
      <a href="/">Para contadores</a>
      <a href="/nfse/">NFS-e nas capitais</a>
      <a href="https://app.contasknf.com.br/termos">Termos de Uso</a>
      <a href="https://app.contasknf.com.br/entrar?perfil=empresa">Entrar no sistema</a>
    </nav>
  </div>
</footer>
<script src="/medicao.js?v=5" defer></script>
</body>
</html>
"""


def indice(convs: dict, conferido: str) -> str:
    itens = []
    for _, nome, uf, slug in sorted(CAPITAIS, key=lambda c: c[1]):
        nac = convs.get(slug, {}).get("emissor_nacional")
        itens.append(f'        <a class="recurso cidade" href="/nfse/{slug}/"><h3>{E(nome)} ({uf})</h3>'
                     f'<p>{"Emissor Nacional" if nac else "Emissor da prefeitura"}</p></a>')
    url = f"{DOMINIO}/nfse/"
    desc = "Veja como emitir e buscar a NFS-e da sua empresa em cada capital: quem usa o Emissor Nacional e quem continua com o emissor da prefeitura."
    return f"""<!doctype html>
<html lang="pt-BR" data-conta="empresa">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NFS-e nas capitais: como emitir em cada cidade | Contask NF</title>
<meta name="description" content="{E(desc)}">
<meta property="og:title" content="NFS-e nas capitais | Contask NF">
<meta property="og:description" content="{E(desc)}">
<meta property="og:type" content="website">
<meta property="og:locale" content="pt_BR">
<link rel="canonical" href="{url}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="Contask NF">
<meta property="og:image" content="{DOMINIO}/og.png">
<meta name="color-scheme" content="light">
<link rel="icon" href="/icone.svg" type="image/svg+xml">
<meta name="theme-color" content="#0C3340">
<link rel="preload" href="/fontes/DMSans-variavel-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/estilo.css?v=8">
</head>
<body>
<!-- Página gerada por ferramentas/seo/gerar_paginas.py: não edite à mão. -->
<a class="pular" href="#conteudo">Pular para o conteúdo</a>
{SPRITE}
<header class="topo">
  <div class="container">
    <a class="marca" href="/emissor/" aria-label="Contask NF para empresas, início"><img src="/brand/contasknf-logo-horizontal.svg" alt="Contask NF" width="160" height="34"></a>
    <nav class="links" aria-label="Seções"><a href="/emissor/">Emissor</a><a href="/">Para contadores</a></nav>
    <div class="acoes-topo">
      <a class="botao secundario" href="https://app.contasknf.com.br/entrar?perfil=empresa">Entrar</a>
      <a class="botao oferta" href="{teste("capitais")}">30 dias grátis</a>
    </div>
  </div>
</header>
<main id="conteudo">
  <section class="bloco" aria-labelledby="t-cap">
    <div class="container">
      <div class="titulo-secao">
        <span class="sobre">NFS-e nas capitais</span>
        <h1 id="t-cap">Como emitir a <span class="nb">NFS-e</span> em cada capital</h1>
        <p>Todas as capitais mandam as notas ao Ambiente de Dados Nacional, onde o Contask NF busca as notas da sua empresa. Para emitir, depende de a prefeitura usar o Emissor Nacional. Conferido em {br(conferido)} na consulta oficial de parâmetros municipais.</p>
      </div>
      <div class="recursos">
{chr(10).join(itens)}
      </div>
    </div>
  </section>
</main>
<footer>
  <div class="container">
    <div><img class="logo-rodape" src="/brand/contasknf-logo-horizontal-dark.svg" alt="Contask NF" width="160" height="34">© 2026 Contask NF</div>
    <nav aria-label="Rodapé"><a href="/30-dias-gratis/">30 dias grátis</a><a href="/emissor/">Emissor para empresas</a><a href="/">Para contadores</a><a href="https://app.contasknf.com.br/termos">Termos de Uso</a></nav>
  </div>
</footer>
<script src="/medicao.js?v=5" defer></script>
</body>
</html>
"""


def sitemap(conferido: str) -> None:
    p = SITE / "sitemap.xml"
    s = re.sub(r"\s*<url>\s*<loc>https://contasknf\.com\.br/nfse/[^<]*</loc>.*?</url>", "", p.read_text(encoding="utf-8"),
               flags=re.S)
    urls = [f"{DOMINIO}/nfse/"] + [f"{DOMINIO}/nfse/{c[3]}/" for c in CAPITAIS]
    novos = "".join(f"\n  <url>\n    <loc>{u}</loc>\n    <lastmod>{conferido}</lastmod>\n  </url>" for u in urls)
    p.write_text(s.replace("\n</urlset>", novos + "\n</urlset>"), encoding="utf-8")


def main() -> None:
    dados = json.loads((AQUI / "convenios.json").read_text(encoding="utf-8"))
    conferido, convs = dados["conferido_em"], dados["capitais"]
    for cmun, nome, uf, slug in CAPITAIS:
        conv = convs.get(slug) or {}
        if "erro" in conv or "emissor_nacional" not in conv:
            raise SystemExit(f"{nome}: sem resultado da consulta oficial; rode conferir_convenios.py de novo.")
        destino = SITE / "nfse" / slug / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(pagina(cmun, nome, uf, slug, conv, conferido), encoding="utf-8")
    (SITE / "nfse" / "index.html").write_text(indice(convs, conferido), encoding="utf-8")
    sitemap(conferido)
    print(f"{len(CAPITAIS)} páginas em site/nfse/ e sitemap atualizado ({date.today():%d/%m/%Y}).")


if __name__ == "__main__":
    main()
