import { ArrowDownToLine, ArrowUpFromLine, ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Download, Eye, FileCode2, Lock, Search, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Copiar } from "@/components/Copiar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Segmentado } from "@/components/ui/abas";
import { Input, Select } from "@/components/ui/campos";
import { Dica } from "@/components/ui/tooltip";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { CONTRATE, useTesteGratis } from "@/lib/sessao";
import { formatarDoc } from "@/lib/formato";
import { dataHoraXml, moeda, periodo, useNotas, type ListaNotas, type Nota, type Papel } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { PainelNota, type ModoPainel } from "./PainelNota";
import { SeloNota } from "./SeloNota";
import { AvisosCaptura } from "@/features/issnet/AvisosCaptura";
import { PendenciaEmpresa } from "@/features/issnet/Issnet";
import { CelulaCrf, CelulaRet } from "./Retencoes";
import { ImportarXml } from "./ImportarXml";

const STATUS = [
  { id: "", rotulo: "Todas" }, { id: "autorizada", rotulo: "Autorizadas" },
  { id: "cancelada", rotulo: "Canceladas" }, { id: "rejeitada", rotulo: "Rejeitadas" },
];
const ATALHOS = [
  { id: "mes", rotulo: "Este mês" }, { id: "mes_passado", rotulo: "Mês passado" },
  { id: "trimestre", rotulo: "Trimestre" }, { id: "ano", rotulo: "Ano" },
] as const;

function useFiltrosUrl() {
  const [p, setP] = useSearchParams();
  const definir = (mud: Record<string, string | null>, manterPagina = false) =>
    setP((atual) => {
      const n = new URLSearchParams(atual);
      for (const [k, v] of Object.entries(mud)) v ? n.set(k, v) : n.delete(k);
      if (!manterPagina) n.delete("page");
      return n;
    }, { replace: true });
  return {
    q: p.get("q") ?? "", inicio: p.get("inicio") ?? "", fim: p.get("fim") ?? "",
    campo_data: (p.get("campo_data") as "emissao" | "competencia") || "competencia",
    status: p.get("status") ?? "", page: Number(p.get("page")) || 1, ordem: p.get("ordem") ?? "emissao_desc",
    definir,
  };
}

