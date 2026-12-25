/* Segunda etapa do formulário do teste grátis (opcional, na tela de sucesso).
 *
 * window.contaskQualificar(caixa, chave, perfil): monta as perguntas do perfil ("contador", "empresa" ou "reforma")
 * dentro de `caixa` e manda as respostas para /api/publico/teste/qualificacao com a chave que veio do cadastro.
 * As opções são as mesmas de backend/app/api/leads.QUALIFICACAO. "Como conheceu" só aparece quando a pessoa não
 * chegou por um link com utm (a origem já diz).
 */
(() => {
  const PERGUNTAS = {
    contador: [
      ["empresas", "Quantas empresas o escritório atende?", [["ate_20", "Até 20"], ["21_50", "21 a 50"], ["51_150", "51 a 150"], ["acima_150", "Mais de 150"]]],
      ["certificado", "Tem o certificado A1 do escritório e a procuração dos clientes no Portal Nacional?", [["os_dois", "Os dois"], ["so_certificado", "Só o certificado"], ["ainda_nao", "Ainda não"], ["nao_sei", "Não sei"]]],
      ["dor", "O que mais quer resolver?", [["baixar_nfse", "Baixar NFS-e"], ["emitir", "Emitir notas"], ["entradas", "NF-e de entrada"], ["fechamento", "Fechamento do mês"], ["reforma", "Reforma tributária"]]],
      ["sistema", "Qual sistema contábil usa?", [["dominio", "Domínio"], ["alterdata", "Alterdata"], ["questor", "Questor"], ["fortes", "Fortes"], ["outro", "Outro"]]],
    ],
    empresa: [
      ["regime", "Qual o regime da empresa?", [["mei", "MEI"], ["simples", "Simples Nacional"], ["presumido_real", "Presumido ou Real"], ["nao_sei", "Não sei"]]],
      ["notas", "Quantas notas emite por mês?", [["ate_10", "Até 10"], ["11_50", "11 a 50"], ["51_200", "51 a 200"], ["acima_200", "Mais de 200"]]],
      ["certificado", "Tem o certificado digital A1 da empresa?", [["sim", "Sim"], ["nao", "Não"], ["contador", "O meu contador cuida"]]],
    ],
    reforma: [
      ["papel", "Você é", [["dono", "Dono ou sócio"], ["financeiro", "Financeiro"], ["compras", "Compras"], ["contador", "Contador"]]],
      ["fornecedores", "Quantos fornecedores ativos?", [["ate_20", "Até 20"], ["21_100", "21 a 100"], ["acima_100", "Mais de 100"]]],
      ["faturamento", "Faturamento por ano", [["ate_4_8mi", "Até R$ 4,8 milhões"], ["ate_78mi", "Até R$ 78 milhões"], ["acima", "Acima disso"]]],
    ],
  };
  const COMO = ["como_conheceu", "Como conheceu o Contask NF?", [["google", "Google"], ["instagram", "Instagram"], ["facebook", "Facebook"], ["linkedin", "LinkedIn"], ["indicacao", "Indicação"], ["whatsapp", "WhatsApp"], ["outro", "Outro"]]];

  function grupo([id, titulo, opcoes], n) {
    const fs = document.createElement("fieldset");
    fs.className = "campo";
    const lg = document.createElement("legend");
    lg.textContent = titulo;
    fs.appendChild(lg);
    const op = document.createElement("div");
    op.className = "opcoes";
    for (const [v, r] of opcoes) {
      const l = document.createElement("label");
      const i = document.createElement("input");
      i.type = "radio"; i.name = "q-" + id; i.value = v; i.id = `q-${id}-${v}-${n}`;
      l.append(i, " " + r);
      op.appendChild(l);
    }
    fs.appendChild(op);
    return fs;
  }

  window.contaskQualificar = (caixa, chave, perfil) => {
    const lista = PERGUNTAS[perfil];
    if (!caixa || !chave || !lista) return;
    if (!document.getElementById("css-qualificacao")) {
      const css = document.createElement("style");
      css.id = "css-qualificacao";
      css.textContent = ".qualificacao{margin-top:24px;padding-top:20px;border-top:1px solid var(--borda);text-align:left}"
        + ".qualificacao h3{font-size:18px;line-height:26px;margin:0 0 4px}.qualificacao .sub{margin:0 0 16px}"
        + ".qualificacao .opcoes{flex-wrap:wrap}.qualificacao .campo{margin-bottom:16px}"
        + ".acoes-qualificacao{display:flex;flex-wrap:wrap;gap:8px}.acoes-qualificacao .botao{min-height:44px}"
        + ".qualificacao-ok{margin-top:20px!important;padding:12px 14px;border-radius:12px;background:var(--ok-suave);color:var(--texto)!important}";
      document.head.appendChild(css);
    }
    const veioDeLink = /[?&]utm_source=/.test(window.contaskOrigem ? window.contaskOrigem() : location.search);
    const form = document.createElement("form");
    form.className = "qualificacao";
    form.noValidate = true;
    const t = document.createElement("h3");
    t.textContent = "Ajude a gente a preparar o seu teste";
    const sub = document.createElement("p");
    sub.className = "sub";
    sub.textContent = "Opcional, leva uns 20 segundos. Com isso a nossa equipe já chega sabendo como te ajudar.";
    form.append(t, sub);
    lista.forEach((p, n) => form.appendChild(grupo(p, n)));
    if (perfil === "empresa") {
      const c = document.createElement("div");
      c.className = "campo";
      c.innerHTML = '<label for="q-cidade">Em qual cidade a empresa emite as notas?</label>'
        + '<input type="text" id="q-cidade" name="cidade" maxlength="80" autocomplete="address-level2" placeholder="Ex.: Goiânia">';
      form.appendChild(c);
    }
    if (!veioDeLink) form.appendChild(grupo(COMO, 99));
    const msg = document.createElement("p");
    msg.className = "msg-erro";
    msg.setAttribute("role", "alert");
    const acoes = document.createElement("div");
    acoes.className = "acoes-qualificacao";
    acoes.innerHTML = '<button class="botao primario" type="submit">Enviar respostas</button>'
      + '<button class="botao secundario" type="button" data-pular>Agora não</button>';
    form.append(msg, acoes);
    caixa.appendChild(form);

    const fechar = (texto) => {
      const ok = document.createElement("p");
      ok.className = "qualificacao-ok";
      ok.setAttribute("role", "status");
      ok.textContent = texto;
      form.replaceWith(ok);
    };
    form.querySelector("[data-pular]").addEventListener("click", () => form.remove());
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const dados = new FormData(form);
      const respostas = {};
      for (const [k, v] of dados.entries()) if (k.startsWith("q-")) respostas[k.slice(2)] = String(v);
      const cidade = (dados.get("cidade") || "").toString().trim() || null;
      if (!Object.keys(respostas).length && !cidade) { form.remove(); return; }
      const botao = form.querySelector("button[type=submit]");
      botao.disabled = true;
      try {
        const r = await fetch("/api/publico/teste/qualificacao", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ chave, respostas, cidade }),
        });
        if (!r.ok) throw new Error();
        fechar("Obrigado! Já deixamos tudo anotado para te ajudar no teste.");
      } catch (_) {
        msg.textContent = "Não foi possível enviar agora. Sem problema: o seu teste já está pronto.";
        msg.classList.add("visivel");
        botao.disabled = false;
      }
    });
  };
})();
