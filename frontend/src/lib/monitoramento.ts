/**
 * Monitoramento do uso (painel do administrador). Tudo vai só para o nosso servidor (/api/uso).
 *
 * Privacidade: a gravação (rrweb) mascara todo campo e troca por asteriscos o texto que pode ser dado do cliente
 * (ver textoSensivel): células de tabela, áreas data-privado, números, e-mails e nomes de empresa ou pessoa.
 * Menus, botões, títulos e rótulos fixos ficam legíveis. Imagens e canvas ficam bloqueados. No clique, o rótulo só é guardado quando é de
 * botão, link ou aba (até 30 caracteres, sem números) e fora de tabelas, listas de opções e de áreas
 * marcadas com data-privado.
 */

type Evento = { tipo: "pagina" | "tempo" | "clique" | "rolagem" | "erro" | "acao"; nome: string; momento: string; dados?: Record<string, unknown> };

const INTERVALO_ENVIO = 10_000;
const INTERVALO_TEMPO = 15_000;
const ATIVO_ATE = 60_000; // sem interação por 1 min: o tempo para de contar

function novoId() {
  const a = new Uint8Array(12);
  crypto.getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}

function idDaAba(): string {
  try {
    const salvo = sessionStorage.getItem("contask:aba");
    if (salvo) return salvo;
    const novo = novoId();
    sessionStorage.setItem("contask:aba", novo);
    return novo;
  } catch {
    return novoId();
  }
}

/** /empresas/123 -> /empresas/:id (o servidor normaliza de novo). */
export function rotaNormalizada(caminho: string) {
  return caminho.split("?")[0].replace(/\/\d+(?=\/|$)/g, "/:id") || "/";
}

const INTERATIVO = "a,button,input,select,textarea,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[role=checkbox],[role=switch],[role=radio],[tabindex]:not([tabindex='-1'])";
const PRIVADO = "tr,td,th,[role=option],[role=listbox],[data-privado]";

function rotulo(el: Element | null): string {
  if (!el) return "?";
  const tag = el.tagName.toLowerCase();
  const aria = el.getAttribute("aria-label") || el.getAttribute("title");
  const papel = el.getAttribute("role");
  const limpo = (t: string) => t.replace(/\s+/g, " ").trim();
  const seguro = (t: string) => t.length > 0 && t.length <= 30 && !/\d/.test(t);
  if (!el.closest(PRIVADO)) {
    if (aria && seguro(limpo(aria))) return limpo(aria);
    if (["button", "a"].includes(tag) || ["tab", "menuitem", "button", "link"].includes(papel ?? "")) {
      const t = limpo(el.textContent ?? "");
      if (seguro(t)) return t;
    }
  }
  return papel ? `${tag}[${papel}]` : tag;
}

/** Onde todo texto é dado (nunca rótulo da interface). */
const AREA_DADOS = "td,dd,[data-privado],[role=option],[role=listbox],[contenteditable]";
/** Sufixo de razão social (a palavra inteira, em qualquer caixa). */
const SUFIXO_EMPRESA = /(^|[^\p{L}])(ltda|eireli|s\/a|s\.a\.?)(?=$|[^\p{L}])/iu;
/** Duas ou mais palavras seguidas em maiúsculas: nome no cadastro da Receita ("TOMADOR EXEMPLO"). */
const NOME_MAIUSCULO = /(^|[^\p{L}])\p{Lu}{2,}(\s+[\p{Lu}&.]{2,})+(?=$|[^\p{L}])/u;

/** Palavras com inicial maiúscula que são da interface (menus, órgãos, sistemas), não nome de cliente. */
const PALAVRAS_INTERFACE = new Set(("serviços tomados prestados emissor nfs-e nfse nacional sefin simples portal receita federal " +
  "central buscas busca rápida banco sistema brasil estados unidos black friday fora contask web abrir whatsapp cancelar " +
  "senhas procurações procuração texto solicitação documentos fiscais atualizar rps brasileira nomenclatura claude opus sonnet " +
  "dashboard exportações empresas empresa desenvolvedor desenvolvedores configurações tomadores tomador recorrentes notas nota " +
  "emitir emitidas leads acessos monitoramento administradores administração clientes cliente volume erros ajuda suporte tema " +
  "conta escritório prestador serviço valores resumo informações complementares revisar validar salvar rascunho ver prévia " +
  "novo nova enviar concluir ambiente mudar produção homologação restrita distrito brasília total filtro xml danfse pdf zip rar " +
  "issnet abrasf ginfes betha adn api mcp iss irrf crf pis cofins csll inss ibs cbs cst cindop cclasstrib nbs cnpj cpf ie im " +
  "e-cac certificado digital a1 site teste grátis plano planos preços assinatura sair entrar cadastrar perfil assistente " +
  "importar exportar baixar mapa calor gravações sessões páginas eventos de da do das dos e em no na para com")
  .split(" "));

