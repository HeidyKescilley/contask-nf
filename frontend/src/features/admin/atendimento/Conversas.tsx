import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Ban, Bot, Brain, Download, Hand, Loader2, MessageSquareDashed, RotateCcw, Search, Send, UserRound, Users,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { formatarDataHora, formatarFone } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { Anexar } from "./Anexar";
import { ETAPAS, ORIGEM_FOLLOWUP, PERFIS, TIPOS, pedir, type Contato, type Followup, type Mensagem, type Uso } from "./tipos";

type Filtro = "todos" | "humano" | "clientes" | "teste" | "leads" | "optout";
const FILTROS: { id: Filtro; rotulo: string }[] = [
  { id: "todos", rotulo: "Todas" }, { id: "humano", rotulo: "Esperando humano" }, { id: "clientes", rotulo: "Clientes" },
  { id: "teste", rotulo: "Em teste" }, { id: "leads", rotulo: "Leads" }, { id: "optout", rotulo: "Saíram" },
];
const CHAVE = ["admin", "atendimento", "contatos"];

const nomeDe = (c: Contato) => c.nome || c.nome_whatsapp || formatarFone(c.telefone);
const hora = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) : "");

export function SeloTipo({ c }: { c: Pick<Contato, "tipo"> }) {
  return c.tipo === "cliente" ? <Selo tom="ok" icone={UserRound}>Cliente</Selo>
    : c.tipo === "teste" ? <Selo tom="destaque" icone={UserRound}>Em teste</Selo>
    : <Selo tom="neutro" icone={UserRound}>Lead</Selo>;
}

function SeloAtendente({ c }: { c: Contato }) {
  if (c.precisa_humano) return <Selo tom="alerta" icone={Hand}>Esperando humano</Selo>;
  if (c.pausada_ate) return <Selo tom="neutro" icone={Users}>Com a equipe até {hora(c.pausada_ate)}</Selo>;
  return <Selo tom="ok" icone={Bot}>Luiza</Selo>;
}

