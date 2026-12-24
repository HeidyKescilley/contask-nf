// Grava as demonstrações do site. Uso: node gravar.mjs [funcao ...] [--so=computador|celular]   (instância no ar: LEIA-ME.md)
import { tmpdir } from "node:os"; import { join, dirname } from "node:path"; import { fileURLToPath } from "node:url";
import { abrirChrome, Cena, dormir, salvar } from "./gravador.mjs"; import { BASE, GUARDADOS } from "./base.mjs";
const AQUI = dirname(fileURLToPath(import.meta.url)), DESTINO = join(AQUI, "../../site/demos"), TEMP = join(tmpdir(), "contask-demos");
const ids = await (await fetch(BASE + "/demo/ids")).json(), E = (n) => ids[n]; // 101 Clínica, 102 Alfa, 105 Padaria
const bruto = (c, css) => c.js(`document.querySelector(${JSON.stringify(css)})?.scrollIntoView({block:"center"})`);

export const ROTEIRO = {
  async busca(c) {
    await c.ir("/empresas/" + E(103));
    await c.estilo('section[aria-label^="Portal Nacional"],section[aria-label^="Em fase de teste"]{display:none}'); // avisos temporários
    c.iniciar(); await dormir(900);
    await c.clicar("Buscar agora", 2600); await c.marcarCapa(); await dormir(2600); await c.marcarCapa(); await c.esperar('/conclu[ií]da/i.test(document.querySelector("[role=dialog]")?.innerText||"")'); await c.parar(2200);
  },
  async entradas(c) {
    await c.ir("/entradas?empresa=" + E(105)); c.iniciar(); await dormir(900);
    await c.clicar({ texto: "Ligar captura", em: "button" }, 300); await c.esperar("document.querySelector('[role=dialog],[role=alertdialog]')"); await dormir(1500); await c.clicar({ texto: "Ligar", em: "button" }, 900);
    await fetch(BASE + "/demo/entradas"); await c.clicar("Este mês", 1300);
    await c.rolar(c.movel ? 420 : 230, 1200); await dormir(900); await c.marcarCapa(); await dormir(500); await c.rolar(230, 1200); await dormir(900); await c.marcarCapa(); await c.parar(1500);
  },
  async issnet(c) {
    if (c.movel) { await c.ir("/empresas/" + E(102)); c.iniciar(); await dormir(900); await c.rolar(420, 1500); await dormir(1200); await c.marcarCapa(); await c.clicarSe("Buscar no ISSNet", 900); return c.parar(2200); }
    await c.ir("/prestados?empresa=" + E(102)); c.iniciar(); await dormir(1000);
    await c.clicar("Este mês", 1100); await c.rolar(190, 1300); await dormir(600); await c.marcarCapa(); await c.apontar({ css: "tbody tr", n: 2, dx: 620 }); await dormir(1100); await c.rolar(160, 1300); await c.parar(2000);
  },
  async nota(c) {
    await c.ir("/prestados?empresa=" + E(101)); c.iniciar(); await dormir(800);
    await c.preencher({ css: "input[aria-label='Buscar notas']" }, "instituto", 70); await dormir(1100);
    await c.clicar({ texto: "Nota 10", em: "button" }, 1500); await c.marcarCapa(); await dormir(1800); await c.js('(()=>{const e=[...document.querySelectorAll("[role=dialog] *")].find(x=>x.scrollHeight>x.clientHeight+40&&/auto|scroll/.test(getComputedStyle(x).overflowY));return e&&__rolar(e,400,1400)})()'); await c.parar(2400);
  },
  async assistente(c) {
    await c.ir("/dashboard?empresa=" + E(101)); c.iniciar(); await dormir(500);
    await c.clicar({ texto: "Abrir o assistente", em: "button" }, 900); await c.clicar({ texto: "Iniciar conversa", em: "button" }, 900);
    // PDF: a janela de arquivos do sistema não aparece na gravação; o contrato entra como se fosse escolhido no clipe
    await c.apontar({ css: "button[aria-label='Anexar PDF, imagem ou áudio']" });
    await c.js(`(async()=>{const b=await (await fetch("/demo/contrato.pdf")).blob();const d=new DataTransfer();d.items.add(new File([b],"contrato-horizonte.pdf",{type:"application/pdf"}));
      const i=document.querySelector('input[type=file]');i.files=d.files;i.dispatchEvent(new Event("change",{bubbles:true}))})()`); await dormir(900);
    await c.preencher({ css: "textarea" }, "Emite a nota deste contrato", 50); await c.tecla("Enter");
    await c.texto("Preparei a nota"); await dormir(2600); await c.marcarCapa();
    await c.preencher({ css: "textarea" }, "sim", 110); await c.tecla("Enter");
    await c.texto("foi autorizada"); await dormir(1800);
    // Áudio: o microfone falso toca o pedido gravado
    await c.clicar({ css: "button[aria-label='Gravar áudio']" }, 300); await dormir(7200);
    await c.clicar({ css: "button[aria-label='Parar e enviar o áudio']" }, 300);
    await c.texto("Entendido"); await c.esperar(`document.body.innerText.split("Preparei a nota").length > 2`); await dormir(2600); await c.parar(2400);
  },
  async whatsapp(c) {
    // O WhatsApp do Contask é simulado na instância; /demo/whatsapp-conectar faz o papel do celular mandando o CONECTAR
    await c.ir("/configuracoes?aba=whatsapp"); await c.js("window.open=()=>null"); c.iniciar(); await dormir(900);
    await c.clicar({ texto: "Conectar meu WhatsApp", em: "button" }, 500);
    await c.texto("Esperando a mensagem"); await dormir(1400); await c.marcarCapa();
    const codigo = await c.js(`(document.body.innerText.match(/CONECTAR (\\d{6})/)||[])[1]||""`);
    await fetch(BASE + "/demo/whatsapp-conectar?codigo=" + codigo);
    await c.texto("Conectado:"); await dormir(2000); await c.marcarCapa();
    await c.ir("/emissor?empresa=" + E(101), 900);
    await c.clicar({ css: "button[aria-label^='Ações da nota']", n: 2 }, 700); // a 1ª é cancelada
    await c.clicar({ texto: "Enviar (e-mail ou WhatsApp)" }, 900);
    await c.clicar({ texto: "WhatsApp", em: "[role=radiogroup] button" }, 700);
    await c.preencher({ texto: "WhatsApp", campo: 1 }, "(61) 98888-7777", 45); await dormir(500);
    await c.clicar({ css: "[role=dialog] button[type=submit]" }, 600);
    await c.texto("WhatsApp +55"); await dormir(1800); await c.parar(2200);
  },
  async emitir(c) {
    await c.ir("/emissor/emitir?empresa=" + E(101)); c.iniciar(); await dormir(600);
    await c.preencher({ texto: "CNPJ ou CPF", campo: 1 }, "00000204000100", 40); await c.clicarSe("Buscar dados do tomador", 900);
    await c.escolher("Serviço", 1); await dormir(700);
    await c.preencher({ texto: "Valor do serviço", campo: 1 }, "3.480,00", 60);
    await c.clicar({ texto: "Revisar", em: "button" }, 1600); await c.marcarCapa(); await dormir(1200);
    await c.clicar({ texto: "Emitir", em: "button" }, 400); await c.texto("Abrir DANFSe"); await dormir(600); await c.js("scrollTo(0,0)"); await c.parar(2400);
  },
  async lote(c) {
    await c.ir("/emissor/lote?empresa=" + E(101)); await bruto(c, "input[type=file]"); c.iniciar(); await dormir(700);
    await c.apontar({ texto: "Clique ou arraste", em: "button" }); await c.arquivo("input[type=file]", join(TEMP, "notas-do-mes.xlsx"));
    await c.esperar(`__achar({texto:"Emitir 6",em:"button"})`); await dormir(900);
    await c.clicar({ texto: "Emitir 6", em: "button" }, 1300); await c.clicar({ texto: "Emitir com valor fiscal", em: "button" }, 500); await dormir(6800); await c.marcarCapa(); await c.parar(1800);
  },
  async recorrentes(c) {
    await c.ir("/emissor/recorrentes?empresa=" + E(101)); c.iniciar(); await dormir(1200); await c.marcarCapa();
    await c.clicar({ texto: "Editar", em: "a" }, 300); await c.esperar('__achar({texto:"Dia da emissão",campo:1})'); await dormir(900); await c.preencher({ texto: "Dia da emissão", campo: 1 }, "7", 120); await dormir(600);
    await c.rolar(330, 1100); await dormir(1100); await c.clicar({ texto: "Salvar recorrência", em: "button" }, 1600); await c.clicar({ texto: "Salvar recorrência", em: "button" }, 900); await c.parar(2400);
  },
  async mcp(c) {
    await c.ir("/configuracoes?aba=assistente"); await c.js(`{const cobrir=()=>{const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);for(let n;(n=w.nextNode());)if(/cnf_mcp_[A-Za-z0-9_-]/.test(n.data))n.data=n.data.replace(/cnf_mcp_[A-Za-z0-9_-]+/,"cnf_mcp_••••••••••••••••••••••")};new MutationObserver(cobrir).observe(document.body,{subtree:true,childList:true,characterData:true})}`); // token nunca aparece
    c.iniciar(); await dormir(900);
    await c.clicar("Criar token", 800); await c.preencher({ texto: "Nome", campo: 1 }, "Claude do notebook", 55); await dormir(400); await c.marcarCapa();
    await c.clicar({ texto: "Permitir emitir", em: "label", dx: 9 }, 700); await c.clicar({ texto: "Criar", em: "button" }, 1200);
    await c.parar(2200);
  },
  async api(c) {
    await c.ir("/desenvolvedor/documentacao"); c.iniciar(); await dormir(1200); await c.marcarCapa(); await c.rolar(700, 1800); await dormir(900); await c.rolar(700, 1800); await dormir(900); await c.parar(1400);
  },
  async painel(c) {
    await c.ir("/dashboard?empresa=" + E(101)); c.iniciar(); await dormir(1200); await c.marcarCapa();
    await c.rolar(c.movel ? 480 : 260, 1500); await dormir(1200); await c.rolar(c.movel ? -480 : -260, 1000);
    await c.clicar("Mês anterior", 1500); await c.parar(1500);
  },
  async fechamento(c) {
    await c.ir("/fechamento"); await c.ir("/fechamento?mes=" + mesPassado()); c.iniciar(); await dormir(1200); await c.marcarCapa();
    await c.rolar(c.movel ? 420 : 240, 1000); await c.clicar({ texto: "Clínica Bem Estar", em: "button" }, 1500); await c.clicarSe({ texto: "Concluir", em: "button" }, 1500); await c.js("__rolar(null,-document.scrollingElement.scrollTop,1300)"); await dormir(600); await c.marcarCapa(); await c.parar(2000);
  },
  async exportacao(c) {
    await c.ir("/exportacoes"); c.iniciar(); await dormir(800);
    await c.clicar({ texto: "Todas as empresas", em: "button" }, 500); await c.clicar("Mês passado", 400); await c.clicar("Planilha XLSX", 500);
    await c.clicar("Gerar exportação", 1200); await dormir(3300); await c.rolar(200, 700); await dormir(900); await c.marcarCapa(); await c.parar(1800);
  },
  async consulta(c) {
    await c.ir("/consulta"); c.iniciar(); await dormir(700);
    await c.preencher({ css: "input[role=combobox]" }, "99.03.01", 90); await dormir(500); await c.tecla("Enter"); await dormir(1300);
    await c.rolar(c.movel ? 760 : 420, 1700); await dormir(1300);
    await c.js(`(()=>{const a=[...document.querySelectorAll("article")].find(x=>x.innerText.includes("221001"));__rolar(null,a.getBoundingClientRect().top-90,2000)})()`); await dormir(2900); await c.marcarCapa(); await dormir(1200); await c.rolar(c.movel ? 300 : 170, 1300); await c.parar(2400);
  },
  // Conta só da reforma
  async fornecedor(c) {
    await c.ir("/reforma/fornecedores"); c.iniciar(); await dormir(700);
    await c.clicar({ texto: "Fornecedores das notas", em: "button" }, 900);
    // A janela de arquivos do sistema operacional não aparece na gravação: o ZIP entra como se fosse solto na área
    await c.js(`(async()=>{const b=await (await fetch("/demo/compras.zip")).blob();const d=new DataTransfer();d.items.add(new File([b],"compras.zip",{type:"application/zip"}));
      const i=document.querySelector('input[aria-label="XMLs de compra"]');i.files=d.files;i.dispatchEvent(new Event("change",{bubbles:true}))})()`);
    await c.texto("notas de compra lidas"); await dormir(1300);
    await c.clicar({ css: "[data-lote] input" }, 900); await c.clicar({ css: "[data-lote] button:last-child" }, 800); await c.clicar({ texto: "Começar", em: "button" }, 600);
    await c.texto("Lote terminado"); await dormir(900);
    await c.rolar(c.movel ? 900 : 560, 1600); await dormir(500); await c.marcarCapa(); await dormir(2200); await c.rolar(c.movel ? 700 : 300, 1600); await c.parar(2200);
  },
  async simulador(c) {
    await c.ir("/reforma/simulador"); c.iniciar(); await dormir(1300);
    await c.clicar({ texto: "Padaria Pão Dourado", em: "main a" }, 1900); await c.marcarCapa(); await dormir(900);
    await c.rolar(c.movel ? 520 : 330, 1700); await dormir(1600); await c.rolar(c.movel ? 620 : 420, 1800); await dormir(1500); await c.parar(1600);
  },
  async produto(c) {
    await c.ir("/reforma/produtos"); c.iniciar(); await dormir(700);
    await c.preencher({ css: "input[role=combobox]" }, "medicamento", 80); await dormir(600); await c.tecla("Enter"); await dormir(1600);
    await c.rolar(c.movel ? 420 : 240, 1500); await dormir(900); await c.marcarCapa(); await dormir(1500); await c.rolar(c.movel ? 520 : 360, 1700); await c.parar(2000);
  },
};
function mesPassado() { const d = new Date(); d.setDate(0); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; }

