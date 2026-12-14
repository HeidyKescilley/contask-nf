import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertOctagon, Loader2, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Select, estiloCampo } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";
import { cn } from "@/lib/utils";

interface Catalogo { codigo: string; titulo: string; causa: string; solucao: string; quem: string; quem_rotulo: string; previne: boolean }
type Situacao = "novo" | "analise" | "resolvido";
interface Grupo {
  codigo: string; total: number; escritorios: number; empresas: number; resolvidas: number; ultimo: string;
  ultima_mensagem: string | null; canais: string[]; tendencia: number[]; situacao: Situacao; anotacao: string | null;
  catalogo: Catalogo | null;
}
interface Lista { dias: number; total: number; grupos: Grupo[] }
interface Ocorrencia {
  id: number; em: string; escritorio: string; empresa: string; empresa_cnpj: string | null; canal: string; ambiente: number;
  origem: string; mensagem: string | null; resolvida_em: string | null;
}
interface Detalhe { codigo: string; catalogo: Catalogo | null; situacao: Situacao; anotacao: string | null; ocorrencias: Ocorrencia[] }

const SITUACAO: Record<Situacao, string> = { novo: "Novo", analise: "Em análise", resolvido: "Resolvido" };
const ORIGEM: Record<string, string> = { tela: "Tela", api: "API", recorrente: "Recorrente", assistente: "Assistente", mcp: "MCP" };
const n = (v: number) => v.toLocaleString("pt-BR");

function Tendencia({ valores }: { valores: number[] }) {
  const max = Math.max(...valores, 1);
  return (
    <div className="flex h-6 items-end gap-[2px]" role="img" aria-label={`Últimos 14 dias: ${valores.join(", ")}`}>
      {valores.map((v, i) => (
        <span key={i} className={cn("w-1.5 rounded-t-sm", v ? "bg-cancelada/70" : "bg-superficie-2")}
          style={{ height: `${Math.max((v / max) * 100, 8)}%` }} />
      ))}
    </div>
  );
}

function SeloSituacao({ s }: { s: Situacao }) {
  return (
    <span className={cn("rounded-full px-2 py-0.5 text-xs font-medium",
      s === "novo" && "bg-cancelada-suave text-cancelada", s === "analise" && "bg-rejeitada-suave text-texto",
      s === "resolvido" && "bg-superficie-2 text-texto-2")}>{SITUACAO[s]}</span>
  );
}

