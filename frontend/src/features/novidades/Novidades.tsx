import * as D from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, AudioLines, BadgeCheck, Check, ChevronLeft, ChevronRight, FileText, MessageCircle, Mic, Palette, Paperclip, Send, Sparkles, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Dica } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { monitor } from "@/lib/monitoramento";
import { useSessao } from "@/lib/sessao";
import { cn, gravarLocal, lerLocal } from "@/lib/utils";

/**
 * Novidades: janela que apresenta as funções novas (abre sozinha uma vez por versão e pelo botão Novidades).
 * Mostra só as 3 mais novas, sempre no mesmo tamanho: trocar de página não mexe na janela.
 * Os exemplos são animações com dados fictícios, nunca dados de cliente.
 */
export const VERSAO_NOVIDADES = "2026-12-whatsapp-destaque";
const CHAVE_VISTO = "contask-novidades-visto";
export const MAX_PAGINAS = 3;
const EVENTO_ABRIR = "contask:novidades";
export const EVENTO_ABRIR_ASSISTENTE = "contask:abrir-assistente";

export const abrirNovidades = () => window.dispatchEvent(new Event(EVENTO_ABRIR));
export const novidadesPendentes = () => lerLocal(CHAVE_VISTO) !== VERSAO_NOVIDADES;

interface PerfilIA { chat: { disponivel: boolean; motivo: string | null }; mcp: { disponivel: boolean; motivo: string | null } }

