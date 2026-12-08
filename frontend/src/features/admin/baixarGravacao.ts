/**
 * Baixa uma gravação como um arquivo HTML que se reproduz sozinho (abre em qualquer navegador, sem internet).
 * O arquivo é montado aqui no navegador do administrador, com os eventos que o player já carregou: nada novo
 * fica guardado no servidor. Os dados do cliente continuam mascarados (já chegaram assim ao servidor).
 */
export async function baixarGravacao(eventos: unknown[], titulo: string, nomeArquivo: string) {
  const [{ default: js }, { default: css }] = await Promise.all([
    import("../../../node_modules/rrweb/dist/rrweb.umd.min.cjs?raw"),
    import("../../../node_modules/rrweb/dist/style.min.css?raw"),
  ]);
  // "<" escapado: nenhum texto da gravação fecha a tag <script>
  const dados = JSON.stringify(eventos).replace(/</g, "\\u003c");
  const seguro = (t: string) => t.replace(/[<>&"]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;" })[c]!);
  const html = `<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${seguro(titulo)}</title>
<style>${css}
*{box-sizing:border-box}body{margin:0;font:14px system-ui,sans-serif;background:#0b0e12;color:#e6ebf1}
header{display:flex;gap:10px;align-items:center;padding:10px 14px;background:#13171d;border-bottom:1px solid #262d38;position:sticky;top:0;z-index:2}
header b{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:40vw}
button,select{font:inherit;background:#1d4ed8;color:#fff;border:0;border-radius:8px;padding:6px 12px;cursor:pointer}
select{background:#1a1f27;border:1px solid #262d38}input[type=range]{flex:1;accent-color:#5b8cff}
#t{font-variant-numeric:tabular-nums;color:#9ba7b5;white-space:nowrap}
#caixa{position:relative;margin:16px auto;overflow:hidden;background:#fff;border-radius:8px}
#palco{position:absolute;left:0;top:0;transform-origin:0 0}
footer{text-align:center;color:#9ba7b5;font-size:12px;padding:0 12px 16px}
</style></head><body>
<header><b>${seguro(titulo)}</b><button id="tocar">Pausar</button><input id="pos" type="range" min="0" value="0" aria-label="Posição">
<span id="t"></span><select id="vel" aria-label="Velocidade"><option>1</option><option>2</option><option>4</option><option>8</option></select></header>
<div id="caixa"><div id="palco"></div></div>
<footer>Gravação do Contask NF. Dados do cliente mascarados (asteriscos).</footer>
<script>${js}</script>
<script>
const eventos=${dados};
const palco=document.getElementById("palco"),caixa=document.getElementById("caixa"),pos=document.getElementById("pos"),t=document.getElementById("t"),btn=document.getElementById("tocar");
const r=new rrweb.Replayer(eventos,{root:palco,skipInactive:true,showWarning:false,mouseTail:false});
const total=r.getMetaData().totalTime;pos.max=total;let tocando=true;
let w=Number(r.iframe.getAttribute("width"))||1280,h=Number(r.iframe.getAttribute("height"))||720;
const mm=(ms)=>{const s=Math.round(ms/1000);return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")};
function ajustar(){const e=Math.min(1,(innerWidth-32)/w);palco.style.width=w+"px";palco.style.height=h+"px";palco.style.transform="scale("+e+")";caixa.style.width=w*e+"px";caixa.style.height=h*e+"px"}
r.on("resize",(d)=>{w=d.width;h=d.height;ajustar()});r.on("finish",()=>{tocando=false;btn.textContent="Tocar"});
addEventListener("resize",ajustar);ajustar();r.play(0);
setInterval(()=>{const a=r.getCurrentTime();if(tocando)pos.value=a;t.textContent=mm(Math.min(a,total))+" / "+mm(total)},250);
btn.onclick=()=>{if(tocando){r.pause();tocando=false;btn.textContent="Tocar"}else{const a=Number(pos.value);r.play(a>=total?0:a);tocando=true;btn.textContent="Pausar"}};
pos.oninput=()=>{const a=Number(pos.value);tocando?r.play(a):r.pause(a)};
document.getElementById("vel").onchange=(e)=>r.setConfig({speed:Number(e.target.value)});
</script></body></html>`;
  const url = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = nomeArquivo;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return html.length;
}
