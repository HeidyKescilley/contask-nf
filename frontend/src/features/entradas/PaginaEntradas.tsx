import {
  AlertTriangle, BadgeCheck, Ban, ChevronLeft, ChevronRight, CircleDashed, ClipboardCheck, Clock, FileCode2, FileUp,
  Info, Loader2, PackageOpen, Search, Settings2, ShieldX, X, type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Copiar } from "@/components/Copiar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Segmentado } from "@/components/ui/abas";
import { Input, Select } from "@/components/ui/campos";
import { Dica } from "@/components/ui/tooltip";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { MANIFESTACAO_CURTA, useCaptura, useEntradas, type Captura, type NotaEntrada } from "@/lib/entradas";
import { useConfigIcms } from "@/lib/icms";
import { formatarDataHora, formatarDoc } from "@/lib/formato";
import { dataHoraXml, moeda, periodo } from "@/lib/notas";
import { CONTRATE, useTesteGratis } from "@/lib/sessao";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasEntradas } from "./AbasEntradas";
import { Manifestar } from "./Manifestar";

const SITUACOES = [
  { id: "", rotulo: "Todas" }, { id: "autorizada", rotulo: "Autorizadas" },
  { id: "cancelada", rotulo: "Canceladas" }, { id: "denegada", rotulo: "Denegadas" },
];
const ATALHOS = [
  { id: "mes", rotulo: "Este mês" }, { id: "mes_passado", rotulo: "Mês passado" },
  { id: "trimestre", rotulo: "Trimestre" }, { id: "ano", rotulo: "Ano" },
] as const;
const TITULO = "NF-e de entrada";
const DESCRICAO = "Notas fiscais de mercadorias destinadas à empresa, capturadas da SEFAZ.";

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
    q: p.get("q") ?? "", inicio: p.get("inicio") ?? "", fim: p.get("fim") ?? "", situacao: p.get("situacao") ?? "",
    destinacao: p.get("destinacao") ?? "", page: Number(p.get("page")) || 1, definir,
  };
}

