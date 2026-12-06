import {
  AlertTriangle, BadgeCheck, Ban, ChevronLeft, ChevronRight, CircleDashed, Clock, FileCode2, FileText, Loader2, PackageOpen,
  Power, Search, ShieldX, X, type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Copiar } from "@/components/Copiar";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Segmentado } from "@/components/ui/abas";
import { Input } from "@/components/ui/campos";
import { Dica } from "@/components/ui/tooltip";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { useCaptura, useEntradas, useMudarCaptura, type Captura, type NotaEntrada } from "@/lib/entradas";
import { formatarDataHora, formatarDoc } from "@/lib/formato";
import { dataHoraXml, moeda, periodo } from "@/lib/notas";
import { CONTRATE, useTesteGratis } from "@/lib/sessao";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";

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
    page: Number(p.get("page")) || 1, definir,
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

  const filtros = useMemo(() => ({ q: f.q, inicio: f.inicio, fim: f.fim, situacao: f.situacao, page: f.page }),
    [f.q, f.inicio, f.fim, f.situacao, f.page]);
  const lista = useEntradas(empresa?.id, filtros);
  const captura = useCaptura(empresa?.id);

  if (carregando) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><EstadoSemEmpresa icone={PackageOpen} /></>;

  const temFiltro = !!(f.q || f.inicio || f.fim || f.situacao);
  const d = lista.data;
  const atalhoAtivo = ATALHOS.find((a) => { const [i, fi] = periodo(a.id); return i === f.inicio && fi === f.fim; })?.id;

  return (
    <>
      <Cabecalho titulo={TITULO} descricao={DESCRICAO} />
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
              ? "A captura está ligada. As notas dos últimos 90 dias aparecem aqui conforme a SEFAZ entrega."
              : "Ligue a captura acima para receber as NF-e destinadas a esta empresa."}
        </EstadoVazio>
      )}
      {d && d.total > 0 && (
        <>
          <div className="hidden lg:block"><Tabela itens={d.itens} carregando={lista.isFetching} /></div>
          <Cartoes itens={d.itens} carregando={lista.isFetching} />
          <Paginacao pagina={d.pagina} paginas={Math.max(1, Math.ceil(d.total / d.por_pagina))} total={d.total} limite={d.por_pagina}
            ir={(p) => f.definir({ page: p > 1 ? String(p) : null }, true)} />
        </>
      )}
    </>
  );
}

const SITUACAO_CAPTURA: Record<Captura["situacao"], [("ok" | "alerta" | "erro" | "neutro" | "destaque"), LucideIcon, string]> = {
  nunca: ["neutro", Clock, "Primeira consulta agendada"],
  buscando: ["destaque", Loader2, "Consultando a SEFAZ"],
  em_dia: ["ok", BadgeCheck, "Em dia"],
  bloqueada: ["alerta", Clock, "Aguardando a SEFAZ"],
  sem_certificado: ["erro", ShieldX, "Sem certificado da empresa"],
  erro: ["erro", AlertTriangle, "Erro na última consulta"],
};

