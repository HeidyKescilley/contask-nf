// Grava telas do sistema num Chrome próprio (perfil e porta separados) e gera MP4 (H.264) e capa WebP.
// Sem dependências: conversa direto pelo protocolo do Chrome (CDP); o vídeo é codificado no próprio Chrome.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const PORTA = process.env.CHROME_DEBUG_PORT || "9333";
const CHROME = process.env.CHROME_PATH || ["C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"].find(existsSync);
export const dormir = (ms) => new Promise((r) => setTimeout(r, ms));

export async function abrirChrome() {
  const url = `http://127.0.0.1:${PORTA}/json/version`;
  let proc = null;
  const responde = async () => { try { return await (await fetch(url)).json(); } catch { return null; } };
  if (!(await responde())) {
    proc = spawn(CHROME, [`--remote-debugging-port=${PORTA}`, `--user-data-dir=${join(tmpdir(), "contask-demos", "chrome_perfil")}`,
      "--headless=new", "--no-first-run", "--hide-scrollbars", "--force-color-profile=srgb",
      // Microfone falso: o "áudio gravado" do assistente é o pedido.wav que a instância gera (voz sintética, dados fictícios)
      "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
      `--use-file-for-fake-audio-capture=${join(tmpdir(), "contask-demos", "pedido.wav")}%noloop`, "about:blank"], { stdio: "ignore" });
    for (let i = 0; i < 60 && !(await responde()); i++) await dormir(250);
  }
  const v = await responde();
  if (!v) throw new Error("O Chrome não abriu.");
  const ws = new WebSocket(v.webSocketDebuggerUrl);
  await new Promise((ok, er) => { ws.onopen = ok; ws.onerror = er; });
  let n = 0; const espera = new Map();
  ws.onmessage = (e) => { const m = JSON.parse(e.data); const p = espera.get(m.id); if (p) { espera.delete(m.id); m.error ? p[1](new Error(m.error.message)) : p[0](m.result); } };
  const cmd = (method, params = {}, sessionId) => new Promise((ok, er) => { const id = ++n; espera.set(id, [ok, er]); ws.send(JSON.stringify({ id, method, params, sessionId })); });
  return { cmd, fechar: async () => { try { await cmd("Browser.close"); } catch { /* já fechou */ } proc?.kill(); } };
}

/** Cursor (computador) ou toque (celular) desenhado sobre a tela, só na gravação. */
const PREPARO = (movel, guardados) => `(() => {
  for (const [k, v] of Object.entries(${JSON.stringify(guardados)})) try { localStorage.setItem(k, v); } catch {}
  try { localStorage.removeItem('contask-assistente-conversa'); } catch {}
  const por = () => {
    if (document.getElementById("__cursor")) return;
    const c = document.createElement("div"); c.id = "__cursor";
    c.style.cssText = "position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;transform:translate(-99px,-99px);will-change:transform";
    c.innerHTML = ${movel} ? '<i style="display:block;width:36px;height:36px;margin:-18px;border-radius:50%;background:rgb(67 56 202/.28);border:2px solid rgb(67 56 202/.65);opacity:0;transition:opacity .15s,scale .15s"></i>'
      : '<svg width="24" height="24" viewBox="0 0 24 24" style="display:block;transition:scale .12s;transform-origin:4px 3px"><path d="M4 3v17l4.6-4.3 2.9 6.3 2.9-1.3-2.9-6.2H18z" fill="#1e1b4b" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.documentElement.append(c);
    const st = document.createElement("style"); st.textContent = "*{caret-color:auto}html{scroll-behavior:auto!important}"; document.documentElement.append(st);
  };
  document.readyState === "loading" ? addEventListener("DOMContentLoaded", por) : por();
  window.__cur = { x: ${movel} ? 200 : 520, y: 420 };
  window.__mover = (x, y, ms) => new Promise((ok) => { por(); const el = document.getElementById("__cursor"), a = { ...window.__cur }, t0 = performance.now();
    const f = (t) => { const p = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - p, 3); const px = a.x + (x - a.x) * e, py = a.y + (y - a.y) * e;
      el.style.transform = "translate(" + px + "px," + py + "px)"; window.__cur = { x: px, y: py }; p < 1 ? requestAnimationFrame(f) : ok(); }; requestAnimationFrame(f); });
  window.__apertar = (v) => { const i = document.querySelector("#__cursor > *"); if (!i) return; if (${movel}) i.style.opacity = v ? 1 : 0; i.style.scale = v ? ".86" : "1"; };
  window.__rolar = (p, dy, ms = 700) => new Promise((ok) => { const c = p || document.scrollingElement, a = c.scrollTop, t0 = performance.now();
    const f = (t) => { const k = Math.min(1, (t - t0) / ms), e = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2; c.scrollTop = a + dy * e; k < 1 ? requestAnimationFrame(f) : ok(); }; requestAnimationFrame(f); });
  const visivel = (e) => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && getComputedStyle(e).visibility !== "hidden"; };
  const nome = (e) => (e.getAttribute("aria-label") || e.innerText || e.value || "").replace(/\\s+/g, " ").trim();
  window.__achar = (alvo) => {
    const raizes = [...document.querySelectorAll('[role=dialog],[role=alertdialog]')].filter(visivel); const raiz = raizes.at(-1) || document;
    if (alvo.css) return [...raiz.querySelectorAll(alvo.css)].filter(visivel)[alvo.n || 0];
    const t = alvo.texto.toLowerCase();
    const itens = [...raiz.querySelectorAll(alvo.em || "button,a,[role=option],[role=tab],[role=menuitem],[role=radio],label,summary,input,textarea,select")].filter(visivel);
    if (alvo.campo) { for (const l of raiz.querySelectorAll("label")) if (l.innerText.toLowerCase().startsWith(t) && (l.control || l.htmlFor)) return l.control || document.getElementById(l.htmlFor); return itens.find((e) => (e.getAttribute("aria-label") || e.placeholder || "").toLowerCase().startsWith(t)); }
    return itens.filter((e) => nome(e).toLowerCase() === t)[alvo.n || 0] || itens.filter((e) => nome(e).toLowerCase().startsWith(t))[alvo.n || 0] || itens.filter((e) => nome(e).toLowerCase().includes(t))[alvo.n || 0];
  };
})()`;

