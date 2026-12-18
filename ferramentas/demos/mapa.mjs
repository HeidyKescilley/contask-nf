// Ajuda a escrever o roteiro: fotografa uma rota e lista os botões e campos. Uso: node mapa.mjs [movel] /rota ...
import { writeFileSync } from "node:fs"; import { tmpdir } from "node:os"; import { join } from "node:path";
import { abrirChrome, Cena } from "./gravador.mjs"; import { BASE, GUARDADOS } from "./base.mjs";
const args = process.argv.slice(2), movel = args[0] === "movel"; if (movel) args.shift();
const ch = await abrirChrome();
const c = new Cena(ch, { base: BASE, largura: movel ? 390 : 940, altura: movel ? 640 : 620, movel, guardados: GUARDADOS, escala: 1 }); await c.abrir();
await c.ir((process.env.DEMOS_CONTA ? "/demo/entrar?conta=" + process.env.DEMOS_CONTA + "&para=/reforma" : "/demo/entrar?para=/dashboard"), 300);
for (const [i, r] of args.entries()) {
  await c.ir(r, 1200); writeFileSync(join(tmpdir(), "contask-demos", `mapa${i}${movel ? "m" : ""}.jpg`), Buffer.from(await c.foto(), "base64"));
  console.log("##", r, await c.js(`document.querySelector("main")?.scrollHeight`));
  console.log(await c.js(`[...(document.querySelector("main")||document).querySelectorAll("button,a,input,select,textarea,label")].filter(e=>e.offsetWidth).map(e=>e.tagName[0]+":"+(e.getAttribute("aria-label")||e.innerText||e.placeholder||"").replace(/\\s+/g," ").trim().slice(0,44)).filter((x,i,a)=>a.indexOf(x)===i).slice(0,48).join(" | ")`));
}
await c.fechar(); await ch.fechar(); process.exit(0);
