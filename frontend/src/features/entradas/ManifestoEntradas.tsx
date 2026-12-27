import { BadgeCheck, ChevronLeft, ChevronRight, CircleDashed, ClipboardCheck, ClipboardList, FileCode2, PackageOpen, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Copiar } from "@/components/Copiar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Segmentado } from "@/components/ui/abas";
import { Input } from "@/components/ui/campos";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { useEntradas, type NotaEntrada } from "@/lib/entradas";
import { formatarDoc } from "@/lib/formato";
import { useConfigIcms } from "@/lib/icms";
import { dataXml, moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasEntradas } from "./AbasEntradas";
import { Manifestar } from "./Manifestar";
import { ManifestoNota } from "./ManifestoNota";

const TITULO = "NF-e de entrada";
const DESCRICAO = "Manifesto: a destinação de cada nota. Ela decide o ICMS na entrada e separa as pastas da exportação.";
type Aba = "sem" | "com";

export function ManifestoEntradas() {
  const { empresa, carregando } = useEmpresaSelecionada();
  const config = useConfigIcms(empresa?.id);
  const [aba, setAba] = useState<Aba>("sem");
  const [busca, setBusca] = useState("");
  const [q, setQ] = useState("");
  const [inicio, setInicio] = useState("");
  const [fim, setFim] = useState("");
  const [page, setPage] = useState(1);
  const [marcadas, setMarcadas] = useState<number[]>([]);
  const [lote, setLote] = useState(false);
  const [aberta, setAberta] = useState<number | null>(null);
  useEffect(() => { const t = setTimeout(() => setQ(busca.trim()), 300); return () => clearTimeout(t); }, [busca]);
  useEffect(() => { setPage(1); setMarcadas([]); }, [aba, q, inicio, fim, empresa?.id]);
  const lista = useEntradas(empresa?.id, { destinacao: aba, q, inicio, fim, situacao: "autorizada", page });

  if (carregando) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><EstadoSemEmpresa icone={PackageOpen} /></>;

  const d = lista.data;
  const destinacoes = config.data?.destinacoes ?? [];
  const marcar = (id: number, v: boolean) => setMarcadas((m) => (v ? [...m, id] : m.filter((x) => x !== id)));
  const temFiltro = !!(q || inicio || fim);

  return (
    <>
      <Cabecalho titulo={TITULO} descricao={DESCRICAO} />
      <AbasEntradas />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmentado<Aba> rotulo="Notas por manifesto" valor={aba} aoTrocar={setAba} itens={[
          { id: "sem", rotulo: "Sem destinação", contagem: d?.totais.sem_destinacao },
          { id: "com", rotulo: "Com destinação", contagem: d?.totais.com_destinacao },
        ]} />
        <div className="relative min-w-[16rem] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
          <Input aria-label="Buscar notas" placeholder="Chave, número, fornecedor ou valor" className="pl-9" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </div>
        <div className="flex w-full items-center gap-2 sm:w-auto">
          <Input type="date" aria-label="Emitidas a partir de" className="min-w-0 flex-1 sm:w-[150px] sm:flex-none" value={inicio} onChange={(e) => setInicio(e.target.value)} />
          <span className="text-sm text-texto-2">a</span>
          <Input type="date" aria-label="Emitidas até" className="min-w-0 flex-1 sm:w-[150px] sm:flex-none" value={fim} onChange={(e) => setFim(e.target.value)} />
          {temFiltro && <Button variante="fantasma" tamanho="icone" aria-label="Limpar filtros" onClick={() => { setBusca(""); setInicio(""); setFim(""); }}><X aria-hidden /></Button>}
        </div>
      </div>

      {lista.isLoading && <Esqueleto className="h-80 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {d && d.itens.length === 0 && (
        <EstadoVazio icone={aba === "sem" ? BadgeCheck : ClipboardList}
          titulo={temFiltro ? "Nenhuma nota com esses filtros" : aba === "sem" ? "Todas as notas têm destinação" : "Nenhuma nota com destinação ainda"}>
          {temFiltro ? "Tente outro período ou termo de busca." : aba === "sem" ? "As notas novas aparecem aqui até você indicar a destinação." : "Manifeste as notas da aba Sem destinação."}
        </EstadoVazio>
      )}
      {d && d.itens.length > 0 && (
        <>
          <div className="mb-2 flex min-h-11 flex-wrap items-center gap-3 rounded-xl border border-borda bg-superficie px-3 py-2">
            <label className="flex min-h-9 items-center gap-2 text-sm font-medium">
              <input type="checkbox" className="size-4 accent-destaque" checked={marcadas.length > 0 && marcadas.length === d.itens.length}
                onChange={(e) => setMarcadas(e.target.checked ? d.itens.map((n) => n.id) : [])} />
              {marcadas.length ? `${marcadas.length} ${marcadas.length === 1 ? "marcada" : "marcadas"}` : "Marcar as notas desta página"}
            </label>
            <Button className="ml-auto" tamanho="pequeno" variante="primario" disabled={!marcadas.length || !config.data} onClick={() => setLote(true)}>
              <ClipboardCheck aria-hidden />Manifestar selecionadas: {marcadas.length}
            </Button>
          </div>
          <Tabela itens={d.itens} carregando={lista.isFetching} marcadas={marcadas} marcar={marcar} abrir={setAberta} />
          <Cartoes itens={d.itens} marcadas={marcadas} marcar={marcar} abrir={setAberta} />
          {d.total > d.por_pagina && (
            <nav className="mt-3 flex items-center justify-between gap-3 text-sm text-texto-2" aria-label="Paginação">
              <span>Página <span className="font-num">{d.pagina}</span> de <span className="font-num">{Math.ceil(d.total / d.por_pagina)}</span></span>
              <div className="flex gap-2">
                <Button tamanho="pequeno" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Página anterior"><ChevronLeft aria-hidden /></Button>
                <Button tamanho="pequeno" disabled={page * d.por_pagina >= d.total} onClick={() => setPage(page + 1)} aria-label="Próxima página"><ChevronRight aria-hidden /></Button>
              </div>
            </nav>
          )}
        </>
      )}

      {config.data && (
        <Manifestar aberto={lote} fechar={() => setLote(false)} empresaId={empresa.id} c={config.data}
          notas={(d?.itens ?? []).filter((n) => marcadas.includes(n.id))} aoSalvar={() => setMarcadas([])} />
      )}
      <ManifestoNota notaId={aberta} fechar={() => setAberta(null)} destinacoes={destinacoes} />
    </>
  );
}