/** Monta uma vez no layout: abre sozinha na primeira visita depois da versão nova e quando alguém chama abrirNovidades(). */
export function JanelaNovidades() {
  const sessao = useSessao();
  const cliente = !!sessao.data?.usuario && !sessao.data.usuario.admin_sistema;
  const [aberta, setAberta] = useState(false);
  useEffect(() => {
    const abrir = () => setAberta(true);
    window.addEventListener(EVENTO_ABRIR, abrir);
    return () => window.removeEventListener(EVENTO_ABRIR, abrir);
  }, []);
  useEffect(() => {
    if (!cliente || !novidadesPendentes()) return;
    const t = window.setTimeout(() => setAberta(true), 1200);
    return () => clearTimeout(t);
  }, [cliente]);
  const mudar = (v: boolean) => {
    setAberta(v);
    if (!v) { gravarLocal(CHAVE_VISTO, VERSAO_NOVIDADES); window.dispatchEvent(new Event("contask:novidades-vistas")); }
  };
  return (
    <D.Root open={aberta} onOpenChange={mudar}>
      <D.Portal>
        <D.Overlay className="anima-fundo fixed inset-0 z-50 bg-cortina" />
        <D.Content aria-describedby={undefined}
          className={cn("anima-painel folha fixed z-50 flex flex-col overflow-hidden border border-borda bg-superficie text-texto shadow-3 outline-none",
            "inset-x-0 bottom-0 h-[92dvh] rounded-t-2xl pb-[env(safe-area-inset-bottom)]",
            "sm:inset-x-auto sm:bottom-auto sm:left-1/2 sm:top-1/2 sm:h-[min(720px,92vh)] sm:w-[min(920px,94vw)] sm:-translate-x-1/2 sm:-translate-y-1/2 sm:rounded-2xl sm:pb-0")}>
          {aberta && <Conteudo fechar={() => mudar(false)} />}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

interface Pagina {
  id: string;
  quando: string;
  titulo: string;
  descricao: string;
  conteudo: ReactNode;
  rodape?: string;
  /** super destaque: cabeçalho escuro da marca e selo próprio */
  destaque?: boolean;
}

function Conteudo({ fechar }: { fechar: () => void }) {
  const navegar = useNavigate();
  const perfil = useQuery({ queryKey: ["perfil-assistente"], queryFn: () => api<PerfilIA>("/api/perfil/assistente"), retry: false, staleTime: 60_000 });
  const chat = perfil.data?.chat;
  const ir = (rota: string) => { experimentou(rota); fechar(); navegar(rota); };
  const abrirAssistente = () => { experimentou("assistente"); fechar(); window.setTimeout(() => window.dispatchEvent(new Event(EVENTO_ABRIR_ASSISTENTE)), 50); };
  const [pagina, setPagina] = useState(0);

  // Mais nova primeiro; no máximo 3 (MAX_PAGINAS). Os exemplos usam dados fictícios.
  const paginas: Pagina[] = [
    {
      id: "whatsapp", quando: "dezembro de 2026", titulo: "Emita notas pelo WhatsApp", destaque: true,
      descricao: "Mande uma mensagem e a nota sai, com o PDF na conversa. Conecte o seu número uma vez e peça por texto ou áudio, com as mesmas regras do assistente do sistema.",
      rodape: "A nota só sai depois do seu “sim” ao resumo. Certificado e senha nunca passam pelo WhatsApp.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<MessageCircle className="size-4" />} selo="Emissão" titulo="Peça a nota numa conversa"
            texto="Em Configurações > WhatsApp, toque em Conectar meu WhatsApp e envie a mensagem que aparece. Depois é só pedir: a Luiza mostra o resumo, espera o seu “sim” e manda o PDF."
            exemplo={<ExemploWhatsapp />}
            acao={<Button variante="primario" onClick={() => ir("/configuracoes?aba=whatsapp")}>Conectar meu WhatsApp <ArrowRight /></Button>} />
          <Bloco icone={<Send className="size-4" />} selo="Envio" titulo="A nota chega ao cliente pelo WhatsApp"
            texto="Em qualquer nota autorizada, use Enviar nota e escolha WhatsApp. Nas recorrentes, marque “Enviar a nota ao tomador pelo WhatsApp” e o PDF sai sozinho assim que a nota for autorizada."
            exemplo={<ExemploEnvioWhatsapp />}
            acao={<Button onClick={() => ir("/emissor/recorrentes")}>Ver notas recorrentes</Button>} />
        </div>
      ),
    },
    {
      id: "assistente-arquivos", quando: "dezembro de 2026", titulo: "Mande o PDF, a foto ou um áudio para o assistente",
      descricao: "O assistente lê contratos, pedidos, recibos e notas anteriores e entende o que você fala. A nota só sai depois do seu “sim”.",
      rodape: "O arquivo é lido na hora e não fica guardado. Confira sempre o resumo: a leitura automática pode errar.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<Paperclip className="size-4" />} selo="PDF e imagem" titulo="Envie o documento e peça a nota"
            texto="Anexe o contrato, o pedido ou a foto do recibo, ou arraste o arquivo para o chat. O assistente acha o tomador, o valor e a descrição e monta o resumo para você conferir."
            exemplo={<ExemploArquivo />}
            acao={chat?.disponivel
              ? <Button variante="primario" onClick={abrirAssistente}>Abrir o assistente <ArrowRight /></Button>
              : <Indisponivel motivo={chat?.motivo} carregando={perfil.isLoading} />} />
          <Bloco icone={<Mic className="size-4" />} selo="Áudio" titulo="Peça falando"
            texto="Toque no microfone e diga o que precisa, como numa mensagem de voz. O assistente mostra o que entendeu antes de preparar a nota."
            exemplo={<ExemploAudio />}
            acao={chat?.disponivel
              ? <Button onClick={abrirAssistente}><Mic /> Gravar um pedido</Button>
              : <Indisponivel motivo={chat?.motivo} carregando={perfil.isLoading} />} />
        </div>
      ),
    },
    {
      id: "visual", quando: "dezembro de 2026", titulo: "O Contask NF está de visual novo",
      descricao: "Letras maiores, cores mais claras e botões mais fáceis de achar. Todas as telas e campos continuam no mesmo lugar.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<Palette className="size-4" />} selo="Visual" titulo="Mais fácil de ler, de dia e de noite"
            texto="O sistema e o site usam agora a mesma letra e o mesmo desenho, e os relatórios acompanham. A conta de contador é índigo e a de empresa, azul-petróleo. Os temas claro e escuro foram refeitos: troque no botão de tema, no topo."
            exemplo={<ExemploVisual />}
            acao={<Button variante="primario" onClick={() => ir("/dashboard")}>Ver a visão geral <ArrowRight /></Button>} />
          <Bloco icone={<BadgeCheck className="size-4" />} selo="Emissor" titulo="Ligue de volta quem já emitia"
            texto="Empresa que já emitiu e está desligada aparece em destaque, com um botão para ligar de novo. Ao marcar ou desmarcar várias de uma vez, o sistema agora pede confirmação."
            exemplo={<ExemploReligar />}
            acao={<Button onClick={() => ir("/emissor/empresas")}>Ver empresas emissoras</Button>} />
        </div>
      ),
    },
  ];
  const p = paginas[pagina];
  const total = paginas.length;
  if (import.meta.env.DEV && total > MAX_PAGINAS) console.warn(`Novidades: mostre no máximo ${MAX_PAGINAS} páginas.`);
  // Aceitação das funções novas (Monitoramento > Adoção): página vista e botão usado
  const experimentou = (destino: string) => monitor.acao("novidade_experimentou", { pagina: p.id, destino });
  useEffect(() => { monitor.acao("novidades", { pagina: p.id }); }, [p.id]);

  return (
    <>
      <div className={cn("relative h-[11.5rem] shrink-0 overflow-hidden border-b px-5 pb-5 pt-5 sm:h-[10.25rem] sm:px-8 sm:pt-7",
        p.destaque ? "border-transparent bg-[var(--brand-900)] text-white" : "border-borda bg-superficie-2")}>
        {p.destaque && <div aria-hidden className="pointer-events-none absolute -right-16 -top-24 size-72 rounded-full bg-[var(--brand-600)] opacity-40 blur-3xl" />}
        <div className="relative flex items-start gap-3">
          <div className="min-w-0 flex-1">
            {p.destaque ? (
              <span className="inline-flex items-center gap-1.5 rounded-md bg-white px-2.5 py-1 text-xs font-bold text-[var(--brand-900)]">
                <Sparkles className="size-3.5 text-[var(--accent-500)]" aria-hidden /> Grande novidade · {p.quando}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-md bg-primaria px-2.5 py-1 text-xs font-bold text-primaria-texto">
                <Sparkles className="size-3.5" aria-hidden /> {pagina === 0 ? "Novidade" : "Novidades"} · {p.quando}
              </span>
            )}
            <D.Title className="mt-3 line-clamp-2 text-balance text-xl font-bold tracking-tight sm:line-clamp-1 sm:text-[28px]">{p.titulo}</D.Title>
            <p className={cn("mt-1.5 line-clamp-3 max-w-2xl text-sm sm:line-clamp-2", p.destaque ? "text-[var(--brand-200)]" : "text-texto-2")}>{p.descricao}</p>
          </div>
          <D.Close className={cn("-mr-2 -mt-1 flex size-9 shrink-0 items-center justify-center rounded-lg transition-colors duration-150",
            p.destaque ? "text-white/80 hover:bg-white/10 hover:text-white" : "text-texto-2 hover:bg-superficie-2 hover:text-texto")} aria-label="Fechar">
            <X className="size-4" />
          </D.Close>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable]" key={p.id}>
        {p.conteudo}
        {p.rodape && <p className="border-t border-borda px-5 py-3 text-xs text-texto-2 md:hidden">{p.rodape}</p>}
      </div>

      <div className="flex h-16 shrink-0 items-center justify-between gap-3 border-t border-borda px-5 sm:px-8">
        <nav aria-label="Páginas das novidades" className="flex items-center gap-1">
          <Button variante="fantasma" tamanho="icone" aria-label="Novidade mais nova" disabled={pagina === 0} onClick={() => setPagina(pagina - 1)}><ChevronLeft /></Button>
          <div className="flex items-center gap-1.5 px-1">
            {paginas.map((x, i) => (
              <button key={x.id} type="button" onClick={() => setPagina(i)} aria-label={`${x.titulo} (${i + 1} de ${total})`} aria-current={i === pagina ? "page" : undefined}
                className={cn("h-2 rounded-full transition-all duration-200", i === pagina ? "w-5 bg-destaque" : "w-2 bg-borda-forte hover:bg-texto-2")} />
            ))}
          </div>
          <Button variante="fantasma" tamanho="icone" aria-label="Novidade anterior" disabled={pagina === total - 1} onClick={() => setPagina(pagina + 1)}><ChevronRight /></Button>
          <span className="ml-1 font-num text-xs text-texto-2">{pagina + 1} de {total}</span>
        </nav>
        <p className="hidden min-w-0 flex-1 px-3 text-xs text-texto-2 md:line-clamp-2">{p.rodape}</p>
        <Button variante="fantasma" tamanho="pequeno" onClick={fechar}>Agora não</Button>
      </div>
    </>
  );
}

