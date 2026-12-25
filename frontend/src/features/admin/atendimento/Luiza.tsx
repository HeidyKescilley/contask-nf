import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCircle2, KeyRound, Link2, Loader2, Plus, RotateCcw, Send, Trash2, XCircle } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { formatarFone } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { pedir, type Config, type Provedor } from "./tipos";

const CHAVE = ["admin", "atendimento", "config"];
type Form = Omit<Config, "provedores" | "esforcos" | "whatsapp" | "versao_instrucao" | "ia_pronta" | "playbook_padrao" | "base_arquivo" | "ultimo_gestor_em">;

function paraForm(c: Config): Form {
  const { provedores: _p, esforcos: _e, whatsapp: _w, versao_instrucao: _v, ia_pronta: _i, playbook_padrao: _pp, base_arquivo: _ba, ultimo_gestor_em: _u, ...f } = c;
  return f;
}

export function Luiza() {
  const q = useQuery({ queryKey: CHAVE, queryFn: () => pedir<Config>("/config") });
  if (q.isLoading) return <Esqueleto className="h-96" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  return <Formulario c={q.data!} />;
}

function Bloco({ titulo, descricao, children }: { titulo: string; descricao?: ReactNode; children: ReactNode }) {
  return (
    <section className="space-y-4 rounded-2xl border border-borda bg-superficie p-5">
      <div><h2 className="font-medium">{titulo}</h2>{descricao && <p className="mt-0.5 text-sm text-texto-2">{descricao}</p>}</div>
      {children}
    </section>
  );
}

function Marcar({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode }) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-destaque" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}</span>
    </label>
  );
}

