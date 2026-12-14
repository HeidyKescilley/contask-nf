import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ClipboardCheck, FileText, Loader2, MessagesSquare, Plus, SendHorizontal, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { estiloCampo } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { useEstadoAssistente } from "./estado";

export interface Conversa { id: number; titulo: string; atualizado_em: string }
interface NotaAnexa { nota_id: number; numero_nfse: string | null }
interface Mensagem { id: number; papel: "usuario" | "assistente" | "resumo" | "aviso"; texto: string; dados: { notas?: NotaAnexa[] } | null; criado_em: string }
interface ConversaCompleta extends Conversa { mensagens: Mensagem[] }

export const AVISO_ASSISTENTE = "Este assistente foi criado para emitir e cancelar notas fiscais e tirar algumas dúvidas básicas. " +
  "Ele não substitui a consulta ao seu contador.";

const SUGESTOES = ["Quais empresas posso emitir?", "Emitir uma nota de R$ 1.500,00", "Mostre as últimas notas emitidas"];

/** Chat de emissão: a IA prepara a nota, o sistema mostra o resumo e a nota só sai com o "sim" do usuário. */
export function Assistente() {
  const estado = useEstadoAssistente();
  const qc = useQueryClient();
  const [atual, setAtual] = useState<number | null>(null);
  const lista = useQuery({ queryKey: ["assistente", "conversas"], queryFn: () => api<Conversa[]>("/api/assistente/conversas"), enabled: !!estado.data?.disponivel });
  const nova = useMutation({
    mutationFn: () => api<Conversa>("/api/assistente/conversas", { method: "POST" }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ["assistente", "conversas"] }); setAtual(c.id); },
    onError: (e) => toast.error((e as Error).message),
  });
  const apagar = useMutation({
    mutationFn: (id: number) => api(`/api/assistente/conversas/${id}`, { method: "DELETE" }),
    onSuccess: (_, id) => { qc.invalidateQueries({ queryKey: ["assistente", "conversas"] }); if (id === atual) setAtual(null); },
    onError: (e) => toast.error((e as Error).message),
  });
  useEffect(() => { if (atual === null && lista.data?.length) setAtual(lista.data[0].id); }, [lista.data, atual]);

  if (estado.isLoading) return <><Cabecalho titulo="Assistente" /><Esqueleto className="h-96" /></>;
  if (estado.isError) return <><Cabecalho titulo="Assistente" /><EstadoErro mensagem={(estado.error as Error).message} tentarDeNovo={() => estado.refetch()} /></>;
  if (!estado.data?.disponivel)
    return (
      <>
        <Cabecalho titulo="Assistente" />
        <EstadoVazio icone={MessagesSquare} titulo="Assistente indisponível" acao={<Button asChild><Link to="/perfil?aba=assistente">Abrir meu perfil</Link></Button>}>
          {estado.data?.motivo}
        </EstadoVazio>
      </>
    );

  return (
    <>
      <Cabecalho titulo="Assistente" descricao="Emita, consulte e cancele notas e configure empresas conversando. Nada é gravado antes de você confirmar o resumo com “sim”."
        acoes={<Button variante="primario" onClick={() => nova.mutate()} disabled={nova.isPending}>{nova.isPending ? <Loader2 className="animate-spin" /> : <Plus />} Nova conversa</Button>} />
      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <aside className="rounded-2xl border border-borda bg-superficie shadow-1 p-2 lg:h-[calc(100dvh-13rem)] lg:overflow-y-auto" aria-label="Conversas">
          {lista.isLoading ? <Esqueleto className="h-24" />
            : lista.isError ? <p className="p-2 text-sm text-cancelada">Não foi possível carregar as conversas.</p>
            : !lista.data?.length ? <p className="p-2 text-sm text-texto-2">Nenhuma conversa ainda.</p>
            : (
              <ul className="space-y-0.5">
                {lista.data.map((c) => (
                  <li key={c.id} className={cn("group flex items-center rounded-lg", c.id === atual ? "bg-destaque-suave" : "hover:bg-superficie-2")}>
                    <button className="min-w-0 flex-1 px-2.5 py-2 text-left" onClick={() => setAtual(c.id)} aria-current={c.id === atual}>
                      <p className="truncate text-sm">{c.titulo}</p>
                      <p className="text-xs text-texto-2">{formatarDataHora(c.atualizado_em)}</p>
                    </button>
                    <button className="mr-1 rounded p-1.5 text-texto-2 opacity-0 hover:text-cancelada group-hover:opacity-100 focus:opacity-100"
                      aria-label={`Apagar conversa ${c.titulo}`} onClick={() => apagar.mutate(c.id)}><Trash2 className="size-4" /></button>
                  </li>
                ))}
              </ul>
            )}
        </aside>
        {atual ? <Chat key={atual} id={atual} />
          : (
            <EstadoVazio icone={MessagesSquare} titulo="Comece uma conversa" acao={<Button variante="primario" onClick={() => nova.mutate()} disabled={nova.isPending}><Plus /> Nova conversa</Button>}>
              Peça, por exemplo: “Emitir uma nota de R$ 1.500,00 para a empresa X”.
            </EstadoVazio>
          )}
      </div>
    </>
  );
}

