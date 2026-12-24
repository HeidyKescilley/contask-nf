import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCircle2, KeyRound, Loader2, PlugZap, Trash2, XCircle } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";
import { cn } from "@/lib/utils";

interface Provedor {
  id: string; nome: string; aviso: string | null; tem_chave: boolean; final_chave: string | null;
  teste_ok: boolean | null; teste_msg: string | null; testado_em: string | null;
}
interface Limites { mensagens_minuto: number; mensagens_dia: number; tokens_mes_escritorio: number; caracteres_mensagem: number; ferramentas_mensagem: number }
interface Config {
  ligado: boolean; provedor: string | null; modelo: string | null; esforco: string | null;
  provedor_reserva: string | null; modelo_reserva: string | null; liberar_todos: boolean; liberar_teste: boolean;
  escritorios: { id: number; nome: string }[]; limites: Limites; precos: Record<string, [number, number]>;
  provedores: Provedor[]; instrucao: { versao: string; texto: string }; esforcos: string[];
}
interface Uso {
  dias: number;
  totais: { mensagens: number; tokens: number; custo: number; erros: number; notas: number; sem_preco: string[] };
  por_escritorio: { id: number; nome: string; mensagens: number; tokens: number; custo: number; notas: number }[];
}
interface EscritorioCurto { id: number; nome: string; situacao: string }

const CHAVE = ["admin", "assistente"];
const n = (v: number) => v.toLocaleString("pt-BR");
const usd = (v: number) => `US$ ${v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`;
const ROTULO_LIMITE: Record<keyof Limites, string> = {
  mensagens_minuto: "Mensagens por minuto (usuário)", mensagens_dia: "Mensagens por dia (usuário)",
  tokens_mes_escritorio: "Tokens por mês (escritório)", caracteres_mensagem: "Caracteres por mensagem",
  ferramentas_mensagem: "Ferramentas por mensagem",
};
const ESFORCO: Record<string, string> = { low: "Baixo", medium: "Médio", high: "Alto" };

/** Configuração do assistente de emissão: provedores, chaves (cifradas), modelos, liberação, limites e uso. */
export function AssistenteIA() {
  const sessao = useSessaoAdmin();
  const q = useQuery({ queryKey: CHAVE, queryFn: () => api<Config>("/api/admin/assistente"), enabled: !!sessao.data?.usuario });
  return (
    <>
      <Cabecalho titulo="Assistente IA" descricao="LLM do chat de emissão (fornecida pelo Contask). As chaves ficam cifradas e só o final aparece." />
      {q.isLoading || sessao.isLoading ? <Esqueleto className="h-96" />
        : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
        : q.data && (
          <div className="space-y-6">
            <Provedores cfg={q.data} />
            <Configuracao cfg={q.data} />
            <UsoAssistente />
            <section className="rounded-2xl border border-borda bg-superficie shadow-1 p-5">
              <h2 className="text-sm font-medium">Instrução do sistema <span className="font-normal text-texto-2">(versão {q.data.instrucao.versao}, só leitura)</span></h2>
              <p className="mt-1 text-xs text-texto-2">Fica no código e muda com teste. Mantém a IA só na emissão de notas, sem orientação tributária.</p>
              <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-superficie-2 p-3 text-xs">{q.data.instrucao.texto}</pre>
            </section>
          </div>
        )}
    </>
  );
}

function Provedores({ cfg }: { cfg: Config }) {
  return (
    <section className="rounded-2xl border border-borda bg-superficie shadow-1">
      <div className="border-b border-borda p-4">
        <h2 className="text-sm font-medium">Provedores</h2>
        <p className="mt-0.5 text-xs text-texto-2">Testar conexão lista os modelos da chave (não gasta tokens).</p>
      </div>
      <ul className="divide-y divide-borda">
        {cfg.provedores.map((p) => <LinhaProvedor key={p.id} p={p} />)}
      </ul>
    </section>
  );
}

