import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle, BellRing, CalendarCheck, CalendarDays, CalendarPlus, Check, ChevronLeft, ChevronRight, Copy, Flag, Loader2,
  Megaphone, RefreshCw, type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso } from "@/components/ui/campos";
import { confirmar } from "@/components/confirmar";
import { cn } from "@/lib/utils";
import { pedir, type Evento, type LinhaFunil } from "./tipos";

const DIAS = 14;
const TIPO: Record<Evento["tipo"], { rotulo: string; tom: "ok" | "alerta" | "erro" | "neutro" | "destaque"; icone: LucideIcon }> = {
  followup: { rotulo: "Follow-up", tom: "destaque", icone: BellRing },
  combinado: { rotulo: "Retorno combinado", tom: "ok", icone: CalendarCheck },
  marco: { rotulo: "Marco do teste", tom: "neutro", icone: Flag },
  comunicado: { rotulo: "Comunicado", tom: "neutro", icone: Megaphone },
  humano: { rotulo: "Esperando humano", tom: "erro", icone: AlertTriangle },
};
const SITUACAO: Record<string, string> = {
  sugerido: "para aprovar", agendado: "agendado", na_fila: "na fila", enviado: "enviado", previsto: "previsto", aberto: "aberto",
};

const hojeISO = () => new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });
const somarDias = (iso: string, n: number) => {
  const d = new Date(`${iso}T12:00:00-03:00`);
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });
};
const diaDe = (e: Evento) => (e.dia_inteiro ? e.inicio.slice(0, 10)
  : new Date(e.inicio).toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" }));
const rotuloDia = (iso: string) => new Date(`${iso}T12:00:00-03:00`).toLocaleDateString("pt-BR",
  { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric", timeZone: "America/Sao_Paulo" });
const hora = (e: Evento) => (e.dia_inteiro ? "Dia todo"
  : new Date(e.inicio).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" }));

/** Agenda do atendimento: follow-ups, retornos combinados, marcos do teste, comunicados e conversas esperando humano. */
export function Agenda() {
  const [, setParams] = useSearchParams();
  const [de, setDe] = useState(hojeISO);
  const q = useQuery({
    queryKey: ["admin", "atendimento", "agenda", de],
    queryFn: () => pedir<{ eventos: Evento[]; link_criado: boolean }>(`/agenda?de=${de}T12:00:00-03:00&dias=${DIAS}`),
  });
  const abrir = (id: number) => setParams({ aba: "conversas", contato: String(id) });
  const porDia = new Map<string, Evento[]>();
  for (const e of q.data?.eventos ?? []) porDia.set(diaDe(e), [...(porDia.get(diaDe(e)) ?? []), e]);
  const ate = somarDias(de, DIAS - 1);
  const fmt = (iso: string) => iso.split("-").reverse().join("/");

  return (
    <div className="space-y-5">
      <LinkCalendario jaCriado={!!q.data?.link_criado} />
      <section className="rounded-xl border border-borda bg-superficie">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-borda p-3">
          <h2 className="flex items-center gap-2 font-medium"><CalendarDays className="size-4 text-texto-2" aria-hidden /> {fmt(de)} a {fmt(ate)}</h2>
          <div className="flex gap-1">
            <Button tamanho="icone" variante="fantasma" aria-label="Período anterior" onClick={() => setDe(somarDias(de, -DIAS))}><ChevronLeft /></Button>
            <Button tamanho="pequeno" variante="secundario" onClick={() => setDe(hojeISO())}>Hoje</Button>
            <Button tamanho="icone" variante="fantasma" aria-label="Próximo período" onClick={() => setDe(somarDias(de, DIAS))}><ChevronRight /></Button>
          </div>
        </header>
        {q.isLoading && <div className="space-y-2 p-3"><Esqueleto className="h-14 w-full" /><Esqueleto className="h-14 w-full" /></div>}
        {q.isError && <div className="p-3"><EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} /></div>}
        {q.data && q.data.eventos.length === 0 && (
          <div className="p-3"><EstadoVazio icone={CalendarDays} titulo="Nada na agenda neste período">
            Os follow-ups, os retornos combinados com os contatos e os marcos do teste grátis aparecem aqui.</EstadoVazio></div>
        )}
        {q.data && q.data.eventos.length > 0 && (
          <ol className="divide-y divide-borda">
            {[...porDia.entries()].map(([dia, evs]) => (
              <li key={dia} className="p-3">
                <h3 className={cn("mb-2 text-sm font-bold capitalize", dia === hojeISO() ? "text-destaque" : "text-texto-2")}>
                  {rotuloDia(dia)}{dia === hojeISO() && " · hoje"}
                </h3>
                <ul className="space-y-2">
                  {evs.map((e) => (
                    <li key={e.id}>
                      <button type="button" disabled={!e.contato_id} onClick={() => e.contato_id && abrir(e.contato_id)}
                        className="flex w-full min-w-0 gap-3 rounded-lg border border-borda p-2.5 text-left transition-colors enabled:hover:border-borda-forte disabled:cursor-default">
                        <span className="w-16 shrink-0 text-sm tabular-nums text-texto-2">{hora(e)}</span>
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-center gap-1.5">
                            <span className="font-medium">{e.titulo}</span>
                            <Selo tom={TIPO[e.tipo].tom} icone={TIPO[e.tipo].icone}>{TIPO[e.tipo].rotulo}</Selo>
                            <span className="text-xs text-texto-2">{SITUACAO[e.situacao] ?? e.situacao}</span>
                          </span>
                          {e.detalhe && <span className="mt-0.5 line-clamp-2 block whitespace-pre-line text-sm text-texto-2">{e.detalhe}</span>}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}

function LinkCalendario({ jaCriado }: { jaCriado: boolean }) {
  const [url, setUrl] = useState<string | null>(null);
  const [copiado, setCopiado] = useState(false);
  const link = useMutation({
    mutationFn: (novo: boolean) => pedir<{ url: string }>(`/agenda/link${novo ? "?novo=true" : ""}`, "POST"),
    onSuccess: (r, novo) => { setUrl(r.url); setCopiado(false); if (novo) toast.success("Link trocado. O link antigo parou de funcionar."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const copiar = async () => {
    if (!url) return;
    await navigator.clipboard.writeText(url);
    setCopiado(true);
    toast.success("Link copiado.");
  };
  const trocar = async () => {
    if (await confirmar({ titulo: "Trocar o link da agenda?", mensagem: "O link antigo para de funcionar: quem assinou precisa assinar o novo.", acao: "Trocar o link" }))
      link.mutate(true);
  };
  return (
    <section className="rounded-xl border border-borda bg-superficie p-4">
      <h2 className="flex items-center gap-2 font-medium"><CalendarPlus className="size-4 text-texto-2" aria-hidden /> Ver no Google Agenda ou no Outlook</h2>
      <p className="mt-1 text-sm text-texto-2">
        Assine o link da agenda e tudo o que está aqui aparece no seu calendário: no Google Agenda, em <b>Outras agendas &gt; + &gt; Do URL</b>;
        no Outlook, em <b>Adicionar calendário &gt; Assinar da Web</b>. O calendário atualiza sozinho (o Google pode levar algumas horas).
      </p>
      {url ? (
        <div className="mt-3 space-y-2">
          <div className="flex gap-2">
            <code className="min-w-0 flex-1 truncate rounded-md border border-borda bg-superficie-2 px-3 py-2 text-xs" title={url}>{url}</code>
            <Button tamanho="pequeno" variante="secundario" onClick={copiar}>{copiado ? <Check /> : <Copy />} Copiar</Button>
          </div>
          <Aviso tom="alerta">Quem tiver este link vê os nomes e os telefones da agenda. Não compartilhe fora da equipe.</Aviso>
        </div>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-2">
        {!url && <Button tamanho="pequeno" variante="primario" onClick={() => link.mutate(false)} disabled={link.isPending}>
          {link.isPending ? <Loader2 className="animate-spin" /> : <CalendarPlus />} {jaCriado ? "Mostrar o link" : "Criar o link"}
        </Button>}
        {(url || jaCriado) && <Button tamanho="pequeno" variante="fantasma" onClick={trocar} disabled={link.isPending}><RefreshCw /> Trocar o link</Button>}
      </div>
    </section>
  );
}

/** Funil do playbook nos últimos 30 dias, no total e por canal. */
export function Funil({ linhas }: { linhas: LinhaFunil[] }) {
  if (linhas.length === 0) return null;
  const pct = (v: number | null) => (v == null ? "–" : `${v}%`);
  return (
    <details className="mb-5 rounded-xl border border-borda bg-superficie">
      <summary className="cursor-pointer select-none p-3 text-sm font-medium">Funil dos últimos 30 dias, por canal</summary>
      <div className="overflow-x-auto px-3 pb-3">
        <table className="w-full min-w-[720px] text-sm">
          <thead className="text-left text-xs text-texto-2">
            <tr>
              <th className="py-1.5 pr-3 font-medium">Canal</th><th className="pr-3 font-medium">Contatos</th>
              <th className="pr-3 font-medium">Qualificação</th><th className="pr-3 font-medium">Aceite do teste</th>
              <th className="pr-3 font-medium">Cadastros</th><th className="pr-3 font-medium">Ativação</th>
              <th className="pr-3 font-medium">Teste → pago</th><th className="font-medium">Passou p/ humano</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {linhas.map((l) => (
              <tr key={l.canal} className={cn("border-t border-borda", l.canal === "total" && "font-bold")}>
                <td className="py-1.5 pr-3 capitalize">{l.canal}</td><td className="pr-3">{l.contatos}</td>
                <td className="pr-3">{pct(l.taxa_qualificacao)}</td><td className="pr-3">{pct(l.taxa_aceite)}</td>
                <td className="pr-3">{l.cadastros}</td><td className="pr-3">{pct(l.taxa_ativacao)}</td>
                <td className="pr-3">{pct(l.taxa_conversao)}</td><td>{pct(l.taxa_humano)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2 text-xs text-texto-2">Qualificação: qualificados ÷ quem respondeu. Aceite: convidados ÷ qualificados. Ativação: contas que emitiram a 1ª nota ou configuraram uma recorrência ÷ cadastros.</p>
      </div>
    </details>
  );
}