type Props = { itens: NotaEntrada[]; marcadas: number[]; marcar: (id: number, v: boolean) => void; abrir: (id: number) => void };

function Uf({ n }: { n: NotaEntrada }) {
  return <span className={cn("font-num text-[13px]", n.emitente_uf === "DF" ? "text-texto-2" : "font-bold")}>{n.emitente_uf ?? "—"}</span>;
}

function Destino({ n }: { n: NotaEntrada }) {
  return n.manifesto ? <Selo tom="ok" icone={BadgeCheck}>{n.manifesto.rotulo}</Selo> : <Selo tom="neutro" icone={CircleDashed}>Sem destinação</Selo>;
}

function Acoes({ n, abrir, compacto }: { n: NotaEntrada; abrir: (id: number) => void; compacto?: boolean }) {
  return (
    <div className={cn("flex items-center gap-1", compacto && "w-full")}>
      <Button tamanho="pequeno" variante={compacto ? "fantasma" : "primario"} className={cn(compacto && "h-11 flex-1")} disabled={!n.completa}
        title={n.completa ? undefined : "O XML completo ainda não chegou"} onClick={() => abrir(n.id)}>
        <ClipboardCheck aria-hidden />Manifestar
      </Button>
      <Button asChild tamanho="pequeno" variante="fantasma" className={cn(compacto && "h-11 flex-1")}>
        <a href={`/api/entradas/${n.id}/xml`} aria-label={`Baixar o XML da nota ${n.numero ?? ""}`}><FileCode2 aria-hidden />XML</a>
      </Button>
    </div>
  );
}

