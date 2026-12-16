/* Medição do site Contask NF.
 *
 * 1. Visitas próprias (sempre): página, canal (utm_source ou site de origem) e tipo de aparelho vão para
 *    /api/publico/visita. Sem cookie, sem IP guardado, sem dado pessoal: não precisa de consentimento.
 *    A origem (utm_*) fica só na aba aberta (sessionStorage), para o formulário saber de qual link a pessoa veio.
 * 2. Google Analytics 4 (só com consentimento, LGPD): o aviso aparece na primeira visita e o GA só carrega
 *    depois de "Aceitar". Preencha GA_ID com o ID da métrica (G-XXXXXXXXXX) para ligar.
 * 3. Eventos: window.contaskEvento(nome, dados) manda para o GA quando ele está ativo. Os formulários
 *    chamam "generate_lead". Aba dos planos, botão de cada plano, teste grátis e WhatsApp são contados aqui,
 *    no GA (com consentimento) e em /api/publico/evento (sempre, com as regras do item 1).
 */
(() => {
  const GA_ID = "G-3CKFNT2T9D"; // propriedade GA4, fluxo Web contasknf.com.br
  const GTM_ID = "GTM-M5K8PHFP"; // contêiner do Google Tag Manager (também só com consentimento)
  const CHAVE = "contask_cookies"; // "aceito" | "recusado"

  // --- 0. origem da visita (utm) guardada só nesta aba, para não se perder entre as páginas ---
  // Quem chega por um link rastreado (/l/codigo) e depois vai para o formulário continua contando para o link.
  const UTM = "contask_utm";
  try {
    const q = new URLSearchParams(location.search);
    const utm = new URLSearchParams();
    for (const k of ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"]) if (q.get(k)) utm.set(k, q.get(k));
    if ([...utm.keys()].length) sessionStorage.setItem(UTM, utm.toString());
  } catch (_) { /* navegação privada */ }
  /** Página atual com a origem da visita: a da URL ou, se não houver, a guardada ao chegar no site. */
  window.contaskOrigem = () => {
    if (/[?&]utm_/.test(location.search)) return location.pathname + location.search;
    let guardada = null;
    try { guardada = sessionStorage.getItem(UTM); } catch (_) { /* sem acesso */ }
    if (!guardada) return location.pathname + location.search;
    return location.pathname + (location.search ? location.search + "&" : "?") + guardada;
  };

  // --- 1. visitas próprias ---
  try {
    fetch("/api/publico/visita", {
      method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pagina: window.contaskOrigem().slice(0, 300),
        referencia: document.referrer ? document.referrer.slice(0, 500) : null, largura: window.innerWidth }),
    }).catch(() => {});
  } catch (_) { /* sem rede: a página segue normal */ }

  // --- 2. Google Analytics com consentimento ---
  const ler = () => { try { return localStorage.getItem(CHAVE); } catch (_) { return null; } };
  const gravar = (v) => { try { localStorage.setItem(CHAVE, v); } catch (_) { /* navegação privada */ } };
  let gaAtivo = false;

  function carregarGA() {
    if (!(GA_ID || GTM_ID) || gaAtivo) return;
    gaAtivo = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag("consent", "default", { analytics_storage: "granted", ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied" });
    window.gtag("js", new Date());
    if (GA_ID) {
      window.gtag("config", GA_ID, { anonymize_ip: true });
      script("https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(GA_ID));
    }
    if (GTM_ID) {
      window.dataLayer.push({ "gtm.start": Date.now(), event: "gtm.js" });
      script("https://www.googletagmanager.com/gtm.js?id=" + encodeURIComponent(GTM_ID));
    }
  }

  function script(src) {
    const s = document.createElement("script");
    s.async = true;
    s.src = src;
    document.head.appendChild(s);
  }

  window.contaskEvento = (nome, dados) => { if (gaAtivo && window.gtag) window.gtag("event", nome, dados || {}); };

  // Cliques importantes: contagem própria (sempre, sem cookie e sem dado pessoal) e GA (com consentimento)
  function clique(nome, detalhe, dados) {
    window.contaskEvento(nome, { local: location.pathname, ...dados });
    try {
      fetch("/api/publico/evento", {
        method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nome, detalhe: (detalhe || "").slice(0, 200), pagina: location.pathname.slice(0, 300) }),
      }).catch(() => {});
    } catch (_) { /* sem rede: o link segue normal */ }
  }

  window.contaskClique = (nome, detalhe) => clique(nome, detalhe, { funcao: detalhe });

  function aviso() {
    const caixa = document.createElement("div");
    caixa.className = "contask-cookies";
    caixa.setAttribute("role", "region");
    caixa.setAttribute("aria-label", "Aviso de cookies");
    caixa.innerHTML = '<p>Usamos cookies do Google Analytics para entender como o site é usado e melhorar as páginas. '
      + 'Nada é usado para anúncios.</p><div><button type="button" data-v="recusado">Recusar</button>'
      + '<button type="button" data-v="aceito" class="sim">Aceitar</button></div>';
    const css = document.createElement("style");
    css.textContent = ".contask-cookies{position:fixed;z-index:90;left:16px;right:16px;bottom:16px;max-width:560px;margin:0 auto;"
      + "display:flex;flex-wrap:wrap;gap:12px 16px;align-items:center;justify-content:space-between;padding:14px 16px;"
      + "background:var(--brand-900,#1e1b4b);color:#f4f4fb;border:1px solid rgb(255 255 255/.22);border-radius:16px;box-shadow:0 18px 50px -20px rgb(0 0 0/.6);"
      + "font:14px/1.5 'DM Sans',system-ui,-apple-system,'Segoe UI',sans-serif}"
      + ".contask-cookies p{margin:0;flex:1 1 260px}.contask-cookies div{display:flex;gap:8px;margin-left:auto}"
      + ".contask-cookies button{font:600 13px/1 inherit;font-family:inherit;padding:13px 16px;border-radius:10px;cursor:pointer;"
      + "border:1px solid rgb(255 255 255/.45);background:transparent;color:inherit}.contask-cookies button.sim{background:#fff;color:#1e1b4b;border-color:#fff}"
      + ".contask-cookies button:focus-visible{outline:2px solid #fff;outline-offset:2px}";
    document.head.appendChild(css);
    caixa.addEventListener("click", (e) => {
      const v = e.target.closest("button") && e.target.closest("button").dataset.v;
      if (!v) return;
      gravar(v);
      caixa.remove();
      document.documentElement.style.scrollPaddingBottom = "";
      if (v === "aceito") carregarGA();
    });
    document.body.appendChild(caixa);
    // Quem navega pelo teclado não perde o foco atrás do aviso
    document.documentElement.style.scrollPaddingBottom = (caixa.offsetHeight + 32) + "px";
  }

  if (GA_ID || GTM_ID) {
    const escolha = ler();
    if (escolha === "aceito") carregarGA();
    else if (escolha !== "recusado") aviso();
  }

  // --- 3. cliques que importam ---
  document.addEventListener("click", (e) => {
    if (!e.target.closest) return;
    const aba = e.target.closest(".planos-abas [role=tab]");
    if (aba) { clique("ver_planos", aba.textContent.trim(), { grupo: aba.dataset.grupo }); return; }
    const a = e.target.closest("a");
    if (!a) return;
    const href = a.getAttribute("href") || "";
    const texto = (a.textContent || "").replace(/\s+/g, " ").trim().slice(0, 60);
    const plano = a.closest(".plano");
    if (href.includes("wa.me/")) clique("contato_whatsapp", texto, {});
    else if (plano) {
      const nome = (plano.getAttribute("aria-label") || "").replace(/^Plano /, "");
      clique("clique_plano", nome, { plano: nome });
    } else if (/#(teste|oferta)$/.test(href) || href.includes("30-dias-gratis")) clique("clique_cta", texto, { texto });
  });
})();