export function PaginaNotas({ papel }: { papel: Papel }) {
  const { empresa, carregando } = useEmpresaSelecionada();
  const f = useFiltrosUrl();
  const [busca, setBusca] = useState(f.q);
  const [painel, setPainel] = useState<ModoPainel>(null);

  // Busca com espera curta para não consultar a cada tecla
  useEffect(() => setBusca(f.q), [f.q]);
  useEffect(() => {
    const t = setTimeout(() => { if (busca !== f.q) f.definir({ q: busca.trim() || null }); }, 300);
    return () => clearTimeout(t);
  }, [busca]); // eslint-disable-line react-hooks/exhaustive-deps

  const filtros = useMemo(() => ({
    q: f.q, inicio: f.inicio, fim: f.fim, campo_data: f.campo_data, status: f.status, page: f.page, ordem: f.ordem,
  }), [f.q, f.inicio, f.fim, f.campo_data, f.status, f.page, f.ordem]);
  const lista = useNotas(empresa?.id, papel, filtros);

  const titulo = papel === "prestada" ? "Serviços Prestados" : "Serviços Tomados";
  const descricao = papel === "prestada" ? "Notas emitidas pela empresa (saídas)." : "Notas recebidas pela empresa (entradas).";
  const icone = papel === "prestada" ? ArrowUpFromLine : ArrowDownToLine;

  if (carregando) return <><Cabecalho titulo={titulo} descricao={descricao} /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={titulo} descricao={descricao} /><EstadoSemEmpresa icone={icone} /></>;

  const temFiltro = !!(f.q || f.inicio || f.fim || f.status);
  const d = lista.data;
  const atalhoAtivo = ATALHOS.find((a) => { const [i, fi] = periodo(a.id); return i === f.inicio && fi === f.fim; })?.id;

  return (
    <>
      <Cabecalho titulo={titulo} descricao={descricao} acoes={<ImportarXml />} />
      <PendenciaEmpresa empresaId={empresa.id} className="mb-4" />
      <AvisosCaptura className="mb-4" />

      <div className="mb-4 space-y-3 md:sticky md:top-14 md:z-20 md:-mx-6 md:border-b md:border-borda md:bg-fundo/90 md:px-6 md:pb-3 md:pt-1 md:backdrop-blur-md">
        <div className="flex flex-col gap-2 lg:flex-row lg:flex-wrap lg:items-center">
          <div className="relative w-full lg:w-[340px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
            <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Chave, número, valor (1.234,56) ou nome"
              className="pl-9 pr-9" aria-label="Buscar notas" />
            {busca && (
              <button onClick={() => { setBusca(""); f.definir({ q: null }); }} className="absolute right-1 top-1/2 flex size-8 -translate-y-1/2 items-center justify-center rounded-lg text-texto-2 hover:bg-superficie-2 hover:text-texto" aria-label="Limpar busca">
                <X className="size-4" />
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:flex sm:items-center">
            <Select value={f.campo_data} onChange={(e) => f.definir({ campo_data: e.target.value === "competencia" ? null : e.target.value })}
              aria-label="Data usada no período" className="col-span-2 sm:w-[136px]">
              <option value="competencia">Por competência</option>
              <option value="emissao">Por emissão</option>
            </Select>
            <Input type="date" value={f.inicio} onChange={(e) => f.definir({ inicio: e.target.value || null })} className="sm:w-[150px]" aria-label="Início do período" />
            <Input type="date" value={f.fim} onChange={(e) => f.definir({ fim: e.target.value || null })} className="sm:w-[150px]" aria-label="Fim do período" />
          </div>
          <Segmentado rotulo="Atalhos de período" pequeno valor={atalhoAtivo} aoTrocar={(id) => { const [i, fi] = periodo(id); f.definir({ inicio: i, fim: fi }); }}
            itens={ATALHOS.map((a) => ({ id: a.id, rotulo: a.rotulo }))} className="self-start" />
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <Segmentado rotulo="Status" valor={f.status} aoTrocar={(id) => f.definir({ status: id || null })} itens={STATUS} />
          {temFiltro && (
            <button onClick={() => { setBusca(""); f.definir({ q: null, inicio: null, fim: null, status: null }); }} className="h-8 rounded-lg px-1 text-[13px] font-medium text-destaque hover:underline">
              Limpar filtros
            </button>
          )}
          <div className="w-full text-sm text-texto-2 sm:ml-auto sm:w-auto" aria-live="polite">
            {d && (
              <>
                <span className="font-num font-medium text-texto">{d.total.toLocaleString("pt-BR")}</span> nota{d.total === 1 ? "" : "s"}
                {" · "}<span className="font-num font-medium text-texto">{moeda(d.totais.valor_autorizado)}</span> autorizado
                {d.totais.canceladas > 0 && <> · {d.totais.canceladas} cancelada{d.totais.canceladas === 1 ? "" : "s"}</>}
                {d.totais.rejeitadas > 0 && <> · {d.totais.rejeitadas} rejeitada{d.totais.rejeitadas === 1 ? "" : "s"}</>}
              </>
            )}
          </div>
        </div>
      </div>

      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.isLoading && <TabelaEsqueleto />}
      {d && d.total === 0 && (
        <EstadoVazio icone={icone} titulo={temFiltro ? "Nenhuma nota com esses filtros" : "Nenhuma nota ainda"}>
          {temFiltro ? "Tente outro período, status ou termo de busca."
            : empresa.busca.situacao === "buscando" || empresa.busca.job_pendente
              ? "A busca está em andamento: as notas aparecem aqui conforme chegam."
              : `Nenhuma nota ${papel === "prestada" ? "emitida" : "recebida"} encontrada para esta empresa.`}
        </EstadoVazio>
      )}
      {d && d.total > 0 && (
        <>
          <div className="hidden lg:block">
            <Tabela itens={d.itens} totais={d.totais} papel={papel} ordem={f.ordem} aoOrdenar={(o) => f.definir({ ordem: o === "emissao_desc" ? null : o }, true)}
              carregando={lista.isFetching} abrir={setPainel} />
          </div>
          <ListaCartoes itens={d.itens} totais={d.totais} papel={papel} carregando={lista.isFetching} abrir={setPainel} />
          <Paginacao pagina={d.pagina} paginas={d.paginas} total={d.total} limite={d.limite} ir={(p) => f.definir({ page: p > 1 ? String(p) : null }, true)} />
        </>
      )}
      <PainelNota modo={painel} aoFechar={() => setPainel(null)} aoTrocar={setPainel} />
    </>
  );
}

function TabelaEsqueleto() {
  return (
    <div className="space-y-px overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1" aria-label="Carregando notas">
      {Array.from({ length: 8 }).map((_, i) => <div key={i} className="flex gap-4 px-4 py-3"><Esqueleto className="h-9 flex-1" /><Esqueleto className="h-9 w-24" /><Esqueleto className="h-9 w-28" /></div>)}
    </div>
  );
}

function CabecalhoOrdenavel({ rotulo, campo, ordem, aoOrdenar, className }: { rotulo: string; campo: string; ordem: string; aoOrdenar: (o: string) => void; className?: string }) {
  const ativo = ordem === campo || ordem === `${campo}_desc`;
  const desc = ordem === `${campo}_desc`;
  return (
    <th className={cn("px-3 py-2.5 font-medium", className)} aria-sort={ativo ? (desc ? "descending" : "ascending") : "none"}>
      <button onClick={() => aoOrdenar(desc ? campo : `${campo}_desc`)} className={cn("inline-flex items-center gap-1 hover:text-texto", ativo && "text-texto")}>
        {rotulo}{ativo ? (desc ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronUp className="size-3.5" aria-hidden />) : null}
      </button>
    </th>
  );
}

function Tabela({ itens, totais, papel, ordem, aoOrdenar, carregando, abrir }: {
  itens: Nota[]; totais: ListaNotas["totais"]; papel: Papel; ordem: string; aoOrdenar: (o: string) => void; carregando: boolean; abrir: (m: ModoPainel) => void;
}) {
  return (
    <div className={cn("relative overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 transition-opacity duration-150", carregando && "opacity-70")}>
      <table className="w-full min-w-[1150px] table-fixed text-sm">
        <colgroup>
          <col /><col className="w-12" /><col className="w-[100px]" /><col className="w-[115px]" />
          <col className="w-[155px]" /><col className="w-[110px]" /><col className="w-[110px]" />
          <col className="w-[140px]" /><col className="w-[130px]" /><col className="w-0" />
        </colgroup>
        <thead className="whitespace-nowrap border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
          <tr>
            <th className="px-4 py-2.5 font-medium">{papel === "prestada" ? "Tomador" : "Emitente"}</th>
            <th className="px-3 py-2.5 font-medium">UF</th>
            <CabecalhoOrdenavel rotulo="Número / Série" campo="numero" ordem={ordem} aoOrdenar={aoOrdenar} />
            <CabecalhoOrdenavel rotulo="Valor" campo="valor" ordem={ordem} aoOrdenar={aoOrdenar} className="text-right [&_button]:justify-end" />
            <th className="px-3 py-2.5 font-medium">
              <Dica texto="Soma de PIS, COFINS e CSLL retidos e, entre parênteses, a alíquota sobre o valor do serviço. Passe o mouse no valor para ver cada imposto. Em destaque: alíquota fora do padrão." lado="top">
                <span className="cursor-help underline decoration-dotted underline-offset-2">CRF</span>
              </Dica>
            </th>
            <th className="px-3 py-2.5 font-medium">ISS retido</th>
            <th className="px-3 py-2.5 font-medium">IRRF</th>
            <CabecalhoOrdenavel rotulo="Emissão" campo="emissao" ordem={ordem} aoOrdenar={aoOrdenar} />
            <th className="px-3 py-2.5 font-medium">Status</th>
            <th className="p-0"><span className="sr-only">Ações</span></th>
          </tr>
        </thead>
        <tbody>
          {itens.map((n) => <LinhaNota key={n.id} n={n} papel={papel} abrir={abrir} />)}
        </tbody>
        <tfoot className="border-t border-borda-forte bg-superficie-2/50 text-[13px]">
          <tr>
            <td colSpan={3} className="px-4 py-2.5">
              <span className="font-medium">Total do filtro</span>
              <span className="block text-xs text-texto-2">{totais.autorizadas.toLocaleString("pt-BR")} autorizada{totais.autorizadas === 1 ? "" : "s"}, em todas as páginas</span>
            </td>
            <td className="px-3 py-2.5 text-right font-num font-medium tabular-nums">{moeda(totais.valor_autorizado)}</td>
            <td className="px-3 py-2.5 font-num text-[13px]"><CelulaCrf r={totais} base={Number(totais.valor_autorizado) || null} soma /></td>
            <td className="px-3 py-2.5 font-num text-[13px]"><CelulaRet tipo="iss" v={totais.ret_iss} base={null} /></td>
            <td className="px-3 py-2.5 font-num text-[13px]"><CelulaRet tipo="irrf" v={totais.ret_irrf} base={null} /></td>
            <td colSpan={3} className="px-3 py-2.5 text-xs text-texto-2">Canceladas e rejeitadas não entram na soma.</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

function LinhaNota({ n, papel, abrir }: { n: Nota; papel: Papel; abrir: (m: ModoPainel) => void }) {
  const { emTeste } = useTesteGratis();
  const nome = papel === "prestada" ? (n.tomador_nome ?? (n.tomador_doc ? "—" : "Tomador não informado")) : (n.emitente_nome ?? "—");
  const doc = papel === "prestada" ? n.tomador_doc : n.emitente_doc;
  const cancelada = n.status === "cancelada";
  return (
    <tr tabIndex={0} onClick={() => abrir({ tipo: "detalhe", id: n.id })}
      onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) abrir({ tipo: "detalhe", id: n.id }); }}
      aria-label={`Nota ${n.numero ?? ""}, ${nome}, ${moeda(n.valor_servico)}`}
      className="group/linha relative cursor-pointer border-b border-borda outline-none last:border-0 hover:bg-superficie-2 focus-visible:bg-superficie-2 focus-within:bg-superficie-2 focus-visible:[box-shadow:inset_2px_0_0_var(--foco)]">
      <td className="min-w-0 px-4 py-2">
        <div className={cn("truncate font-medium", !n.tomador_nome && papel === "prestada" && "font-normal italic text-texto-2")}>{nome}</div>
        <div className="flex min-w-0 items-center gap-2 text-xs text-texto-2">
          {doc && <span className="shrink-0 font-num">{formatarDoc(doc)}</span>}
          <span onClick={(e) => e.stopPropagation()} className="min-w-0 truncate"><Copiar texto={n.chave} className="max-w-full truncate text-[11px]" /></span>
        </div>
      </td>
      <td className="px-3 py-2 text-texto-2">{n.emitente_uf ?? "—"}</td>
      <td className="truncate px-3 py-2 font-num text-[13px] tabular-nums">{n.numero ?? "—"}<span className="text-texto-2"> / {n.serie ?? "—"}</span>
        {n.origem && (
          <Dica texto={n.origem === "emitida" ? "Emitida pelo Contask: entrou na hora, sem esperar a busca no Ambiente Nacional." : n.origem === "issnet" ? "Buscada direto no ISSNet do DF: ainda não apareceu no Portal Nacional." : n.origem === "importada_abrasf" ? "Enviada por XML (padrão municipal ABRASF): não está no Portal Nacional e não tem DANFSe nacional." : "Enviada por XML (padrão nacional)."} lado="top">
            <span className="block font-sans text-[11px] text-texto-2">{n.origem === "emitida" ? "Emitida no Contask" : n.origem === "issnet" ? "ISSNet DF" : n.origem === "importada_abrasf" ? "XML municipal" : "XML enviado"}</span>
          </Dica>
        )}</td>
      <td className={cn("px-3 py-2 text-right font-num text-[13px] tabular-nums", cancelada && "text-texto-2 line-through")}>{moeda(n.valor_servico)}</td>
      <td className={cn("px-3 py-2 font-num text-[13px]", cancelada && "opacity-60")}><CelulaCrf r={n} base={n.valor_servico === null ? null : Number(n.valor_servico)} /></td>
      <td className={cn("px-3 py-2 font-num text-[13px]", cancelada && "opacity-60")}><CelulaRet tipo="iss" v={n.ret_iss} base={n.valor_servico === null ? null : Number(n.valor_servico)} /></td>
      <td className={cn("px-3 py-2 font-num text-[13px]", cancelada && "opacity-60")}><CelulaRet tipo="irrf" v={n.ret_irrf} base={n.valor_servico === null ? null : Number(n.valor_servico)} /></td>
      <td className="whitespace-nowrap px-3 py-2 font-num text-[13px] tabular-nums text-texto-2">{dataHoraXml(n.data_emissao)}</td>
      <td className="px-3 py-2"><SeloNota n={n} /></td>
      {/* Ações: dentro da própria linha (célula sem largura), sem cobrir a linha de baixo */}
      <td className="relative w-0 p-0">
        <div onClick={(e) => e.stopPropagation()}
          className="acoes-linha absolute inset-y-0 right-0 flex items-center gap-1 bg-gradient-to-l from-superficie-2 from-70% to-transparent pl-10 pr-3 opacity-0 transition-opacity duration-150 group-hover/linha:opacity-100 group-focus-within/linha:opacity-100">
          <Dica texto="Ver PDF" lado="top">
            <button onClick={() => abrir({ tipo: "pdf", id: n.id })} className="rounded-lg p-1.5 text-texto-2 hover:bg-superficie hover:text-destaque" aria-label={`Ver PDF da nota ${n.numero ?? ""}`}><Eye className="size-4" /></button>
          </Dica>
          {emTeste ? (
            <Dica texto={`Download do PDF e do XML bloqueado no teste grátis. ${CONTRATE}`} lado="top">
              <span className="rounded-lg p-1.5 text-texto-2" aria-label={`Download bloqueado. ${CONTRATE}`}><Lock className="size-4" /></span>
            </Dica>
          ) : (
            <>
              <Dica texto="Baixar PDF" lado="top">
                <a href={`/api/notas/${n.id}/pdf?download=1`} className="rounded-lg p-1.5 text-texto-2 hover:bg-superficie hover:text-destaque" aria-label={`Baixar PDF da nota ${n.numero ?? ""}`}><Download className="size-4" /></a>
              </Dica>
              <Dica texto="Baixar XML" lado="top">
                <a href={`/api/notas/${n.id}/xml`} className="rounded-lg p-1.5 text-texto-2 hover:bg-superficie hover:text-destaque" aria-label={`Baixar XML da nota ${n.numero ?? ""}`}><FileCode2 className="size-4" /></a>
              </Dica>
            </>
          )}
        </div>
      </td>
    </tr>
  );
}