/** Duas ou mais palavras seguidas com inicial maiúscula fora do vocabulário da interface: nome de pessoa ou empresa. */
function nomeProprio(t: string): boolean {
  const palavras = t.split(/\s+/);
  let seguidas = 0, estranha = false;
  for (const w of palavras) {
    const limpa = w.replace(/^[^\p{L}]+|[^\p{L}-]+$/gu, "");
    if (/^\p{Lu}[\p{Ll}-]+$/u.test(limpa)) {
      seguidas += 1;
      if (!PALAVRAS_INTERFACE.has(limpa.toLowerCase())) estranha = true;
      if (seguidas >= 2 && estranha) return true;
    } else if (!["de", "da", "do", "das", "dos", "e"].includes(limpa)) {
      seguidas = 0; estranha = false;
    }
  }
  return false;
}

/** Texto que não pode sair do navegador na gravação: dado do cliente, não rótulo da interface. */
export function textoSensivel(texto: string, el: Element | null): boolean {
  const t = texto.trim();
  if (!t) return false;
  if (el?.closest(AREA_DADOS)) return true;
  if ((t.match(/\d/g)?.length ?? 0) >= 3 || t.includes("@")) return true; // CNPJ, valores, datas, nº de nota, e-mails
  return SUFIXO_EMPRESA.test(t) || NOME_MAIUSCULO.test(t) || nomeProprio(t);
}

export const mascarar = (texto: string, el: Element | null) => (textoSensivel(texto, el) ? texto.replace(/\S/g, "*") : texto);

class Monitor {
  private fila: Evento[] = [];
  private gravacao: unknown[] = [];
  private aba = idDaAba();
  private rota = rotaNormalizada(location.pathname);
  private ultimaInteracao = Date.now();
  private maiorRolagem = 0;
  private timers: number[] = [];
  private pararGravacao: (() => void) | null = null;
  private ligado = false;

  iniciar(gravar: boolean) {
    if (this.ligado) return;
    this.ligado = true;
    const marcar = () => { this.ultimaInteracao = Date.now(); };
    for (const ev of ["pointerdown", "keydown", "scroll", "pointermove"]) addEventListener(ev, marcar, { passive: true, capture: true });
    document.addEventListener("click", (e) => this.clique(e), { capture: true });
    addEventListener("scroll", () => this.rolou(), { passive: true });
    addEventListener("error", (e) => this.erro("js", e.message || "Erro de script"));
    addEventListener("unhandledrejection", (e) => {
      const r = e.reason as { message?: string; status?: number } | undefined;
      if (r && typeof r.status === "number") return; // erros da API já são tratados pelo evento contask:erro-api
      this.erro("js", r?.message ?? "Promessa rejeitada");
    });
    addEventListener("contask:erro-api", (e) => {
      const d = (e as CustomEvent<{ status: number; caminho: string }>).detail;
      this.erro("api", `Erro ${d.status || "de conexão"} em ${rotaNormalizada(d.caminho)}`, d.status);
    });
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") this.enviar(true); });
    addEventListener("pagehide", () => this.enviar(true));
    this.timers.push(window.setInterval(() => this.contarTempo(), INTERVALO_TEMPO));
    this.timers.push(window.setInterval(() => this.enviar(false), INTERVALO_ENVIO));
    this.pagina(location.pathname);
    if (gravar) void this.gravar();
  }

  /** Chamado a cada troca de rota (Estrutura). */
  pagina(caminho: string) {
    const rota = rotaNormalizada(caminho);
    if (this.ligado && rota === this.rota && this.fila.some((e) => e.tipo === "pagina")) return;
    this.fecharRolagem();
    this.rota = rota;
    this.maiorRolagem = 0;
    this.rolou();
    this.push("pagina", rota);
  }

  acao(nome: string, dados?: Record<string, unknown>) {
    this.push("acao", nome, dados);
  }

