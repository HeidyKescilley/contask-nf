import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CalendarClock, Loader2, Pencil, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { estiloTexto } from "@/components/ui/campos";
import { formatarDataHora, formatarFone } from "@/lib/formato";
import { ORIGEM_FOLLOWUP, pedir, type Followup } from "./tipos";

type Filtro = "abertos" | "enviados" | "todos";
const SITUACAO: Record<string, { rotulo: string; tom: "ok" | "alerta" | "neutro" | "destaque" }> = {
  sugerido: { rotulo: "Para aprovar", tom: "destaque" }, agendado: { rotulo: "Agendado", tom: "neutro" },
  na_fila: { rotulo: "Na fila de envio", tom: "neutro" }, enviado: { rotulo: "Enviado", tom: "ok" },
  descartado: { rotulo: "Descartado", tom: "neutro" },
};

export function Followups() {
  const qc = useQueryClient();
  const [filtro, setFiltro] = useState<Filtro>("abertos");
  const q = useQuery({ queryKey: ["admin", "atendimento", "followups", filtro], queryFn: () => pedir<{ followups: Followup[] }>(`/followups?situacao=${filtro}`) });
  const atualizar = () => { qc.invalidateQueries({ queryKey: ["admin", "atendimento"] }); };
  const acao = useMutation({
    mutationFn: ({ id, o }: { id: number; o: "aprovar" | "descartar" }) => pedir(`/followups/${id}/${o}`, "POST"),
    onSuccess: (_r, v) => { toast.success(v.o === "aprovar" ? "Aprovado: sai no horário de envio." : "Descartado."); atualizar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const lista = q.data?.followups ?? [];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmentado rotulo="Filtrar follow-ups" valor={filtro} aoTrocar={setFiltro}
          itens={[{ id: "abertos", rotulo: "Abertos" }, { id: "enviados", rotulo: "Enviados" }, { id: "todos", rotulo: "Todos" }]} />
        <p className="text-xs text-texto-2">Saem pela fila, um por vez, só no horário configurado. Quem responde antes tem a retomada cancelada.</p>
      </div>
      {q.isLoading ? <Esqueleto className="h-48" /> : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
        : lista.length === 0 ? <EstadoVazio icone={CalendarClock} titulo="Nenhum follow-up aqui">O gestor sugere retomadas toda semana, e a Luiza agenda quando uma conversa para sem decisão.</EstadoVazio>
        : (
          <ul className="space-y-3">{lista.map((f) => <ItemFollowup key={f.id} f={f} aoAgir={(o) => acao.mutate({ id: f.id, o })} ocupado={acao.isPending} aoSalvar={atualizar} />)}</ul>
        )}
    </div>
  );
}

function ItemFollowup({ f, aoAgir, ocupado, aoSalvar }: { f: Followup; aoAgir: (o: "aprovar" | "descartar") => void; ocupado: boolean; aoSalvar: () => void }) {
  const [, setParams] = useSearchParams();
  const [editando, setEditando] = useState(false);
  const [texto, setTexto] = useState(f.texto);
  const s = SITUACAO[f.situacao] ?? { rotulo: f.situacao, tom: "neutro" as const };
  const salvar = useMutation({
    mutationFn: () => pedir(`/followups/${f.id}`, "PUT", { texto }),
    onSuccess: () => { setEditando(false); toast.success("Texto salvo."); aoSalvar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const aberto = ["sugerido", "agendado"].includes(f.situacao);
  return (
    <li className="rounded-2xl border border-borda bg-superficie p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <button type="button" className="font-medium hover:underline" onClick={() => setParams({ aba: "conversas", contato: String(f.contato_id) })}>
            {f.contato || "Contato"}
          </button>
          <p className="text-xs text-texto-2">{f.telefone && formatarFone(f.telefone)} · {ORIGEM_FOLLOWUP[f.origem] ?? f.origem} · {f.situacao === "enviado" ? `enviado ${formatarDataHora(f.enviado_em)}` : `para ${formatarDataHora(f.quando)}`}</p>
          {f.motivo && <p className="mt-1 text-xs text-texto-2">Motivo: {f.motivo}</p>}
        </div>
        <Selo tom={s.tom} icone={CalendarClock}>{s.rotulo}</Selo>
      </div>
      {editando ? (
        <div className="mt-3 space-y-2">
          <textarea className={estiloTexto} value={texto} onChange={(e) => setTexto(e.target.value)} maxLength={2000} aria-label="Texto do follow-up" />
          <div className="flex gap-2">
            <Button tamanho="pequeno" variante="primario" onClick={() => salvar.mutate()} disabled={salvar.isPending || !texto.trim()}>Salvar</Button>
            <Button tamanho="pequeno" variante="fantasma" onClick={() => { setEditando(false); setTexto(f.texto); }}>Cancelar</Button>
          </div>
        </div>
      ) : <p className="mt-3 whitespace-pre-wrap rounded-xl bg-superficie-2 p-3 text-sm">{f.texto}</p>}
      {aberto && !editando && (
        <div className="mt-3 flex flex-wrap gap-2">
          {f.situacao === "sugerido" && <Button tamanho="pequeno" variante="primario" onClick={() => aoAgir("aprovar")} disabled={ocupado}><Check /> Aprovar e enviar</Button>}
          <Button tamanho="pequeno" onClick={() => setEditando(true)}><Pencil /> Editar texto</Button>
          <Button tamanho="pequeno" variante="fantasma" onClick={() => aoAgir("descartar")} disabled={ocupado}><X /> Descartar</Button>
        </div>
      )}
    </li>
  );
}

interface Relatorio { id: number; texto: string; sugeridos: number; criado_em: string }

/** Gestor: a IA interna analisa leads e conversas, escreve o relatório e sugere follow-ups (toda semana ou agora). */
export function Gestor() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "atendimento", "relatorios"], queryFn: () => pedir<{ relatorios: Relatorio[] }>("/relatorios") });
  const rodar = useMutation({
    mutationFn: () => pedir<Relatorio>("/gestor", "POST"),
    onSuccess: (r) => { toast.success(`Análise pronta: ${r.sugeridos} follow-ups sugeridos.`); qc.invalidateQueries({ queryKey: ["admin", "atendimento"] }); },
    onError: (e) => toast.error((e as Error).message),
  });
  const [aberto, setAberto] = useState<number | null>(null);
  const lista = q.data?.relatorios ?? [];
  const atual = lista.find((r) => r.id === aberto) ?? lista[0];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-borda bg-superficie p-4">
        <div className="min-w-0">
          <h2 className="font-medium">Gestor de relacionamento</h2>
          <p className="text-sm text-texto-2">Toda semana a IA lê os contatos dos últimos 30 dias, mostra o funil, aponta riscos e sugere follow-ups com a mensagem pronta para aprovar.</p>
        </div>
        <Button variante="primario" onClick={() => rodar.mutate()} disabled={rodar.isPending}>{rodar.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} Analisar agora</Button>
      </div>
      {q.isLoading ? <Esqueleto className="h-64" /> : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
        : !atual ? <EstadoVazio icone={Sparkles} titulo="Nenhuma análise ainda">Clique em Analisar agora ou espere a análise semanal automática.</EstadoVazio>
        : (
          <div className="grid items-start gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
            <ul className="space-y-1">{lista.map((r) => (
              <li key={r.id}><button type="button" onClick={() => setAberto(r.id)}
                className={`w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-superficie-2 ${r.id === atual.id ? "bg-primaria/10 font-medium" : ""}`}>
                {formatarDataHora(r.criado_em)}<span className="block text-xs text-texto-2">{r.sugeridos} follow-ups sugeridos</span></button></li>))}</ul>
            <article className="whitespace-pre-wrap rounded-2xl border border-borda bg-superficie p-5 text-sm leading-relaxed">{atual.texto}</article>
          </div>
        )}
    </div>
  );
}
