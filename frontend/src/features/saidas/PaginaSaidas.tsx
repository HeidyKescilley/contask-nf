import { Ban, BadgeCheck, CopyPlus, FileCode2, FileText, FileUp, MoreHorizontal, PackageCheck, Search, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/campos";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Paginacao, TabelaEsqueleto } from "@/features/entradas/PaginaEntradas";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { formatarDataHora, formatarDoc } from "@/lib/formato";
import { moeda, periodo } from "@/lib/notas";
import { linkDuplicar, useSaidas, type NotaSaida } from "@/lib/saidas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";

const SITUACOES = [{ id: "", rotulo: "Todas" }, { id: "autorizada", rotulo: "Autorizadas" }, { id: "cancelada", rotulo: "Canceladas" }];
const ATALHOS = [
  { id: "mes", rotulo: "Este mês" }, { id: "mes_passado", rotulo: "Mês passado" },
  { id: "trimestre", rotulo: "Trimestre" }, { id: "ano", rotulo: "Ano" },
] as const;
const TITULO = "NF-e de saída";
const DESCRICAO = "Notas de mercadoria que a empresa emitiu em outro sistema, enviadas por XML. Dá para duplicar qualquer uma no emissor.";

function useFiltrosUrl() {
  const [p, setP] = useSearchParams();
  const definir = (mud: Record<string, string | null>, manterPagina = false) =>
    setP((atual) => {
      const n = new URLSearchParams(atual);
      for (const [k, v] of Object.entries(mud)) v ? n.set(k, v) : n.delete(k);
      if (!manterPagina) n.delete("page");
      return n;
    }, { replace: true });
  return { q: p.get("q") ?? "", inicio: p.get("inicio") ?? "", fim: p.get("fim") ?? "", situacao: p.get("situacao") ?? "",
    page: Number(p.get("page")) || 1, definir };
}

export function PaginaSaidas() {
  const { empresa, carregando } = useEmpresaSelecionada();
  const f = useFiltrosUrl();
  const [busca, setBusca] = useState(f.q);
  useEffect(() => setBusca(f.q), [f.q]);
  useEffect(() => {
    const t = setTimeout(() => { if (busca !== f.q) f.definir({ q: busca.trim() || null }); }, 300);
    return () => clearTimeout(t);
  }, [busca]); // eslint-disable-line react-hooks/exhaustive-deps
  const filtros = useMemo(() => ({ q: f.q, inicio: f.inicio, fim: f.fim, situacao: f.situacao, page: f.page }),
    [f.q, f.inicio, f.fim, f.situacao, f.page]);
  const lista = useSaidas(empresa?.id, filtros);

  if (carregando) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><EstadoSemEmpresa icone={PackageCheck} /></>;

  const temFiltro = !!(f.q || f.inicio || f.fim || f.situacao);
  const d = lista.data;
  const atalhoAtivo = ATALHOS.find((a) => { const [i, fi] = periodo(a.id); return i === f.inicio && fi === f.fim; })?.id;

  return (
    <>
      <Cabecalho titulo={TITULO} descricao={DESCRICAO}
        acoes={<Button asChild variante="secundario"><Link to="/exportacoes"><FileUp /> Enviar XMLs</Link></Button>} />

      <div className="mb-4 space-y-3">
        <div className="flex flex-col gap-2 lg:flex-row lg:flex-wrap lg:items-center">
          <div className="relative w-full lg:w-[340px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
            <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Chave, número, valor (1.234,56) ou cliente"
              className="pl-9 pr-9" aria-label="Buscar notas de saída" />
            {busca && (
              <button onClick={() => { setBusca(""); f.definir({ q: null }); }} className="absolute right-1 top-1/2 flex size-8 -translate-y-1/2 items-center justify-center rounded-lg text-texto-2 hover:bg-superficie-2 hover:text-texto" aria-label="Limpar busca">
                <X className="size-4" />
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:flex sm:items-center">
            <Input type="date" value={f.inicio} onChange={(e) => f.definir({ inicio: e.target.value || null })} className="sm:w-[150px]" aria-label="Emissão a partir de" />
            <Input type="date" value={f.fim} onChange={(e) => f.definir({ fim: e.target.value || null })} className="sm:w-[150px]" aria-label="Emissão até" />
          </div>
          <Segmentado rotulo="Atalhos de período" pequeno valor={atalhoAtivo} aoTrocar={(id) => { const [i, fi] = periodo(id); f.definir({ inicio: i, fim: fi }); }}
            itens={ATALHOS.map((a) => ({ id: a.id, rotulo: a.rotulo }))} className="self-start" />
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <Segmentado rotulo="Situação" valor={f.situacao} aoTrocar={(id) => f.definir({ situacao: id || null })} itens={SITUACOES} />
          {temFiltro && (
            <button onClick={() => { setBusca(""); f.definir({ q: null, inicio: null, fim: null, situacao: null }); }} className="h-8 rounded-lg px-1 text-[13px] font-medium text-destaque hover:underline">
              Limpar filtros
            </button>
          )}
          <div className="w-full text-sm text-texto-2 sm:ml-auto sm:w-auto" aria-live="polite">
            {d && (
              <>
                <span className="font-num font-medium text-texto">{d.total.toLocaleString("pt-BR")}</span> nota{d.total === 1 ? "" : "s"}
                {" · "}<span className="font-num font-medium text-texto">{moeda(d.totais.valor_autorizado)}</span> autorizado
              </>
            )}
          </div>
        </div>
      </div>

      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.isLoading && <TabelaEsqueleto />}
      {d && d.total === 0 && (
        <EstadoVazio icone={PackageCheck} titulo={temFiltro ? "Nenhuma nota com esses filtros" : "Nenhuma NF-e de saída ainda"}>
          {temFiltro ? "Tente outro período, situação ou termo de busca."
            : "Envie em Exportações os XMLs das NF-e que a empresa emitiu em outro sistema (soltos, em ZIP ou RAR). As emitidas pelo Contask ficam no Emissor NF-e."}
        </EstadoVazio>
      )}
      {d && d.total > 0 && (
        <>
          <div className={cn("hidden overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 lg:block", lista.isFetching && "opacity-70")}>
            <table className="w-full text-sm">
              <thead className="bg-superficie-2 text-left text-xs font-medium text-texto-2">
                <tr>
                  <th className="px-3 py-2.5">Número</th>
                  <th className="px-3 py-2.5">Emissão</th>
                  <th className="px-3 py-2.5">Cliente</th>
                  <th className="hidden px-3 py-2.5 xl:table-cell">Natureza</th>
                  <th className="px-3 py-2.5 text-right">Valor</th>
                  <th className="px-3 py-2.5">Situação</th>
                  <th className="w-12 px-3 py-2.5"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borda">
                {d.itens.map((n) => (
                  <tr key={n.id} className="hover:bg-superficie-2/60">
                    <td className="px-3 py-2.5"><div className="font-medium">nº {n.numero ?? "—"}</div><div className="text-xs text-texto-2">Série {n.serie ?? "—"}</div></td>
                    <td className="whitespace-nowrap px-3 py-2.5 font-num">{formatarDataHora(n.data_emissao)}</td>
                    <td className="max-w-[240px] px-3 py-2.5">
                      <div className="truncate font-medium">{n.destinatario_nome || "Sem destinatário"}</div>
                      <div className="text-xs text-texto-2">{n.destinatario_doc ? formatarDoc(n.destinatario_doc) : "—"}{n.destinatario_uf ? ` · ${n.destinatario_uf}` : ""}</div>
                    </td>
                    <td className="hidden max-w-[220px] truncate px-3 py-2.5 text-texto-2 xl:table-cell">{n.natureza ?? "—"}</td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-num font-medium">{moeda(n.valor_total)}</td>
                    <td className="px-3 py-2.5"><SeloSituacao n={n} /></td>
                    <td className="px-3 py-2.5"><Acoes n={n} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="space-y-2 lg:hidden">
            {d.itens.map((n) => (
              <li key={n.id} className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="font-medium">nº {n.numero ?? "—"} <span className="text-xs font-normal text-texto-2">série {n.serie ?? "—"}</span></div>
                    <div className="truncate text-sm">{n.destinatario_nome || "Sem destinatário"}</div>
                    <div className="text-xs text-texto-2 font-num">{formatarDataHora(n.data_emissao)}</div>
                  </div>
                  <Acoes n={n} />
                </div>
                <div className="mt-2 flex items-center justify-between gap-2">
                  <SeloSituacao n={n} />
                  <span className="font-num font-medium">{moeda(n.valor_total)}</span>
                </div>
              </li>
            ))}
          </ul>
          <Paginacao pagina={d.pagina} paginas={Math.max(1, Math.ceil(d.total / d.por_pagina))} total={d.total} limite={d.por_pagina}
            ir={(p) => f.definir({ page: p > 1 ? String(p) : null }, true)} />
        </>
      )}
    </>
  );
}

function SeloSituacao({ n }: { n: NotaSaida }) {
  if (n.situacao === "cancelada") return <Selo tom="erro" icone={Ban}>Cancelada</Selo>;
  return <Selo tom="ok" icone={BadgeCheck}>Autorizada</Selo>;
}

function Acoes({ n }: { n: NotaSaida }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button tamanho="icone" variante="fantasma" aria-label={`Ações da NF-e nº ${n.numero ?? ""}`}><MoreHorizontal /></Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem asChild><Link to={linkDuplicar(n)}><CopyPlus /> Duplicar no emissor</Link></DropdownMenuItem>
        <DropdownMenuItem asChild><a href={`/api/saidas/${n.id}/danfe`} target="_blank" rel="noreferrer"><FileText /> Ver DANFE</a></DropdownMenuItem>
        <DropdownMenuItem asChild><a href={`/api/saidas/${n.id}/xml`} download><FileCode2 /> Baixar XML</a></DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
