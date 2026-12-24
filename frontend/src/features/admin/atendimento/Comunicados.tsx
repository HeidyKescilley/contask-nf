import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, CheckCircle2, Clock, Loader2, Megaphone, Send, Sparkles } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { formatarDataHora } from "@/lib/formato";
import { pedir, type Comunicado, type Lista } from "./tipos";

const CHAVE = ["admin", "atendimento", "comunicados"];
const PUBLICOS: Record<string, string> = { clientes: "Clientes", teste: "Contas em teste", leads: "Leads", todos: "Todos", lista: "Uma lista" };

export function Comunicados() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: CHAVE, queryFn: () => pedir<{ comunicados: Comunicado[] }>("/comunicados"), refetchInterval: 15_000 });
  const cancelar = useMutation({
    mutationFn: (id: number) => pedir(`/comunicados/${id}/cancelar`, "POST"),
    onSuccess: () => { toast.success("Comunicado cancelado: o que ainda não saiu não sai mais."); qc.invalidateQueries({ queryKey: CHAVE }); },
    onError: (e) => toast.error((e as Error).message),
  });
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
      <NovoComunicado />
      <section className="space-y-3">
        <h2 className="text-sm font-medium">Enviados e agendados</h2>
        {q.isLoading ? <Esqueleto className="h-40" /> : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
          : !q.data?.comunicados.length ? <EstadoVazio icone={Megaphone} titulo="Nenhum comunicado">Avisos de manutenção, novidades e lembretes saem daqui para clientes, leads ou uma lista.</EstadoVazio>
          : (
            <ul className="space-y-3">{q.data.comunicados.map((c) => (
              <li key={c.id} className="rounded-2xl border border-borda bg-superficie p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="font-medium">{c.titulo}</h3>
                    <p className="text-xs text-texto-2">{PUBLICOS[c.publico] ?? c.publico} · {formatarDataHora(c.criado_em)}{c.agendado_para && c.situacao === "agendado" && <> · agendado para {formatarDataHora(c.agendado_para)}</>}</p>
                  </div>
                  {c.situacao === "enviado" ? <Selo tom="ok" icone={CheckCircle2}>{c.enviados} de {c.total} enviados</Selo>
                    : c.situacao === "enviando" ? <Selo tom="destaque" icone={Send}>{c.enviados} de {c.total}</Selo>
                    : c.situacao === "cancelado" ? <Selo tom="neutro" icone={Ban}>Cancelado</Selo>
                    : <Selo tom="neutro" icone={Clock}>{c.situacao === "agendado" ? "Agendado" : "Rascunho"}</Selo>}
                </div>
                <p className="mt-2 line-clamp-4 whitespace-pre-wrap text-sm text-texto-2">{c.texto}</p>
                {c.erros > 0 && <p className="mt-1 text-xs text-cancelada">{c.erros} não saíram.</p>}
                {["agendado", "enviando"].includes(c.situacao) && (
                  <Button className="mt-3" tamanho="pequeno" variante="fantasma" onClick={async () => {
                    if (await confirmar({ titulo: "Cancelar o comunicado?", mensagem: "O que ainda está na fila não sai mais.", acao: "Cancelar comunicado", perigo: true })) cancelar.mutate(c.id);
                  }}><Ban /> Cancelar</Button>)}
              </li>))}</ul>
          )}
      </section>
    </div>
  );
}

