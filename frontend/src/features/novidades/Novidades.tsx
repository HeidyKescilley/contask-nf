import * as D from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, Check, FileText, KeyRound, MessagesSquare, Plug, Sparkles, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Dica } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { useSessao } from "@/lib/sessao";
import { cn, gravarLocal, lerLocal } from "@/lib/utils";

/**
 * Novidades: janela que apresenta as funções novas (abre sozinha uma vez por versão e pelo botão Novidades).
 * Os exemplos são animações com dados fictícios, nunca dados de cliente.
 */
export const VERSAO_NOVIDADES = "2026-12-assistente-mcp-3";
const CHAVE_VISTO = "contask-novidades-visto";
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
        <D.Overlay className="anima-fundo fixed inset-0 z-50 bg-[rgb(8_12_18/0.55)] backdrop-blur-[3px]" />
        <D.Content aria-describedby={undefined}
          className={cn("anima-painel folha fixed z-50 flex flex-col overflow-hidden border border-borda bg-superficie text-texto shadow-3 outline-none",
            "inset-x-0 bottom-0 max-h-[94dvh] rounded-t-2xl pb-[env(safe-area-inset-bottom)]",
            "sm:inset-x-auto sm:bottom-auto sm:left-1/2 sm:top-[5vh] sm:max-h-[90vh] sm:w-[min(920px,94vw)] sm:-translate-x-1/2 sm:rounded-2xl sm:pb-0")}>
          {aberta && <Conteudo fechar={() => mudar(false)} />}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

function Conteudo({ fechar }: { fechar: () => void }) {
  const navegar = useNavigate();
  const perfil = useQuery({ queryKey: ["perfil-assistente"], queryFn: () => api<PerfilIA>("/api/perfil/assistente"), retry: false, staleTime: 60_000 });
  const chat = perfil.data?.chat, mcp = perfil.data?.mcp;
  const ir = (rota: string) => { fechar(); navegar(rota); };
  const abrirAssistente = () => { fechar(); window.setTimeout(() => window.dispatchEvent(new Event(EVENTO_ABRIR_ASSISTENTE)), 50); };

  return (
    <>
      <div className="relative shrink-0 overflow-hidden border-b border-borda px-5 pb-5 pt-5 sm:px-8 sm:pt-7">
        <div aria-hidden className="pointer-events-none absolute -right-24 -top-28 size-72 rounded-full bg-destaque opacity-[0.13] blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute -left-16 top-10 size-52 rounded-full bg-[var(--conta-empresa)] opacity-[0.10] blur-3xl" />
        <div className="relative flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-destaque-suave px-2.5 py-1 text-xs font-medium text-destaque">
              <Sparkles className="size-3.5" aria-hidden /> Novidades · dezembro de 2026
            </span>
            <D.Title className="mt-3 text-balance text-2xl font-semibold tracking-tight sm:text-[28px]">Emita notas fiscais conversando</D.Title>
            <p className="mt-1.5 max-w-xl text-sm text-texto-2">
              Dois jeitos novos de usar o Contask NF: o assistente aqui dentro e a conexão MCP com o assistente de IA que você já usa.
            </p>
          </div>
          <D.Close className="-mr-2 -mt-1 flex size-9 shrink-0 items-center justify-center rounded-lg text-texto-2 transition-colors duration-150 hover:bg-superficie-2 hover:text-texto" aria-label="Fechar">
            <X className="size-4" />
          </D.Close>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<MessagesSquare className="size-4" />} selo="Assistente de IA" titulo="Peça a nota em português"
            texto="Peça do seu jeito, como pediria a uma pessoa. O assistente monta a nota, mostra o resumo e só emite depois que você confirma. Também cancela, consulta, explica rejeições e configura empresas para emitir."
            exemplo={<><ExemploChat /><Pedidos /></>}
            acao={chat?.disponivel
              ? <Button variante="primario" onClick={abrirAssistente}>Abrir o assistente <ArrowRight /></Button>
              : <Indisponivel motivo={chat?.motivo} carregando={perfil.isLoading} />} />
          <Bloco icone={<Plug className="size-4" />} selo="MCP" titulo="Use no Claude, ChatGPT e outros"
            texto="Conecte o Contask NF ao assistente que você já usa. Ele consulta, emite e cancela notas e configura empresas da sua conta, com limite por dia e valor máximo por nota."
            exemplo={<ExemploMcp />}
            acao={mcp?.disponivel
              ? <Button onClick={() => ir("/perfil?aba=assistente")}><KeyRound /> Criar meu token</Button>
              : <Indisponivel motivo={mcp?.motivo} carregando={perfil.isLoading} />} />
        </div>
      </div>

      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-borda px-5 py-3 sm:px-8">
        <p className="text-xs text-texto-2">Criado para emitir e cancelar notas, configurar empresas e tirar dúvidas básicas. Não substitui a consulta ao seu contador.</p>
        <Button variante="fantasma" tamanho="pequeno" onClick={fechar}>Agora não</Button>
      </div>
    </>
  );
}

function Bloco({ icone, selo, titulo, texto, exemplo, acao }: { icone: ReactNode; selo: string; titulo: string; texto: string; exemplo: ReactNode; acao: ReactNode }) {
  return (
    <section className="flex flex-col gap-4 bg-superficie p-5 sm:p-7">
      <div>
        <span className="inline-flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-destaque">{icone}{selo}</span>
        <h3 className="mt-1.5 text-lg font-semibold tracking-tight">{titulo}</h3>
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
        eu ? "rounded-br-md bg-destaque text-destaque-texto" : "rounded-bl-md bg-superficie text-texto shadow-1 ring-1 ring-borda")}>
        {children}
      </div>
    </div>
  );
}