function Tabela({ itens, carregando, marcadas, marcar, abrir }: Props & { carregando: boolean }) {
  return (
    <div className={cn("hidden overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 xl:block", carregando && "opacity-70")}>
      <table className="w-full min-w-[1100px] table-fixed text-sm">
        <colgroup>
          <col className="w-11" /><col /><col className="w-14" /><col className="w-[110px]" /><col className="w-[120px]" />
          <col className="w-[110px]" /><col className="w-[160px]" /><col className="w-[210px]" />
        </colgroup>
        <thead className="whitespace-nowrap border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
          <tr>
            <th className="py-2.5 pl-4"><span className="sr-only">Marcar</span></th>
            <th className="px-3 py-2.5 font-medium">Fornecedor</th>
            <th className="px-3 py-2.5 font-medium">UF</th>
            <th className="px-3 py-2.5 font-medium">Número / Série</th>
            <th className="px-3 py-2.5 text-right font-medium">Valor</th>
            <th className="px-3 py-2.5 font-medium">Emissão</th>
            <th className="px-3 py-2.5 font-medium">Destinação</th>
            <th className="px-3 py-2.5"><span className="sr-only">Ações</span></th>
          </tr>
        </thead>
        <tbody>
          {itens.map((n) => (
            <tr key={n.id} className={cn("group border-b border-borda last:border-0 hover:bg-superficie-2 focus-within:bg-superficie-2", marcadas.includes(n.id) && "bg-destaque-suave/40")}>
              <td className="py-2 pl-4">
                <input type="checkbox" className="size-4 accent-destaque" aria-label={`Marcar a nota ${n.numero ?? ""} de ${n.emitente_nome ?? "fornecedor"}`}
                  checked={marcadas.includes(n.id)} onChange={(e) => marcar(n.id, e.target.checked)} />
              </td>
              <td className="min-w-0 px-3 py-2">
                <div className="truncate font-medium">{n.emitente_nome ?? "—"}</div>
                <div className="flex min-w-0 items-center gap-2 text-xs text-texto-2">
                  {n.emitente_doc && <span className="shrink-0 font-num">{formatarDoc(n.emitente_doc)}</span>}
                  <span className="min-w-0 truncate"><Copiar texto={n.chave} className="max-w-full truncate text-[11px]" /></span>
                </div>
              </td>
              <td className="px-3 py-2"><Uf n={n} /></td>
              <td className="px-3 py-2 font-num text-[13px] tabular-nums">{n.numero ?? "—"}<span className="text-texto-2"> / {n.serie ?? "—"}</span></td>
              <td className="px-3 py-2 text-right font-num text-[13px] tabular-nums">{moeda(n.valor_total)}</td>
              <td className="px-3 py-2 font-num text-[13px] tabular-nums text-texto-2">{dataXml(n.data_emissao)}</td>
              <td className="px-3 py-2"><Destino n={n} /></td>
              <td className="px-3 py-2">
                <div className="opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100 [@media(hover:none)]:opacity-100">
                  <Acoes n={n} abrir={abrir} />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Cartoes({ itens, marcadas, marcar, abrir }: Props) {
  return (
    <ul className="grid gap-2 md:grid-cols-2 xl:hidden">
      {itens.map((n) => (
        <li key={n.id} className="overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
          <div className="px-4 pb-3 pt-3.5">
            <div className="flex items-start gap-3">
              <input type="checkbox" className="mt-1 size-5 shrink-0 accent-destaque" aria-label={`Marcar a nota ${n.numero ?? ""} de ${n.emitente_nome ?? "fornecedor"}`}
                checked={marcadas.includes(n.id)} onChange={(e) => marcar(n.id, e.target.checked)} />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{n.emitente_nome ?? "—"}</div>
                <div className="font-num text-xs text-texto-2">{n.emitente_doc ? formatarDoc(n.emitente_doc) : ""} · <Uf n={n} /></div>
              </div>
              <div className="shrink-0 text-right font-num text-[15px] font-bold">{moeda(n.valor_total)}</div>
            </div>
            <div className="mt-2 font-num text-xs text-texto-2">Nº {n.numero ?? "—"} · {dataXml(n.data_emissao)}</div>
            <div className="mt-2"><Destino n={n} /></div>
          </div>
          <div className="flex border-t border-borda"><Acoes n={n} abrir={abrir} compacto /></div>
        </li>
      ))}
    </ul>
  );
}