export function PaginaEntradas() {
  const { empresa, carregando } = useEmpresaSelecionada();
  const f = useFiltrosUrl();
  const [busca, setBusca] = useState(f.q);
  useEffect(() => setBusca(f.q), [f.q]);
  useEffect(() => {
    const t = setTimeout(() => { if (busca !== f.q) f.definir({ q: busca.trim() || null }); }, 300);
    return () => clearTimeout(t);
  }, [busca]); // eslint-disable-line react-hooks/exhaustive-deps

  const filtros = useMemo(() => ({ q: f.q, inicio: f.inicio, fim: f.fim, situacao: f.situacao, destinacao: f.destinacao, page: f.page }),
    [f.q, f.inicio, f.fim, f.situacao, f.destinacao, f.page]);
  const lista = useEntradas(empresa?.id, filtros);
  const captura = useCaptura(empresa?.id);
  const config = useConfigIcms(empresa?.id);
  const [marcadas, setMarcadas] = useState<number[]>([]);
  const [manifestar, setManifestar] = useState(false);
  const [porLinha, setPorLinha] = useState(false); // aberto pelo clique na linha: fechar desmarca
  useEffect(() => setMarcadas([]), [filtros, empresa?.id]);

  if (carregando) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><EstadoSemEmpresa icone={PackageOpen} /></>;

  const temFiltro = !!(f.q || f.inicio || f.fim || f.situacao || f.destinacao);
  const d = lista.data;
  const atalhoAtivo = ATALHOS.find((a) => { const [i, fi] = periodo(a.id); return i === f.inicio && fi === f.fim; })?.id;

  return (
    <>
      <Cabecalho titulo={TITULO} descricao={DESCRICAO} />
      <AbasEntradas />
      <PainelCaptura empresaId={empresa.id} captura={captura.data} carregando={captura.isLoading}
        erro={captura.isError ? (captura.error as Error).message : null} tentarDeNovo={() => captura.refetch()} />

      <div className="mb-4 space-y-3">
        <div className="flex flex-col gap-2 lg:flex-row lg:flex-wrap lg:items-center">
          <div className="relative w-full lg:w-[340px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
            <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Chave, número, valor (1.234,56) ou fornecedor"
              className="pl-9 pr-9" aria-label="Buscar notas de entrada" />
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
          <Select aria-label="Destinação" value={f.destinacao} onChange={(e) => f.definir({ destinacao: e.target.value || null })} className="h-9 w-full sm:w-[220px]">
            <option value="">Todas as destinações</option>
            <option value="sem">Sem destinação</option>
            {config.data?.destinacoes.map((o) => <option key={o.id} value={o.id}>{o.rotulo}</option>)}
          </Select>
          {temFiltro && (
            <button onClick={() => { setBusca(""); f.definir({ q: null, inicio: null, fim: null, situacao: null, destinacao: null }); }} className="h-8 rounded-lg px-1 text-[13px] font-medium text-destaque hover:underline">
              Limpar filtros
            </button>
          )}
          <div className="w-full text-sm text-texto-2 sm:ml-auto sm:w-auto" aria-live="polite">
            {d && (
              <>
                <span className="font-num font-medium text-texto">{d.total.toLocaleString("pt-BR")}</span> nota{d.total === 1 ? "" : "s"}
                {" · "}<span className="font-num font-medium text-texto">{moeda(d.totais.valor_autorizado)}</span> autorizado
                {d.totais.sem_xml > 0 && <> · {d.totais.sem_xml} aguardando o XML</>}
              </>
            )}
          </div>
        </div>
      </div>

      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.isLoading && <TabelaEsqueleto />}
      {d && d.total === 0 && (
        <EstadoVazio icone={PackageOpen} titulo={temFiltro ? "Nenhuma nota com esses filtros" : "Nenhuma NF-e de entrada ainda"}>
          {temFiltro ? "Tente outro período, situação ou termo de busca."
            : captura.data?.ligada
              ? "A captura está ligada. As NF-e novas aparecem aqui conforme a SEFAZ entrega. As anteriores, envie os XMLs no cadastro da empresa."
              : "Ligue a captura no cadastro da empresa para receber as NF-e novas destinadas a ela, ou envie lá os XMLs das anteriores."}
        </EstadoVazio>
      )}
      {d && d.total > 0 && (
        <>
          {d.totais.sem_destinacao > 0 && f.destinacao !== "sem" && (
            <p className="mb-3 flex items-start gap-1.5 text-xs leading-relaxed text-texto-2">
              <Info className="mt-px size-4 shrink-0" aria-hidden />
              <span>
                <span className="font-medium text-texto">{d.totais.sem_destinacao} {d.totais.sem_destinacao === 1 ? "nota está" : "notas estão"} sem destinação.</span>{" "}
                Na exportação, elas vão para a pasta "Sem destinação".{" "}
                <button type="button" className="font-medium text-destaque hover:underline" onClick={() => f.definir({ destinacao: "sem" })}>Ver só essas</button>
              </span>
            </p>
          )}
          <BarraSelecao total={d.itens.length} marcadas={marcadas.length} pronto={!!config.data}
            marcarTodas={(v) => setMarcadas(v ? d.itens.map((n) => n.id) : [])} manifestar={() => setManifestar(true)} />
          <div className="hidden lg:block"><Tabela itens={d.itens} carregando={lista.isFetching} marcadas={marcadas} marcar={(id, v) => setMarcadas((m) => (v ? [...m, id] : m.filter((x) => x !== id)))}
            abrir={(id) => { setMarcadas([id]); setPorLinha(true); setManifestar(true); }} /></div>
          <Cartoes itens={d.itens} carregando={lista.isFetching} marcadas={marcadas} marcar={(id, v) => setMarcadas((m) => (v ? [...m, id] : m.filter((x) => x !== id)))}
            abrir={(id) => { setMarcadas([id]); setPorLinha(true); setManifestar(true); }} />
          <Paginacao pagina={d.pagina} paginas={Math.max(1, Math.ceil(d.total / d.por_pagina))} total={d.total} limite={d.por_pagina}
            ir={(p) => f.definir({ page: p > 1 ? String(p) : null }, true)} />
          {config.data && (
            <Manifestar aberto={manifestar} fechar={() => { setManifestar(false); if (porLinha) { setMarcadas([]); setPorLinha(false); } }} empresaId={empresa.id} c={config.data}
              notas={d.itens.filter((n) => marcadas.includes(n.id))} aoSalvar={() => setMarcadas([])} />
          )}
        </>
      )}
    </>
  );
}

