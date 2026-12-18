import { useMutation, useQuery } from "@tanstack/react-query";
import { BadgeCheck, Loader2, PackageSearch, Search, Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Input } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Condicoes, SeloCondicao, type CondicoesUso } from "@/features/consulta/Condicoes";
import { NavReforma, SeloTeste, pct } from "./comum";

interface Efetivas { cbs: number | null; ibs: number | null; total: number | null }
interface Classe {
  codigo: string; descricao: string; cst: string; cst_descricao: string; tipo_aliquota: string;
  reducao: { cbs?: number; ibs_uf?: number }; credito_adquirente: boolean;
  fundamento: { curto: string; texto: string } | null; condicoes: CondicoesUso | null;
  aliquotas: { ano: number; projecao: boolean; efetivas: Efetivas | null }[];
  anexo: string | null; item_anexo: string | null; condicao: string | null; alternativa?: boolean;
}
interface Item {
  ncm: string; ncm_formatado: string; descricao: string | null; hierarquia: { codigo: string; codigo_formatado: string; descricao: string | null }[]; regime_diferenciado: boolean;
  classificacoes: Classe[]; imposto_seletivo: { aliquota: number; inicio: string } | null;
}
interface Resp { consulta: string; interpretado_como: string; itens: Item[]; fonte: { versao_base: string | null; data_base: string | null } }
interface Sugestao { ncm: string; ncm_formatado: string; descricao: string | null; contexto: string | null }

const EXEMPLOS = ["pão francês", "arroz", "1905.90.90", "refrigerante", "medicamento", "café torrado", "cerveja", "notebook"];

export function Produtos() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [texto, setTexto] = useState(q);
  useEffect(() => setTexto(q), [q]);
  const buscar = (v: string) => setParams(v.trim() ? { q: v.trim() } : {}, { replace: true });

  const ia = useQuery({ queryKey: ["reforma", "ia"], queryFn: () => api<{ disponivel: boolean }>("/api/reforma/ia"), staleTime: 600_000 });

  return (
    <>
      <Cabecalho titulo="Consulta de produtos"
        descricao="IBS, CBS e Imposto Seletivo de um produto pelo NCM ou pelo nome, a partir da tabela oficial da Receita."
        acoes={<SeloTeste />} />
      <NavReforma />
      <div className="mb-5 space-y-3">
        <form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); buscar(texto); }}>
          <CampoBusca texto={texto} setTexto={setTexto} escolher={(v) => { setTexto(v); buscar(v); }} />
          <Button type="submit" variante="primario" className="h-10 px-5">Consultar</Button>
        </form>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-texto-2">
          <span>Exemplos:</span>
          {EXEMPLOS.map((ex) => (
            <button key={ex} type="button" onClick={() => { setTexto(ex); buscar(ex); }}
              className="toque rounded-md border border-borda bg-superficie px-2 py-1 font-medium text-texto hover:border-destaque hover:text-destaque">{ex}</button>
          ))}
        </div>
      </div>
      {q.length >= 2 ? <Resultado q={q} ia={!!ia.data?.disponivel} /> : (
        <EstadoVazio icone={PackageSearch} titulo="Busque um produto">
          Digite o NCM (com ou sem pontos) ou o nome do produto. Mostramos a classificação da reforma, se tem redução ou alíquota
          zero (cesta básica, saúde, insumos agropecuários e outros anexos da LC 214/2025) e se paga Imposto Seletivo.
        </EstadoVazio>
      )}
    </>
  );
}