function PainelCaptura({ empresaId, captura, carregando, erro, tentarDeNovo }: {
  empresaId: number; captura?: Captura; carregando: boolean; erro: string | null; tentarDeNovo: () => void;
}) {
  const mudar = useMudarCaptura(empresaId);
  if (carregando) return <Esqueleto className="mb-4 h-24 w-full rounded-2xl" />;
  if (erro) return <div className="mb-4"><EstadoErro mensagem={erro} tentarDeNovo={tentarDeNovo} /></div>;
  if (!captura) return null;

  const ligar = () => void confirmar({
    titulo: "Ligar a captura de NF-e de entrada?",
    mensagem: "A SEFAZ só libera o XML completo depois da Ciência da Operação. O Contask registra essa ciência sozinho, " +
      "em nome da empresa, em cada NF-e nova. A ciência não confirma nem recusa a compra. A confirmação, o desconhecimento " +
      "ou a operação não realizada continuam com a empresa, em até 90 dias da autorização (sem isso, a operação é " +
      "considerada confirmada). Você declara ter poderes para autorizar isso em nome da empresa (Termos de Uso, seção 5).",
    acao: "Ligar e registrar a ciência",
  }).then((sim) => sim && mudar.mutate(true, {
    onSuccess: () => toast.success("Captura ligada. A primeira consulta sai em alguns minutos."),
    onError: (e) => toast.error((e as Error).message),
  }));
  const desligar = () => void confirmar({
    titulo: "Desligar a captura?",
    mensagem: "Nenhuma consulta nem ciência nova será feita para esta empresa. As notas já capturadas continuam aqui.",
    acao: "Desligar", perigo: true,
  }).then((sim) => sim && mudar.mutate(false, { onError: (e) => toast.error((e as Error).message) }));

  const [tom, icone, texto] = captura.ligada ? SITUACAO_CAPTURA[captura.situacao] : ["neutro", CircleDashed, "Desligada"] as const;
  return (
    <section aria-label="Captura de NF-e" className="mb-4 rounded-2xl border border-borda bg-superficie p-4 shadow-1">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[15px] font-semibold">Captura pela SEFAZ</h2>
            <Selo tom={tom} icone={icone} className={captura.situacao === "buscando" && captura.ligada ? "[&_svg]:animate-spin" : undefined}>{texto}</Selo>
          </div>
          {captura.ligada ? (
            <p className="text-sm text-texto-2">
              {captura.ultima_consulta_em ? <>Última consulta em <span className="font-num">{formatarDataHora(captura.ultima_consulta_em)}</span>. </> : null}
              {captura.proxima_consulta_em ? <>Próxima a partir de <span className="font-num">{formatarDataHora(captura.proxima_consulta_em)}</span> (a SEFAZ pede 1 hora entre consultas). </> : null}
              Ciência da Operação registrada automaticamente.
            </p>
          ) : (
            <p className="text-sm text-texto-2">
              Desligada. Ao ligar, o Contask consulta a SEFAZ e registra a Ciência da Operação para baixar o XML completo.
            </p>
          )}
          {captura.ligada && captura.ultimo_erro && (
            <p className="flex items-start gap-1.5 text-sm text-rejeitada"><AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />{captura.ultimo_erro}</p>
          )}
          {!captura.certificado.ok && (
            <p className="flex items-start gap-1.5 text-sm text-texto-2">
              <ShieldX className="mt-0.5 size-4 shrink-0 text-cancelada" aria-hidden />
              <span>A SEFAZ exige o certificado e-CNPJ da própria empresa (procuração não vale). <Link to={`/empresas/${empresaId}`} className="font-medium text-destaque hover:underline">Enviar certificado</Link></span>
            </p>
          )}
        </div>
        <Button variante={captura.ligada ? "secundario" : "primario"} disabled={mudar.isPending || (!captura.ligada && !captura.certificado.ok)}
          onClick={captura.ligada ? desligar : ligar} className="shrink-0">
          {mudar.isPending ? <Loader2 className="animate-spin" /> : <Power />}
          {captura.ligada ? "Desligar" : "Ligar captura"}
        </Button>
      </div>
    </section>
  );
}

function SeloSituacao({ n }: { n: NotaEntrada }) {
  if (n.situacao === "cancelada") return <Selo tom="erro" icone={Ban}>Cancelada</Selo>;
  if (n.situacao === "denegada") return <Selo tom="erro" icone={ShieldX}>Denegada</Selo>;
  return <Selo tom="ok" icone={BadgeCheck}>Autorizada</Selo>;
}

function SeloXml({ n }: { n: NotaEntrada }) {
  if (n.completa) return <Selo tom="neutro" icone={FileCode2}>XML completo</Selo>;
  if (n.ciencia_erro && !n.ciencia_em)
    return (
      <Dica texto={`A SEFAZ recusou a ciência: ${n.ciencia_erro}`} lado="top">
        <span tabIndex={0} className="rounded-md"><Selo tom="alerta" icone={AlertTriangle}>Só resumo</Selo></span>
      </Dica>
    );
  return <Selo tom="destaque" icone={Clock}>Aguardando XML</Selo>;
}

function Manifestacao({ n }: { n: NotaEntrada }) {
  const conclusiva = n.manifestacao && n.manifestacao !== "210210";
  const dias = n.dias_para_prazo;
  return (
    <div className="text-[13px] leading-tight">
      <div>{n.manifestacao_descricao ?? "Sem manifestação"}</div>
      {n.ciencia_em && n.manifestacao === "210210" && (
        <div className="text-xs text-texto-2">pelo Contask em <span className="font-num">{formatarDataHora(n.ciencia_em)}</span></div>
      )}
      {!conclusiva && n.situacao === "autorizada" && dias !== null && (
        <div className={cn("font-num text-xs", dias <= 10 ? "font-medium text-rejeitada" : "text-texto-2")}>
          {dias >= 0 ? `${dias} dia${dias === 1 ? "" : "s"} para a manifestação conclusiva` : "Prazo encerrado: operação tida como confirmada"}
        </div>
      )}
    </div>
  );
}

