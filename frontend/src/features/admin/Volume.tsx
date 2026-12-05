import { useQuery } from "@tanstack/react-query";
import { Database, FileCheck2, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Input } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";
import { cn } from "@/lib/utils";
import { SeloTipoConta } from "@/components/selos";

interface Contagem { xmls: number; xmls_mes: number; emitidas: number; emitidas_mes: number; homologacao: number }
/** Só números do escritório: as empresas (clientes dos nossos clientes) não aparecem na administração. */
interface EscritorioVol extends Contagem { id: number; nome: string; tipo: string; situacao: string; empresas: number }
interface Volume { totais: Contagem; inicio_mes: string; escritorios: EscritorioVol[] }

const n = (v: number) => v.toLocaleString("pt-BR");
const normal = (t: string) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

function Contador({ icone: I, rotulo, total, mes, detalhe }: { icone: typeof Database; rotulo: string; total: number; mes: number; detalhe: string }) {
  return (
    <div className="rounded-xl border border-borda bg-superficie shadow-1 p-5">
      <p className="flex items-center gap-2 text-sm text-texto-2"><I className="size-4" aria-hidden />{rotulo}</p>
      <p className="mt-2 font-num text-3xl font-semibold tabular-nums">{n(total)}</p>
      <p className="mt-1 text-sm text-texto-2"><span className="font-num tabular-nums text-texto">{n(mes)}</span> neste mês</p>
      <p className="mt-2 text-xs text-texto-2">{detalhe}</p>
    </div>
  );
}

function Num({ v, fraco }: { v: number; fraco?: boolean }) {
  return <span className={cn("font-num tabular-nums", (!v || fraco) && "text-texto-2")}>{v ? n(v) : "—"}</span>;
}

/** Volume da plataforma: XMLs capturados do ADN e notas emitidas pelo Contask NF, no total e por escritório. */
export function Volume() {
  const sessao = useSessaoAdmin();
  const q = useQuery({ queryKey: ["admin", "volume"], queryFn: () => api<Volume>("/api/admin/volume"), enabled: !!sessao.data?.usuario });
  const [busca, setBusca] = useState("");

  const filtrados = useMemo(() => {
    const t = normal(busca.trim());
    const lista = q.data?.escritorios ?? [];
    return t ? lista.filter((e) => normal(e.nome).includes(t)) : lista;
  }, [q.data, busca]);

  return (
    <>
      <Cabecalho titulo="Volume" descricao="XMLs capturados do ADN e notas emitidas pelo Contask NF, no total e por escritório (conta de cliente)." />
      {q.isLoading || sessao.isLoading ? (
        <div className="space-y-4"><div className="grid gap-4 sm:grid-cols-2"><Esqueleto className="h-36" /><Esqueleto className="h-36" /></div><Esqueleto className="h-80" /></div>
      ) : q.isError ? (
        <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
      ) : q.data && (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <Contador icone={Database} rotulo="XMLs capturados" total={q.data.totais.xmls} mes={q.data.totais.xmls_mes}
              detalhe="Notas e eventos recebidos do ADN, desde o início. No mês: o que veio nas buscas do mês (conta para o plano)." />
            <Contador icone={FileCheck2} rotulo="Notas emitidas pelo Contask NF" total={q.data.totais.emitidas} mes={q.data.totais.emitidas_mes}
              detalhe={`NFS-e de produção (inclui as canceladas depois). Homologação, à parte: ${n(q.data.totais.homologacao)}.`} />
          </div>

          <div className="rounded-xl border border-borda bg-superficie shadow-1">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borda p-4">
              <div>
                <h2 className="text-sm font-medium">Por escritório</h2>
                <p className="mt-0.5 text-xs text-texto-2">Só o total de cada conta. As empresas dos clientes não aparecem aqui.</p>
              </div>
              <div className="relative w-full sm:w-72">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
                <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Buscar escritório" aria-label="Buscar escritório" className="pl-8" />
              </div>
            </div>
            {!q.data.escritorios.length ? (
              <div className="p-6"><EstadoVazio icone={Database} titulo="Nenhum escritório ainda">Os contadores aparecem quando houver clientes.</EstadoVazio></div>
            ) : !filtrados.length ? (
              <p className="p-6 text-sm text-texto-2">Nada encontrado para “{busca}”.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[44rem] text-sm">
                  <thead>
                    <tr className="whitespace-nowrap border-b border-borda text-left text-xs text-texto-2">
                      <th className="px-4 py-2 font-medium">Escritório</th>
                      <th className="px-3 py-2 text-right font-medium">Empresas</th>
                      <th className="px-3 py-2 text-right font-medium">XMLs (total)</th>
                      <th className="px-3 py-2 text-right font-medium">XMLs no mês</th>
                      <th className="px-3 py-2 text-right font-medium">Emitidas (total)</th>
                      <th className="px-3 py-2 text-right font-medium">Emitidas no mês</th>
                      <th className="px-4 py-2 text-right font-medium">Homologação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtrados.map((e) => (
                      <tr key={e.id} className="border-b border-borda last:border-0">
                        <td className="whitespace-nowrap px-4 py-2 font-medium"><span className="inline-flex items-center gap-2">{e.nome} <SeloTipoConta tipo={e.tipo} /></span></td>
                        <td className="px-3 py-2 text-right"><Num v={e.empresas} fraco /></td>
                        <td className="px-3 py-2 text-right"><Num v={e.xmls} /></td>
                        <td className="px-3 py-2 text-right"><Num v={e.xmls_mes} /></td>
                        <td className="px-3 py-2 text-right"><Num v={e.emitidas} /></td>
                        <td className="px-3 py-2 text-right"><Num v={e.emitidas_mes} /></td>
                        <td className="px-4 py-2 text-right"><Num v={e.homologacao} fraco /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}