export function Chat({ id, compacto }: { id: number; compacto?: boolean }) {
  const qc = useQueryClient();
  const chave = ["assistente", "conversa", id];
  const q = useQuery({ queryKey: chave, queryFn: () => api<ConversaCompleta>(`/api/assistente/conversas/${id}`) });
  const [texto, setTexto] = useState("");
  const [pendente, setPendente] = useState<string | null>(null);
  const fim = useRef<HTMLDivElement>(null);
  const enviar = useMutation({
    mutationFn: (t: string) => api<{ mensagens: Mensagem[]; conversa: Conversa }>(`/api/assistente/conversas/${id}/mensagens`, { method: "POST", body: JSON.stringify({ texto: t }) }),
    onMutate: (t) => { setPendente(t); setTexto(""); },
    onSuccess: () => { qc.invalidateQueries({ queryKey: chave }); qc.invalidateQueries({ queryKey: ["assistente", "conversas"] }); },
    onError: (e, t) => { toast.error((e as Error).message); setTexto(t); },
    onSettled: () => setPendente(null),
  });
  useEffect(() => { fim.current?.scrollIntoView({ block: "end" }); }, [q.data?.mensagens.length, pendente]);
  const mandar = (t: string) => { const v = t.trim(); if (v && !enviar.isPending) enviar.mutate(v); };
  const aoEnviar = (ev: FormEvent) => { ev.preventDefault(); mandar(texto); };
  const tecla = (ev: KeyboardEvent<HTMLTextAreaElement>) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); mandar(texto); } };
  const msgs = q.data?.mensagens ?? [];
  return (
    <section aria-label="Conversa" className={compacto ? "flex min-h-0 flex-1 flex-col"
      : "flex min-h-[28rem] flex-col rounded-2xl border border-borda bg-superficie shadow-1 lg:h-[calc(100dvh-13rem)]"}>
      <div className="flex-1 space-y-3 overflow-y-auto p-4" aria-live="polite">
        {q.isLoading ? <Esqueleto className="h-40" />
          : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
          : !msgs.length && !pendente ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
              <p className="max-w-md rounded-xl border border-borda bg-fundo px-4 py-3 text-xs leading-relaxed text-texto-2">{AVISO_ASSISTENTE}</p>
              <p className="text-sm text-texto-2">O que você quer fazer?</p>
              <div className="flex flex-wrap justify-center gap-2">
                {SUGESTOES.map((s) => <Button key={s} tamanho="pequeno" onClick={() => mandar(s)}>{s}</Button>)}
              </div>
            </div>
          ) : msgs.map((m) => <Balao key={m.id} m={m} />)}
        {pendente && (
          <>
            <Balao m={{ id: -1, papel: "usuario", texto: pendente, dados: null, criado_em: "" }} />
            <p className="flex items-center gap-2 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" aria-hidden /> Pensando…</p>
          </>
        )}
        <div ref={fim} />
      </div>
      <form onSubmit={aoEnviar} className="flex items-end gap-2 border-t border-borda p-3">
        <textarea value={texto} onChange={(e) => setTexto(e.target.value)} onKeyDown={tecla} rows={2} maxLength={2000}
          placeholder={compacto ? "Escreva sua mensagem" : "Escreva sua mensagem (Enter envia, Shift+Enter quebra a linha)"} aria-label="Mensagem"
          className={cn(estiloCampo, "h-auto min-h-[2.75rem] resize-none py-2")} disabled={enviar.isPending} />
        <Button type="submit" variante="primario" tamanho="icone" aria-label="Enviar" disabled={enviar.isPending || !texto.trim()}>
          {enviar.isPending ? <Loader2 className="animate-spin" /> : <SendHorizontal />}
        </Button>
      </form>
    </section>
  );
}

function Balao({ m }: { m: Mensagem }) {
  if (m.papel === "usuario")
    return <div className="ml-auto max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primaria px-3.5 py-2 text-sm text-primaria-texto">{m.texto}</div>;
  if (m.papel === "resumo")
    return (
      <div className="max-w-[85%] rounded-xl border border-destaque/30 bg-destaque-suave px-3.5 py-3 text-sm">
        <p className="mb-1 flex items-center gap-1.5 text-xs font-medium text-destaque"><ClipboardCheck className="size-3.5" aria-hidden /> Resumo do sistema (dados conferidos)</p>
        <p className="whitespace-pre-wrap">{m.texto}</p>
      </div>
    );
  if (m.papel === "aviso")
    return <p className="flex max-w-[85%] items-start gap-2 rounded-xl border border-cancelada/30 bg-cancelada-suave px-3.5 py-2 text-sm"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-cancelada" aria-hidden />{m.texto}</p>;
  return (
    <div className="max-w-[85%] rounded-2xl rounded-bl-md bg-superficie-2 px-3.5 py-2 text-sm">
      <p className="whitespace-pre-wrap">{m.texto}</p>
      {m.dados?.notas?.map((n) => (
        <a key={n.nota_id} href={`/api/emissor/notas/${n.nota_id}/danfse`} target="_blank" rel="noreferrer"
          className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-borda bg-superficie px-2.5 py-1 text-xs font-medium hover:bg-superficie-2">
          <FileText className="size-3.5" aria-hidden /> PDF da nota{n.numero_nfse ? ` nº ${n.numero_nfse}` : ""}
        </a>
      ))}
    </div>
  );
}