function CampoBusca({ texto, setTexto, escolher }: { texto: string; setTexto: (v: string) => void; escolher: (v: string) => void }) {
  const [aberto, setAberto] = useState(false);
  const [ativo, setAtivo] = useState(-1);
  const [termo, setTermo] = useState("");
  useEffect(() => { const t = setTimeout(() => setTermo(texto), 180); return () => clearTimeout(t); }, [texto]);
  const sug = useQuery({
    enabled: aberto && termo.trim().length >= 2, queryKey: ["reforma", "sugestoes", termo],
    queryFn: () => api<{ sugestoes: Sugestao[] }>(`/api/reforma/produtos/sugestoes?${new URLSearchParams({ q: termo })}`),
    staleTime: 300_000, placeholderData: (ant) => ant,
  });
  const lista = aberto && texto.trim().length >= 2 ? sug.data?.sugestoes ?? [] : [];
  useEffect(() => setAtivo(-1), [termo]);
  const pegar = (x: Sugestao) => { setAberto(false); escolher(x.ncm_formatado); };
  return (
    <div className="relative flex-1">
      <Search className="pointer-events-none absolute left-3 top-1/2 z-10 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
      <Input value={texto} className="pl-9 pr-9" aria-label="NCM ou nome do produto" autoComplete="off" role="combobox"
        aria-expanded={lista.length > 0} aria-controls="reforma-sugestoes" aria-autocomplete="list"
        aria-activedescendant={ativo >= 0 ? `reforma-sug-${ativo}` : undefined}
        placeholder="NCM (ex.: 1905.90.90) ou nome do produto (ex.: pão francês)"
        onChange={(e) => { setTexto(e.target.value); setAberto(true); }}
        onFocus={() => setAberto(true)} onBlur={() => setTimeout(() => setAberto(false), 120)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" && lista.length) { e.preventDefault(); setAtivo((a) => (a + 1) % lista.length); }
          else if (e.key === "ArrowUp" && lista.length) { e.preventDefault(); setAtivo((a) => (a <= 0 ? lista.length - 1 : a - 1)); }
          else if (e.key === "Enter" && ativo >= 0 && lista[ativo]) { e.preventDefault(); pegar(lista[ativo]); }
          else if (e.key === "Enter" || e.key === "Escape") setAberto(false);
        }} />
      {texto && (
        <button type="button" onClick={() => { setTexto(""); escolher(""); }} aria-label="Limpar"
          className="absolute right-1 top-1/2 flex size-8 -translate-y-1/2 items-center justify-center rounded-lg text-texto-2 hover:bg-superficie-2 hover:text-texto">
          <X className="size-4" />
        </button>
      )}
      {lista.length > 0 && (
        <ul id="reforma-sugestoes" role="listbox" aria-label="Sugestões"
          className="absolute inset-x-0 top-full z-30 mt-1 max-h-80 overflow-y-auto rounded-xl border border-borda bg-superficie p-1 shadow-3">
          {lista.map((x, i) => (
            <li key={x.ncm} id={`reforma-sug-${i}`} role="option" aria-selected={i === ativo}
              onMouseDown={(e) => { e.preventDefault(); pegar(x); }} onMouseEnter={() => setAtivo(i)}
              className={cn("flex cursor-pointer items-baseline gap-3 rounded-lg px-3 py-2 text-sm", i === ativo && "bg-superficie-2")}>
              <span className="w-24 shrink-0 font-num font-bold">{x.ncm_formatado}</span>
              <span className="min-w-0">
                <span className="line-clamp-2">{x.descricao}</span>
                {x.contexto && <span className="line-clamp-1 text-xs text-texto-2">{x.contexto}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Resultado({ q, ia }: { q: string; ia: boolean }) {
  const r = useQuery({ queryKey: ["reforma", "produto", q], queryFn: () => api<Resp>(`/api/reforma/produtos?${new URLSearchParams({ q })}`) });
  const pedirIa = useMutation({
    mutationFn: () => api<{ sugeridos: string[]; itens: Item[]; aviso: string }>("/api/reforma/produtos/ia",
      { method: "POST", body: JSON.stringify({ descricao: q }) }),
  });
  useEffect(() => pedirIa.reset(), [q]); // eslint-disable-line react-hooks/exhaustive-deps

  if (r.isLoading) return <div className="space-y-3"><Esqueleto className="h-40" /><Esqueleto className="h-40" /></div>;
  if (r.isError) return <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />;
  const d = r.data!;
  const botaoIa = ia && d.interpretado_como !== "ncm" && (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-borda bg-superficie px-4 py-3 text-sm">
      <Sparkles className="size-4 text-destaque" aria-hidden />
      <span className="flex-1 text-texto-2">Não achou o produto certo? A IA sugere o NCM a partir da descrição.</span>
      <Button tamanho="pequeno" onClick={() => pedirIa.mutate()} disabled={pedirIa.isPending}>
        {pedirIa.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} Sugerir NCM com IA
      </Button>
    </div>
  );
  return (
    <div className="space-y-4">
      {pedirIa.isError && <EstadoErro mensagem={(pedirIa.error as Error).message} />}
      {pedirIa.data && (
        <div className="space-y-3">
          <Aviso tom="info">{pedirIa.data.itens.length ? pedirIa.data.aviso : "A IA não achou um NCM válido para essa descrição. Tente descrever o produto com mais detalhes."}</Aviso>
          {pedirIa.data.itens.map((i) => <CartaoProduto key={`ia-${i.ncm}`} item={i} ia />)}
        </div>
      )}
      {d.itens.length === 0 ? (
        <>
          <EstadoVazio icone={PackageSearch} titulo="Nenhum produto encontrado">
            Confira o NCM (8 dígitos) ou tente outro nome, mais simples (ex.: “leite” em vez do nome comercial).
          </EstadoVazio>
          {botaoIa}
        </>
      ) : (
        <>
          <p className="text-sm text-texto-2">
            {d.itens.length === 1 ? "1 produto" : `${d.itens.length} produtos`} para “{d.consulta}”.
            {d.fonte.versao_base && ` Tabela oficial ${d.fonte.versao_base}${d.fonte.data_base ? ` de ${d.fonte.data_base.split("-").reverse().join("/")}` : ""}.`}
          </p>
          {d.itens.map((i) => <CartaoProduto key={i.ncm} item={i} />)}
          {botaoIa}
        </>
      )}
    </div>
  );
}

function CartaoProduto({ item, ia }: { item: Item; ia?: boolean }) {
  const [aberto, setAberto] = useState(false);
  const principais = item.classificacoes.filter((c) => !c.alternativa);
  const alternativas = item.classificacoes.filter((c) => c.alternativa);
  const limpa = (t: string | null) => (t ?? "").replace(/^[-\s]+/, "").trim();
  const generico = (t: string) => /^outr[oa]s$/i.test(t);
  const pai = [...item.hierarquia].reverse().map((h) => limpa(h.descricao)).find((t) => t && !generico(t));
  const titulo = generico(limpa(item.descricao)) && pai ? `${pai} (outros)` : item.descricao;
  return (
    <article className="rounded-2xl border border-borda bg-superficie p-4 sm:p-5">
      <header className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-num text-sm font-bold text-destaque">NCM {item.ncm_formatado}</p>
          <h2 className="mt-0.5 line-clamp-3 text-base font-bold leading-6">{titulo}</h2>
          {item.hierarquia.length > 0 && <p className="mt-1 line-clamp-2 text-xs text-texto-2">{item.hierarquia.map((h) => (h.descricao ?? "").replace(/^[-\s]+/, "")).filter((h) => h && h !== "Outros").join(" › ")}</p>}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {ia && <Selo tom="neutro" icone={Sparkles}>Sugestão da IA</Selo>}
          {item.regime_diferenciado
            ? <Selo tom="ok" icone={BadgeCheck}>Pode ter redução ou alíquota zero</Selo>
            : <Selo tom="neutro" icone={BadgeCheck}>Tributação integral</Selo>}
          {item.imposto_seletivo && <Selo tom="alerta" icone={BadgeCheck}>Imposto Seletivo</Selo>}
        </div>
      </header>
      <div className="space-y-3">
        {principais.map((c) => <LinhaClasse key={c.codigo} c={c} />)}
        {alternativas.length > 0 && (
          <>
            <button type="button" onClick={() => setAberto((v) => !v)} aria-expanded={aberto}
              className="text-sm font-medium text-destaque hover:underline">
              {aberto ? "Esconder" : "Ver"} a tributação integral (quando o produto não cumpre a condição)
            </button>
            {aberto && alternativas.map((c) => <LinhaClasse key={c.codigo} c={c} />)}
          </>
        )}
      </div>
      {item.imposto_seletivo && (
        <p className="mt-3 rounded-xl bg-rejeitada-suave px-3 py-2 text-sm">
          Imposto Seletivo de {pct(item.imposto_seletivo.aliquota)} a partir de {item.imposto_seletivo.inicio.split("-").reverse().join("/")},
          além da CBS e do IBS.
        </p>
      )}
    </article>
  );
}

function LinhaClasse({ c }: { c: Classe }) {
  const de2027 = c.aliquotas.find((a) => a.ano === 2027)?.efetivas;
  const reducao = c.reducao.cbs ?? 0;
  return (
    <div className="rounded-xl border border-borda bg-fundo/60 p-3 sm:p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span><span className="font-num font-bold">cClassTrib {c.codigo}</span>
              <span className="text-texto-2"> · CST {c.cst} ({c.cst_descricao})</span></span>
            {!c.alternativa && <SeloCondicao c={c.condicoes} />}
          </div>
          <p className="mt-1 text-sm leading-relaxed">{c.descricao}</p>
          {c.anexo && <p className="mt-1 text-xs font-medium text-destaque">Anexo {c.anexo}{c.item_anexo ? `, item ${c.item_anexo}` : ""} da LC 214/2025</p>}
          {c.condicao && <p className="mt-1 text-xs leading-relaxed text-texto-2">{c.condicao}</p>}
        </div>
        <dl className="grid shrink-0 grid-cols-3 gap-3 text-center sm:w-72">
          <div className="rounded-lg bg-superficie px-2 py-2">
            <dt className="text-[11px] text-texto-2">Redução</dt>
            <dd className="font-num text-sm font-bold">{reducao ? pct(reducao, 0) : "—"}</dd>
          </div>
          <div className="rounded-lg bg-superficie px-2 py-2">
            <dt className="text-[11px] text-texto-2">CBS 2027</dt>
            <dd className="font-num text-sm font-bold">{pct(de2027?.cbs)}</dd>
          </div>
          <div className="rounded-lg bg-superficie px-2 py-2">
            <dt className="text-[11px] text-texto-2">Total 2027</dt>
            <dd className="font-num text-sm font-bold">{pct(de2027?.total)}</dd>
          </div>
        </dl>
      </div>
      {!c.credito_adquirente && <p className="mt-2 text-xs text-texto-2">Esta classificação não dá crédito a quem compra.</p>}
      <Condicoes c={c.condicoes} lei={c.fundamento} className="mt-3" />
    </div>
  );
}