function BarraSelecao({ total, marcadas, pronto, marcarTodas, manifestar }: {
  total: number; marcadas: number; pronto: boolean; marcarTodas: (v: boolean) => void; manifestar: () => void;
}) {
  return (
    <div className="mb-3 flex min-h-11 flex-wrap items-center gap-3 rounded-2xl border border-borda bg-superficie px-4 py-2 shadow-1">
      <label className="flex min-h-9 items-center gap-2 text-sm font-medium">
        <input type="checkbox" className="size-4 accent-destaque" checked={total > 0 && marcadas === total}
          onChange={(e) => marcarTodas(e.target.checked)} />
        {marcadas ? `${marcadas} ${marcadas === 1 ? "marcada" : "marcadas"}` : "Marcar as notas desta página"}
      </label>
      {marcadas > 0 ? (
        <Button tamanho="pequeno" variante="primario" disabled={!pronto} onClick={manifestar} className="sm:ml-auto">
          <ClipboardCheck aria-hidden />Destinação e manifestação de {marcadas}
        </Button>
      ) : (
        <span className="text-xs text-texto-2 sm:ml-auto">Marque as notas para indicar a destinação ou manifestar várias de uma vez.</span>
      )}
    </div>
  );
}

const SITUACAO_CAPTURA: Record<Captura["situacao"], [("ok" | "alerta" | "erro" | "neutro" | "destaque"), LucideIcon, string]> = {
  nunca: ["neutro", Clock, "Primeira consulta agendada"],
  buscando: ["destaque", Loader2, "Consultando a SEFAZ"],
  em_dia: ["ok", BadgeCheck, "Em dia"],
  bloqueada: ["neutro", Clock, "Aguardando a SEFAZ"],
  sem_certificado: ["erro", ShieldX, "Sem certificado da empresa"],
  erro: ["erro", AlertTriangle, "Erro na última consulta"],
};

function PainelCaptura({ empresaId, captura, carregando, erro, tentarDeNovo }: {
  empresaId: number; captura?: Captura; carregando: boolean; erro: string | null; tentarDeNovo: () => void;
}) {
  if (carregando) return <Esqueleto className="mb-4 h-24 w-full rounded-2xl" />;
  if (erro) return <div className="mb-4"><EstadoErro mensagem={erro} tentarDeNovo={tentarDeNovo} /></div>;
  if (!captura) return null;

  const [tom, icone, texto] = captura.ligada ? SITUACAO_CAPTURA[captura.situacao] : ["neutro", CircleDashed, "Desligada"] as const;
  return (
    <section aria-label="Captura de NF-e" className="mb-4 rounded-2xl border border-borda bg-superficie p-4 shadow-1">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-[15px] font-bold">Captura pela SEFAZ</h2>
          <Selo tom={tom} icone={icone} className={captura.situacao === "buscando" && captura.ligada ? "[&_svg]:animate-spin" : undefined}>{texto}</Selo>
          <Link to={`/empresas/${empresaId}`} className="inline-flex min-h-9 items-center gap-1.5 text-sm font-medium text-destaque hover:underline sm:ml-auto">
            <Settings2 className="size-4" aria-hidden />Captura, XMLs e ajustes no cadastro da empresa
          </Link>
        </div>
        {captura.ligada ? (
          <p className="text-sm text-texto-2">
            {captura.ultima_consulta_em ? <>Última consulta em <span className="font-num">{formatarDataHora(captura.ultima_consulta_em)}</span>. </> : null}
            {captura.proxima_consulta_em ? <>Próxima a partir de <span className="font-num">{formatarDataHora(captura.proxima_consulta_em)}</span> (a SEFAZ pede 1 hora entre consultas). </> : null}
            Ciência da Operação registrada automaticamente.
          </p>
        ) : (
          <p className="text-sm text-texto-2">
            Desligada. Ao ligar, no cadastro da empresa, o Contask consulta a SEFAZ e registra a Ciência da Operação para baixar o XML completo.
          </p>
        )}
        {captura.ligada && captura.ultimo_erro && (
          <p className="flex items-start gap-1.5 text-xs leading-relaxed text-texto-2"><Info className="mt-px size-4 shrink-0" aria-hidden />{captura.ultimo_erro}</p>
        )}
        {!captura.certificado.ok && (
          <p className="flex items-start gap-1.5 text-sm text-texto-2">
            <ShieldX className="mt-0.5 size-4 shrink-0 text-cancelada" aria-hidden />
            <span>A SEFAZ exige o certificado e-CNPJ da própria empresa (procuração não vale). <Link to={`/empresas/${empresaId}`} className="font-medium text-destaque hover:underline">Enviar certificado</Link></span>
          </p>
        )}
      </div>
    </section>
  );
}

