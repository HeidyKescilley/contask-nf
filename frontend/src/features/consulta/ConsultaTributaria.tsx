import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, CircleDashed, HelpCircle, Landmark, Scale, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";

// ---------------------------------------------------------------------------
// Tipos da API (/api/consulta)
// ---------------------------------------------------------------------------

interface Ano { ano: number; cbs: number; ibs_uf: number; ibs_mun: number; projecao: boolean; fonte: string }
/** Vazio (null): sem valor para o ano (alíquota fixa só com o total da lei, ou ainda não divulgada). */
interface Efetivas { cbs: number | null; ibs_uf: number | null; ibs_mun: number | null; ibs: number | null; total: number | null; regra: string | null }
interface Classificacao {
  codigo: string; descricao: string; cst: string; cst_descricao: string; tipo_aliquota: string;
  reducao: { cbs?: number; ibs_uf?: number; ibs_mun?: number }; credito_adquirente: boolean;
  fundamento: { curto: string; texto: string } | null;
  aliquotas: { ano: number; projecao: boolean; efetivas: Efetivas | null }[];
}
interface Opcao { cindop: { codigo: string; tipo: string | null; local: string | null }; cclasstrib: string; onerosa: boolean; adquirente_exterior: boolean }
interface NbsItem { codigo: string; codigo_formatado: string; descricao: string | null; opcoes: Opcao[]; outras_classificacoes: string[] }
interface ItemTrib {
  item: string; descricao: string | null; grupo: string | null;
  ctribnac: { codigo: string; codigo_formatado: string; descricao: string }[];
  nbs: NbsItem[]; classificacoes: Classificacao[];
}
interface RespTrib {
  consulta: string; interpretado_como: string; data: string; anos: Ano[]; itens: ItemTrib[];
  fonte: { repositorio: string; versao_base: string | null; data_base: string | null };
}
interface LinhaRet { tributo: string; aliquota: number | null; situacao: "sim" | "depende" | "nao"; motivo: string; base_legal: string; valor: number | null }
interface AvaliacaoRet { ano: number; linhas: LinhaRet[]; iss_local: string; total_retido: number | null; liquido: number | null; observacoes: string[] }
interface RespRet { itens: { item: string; descricao: string | null; ano_atual: AvaliacaoRet; ano_seguinte: AvaliacaoRet }[] }

const EXEMPLOS = ["contabilidade", "desenvolvimento de software", "17.19", "07.02.01", "1.1302.21.00", "locação de imóveis"];

const pct = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : `${v.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}%`;
const dataBr = (iso: string | null) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "—");

// ---------------------------------------------------------------------------
// Página
// ---------------------------------------------------------------------------

export function ConsultaTributaria() {
  const [params, setParams] = useSearchParams();
  const aba = params.get("aba") === "retencoes" ? "retencoes" : "reforma";
  const q = params.get("q") ?? "";
  const [texto, setTexto] = useState(q);
  useEffect(() => setTexto(q), [q]);

  const definir = (mud: Record<string, string | null>) => setParams((p) => {
    const n = new URLSearchParams(p);
    for (const [k, v] of Object.entries(mud)) if (v) n.set(k, v); else n.delete(k);
    return n;
  }, { replace: true });
  const buscar = (v: string) => definir({ q: v.trim() || null });

  return (
    <>
      <Cabecalho titulo="Consulta tributária"
        descricao="Códigos da reforma (IBS/CBS) e retenções de um serviço, a partir da tabela oficial da Receita." />

      <div className="mb-5 space-y-3">
        <Segmentado rotulo="Tipo de consulta" valor={aba} aoTrocar={(id) => definir({ aba: id === "reforma" ? null : id })}
          itens={[{ id: "reforma", rotulo: "Reforma: IBS e CBS" }, { id: "retencoes", rotulo: "Retenções" }]} />
        <form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); buscar(texto); }}>
          <CampoBusca texto={texto} setTexto={setTexto} buscar={(v) => { setTexto(v); buscar(v); }} />
          <Button type="submit" variante="primario" className="h-10 px-5">Consultar</Button>
        </form>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-texto-2">
          <span>Exemplos:</span>
          {EXEMPLOS.map((ex) => (
            <button key={ex} type="button" onClick={() => { setTexto(ex); buscar(ex); }}
              className="rounded-md border border-borda bg-superficie px-2 py-1 font-medium text-texto hover:border-destaque hover:text-destaque">{ex}</button>
          ))}
        </div>
      </div>

      {aba === "reforma" ? <Reforma q={q} /> : <Retencoes q={q} definir={definir} params={params} />}
    </>
  );
}