  private push(tipo: Evento["tipo"], nome: string, dados?: Record<string, unknown>) {
    if (!this.ligado) return;
    this.fila.push({ tipo, nome, momento: new Date().toISOString(), dados });
    if (this.fila.length >= 150) this.enviar(false);
  }

  private contarTempo() {
    if (document.visibilityState === "visible" && Date.now() - this.ultimaInteracao < ATIVO_ATE)
      this.push("tempo", this.rota, { s: INTERVALO_TEMPO / 1000 });
  }

  private rolou() {
    const doc = document.documentElement;
    const p = doc.scrollHeight <= innerHeight ? 100 : Math.min(100, Math.round(((scrollY + innerHeight) / doc.scrollHeight) * 100));
    if (p > this.maiorRolagem) this.maiorRolagem = p;
  }

  private fecharRolagem() {
    if (this.ligado && this.maiorRolagem > 0) this.push("rolagem", this.rota, { p: this.maiorRolagem });
  }

  private clique(e: MouseEvent) {
    const alvo = e.target instanceof Element ? e.target : null;
    if (!alvo) return;
    const interativo = alvo.closest(INTERATIVO);
    const doc = document.documentElement;
    const base = { x: e.pageX / Math.max(1, doc.scrollWidth), y: e.pageY, w: innerWidth, h: doc.scrollHeight, alvo: rotulo(interativo ?? alvo) };
    const rota = this.rota;
    if (interativo || getComputedStyle(alvo).cursor === "pointer") {
      this.push("clique", rota, { ...base, morto: false });
      return;
    }
    // Clique em algo que não é botão: "sem resposta" se nada mudar na tela em 800 ms
    let mudou = false;
    const obs = new MutationObserver(() => { mudou = true; });
    obs.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
    const antes = location.href;
    window.setTimeout(() => {
      obs.disconnect();
      this.push("clique", rota, { ...base, morto: !mudou && location.href === antes });
    }, 800);
  }

  private erro(nome: string, msg: string, status?: number) {
    this.push("erro", nome, { msg: msg.replace(/\d{6,}/g, "#").slice(0, 300), rota: this.rota, status });
  }

  private async gravar() {
    try {
      const { record } = await import("rrweb");
      const parar = record({
        emit: (ev) => {
          this.gravacao.push(ev);
          if (this.gravacao.length >= 2000) this.enviarGravacao(false);
        },
        maskAllInputs: true,
        maskTextSelector: "*",   // todo texto passa por maskTextFn, que só esconde o que é dado
        maskTextFn: (texto, el) => mascarar(texto, el),
        blockSelector: "img,svg image,canvas,video,iframe,[data-bloquear-gravacao]",
        recordCanvas: false,
        collectFonts: false,
        inlineImages: false,
        slimDOMOptions: "all",
        sampling: { mousemove: 100, scroll: 200, input: "last", media: 800 },
        checkoutEveryNms: 10 * 60_000,
      });
      this.pararGravacao = parar ?? null;
      // o retrato inicial da tela é grande (passa do limite de envio ao sair): manda logo
      window.setTimeout(() => this.enviarGravacao(false), 2000);
    } catch {
      /* sem gravação: o resto do monitoramento continua */
    }
  }

  private mandar(url: string, corpo: unknown, aoSair: boolean) {
    const body = JSON.stringify(corpo);
    // keepalive tem limite de 64 KB: só usa ao sair da página
    void fetch(url, { method: "POST", body, keepalive: aoSair && body.length < 60_000, credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" } }).catch(() => undefined);
  }

  private enviarGravacao(aoSair: boolean) {
    if (!this.gravacao.length) return;
    const eventos = this.gravacao.splice(0, this.gravacao.length);
    this.mandar("/api/uso/gravacao", { sessao: this.aba, pagina: this.rota, eventos }, aoSair);
  }

  enviar(aoSair: boolean) {
    if (aoSair) this.fecharRolagem();
    if (this.fila.length) {
      const eventos = this.fila.splice(0, 200);
      this.mandar("/api/uso/eventos", { sessao: this.aba, eventos }, aoSair);
    }
    this.enviarGravacao(aoSair);
    if (aoSair) this.maiorRolagem = 0;
  }

  parar() {
    this.enviar(true);
    this.timers.forEach(clearInterval);
    this.pararGravacao?.();
    this.ligado = false;
  }
}

export const monitor = new Monitor();