function LinhaProvedor({ p }: { p: Provedor }) {
  const qc = useQueryClient();
  const [chave, setChave] = useState("");
  const [editando, setEditando] = useState(false);
  const atualizar = () => qc.invalidateQueries({ queryKey: CHAVE });
  const salvar = useMutation({
    mutationFn: () => api(`/api/admin/assistente/provedores/${p.id}/chave`, { method: "PUT", body: JSON.stringify({ chave }) }),
    onSuccess: () => { setChave(""); setEditando(false); toast.success("Chave salva (cifrada)."); atualizar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const apagar = useMutation({
    mutationFn: () => api(`/api/admin/assistente/provedores/${p.id}/chave`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Chave removida."); atualizar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const testar = useMutation({
    mutationFn: () => api<Provedor & { modelos: string[] }>(`/api/admin/assistente/provedores/${p.id}/testar`, { method: "POST" }),
    onSuccess: (r) => { r.teste_ok ? toast.success(r.teste_msg) : toast.error(r.teste_msg); atualizar(); qc.setQueryData(["admin", "modelos", p.id], { modelos: r.modelos }); },
    onError: (e) => toast.error((e as Error).message),
  });
  const enviar = (ev: FormEvent) => { ev.preventDefault(); if (chave.trim().length >= 10) salvar.mutate(); };
  return (
    <li className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <p className="font-medium">{p.nome}</p>
        <p className="text-xs text-texto-2">
          {p.tem_chave ? <>Chave •••• {p.final_chave}</> : "Sem chave"}
          {p.testado_em && <> · {p.teste_ok ? <CheckCircle2 className="inline size-3.5 text-autorizada" aria-label="ok" /> : <XCircle className="inline size-3.5 text-cancelada" aria-label="falhou" />} {p.teste_msg} ({formatarDataHora(p.testado_em)})</>}
        </p>
        {p.aviso && <p className="mt-1 max-w-xl text-xs text-rejeitada">{p.aviso}</p>}
      </div>
      {editando ? (
        <form onSubmit={enviar} className="flex w-full gap-2 sm:w-auto">
          <Input type="password" autoComplete="off" value={chave} onChange={(e) => setChave(e.target.value)} placeholder="Cole a chave da API" aria-label={`Chave ${p.nome}`} className="sm:w-72" autoFocus />
          <Button type="submit" variante="primario" disabled={salvar.isPending || chave.trim().length < 10}>{salvar.isPending && <Loader2 className="animate-spin" />}Salvar</Button>
          <Button type="button" variante="fantasma" onClick={() => { setEditando(false); setChave(""); }}>Cancelar</Button>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button tamanho="pequeno" onClick={() => setEditando(true)}><KeyRound /> {p.tem_chave ? "Trocar chave" : "Cadastrar chave"}</Button>
          {p.tem_chave && <Button tamanho="pequeno" onClick={() => testar.mutate()} disabled={testar.isPending}>{testar.isPending ? <Loader2 className="animate-spin" /> : <PlugZap />} Testar conexão</Button>}
          {p.tem_chave && <Button tamanho="pequeno" variante="fantasma" onClick={() => apagar.mutate()} disabled={apagar.isPending} aria-label={`Remover chave ${p.nome}`}><Trash2 /></Button>}
        </div>
      )}
    </li>
  );
}

function useModelos(provedor: string | null, temChave: boolean) {
  return useQuery({
    queryKey: ["admin", "modelos", provedor], enabled: !!provedor && temChave, staleTime: 10 * 60_000, retry: false,
    queryFn: () => api<{ modelos: string[] }>(`/api/admin/assistente/provedores/${provedor}/modelos`),
  });
}

function EscolhaModelo({ rotulo, cfg, provedor, setProvedor, modelo, setModelo, opcional }: {
  rotulo: string; cfg: Config; provedor: string; setProvedor: (v: string) => void; modelo: string; setModelo: (v: string) => void; opcional?: boolean;
}) {
  const temChave = !!cfg.provedores.find((p) => p.id === provedor)?.tem_chave;
  const m = useModelos(provedor || null, temChave);
  const lista = `modelos-${rotulo.replace(/\W/g, "")}`;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Campo rotulo={`${rotulo}: provedor`}>{(a) => (
        <Select {...a} value={provedor} onChange={(e) => { setProvedor(e.target.value); setModelo(""); }}>
          <option value="">{opcional ? "Sem reserva" : "Escolha"}</option>
          {cfg.provedores.map((p) => <option key={p.id} value={p.id} disabled={!p.tem_chave}>{p.nome}{p.tem_chave ? "" : " (sem chave)"}</option>)}
        </Select>
      )}</Campo>
      <Campo rotulo={`${rotulo}: modelo`} ajuda={m.isError ? "Não foi possível listar os modelos: digite o nome." : m.isFetching ? "Buscando modelos…" : undefined}>{(a) => (
        <>
          <Input {...a} list={lista} value={modelo} onChange={(e) => setModelo(e.target.value)} placeholder="ex.: claude-opus-5-5" disabled={!provedor} />
          <datalist id={lista}>{m.data?.modelos.map((x) => <option key={x} value={x} />)}</datalist>
        </>
      )}</Campo>
    </div>
  );
}

function Configuracao({ cfg }: { cfg: Config }) {
  const qc = useQueryClient();
  const [f, setF] = useState(cfg);
  useEffect(() => setF(cfg), [cfg]);
  const escs = useQuery({ queryKey: ["admin", "assistente", "escritorios"], queryFn: () => api<EscritorioCurto[]>("/api/admin/assistente/escritorios") });
  const [busca, setBusca] = useState("");
  const set = <K extends keyof Config>(k: K, v: Config[K]) => setF((x) => ({ ...x, [k]: v }));
  const salvar = useMutation({
    mutationFn: () => api<Config>("/api/admin/assistente", { method: "PUT", body: JSON.stringify({
      ligado: f.ligado, provedor: f.provedor || null, modelo: f.modelo || null, esforco: f.esforco || null,
      provedor_reserva: f.provedor_reserva || null, modelo_reserva: f.modelo_reserva || null,
      liberar_todos: f.liberar_todos, liberar_teste: f.liberar_teste, escritorios: f.escritorios.map((e) => e.id),
      limites: f.limites, precos: f.precos,
    }) }),
    onSuccess: (r) => { qc.setQueryData(CHAVE, r); toast.success("Configuração salva."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const candidatos = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const ja = new Set(f.escritorios.map((e) => e.id));
    return (escs.data ?? []).filter((e) => !ja.has(e.id) && (!t || e.nome.toLowerCase().includes(t))).slice(0, 8);
  }, [escs.data, busca, f.escritorios]);
  const modelosComPreco = [...new Set([f.modelo, f.modelo_reserva, ...Object.keys(f.precos)].filter(Boolean) as string[])];
  return (
    <section className="rounded-2xl border border-borda bg-superficie shadow-1 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-medium">Assistente</h2>
          <p className="mt-0.5 text-xs text-texto-2">Sugestão inicial: Claude Opus 5.5 com esforço baixo. Troque só depois de rodar o conjunto de conversas de teste.</p>
        </div>
        <label className="flex items-center gap-2 text-sm font-medium">
          <input type="checkbox" className="size-4 accent-destaque" checked={f.ligado} onChange={(e) => set("ligado", e.target.checked)} />
          Chat ligado
        </label>
      </div>
      <div className="mt-4 space-y-4">
        <EscolhaModelo rotulo="Principal" cfg={cfg} provedor={f.provedor ?? ""} setProvedor={(v) => set("provedor", v)} modelo={f.modelo ?? ""} setModelo={(v) => set("modelo", v)} />
        <Campo rotulo="Esforço de raciocínio" ajuda="Só para modelos que aceitam (Claude Opus/Sonnet recentes, modelos de raciocínio da OpenAI). Em branco: o padrão do modelo.">{(a) => (
          <Select {...a} value={f.esforco ?? ""} onChange={(e) => set("esforco", e.target.value || null)} className="sm:w-56">
            <option value="">Padrão do modelo</option>
            {cfg.esforcos.map((x) => <option key={x} value={x}>{ESFORCO[x] ?? x}</option>)}
          </Select>
        )}</Campo>
        <EscolhaModelo rotulo="Reserva" opcional cfg={cfg} provedor={f.provedor_reserva ?? ""} setProvedor={(v) => set("provedor_reserva", v)} modelo={f.modelo_reserva ?? ""} setModelo={(v) => set("modelo_reserva", v)} />

        <div className="rounded-xl border border-borda p-4">
          <h3 className="text-sm font-medium">Quem tem acesso (chat e MCP)</h3>
          <div className="mt-2 flex flex-wrap gap-4 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-destaque" checked={f.liberar_todos} onChange={(e) => set("liberar_todos", e.target.checked)} />Todos os escritórios</label>
            <label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-destaque" checked={f.liberar_teste} onChange={(e) => set("liberar_teste", e.target.checked)} />Também no teste grátis</label>
          </div>
          {!f.liberar_todos && (
            <div className="mt-3 space-y-2">
              <div className="flex flex-wrap gap-2">
                {f.escritorios.length ? f.escritorios.map((e) => (
                  <span key={e.id} className="inline-flex items-center gap-1 rounded-full bg-destaque-suave px-2.5 py-1 text-xs">
                    {e.nome}
                    <button type="button" aria-label={`Tirar ${e.nome}`} className="text-texto-2 hover:text-texto" onClick={() => set("escritorios", f.escritorios.filter((x) => x.id !== e.id))}>×</button>
                  </span>
                )) : <span className="text-xs text-texto-2">Nenhum escritório liberado ainda.</span>}
              </div>
              <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Buscar escritório para liberar" aria-label="Buscar escritório" className="sm:w-80" />
              {busca && (
                <ul className="max-w-md rounded-lg border border-borda">
                  {escs.isLoading ? <li className="p-2 text-xs text-texto-2">Carregando…</li>
                    : escs.isError ? <li className="p-2 text-xs text-cancelada">Não foi possível listar os escritórios.</li>
                    : !candidatos.length ? <li className="p-2 text-xs text-texto-2">Nada encontrado.</li>
                    : candidatos.map((e) => (
                      <li key={e.id}><button type="button" className="w-full px-3 py-1.5 text-left text-sm hover:bg-superficie-2"
                        onClick={() => { set("escritorios", [...f.escritorios, { id: e.id, nome: e.nome }]); setBusca(""); }}>{e.nome} <span className="text-xs text-texto-2">({e.situacao})</span></button></li>
                    ))}
                </ul>
              )}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-borda p-4">
          <h3 className="text-sm font-medium">Limites</h3>
          <div className="mt-2 grid gap-3 sm:grid-cols-3">
            {(Object.keys(ROTULO_LIMITE) as (keyof Limites)[]).map((k) => (
              <Campo key={k} rotulo={ROTULO_LIMITE[k]}>{(a) => (
                <Input {...a} type="number" min={1} value={f.limites[k]} onChange={(e) => set("limites", { ...f.limites, [k]: Number(e.target.value) })} />
              )}</Campo>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-borda p-4">
          <h3 className="text-sm font-medium">Preço por milhão de tokens (US$)</h3>
          <p className="mt-0.5 text-xs text-texto-2">Os modelos da DeepSeek já usam a tabela oficial, com a entrada do cache e o desconto fora do pico; o preço daqui vale para os outros modelos. O gasto exato vem da planilha da DeepSeek, em Administração &gt; Resultados.</p>
          {!modelosComPreco.length ? <p className="mt-2 text-xs text-texto-2">Escolha um modelo para informar o preço.</p> : (
            <div className="mt-2 space-y-2">
              {modelosComPreco.map((m) => {
                const p = f.precos[m] ?? [0, 0];
                return (
                  <div key={m} className="grid items-end gap-2 sm:grid-cols-[1fr_9rem_9rem]">
                    <span className="truncate font-mono text-xs">{m}</span>
                    <Campo rotulo="Entrada">{(a) => <Input {...a} type="number" step="0.01" min={0} value={p[0]} onChange={(e) => set("precos", { ...f.precos, [m]: [Number(e.target.value), p[1]] })} />}</Campo>
                    <Campo rotulo="Saída">{(a) => <Input {...a} type="number" step="0.01" min={0} value={p[1]} onChange={(e) => set("precos", { ...f.precos, [m]: [p[0], Number(e.target.value)] })} />}</Campo>
                  </div>
                );
              })}
            </div>
          )}
        </div>
        {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
        <div className="flex justify-end">
          <Button variante="primario" onClick={() => salvar.mutate()} disabled={salvar.isPending}>{salvar.isPending && <Loader2 className="animate-spin" />}Salvar configuração</Button>
        </div>
      </div>
    </section>
  );
}

function UsoAssistente() {
  const [dias, setDias] = useState(30);
  const q = useQuery({ queryKey: ["admin", "assistente", "uso", dias], queryFn: () => api<Uso>(`/api/admin/assistente/uso?dias=${dias}`) });
  return (
    <section className="rounded-2xl border border-borda bg-superficie shadow-1">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borda p-4">
        <h2 className="text-sm font-medium">Uso</h2>
        <Select value={dias} onChange={(e) => setDias(Number(e.target.value))} aria-label="Período do uso" className="w-40">
          <option value={7}>Últimos 7 dias</option><option value={30}>Últimos 30 dias</option><option value={90}>Últimos 90 dias</option>
        </Select>
      </div>
      {q.isLoading ? <div className="p-4"><Esqueleto className="h-24" /></div>
        : q.isError ? <div className="p-4"><EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} /></div>
        : q.data && (
          <div className="p-4">
            <div className="grid gap-3 sm:grid-cols-5">
              {[["Mensagens", n(q.data.totais.mensagens)], ["Tokens", n(q.data.totais.tokens)], ["Custo estimado", usd(q.data.totais.custo)],
                ["Notas emitidas", n(q.data.totais.notas)], ["Falhas do provedor", n(q.data.totais.erros)]].map(([r, v]) => (
                <div key={r} className="rounded-lg bg-superficie-2/60 p-3">
                  <p className="text-xs text-texto-2">{r}</p><p className="mt-1 font-num text-lg font-bold tabular-nums">{v}</p>
                </div>
              ))}
            </div>
            {q.data.totais.sem_preco.length > 0 && <p className="mt-2 text-xs text-rejeitada">Sem preço cadastrado: {q.data.totais.sem_preco.join(", ")} (custo não estimado).</p>}
            {!q.data.por_escritorio.length ? (
              <p className="mt-4 flex items-center gap-2 text-sm text-texto-2"><Bot className="size-4" aria-hidden />Ninguém usou o assistente no período.</p>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[32rem] text-sm">
                  <thead><tr className="border-b border-borda text-left text-xs text-texto-2">
                    <th className="py-2 pr-3 font-medium">Escritório</th><th className="px-3 py-2 text-right font-medium">Mensagens</th>
                    <th className="px-3 py-2 text-right font-medium">Tokens</th><th className="px-3 py-2 text-right font-medium">Custo</th>
                    <th className="py-2 pl-3 text-right font-medium">Notas</th>
                  </tr></thead>
                  <tbody>
                    {q.data.por_escritorio.map((e) => (
                      <tr key={e.id} className={cn("border-b border-borda last:border-0")}>
                        <td className="py-2 pr-3">{e.nome}</td>
                        <td className="px-3 py-2 text-right font-num tabular-nums">{n(e.mensagens)}</td>
                        <td className="px-3 py-2 text-right font-num tabular-nums">{n(e.tokens)}</td>
                        <td className="px-3 py-2 text-right font-num tabular-nums">{usd(e.custo)}</td>
                        <td className="py-2 pl-3 text-right font-num tabular-nums">{n(e.notas)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
    </section>
  );
}