function Digitando({ visivel }: { visivel: boolean }) {
  return (
    <div className={cn("flex gap-1 px-1", aparece(visivel))} aria-hidden>
      {[0, 150, 300].map((d) => <span key={d} className="size-1.5 animate-bounce rounded-full bg-texto-2" style={{ animationDelay: `${d}ms` }} />)}
    </div>
  );
}

/** Exemplo do chat (dados fictícios). */
function ExemploChat() {
  const p = usePasso(5);
  return (
    <div className="flex h-[330px] flex-col justify-end gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: a pessoa pede uma nota igual à última, com outro valor; o assistente mostra o resumo e emite depois da confirmação.">
      <Balao eu visivel={p >= 1}>Emite uma nota igual à última da Padaria Exemplo, só muda o valor para R$ 2.500,00.</Balao>
      <Digitando visivel={p === 1} />
      <Balao visivel={p >= 2}>
        <p className="font-medium">Confira antes de emitir:</p>
        <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          <dt className="text-texto-2">Tomador</dt><dd>Padaria Exemplo Ltda</dd>
          <dt className="text-texto-2">Serviço</dt><dd>17.19 · Contabilidade</dd>
          <dt className="text-texto-2">Valor</dt><dd className="font-num font-medium">R$ 2.500,00</dd>
          <dt className="text-texto-2">ISS (2%)</dt><dd className="font-num">R$ 50,00</dd>
        </dl>
      </Balao>
      <Balao eu visivel={p >= 3}>Pode emitir.</Balao>
      <Digitando visivel={p === 3} />
      <Balao visivel={p >= 4}>
        <p className="flex items-center gap-1.5 font-medium"><Check className="size-4 text-[var(--autorizada)]" aria-hidden /> NFS-e nº 128 autorizada</p>
        <span className={cn("mt-1.5 inline-flex items-center gap-1.5 rounded-md bg-superficie-2 px-2 py-1 text-xs", aparece(p >= 5))}>
          <FileText className="size-3.5" aria-hidden /> DANFSe-128.pdf
        </span>
      </Balao>
    </div>
  );
}

const PEDIDOS = [
  "Emita igual à última nota",
  "Igual à nota nº 2",
  "Igual à penúltima, para outro tomador",
  "Repete a de outubro com valor de R$ 3.000,00",
  "Cancela a nota 127, saiu com valor errado",
  "Por que a minha nota foi rejeitada?",
  "Configura a Padaria Exemplo para emitir notas",
];

/** Exemplos de pedidos livres (mostra que dá para pedir coisas específicas). */
function Pedidos() {
  return (
    <div className="mt-3">
      <p className="text-xs font-medium text-texto-2">Você pode pedir, por exemplo:</p>
      <ul className="mt-1.5 flex flex-wrap gap-1.5">
        {PEDIDOS.map((t) => (
          <li key={t} className="rounded-full border border-borda bg-superficie px-2.5 py-1 text-xs text-texto">“{t}”</li>
        ))}
      </ul>
    </div>
  );
}

/** Exemplo do MCP: o assistente da pessoa chamando as ferramentas do Contask NF (dados fictícios). */
function ExemploMcp() {
  const p = usePasso(4);
  const Ferramenta = ({ nome, visivel }: { nome: string; visivel: boolean }) => (
    <div className={cn("flex items-center gap-2 font-mono text-[11px] text-texto-2", aparece(visivel))}>
      <span className="flex size-5 items-center justify-center rounded-md bg-destaque-suave text-destaque"><Plug className="size-3" aria-hidden /></span>
      contask-nf · <span className="text-texto">{nome}</span>
      <Check className="size-3.5 text-[var(--autorizada)]" aria-hidden />
    </div>
  );
  return (
    <div className="flex h-[330px] flex-col overflow-hidden rounded-xl bg-superficie-2" role="img"
      aria-label="Exemplo: no assistente da pessoa, ela pede as notas de novembro e o assistente consulta o Contask NF pelo MCP.">
      <div className="flex items-center gap-2 border-b border-borda px-3 py-2 text-xs text-texto-2">
        <Bot className="size-4" aria-hidden /> Seu assistente de IA
        <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-superficie px-2 py-0.5 ring-1 ring-borda"><span className="size-1.5 rounded-full bg-[var(--autorizada)]" /> Contask NF conectado</span>
      </div>
      <div className="flex flex-1 flex-col justify-end gap-2 p-3">
        <Balao eu visivel={p >= 1}>Quanto a Exemplo Serviços emitiu em novembro? Cancela a nota 127, saiu com valor errado.</Balao>
        <Ferramenta nome="consultar_notas" visivel={p >= 2} />
        <Ferramenta nome="preparar_cancelamento" visivel={p >= 2} />
        <Balao visivel={p >= 3}>
          Em novembro foram <b>14 notas</b>, total de <span className="font-num font-medium">R$ 31.420,00</span>.
          <span className="mt-1.5 block">A nota 127 (R$ 1.800,00, Padaria Exemplo) está pronta para cancelar. Confirma?</span>
        </Balao>
        <Balao eu visivel={p >= 4}>Confirmo.</Balao>
      </div>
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
