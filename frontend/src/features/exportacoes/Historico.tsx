import { AlertTriangle, CheckCircle2, Clock, Download, Eye, FileText, Loader2, XCircle } from "lucide-react";
import { useState } from "react";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { formatarData, formatarDataHora } from "@/lib/formato";
import { cn } from "@/lib/utils";

export interface ItemHistorico {
  id: number; empresa_id: number; empresa: string | null;
  status: "fila" | "gerando" | "concluido" | "erro"; descricao: [string, string][]; total_notas: number | null;
  erro: string | null; criado_em: string; arquivo: string | null; disponivel: boolean; relatorio: boolean;
  escopo: "empresa" | "todas" | "selecionadas";
  documento: string; referencia: string; inicio: string | null; fim: string | null; status_notas: string;
  resumo: { nfse?: number; nfe?: number; destinacoes?: Record<string, number> } | null;
}

const TOM_STATUS: Record<string, string> = {
  Autorizada: "bg-autorizada-suave text-autorizada", Cancelada: "bg-cancelada-suave text-cancelada", Rejeitada: "bg-rejeitada-suave text-rejeitada",
  Todas: "border border-borda-forte bg-superficie-2 text-texto",
};

function periodo(x: ItemHistorico) {
  if (!x.inicio && !x.fim) return "Todo o período";
  return `${x.inicio ? formatarData(x.inicio) : "início"} até ${x.fim ? formatarData(x.fim) : "hoje"}`;
}

function Etiqueta({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cn("inline-flex h-6 items-center whitespace-nowrap rounded-md px-2 text-xs font-bold", className)}>{children}</span>;
}

function Resultado({ x }: { x: ItemHistorico }) {
  if (x.status === "gerando") return <Loader2 className="size-4 animate-spin text-destaque" aria-label="Gerando" />;
  if (x.status === "fila") return <Clock className="size-4 text-texto-2" aria-label="Na fila" />;
  if (x.status === "erro") return <XCircle className="size-4 text-cancelada" aria-label="Erro" />;
  if (x.erro) return <AlertTriangle className="size-4 text-rejeitada" aria-label="Pronta, com avisos" />;
  return <CheckCircle2 className="size-4 text-autorizada" aria-label="Pronta" />;
}

function BaixarRelatorio({ x }: { x: ItemHistorico }) {
  if (!x.disponivel || !x.relatorio) return <span className="text-texto-2" aria-label="Sem relatório">—</span>;
  return (
    <a href={`/api/exportacoes/${x.id}/relatorio`} className="toque inline-flex size-8 items-center justify-center rounded-lg text-cancelada hover:bg-superficie-2"
      aria-label={`Baixar o relatório da exportação ${x.id}`} title="Baixar o relatório"><FileText className="size-4" /></a>
  );
}

function BaixarZip({ x }: { x: ItemHistorico }) {
  if (!x.disponivel) return <span className="text-texto-2" aria-label="Ainda sem arquivo">—</span>;
  return (
    <a href={`/api/exportacoes/${x.id}/arquivo`} className="toque inline-flex size-8 items-center justify-center rounded-lg text-destaque hover:bg-superficie-2"
      aria-label={`Baixar o ZIP com os XML da exportação ${x.id}`} title="Baixar o ZIP com os XML"><Download className="size-4" /></a>
  );
}

