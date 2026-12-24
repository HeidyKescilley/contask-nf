/* Demonstrações da página inicial: gravações do próprio sistema (como regravar: ferramentas/demos/LEIA-ME.md).
 * Cada vídeo só é baixado quando aparece na tela, toca sem som e para ao sair dela. Com "reduzir movimento" no
 * aparelho, nada toca sozinho: o botão de cada vídeo começa a gravação. Sem JavaScript, ficam os controles do navegador. */
(() => {
  const VERSAO = "5"; // suba ao regravar, para o navegador buscar os vídeos novos
  const parado = matchMedia("(prefers-reduced-motion: reduce)").matches || (navigator.connection && navigator.connection.saveData);
  const celular = matchMedia("(max-width: 640px)"), lado = matchMedia("(min-width: 1024px)");
  const demos = [...document.querySelectorAll(".demo")].map((fig) => ({ fig, v: fig.querySelector("video"), id: fig.dataset.demo, visivel: false, quer: !parado,
    rotulo: fig.querySelector("video").getAttribute("aria-label").replace("Gravação do sistema: ", "") }));

  const arquivo = (d) => "/demos/" + d.id + (celular.matches ? "-cel" : "");
  const preparar = (d) => {
    const alvo = arquivo(d);
    if (d.alvo === alvo) return;
    d.alvo = alvo; d.carregado = false;
    d.v.poster = alvo + ".webp?v=" + VERSAO;
    d.v.width = celular.matches ? 624 : 1380; d.v.height = celular.matches ? 1024 : 900;
  };
  const botao = (d) => {
    const toca = !d.v.paused;
    d.b.innerHTML = '<svg aria-hidden="true"><use href="#i-' + (toca ? "pausa" : "play") + '"/></svg>' + (toca ? "" : "Assistir");
    d.b.setAttribute("aria-label", (toca ? "Pausar: " : "Assistir: ") + d.rotulo);
  };
  const atualizar = (d) => {
    if (d.visivel && d.quer) {
      preparar(d);
      if (!d.carregado) { d.v.src = d.alvo + ".mp4?v=" + VERSAO; d.carregado = true; }
      d.v.play().catch(() => { /* o navegador não deixou tocar sozinho: o botão continua valendo */ });
    } else if (!d.v.paused) d.v.pause();
  };

  demos.forEach((d) => {
    d.v.removeAttribute("controls");
    d.v.replaceChildren();
    d.b = document.createElement("button");
    d.b.type = "button"; d.b.className = "demo-botao";
    d.fig.append(d.b);
    ["play", "pause"].forEach((e) => d.v.addEventListener(e, () => botao(d)));
    d.b.addEventListener("click", () => { d.quer = d.v.paused; d.visivel = true; atualizar(d); });
    botao(d);
  });

  // Capa um pouco antes de aparecer; vídeo só com boa parte dele na tela
  const perto = new IntersectionObserver((es) => es.forEach((e) => e.isIntersecting && preparar(demos.find((d) => d.fig === e.target))), { rootMargin: "500px 0px" });
  const naTela = new IntersectionObserver((es) => es.forEach((e) => { const d = demos.find((x) => x.fig === e.target); d.visivel = e.isIntersecting; atualizar(d); }), { threshold: 0.35 });
  demos.forEach((d) => { perto.observe(d.fig); naTela.observe(d.fig); });
  celular.addEventListener("change", () => demos.forEach((d) => { if (d.alvo) { preparar(d); atualizar(d); } }));

  // Palcos: no computador, uma função por vez ao lado da lista; no celular, todas abertas uma abaixo da outra
  const escolher = (f, contar) => {
    const mudou = !f.classList.contains("ativa");
    f.parentElement.querySelectorAll(".funcao").forEach((x) => {
      x.classList.toggle("ativa", x === f);
      x.querySelector("button[aria-expanded]").setAttribute("aria-expanded", String(x === f || !lado.matches));
    });
    const d = demos.find((x) => f.contains(x.fig));
    if (mudou && d && d.carregado) d.v.currentTime = 0;
    if (contar && mudou && window.contaskClique) window.contaskClique("ver_funcao", f.querySelector("h3").textContent.trim());
  };
  const funcoes = [...document.querySelectorAll(".funcao")];
  funcoes.forEach((f) => f.querySelector("h3 button").addEventListener("click", () => lado.matches && escolher(f, true)));
  const modo = () => document.querySelectorAll(".palco").forEach((p) => escolher(p.querySelector(".funcao.ativa") || p.querySelector(".funcao")));
  lado.addEventListener("change", modo); modo();

  // Atalhos e endereços com #f-... abrem a função certa
  const doEndereco = () => { const f = document.getElementById(location.hash.slice(1)); if (f && f.classList.contains("funcao")) { escolher(f, true); (lado.matches ? f.parentElement : f).scrollIntoView(); } };
  document.querySelectorAll('.atalhos a[href^="#f-"]').forEach((a) => a.addEventListener("click", (e) => {
    const f = document.getElementById(a.getAttribute("href").slice(1));
    if (!f || !f.classList.contains("funcao")) return;
    e.preventDefault(); history.pushState(null, "", a.getAttribute("href")); doEndereco();
    f.querySelector("h3 button").focus({ preventScroll: true });
  }));
  window.addEventListener("popstate", doEndereco);
  if (location.hash.startsWith("#f-")) doEndereco();
})();
