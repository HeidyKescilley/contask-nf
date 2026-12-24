import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, Download, History, Loader2, Ban, RotateCcw } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Campo, Input, Select } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { formatarData } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";

interface Soma {
  cobrado: number; recebido: number; aberto: number; vencido: number; estornado: number; cancelado: number;
  cobrancas: number; pagamentos: number;
}
interface Lancamento {
  id: string; escritorio_id: number; escritorio: string | null; tipo: "mensalidade" | "avulsa"; descricao: string | null;
  valor: number; vencimento: string; forma_nome: string | null; situacao: string; situacao_nome: string; pago_em: string | null;
  vencida: boolean; link: string | null;
}
interface Historico {
  de: string; ate: string; escritorio_id: number | null; escritorio: string | null;
  total: Soma & { inadimplencia: number | null; pagos_em_dia: number | null };
  meses: (Soma & { mes: string })[];
  clientes: (Soma & { escritorio_id: number; escritorio: string | null })[];
  lancamentos: Lancamento[];
}

const PAGAS = new Set(["RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH", "DUNNING_RECEIVED"]);
const ESTORNOS = new Set(["REFUNDED", "REFUND_REQUESTED", "REFUND_IN_PROGRESS", "CHARGEBACK_REQUESTED", "CHARGEBACK_DISPUTE", "AWAITING_CHARGEBACK_REVERSAL"]);
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const rotuloMes = (m: string) => `${MESES[Number(m.slice(5, 7)) - 1]}/${m.slice(2, 4)}`;
const hoje = () => new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });
const ATALHOS: { id: string; rotulo: string; faixa: () => [string, string] }[] = [
  { id: "mes", rotulo: "Este mês", faixa: () => { const h = hoje(); return [`${h.slice(0, 7)}-01`, h]; } },
  { id: "3m", rotulo: "3 meses", faixa: () => faixaMeses(3) },
  { id: "12m", rotulo: "12 meses", faixa: () => faixaMeses(12) },
  { id: "ano", rotulo: "Este ano", faixa: () => { const h = hoje(); return [`${h.slice(0, 4)}-01-01`, h]; } },
];
function faixaMeses(n: number): [string, string] {
  const h = hoje();
  const d = new Date(Number(h.slice(0, 4)), Number(h.slice(5, 7)) - 1 - (n - 1), 1);
  return [`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`, h];
}

function SeloLancamento({ c }: { c: Lancamento }) {
  if (PAGAS.has(c.situacao)) return <Selo tom="ok" icone={CheckCircle2}>Paga{c.pago_em && ` em ${formatarData(c.pago_em)}`}</Selo>;
  if (c.vencida) return <Selo tom="erro" icone={Clock}>Vencida</Selo>;
  if (c.situacao === "PENDING") return <Selo tom="destaque" icone={Clock}>Em aberto</Selo>;
  if (ESTORNOS.has(c.situacao)) return <Selo tom="alerta" icone={RotateCcw}>{c.situacao_nome}</Selo>;
  return <Selo tom="neutro" icone={Ban}>{c.situacao_nome}</Selo>;
}