/** Telas com tabela larga pedem mais largura (as outras: 920). O vídeo sai sempre com 1380 px. */
// O celular sai com 624 x 1024: múltiplos de 16, senão o codificador deixa uma faixa verde no fim do quadro
const LARGAS = { issnet: 1080, lote: 1200 };

const DA_REFORMA = ["fornecedor", "simulador", "produto"];

const args = process.argv.slice(2), so = args.find((a) => a.startsWith("--so="))?.slice(5), quais = args.filter((a) => !a.startsWith("--"));
const ch = await abrirChrome(); let falhas = 0;
for (const nome of quais.length ? quais : Object.keys(ROTEIRO)) for (const movel of [false, true]) {
  if (so && so !== (movel ? "celular" : "computador")) continue;
  const c = new Cena(ch, { base: BASE, largura: movel ? 390 : LARGAS[nome] ?? 920, altura: movel ? 640 : Math.round((LARGAS[nome] ?? 920) / 1.5333), movel, guardados: GUARDADOS, escala: movel ? 1.6 : 1380 / (LARGAS[nome] ?? 920) });
  await c.abrir(); await c.ir(DA_REFORMA.includes(nome) ? "/demo/entrar?conta=reforma&para=/reforma" : "/demo/entrar?para=/dashboard", 200);
  c.semFlutuante = nome !== "assistente";
  try { await ROTEIRO[nome](c); const r = await salvar(c, nome + (movel ? "-cel" : ""), DESTINO, join(TEMP, "conferir"), movel ? 800_000 : 900_000); console.log(nome, movel ? "celular" : "computador", JSON.stringify(r)); }
  catch (e) { falhas++; c.gravando = false; console.log("FALHOU", nome, movel ? "celular" : "computador", e.message); const { writeFileSync } = await import("node:fs"); writeFileSync(join(TEMP, `falha-${nome}${movel ? "-cel" : ""}.jpg`), Buffer.from(await c.foto(), "base64")); }
  await c.fechar();
}
await ch.fechar(); process.exit(falhas ? 1 : 0);