interface Sugestao { item: string; descricao: string | null; detalhe: string | null }

/** Campo de busca com sugestões enquanto digita (combobox: setas, Enter e Esc). */
function CampoBusca({ texto, setTexto, buscar }: { texto: string; setTexto: (v: string) => void; buscar: (v: string) => void }) {
  const [aberto, setAberto] = useState(false);
  const [ativo, setAtivo] = useState(-1);
  const [termo, setTermo] = useState("");
  useEffect(() => { const t = setTimeout(() => setTermo(texto), 180); return () => clearTimeout(t); }, [texto]);
  const sug = useQuery({
    enabled: aberto && termo.trim().length >= 2, queryKey: ["consulta", "sugestoes", termo],
    queryFn: () => api<Sugestao[]>(`/api/consulta/sugestoes?${new URLSearchParams({ q: termo })}`),
    staleTime: 300_000, placeholderData: (ant) => ant,
  });
  const lista = aberto && texto.trim().length >= 2 ? sug.data ?? [] : [];
  useEffect(() => setAtivo(-1), [termo]);
  const escolher = (x: Sugestao) => { setAberto(false); buscar(x.item); };
  return (
    <div className="relative flex-1">
      <Search className="pointer-events-none absolute left-3 top-1/2 z-10 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
      <Input value={texto} className="pl-9 pr-9" aria-label="Serviço, item da LC 116 ou NBS" autoComplete="off"
        role="combobox" aria-expanded={lista.length > 0} aria-controls="consulta-sugestoes" aria-autocomplete="list"
        aria-activedescendant={ativo >= 0 ? `sugestao-${ativo}` : undefined}
        placeholder="Descreva o serviço ou digite o item da LC 116, o código de tributação nacional ou a NBS"
        onChange={(e) => { setTexto(e.target.value); setAberto(true); }}
        onFocus={() => setAberto(true)}
        onBlur={() => setTimeout(() => setAberto(false), 120)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" && lista.length) { e.preventDefault(); setAberto(true); setAtivo((a) => (a + 1) % lista.length); }
          else if (e.key === "ArrowUp" && lista.length) { e.preventDefault(); setAtivo((a) => (a <= 0 ? lista.length - 1 : a - 1)); }
          else if (e.key === "Enter" && ativo >= 0 && lista[ativo]) { e.preventDefault(); escolher(lista[ativo]); }
          else if (e.key === "Enter") setAberto(false);
          else if (e.key === "Escape") setAberto(false);
        }} />
      {texto && (
        <button type="button" onClick={() => { setTexto(""); buscar(""); }} aria-label="Limpar"
          className="absolute right-1 top-1/2 flex size-8 -translate-y-1/2 items-center justify-center rounded-lg text-texto-2 hover:bg-superficie-2 hover:text-texto">
          <X className="size-4" />
        </button>
      )}
      {lista.length > 0 && (
        <ul id="consulta-sugestoes" role="listbox" aria-label="Sugestões"
          className="absolute inset-x-0 top-full z-30 mt-1 max-h-80 overflow-y-auto rounded-xl border border-borda bg-superficie p-1 shadow-3">
          {lista.map((x, i) => (
            <li key={x.item} id={`sugestao-${i}`} role="option" aria-selected={i === ativo}
              onMouseDown={(e) => { e.preventDefault(); escolher(x); }} onMouseEnter={() => setAtivo(i)}
              className={cn("flex cursor-pointer items-baseline gap-3 rounded-lg px-3 py-2 text-sm", i === ativo && "bg-superficie-2")}>
              <span className="w-16 shrink-0 font-num font-semibold">{x.item}</span>
              <span className="min-w-0">
                <span className="line-clamp-2">{x.descricao}</span>
                {x.detalhe && <span className="block truncate text-xs text-texto-2">{x.detalhe}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SemConsulta() {
  return (
    <EstadoVazio icone={Search} titulo="Digite o serviço para consultar">
      Pode ser o texto do serviço (ex.: honorários contábeis), o item da LC 116 (17.19), o código de tributação
      nacional (17.19.01) ou a NBS (1.1302.21.00).
    </EstadoVazio>
  );
}

function NadaEncontrado({ q }: { q: string }) {
  return (
    <EstadoVazio icone={HelpCircle} titulo={`Nada encontrado para "${q}"`}>
      Tente outra palavra do serviço (ex.: a profissão ou a atividade) ou o código do item da LC 116.
    </EstadoVazio>
  );
}

// ---------------------------------------------------------------------------
// Reforma: IBS e CBS
// ---------------------------------------------------------------------------

function Reforma({ q }: { q: string }) {
  const r = useQuery({
    enabled: q.length >= 2, queryKey: ["consulta", "tributaria", q],
    queryFn: () => api<RespTrib>(`/api/consulta/tributaria?${new URLSearchParams({ q })}`), staleTime: 300_000,
  });
  if (q.length < 2) return <SemConsulta />;
  if (r.isLoading) return <div className="space-y-3"><Esqueleto className="h-40 w-full" /><Esqueleto className="h-64 w-full" /></div>;
  if (r.isError) return <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />;
  const d = r.data!;
  if (!d.itens.length) return <NadaEncontrado q={q} />;
  const [atual, seguinte] = d.anos;
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2">
        {[atual, seguinte].map((a) => (
          <div key={a.ano} className="rounded-xl border border-borda bg-superficie p-4 shadow-1">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-semibold">Alíquotas de referência em {a.ano}</span>
              {a.projecao ? <Selo tom="alerta" icone={CircleDashed}>Projeção</Selo> : <Selo tom="ok" icone={BadgeCheck}>Vigente</Selo>}
            </div>
            <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 font-num text-sm">
              <span>CBS <b>{pct(a.cbs)}</b></span>
              <span>IBS estadual <b>{pct(a.ibs_uf)}</b></span>
              <span>IBS municipal <b>{pct(a.ibs_mun)}</b></span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-texto-2">{a.fonte}</p>
          </div>
        ))}
      </div>
      {d.itens.map((it) => <CartaoReforma key={it.item} it={it} anos={d.anos} />)}
      <p className="text-xs text-texto-2">
        Fonte: tabela de correlação da NFS-e (Anexo VIII) e classificações tributárias da{" "}
        <a href={d.fonte.repositorio} target="_blank" rel="noreferrer" className="text-destaque hover:underline">calculadora oficial da Receita Federal</a>
        {d.fonte.versao_base && <> (base {d.fonte.versao_base}, de {dataBr(d.fonte.data_base)})</>}. Consulta de apoio: confira as condições
        de cada classificação antes de emitir.
      </p>
    </div>
  );
}

function CartaoReforma({ it, anos }: { it: ItemTrib; anos: Ano[] }) {
  const porCodigo = Object.fromEntries(it.classificacoes.map((c) => [c.codigo, c]));
  return (
    <section className="overflow-hidden rounded-xl border border-borda bg-superficie shadow-1">
      <header className="border-b border-borda px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className="font-num text-base font-semibold">{it.item}</span>
          <h2 className="text-base font-semibold">{it.descricao}</h2>
        </div>
        {it.grupo && <p className="text-xs text-texto-2">LC 116 · {it.grupo}</p>}
        {it.ctribnac.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {it.ctribnac.map((c) => (
              <span key={c.codigo} title={c.descricao} className="rounded-md bg-superficie-2 px-2 py-0.5 text-xs">
                <b className="font-num">{c.codigo_formatado}</b> <span className="text-texto-2">{c.descricao.length > 70 ? `${c.descricao.slice(0, 70)}…` : c.descricao}</span>
              </span>
            ))}
          </div>
        )}
      </header>

      <div className="px-4 py-4 sm:px-5">
        <h3 className="mb-2 text-sm font-semibold">Classificação tributária e alíquotas</h3>
        <div className="overflow-x-auto rounded-lg border border-borda">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="bg-superficie-2/60 text-left text-xs text-texto-2">
              <tr>
                <th className="px-3 py-2 font-medium">cClassTrib</th>
                <th className="px-3 py-2 font-medium">CST IBS/CBS</th>
                <th className="px-3 py-2 font-medium">Redução</th>
                {anos.map((a) => <th key={a.ano} className="px-3 py-2 text-right font-medium">{a.ano}{a.projecao ? "*" : ""}: CBS · IBS · total</th>)}
              </tr>
            </thead>
            <tbody>
              {it.classificacoes.map((c) => (
                <tr key={c.codigo} className="border-t border-borda align-top">
                  <td className="px-3 py-2.5">
                    <div className="font-num font-semibold">{c.codigo}</div>
                    <div className="text-xs text-texto-2">{c.descricao}</div>
                    {c.fundamento && (
                      <details className="mt-1 text-xs">
                        <summary className="cursor-pointer text-destaque">{c.fundamento.curto} da LC 214/2025</summary>
                        <p className="mt-1 whitespace-pre-line leading-relaxed text-texto-2">{c.fundamento.texto}</p>
                      </details>
                    )}
                  </td>
                  <td className="px-3 py-2.5"><span className="font-num font-semibold">{c.cst}</span><div className="text-xs text-texto-2">{c.cst_descricao}</div></td>
                  <td className="px-3 py-2.5 font-num">{c.reducao.cbs ? pct(c.reducao.cbs) : "—"}</td>
                  {c.aliquotas.map((a) => (
                    <td key={a.ano} className="px-3 py-2.5 text-right font-num tabular-nums">
                      {!a.efetivas ? <span className="text-texto-2">sem IBS/CBS na nota</span>
                        : a.efetivas.total === null ? <span className="text-texto-2">a definir</span>
                          : a.efetivas.cbs === null ? <><span className="text-texto-2">total</span> <b>{pct(a.efetivas.total)}</b></>
                            : <>{pct(a.efetivas.cbs)} · {pct(a.efetivas.ibs)} · <b>{pct(a.efetivas.total)}</b></>}
                      {a.efetivas?.regra && <div className="mt-0.5 max-w-[16rem] text-left text-[11px] font-sans leading-snug text-texto-2 sm:ml-auto">{a.efetivas.regra}</div>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {anos.some((a) => a.projecao) && <p className="mt-1.5 text-xs text-texto-2">* Projeção com a CBS de 11,2% (referência do TCU).</p>}

        <h3 className="mb-2 mt-5 text-sm font-semibold">NBS e indicador da operação (cIndOp)</h3>
        <div className="overflow-x-auto rounded-lg border border-borda">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="bg-superficie-2/60 text-left text-xs text-texto-2">
              <tr>
                <th className="px-3 py-2 font-medium">NBS</th>
                <th className="px-3 py-2 font-medium">cIndOp</th>
                <th className="px-3 py-2 font-medium">cClassTrib</th>
              </tr>
            </thead>
            <tbody>
              {it.nbs.map((n) => n.opcoes.map((o, i) => (
                <tr key={`${n.codigo}-${i}`} className={cn("align-top", i === 0 && "border-t border-borda")}>
                  {i === 0 && (
                    <td className="px-3 py-2.5" rowSpan={n.opcoes.length}>
                      <div className="font-num font-semibold">{n.codigo_formatado}</div>
                      <div className="text-xs text-texto-2">{n.descricao}</div>
                      {n.outras_classificacoes.length > 0 && (
                        <div className="mt-1 text-xs text-texto-2">Também aceita: {n.outras_classificacoes.map((c) => (
                          <span key={c} className="font-num" title={porCodigo[c]?.descricao}>{c} </span>
                        ))}</div>
                      )}
                    </td>
                  )}
                  <td className="px-3 py-2.5">
                    <div className="font-num font-semibold">{o.cindop.codigo}</div>
                    <div className="text-xs text-texto-2">{o.cindop.tipo}{o.cindop.local && <> · incide no {o.cindop.local.toLowerCase()}</>}</div>
                    {o.adquirente_exterior && <div className="text-xs text-texto-2">Adquirente no exterior</div>}
                  </td>
                  <td className="px-3 py-2.5">
                    <span className="font-num font-semibold">{o.cclasstrib}</span>
                    {porCodigo[o.cclasstrib] && <span className="text-xs text-texto-2"> · CST {porCodigo[o.cclasstrib].cst}</span>}
                  </td>
                </tr>
              )))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Retenções
// ---------------------------------------------------------------------------

function Retencoes({ q, definir, params }: { q: string; definir: (m: Record<string, string | null>) => void; params: URLSearchParams }) {
  const valor = params.get("valor") ?? "";
  const simples = params.get("simples") === "1";
  const iss = params.get("iss") ?? "";
  const [v, setV] = useState(valor);
  const [a, setA] = useState(iss);
  const [ano, setAno] = useState<"atual" | "seguinte">("atual");
  useEffect(() => { const t = setTimeout(() => { if (v !== valor) definir({ valor: v || null }); }, 400); return () => clearTimeout(t); }, [v]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setTimeout(() => { if (a !== iss) definir({ iss: a || null }); }, 400); return () => clearTimeout(t); }, [a]); // eslint-disable-line react-hooks/exhaustive-deps

  const busca = new URLSearchParams({ q });
  if (valor) busca.set("valor", valor);
  if (simples) busca.set("simples", "true");
  if (iss) busca.set("aliquota_iss", iss);
  const r = useQuery({
    enabled: q.length >= 2, queryKey: ["consulta", "retencoes", busca.toString()],
    queryFn: () => api<RespRet>(`/api/consulta/retencoes?${busca}`), staleTime: 300_000, placeholderData: (ant) => ant,
  });
  const hoje = new Date().getFullYear();

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 items-end gap-3 rounded-xl border border-borda bg-superficie p-3 shadow-1 sm:flex sm:flex-wrap sm:p-4">
        <Campo rotulo="Valor do serviço (R$)" className="sm:w-48">
          {(p) => <Input {...p} value={v} inputMode="decimal" placeholder="Opcional" onChange={(e) => setV(e.target.value.replace(/[^\d.,]/g, ""))} />}
        </Campo>
        <Campo rotulo="Alíquota do ISS (%)" className="sm:w-40">
          {(p) => <Input {...p} value={a} inputMode="decimal" placeholder="2 a 5" onChange={(e) => setA(e.target.value.replace(/[^\d.,]/g, ""))} />}
        </Campo>
        <label className="col-span-2 flex h-10 items-center gap-2 text-sm">
          <input type="checkbox" checked={simples} onChange={(e) => definir({ simples: e.target.checked ? "1" : null })} className="size-4 accent-destaque" />
          Prestador optante do Simples Nacional
        </label>
        <Segmentado rotulo="Ano" pequeno valor={ano} aoTrocar={setAno} className="col-span-2 sm:ml-auto"
          itens={[{ id: "atual", rotulo: `Em ${hoje}` }, { id: "seguinte", rotulo: `A partir de ${hoje + 1}` }]} />
      </div>

      {q.length < 2 && <SemConsulta />}
      {q.length >= 2 && r.isLoading && <Esqueleto className="h-72 w-full" />}
      {q.length >= 2 && r.isError && <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />}
      {q.length >= 2 && r.data && !r.data.itens.length && <NadaEncontrado q={q} />}
      {q.length >= 2 && r.data?.itens.map((it) => {
        const av = ano === "atual" ? it.ano_atual : it.ano_seguinte;
        return (
          <section key={it.item} className="overflow-hidden rounded-xl border border-borda bg-superficie shadow-1">
            <header className="flex flex-wrap items-baseline gap-x-2 border-b border-borda px-4 py-3 sm:px-5">
              <span className="font-num text-base font-semibold">{it.item}</span>
              <h2 className="text-base font-semibold">{it.descricao}</h2>
            </header>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[680px] text-sm">
                <thead className="bg-superficie-2/60 text-left text-xs text-texto-2">
                  <tr>
                    <th className="px-4 py-2 font-medium">Tributo</th>
                    <th className="px-3 py-2 font-medium">Retenção</th>
                    <th className="px-3 py-2 text-right font-medium">Alíquota</th>
                    <th className="px-3 py-2 text-right font-medium">Valor</th>
                    <th className="px-3 py-2 font-medium">Por quê</th>
                  </tr>
                </thead>
                <tbody>
                  {av.linhas.map((l) => (
                    <tr key={l.tributo} className="border-t border-borda align-top">
                      <td className="px-4 py-2.5 font-semibold">{l.tributo}</td>
                      <td className="px-3 py-2.5">
                        {l.situacao === "sim" && <Selo tom="ok" icone={BadgeCheck}>Retém</Selo>}
                        {l.situacao === "depende" && <Selo tom="alerta" icone={Scale}>Depende</Selo>}
                        {l.situacao === "nao" && <Selo tom="neutro" icone={CircleDashed}>Não retém</Selo>}
                      </td>
                      <td className="px-3 py-2.5 text-right font-num">{l.situacao === "nao" && l.aliquota === null ? "—" : pct(l.aliquota)}</td>
                      <td className="px-3 py-2.5 text-right font-num">{l.valor !== null && l.situacao !== "nao" ? moeda(l.valor) : "—"}</td>
                      <td className="px-3 py-2.5 text-xs leading-relaxed">
                        {l.motivo}<div className="text-texto-2">{l.base_legal}</div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="space-y-2 border-t border-borda px-4 py-3 text-sm sm:px-5">
              {av.total_retido !== null && (
                <div className="flex flex-wrap gap-x-6 gap-y-1 font-num">
                  <span>Retido (certo): <b>{moeda(av.total_retido)}</b></span>
                  <span>Líquido a receber: <b>{moeda(av.liquido ?? 0)}</b></span>
                  <span className="text-xs text-texto-2">As retenções marcadas como "Depende" não entram na conta.</span>
                </div>
              )}
              <p className="flex items-start gap-1.5 text-xs text-texto-2"><Landmark className="mt-0.5 size-3.5 shrink-0" aria-hidden />{av.iss_local}</p>
            </div>
          </section>
        );
      })}
      {r.data && r.data.itens.length > 0 && (
        <Aviso tom="info">
          {r.data.itens[0].ano_atual.observacoes.join(" ")} É uma orientação: confira o contrato, a lei do município e a situação das partes.
        </Aviso>
      )}
    </div>
  );
}