/** Histórico de cobrança e recebimento, geral ou de um cliente, por período (Administração > Cobranças). */
export function HistoricoCobrancas({ contas, cliente, aoTrocarCliente }: {
  contas: { id: number; nome: string }[]; cliente: number | null; aoTrocarCliente: (id: number | null) => void;
}) {
  const [faixa, setFaixa] = useState<[string, string]>(() => faixaMeses(12));
  const [baixando, setBaixando] = useState(false);
  const [de, ate] = faixa;
  const valido = !!de && !!ate && de <= ate;
  const params = `de=${de}&ate=${ate}${cliente ? `&escritorio_id=${cliente}` : ""}`;
  const q = useQuery({
    queryKey: ["admin", "cobrancas", "historico", de, ate, cliente],
    queryFn: () => api<Historico>(`/api/admin/cobrancas/historico?${params}`),
    enabled: valido,
  });
  const baixar = async () => {
    setBaixando(true);
    try {
      const r = await fetch(`/api/admin/cobrancas/historico?${params}&formato=csv`, { credentials: "include" });
      if (!r.ok) throw new Error("Não deu para gerar a planilha.");
      const url = URL.createObjectURL(await r.blob());
      const a = Object.assign(document.createElement("a"), { href: url, download: `cobrancas_${de}_${ate}.csv` });
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBaixando(false);
    }
  };
  const h = q.data;
  const maior = Math.max(1, ...(h?.meses ?? []).flatMap((m) => [m.cobrado, m.recebido]));
  const atalho = ATALHOS.find((a) => { const [x, y] = a.faixa(); return x === de && y === ate; })?.id;

  return (
    <div className="space-y-4">
      <div className="space-y-3 rounded-2xl border border-borda bg-superficie p-4 shadow-1">
        <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_10.5rem_10.5rem]">
          <Campo rotulo="Cliente">
            {(p) => <Select {...p} value={cliente ?? ""} onChange={(e) => aoTrocarCliente(e.target.value ? Number(e.target.value) : null)}>
              <option value="">Todos os clientes</option>
              {contas.map((c) => <option key={c.id} value={c.id}>{c.nome}</option>)}
            </Select>}
          </Campo>
          <Campo rotulo="De">{(p) => <Input {...p} type="date" value={de} max={ate} onChange={(e) => setFaixa([e.target.value, ate])} />}</Campo>
          <Campo rotulo="Até">{(p) => <Input {...p} type="date" value={ate} min={de} onChange={(e) => setFaixa([de, e.target.value])} />}</Campo>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Períodos prontos">
            {ATALHOS.map((a) => (
              <Button key={a.id} tamanho="pequeno" variante={atalho === a.id ? "primario" : "secundario"} aria-pressed={atalho === a.id}
                onClick={() => setFaixa(a.faixa())}>{a.rotulo}</Button>
            ))}
          </div>
          <Button tamanho="pequeno" onClick={baixar} disabled={!valido || baixando || !h?.lancamentos.length}>
            {baixando ? <Loader2 className="animate-spin" /> : <Download />} Baixar planilha
          </Button>
        </div>
      </div>

      {!valido && <EstadoVazio icone={History} titulo="Confira o período">A data inicial precisa ser antes da final.</EstadoVazio>}
      {valido && q.isLoading && <Esqueleto className="h-72 w-full" />}
      {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
      {h && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Total rotulo="Cobrado" valor={h.total.cobrado} detalhe={`${h.total.cobrancas} cobrança${h.total.cobrancas === 1 ? "" : "s"} com vencimento no período`} />
            <Total rotulo="Recebido" valor={h.total.recebido} detalhe={`${h.total.pagamentos} pagamento${h.total.pagamentos === 1 ? "" : "s"}${h.total.pagos_em_dia != null ? ` · ${h.total.pagos_em_dia}% em dia` : ""}`} />
            <Total rotulo="Em aberto" valor={h.total.aberto} detalhe="Ainda não pago" />
            <Total rotulo="Vencido" valor={h.total.vencido} alerta={h.total.vencido > 0}
              detalhe={h.total.inadimplencia != null ? `${h.total.inadimplencia}% do cobrado` : "Nada cobrado no período"} />
          </div>
          {(h.total.estornado > 0 || h.total.cancelado > 0) && (
            <p className="text-sm text-texto-2">
              {h.total.estornado > 0 && <>Estornado ou contestado: <span className="font-num tabular-nums text-texto">{moeda(h.total.estornado)}</span>. </>}
              {h.total.cancelado > 0 && <>Cancelado (não entra no cobrado): <span className="font-num tabular-nums text-texto">{moeda(h.total.cancelado)}</span>.</>}
            </p>
          )}

          <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-medium">Mês a mês{h.escritorio && ` · ${h.escritorio}`}</h2>
              <div className="flex gap-4 text-xs text-texto-2">
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-primaria/30" aria-hidden /> Cobrado (pelo vencimento)</span>
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-primaria" aria-hidden /> Recebido (pela data do pagamento)</span>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="text-left text-xs text-texto-2">
                  <tr><th className="py-1.5 pr-3 font-medium">Mês</th><th className="pr-3 font-medium">Cobrado</th><th className="pr-3 font-medium">Recebido</th>
                    <th className="pr-3 font-medium">Em aberto</th><th className="pr-3 font-medium">Vencido</th><th className="w-1/3 font-medium"><span className="sr-only">Gráfico</span></th></tr>
                </thead>
                <tbody className="font-num tabular-nums">
                  {h.meses.map((m) => (
                    <tr key={m.mes} className="border-t border-borda">
                      <td className="py-2 pr-3 font-sans">{rotuloMes(m.mes)}</td>
                      <td className="pr-3">{moeda(m.cobrado)}</td>
                      <td className="pr-3">{moeda(m.recebido)}</td>
                      <td className="pr-3 text-texto-2">{m.aberto ? moeda(m.aberto) : "–"}</td>
                      <td className={cn("pr-3", m.vencido ? "text-rejeitada" : "text-texto-2")}>{m.vencido ? moeda(m.vencido) : "–"}</td>
                      <td aria-hidden>
                        <div className="space-y-0.5" title={`Cobrado ${moeda(m.cobrado)} · recebido ${moeda(m.recebido)}`}>
                          <div className="h-1.5 rounded-r bg-primaria/30" style={{ width: `${(m.cobrado / maior) * 100}%` }} />
                          <div className="h-1.5 rounded-r bg-primaria" style={{ width: `${(m.recebido / maior) * 100}%` }} />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot className="font-num font-bold tabular-nums">
                  <tr className="border-t border-borda-forte">
                    <td className="py-2 pr-3 font-sans">Total</td><td className="pr-3">{moeda(h.total.cobrado)}</td><td className="pr-3">{moeda(h.total.recebido)}</td>
                    <td className="pr-3">{moeda(h.total.aberto)}</td><td className="pr-3">{moeda(h.total.vencido)}</td><td />
                  </tr>
                </tfoot>
              </table>
            </div>
          </section>

          {!cliente && h.clientes.length > 0 && (
            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 font-medium">Por cliente</h2>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm">
                  <thead className="text-left text-xs text-texto-2">
                    <tr><th className="py-1.5 pr-3 font-medium">Cliente</th><th className="pr-3 font-medium">Cobrado</th><th className="pr-3 font-medium">Recebido</th>
                      <th className="pr-3 font-medium">Em aberto</th><th className="pr-3 font-medium">Vencido</th><th className="font-medium"><span className="sr-only">Ação</span></th></tr>
                  </thead>
                  <tbody className="font-num tabular-nums">
                    {h.clientes.map((c) => (
                      <tr key={c.escritorio_id} className="border-t border-borda">
                        <td className="py-2 pr-3 font-sans">{c.escritorio ?? `Conta ${c.escritorio_id}`}</td>
                        <td className="pr-3">{moeda(c.cobrado)}</td><td className="pr-3">{moeda(c.recebido)}</td>
                        <td className="pr-3 text-texto-2">{c.aberto ? moeda(c.aberto) : "–"}</td>
                        <td className={cn("pr-3", c.vencido ? "text-rejeitada" : "text-texto-2")}>{c.vencido ? moeda(c.vencido) : "–"}</td>
                        <td className="text-right font-sans"><Button tamanho="pequeno" variante="fantasma" onClick={() => aoTrocarCliente(c.escritorio_id)}>Ver histórico</Button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section>
            <h2 className="mb-3 font-medium">Cobranças do período</h2>
            {h.lancamentos.length === 0 ? (
              <EstadoVazio icone={History} titulo="Nenhuma cobrança no período">Nenhuma cobrança venceu ou foi paga entre {formatarData(de)} e {formatarData(ate)}.</EstadoVazio>
            ) : (
              <ul className="divide-y divide-borda rounded-2xl border border-borda bg-superficie shadow-1">
                {h.lancamentos.map((c) => (
                  <li key={c.id} className="flex flex-col gap-1 p-3 sm:flex-row sm:items-center sm:gap-4">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {!cliente && <span className="font-medium">{c.escritorio ?? `Conta ${c.escritorio_id}`}</span>}
                        <span className="text-sm text-texto-2">{c.tipo === "mensalidade" ? "Mensalidade" : "Avulsa"}{c.descricao && ` · ${c.descricao}`}</span>
                      </div>
                      <div className="text-xs text-texto-2">Vence em {formatarData(c.vencimento)}{c.forma_nome && ` · ${c.forma_nome}`}</div>
                    </div>
                    <span className="font-num font-semibold tabular-nums">{moeda(c.valor)}</span>
                    <span className="self-start sm:self-auto"><SeloLancamento c={c} /></span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function Total({ rotulo, valor, detalhe, alerta }: { rotulo: string; valor: number; detalhe: string; alerta?: boolean }) {
  return (
    <div className={cn("rounded-2xl border border-borda bg-superficie p-4 shadow-1", alerta && "border-rejeitada/40 bg-rejeitada-suave")}>
      <div className="text-sm text-texto-2">{rotulo}</div>
      <div className="mt-1 font-num text-xl font-bold tabular-nums sm:text-2xl">{moeda(valor)}</div>
      <div className="mt-0.5 text-xs text-texto-2">{detalhe}</div>
    </div>
  );
}