function SeloDestinacao({ n }: { n: NotaEntrada }) {
  if (n.manifesto) return <Selo tom="ok" icone={BadgeCheck}>{n.manifesto.rotulo}</Selo>;
  return <Selo tom="neutro" icone={CircleDashed}>Sem destinação</Selo>;
}

function SeloOrigem({ n }: { n: NotaEntrada }) {
  if (n.origem !== "importada") return null;
  return (
    <Dica texto="Enviada por XML. Fica com as notas capturadas e sai nas exportações normalmente." lado="top">
      <span tabIndex={0} className="rounded-md"><Selo tom="neutro" icone={FileUp}>Importada</Selo></span>
    </Dica>
  );
}

function SeloSituacao({ n }: { n: NotaEntrada }) {
  if (n.situacao === "cancelada") return <Selo tom="erro" icone={Ban}>Cancelada</Selo>;
  if (n.situacao === "denegada") return <Selo tom="erro" icone={ShieldX}>Denegada</Selo>;
  return <Selo tom="ok" icone={BadgeCheck}>Autorizada</Selo>;
}

/** XML num ícone só: o estado (completo, aguardando, só resumo) na cor e na dica, e o download no clique. */
function IconeXml({ n, grande }: { n: NotaEntrada; grande?: boolean }) {
  const { emTeste } = useTesteGratis();
  const [Icone, cor, dica] = n.completa
    ? [FileCode2, "text-texto-2 hover:text-destaque", "XML completo. Clique para baixar."]
    : n.ciencia_erro && !n.ciencia_em
      ? [AlertTriangle, "text-rejeitada", `Só o resumo: a SEFAZ recusou a ciência (${n.ciencia_erro}). Clique para baixar o resumo.`]
      : [Clock, "text-destaque", "Aguardando o XML completo da SEFAZ. Clique para baixar o resumo."];
  const tam = grande ? "size-11" : "size-8";
  const texto = n.origem === "importada" ? `${dica} Enviada por XML.` : dica;
  if (emTeste) {
    return (
      <Dica texto={`${dica.split(".")[0]}. ${CONTRATE}`} lado="top">
        <span tabIndex={0} className={cn("inline-flex items-center justify-center rounded-lg", tam, cor)}><Icone className="size-4" aria-hidden /></span>
      </Dica>
    );
  }
  return (
    <Dica texto={texto} lado="top">
      <a href={`/api/entradas/${n.id}/xml`} aria-label={`${dica.split(".")[0]} da nota ${n.numero ?? ""}: baixar`}
        className={cn("relative inline-flex items-center justify-center rounded-lg transition-colors hover:bg-superficie-2", tam, cor)}>
        <Icone className="size-4" aria-hidden />
        {n.origem === "importada" && <FileUp className="absolute -right-0.5 -top-0.5 size-3 text-texto-2" aria-hidden />}
      </a>
    </Dica>
  );
}

/** Destinação (manifesto interno) e manifestação na SEFAZ na mesma linha; o clique abre os dois. */
function DestinacaoManifestacao({ n, abrir }: { n: NotaEntrada; abrir: (id: number) => void }) {
  const manif = n.manifestacao ? MANIFESTACAO_CURTA[n.manifestacao] ?? n.manifestacao_descricao : "Sem manifestação";
  const dica = `Na SEFAZ: ${n.manifestacao_descricao ?? "sem manifestação"}${n.ciencia_em && n.manifestacao === "210210" ? `, pelo Contask em ${formatarDataHora(n.ciencia_em)}` : ""}. Clique para indicar a destinação ou manifestar.`;
  return (
    <Dica texto={dica} lado="top">
      <button type="button" onClick={() => abrir(n.id)}
        className="-mx-1.5 inline-flex max-w-full items-center gap-2 whitespace-nowrap rounded-lg px-1.5 py-1 text-left hover:bg-superficie-2">
        <SeloDestinacao n={n} />
        <span className={cn("truncate text-xs", n.manifestacao && n.manifestacao !== "210210" ? "font-medium text-texto" : "text-texto-2")}>{manif}</span>
      </button>
    </Dica>
  );
}

type Selecao = { marcadas: number[]; marcar: (id: number, v: boolean) => void };

