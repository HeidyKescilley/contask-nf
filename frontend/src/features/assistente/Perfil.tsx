import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Loader2, Plug, ShieldAlert, Trash2, UserRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Copiar } from "@/components/Copiar";
import { AbasBotoes } from "@/components/ui/abas";
import { Cabecalho, EstadoErro, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { useSessao } from "@/lib/sessao";

interface Token { id: number; nome: string; prefixo: string; emitir: boolean; configurar: boolean; limite_dia: number; valor_maximo: number; criado_em: string; ultimo_uso_em: string | null }
interface PerfilAssistente {
  ligado: boolean; conversas: number;
  chat: { disponivel: boolean; motivo: string | null };
  mcp: { disponivel: boolean; motivo: string | null; url: string };
  tokens: Token[];
}

const CHAVE = ["perfil", "assistente"];
const brl = (v: number) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

/** Perfil do usuário: conta e a aba "Assistente e MCP". */
export function Perfil() {
  const [params, setParams] = useSearchParams();
  const aba = params.get("aba") === "assistente" ? "assistente" : "conta";
  const abas = [{ id: "conta", rotulo: "Conta", icone: UserRound }, { id: "assistente", rotulo: "Assistente e MCP", icone: Plug }] as const;
  return (
    <>
      <Cabecalho titulo="Meu perfil" />
      <AbasBotoes rotulo="Seções do perfil" className="mb-5" valor={aba}
        aoTrocar={(id) => setParams(id === "conta" ? {} : { aba: id }, { replace: true })}
        itens={abas.map((a) => ({ id: a.id, rotulo: <span className="flex items-center gap-2"><a.icone className="size-4" aria-hidden />{a.rotulo}</span> }))} />
      {aba === "conta" ? <Conta /> : <AbaAssistente />}
    </>
  );
}

function Conta() {
  const { data } = useSessao();
  const u = data?.usuario;
  if (!u) return <Esqueleto className="h-24 max-w-xl" />;
  return (
    <section className="max-w-xl space-y-3 rounded-2xl border border-borda bg-superficie shadow-1 p-5 text-sm">
      <p><span className="text-texto-2">Nome:</span> {u.nome}</p>
      <p><span className="text-texto-2">E-mail:</span> {u.email}</p>
      <Button asChild><Link to="/trocar-senha"><KeyRound /> Trocar senha</Link></Button>
    </section>
  );
}

function AbaAssistente() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: CHAVE, queryFn: () => api<PerfilAssistente>("/api/perfil/assistente") });
  const [criando, setCriando] = useState(false);
  const [novo, setNovo] = useState<string | null>(null);
  const [apagarTudo, setApagarTudo] = useState(false);
  const ligar = useMutation({
    mutationFn: (ligado: boolean) => api("/api/perfil/assistente", { method: "PUT", body: JSON.stringify({ ligado }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: CHAVE }); qc.invalidateQueries({ queryKey: ["assistente"] }); },
    onError: (e) => toast.error((e as Error).message),
  });
  const limpar = useMutation({
    mutationFn: () => api("/api/perfil/conversas", { method: "DELETE" }),
    onSuccess: () => { setApagarTudo(false); toast.success("Conversas apagadas."); qc.invalidateQueries({ queryKey: CHAVE }); qc.invalidateQueries({ queryKey: ["assistente"] }); },
    onError: (e) => toast.error((e as Error).message),
  });
  if (q.isLoading) return <Esqueleto className="h-80 max-w-3xl" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  const d = q.data!;
  return (
    <div className="max-w-3xl space-y-5">
      <section className="rounded-2xl border border-borda bg-superficie shadow-1 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-medium">Chat do assistente</h2>
            <p className="mt-0.5 text-xs text-texto-2">{d.chat.disponivel ? "Disponível no menu Assistente." : d.chat.motivo}</p>
          </div>
          <label className="flex items-center gap-2 text-sm font-medium">
            <input type="checkbox" className="size-4 accent-destaque" checked={d.ligado} disabled={ligar.isPending} onChange={(e) => ligar.mutate(e.target.checked)} />
            Usar o assistente
          </label>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-borda pt-3 text-sm">
          <span className="text-texto-2">{d.conversas === 1 ? "1 conversa guardada" : `${d.conversas} conversas guardadas`}</span>
          <Button tamanho="pequeno" variante="fantasma" onClick={() => setApagarTudo(true)} disabled={!d.conversas}><Trash2 /> Apagar meu histórico</Button>
        </div>
      </section>

      <section className="rounded-2xl border border-borda bg-superficie shadow-1 p-5">
        <h2 className="text-sm font-medium">Conexão MCP</h2>
        <p className="mt-0.5 text-sm text-texto-2">
          Ligue o Contask NF ao seu próprio assistente (Claude, ChatGPT e outros que aceitam MCP). Ele passa a ver as empresas da sua
          conta com certificado próprio ou procuração, como no chat.
        </p>
        {!d.mcp.disponivel ? <div className="mt-3"><Aviso tom="info">{d.mcp.motivo}</Aviso></div> : (
          <>
            <div className="mt-3 flex items-center gap-2 rounded-lg bg-superficie-2 px-3 py-2 text-sm">
              <span className="text-texto-2">Endereço:</span><Copiar texto={d.mcp.url} className="min-w-0 truncate text-texto" />
            </div>
            <p className="mt-2 text-xs text-texto-2">No programa, use autenticação por cabeçalho: <code className="font-mono">Authorization: Bearer &lt;token&gt;</code>.</p>
            <div className="mt-4 flex items-center justify-between">
              <h3 className="text-sm font-medium">Tokens</h3>
              <Button tamanho="pequeno" variante="primario" onClick={() => setCriando(true)}><KeyRound /> Criar token</Button>
            </div>
            {!d.tokens.length ? <p className="mt-2 text-sm text-texto-2">Nenhum token ativo.</p> : (
              <ul className="mt-2 divide-y divide-borda rounded-xl border border-borda">
                {d.tokens.map((t) => <LinhaToken key={t.id} t={t} />)}
              </ul>
            )}
          </>
        )}
      </section>

      {criando && <CriarToken fechar={() => setCriando(false)} criado={(tk) => { setCriando(false); setNovo(tk); }} />}
      <Dialog open={!!novo} onOpenChange={(v) => !v && setNovo(null)}>
        <DialogContent titulo="Token criado" descricao="Copie agora: ele não aparece de novo. Guarde como uma senha.">
          <div className="flex items-center gap-2 rounded-lg bg-superficie-2 px-3 py-2">
            {novo && <Copiar texto={novo} exibir={novo} className="min-w-0 break-all text-left text-texto" />}
          </div>
          <div className="mt-4 flex justify-end"><Button variante="primario" onClick={() => setNovo(null)}>Já copiei</Button></div>
        </DialogContent>
      </Dialog>
      <Dialog open={apagarTudo} onOpenChange={(v) => !v && !limpar.isPending && setApagarTudo(false)}>
        <DialogContent titulo="Apagar o histórico?" descricao="Todas as suas conversas com o assistente serão apagadas. Isso não pode ser desfeito. As notas emitidas continuam no Emissor.">
          <div className="flex justify-end gap-2">
            <Button variante="fantasma" onClick={() => setApagarTudo(false)} disabled={limpar.isPending}>Cancelar</Button>
            <Button variante="primario" onClick={() => limpar.mutate()} disabled={limpar.isPending}>{limpar.isPending && <Loader2 className="animate-spin" />}Apagar</Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function LinhaToken({ t }: { t: Token }) {
  const qc = useQueryClient();
  const [editar, setEditar] = useState(false);
  const revogar = useMutation({
    mutationFn: () => api(`/api/perfil/mcp/tokens/${t.id}`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Token revogado."); qc.invalidateQueries({ queryKey: CHAVE }); },
    onError: (e) => toast.error((e as Error).message),
  });
  return (
    <li className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0 text-sm">
        <p className="font-medium">{t.nome} <span className="font-mono text-xs font-normal text-texto-2">{t.prefixo}…</span></p>
        <p className="text-xs text-texto-2">
          {t.emitir ? `Pode emitir e cancelar: até ${t.limite_dia} notas por dia, ${brl(t.valor_maximo)} por nota` : "Só consulta e preparo (não emite)"}
          {t.configurar ? " · configura empresas" : ""}
          {" · "}{t.ultimo_uso_em ? `último uso ${formatarDataHora(t.ultimo_uso_em)}` : "nunca usado"}
        </p>
      </div>
      <div className="flex gap-2">
        <Button tamanho="pequeno" onClick={() => setEditar(true)}>Permissões</Button>
        <Button tamanho="pequeno" variante="fantasma" onClick={() => revogar.mutate()} disabled={revogar.isPending}>{revogar.isPending ? <Loader2 className="animate-spin" /> : <Trash2 />} Revogar</Button>
      </div>
      {editar && <EditarToken t={t} fechar={() => setEditar(false)} />}
    </li>
  );
}

function CamposEscopo({ emitir, setEmitir, configurar, setConfigurar, limite, setLimite, maximo, setMaximo }: {
  emitir: boolean; setEmitir: (v: boolean) => void; configurar: boolean; setConfigurar: (v: boolean) => void;
  limite: number; setLimite: (v: number) => void; maximo: number; setMaximo: (v: number) => void;
}) {
  return (
    <div className="space-y-3">
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={configurar} onChange={(e) => setConfigurar(e.target.checked)} />
        <span><span className="font-medium">Permitir cadastrar e configurar empresas</span>
          <span className="block text-xs text-texto-2">O assistente conectado poderá cadastrar CNPJs pela procuração da contabilidade e ajustar regime, município, série e serviços do emissor, sempre em duas etapas. Certificado e senha nunca passam por ele.</span></span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={emitir} onChange={(e) => setEmitir(e.target.checked)} />
        <span><span className="font-medium">Permitir emitir e cancelar notas</span>
          <span className="block text-xs text-texto-2">O assistente conectado poderá emitir e cancelar notas em seu nome, sempre em duas etapas (preparar e confirmar).</span></span>
      </label>
      {emitir && (
        <>
          <Aviso tom="alerta"><span className="flex items-start gap-2"><ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden />Notas em produção têm valor fiscal. Ligue só para um assistente de sua confiança e mantenha os limites baixos.</span></Aviso>
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo rotulo="Notas por dia">{(a) => <Input {...a} type="number" min={1} max={500} value={limite} onChange={(e) => setLimite(Number(e.target.value))} />}</Campo>
            <Campo rotulo="Valor máximo por nota (R$)">{(a) => <Input {...a} type="number" min={1} step="0.01" value={maximo} onChange={(e) => setMaximo(Number(e.target.value))} />}</Campo>
          </div>
        </>
      )}
    </div>
  );
}

function CriarToken({ fechar, criado }: { fechar: () => void; criado: (token: string) => void }) {
  const qc = useQueryClient();
  const [nome, setNome] = useState("");
  const [emitir, setEmitir] = useState(false);
  const [configurar, setConfigurar] = useState(false);
  const [limite, setLimite] = useState(10);
  const [maximo, setMaximo] = useState(5000);
  const criar = useMutation({
    mutationFn: () => api<{ token: string }>("/api/perfil/mcp/tokens", { method: "POST", body: JSON.stringify({ nome, emitir, configurar, limite_dia: limite, valor_maximo: maximo }) }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: CHAVE }); criado(r.token); },
  });
  const enviar = (ev: FormEvent) => { ev.preventDefault(); if (nome.trim()) criar.mutate(); };
  return (
    <Dialog open onOpenChange={(v) => !v && !criar.isPending && fechar()}>
      <DialogContent titulo="Criar token do MCP" descricao="O token vale só para você e para as empresas da sua conta.">
        <form onSubmit={enviar} className="space-y-4">
          <Campo rotulo="Nome" obrigatorio ajuda="Para reconhecer depois, ex.: Claude do notebook">{(a) => <Input {...a} value={nome} onChange={(e) => setNome(e.target.value)} maxLength={80} autoFocus required />}</Campo>
          <CamposEscopo emitir={emitir} setEmitir={setEmitir} configurar={configurar} setConfigurar={setConfigurar} limite={limite} setLimite={setLimite} maximo={maximo} setMaximo={setMaximo} />
          {criar.isError && <Aviso tom="erro">{(criar.error as Error).message}</Aviso>}
          <div className="flex justify-end gap-2">
            <Button type="button" variante="fantasma" onClick={fechar} disabled={criar.isPending}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={criar.isPending || !nome.trim()}>{criar.isPending && <Loader2 className="animate-spin" />}Criar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function EditarToken({ t, fechar }: { t: Token; fechar: () => void }) {
  const qc = useQueryClient();
  const [emitir, setEmitir] = useState(t.emitir);
  const [configurar, setConfigurar] = useState(t.configurar);
  const [limite, setLimite] = useState(t.limite_dia);
  const [maximo, setMaximo] = useState(t.valor_maximo);
  const salvar = useMutation({
    mutationFn: () => api(`/api/perfil/mcp/tokens/${t.id}`, { method: "PUT", body: JSON.stringify({ emitir, configurar, limite_dia: limite, valor_maximo: maximo }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: CHAVE }); toast.success("Permissões salvas."); fechar(); },
  });
  return (
    <Dialog open onOpenChange={(v) => !v && !salvar.isPending && fechar()}>
      <DialogContent titulo={`Permissões: ${t.nome}`}>
        <div className="space-y-4">
          <CamposEscopo emitir={emitir} setEmitir={setEmitir} configurar={configurar} setConfigurar={setConfigurar} limite={limite} setLimite={setLimite} maximo={maximo} setMaximo={setMaximo} />
          {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
          <div className="flex justify-end gap-2">
            <Button variante="fantasma" onClick={fechar} disabled={salvar.isPending}>Cancelar</Button>
            <Button variante="primario" onClick={() => salvar.mutate()} disabled={salvar.isPending}>{salvar.isPending && <Loader2 className="animate-spin" />}Salvar</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