/** Celular: cada nota em um cartão, com valor e situação à vista; toque abre os detalhes. */
function ListaCartoes({ itens, totais, papel, carregando, abrir }: {
  itens: Nota[]; totais: ListaNotas["totais"]; papel: Papel; carregando: boolean; abrir: (m: ModoPainel) => void;
}) {
  const { emTeste } = useTesteGratis();
  return (
    <div className={cn("space-y-2 transition-opacity duration-150 lg:hidden", carregando && "opacity-70")}>
      <ul className="grid gap-2 md:grid-cols-2">
        {itens.map((n) => {
          const nome = papel === "prestada" ? (n.tomador_nome ?? (n.tomador_doc ? "—" : "Tomador não informado")) : (n.emitente_nome ?? "—");
          const doc = papel === "prestada" ? n.tomador_doc : n.emitente_doc;
          const cancelada = n.status === "cancelada";
          return (
            <li key={n.id} className="overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
              <button type="button" onClick={() => abrir({ tipo: "detalhe", id: n.id })} className="block w-full px-4 pb-3 pt-3.5 text-left active:bg-superficie-2"
                aria-label={`Nota ${n.numero ?? ""}, ${nome}, ${moeda(n.valor_servico)}. Abrir detalhes`}>
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <div className={cn("truncate font-medium", !n.tomador_nome && papel === "prestada" && "font-normal italic text-texto-2")}>{nome}</div>
                    {doc && <div className="font-num text-xs text-texto-2">{formatarDoc(doc)}</div>}
                  </div>
                  <div className={cn("font-num shrink-0 text-right text-[15px] font-semibold", cancelada && "text-texto-2 line-through")}>{moeda(n.valor_servico)}</div>
                </div>
                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
                  <span className="font-num text-xs text-texto-2">Nº {n.numero ?? "—"} · {dataHoraXml(n.data_emissao)}</span>
                  <SeloNota n={n} />
                </div>
              </button>
              <div className="flex border-t border-borda text-[13px]">
                <button type="button" onClick={() => abrir({ tipo: "pdf", id: n.id })} className="flex h-11 flex-1 items-center justify-center gap-1.5 font-medium text-texto-2 active:bg-superficie-2">
                  <Eye className="size-4" aria-hidden /> Ver PDF
                </button>
                {emTeste ? (
                  <span className="flex h-11 flex-1 items-center justify-center gap-1.5 border-l border-borda text-texto-2"><Lock className="size-4" aria-hidden /> Download no plano</span>
                ) : (
                  <>
                    <a href={`/api/notas/${n.id}/pdf?download=1`} className="flex h-11 flex-1 items-center justify-center gap-1.5 border-l border-borda font-medium text-texto-2 active:bg-superficie-2">
                      <Download className="size-4" aria-hidden /> PDF
                    </a>
                    <a href={`/api/notas/${n.id}/xml`} className="flex h-11 flex-1 items-center justify-center gap-1.5 border-l border-borda font-medium text-texto-2 active:bg-superficie-2">
                      <FileCode2 className="size-4" aria-hidden /> XML
                    </a>
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <div className="rounded-2xl border border-borda bg-superficie-2/60 px-4 py-3 text-sm">
        <div className="flex items-baseline justify-between gap-3">
          <span className="font-medium">Total do filtro</span>
          <span className="font-num font-semibold">{moeda(totais.valor_autorizado)}</span>
        </div>
        <p className="mt-0.5 text-xs text-texto-2">
          {totais.autorizadas.toLocaleString("pt-BR")} autorizada{totais.autorizadas === 1 ? "" : "s"}, em todas as páginas. Canceladas e rejeitadas não entram na soma.
        </p>
      </div>
    </div>
  );
}

function Paginacao({ pagina, paginas, total, limite, ir }: { pagina: number; paginas: number; total: number; limite: number; ir: (p: number) => void }) {
  const ini = (pagina - 1) * limite + 1;
  const fim = Math.min(pagina * limite, total);
  return (
    <nav className="mt-3 flex items-center justify-between gap-3 text-sm text-texto-2" aria-label="Paginação">
      <span>Mostrando <span className="font-num tabular-nums">{ini}–{fim}</span> de <span className="font-num tabular-nums">{total.toLocaleString("pt-BR")}</span></span>
      <div className="flex items-center gap-2">
        <Button tamanho="pequeno" disabled={pagina <= 1} onClick={() => ir(pagina - 1)} aria-label="Página anterior"><ChevronLeft /></Button>
        <span className="font-num tabular-nums">{pagina} / {paginas}</span>
        <Button tamanho="pequeno" disabled={pagina >= paginas} onClick={() => ir(pagina + 1)} aria-label="Próxima página"><ChevronRight /></Button>
      </div>
    </nav>
  );
}