function NovoComunicado() {
  const qc = useQueryClient();
  const [f, setF] = useState({ titulo: "", texto: "", publico: "clientes", lista_id: "", agendado_para: "" });
  const [pedidoIa, setPedidoIa] = useState("");
  const listas = useQuery({ queryKey: ["admin", "atendimento", "listas"], queryFn: () => pedir<{ listas: Lista[] }>("/listas") });
  const total = useQuery({
    queryKey: ["admin", "atendimento", "publico", f.publico, f.lista_id], enabled: f.publico !== "lista" || !!f.lista_id,
    queryFn: () => pedir<{ total: number }>(`/comunicados/publico?publico=${f.publico}${f.lista_id ? `&lista_id=${f.lista_id}` : ""}`),
  });
  const escrever = useMutation({
    mutationFn: () => pedir<{ texto: string }>("/escrever", "POST", { instrucao: pedidoIa || `Comunicado "${f.titulo}" para ${PUBLICOS[f.publico]}`, texto_atual: f.texto }),
    onSuccess: (r) => setF((x) => ({ ...x, texto: r.texto })), onError: (e) => toast.error((e as Error).message),
  });
  const salvar = useMutation({
    mutationFn: () => pedir<Comunicado>("/comunicados", "POST", {
      titulo: f.titulo, texto: f.texto, publico: f.publico, lista_id: f.lista_id ? Number(f.lista_id) : null,
      agendado_para: f.agendado_para ? new Date(f.agendado_para).toISOString() : null, enviar: true }),
    onSuccess: (c) => {
      toast.success(c.situacao === "agendado" ? "Comunicado agendado." : `Comunicado na fila para ${c.total} pessoas.`);
      setF({ titulo: "", texto: "", publico: f.publico, lista_id: f.lista_id, agendado_para: "" });
      qc.invalidateQueries({ queryKey: ["admin", "atendimento"] });
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const enviar = async () => {
    const n = total.data?.total ?? 0;
    if (await confirmar({ titulo: f.agendado_para ? "Agendar o comunicado?" : "Enviar o comunicado?",
      mensagem: `Vai para ${n} ${n === 1 ? "pessoa" : "pessoas"} pelo WhatsApp do Contask, uma por vez, no horário de envio. Quem saiu da lista não recebe.`,
      acao: f.agendado_para ? "Agendar" : "Enviar" })) salvar.mutate();
  };
  const pronto = f.titulo.trim().length >= 2 && f.texto.trim().length >= 2 && (f.publico !== "lista" || !!f.lista_id);
  return (
    <section className="space-y-3 rounded-2xl border border-borda bg-superficie p-4">
      <h2 className="font-medium">Novo comunicado</h2>
      <Campo rotulo="Título (só para a equipe)">{(p) => <Input {...p} value={f.titulo} onChange={(e) => setF({ ...f, titulo: e.target.value })} maxLength={120} />}</Campo>
      <div className="grid gap-3 sm:grid-cols-2">
        <Campo rotulo="Para quem">{(p) => <Select {...p} value={f.publico} onChange={(e) => setF({ ...f, publico: e.target.value, lista_id: "" })}>
          {Object.entries(PUBLICOS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Campo>
        {f.publico === "lista" && <Campo rotulo="Lista">{(p) => <Select {...p} value={f.lista_id} onChange={(e) => setF({ ...f, lista_id: e.target.value })}>
          <option value="">Escolha</option>{listas.data?.listas.map((l) => <option key={l.id} value={l.id}>{l.nome}</option>)}</Select>}</Campo>}
      </div>
      <p className="text-xs text-texto-2">{total.isFetching ? "Contando…" : total.data ? `${total.data.total} pessoas recebem (sem quem saiu da lista).` : ""}</p>
      <Campo rotulo="Mensagem" ajuda="Use {nome} e {empresa}. Até 3.500 caracteres.">
        {(p) => <textarea {...p} className={estiloTexto + " min-h-36"} value={f.texto} onChange={(e) => setF({ ...f, texto: e.target.value })} maxLength={3500} />}</Campo>
      <div className="flex gap-2">
        <Input value={pedidoIa} onChange={(e) => setPedidoIa(e.target.value)} placeholder="Peça à IA: ex. aviso de manutenção sábado às 22h" aria-label="Pedido para a IA" />
        <Button onClick={() => escrever.mutate()} disabled={escrever.isPending || (!pedidoIa.trim() && !f.titulo.trim())}>
          {escrever.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}<span className="max-sm:hidden">{f.texto ? "Melhorar" : "Escrever"}</span></Button>
      </div>
      <Campo rotulo="Agendar para (opcional)">{(p) => <Input {...p} type="datetime-local" value={f.agendado_para} onChange={(e) => setF({ ...f, agendado_para: e.target.value })} />}</Campo>
      <Button variante="primario" className="w-full" onClick={enviar} disabled={!pronto || salvar.isPending}>
        {salvar.isPending ? <Loader2 className="animate-spin" /> : <Send />} {f.agendado_para ? "Agendar" : "Enviar agora"}</Button>
    </section>
  );
}
