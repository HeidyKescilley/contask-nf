import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ClipboardCheck, FileText, Loader2, MessagesSquare, Plus, SendHorizontal, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ClipboardEvent, type DragEvent, type FormEvent, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { estiloCampo } from "@/components/ui/campos";
import { api, ErroApi } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { ACEITOS, AnexosDaMensagem, AreaSoltar, ArquivosPendentes, BarraGravando, BotoesAnexo, juntarArquivos, tipoDoArquivo, useGravador, type AnexoMsg } from "./Anexos";
import { useEstadoAssistente } from "./estado";

export interface Conversa { id: number; titulo: string; atualizado_em: string }
interface NotaAnexa { nota_id?: number; numero_nfse?: string | null; nfe_id?: number; numero?: number; cancelada?: boolean }
interface Mensagem { id: number; papel: "usuario" | "assistente" | "resumo" | "aviso"; texto: string; dados: { notas?: NotaAnexa[]; anexos?: AnexoMsg[] } | null; criado_em: string }
interface ConversaCompleta extends Conversa { mensagens: Mensagem[] }

export const AVISO_ASSISTENTE = "Este assistente foi criado para emitir e cancelar notas fiscais e tirar algumas dúvidas básicas. " +
  "Ele não substitui a consulta ao seu contador.";

const SUGESTOES = ["Quais empresas posso emitir?", "Emitir uma nota de R$ 1.500,00", "Mostre as últimas notas emitidas"];

interface Envio { texto: string; arquivos: File[] }
type Resposta = { mensagens: Mensagem[]; conversa: Conversa };