function Formulario({ c }: { c: Config }) {
  const qc = useQueryClient();
  const [f, setF] = useState<Form>(() => paraForm(c));
  useEffect(() => { setF(paraForm(c)); }, [c]);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }));
  const [novoNumero, setNovoNumero] = useState("");
  const salvar = useMutation({
    mutationFn: () => pedir<Config>("/config", "PUT", f),
    onSuccess: (r) => { qc.setQueryData(CHAVE, r); toast.success("Configuração salva."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const webhook = useMutation({
    mutationFn: () => pedir<Config>("/webhook", "POST"),
    onSuccess: (r) => { qc.setQueryData(CHAVE, r); toast.success("Pronto: as mensagens do WhatsApp agora chegam à Luiza."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const comChave = c.provedores.filter((p) => p.tem_chave);
  const w = c.whatsapp;
  const webhookOk = !!w.webhook?.ligado && !!w.webhook?.nosso;
  const adicionarNumero = () => {
    const n = novoNumero.replace(/\D/g, "");
    if (n.length < 10) { toast.error("Informe o número com DDD."); return; }
    if (!f.equipe_whatsapp.includes(n)) set("equipe_whatsapp", [...f.equipe_whatsapp, n]);
    setNovoNumero("");
  };

  return (
    <form className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_24rem]" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
      <div className="min-w-0 space-y-4">
        <Bloco titulo="Situação">
          <div className="flex flex-wrap gap-2">
            {c.ligado ? <Selo tom="ok" icone={Bot}>{c.nome_agente} ligada</Selo> : <Selo tom="neutro" icone={Bot}>{c.nome_agente} desligada</Selo>}
            {w.conectado ? <Selo tom="ok" icone={CheckCircle2}>WhatsApp conectado</Selo> : <Selo tom="alerta" icone={XCircle}>WhatsApp sem número conectado</Selo>}
            {webhookOk ? <Selo tom="ok" icone={Link2}>Recebendo mensagens</Selo> : <Selo tom="alerta" icone={Link2}>Mensagens não chegam ao sistema</Selo>}
          </div>
          {!w.conectado && <Aviso tom="alerta">Conecte o número em <a href="/admin/whatsapp">Administração &gt; WhatsApp</a> antes de ligar a Luiza.</Aviso>}
          {w.configurado && !webhookOk && (
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-sm text-texto-2">A Evolution ainda não avisa o sistema quando chega mensagem.</p>
              <Button type="button" tamanho="pequeno" onClick={() => webhook.mutate()} disabled={webhook.isPending}>
                {webhook.isPending ? <Loader2 className="animate-spin" /> : <Link2 />} Ligar o recebimento</Button>
            </div>
          )}
          <Marcar checked={f.ligado} onChange={(v) => set("ligado", v)}>
            <b>Ligar a {f.nome_agente || "Luiza"}</b>: responde sozinha, 24 horas, a quem chamar no WhatsApp do Contask.
          </Marcar>
        </Bloco>

        <Bloco titulo="Equipe que assume" descricao={<>Quando a {f.nome_agente || "Luiza"} não consegue seguir, ou acha melhor uma pessoa assumir, ela avisa estes números pelo WhatsApp com o resumo e o link da conversa. Enquanto alguém da equipe responde, ela fica quieta naquela conversa.</>}>
          <ul className="space-y-2">
            {f.equipe_whatsapp.length === 0 && <li className="text-sm text-texto-2">Nenhum número ainda. Sem número, o pedido de ajuda fica só no painel.</li>}
            {f.equipe_whatsapp.map((n) => (
              <li key={n} className="flex items-center justify-between gap-2 rounded-lg bg-superficie-2 px-3 py-2 text-sm">
                <span className="tabular-nums">{formatarFone(n)}</span>
                <Button type="button" variante="fantasma" tamanho="pequeno" aria-label={`Tirar ${formatarFone(n)}`}
                  onClick={() => set("equipe_whatsapp", f.equipe_whatsapp.filter((x) => x !== n))}><Trash2 /></Button>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <Input value={novoNumero} onChange={(e) => setNovoNumero(e.target.value)} placeholder="(61) 99999-9999" inputMode="tel" aria-label="Número da equipe"
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); adicionarNumero(); } }} />
            <Button type="button" onClick={adicionarNumero}><Plus /> Adicionar</Button>
          </div>
          <Campo rotulo="Tempo que a Luiza espera depois da última mensagem da equipe" ajuda="Passado esse tempo sem resposta humana, ela volta, e só quando o cliente escrever.">
            {(p) => <Select {...p} value={f.pausa_humano_min} onChange={(e) => set("pausa_humano_min", Number(e.target.value))}>
              {[30, 60, 120, 240, 480, 1440].map((m) => <option key={m} value={m}>{m < 60 ? `${m} minutos` : m === 1440 ? "24 horas" : `${m / 60} ${m === 60 ? "hora" : "horas"}`}</option>)}
            </Select>}
          </Campo>
        </Bloco>

        <Bloco titulo="Jeito de atender" descricao="O playbook diz como vender, o que perguntar e quando passar para a equipe. Cole aqui o playbook do comercial; em branco, vale o padrão.">
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo rotulo="Nome da agente">{(p) => <Input {...p} value={f.nome_agente} onChange={(e) => set("nome_agente", e.target.value)} maxLength={40} />}</Campo>
            <Campo rotulo="Link da agenda (opcional)" ajuda="Para marcar conversa com consultor.">{(p) => <Input {...p} type="url" value={f.link_agenda} onChange={(e) => set("link_agenda", e.target.value)} placeholder="https://" />}</Campo>
          </div>
          <Campo rotulo="Playbook" ajuda={`${f.playbook.length.toLocaleString("pt-BR")} de 30.000 caracteres.`}>
            {(p) => <textarea {...p} className={cn(estiloTexto, "min-h-64 font-mono text-xs")} value={f.playbook} maxLength={30000}
              onChange={(e) => set("playbook", e.target.value)} placeholder={c.playbook_padrao} />}
          </Campo>
          {!f.playbook && <Button type="button" tamanho="pequeno" variante="fantasma" onClick={() => set("playbook", c.playbook_padrao)}><RotateCcw /> Começar pelo padrão</Button>}
          <p className="text-xs text-texto-2">Ela nunca inventa preço, prazo ou desconto. Instrução {c.versao_instrucao}.</p>
        </Bloco>

        <Bloco titulo="Base de conhecimento" descricao="O que a Luiza sabe para responder dúvidas. A base do Contask NF (funções, planos, segurança, perguntas frequentes) vai em toda conversa; aqui a equipe soma perguntas e respostas próprias, que valem acima da base.">
          <Campo rotulo="Perguntas e respostas da equipe" ajuda={`Escreva uma pergunta por linha seguida da resposta, por exemplo: "Vocês emitem NF-e de produto? Ainda não, só NFS-e (serviço)." ${f.base_extra.length.toLocaleString("pt-BR")} de 20.000 caracteres.`}>
            {(p) => <textarea {...p} className={cn(estiloTexto, "min-h-40 text-sm")} value={f.base_extra} maxLength={20000}
              onChange={(e) => set("base_extra", e.target.value)} placeholder={"Pergunta: ...\nResposta: ..."} />}
          </Campo>
          <details className="rounded-xl border border-borda">
            <summary className="cursor-pointer select-none px-3 py-2 text-sm font-medium">Ver a base do Contask NF ({c.base_arquivo.length.toLocaleString("pt-BR")} caracteres)</summary>
            <pre className="max-h-96 overflow-auto whitespace-pre-wrap border-t border-borda px-3 py-2 font-sans text-xs text-texto-2">{c.base_arquivo}</pre>
            <p className="border-t border-borda px-3 py-2 text-xs text-texto-2">Ela muda com o sistema (docs/agente/BASE_CONHECIMENTO.md). Para corrigir algo daqui, escreva a resposta certa nas perguntas e respostas da equipe.</p>
          </details>
        </Bloco>

        <Bloco titulo="Follow-ups e prospecção" descricao="Tudo sai pela fila, um por vez, com intervalo, no horário abaixo. Quem pede para sair não recebe mais nada ativo.">
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo rotulo="Primeira retomada de lead depois de" ajuda="As seguintes dobram o intervalo: com 1 dia, D+1, D+3 e D+7 (playbook).">{(p) => <Select {...p} value={f.followup_dias} onChange={(e) => set("followup_dias", Number(e.target.value))}>
              {[1, 2, 3, 5, 7, 10, 15].map((d) => <option key={d} value={d}>{d} {d === 1 ? "dia" : "dias"}</option>)}</Select>}</Campo>
            <Campo rotulo="Máximo de retomadas seguidas">{(p) => <Select {...p} value={f.followup_max} onChange={(e) => set("followup_max", Number(e.target.value))}>
              {[1, 2, 3, 4, 5].map((d) => <option key={d} value={d}>{d}</option>)}</Select>}</Campo>
            <Campo rotulo="Escritório grande (clientes)" ajuda="A partir disso a Luiza convida para o teste e passa para a equipe. 0 desliga.">{(p) => <Input {...p} type="number" min={0} max={100000} value={f.escritorio_grande} onChange={(e) => set("escritorio_grande", Number(e.target.value))} />}</Campo>
            <Campo rotulo="Primeiras mensagens por dia (listas)">{(p) => <Input {...p} type="number" min={0} max={200} value={f.prospeccao_dia} onChange={(e) => set("prospeccao_dia", Number(e.target.value))} />}</Campo>
            <div className="grid grid-cols-2 gap-3">
              <Campo rotulo="Envio a partir de">{(p) => <Select {...p} value={f.hora_inicio} onChange={(e) => set("hora_inicio", Number(e.target.value))}>
                {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{h}h</option>)}</Select>}</Campo>
              <Campo rotulo="Até">{(p) => <Select {...p} value={f.hora_fim} onChange={(e) => set("hora_fim", Number(e.target.value))}>
                {Array.from({ length: 24 }, (_, h) => h + 1).map((h) => <option key={h} value={h}>{h}h</option>)}</Select>}</Campo>
            </div>
          </div>
          <div className="space-y-2">
            <Marcar checked={f.followup_automatico} onChange={(v) => set("followup_automatico", v)}>Enviar os follow-ups sem esperar aprovação (desligado: aparecem em Follow-ups para aprovar)</Marcar>
            <Marcar checked={f.prospeccao_ligada} onChange={(v) => set("prospeccao_ligada", v)}>Prospecção diária pelas listas ativas</Marcar>
            <Marcar checked={f.so_dias_uteis} onChange={(v) => set("so_dias_uteis", v)}>Mensagens ativas só de segunda a sexta (horário de Brasília)</Marcar>
            <Marcar checked={f.cobranca_whatsapp} onChange={(v) => set("cobranca_whatsapp", v)}>Mandar também pelo WhatsApp os avisos de cobrança (boleto gerado, vencimento, pagamento confirmado)</Marcar>
          </div>
        </Bloco>
      </div>

      <div className="min-w-0 space-y-4 xl:sticky xl:top-4">
        <Bloco titulo="IA do atendimento" descricao="Chave própria, separada da IA das notas. O gestor semanal e a escrita dos comunicados usam o mesmo provedor.">
          <ProvedoresIA provedores={c.provedores} />
          <Campo rotulo="Provedor">{(p) => <Select {...p} value={f.provedor ?? ""} onChange={(e) => setF({ ...f, provedor: e.target.value || null, modelo: null })}>
            <option value="">Escolha</option>{comChave.map((x) => <option key={x.id} value={x.id}>{x.nome}</option>)}</Select>}</Campo>
          <Modelo provedor={f.provedor} valor={f.modelo} aoTrocar={(m) => set("modelo", m)} rotulo="Modelo" />
          <Campo rotulo="Raciocínio">{(p) => <Select {...p} value={f.esforco ?? ""} onChange={(e) => set("esforco", e.target.value || null)}>
            <option value="">Padrão do modelo</option><option value="low">Baixo (mais rápido)</option><option value="medium">Médio</option><option value="high">Alto</option></Select>}</Campo>
          <Campo rotulo="Reserva, se o principal falhar">{(p) => <Select {...p} value={f.provedor_reserva ?? ""} onChange={(e) => setF({ ...f, provedor_reserva: e.target.value || null, modelo_reserva: null })}>
            <option value="">Sem reserva</option>{comChave.map((x) => <option key={x.id} value={x.id}>{x.nome}</option>)}</Select>}</Campo>
          {f.provedor_reserva && <Modelo provedor={f.provedor_reserva} valor={f.modelo_reserva} aoTrocar={(m) => set("modelo_reserva", m)} rotulo="Modelo da reserva" />}
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo rotulo="Respostas por hora (cada conversa)">{(p) => <Input {...p} type="number" min={5} max={200} value={f.respostas_hora} onChange={(e) => set("respostas_hora", Number(e.target.value))} />}</Campo>
            <Campo rotulo="Tokens por mês (milhões)">{(p) => <Input {...p} type="number" min={1} max={2000} value={Math.round(f.tokens_mes / 1_000_000)} onChange={(e) => set("tokens_mes", Math.max(1, Number(e.target.value)) * 1_000_000)} />}</Campo>
          </div>
          <Uso />
        </Bloco>
        <Button type="submit" variante="primario" className="w-full" disabled={salvar.isPending}>{salvar.isPending && <Loader2 className="animate-spin" />}Salvar configuração</Button>
        <Testar nome={c.nome_agente} pronta={c.ia_pronta} />
      </div>
    </form>
  );
}

function ProvedoresIA({ provedores }: { provedores: Provedor[] }) {
  const qc = useQueryClient();
  const [aberto, setAberto] = useState<string | null>(null);
  const [chave, setChave] = useState("");
  const atualizar = () => qc.invalidateQueries({ queryKey: CHAVE });
  const salvar = useMutation({
    mutationFn: (pid: string) => pedir(`/provedores/${pid}/chave`, "PUT", { chave }),
    onSuccess: (_r, pid) => { setChave(""); setAberto(null); atualizar(); testar.mutate(pid); },
    onError: (e) => toast.error((e as Error).message),
  });
  const testar = useMutation({
    mutationFn: (pid: string) => pedir<Provedor>(`/provedores/${pid}/testar`, "POST"),
    onSuccess: (r) => { atualizar(); if (r.teste_ok) toast.success(r.teste_msg ?? "Conexão ok."); else toast.error(r.teste_msg ?? "A chave não funcionou."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const apagar = useMutation({
    mutationFn: (pid: string) => pedir(`/provedores/${pid}/chave`, "DELETE"),
    onSuccess: () => { toast.success("Chave apagada."); atualizar(); }, onError: (e) => toast.error((e as Error).message),
  });
  return (
    <ul className="divide-y divide-borda rounded-xl border border-borda">
      {provedores.map((p) => (
        <li key={p.id} className="space-y-2 p-3 text-sm">
          <div className="flex items-center justify-between gap-2">
            <span className="min-w-0">
              <span className="font-medium">{p.nome}</span>
              <span className="block text-xs text-texto-2">{p.tem_chave ? `chave final ${p.final_chave}${p.teste_ok === false ? " · não funcionou" : p.teste_ok ? " · ok" : ""}` : "sem chave"}</span>
            </span>
            <span className="flex shrink-0 gap-1">
              {p.tem_chave && <Button type="button" tamanho="pequeno" variante="fantasma" onClick={() => testar.mutate(p.id)} disabled={testar.isPending}>Testar</Button>}
              <Button type="button" tamanho="pequeno" variante="fantasma" onClick={() => setAberto(aberto === p.id ? null : p.id)} aria-expanded={aberto === p.id}><KeyRound />{p.tem_chave ? "Trocar" : "Cadastrar"}</Button>
              {p.tem_chave && <Button type="button" tamanho="pequeno" variante="fantasma" aria-label={`Apagar a chave de ${p.nome}`} onClick={async () => {
                if (await confirmar({ titulo: `Apagar a chave de ${p.nome}?`, mensagem: "A IA de notas não é afetada.", acao: "Apagar", perigo: true })) apagar.mutate(p.id);
              }}><Trash2 /></Button>}
            </span>
          </div>
          {p.aviso && <p className="text-xs text-rejeitada">{p.aviso}</p>}
          {aberto === p.id && (
            <div className="flex gap-2">
              <Input type="password" autoComplete="off" value={chave} onChange={(e) => setChave(e.target.value)} placeholder="Cole a chave" aria-label={`Chave de ${p.nome}`} />
              <Button type="button" variante="primario" onClick={() => salvar.mutate(p.id)} disabled={salvar.isPending || chave.trim().length < 10}>Salvar</Button>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

function Modelo({ provedor, valor, aoTrocar, rotulo }: { provedor: string | null; valor: string | null; aoTrocar: (m: string | null) => void; rotulo: string }) {
  const q = useQuery({ queryKey: ["admin", "atendimento", "modelos", provedor], enabled: !!provedor, retry: false, staleTime: 600_000,
    queryFn: () => pedir<{ modelos: string[] }>(`/provedores/${provedor}/modelos`) });
  const lista = q.data?.modelos ?? [];
  return (
    <Campo rotulo={rotulo} erro={q.isError ? (q.error as Error).message : undefined}>
      {(p) => lista.length ? (
        <Select {...p} value={valor ?? ""} onChange={(e) => aoTrocar(e.target.value || null)}>
          <option value="">Escolha</option>{valor && !lista.includes(valor) && <option value={valor}>{valor}</option>}
          {lista.map((m) => <option key={m} value={m}>{m}</option>)}
        </Select>
      ) : <Input {...p} value={valor ?? ""} onChange={(e) => aoTrocar(e.target.value || null)} placeholder={q.isLoading ? "Carregando modelos…" : "Nome do modelo, ex. deepseek-chat"} disabled={!provedor} />}
    </Campo>
  );
}

function Uso() {
  const q = useQuery({ queryKey: ["admin", "atendimento", "uso"], queryFn: () => pedir<{ tokens: number; custo: number; por_agente: Record<string, { chamadas: number; tokens: number; custo: number; erros: number }> }>("/uso?dias=30") });
  if (!q.data) return null;
  const nomes: Record<string, string> = { luiza: "Conversas", notas: "Notas pelo WhatsApp (custo do assistente)", gestor: "Gestor", escrita: "Comunicados", teste: "Testes" };
  return (
    <div className="rounded-xl bg-superficie-2 p-3 text-xs">
      <p className="font-medium">Últimos 30 dias: {q.data.tokens.toLocaleString("pt-BR")} tokens{q.data.custo > 0 && ` · US$ ${q.data.custo.toFixed(4)}`}</p>
      <ul className="mt-1 space-y-0.5 text-texto-2">{Object.entries(q.data.por_agente).map(([k, v]) => (
        <li key={k}>{nomes[k] ?? k}: {v.chamadas} chamadas{v.custo > 0 ? ` · US$ ${v.custo.toFixed(4)}` : ""}{v.erros ? `, ${v.erros} com erro` : ""}</li>))}</ul>
      <p className="mt-1 text-texto-2">Custo pela tabela oficial da DeepSeek (cache e desconto fora do pico). O gasto exato fica em Administração &gt; Resultados.</p>
    </div>
  );
}

interface Simulacao { respostas: string[]; ferramentas: string[]; chamou_humano: boolean }

/** Conversa de teste (os testes semanais do playbook): nada é gravado nem enviado. */
function Testar({ nome, pronta }: { nome: string; pronta: boolean }) {
  const [perfil, setPerfil] = useState<"lead" | "teste" | "cliente">("lead");
  const [conversa, setConversa] = useState<{ de: "contato" | "luiza"; texto: string }[]>([]);
  const [texto, setTexto] = useState("");
  const [ultimo, setUltimo] = useState<Simulacao | null>(null);
  const rodar = useMutation({
    mutationFn: (msgs: typeof conversa) => pedir<Simulacao>("/testar", "POST", { mensagens: msgs, perfil }),
    onSuccess: (r, msgs) => { setConversa([...msgs, ...r.respostas.map((t) => ({ de: "luiza" as const, texto: t }))]); setUltimo(r); },
    onError: (e) => toast.error((e as Error).message),
  });
  const enviar = () => { if (!texto.trim()) return; const msgs = [...conversa, { de: "contato" as const, texto: texto.trim() }]; setConversa(msgs); setTexto(""); rodar.mutate(msgs); };
  return (
    <Bloco titulo={`Testar a ${nome}`} descricao="Converse como se fosse um cliente. Nada é gravado nem enviado; as ferramentas só simulam.">
      {!pronta && <Aviso tom="alerta">Cadastre a chave e escolha o provedor e o modelo, e salve.</Aviso>}
      <div className="flex items-center gap-2">
        <Select value={perfil} onChange={(e) => setPerfil(e.target.value as typeof perfil)} aria-label="Perfil do teste" className="flex-1">
          <option value="lead">Como lead (quem não conhece)</option><option value="teste">Como conta em teste</option><option value="cliente">Como cliente</option>
        </Select>
        <Button type="button" variante="fantasma" tamanho="pequeno" onClick={() => { setConversa([]); setUltimo(null); }} disabled={!conversa.length}><RotateCcw /> Recomeçar</Button>
      </div>
      <div className="max-h-80 min-h-24 space-y-2 overflow-y-auto rounded-xl bg-superficie-2 p-3 text-sm" aria-live="polite">
        {conversa.length === 0 && <p className="text-texto-2">Escreva a primeira mensagem, por exemplo: “Oi, vi o anúncio do Contask”.</p>}
        {conversa.map((m, i) => (
          <div key={i} className={cn("flex", m.de === "luiza" ? "justify-start" : "justify-end")}>
            <p className={cn("max-w-[85%] whitespace-pre-wrap rounded-2xl px-3 py-1.5", m.de === "luiza" ? "bg-superficie" : "bg-primaria/10")}>{m.texto}</p>
          </div>
        ))}
        {rodar.isPending && <p className="text-xs text-texto-2"><Loader2 className="inline size-3 animate-spin" /> {nome} digitando…</p>}
      </div>
      {ultimo && (ultimo.ferramentas.length > 0 || ultimo.chamou_humano) && (
        <div className="space-y-1 text-xs text-texto-2">
          {ultimo.chamou_humano && <p className="font-medium text-rejeitada">Chamaria a equipe nesta resposta.</p>}
          {ultimo.ferramentas.length > 0 && <p>Usou: {ultimo.ferramentas.join(", ")}</p>}
        </div>
      )}
      <div className="flex gap-2">
        <Input value={texto} onChange={(e) => setTexto(e.target.value)} placeholder="Mensagem do cliente" aria-label="Mensagem de teste"
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); enviar(); } }} disabled={!pronta} />
        <Button type="button" variante="primario" onClick={enviar} disabled={!pronta || rodar.isPending || !texto.trim()} aria-label="Enviar teste"><Send /></Button>
      </div>
    </Bloco>
  );
}