function Tabela({ itens, carregando, marcadas, marcar, abrir }: { itens: NotaEntrada[]; carregando: boolean; abrir: (id: number) => void } & Selecao) {
  return (
    <div className={cn("overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 transition-opacity duration-150", carregando && "opacity-70")}>
      <table className="w-full min-w-[1180px] table-fixed whitespace-nowrap text-sm">
        <colgroup>
          <col className="w-11" /><col /><col className="w-12" /><col className="w-[120px]" /><col className="w-[120px]" /><col className="w-[140px]" />
          <col className="w-[124px]" /><col className="w-14" /><col className="w-[260px]" />
        </colgroup>
        <thead className="whitespace-nowrap border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
          <tr>
            <th className="py-2.5 pl-4"><span className="sr-only">Marcar</span></th>
            <th className="px-3 py-2.5 font-medium">Fornecedor</th>
            <th className="px-3 py-2.5 font-medium">UF</th>
            <th className="px-3 py-2.5 font-medium">Número / Série</th>
            <th className="px-3 py-2.5 text-right font-medium">Valor</th>
            <th className="px-3 py-2.5 font-medium">Emissão</th>
            <th className="px-3 py-2.5 font-medium">Situação</th>
            <th className="px-2 py-2.5 text-center font-medium">XML</th>
            <th className="px-3 py-2.5 font-medium">Destinação e manifestação</th>
          </tr>
        </thead>
        <tbody>
          {itens.map((n) => {
            const cancelada = n.situacao !== "autorizada";
            return (
              <tr key={n.id} className={cn("border-b border-borda last:border-0 hover:bg-superficie-2", marcadas.includes(n.id) && "bg-destaque-suave/40")}>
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
                <td className="px-3 py-2 text-texto-2">{n.emitente_uf ?? "—"}</td>
                <td className="px-3 py-2 font-num text-[13px] tabular-nums">{n.numero ?? "—"}<span className="text-texto-2"> / {n.serie ?? "—"}</span></td>
                <td className={cn("px-3 py-2 text-right font-num text-[13px] tabular-nums", cancelada && "text-texto-2 line-through")}>{moeda(n.valor_total)}</td>
                <td className="whitespace-nowrap px-3 py-2 font-num text-[13px] tabular-nums text-texto-2">{dataHoraXml(n.data_emissao)}</td>
                <td className="px-3 py-2"><SeloSituacao n={n} /></td>
                <td className="px-2 py-2 text-center"><IconeXml n={n} /></td>
                <td className="min-w-0 px-3 py-2"><DestinacaoManifestacao n={n} abrir={abrir} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Cartoes({ itens, carregando, marcadas, marcar, abrir }: { itens: NotaEntrada[]; carregando: boolean; abrir: (id: number) => void } & Selecao) {
  return (
    <ul className={cn("grid gap-2 transition-opacity duration-150 md:grid-cols-2 lg:hidden", carregando && "opacity-70")}>
      {itens.map((n) => (
        <li key={n.id} className="overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
          <div className="px-4 pb-3 pt-3.5">
            <div className="flex items-start gap-3">
              <input type="checkbox" className="mt-1 size-5 shrink-0 accent-destaque" aria-label={`Marcar a nota ${n.numero ?? ""} de ${n.emitente_nome ?? "fornecedor"}`}
                checked={marcadas.includes(n.id)} onChange={(e) => marcar(n.id, e.target.checked)} />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{n.emitente_nome ?? "—"}</div>
                {n.emitente_doc && <div className="font-num text-xs text-texto-2">{formatarDoc(n.emitente_doc)}</div>}
              </div>
              <div className={cn("shrink-0 text-right font-num text-[15px] font-bold", n.situacao !== "autorizada" && "text-texto-2 line-through")}>{moeda(n.valor_total)}</div>
            </div>
            <div className="mt-2 font-num text-xs text-texto-2">Nº {n.numero ?? "—"} · {dataHoraXml(n.data_emissao)}</div>
            <div className="mt-2 flex items-center gap-1.5"><SeloSituacao n={n} /><SeloOrigem n={n} /><span className="ml-auto"><IconeXml n={n} grande /></span></div>
            <div className="mt-1"><DestinacaoManifestacao n={n} abrir={abrir} /></div>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function TabelaEsqueleto() {
  return (
    <div className="space-y-px overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1" aria-label="Carregando notas">
      {Array.from({ length: 6 }).map((_, i) => <div key={i} className="flex gap-4 px-4 py-3"><Esqueleto className="h-9 flex-1" /><Esqueleto className="h-9 w-24" /><Esqueleto className="h-9 w-28" /></div>)}
    </div>
  );
}

export function Paginacao({ pagina, paginas, total, limite, ir }: { pagina: number; paginas: number; total: number; limite: number; ir: (p: number) => void }) {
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