function AcaoXml({ n, compacto }: { n: NotaEntrada; compacto?: boolean }) {
  const { emTeste } = useTesteGratis();
  if (emTeste) return <span className="text-xs text-texto-2" title={CONTRATE}>Download no plano</span>;
  const rotulo = n.completa ? "XML" : "Resumo";
  return (
    <a href={`/api/entradas/${n.id}/xml`} className={cn("inline-flex items-center gap-1.5 rounded-lg text-texto-2 hover:text-destaque",
      compacto ? "h-11 flex-1 justify-center font-medium" : "p-1.5")} aria-label={`Baixar ${rotulo.toLowerCase()} da nota ${n.numero ?? ""}`}>
      {n.completa ? <FileCode2 className="size-4" aria-hidden /> : <FileText className="size-4" aria-hidden />}
      {compacto && rotulo}
    </a>
  );
}

function Tabela({ itens, carregando }: { itens: NotaEntrada[]; carregando: boolean }) {
  return (
    <div className={cn("overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 transition-opacity duration-150", carregando && "opacity-70")}>
      <table className="w-full min-w-[1080px] table-fixed text-sm">
        <colgroup>
          <col /><col className="w-12" /><col className="w-[110px]" /><col className="w-[120px]" /><col className="w-[135px]" />
          <col className="w-[120px]" /><col className="w-[140px]" /><col className="w-[200px]" /><col className="w-12" />
        </colgroup>
        <thead className="whitespace-nowrap border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
          <tr>
            <th className="px-4 py-2.5 font-medium">Fornecedor</th>
            <th className="px-3 py-2.5 font-medium">UF</th>
            <th className="px-3 py-2.5 font-medium">Número / Série</th>
            <th className="px-3 py-2.5 text-right font-medium">Valor</th>
            <th className="px-3 py-2.5 font-medium">Emissão</th>
            <th className="px-3 py-2.5 font-medium">Situação</th>
            <th className="px-3 py-2.5 font-medium">XML</th>
            <th className="px-3 py-2.5 font-medium">Manifestação</th>
            <th className="px-3 py-2.5"><span className="sr-only">Baixar</span></th>
          </tr>
        </thead>
        <tbody>
          {itens.map((n) => {
            const cancelada = n.situacao !== "autorizada";
            return (
              <tr key={n.id} className="border-b border-borda last:border-0 hover:bg-superficie-2">
                <td className="min-w-0 px-4 py-2">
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
                <td className="px-3 py-2"><SeloXml n={n} /></td>
                <td className="px-3 py-2"><Manifestacao n={n} /></td>
                <td className="px-3 py-2"><AcaoXml n={n} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Cartoes({ itens, carregando }: { itens: NotaEntrada[]; carregando: boolean }) {
  return (
    <ul className={cn("grid gap-2 transition-opacity duration-150 md:grid-cols-2 lg:hidden", carregando && "opacity-70")}>
      {itens.map((n) => (
        <li key={n.id} className="overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
          <div className="px-4 pb-3 pt-3.5">
            <div className="flex items-start gap-3">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{n.emitente_nome ?? "—"}</div>
                {n.emitente_doc && <div className="font-num text-xs text-texto-2">{formatarDoc(n.emitente_doc)}</div>}
              </div>
              <div className={cn("shrink-0 text-right font-num text-[15px] font-semibold", n.situacao !== "autorizada" && "text-texto-2 line-through")}>{moeda(n.valor_total)}</div>
            </div>
            <div className="mt-2 font-num text-xs text-texto-2">Nº {n.numero ?? "—"} · {dataHoraXml(n.data_emissao)}</div>
            <div className="mt-2 flex flex-wrap gap-1.5"><SeloSituacao n={n} /><SeloXml n={n} /></div>
            <div className="mt-2"><Manifestacao n={n} /></div>
          </div>
          <div className="flex border-t border-borda text-[13px] active:bg-superficie-2"><AcaoXml n={n} compacto /></div>
        </li>
      ))}
    </ul>
  );
}

function TabelaEsqueleto() {
  return (
    <div className="space-y-px overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1" aria-label="Carregando notas">
      {Array.from({ length: 6 }).map((_, i) => <div key={i} className="flex gap-4 px-4 py-3"><Esqueleto className="h-9 flex-1" /><Esqueleto className="h-9 w-24" /><Esqueleto className="h-9 w-28" /></div>)}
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