/** Folhas empilhadas da marca, com uma nota de exemplo. */
function ExemploVisual() {
  const p = usePasso(2);
  return (
    <div className="flex h-[220px] items-center justify-center overflow-hidden rounded-2xl bg-[var(--brand-900)] p-6" role="img"
      aria-label="Exemplo: três folhas empilhadas; a da frente é uma nota já baixada.">
      <div className="relative mr-8 mt-6 w-56">
        <div className="absolute inset-0 -translate-y-6 translate-x-8"><div className={cn("size-full rounded-2xl bg-[var(--brand-700)]", aparece(p >= 2))} /></div>
        <div className="absolute inset-0 -translate-y-3 translate-x-4"><div className={cn("size-full rounded-2xl bg-[var(--brand-400)]", aparece(p >= 1))} /></div>
        <div className="relative rounded-2xl bg-white p-4 text-[var(--brand-900)]">
          <div className="flex items-center justify-between text-xs font-bold">
            <span className="rounded-md bg-[var(--brand-50)] px-2 py-1 text-[var(--brand-700)]">NFS-e</span>
            <span className="flex items-center gap-1 text-[#147a39]"><Check className="size-3.5" /> Baixada</span>
          </div>
          <div className="mt-4 space-y-2">
            <span className="block h-2 rounded-full bg-[var(--brand-200)]" />
            <span className="block h-2 w-5/6 rounded-full bg-[var(--brand-200)]" />
            <span className="block h-2 w-1/2 rounded-full bg-[var(--brand-200)]" />
          </div>
        </div>
      </div>
    </div>
  );
}

