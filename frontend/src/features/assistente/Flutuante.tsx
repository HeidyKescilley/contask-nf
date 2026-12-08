import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Loader2, MessagesSquare, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Esqueleto } from "@/components/estados";
import { api } from "@/lib/api";
import { lerLocal, gravarLocal, cn } from "@/lib/utils";
import { AVISO_ASSISTENTE, Chat, type Conversa } from "./Assistente";
import { useEstadoAssistente } from "./estado";
import { EVENTO_ABRIR_ASSISTENTE } from "@/features/novidades/Novidades";

const CHAVE_CONVERSA = "contask-assistente-conversa";

/** Assistente flutuante: botão no canto inferior direito que abre o chat num painel, como um suporte. */
export function AssistenteFlutuante() {
  const estado = useEstadoAssistente();
  const { pathname } = useLocation();
  const [aberto, setAberto] = useState(false);
  useEffect(() => {
    const abrir = () => setAberto(true);
    window.addEventListener(EVENTO_ABRIR_ASSISTENTE, abrir);
    return () => window.removeEventListener(EVENTO_ABRIR_ASSISTENTE, abrir);
  }, []);
  useEffect(() => {
    if (!aberto) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setAberto(false); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [aberto]);
  // Na própria tela do assistente o chat já está aberto
  if (!estado.data?.disponivel || pathname.startsWith("/assistente")) return null;
  return (
    <>
      {!aberto && (
        <button onClick={() => setAberto(true)} aria-label="Abrir o assistente"
          className="fixed bottom-[calc(5.25rem+env(safe-area-inset-bottom))] right-4 z-40 flex h-12 items-center gap-2 rounded-full bg-destaque pl-3.5 pr-4 text-sm font-medium text-destaque-texto shadow-2 transition-transform duration-150 hover:scale-[1.03] focus-visible:outline-2 focus-visible:outline-offset-2 md:bottom-6 md:right-6">
          <MessagesSquare className="size-5" aria-hidden /> <span className="hidden sm:inline">Assistente</span>
        </button>
      )}
      {aberto && <Painel fechar={() => setAberto(false)} />}
    </>
  );
}

function Painel({ fechar }: { fechar: () => void }) {
  const qc = useQueryClient();
  const [atual, setAtual] = useState<number | null>(() => Number(lerLocal(CHAVE_CONVERSA)) || null);
  const escolher = (id: number | null) => { setAtual(id); gravarLocal(CHAVE_CONVERSA, id ? String(id) : ""); };
  const lista = useQuery({ queryKey: ["assistente", "conversas"], queryFn: () => api<Conversa[]>("/api/assistente/conversas") });
  const nova = useMutation({
    mutationFn: () => api<Conversa>("/api/assistente/conversas", { method: "POST" }),
    onSuccess: (c) => {
      qc.setQueryData<Conversa[]>(["assistente", "conversas"], (l) => [c, ...(l ?? [])]);
      qc.invalidateQueries({ queryKey: ["assistente", "conversas"] });
      escolher(c.id);
    },
    onError: (e) => toast.error((e as Error).message),
  });
  // Conversa guardada que foi apagada: volta para a abertura
  useEffect(() => {
    if (atual && lista.data && !lista.isFetching && !lista.data.some((c) => c.id === atual)) escolher(null);
  }, [lista.data, lista.isFetching, atual]);
  const ultima = lista.data?.[0];

  return (
    <section role="dialog" aria-label="Assistente Contask NF"
      className="fixed inset-0 z-50 flex flex-col bg-superficie md:inset-auto md:bottom-6 md:right-6 md:h-[min(640px,calc(100dvh-3rem))] md:w-[400px] md:rounded-2xl md:border md:border-borda md:shadow-2">
      <header className="flex items-center gap-2 border-b border-borda px-4 py-3 pt-[max(0.75rem,env(safe-area-inset-top))] md:pt-3">
        <span className="flex size-8 items-center justify-center rounded-full bg-destaque-suave text-destaque"><MessagesSquare className="size-4" aria-hidden /></span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold">Assistente Contask NF</p>
          <p className="truncate text-xs text-texto-2">Emite e cancela notas conversando</p>
        </div>
        {atual && (
          <Button variante="fantasma" tamanho="icone" aria-label="Nova conversa" title="Nova conversa" onClick={() => escolher(null)}>
            <Plus />
          </Button>
        )}
        <Button variante="fantasma" tamanho="icone" aria-label="Todas as conversas" title="Todas as conversas" asChild>
          <Link to="/assistente" onClick={fechar}><History /></Link>
        </Button>
        <Button variante="fantasma" tamanho="icone" aria-label="Fechar o assistente" onClick={fechar}><X /></Button>
      </header>
      {atual ? (
        <Chat key={atual} id={atual} compacto />
      ) : (
        <div className="flex flex-1 flex-col overflow-y-auto p-5">
          <div className="rounded-xl border border-borda bg-fundo p-4 text-sm leading-relaxed">
            <p className="mb-2 font-medium">Olá! Antes de começar:</p>
            <p className="text-texto-2">{AVISO_ASSISTENTE}</p>
          </div>
          <div className="mt-auto space-y-2 pt-6">
            <Button variante="primario" className="w-full" onClick={() => nova.mutate()} disabled={nova.isPending}>
              {nova.isPending ? <Loader2 className="animate-spin" /> : <MessagesSquare />} Iniciar conversa
            </Button>
            {lista.isLoading ? <Esqueleto className="h-9 w-full" />
              : lista.isError ? <p className="text-center text-xs text-cancelada">Não foi possível carregar as conversas anteriores.</p>
              : ultima && (
                <Button className="w-full" onClick={() => escolher(ultima.id)}>
                  <History /> <span className="truncate">Continuar: {ultima.titulo}</span>
                </Button>
              )}
          </div>
        </div>
      )}
      <p className={cn("border-t border-borda px-4 py-2 text-center text-[11px] text-texto-2", "pb-[max(0.5rem,env(safe-area-inset-bottom))] md:pb-2")}>
        Não substitui a consulta ao seu contador.
      </p>
    </section>
  );
}