export class Cena {
  constructor(chrome, { base, largura, altura, movel, guardados, escala }) { Object.assign(this, { chrome, base, largura, altura, movel, guardados, escala, quadros: [], gravando: false, capa: null }); }
  cmd(m, p) { return this.chrome.cmd(m, p, this.sessao); }
  async js(expr) { const r = await this.cmd("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; }
  async abrir() {
    const { targetId } = await this.chrome.cmd("Target.createTarget", { url: "about:blank" }); this.alvo = targetId;
    this.sessao = (await this.chrome.cmd("Target.attachToTarget", { targetId, flatten: true })).sessionId;
    await this.cmd("Page.enable"); await this.cmd("Runtime.enable");
    await this.cmd("Emulation.setDeviceMetricsOverride", { width: this.largura, height: this.altura, deviceScaleFactor: this.escala, mobile: !!this.movel });
    if (this.movel) await this.cmd("Emulation.setTouchEmulationEnabled", { enabled: true });
    await this.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
    await this.cmd("Emulation.setFocusEmulationEnabled", { enabled: true });
    await this.cmd("Emulation.setTimezoneOverride", { timezoneId: "America/Sao_Paulo" }); await this.cmd("Emulation.setLocaleOverride", { locale: "pt-BR" });
    await this.cmd("Page.addScriptToEvaluateOnNewDocument", { source: PREPARO(!!this.movel, this.guardados) });
  }
  async ir(rota, ms = 1500) { await this.cmd("Page.navigate", { url: this.base + rota }); await dormir(400); await this.esperar("document.readyState==='complete' && !document.querySelector('[aria-busy=true],.animate-pulse')", 5000).catch(() => {}); if (this.semFlutuante) await this.estilo('button[aria-label="Abrir o assistente"]{display:none!important}').catch(() => {}); await dormir(ms);
    // A janela de novidades (abre sozinha na versão nova) não entra nos vídeos
    if (await this.js(`(()=>{const d=[...document.querySelectorAll('[role=dialog]')].find(x=>/Novidade/.test(x.innerText));const b=d&&d.querySelector('button[aria-label="Fechar"]');if(b)b.click();return !!b})()`).catch(() => false)) await dormir(500); }
  async esperar(expr, max = 20000) { const t = Date.now(); while (Date.now() - t < max) { try { if (await this.js(`!!(${expr})`)) return; } catch { /* página trocando */ } await dormir(120); } throw new Error("Demorou demais: " + expr); }
  texto(t) { return this.esperar(`document.body.innerText.toLowerCase().includes(${JSON.stringify(t.toLowerCase())})`); }
  async ponto(alvo) {
    const a = JSON.stringify(typeof alvo === "string" ? { texto: alvo } : alvo);
    await this.esperar(`__achar(${a})`).catch(() => { throw new Error("Não achei na tela: " + a); });
    await this.js(`(async()=>{const e=__achar(${a}),r=e.getBoundingClientRect(),m=innerHeight;if(r.top<90||r.bottom>m-${this.movel ? 150 : 70}){let p=e.parentElement;while(p&&!(p.scrollHeight>p.clientHeight+4&&/(auto|scroll)/.test(getComputedStyle(p).overflowY)))p=p.parentElement;await __rolar(p,r.top-m*.4)}})()`);
    return this.js(`(()=>{const r=__achar(${a}).getBoundingClientRect();return{x:r.left+Math.min(r.width/2,${alvo.dx ?? 9999}),y:r.top+r.height/2}})()`);
  }
  async clicar(alvo, depois = 500) {
    const p = await this.ponto(alvo); await this.js(`__mover(${p.x},${p.y},520)`); await this.js("__apertar(true)"); await dormir(130);
    await this.umPorVez(async () => {
    if (this.movel) { await this.cmd("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [p] }); await this.cmd("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); }
    else { const b = { ...p, button: "left", clickCount: 1 }; await this.cmd("Input.dispatchMouseEvent", { type: "mouseMoved", ...p }); await this.cmd("Input.dispatchMouseEvent", { type: "mousePressed", ...b }); await this.cmd("Input.dispatchMouseEvent", { type: "mouseReleased", ...b }); }
    });
    await dormir(90); await this.js("__apertar(false)").catch(() => {}); await dormir(depois);
  }
  async estilo(css) { await this.js(`document.documentElement.append(Object.assign(document.createElement("style"),{textContent:${JSON.stringify(css)}}))`); }
  /** Só leva o cursor até o alvo. */
  async apontar(alvo) { const p = await this.ponto(alvo); await this.js(`__mover(${p.x},${p.y},600)`); await dormir(400); }
  /** Clica só se o botão existir e estiver ativo (passos que dependem do estado da tela). */
  async clicarSe(alvo, depois = 500) { const a = JSON.stringify(typeof alvo === "string" ? { texto: alvo } : alvo); if (await this.js(`(()=>{const e=__achar(${a});return !!e&&!e.disabled})()`)) await this.clicar(alvo, depois); }
  /** Caixa de seleção: a lista nativa não aparece na gravação, então o valor muda depois do clique. */
  async escolher(campo, indice) { await this.apontar({ texto: campo, campo: 1 }); await this.js(`(()=>{const e=__achar({texto:${JSON.stringify(campo)},campo:1});const o=[...e.options].filter(x=>x.value)[${indice - 1}];Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,"value").set.call(e,o.value);e.dispatchEvent(new Event("change",{bubbles:true}))})()`); await dormir(400); }
  /** Faz a tela buscar os dados de novo, como ao voltar para a aba. */
  async recarregarDados() { await this.js('Object.defineProperty(document,"visibilityState",{configurable:true,get:()=>"visible"});window.dispatchEvent(new Event("visibilitychange"));document.dispatchEvent(new Event("visibilitychange"));window.dispatchEvent(new Event("focus"))'); }
  async digitar(texto, ms = 38) { for (const ch of texto) { await this.cmd("Input.insertText", { text: ch }); await dormir(ms); } await dormir(250); }
  async preencher(alvo, texto, ms) { await this.clicar(alvo, 120); await this.js("document.activeElement.select?.()"); await this.digitar(texto, ms); }
  async tecla(key) { const c = { Enter: 13, Escape: 27, Tab: 9 }[key]; const b = { key, code: key, windowsVirtualKeyCode: c, text: key === "Enter" ? "\r" : undefined }; await this.cmd("Input.dispatchKeyEvent", { type: "keyDown", ...b }); await this.cmd("Input.dispatchKeyEvent", { type: "keyUp", ...b }); await dormir(300); }
  async arquivo(css, caminho) { const { root } = await this.cmd("DOM.getDocument"); const { nodeId } = await this.cmd("DOM.querySelector", { nodeId: root.nodeId, selector: css }); await this.cmd("DOM.setFileInputFiles", { nodeId, files: [caminho] }); }
  async rolar(dy, ms = 900) { await this.js(`__rolar(null,${dy},${ms})`); await dormir(250); }
  /** Captura e clique nunca ao mesmo tempo: durante a captura, o Chrome troca a escala e o clique cairia em outro ponto. */
  umPorVez(f) { const r = (this.vez || Promise.resolve()).then(f, f); this.vez = r.catch(() => {}); return r; }
  foto() { return this.umPorVez(() => this._foto()); }
  async _foto() { const { data } = await this.cmd("Page.captureScreenshot", { format: "jpeg", quality: 94, optimizeForSpeed: true }); return data; }
  async marcarCapa() { this.capa = await this.foto(); }
  iniciar() {
    this.gravando = true; const t0 = performance.now();
    this.laco = (async () => { let ant = null; while (this.gravando) { const t = performance.now() - t0; const d = await this.foto().catch(() => null); if (d && d !== ant) { this.quadros.push({ t, d }); ant = d; } const falta = 62 - (performance.now() - t0 - t); if (falta > 0) await dormir(falta); } this.fim = performance.now() - t0; })();
  }
  async parar(segurar = 1800) { await dormir(segurar); this.gravando = false; await this.laco; }
  async fechar() { await this.chrome.cmd("Target.closeTarget", { targetId: this.alvo }).catch(() => {}); }
}

/** Codifica em H.264 e monta um MP4 comum (moov no começo, duração variável por quadro). Roda dentro do Chrome. */
const CODIFICAR = `(() => {
  const imgs = []; window.__q = async (d) => { const b = await (await fetch("data:image/jpeg;base64," + d)).blob(); imgs.push(await createImageBitmap(b)); return imgs.length; };
  const u8 = (...p) => { const a = p.map((x) => typeof x === "string" ? new TextEncoder().encode(x) : x instanceof Uint8Array ? x : new Uint8Array(x)); const r = new Uint8Array(a.reduce((s, x) => s + x.length, 0)); let o = 0; for (const x of a) { r.set(x, o); o += x.length; } return r; };
  const n32 = (v) => [v >>> 24 & 255, v >>> 16 & 255, v >>> 8 & 255, v & 255], n16 = (v) => [v >> 8 & 255, v & 255];
  const cx = (t, ...p) => { const c = u8(...p); return u8(n32(c.length + 8), t, c); };
  const b64 = async (blob) => new Promise((ok) => { const f = new FileReader(); f.onload = () => ok(f.result.split(",")[1]); f.readAsDataURL(blob); });
  window.__mp4 = async (tempos, total, taxa) => {
    const W = imgs[0].width & ~1, H = imgs[0].height & ~1, saida = []; let avcC;
    const enc = new VideoEncoder({ error: (e) => { window.__erro = String(e); }, output: (c, m) => { const d = new Uint8Array(c.byteLength); c.copyTo(d); if (m?.decoderConfig?.description) avcC = new Uint8Array(m.decoderConfig.description); saida.push({ d, k: c.type === "key" }); } });
    // Qualidade igual em todo quadro: por taxa de bits, o texto que acabou de entrar na tela ficava borrado enquanto nada se mexia
    const base = { codec: "avc1.640028", width: W, height: H, framerate: 16, latencyMode: "quality", avc: { format: "avc" } };
    let fixa = null;
    for (const hw of ["prefer-software", "prefer-hardware", "no-preference"]) { const t = { ...base, bitrateMode: "quantizer", hardwareAcceleration: hw }; if ((await VideoEncoder.isConfigSupported(t).catch(() => ({}))).supported) { fixa = t; break; } }
    window.__codificador = fixa ? fixa.hardwareAcceleration : "taxa";
    enc.configure(fixa || { ...base, bitrate: taxa, bitrateMode: "variable" });
    const cv = new OffscreenCanvas(W, H), g = cv.getContext("2d");
    for (let i = 0; i < imgs.length; i++) { g.drawImage(imgs[i], 0, 0); const f = new VideoFrame(cv, { timestamp: Math.round(tempos[i] * 1000) }); enc.encode(f, { keyFrame: i % 80 === 0, ...(fixa ? { avc: { quantizer: 27 } } : {}) }); f.close(); while (enc.encodeQueueSize > 8) await new Promise((r) => setTimeout(r, 5)); }
    await enc.flush(); if (window.__erro) throw new Error(window.__erro);
    const dur = tempos.map((t, i) => Math.max(1, Math.round((tempos[i + 1] ?? total) - t))), T = dur.reduce((a, b) => a + b, 0);
    const mat = [1, 0, 0, 0, 1, 0, 0, 0, 0x4000].flatMap((v, i) => n32(i === 8 ? 0x40000000 : v ? 0x10000 : 0));
    const ftyp = cx("ftyp", "isom", n32(512), "isomiso2avc1mp41");
    const moov = (desl) => cx("moov", cx("mvhd", n32(0), n32(0), n32(0), n32(1000), n32(T), n32(0x10000), n16(0x100), new Uint8Array(10), mat, new Uint8Array(24), n32(2)),
      cx("trak", cx("tkhd", n32(3), n32(0), n32(0), n32(1), n32(0), n32(T), new Uint8Array(16), mat, n32(W * 65536), n32(H * 65536)),
        cx("mdia", cx("mdhd", n32(0), n32(0), n32(0), n32(1000), n32(T), n16(0x55c4), n16(0)), cx("hdlr", n32(0), n32(0), "vide", new Uint8Array(12), "Video\\0"),
          cx("minf", cx("vmhd", n32(1), new Uint8Array(8)), cx("dinf", cx("dref", n32(0), n32(1), cx("url ", n32(1)))),
            cx("stbl", cx("stsd", n32(0), n32(1), cx("avc1", new Uint8Array(6), n16(1), new Uint8Array(16), n16(W), n16(H), n32(0x480000), n32(0x480000), n32(0), n16(1), new Uint8Array(32), n16(24), [255, 255], cx("avcC", avcC))),
              cx("stts", n32(0), n32(dur.length), dur.flatMap((d) => [...n32(1), ...n32(d)])), cx("stss", n32(0), n32(saida.filter((s) => s.k).length), saida.flatMap((s, i) => s.k ? n32(i + 1) : [])),
              cx("stsc", n32(0), n32(1), n32(1), n32(saida.length), n32(1)), cx("stsz", n32(0), n32(0), n32(saida.length), saida.flatMap((s) => n32(s.d.length))), cx("stco", n32(0), n32(1), n32(desl)))))));
    const m = moov(ftyp.length + moov(0).length + 8);
    return b64(new Blob([ftyp, m, cx("mdat", ...saida.map((s) => s.d))]));
  };
  window.__webp = async (d, q) => { const b = await createImageBitmap(await (await fetch("data:image/jpeg;base64," + d)).blob()); const c = new OffscreenCanvas(b.width, b.height); c.getContext("2d").drawImage(b, 0, 0); return b64(await c.convertToBlob({ type: "image/webp", quality: q })); };
  window.__folha = async (n) => { const p = Math.max(1, Math.floor(imgs.length / n)), es = Array.from({ length: Math.min(n, imgs.length) }, (_, i) => imgs[Math.round(i * (imgs.length - 1) / Math.max(1, Math.min(n, imgs.length) - 1))]), cols = imgs[0].width > imgs[0].height ? 3 : 6, w = Math.round(1560 / cols), h = Math.round(w * imgs[0].height / imgs[0].width); const c = new OffscreenCanvas(w * cols, h * Math.ceil(es.length / cols)); const g = c.getContext("2d"); es.forEach((im, i) => g.drawImage(im, (i % cols) * w, Math.floor(i / cols) * h, w - 4, h - 4)); return b64(await c.convertToBlob({ type: "image/jpeg", quality: .85 })); };
})()`;

export async function salvar(cena, nome, pasta, pastaConferencia, taxa) {
  const c = new Cena(cena.chrome, { ...cena, quadros: [] }); await c.abrir();
  await c.cmd("Page.navigate", { url: cena.base + "/icone.svg" }); await dormir(400);
  await c.js(CODIFICAR);
  for (const q of cena.quadros) await c.js(`__q(${JSON.stringify(q.d)})`);
  mkdirSync(pasta, { recursive: true }); mkdirSync(pastaConferencia, { recursive: true });
  const video = Buffer.from(await c.js(`__mp4(${JSON.stringify(cena.quadros.map((q) => q.t))},${cena.fim},${taxa})`), "base64");
  writeFileSync(join(pasta, nome + ".mp4"), video);
  writeFileSync(join(pasta, nome + ".webp"), Buffer.from(await c.js(`__webp(${JSON.stringify(cena.capa || cena.quadros.at(-1).d)},.82)`), "base64"));
  writeFileSync(join(pastaConferencia, nome + ".jpg"), Buffer.from(await c.js("__folha(12)"), "base64"));
  await c.fechar();
  return { kb: Math.round(video.length / 1024), s: +(cena.fim / 1000).toFixed(1), quadros: cena.quadros.length };
}