/** Exemplo de religar a emissão (empresas fictícias). */
function ExemploReligar() {
  const p = usePasso(2);
  return (
    <div className="flex h-[220px] flex-col justify-center gap-2 overflow-hidden rounded-2xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: duas empresas que já emitiam são ligadas de novo no emissor.">
      {["Clínica Modelo", "Padaria Aurora"].map((n) => (
        <div key={n} className="flex items-center gap-3 rounded-lg bg-superficie px-3 py-2.5 text-[13px] ring-1 ring-borda">
          <span className={cn("flex size-4 items-center justify-center rounded border", p >= 1 ? "border-primaria bg-primaria text-primaria-texto" : "border-borda-forte")}>{p >= 1 && <Check className="size-3" />}</span>
          <span className="flex-1 font-medium">{n}</span>
          <span className={cn("flex items-center gap-1 text-xs font-bold text-autorizada", aparece(p >= 2))}><BadgeCheck className="size-3.5" /> Emite</span>
        </div>
      ))}
    </div>
  );
}


/** Exemplo da coluna CRF com o detalhe por imposto (dados fictícios). */
/** Conversa fictícia: pedido, resumo do sistema, "sim" e o PDF. */
function ExemploWhatsapp() {
  const p = usePasso(4);
  return (
    <div className="flex h-[220px] flex-col justify-end gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: a pessoa pede a nota pelo WhatsApp, recebe o resumo, responde sim e recebe o PDF.">
      <Balao eu visivel={p >= 1}>Emite uma nota de R$ 1.500,00 para a Clínica Modelo</Balao>
      <Balao visivel={p >= 2}><b>Resumo:</b> Clínica Modelo · Consulta · R$ 1.500,00. Posso emitir?</Balao>
      <Balao eu visivel={p >= 3}>sim</Balao>
      <Balao visivel={p >= 4}><span className="flex items-center gap-2"><FileText className="size-4" aria-hidden /> NFSe_1042.pdf</span></Balao>
    </div>
  );
}