/** Monitor de erros de emissão: rejeições agrupadas por código, para agir antes de o cliente pedir ajuda. */
export function ErrosEmissao() {
  const sessao = useSessaoAdmin();
  const [dias, setDias] = useState(30);
  const [aberto, setAberto] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["admin", "erros", dias], queryFn: () => api<Lista>(`/api/admin/erros?dias=${dias}`), enabled: !!sessao.data?.usuario });
  return (
    <>
      <Cabecalho titulo="Erros de emissão" descricao="Rejeições da Sefin Nacional e do ISSNet, agrupadas por código, com escritório e empresa prestadora (sem dados do tomador)."
        acoes={
          <Select value={dias} onChange={(e) => setDias(Number(e.target.value))} aria-label="Período" className="w-40">
            <option value={7}>Últimos 7 dias</option><option value={30}>Últimos 30 dias</option><option value={90}>Últimos 90 dias</option>
          </Select>
        } />
      {q.isLoading || sessao.isLoading ? <Esqueleto className="h-80" />
        : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
        : !q.data?.grupos.length ? (
          <EstadoVazio icone={AlertOctagon} titulo="Nenhum erro de emissão no período">As rejeições aparecem aqui assim que acontecem.</EstadoVazio>
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1">
            <table className="w-full min-w-[52rem] text-sm">
              <thead>
                <tr className="whitespace-nowrap border-b border-borda text-left text-xs text-texto-2">
                  <th className="px-4 py-2 font-medium">Código</th>
                  <th className="px-3 py-2 font-medium">Erro</th>
                  <th className="px-3 py-2 text-right font-medium">Vezes</th>
                  <th className="px-3 py-2 text-right font-medium">Escritórios</th>
                  <th className="px-3 py-2 text-right font-medium">Resolvidas</th>
                  <th className="px-3 py-2 font-medium">14 dias</th>
                  <th className="px-3 py-2 font-medium">Último</th>
                  <th className="px-4 py-2 font-medium">Situação</th>
                </tr>
              </thead>
              <tbody>
                {q.data.grupos.map((g) => (
                  <tr key={g.codigo} className="cursor-pointer border-b border-borda last:border-0 hover:bg-superficie-2" onClick={() => setAberto(g.codigo)}>
                    <td className="px-4 py-2 font-num font-medium">
                      <button className="hover:underline" onClick={() => setAberto(g.codigo)}>{g.codigo}</button>
                    </td>
                    <td className="max-w-[22rem] px-3 py-2">
                      {g.catalogo ? <span>{g.catalogo.titulo}</span>
                        : <span className="font-medium text-cancelada">Sem catálogo</span>}
                      {g.ultima_mensagem && <p className="truncate text-xs text-texto-2">{g.ultima_mensagem}</p>}
                    </td>
                    <td className="px-3 py-2 text-right font-num tabular-nums">{n(g.total)}</td>
                    <td className="px-3 py-2 text-right font-num tabular-nums">{n(g.escritorios)}</td>
                    <td className="px-3 py-2 text-right font-num tabular-nums text-texto-2">{n(g.resolvidas)}</td>
                    <td className="px-3 py-2"><Tendencia valores={g.tendencia} /></td>
                    <td className="whitespace-nowrap px-3 py-2 text-texto-2">{formatarDataHora(g.ultimo)}</td>
                    <td className="px-4 py-2"><SeloSituacao s={g.situacao} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      {aberto && <DetalheErro codigo={aberto} dias={dias} fechar={() => setAberto(null)} />}
    </>
  );
}

function DetalheErro({ codigo, dias, fechar }: { codigo: string; dias: number; fechar: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "erro", codigo, dias], queryFn: () => api<Detalhe>(`/api/admin/erros/${encodeURIComponent(codigo)}?dias=${dias}`) });
  const [situacao, setSituacao] = useState<Situacao>("novo");
  const [anotacao, setAnotacao] = useState("");
  useEffect(() => { if (q.data) { setSituacao(q.data.situacao); setAnotacao(q.data.anotacao ?? ""); } }, [q.data]);
  const salvar = useMutation({
    mutationFn: () => api(`/api/admin/erros/${encodeURIComponent(codigo)}`, { method: "PUT", body: JSON.stringify({ situacao, anotacao }) }),
    onSuccess: () => { toast.success("Acompanhamento salvo."); qc.invalidateQueries({ queryKey: ["admin", "erros"] }); qc.invalidateQueries({ queryKey: ["admin", "erro", codigo] }); },
    onError: (e) => toast.error((e as Error).message),
  });
  const diag = useMutation({ mutationFn: () => api<{ texto: string }>(`/api/admin/erros/${encodeURIComponent(codigo)}/diagnostico`, { method: "POST" }) });
  const c = q.data?.catalogo;
  return (
    <Dialog open onOpenChange={(v) => !v && fechar()}>
      <DialogContent largo titulo={`Erro ${codigo}`} descricao={c ? c.titulo : "Código sem catálogo: entender a causa e cadastrar a solução."}>
        {q.isLoading ? <Esqueleto className="h-60" /> : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} /> : q.data && (
          <div className="space-y-4">
            {c && (
              <div className="rounded-xl border border-borda bg-superficie-2/50 p-3 text-sm">
                <p><span className="text-texto-2">Causa:</span> {c.causa}</p>
                <p className="mt-1"><span className="text-texto-2">Solução:</span> {c.solucao}</p>
                <p className="mt-1 text-xs text-texto-2">Quem resolve: {c.quem_rotulo}{c.previne ? ". O Contask já barra ou corrige antes de enviar." : "."}</p>
              </div>
            )}
            <div className="grid gap-3 sm:grid-cols-[12rem_1fr]">
              <Campo rotulo="Situação">{(a) => (
                <Select {...a} value={situacao} onChange={(e) => setSituacao(e.target.value as Situacao)}>
                  {Object.entries(SITUACAO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </Select>
              )}</Campo>
              <Campo rotulo="Anotação">{(a) => (
                <textarea {...a} rows={2} maxLength={2000} value={anotacao} onChange={(e) => setAnotacao(e.target.value)} className={cn(estiloCampo, "h-auto py-2")} />
              )}</Campo>
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              <Button variante="secundario" onClick={() => diag.mutate()} disabled={diag.isPending}>
                {diag.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} Diagnóstico com IA
              </Button>
              <Button variante="primario" onClick={() => salvar.mutate()} disabled={salvar.isPending}>
                {salvar.isPending && <Loader2 className="animate-spin" />} Salvar
              </Button>
            </div>
            {diag.isError && <Aviso tom="erro">{(diag.error as Error).message}</Aviso>}
            {diag.data && (
              <Aviso tom="info">
                <p className="text-xs text-texto-2">Sugestão da IA (sem dados do tomador). Confira antes de agir.</p>
                <p className="mt-1 whitespace-pre-wrap">{diag.data.texto}</p>
              </Aviso>
            )}
            <div className="max-h-80 overflow-auto rounded-xl border border-borda">
              <table className="w-full min-w-[44rem] text-sm">
                <thead className="sticky top-0 bg-superficie">
                  <tr className="whitespace-nowrap border-b border-borda text-left text-xs text-texto-2">
                    <th className="px-3 py-2 font-medium">Quando</th><th className="px-3 py-2 font-medium">Escritório</th>
                    <th className="px-3 py-2 font-medium">Empresa</th><th className="px-3 py-2 font-medium">Canal</th>
                    <th className="px-3 py-2 font-medium">Origem</th><th className="px-3 py-2 font-medium">Mensagem</th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.ocorrencias.map((o) => (
                    <tr key={o.id} className="border-b border-borda align-top last:border-0">
                      <td className="whitespace-nowrap px-3 py-2">{formatarDataHora(o.em)}
                        {o.resolvida_em && <p className="text-xs text-autorizada">resolvida</p>}</td>
                      <td className="px-3 py-2">{o.escritorio}</td>
                      <td className="px-3 py-2">{o.empresa}</td>
                      <td className="whitespace-nowrap px-3 py-2">{o.canal === "issnet_df" ? "ISSNet DF" : "Sefin"}{o.ambiente === 2 ? " (homolog.)" : ""}</td>
                      <td className="px-3 py-2">{ORIGEM[o.origem] ?? o.origem}</td>
                      <td className="px-3 py-2 text-xs text-texto-2">{o.mensagem ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