function Detalhes({ x, fechar }: { x: ItemHistorico; fechar: () => void }) {
  const dest = Object.entries(x.resumo?.destinacoes ?? {});
  return (
    <Dialog open onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo={`Exportação #${x.id}`} descricao={`${x.documento} · pedida em ${formatarDataHora(x.criado_em)}${x.empresa && x.escopo === "empresa" ? ` · ${x.empresa}` : ""}`}>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-sm">
          {x.descricao.map(([k, v]) => (<div key={k} className="contents"><dt className="text-texto-2">{k}</dt><dd>{v}</dd></div>))}
          <dt className="text-texto-2">Total</dt><dd className="font-num">{(x.total_notas ?? 0).toLocaleString("pt-BR")} nota(s)</dd>
        </dl>
        {dest.length > 0 && (
          <div className="mt-4">
            <p className="mb-1.5 text-sm font-medium">NF-e por destinação</p>
            <ul className="divide-y divide-borda rounded-xl border border-borda">
              {dest.map(([d, q]) => (
                <li key={d} className="flex items-center justify-between px-3 py-1.5 text-sm">
                  <span>{d}</span><span className="font-num tabular-nums">{q.toLocaleString("pt-BR")}</span>
                </li>
              ))}
            </ul>
            <p className="mt-1.5 text-xs text-texto-2">A destinação vem do manifesto de cada nota, em NF-e de entrada &gt; DIFAL, ST e antecipação.</p>
          </div>
        )}
        {x.erro && (
          <p className={cn("mt-4 flex items-start gap-1.5 rounded-lg px-2.5 py-1.5 text-xs", x.status === "erro" ? "bg-cancelada-suave" : "bg-rejeitada-suave")}>
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {x.erro}
          </p>
        )}
        {x.arquivo && <p className="mt-3 break-all font-num text-xs text-texto-2">{x.arquivo}</p>}
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          {x.disponivel && x.relatorio && <Button asChild><a href={`/api/exportacoes/${x.id}/relatorio`}><FileText /> Relatório</a></Button>}
          {x.disponivel && <Button variante="primario" asChild><a href={`/api/exportacoes/${x.id}/arquivo`}><Download /> Baixar ZIP</a></Button>}
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Histórico de exportações em tabela (empresa) ou com a coluna de empresas (escritório). */
export function TabelaExportacoes({ itens, carregando, erro, tentarDeNovo, doEscritorio, vazio }: {
  itens: ItemHistorico[] | undefined; carregando: boolean; erro: Error | null; tentarDeNovo: () => void;
  doEscritorio?: boolean; vazio: string;
}) {
  const [aberto, setAberto] = useState<ItemHistorico | null>(null);
  if (carregando) return <Esqueleto className="h-48 w-full" />;
  if (erro) return <EstadoErro mensagem={erro.message} tentarDeNovo={tentarDeNovo} />;
  if (!itens?.length) {
    return <div className="rounded-2xl border border-dashed border-borda-forte bg-superficie px-4 py-10 text-center text-sm text-texto-2">{vazio}</div>;
  }
  const empresas = (x: ItemHistorico) => x.escopo === "todas" ? "Todas" : x.descricao.find(([k]) => k === "Empresas")?.[1].split(" (")[0] ?? "—";
  return (
    <>
      {/* Computador: tabela */}
      <div className="hidden overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 xl:block">
        <table className="w-full text-sm">
          <thead className="border-b border-borda text-left text-xs text-texto-2">
            <tr>
              <th className="px-4 py-3 font-medium">#</th>
              <th className="px-3 py-3 font-medium">Data</th>
              <th className="px-3 py-3 font-medium">Tipo</th>
              {doEscritorio && <th className="px-3 py-3 font-medium">Empresas</th>}
              <th className="px-3 py-3 font-medium">Referência</th>
              <th className="px-3 py-3 font-medium">Período</th>
              <th className="px-3 py-3 text-center font-medium">Status</th>
              <th className="px-3 py-3 text-center font-medium">Total</th>
              <th className="px-2 py-3 text-center font-medium">Relatório</th>
              <th className="px-2 py-3 text-center font-medium">XML</th>
              <th className="px-2 py-3 text-center font-medium">Resultado</th>
              <th className="px-3 py-3 text-center font-medium">Detalhes</th>
            </tr>
          </thead>
          <tbody>
            {itens.map((x) => (
              <tr key={x.id} className="border-b border-borda last:border-0">
                <td className="px-4 py-3"><Etiqueta className="bg-destaque-suave font-num text-destaque">#{x.id}</Etiqueta></td>
                <td className="whitespace-nowrap px-3 py-3 font-num tabular-nums">{formatarDataHora(x.criado_em)}</td>
                <td className="px-3 py-3"><Etiqueta className="bg-superficie-2 text-destaque">{x.documento}</Etiqueta></td>
                {doEscritorio && <td className="px-3 py-3">{empresas(x)}</td>}
                <td className="px-3 py-3">{x.referencia}</td>
                <td className="whitespace-nowrap px-3 py-3 font-num tabular-nums">{periodo(x)}</td>
                <td className="px-3 py-3 text-center"><Etiqueta className={TOM_STATUS[x.status_notas]}>{x.status_notas}</Etiqueta></td>
                <td className="px-3 py-3 text-center"><Etiqueta className="bg-superficie-2 font-num tabular-nums">{x.total_notas === null ? "…" : x.total_notas.toLocaleString("pt-BR")}</Etiqueta></td>
                <td className="px-2 py-3 text-center"><BaixarRelatorio x={x} /></td>
                <td className="px-2 py-3 text-center"><BaixarZip x={x} /></td>
                <td className="px-2 py-3"><span className="flex justify-center"><Resultado x={x} /></span></td>
                <td className="px-3 py-3 text-center">
                  <Button tamanho="icone" className="size-8" aria-label={`Ver os detalhes da exportação ${x.id}`} onClick={() => setAberto(x)}><Eye /></Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Celular e tablet: cartões */}
      <ul className="space-y-2 xl:hidden">
        {itens.map((x) => (
          <li key={x.id} className="rounded-2xl border border-borda bg-superficie p-3.5 shadow-1">
            <div className="flex items-start justify-between gap-3">
              <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                <Etiqueta className="bg-destaque-suave font-num text-destaque">#{x.id}</Etiqueta>
                <Etiqueta className="bg-superficie-2 text-destaque">{x.documento}</Etiqueta>
                <Etiqueta className={TOM_STATUS[x.status_notas]}>{x.status_notas}</Etiqueta>
              </div>
              <Resultado x={x} />
            </div>
            <p className="mt-2 text-sm">{x.referencia} · <span className="font-num">{periodo(x)}</span></p>
            <p className="mt-0.5 text-xs text-texto-2">
              {formatarDataHora(x.criado_em)} · {x.total_notas === null ? "contando…" : `${x.total_notas.toLocaleString("pt-BR")} nota(s)`}
              {doEscritorio && ` · ${empresas(x)}`}
            </p>
            <div className="mt-2.5 flex flex-wrap gap-2">
              {x.disponivel && <Button tamanho="pequeno" variante="primario" asChild><a href={`/api/exportacoes/${x.id}/arquivo`}><Download /> ZIP</a></Button>}
              {x.disponivel && x.relatorio && <Button tamanho="pequeno" asChild><a href={`/api/exportacoes/${x.id}/relatorio`}><FileText /> Relatório</a></Button>}
              <Button tamanho="pequeno" variante="fantasma" onClick={() => setAberto(x)}><Eye /> Detalhes</Button>
            </div>
          </li>
        ))}
      </ul>
      {aberto && <Detalhes x={itens.find((i) => i.id === aberto.id) ?? aberto} fechar={() => setAberto(null)} />}
    </>
  );
}