/** Envio fictício da nota ao tomador pelo WhatsApp. */
function ExemploEnvioWhatsapp() {
  const p = usePasso(2);
  return (
    <div className="flex h-[220px] flex-col justify-center gap-3 overflow-hidden rounded-xl bg-superficie-2 p-4" role="img"
      aria-label="Exemplo: a nota recorrente é autorizada e o PDF vai para o WhatsApp do tomador.">
      <div className="flex items-center justify-between rounded-lg bg-superficie p-3 text-sm shadow-1">
        <span>Honorários · Clínica Modelo</span>
        <span className={cn("flex items-center gap-1 text-xs font-bold text-autorizada", aparece(p >= 1))}><Check className="size-3.5" /> Autorizada</span>
      </div>
      <div className={cn("flex items-center gap-2 rounded-lg bg-superficie p-3 text-sm shadow-1", aparece(p >= 2))}>
        <MessageCircle className="size-4 shrink-0 text-autorizada" aria-hidden />
        <span>PDF enviado para <span className="font-num">(61) 9····-1234</span></span>
      </div>
    </div>
  );
}

function ExemploArquivo() {
  const p = usePasso(3);
  return (
    <div className="flex h-[220px] flex-col justify-end gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: a pessoa envia o contrato em PDF e pede a nota; o assistente lê e mostra o resumo para conferir.">
      <Balao eu visivel={p >= 1}>
        <span className="mb-1.5 flex items-center gap-1.5 rounded-lg bg-white/15 px-2 py-1 text-xs ring-1 ring-white/25"><FileText className="size-3.5" aria-hidden /> contrato-padaria.pdf · 2 páginas</span>
        Emite a nota deste mês.
      </Balao>
      <Digitando visivel={p === 1} />
      <Balao visivel={p >= 2}>
        <p className="font-medium">Li o contrato. Confira:</p>
        <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          <dt className="text-texto-2">Tomador</dt><dd>Padaria Exemplo Ltda</dd>
          <dt className="text-texto-2">Valor</dt><dd className="font-num font-medium">R$ 2.500,00</dd>
          <dt className="text-texto-2">Competência</dt><dd className="font-num">12/2026</dd>
        </dl>
      </Balao>
      <Balao eu visivel={p >= 3}>Sim, pode emitir.</Balao>
    </div>
  );
}

/** Exemplo: pedido por áudio, com o que foi entendido (dados fictícios). */
function ExemploAudio() {
  const p = usePasso(3);
  return (
    <div className="flex h-[220px] flex-col justify-end gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: a pessoa grava um áudio pedindo a nota; o sistema mostra o que entendeu e o assistente pergunta o serviço.">
      <Balao eu visivel={p >= 1}>
        <span className="flex items-center gap-2">
          <AudioLines className="size-4" aria-hidden />
          <span className="flex h-4 items-center gap-0.5" aria-hidden>
            {[6, 12, 9, 15, 7, 13, 10, 5, 11, 8, 14, 6].map((h, i) => <span key={i} className="w-0.5 rounded-full bg-current opacity-80" style={{ height: h }} />)}
          </span>
          <span className="font-num text-xs opacity-85">0:06</span>
        </span>
        <span className={cn("mt-1.5 block text-xs", aparece(p >= 2))}><span className="opacity-80">Entendido: </span>“Emite uma nota de R$ 800,00 para a Clínica Modelo.”</span>
      </Balao>
      <Digitando visivel={p === 2} />
      <Balao visivel={p >= 3}>Qual serviço: <b>Consulta</b> ou <b>Exame</b>?</Balao>
    </div>
  );
}