export function Conversas() {
  const [params, setParams] = useSearchParams();
  const filtro = (FILTROS.find((f) => f.id === params.get("filtro"))?.id ?? "todos") as Filtro;
  const aberto = Number(params.get("contato")) || null;
  const [busca, setBusca] = useState("");
  const [termo, setTermo] = useState("");
  useEffect(() => { const t = setTimeout(() => setTermo(busca.trim()), 300); return () => clearTimeout(t); }, [busca]);
  const lista = useQuery({
    queryKey: [...CHAVE, filtro, termo], refetchInterval: 10_000,
    queryFn: () => pedir<{ contatos: Contato[] }>(`/contatos?filtro=${filtro}&busca=${encodeURIComponent(termo)}`),
  });
  const mudar = (chave: string, valor: string | null) => setParams((p) => {
    const n = new URLSearchParams(p); if (valor) n.set(chave, valor); else n.delete(chave); return n;
  }, { replace: true });

  return (
    <div className="grid items-start gap-4 xl:grid-cols-[22rem_minmax(0,1fr)]">
      <section className={cn("min-w-0 rounded-2xl border border-borda bg-superficie", aberto && "max-xl:hidden")}>
        <div className="space-y-3 border-b border-borda p-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
            <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Nome, empresa ou telefone" aria-label="Buscar conversa" className="pl-9" />
          </div>
          <div role="group" aria-label="Filtrar conversas" className="flex flex-wrap gap-1.5">
            {FILTROS.map((f) => (
              <button key={f.id} type="button" aria-pressed={filtro === f.id} onClick={() => mudar("filtro", f.id === "todos" ? null : f.id)}
                className={cn("botao h-8 rounded-lg border px-2.5 text-[13px] font-medium",
                  filtro === f.id ? "border-primaria bg-primaria text-primaria-texto" : "border-borda text-texto-2 hover:border-borda-forte hover:text-texto")}>
                {f.rotulo}
              </button>
            ))}
          </div>
        </div>
        {lista.isLoading ? <div className="space-y-2 p-3">{[0, 1, 2, 3].map((i) => <Esqueleto key={i} className="h-14" />)}</div>
          : lista.isError ? <div className="p-3"><EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} /></div>
          : !lista.data?.contatos.length ? (
            <div className="p-3"><EstadoVazio icone={MessageSquareDashed} titulo="Nenhuma conversa aqui">
              {filtro === "todos" && !termo ? "Quando alguém chamar no WhatsApp do Contask, a conversa aparece aqui." : "Nada com esse filtro."}
            </EstadoVazio></div>
          ) : (
            <ul className="max-h-[70vh] divide-y divide-borda overflow-y-auto">
              {lista.data.contatos.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => mudar("contato", String(c.id))} aria-current={aberto === c.id ? "true" : undefined}
                    className={cn("flex w-full min-w-0 flex-col gap-1 px-3 py-2.5 text-left transition-colors hover:bg-superficie-2",
                      aberto === c.id && "bg-primaria/5")}>
                    <span className="flex min-w-0 items-center justify-between gap-2">
                      <span className="truncate font-medium">{nomeDe(c)}</span>
                      <span className="shrink-0 text-xs text-texto-2">{c.ultima ? formatarDataHora(c.ultima.em) : ""}</span>
                    </span>
                    <span className="truncate text-xs text-texto-2">
                      {c.ultima ? `${c.ultima.direcao === "entrada" ? "" : c.ultima.autor === "luiza" ? "Luiza: " : c.ultima.autor === "humano" ? "Equipe: " : "Contask: "}${c.ultima.texto}` : c.empresa || formatarFone(c.telefone)}
                    </span>
                    <span className="flex flex-wrap gap-1.5"><SeloTipo c={c} />{(c.precisa_humano || c.pausada_ate) && <SeloAtendente c={c} />}{c.optout && <Selo tom="neutro" icone={Ban}>Saiu</Selo>}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
      </section>
      {aberto ? <Conversa id={aberto} fechar={() => mudar("contato", null)} />
        : <div className="max-xl:hidden"><EstadoVazio icone={MessageSquareDashed} titulo="Escolha uma conversa">A conversa abre aqui, com o histórico completo e os dados do contato.</EstadoVazio></div>}
    </div>
  );
}

interface Detalhe { contato: Contato; uso: Uso | null; mensagens: Mensagem[]; followups: Followup[]; acoes: { ferramenta: string; resultado: string; em: string }[] }

function Conversa({ id, fechar }: { id: number; fechar: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [...CHAVE, "um", id], queryFn: () => pedir<Detalhe>(`/contatos/${id}`), refetchInterval: 5000 });
  const [texto, setTexto] = useState("");
  const fim = useRef<HTMLDivElement>(null);
  const n = q.data?.mensagens.length ?? 0;
  useEffect(() => { fim.current?.scrollIntoView({ block: "end" }); }, [n]);
  const atualizar = () => { qc.invalidateQueries({ queryKey: CHAVE }); qc.invalidateQueries({ queryKey: ["admin", "atendimento", "painel"] }); };
  const acao = useMutation({
    mutationFn: (caminho: string) => pedir<unknown>(`/contatos/${id}/${caminho}`, "POST"),
    onSuccess: (r, caminho) => {
      atualizar();
      if (caminho === "historico") toast.success(`${(r as { importadas: number }).importadas} mensagens trazidas do WhatsApp.`);
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const enviar = useMutation({
    mutationFn: () => pedir<Mensagem>(`/contatos/${id}/mensagens`, "POST", { texto }),
    onSuccess: () => { setTexto(""); atualizar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const submeter = (ev: FormEvent) => { ev.preventDefault(); if (texto.trim()) enviar.mutate(); };

  if (q.isLoading) return <Esqueleto className="h-[70vh]" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  const { contato: c, mensagens, followups, acoes } = q.data!;
  return (
    <section className="flex min-w-0 flex-col rounded-2xl border border-borda bg-superficie">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-borda p-3">
        <div className="flex min-w-0 items-start gap-2">
          <Button variante="fantasma" tamanho="icone" onClick={fechar} aria-label="Voltar para a lista" className="xl:hidden"><ArrowLeft /></Button>
          <div className="min-w-0">
            <h2 className="truncate font-medium">{nomeDe(c)}{c.empresa && <span className="font-normal text-texto-2"> · {c.empresa}</span>}</h2>
            <p className="text-xs text-texto-2">{formatarFone(c.telefone)}{c.conta && <> · conta {c.conta.nome}</>}</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5"><SeloTipo c={c} /><SeloAtendente c={c} />{c.optout && <Selo tom="neutro" icone={Ban}>Não recebe mensagens ativas</Selo>}</div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {c.precisa_humano || c.pausada_ate ? (
            <Button tamanho="pequeno" onClick={() => acao.mutate("devolver?responder_agora=true")} disabled={acao.isPending}><RotateCcw /> Devolver para a Luiza</Button>
          ) : (
            <Button tamanho="pequeno" onClick={() => acao.mutate("assumir")} disabled={acao.isPending}><Hand /> Assumir a conversa</Button>
          )}
          <Button tamanho="pequeno" variante="fantasma" onClick={() => acao.mutate("historico")} disabled={acao.isPending}><Download /> Trazer histórico</Button>
        </div>
      </header>
      {c.precisa_humano && c.motivo_humano && <div className="border-b border-borda p-3"><Aviso tom="alerta"><b>A Luiza pediu ajuda:</b> {c.motivo_humano}</Aviso></div>}

      <div className="max-h-[55vh] min-h-64 space-y-2 overflow-y-auto bg-fundo/40 p-3" aria-live="polite">
        {mensagens.length === 0 && <p className="py-10 text-center text-sm text-texto-2">Sem mensagens ainda.</p>}
        {mensagens.map((m) => <Balao key={m.id} m={m} />)}
        <div ref={fim} />
      </div>

      <form onSubmit={submeter} className="flex items-end gap-2 border-t border-borda p-3">
        <Anexar contatoId={id} legenda={texto} aoEnviar={() => { setTexto(""); atualizar(); }} />
        <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={2} maxLength={4000}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (texto.trim()) enviar.mutate(); } }}
          placeholder="Responder como equipe (a Luiza pausa nesta conversa)" aria-label="Mensagem" className={cn(estiloTexto, "min-h-11 flex-1 resize-none")} />
        <Button type="submit" variante="primario" disabled={enviar.isPending || !texto.trim()} aria-label="Enviar">
          {enviar.isPending ? <Loader2 className="animate-spin" /> : <Send />}<span className="max-sm:hidden">Enviar</span>
        </Button>
      </form>

      <DadosContato c={c} uso={q.data?.uso ?? null} followups={followups} acoes={acoes} aoSalvar={atualizar} />
    </section>
  );
}

function Balao({ m }: { m: Mensagem }) {
  const meu = m.direcao === "saida";
  const quem = m.autor === "luiza" ? "Luiza" : m.autor === "humano" ? "Equipe" : m.autor === "sistema" ? `Contask (${m.origem})` : null;
  return (
    <div className={cn("flex", meu ? "justify-end" : "justify-start")}>
      <div className={cn("max-w-[85%] rounded-2xl px-3 py-2 text-sm",
        meu ? "rounded-br-md bg-primaria/10" : "rounded-bl-md border border-borda bg-superficie",
        m.autor === "humano" && "bg-destaque-suave", m.erro && "border border-cancelada/40")}>
        {quem && <p className="mb-0.5 text-[11px] font-bold text-texto-2">{quem}</p>}
        <p className="whitespace-pre-wrap break-words">{m.texto}</p>
        <p className="mt-1 text-right text-[11px] text-texto-2">{formatarDataHora(m.criado_em)}</p>
        {m.erro && <p className="mt-1 text-xs text-cancelada">Não saiu: {m.erro}</p>}
      </div>
    </div>
  );
}

const inicial = (c: Contato) => ({
  nome: c.nome ?? "", empresa: c.empresa ?? "", email: c.email ?? "", etapa: c.etapa, observacoes: c.observacoes ?? "",
  resumo: c.resumo ?? "", memoria: c.memoria ?? "", optout: c.optout, perfil: c.qualificacao.perfil ?? "", porte: c.qualificacao.porte ?? "",
  rotina: c.qualificacao.rotina ?? "", volume_mes: c.qualificacao.volume_mes == null ? "" : String(c.qualificacao.volume_mes),
  dor: c.qualificacao.dor ?? "", municipio: c.qualificacao.municipio ?? "", como_conheceu: c.qualificacao.como_conheceu ?? "",
  motivo_perda: c.motivo_perda ?? "",
});

function DadosContato({ c, uso, followups, acoes, aoSalvar }: { c: Contato; uso: Uso | null; followups: Followup[]; acoes: Detalhe["acoes"]; aoSalvar: () => void }) {
  const [f, setF] = useState(() => inicial(c));
  useEffect(() => { setF(inicial(c)); }, [c.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const salvar = useMutation({
    mutationFn: () => pedir(`/contatos/${c.id}`, "PUT", {
      ...f, perfil: f.perfil || null, volume_mes: f.volume_mes === "" ? null : Number(f.volume_mes) }),
    onSuccess: () => { toast.success("Contato salvo."); aoSalvar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const lembrar = useMutation({
    mutationFn: (refazer: boolean) => pedir<{ atualizada: boolean; contato: Contato }>(`/contatos/${c.id}/memoria${refazer ? "?refazer=true" : ""}`, "POST"),
    onSuccess: (r) => {
      setF((x) => ({ ...x, memoria: r.contato.memoria ?? "" }));
      toast.success(r.atualizada ? "Memória atualizada." : "Nenhuma mensagem nova para resumir.");
      aoSalvar();
    },
    onError: (e) => toast.error((e as Error).message),
  });
  return (
    <details className="group border-t border-borda">
      <summary className="cursor-pointer select-none px-3 py-3 text-sm font-medium">Dados do contato, follow-ups e ações da Luiza</summary>
      <div className="grid gap-4 p-3 pt-0 lg:grid-cols-2">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo rotulo="Nome">{(p) => <Input {...p} value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} />}</Campo>
            <Campo rotulo="Empresa">{(p) => <Input {...p} value={f.empresa} onChange={(e) => setF({ ...f, empresa: e.target.value })} />}</Campo>
            <Campo rotulo="E-mail">{(p) => <Input {...p} type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />}</Campo>
            <Campo rotulo="Etapa">{(p) => <Select {...p} value={f.etapa} onChange={(e) => setF({ ...f, etapa: e.target.value })}>
              {Object.entries(ETAPAS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Campo>
          </div>
          <fieldset className="space-y-3 rounded-lg border border-borda p-3">
            <legend className="px-1 text-xs font-bold text-texto-2">Qualificação (playbook)</legend>
            <div className="grid gap-3 sm:grid-cols-2">
              <Campo rotulo="Perfil">{(p) => <Select {...p} value={f.perfil} onChange={(e) => setF({ ...f, perfil: e.target.value })}>
                <option value="">Não informado</option>
                {Object.entries(PERFIS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Campo>
              <Campo rotulo="Porte" ajuda="Regime ou nº de clientes do escritório">{(p) => <Input {...p} value={f.porte} maxLength={120} onChange={(e) => setF({ ...f, porte: e.target.value })} />}</Campo>
              <Campo rotulo="Notas por mês">{(p) => <Input {...p} inputMode="numeric" value={f.volume_mes} onChange={(e) => setF({ ...f, volume_mes: e.target.value.replace(/\D/g, "") })} />}</Campo>
              <Campo rotulo="Município">{(p) => <Input {...p} value={f.municipio} maxLength={120} onChange={(e) => setF({ ...f, municipio: e.target.value })} />}</Campo>
              <Campo rotulo="Como conheceu">{(p) => <Input {...p} value={f.como_conheceu} maxLength={120} onChange={(e) => setF({ ...f, como_conheceu: e.target.value })} />}</Campo>
              <Campo rotulo="Motivo da perda">{(p) => <Input {...p} value={f.motivo_perda} maxLength={200} onChange={(e) => setF({ ...f, motivo_perda: e.target.value })} />}</Campo>
            </div>
            <Campo rotulo="Rotina atual">{(p) => <Input {...p} value={f.rotina} maxLength={300} onChange={(e) => setF({ ...f, rotina: e.target.value })} />}</Campo>
            <Campo rotulo="Dor principal">{(p) => <Input {...p} value={f.dor} maxLength={300} onChange={(e) => setF({ ...f, dor: e.target.value })} />}</Campo>
          </fieldset>
          <Campo rotulo="Anotações para a Luiza" ajuda="Ela lê isto antes de responder (ex.: combinado com o cliente).">
            {(p) => <textarea {...p} className={estiloTexto} value={f.resumo} onChange={(e) => setF({ ...f, resumo: e.target.value })} maxLength={4000} />}</Campo>
          <div className="space-y-2 rounded-lg border border-borda p-3">
            <Campo rotulo="Memória das conversas" ajuda={<>Resumo automático das conversas anteriores, que a Luiza lê antes de responder. Atualiza quando a conversa fica 30 minutos parada. Pode corrigir ou apagar.{c.memoria_em && <> Última atualização: {formatarDataHora(c.memoria_em)}.</>}</>}>
              {(p) => <textarea {...p} className={cn(estiloTexto, "min-h-40")} value={f.memoria} placeholder="Ainda não há memória deste contato." onChange={(e) => setF({ ...f, memoria: e.target.value })} maxLength={4000} />}</Campo>
            <div className="flex flex-wrap gap-2">
              <Button type="button" variante="secundario" tamanho="pequeno" disabled={lembrar.isPending} onClick={() => lembrar.mutate(false)}>
                {lembrar.isPending ? <Loader2 className="animate-spin" /> : <Brain />}Atualizar agora</Button>
              <Button type="button" variante="fantasma" tamanho="pequeno" disabled={lembrar.isPending} onClick={() => lembrar.mutate(true)}>
                <RotateCcw />Refazer do começo</Button>
            </div>
          </div>
          <Campo rotulo="Observações internas">{(p) => <textarea {...p} className={estiloTexto} value={f.observacoes} onChange={(e) => setF({ ...f, observacoes: e.target.value })} maxLength={4000} />}</Campo>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-destaque" checked={f.optout} onChange={(e) => setF({ ...f, optout: e.target.checked })} />Não mandar mensagens ativas (comunicados, follow-ups e ofertas)</label>
          <Button type="submit" variante="primario" tamanho="pequeno" disabled={salvar.isPending}>{salvar.isPending && <Loader2 className="animate-spin" />}Salvar contato</Button>
        </form>
        <div className="space-y-4 text-sm">
          {uso && (
            <div className="rounded-lg border border-borda p-3">
              <h3 className="mb-1 font-medium">Uso da conta (monitoramento)</h3>
              <p className="text-texto-2">{uso.resumo}.</p>
              <p className="mt-1"><span className="text-texto-2">Próximo passo:</span> {uso.proximo_passo}</p>
            </div>
          )}
          <div>
            <h3 className="mb-2 font-medium">Follow-ups</h3>
            {followups.length === 0 ? <p className="text-texto-2">Nenhum.</p> : (
              <ul className="space-y-2">{followups.map((x) => (
                <li key={x.id} className="rounded-lg bg-superficie-2 p-2">
                  <p className="text-xs text-texto-2">{formatarDataHora(x.quando)} · {ORIGEM_FOLLOWUP[x.origem] ?? x.origem} · {x.situacao}</p>
                  <p className="whitespace-pre-wrap">{x.texto}</p>
                </li>))}</ul>
            )}
          </div>
          <div>
            <h3 className="mb-2 font-medium">O que a Luiza fez</h3>
            {acoes.length === 0 ? <p className="text-texto-2">Nada ainda.</p> : (
              <ul className="space-y-1">{acoes.map((a, i) => (
                <li key={i} className="text-xs"><span className="text-texto-2">{formatarDataHora(a.em)}</span> · <b>{a.ferramenta}</b>: {a.resultado}</li>))}</ul>
            )}
          </div>
          <p className="text-xs text-texto-2">Tipo: {TIPOS[c.tipo]} · origem: {c.origem} · desde {formatarDataHora(c.criado_em)}</p>
        </div>
      </div>
    </details>
  );
}