function enviarMensagem(id: number, { texto, arquivos }: Envio): Promise<Resposta> {
  if (!arquivos.length)
    return api<Resposta>(`/api/assistente/conversas/${id}/mensagens`, { method: "POST", body: JSON.stringify({ texto }) });
  const fd = new FormData();
  fd.append("texto", texto);
  for (const f of arquivos) fd.append("arquivos", f, f.name);
  return api<Resposta>(`/api/assistente/conversas/${id}/arquivos`, { method: "POST", body: fd });
}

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
        <EstadoVazio icone={MessagesSquare} titulo="Assistente indisponível" acao={<Button asChild><Link to="/configuracoes?aba=assistente">Abrir Configurações</Link></Button>}>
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
  const estado = useEstadoAssistente();
  const [texto, setTexto] = useState("");
  const [arquivos, setArquivos] = useState<File[]>([]);
  const [pendente, setPendente] = useState<Envio | null>(null);
  const [arrastando, setArrastando] = useState(false);
  const seletor = useRef<HTMLInputElement>(null);
  const fim = useRef<HTMLDivElement>(null);
  const enviar = useMutation({
    mutationFn: (e: Envio) => enviarMensagem(id, e),
    onMutate: (e) => { setPendente(e); setTexto(""); setArquivos([]); },
    onSuccess: () => { qc.invalidateQueries({ queryKey: chave }); qc.invalidateQueries({ queryKey: ["assistente", "conversas"] }); },
    onError: (e, env) => {
      toast.error((e as Error).message);
      setTexto(env.texto);
      // O áudio gravado não volta para a caixa: grava-se de novo. Arquivo recusado pelo servidor também não.
      if (!(e instanceof ErroApi && e.status === 422)) setArquivos(env.arquivos.filter((f) => !f.name.startsWith("audio-gravado")));
    },
    onSettled: () => setPendente(null),
  });
  const gravador = useGravador(useCallback((f: File) => enviar.mutate({ texto: "", arquivos: [f] }), [enviar]));
  useEffect(() => { fim.current?.scrollIntoView({ block: "end" }); }, [q.data?.mensagens.length, pendente]);
  const mandar = (t: string, fs: File[] = arquivos) => { const v = t.trim(); if ((v || fs.length) && !enviar.isPending) enviar.mutate({ texto: v, arquivos: fs }); };
  const aoEnviar = (ev: FormEvent) => { ev.preventDefault(); mandar(texto); };
  const tecla = (ev: KeyboardEvent<HTMLTextAreaElement>) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); mandar(texto); } };
  const juntar = (novos: File[]) => { if (novos.length) setArquivos((a) => juntarArquivos(a, novos)); };
  const colar = (ev: ClipboardEvent<HTMLTextAreaElement>) => {
    const fs = Array.from(ev.clipboardData.files);
    if (fs.length) { ev.preventDefault(); juntar(fs); }
  };
  const temArquivo = (ev: DragEvent) => Array.from(ev.dataTransfer.types).includes("Files");
  const soltar = {
    onDragOver: (ev: DragEvent) => { if (temArquivo(ev)) { ev.preventDefault(); setArrastando(true); } },
    onDragLeave: (ev: DragEvent) => { if (!ev.currentTarget.contains(ev.relatedTarget as Node)) setArrastando(false); },
    onDrop: (ev: DragEvent) => { if (!temArquivo(ev)) return; ev.preventDefault(); setArrastando(false); if (!enviar.isPending) juntar(Array.from(ev.dataTransfer.files)); },
  };
  const podeGravar = gravador.suportado && estado.data?.arquivos?.audio !== false;
  const lendo = pendente?.arquivos.length ? (pendente.arquivos.some((f) => tipoDoArquivo(f) === "audio") ? "Ouvindo o áudio…" : "Lendo o arquivo…") : "Pensando…";
  const msgs = q.data?.mensagens ?? [];
  return (
    <section aria-label="Conversa" {...soltar} className={cn("relative", compacto ? "flex min-h-0 flex-1 flex-col"
      : "flex min-h-[28rem] flex-col rounded-2xl border border-borda bg-superficie shadow-1 lg:h-[calc(100dvh-13rem)]")}>
      <AreaSoltar ativa={arrastando} />
      <div className="flex-1 space-y-3 overflow-y-auto p-4" aria-live="polite">
        {q.isLoading ? <Esqueleto className="h-40" />
          : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
          : !msgs.length && !pendente ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
              <p className="max-w-md rounded-xl border border-borda bg-fundo px-4 py-3 text-xs leading-relaxed text-texto-2">{AVISO_ASSISTENTE}</p>
              <p className="text-sm text-texto-2">O que você quer fazer? Escreva, grave um áudio ou envie um PDF ou uma foto.</p>
              <div className="flex flex-wrap justify-center gap-2">
                {SUGESTOES.map((s) => <Button key={s} tamanho="pequeno" onClick={() => mandar(s)}>{s}</Button>)}
              </div>
            </div>
          ) : msgs.map((m) => <Balao key={m.id} m={m} />)}
        {pendente && (
          <>
            <Balao m={{ id: -1, papel: "usuario", texto: pendente.texto, criado_em: "",
              dados: pendente.arquivos.length ? { anexos: pendente.arquivos.map((f) => ({ nome: f.name, tipo: tipoDoArquivo(f), tamanho: f.size })) } : null }} />
            <p className="flex items-center gap-2 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" aria-hidden /> {lendo}</p>
          </>
        )}
        <div ref={fim} />
      </div>
      <ArquivosPendentes arquivos={arquivos} tirar={(i) => setArquivos((a) => a.filter((_, j) => j !== i))} desligado={enviar.isPending} />
      <form onSubmit={aoEnviar} className={cn("flex items-end gap-1.5 p-3", !arquivos.length && "border-t border-borda")}>
        <input ref={seletor} type="file" multiple accept={ACEITOS} className="sr-only" tabIndex={-1} aria-hidden
          onChange={(e) => { juntar(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
        {gravador.gravando ? (
          <BarraGravando segundos={gravador.segundos} cancelar={() => gravador.parar(false)} enviar={() => gravador.parar(true)} />
        ) : (
          <>
            <BotoesAnexo escolher={() => seletor.current?.click()} gravar={gravador.iniciar} podeGravar={podeGravar} desligado={enviar.isPending} />
            <textarea value={texto} onChange={(e) => setTexto(e.target.value)} onKeyDown={tecla} onPaste={colar} rows={2} maxLength={2000}
              placeholder={arquivos.length ? "Diga o que fazer com o arquivo (opcional)" : compacto ? "Escreva sua mensagem" : "Escreva sua mensagem (Enter envia, Shift+Enter quebra a linha)"} aria-label="Mensagem"
              className={cn(estiloCampo, "h-auto min-h-[2.75rem] resize-none py-2")} disabled={enviar.isPending} />
            <Button type="submit" variante="primario" tamanho="icone" aria-label="Enviar" disabled={enviar.isPending || (!texto.trim() && !arquivos.length)}>
              {enviar.isPending ? <Loader2 className="animate-spin" /> : <SendHorizontal />}
            </Button>
          </>
        )}
      </form>
    </section>
  );
}

function Balao({ m }: { m: Mensagem }) {
  if (m.papel === "usuario")
    return (
      <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-primaria px-3.5 py-2 text-sm text-primaria-texto">
        {m.texto && <p className="whitespace-pre-wrap">{m.texto}</p>}
        {!!m.dados?.anexos?.length && <AnexosDaMensagem anexos={m.dados.anexos} />}
      </div>
    );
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
        <a key={n.nfe_id ? `nfe-${n.nfe_id}` : n.nota_id}
          href={n.nfe_id ? `/api/emissor-nfe/notas/${n.nfe_id}/danfe` : `/api/emissor/notas/${n.nota_id}/danfse`} target="_blank" rel="noreferrer"
          className="mt-2 mr-2 inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-borda bg-superficie px-2.5 py-1 text-xs font-medium hover:bg-superficie-2">
          <FileText className="size-3.5" aria-hidden />
          {n.nfe_id ? `DANFE da NF-e nº ${n.numero ?? ""}` : `PDF da nota${n.numero_nfse ? ` nº ${n.numero_nfse}` : ""}`}
        </a>
      ))}
    </div>
  );
}