function Bloco({ icone, selo, titulo, texto, exemplo, acao }: { icone: ReactNode; selo: string; titulo: string; texto: string; exemplo: ReactNode; acao: ReactNode }) {
  return (
    <section className="flex flex-col gap-4 bg-superficie p-5 sm:p-7">
      <div>
        <span className="inline-flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-destaque">{icone}{selo}</span>
        <h3 className="mt-1.5 text-xl font-bold leading-7">{titulo}</h3>
        <p className="mt-1 text-sm text-texto-2">{texto}</p>
      </div>
      <div className="flex-1">{exemplo}</div>
      <div>{acao}</div>
    </section>
  );
}

function Indisponivel({ motivo, carregando }: { motivo?: string | null; carregando: boolean }) {
  if (carregando) return <div className="h-9" />;
  return <p className="rounded-lg bg-superficie-2 px-3 py-2 text-xs text-texto-2">{motivo ?? "Indisponível no momento."} Fale com o suporte para liberar.</p>;
}

/** Passo da animação (0..total), em laço; com movimento reduzido, mostra o fim direto. */
function usePasso(total: number, intervalo = 1500, pausa = 3500) {
  const reduzido = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [passo, setPasso] = useState(reduzido ? total : 0);
  useEffect(() => {
    if (reduzido) return;
    const t = window.setTimeout(() => setPasso((p) => (p >= total ? 0 : p + 1)), passo >= total ? pausa : passo === 0 ? 600 : intervalo);
    return () => clearTimeout(t);
  }, [passo, total, intervalo, pausa, reduzido]);
  return passo;
}

const aparece = (visivel: boolean) => cn("transition-all duration-500 ease-out", visivel ? "translate-y-0 opacity-100" : "pointer-events-none h-0 translate-y-2 overflow-hidden opacity-0");

function Balao({ eu, children, visivel }: { eu?: boolean; children: ReactNode; visivel: boolean }) {
  return (
    <div className={cn("flex", eu ? "justify-end" : "justify-start", aparece(visivel))}>
      <div className={cn("max-w-[88%] rounded-2xl px-3 py-2 text-[13px] leading-snug",
        eu ? "rounded-br-md bg-primaria text-primaria-texto" : "rounded-bl-md bg-superficie text-texto shadow-1 ring-1 ring-borda")}>
        {children}
      </div>
    </div>
  );
}

function Digitando({ visivel }: { visivel: boolean }) {
  return (
    <div className={cn("flex gap-1 px-1", aparece(visivel))} aria-hidden>
      {[0, 150, 300].map((d) => <span key={d} className="size-1.5 animate-pulse rounded-full bg-texto-2" style={{ animationDelay: `${d}ms` }} />)}
    </div>
  );
}


/** Botão do topo: reabre as novidades; mostra um ponto enquanto a versão atual não foi vista. */
export function BotaoNovidades() {
  const [pendente, setPendente] = useState(novidadesPendentes);
  useEffect(() => {
    const atualizar = () => setPendente(novidadesPendentes());
    window.addEventListener("contask:novidades-vistas", atualizar);
    return () => window.removeEventListener("contask:novidades-vistas", atualizar);
  }, []);
  return (
    <Dica texto="Novidades" lado="bottom">
      <Button variante="fantasma" tamanho="icone" aria-label={pendente ? "Novidades (nova)" : "Novidades"} onClick={abrirNovidades} className="relative">
        <Sparkles />
        {pendente && <span className="absolute right-1.5 top-1.5 size-2 rounded-full bg-destaque ring-2 ring-superficie" aria-hidden />}
      </Button>
    </Dica>
  );
}
