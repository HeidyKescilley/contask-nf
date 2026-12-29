import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CalendarClock, Loader2, Pencil, Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, estiloTexto } from "@/components/ui/campos";
import { formatarDataHora, formatarFone } from "@/lib/formato";
import { ORIGEM_FOLLOWUP, pedir, type Followup, type Painel } from "./tipos";

type Filtro = "abertos" | "enviados" | "todos";
const SITUACAO: Record<string, { rotulo: string; tom: "ok" | "alerta" | "neutro" | "destaque" }> = {
  sugerido: { rotulo: "Para aprovar", tom: "destaque" }, agendado: { rotulo: "Agendado", tom: "neutro" },
  na_fila: { rotulo: "Na fila de envio", tom: "neutro" }, enviado: { rotulo: "Enviado", tom: "ok" },
  descartado: { rotulo: "Descartado", tom: "neutro" },
};

interface EstadoSugestoes { rodando: boolean; total: number; feitos: number; criados: number; pulados: number; erros: number; erro: string | null; terminado_em: string | null }

export function Followups() {
  const qc = useQueryClient();
  const [filtro, setFiltro] = useState<Filtro>("abertos");
  const [marcados, setMarcados] = useState<Set<number>>(new Set());
  const q = useQuery({ queryKey: ["admin", "atendimento", "followups", filtro], queryFn: () => pedir<{ followups: Followup[] }>(`/followups?situacao=${filtro}`) });
  const atualizar = () => { qc.invalidateQueries({ queryKey: ["admin", "atendimento"] }); };
  const acao = useMutation({
    mutationFn: ({ id, o }: { id: number; o: "aprovar" | "descartar" }) => pedir(`/followups/${id}/${o}`, "POST"),
    onSuccess: (_r, v) => { toast.success(v.o === "aprovar" ? "Aprovado: sai no horário de envio." : "Descartado."); atualizar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const lote = useMutation({
    mutationFn: (o: "aprovar" | "descartar") => pedir<{ feitos: number }>("/followups/lote", "POST", { ids: [...marcados], acao: o }),
    onSuccess: (r, o) => {
      toast.success(o === "aprovar" ? `${r.feitos} aprovado(s): saem um por vez, no horário de envio.` : `${r.feitos} descartado(s).`);
      setMarcados(new Set()); atualizar();
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const painel = useQuery({ queryKey: ["admin", "atendimento", "painel"], queryFn: () => pedir<Painel>("/painel") });
  const envio = painel.data?.envio;
  const fila = painel.data?.fila ?? 0;
  const lista = q.data?.followups ?? [];
  const paraAprovar = lista.filter((f) => f.situacao === "sugerido");
  const todos = paraAprovar.length > 0 && paraAprovar.every((f) => marcados.has(f.id));
  const marcar = (id: number, sim: boolean) => setMarcados((m) => { const n = new Set(m); if (sim) n.add(id); else n.delete(id); return n; });
  return (
    <div className="space-y-4">
      <SugestoesIA aoTerminar={atualizar} />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmentado rotulo="Filtrar follow-ups" valor={filtro} aoTrocar={(f) => { setFiltro(f); setMarcados(new Set()); }}
          itens={[{ id: "abertos", rotulo: "Abertos" }, { id: "enviados", rotulo: "Enviados" }, { id: "todos", rotulo: "Todos" }]} />
        <p className="text-xs text-texto-2">Saem pela fila, um por vez, só no horário configurado. Quem responde antes tem a retomada cancelada.</p>
      </div>
      {envio && !envio.no_horario && fila > 0 && (
        <Aviso tom="info">
          Fora do horário de envio ({envio.hora_inicio}h às {envio.hora_fim}h{envio.so_dias_uteis ? ", dias úteis" : ""}).
          {" "}{fila === 1 ? "A mensagem da fila sai" : `As ${fila} mensagens da fila saem uma por vez`} a partir de{" "}
          {formatarDataHora(envio.proximo)}. O horário muda em Luiza &gt; Follow-ups e prospecção.
        </Aviso>
      )}
      {paraAprovar.length > 0 && (
        <div className="sticky top-2 z-10 flex flex-wrap items-center gap-3 rounded-2xl border border-borda bg-superficie p-3 shadow-sm">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4 accent-destaque" checked={todos}
              onChange={(e) => setMarcados(e.target.checked ? new Set(paraAprovar.map((f) => f.id)) : new Set())} />
            Selecionar todos para aprovar ({paraAprovar.length})
          </label>
          <span className="text-sm text-texto-2">{marcados.size} selecionado(s)</span>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button tamanho="pequeno" variante="primario" disabled={!marcados.size || lote.isPending} onClick={() => lote.mutate("aprovar")}>
              {lote.isPending ? <Loader2 className="animate-spin" /> : <Check />} Aprovar selecionados
            </Button>
            <Button tamanho="pequeno" variante="fantasma" disabled={!marcados.size || lote.isPending} onClick={() => lote.mutate("descartar")}><X /> Descartar selecionados</Button>
          </div>
        </div>
      )}
      {q.isLoading ? <Esqueleto className="h-48" /> : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
        : lista.length === 0 ? <EstadoVazio icone={CalendarClock} titulo="Nenhum follow-up aqui">Clique em Atualizar sugestões com IA: ela lê o uso de cada conta e escreve as mensagens para você aprovar.</EstadoVazio>
        : (
          <ul className="space-y-3">{lista.map((f) => <ItemFollowup key={f.id} f={f} aoAgir={(o) => acao.mutate({ id: f.id, o })} ocupado={acao.isPending} aoSalvar={atualizar}
            marcado={marcados.has(f.id)} aoMarcar={f.situacao === "sugerido" ? (sim) => marcar(f.id, sim) : undefined} />)}</ul>
        )}
    </div>
  );
}

/** Botão da IA: lê o uso de cada conta (funções usadas, paradas e que combinam) e escreve sugestões personalizadas. */
function SugestoesIA({ aoTerminar }: { aoTerminar: () => void }) {
  const qc = useQueryClient();
  const [acompanhando, setAcompanhando] = useState(false);
  const est = useQuery({
    queryKey: ["admin", "atendimento", "sugestoes-ia"], queryFn: () => pedir<EstadoSugestoes>("/followups/sugestoes-ia"),
    refetchInterval: (qq) => (qq.state.data?.rodando || acompanhando ? 2500 : false),
  });
  const e = est.data;
  useEffect(() => {
    if (acompanhando && e && !e.rodando && e.terminado_em) {
      setAcompanhando(false);
      if (e.erro && !e.criados) toast.error(e.erro);
      else toast.success(`${e.criados} sugestão(ões) nova(s) para aprovar${e.pulados ? `; ${e.pulados} contato(s) sem motivo para mensagem agora` : ""}.`);
      aoTerminar();
    }
  }, [acompanhando, e, aoTerminar]);
  const iniciar = useMutation({
    mutationFn: () => pedir<EstadoSugestoes>("/followups/sugestoes-ia", "POST"),
    onSuccess: (r) => { setAcompanhando(true); qc.setQueryData(["admin", "atendimento", "sugestoes-ia"], r); },
    onError: (err) => toast.error((err as Error).message),
  });
  const rodando = Boolean(e?.rodando) || iniciar.isPending;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-borda bg-superficie p-4">
      <div className="min-w-0 max-w-2xl">
        <h2 className="font-medium">Sugestões personalizadas</h2>
        <p className="text-sm text-texto-2">
          A IA do atendimento lê o uso de cada conta (o que usa, o que deixou de usar e o que combina com ela), os testes em andamento e os testes antigos que ficaram sem contato, e escreve uma mensagem para cada pessoa. Nada sai sem a sua aprovação.
        </p>
        {rodando && e && <p className="mt-2 text-sm text-destaque" role="status">Lendo {e.feitos} de {e.total || "…"} contatos · {e.criados} sugestão(ões) até agora</p>}
      </div>
      <Button variante="primario" onClick={() => iniciar.mutate()} disabled={rodando}>
        {rodando ? <Loader2 className="animate-spin" /> : <Sparkles />} Atualizar sugestões com IA
      </Button>
    </div>
  );
}

function ItemFollowup({ f, aoAgir, ocupado, aoSalvar, marcado, aoMarcar }: { f: Followup; aoAgir: (o: "aprovar" | "descartar") => void; ocupado: boolean; aoSalvar: () => void; marcado: boolean; aoMarcar?: (sim: boolean) => void }) {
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
        <div className="flex min-w-0 items-start gap-3">
          {aoMarcar && <input type="checkbox" className="mt-1 size-4 shrink-0 accent-destaque" checked={marcado} onChange={(e) => aoMarcar(e.target.checked)} aria-label={`Selecionar o follow-up de ${f.contato || "contato"}`} />}
        <div className="min-w-0">
          <button type="button" className="font-medium hover:underline" onClick={() => setParams({ aba: "conversas", contato: String(f.contato_id) })}>
            {f.contato || "Contato"}
          </button>
          <p className="text-xs text-texto-2">{f.telefone && formatarFone(f.telefone)} · {ORIGEM_FOLLOWUP[f.origem] ?? f.origem} · {f.situacao === "enviado" ? `enviado ${formatarDataHora(f.enviado_em)}` : `para ${formatarDataHora(f.quando)}`}</p>
          {f.motivo && <p className="mt-1 text-xs text-texto-2">Motivo: {f.motivo}</p>}
        </div>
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
