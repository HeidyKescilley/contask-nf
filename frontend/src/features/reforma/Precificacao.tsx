import {
  ArrowDownRight, ArrowUpRight, Calculator, History, Link2, Loader2, Save, Search, Settings2, Tag, Upload,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { AbasBotoes, Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { formatarData, formatarDataHora } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import {
  useCalcularPreco, useCalculoSalvo, useClassesPreco, useCompras, useConfigPreco, useEnviarVendas, useHistoricoPreco,
  useSalvarConfigPreco, useSalvarVinculo, useVendas, type Cenario, type ConfigPreco, type PedidoPreco, type ProdutoCompra,
  type ProdutoVenda, type ResultadoPreco,
} from "@/lib/precificacao";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { NavReforma, SeloTeste, pct } from "./comum";

const TITULO = "Precificação para a reforma";
const DESCRICAO = "Quanto cobrar em 2027, com a CBS e o IBS por fora, para manter o mesmo lucro em reais de hoje.";
const AVISO = "Estimativa com as regras conhecidas da reforma (LC 214/2025) e as alíquotas de 2027. Não substitui a análise de um contador.";
const REGIMES = { presumido: "Lucro Presumido", real: "Lucro Real", simples: "Simples Nacional" };
const ATIVIDADES = { comercio: "Comércio", industria: "Indústria", servico: "Serviços" };

const n = (v: string) => Number((v || "0").replace(/\./g, "").replace(",", "."));
const txt = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v).replace(".", ","));
const valido = (v: string) => v.trim() !== "" && !Number.isNaN(n(v));

interface Form {
  produto: string; preco: string; aliquota: string; tipo: "mercadoria" | "servico"; mono: boolean; cclass: string;
  temCompra: boolean; cPreco: string; cFrete: string; cIpi: string; cSt: string; cIcms: string; cSimples: boolean; cCredSimples: string;
  novo: boolean; margem: string; sobre: "preco" | "custo"; despesas: string; origem: Record<string, unknown> | null;
}
const VAZIO: Form = {
  produto: "", preco: "", aliquota: "", tipo: "mercadoria", mono: false, cclass: "", temCompra: false, cPreco: "", cFrete: "",
  cIpi: "", cSt: "", cIcms: "", cSimples: false, cCredSimples: "", novo: false, margem: "", sobre: "preco", despesas: "", origem: null,
};

export function Precificacao() {
  const { empresa, carregando } = useEmpresaSelecionada();
  const config = useConfigPreco(empresa?.id);
  const [aba, setAba] = useState<"calcular" | "historico">("calcular");
  const [ajustes, setAjustes] = useState(false);
  if (carregando) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><NavReforma /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><NavReforma /><EstadoSemEmpresa icone={Tag} /></>;
  const c = config.data;
  return (
    <>
      <Cabecalho titulo={TITULO} descricao={DESCRICAO}
        acoes={<><SeloTeste />{c && <Button onClick={() => setAjustes(true)}><Settings2 aria-hidden />Ajustes da empresa</Button>}</>} />
      <NavReforma />
      {config.isLoading && <Esqueleto className="h-64 w-full" />}
      {config.isError && <EstadoErro mensagem={(config.error as Error).message} tentarDeNovo={() => config.refetch()} />}
      {c && (
        <>
          <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
            <span><span className="text-texto-2">Regime: </span><strong>{c.regime ? REGIMES[c.regime] : "não informado"}</strong></span>
            <span><span className="text-texto-2">Atividade: </span><strong>{c.atividade ? ATIVIDADES[c.atividade] : "não informada"}</strong></span>
            <span className="text-texto-2">CBS {pct(c.parametros.cbs, 1)} + IBS {pct(c.parametros.ibs, 2)} a partir de {formatarData(c.parametros.inicio)}</span>
          </div>
          {c.regime === "simples" && <div className="mb-5"><Aviso tom="info">Para empresas do Simples Nacional o cálculo é diferente: a ferramenta não calcula. Fale com o seu contador.</Aviso></div>}
          {!c.regime && (
            <div className="mb-5"><Aviso tom="alerta">Informe o regime da empresa (Lucro Presumido ou Real) para calcular.{" "}
              <button type="button" className="font-medium underline" onClick={() => setAjustes(true)}>Abrir os ajustes</button></Aviso></div>
          )}
          <AbasBotoes rotulo="Precificação" className="mb-5" valor={aba} aoTrocar={setAba}
            itens={[{ id: "calcular", rotulo: "Calcular" }, { id: "historico", rotulo: "Cálculos salvos" }]} />
          {aba === "calcular" ? <Calcular empresaId={empresa.id} c={c} /> : <Historico empresaId={empresa.id} />}
          <AjustesPreco aberto={ajustes} fechar={() => setAjustes(false)} empresaId={empresa.id} c={c} />
        </>
      )}
    </>
  );
}

function Calcular({ empresaId, c }: { empresaId: number; c: ConfigPreco }) {
  const [f, setF] = useState<Form>({ ...VAZIO, aliquota: txt(c.aliquota_padrao), tipo: c.atividade === "servico" ? "servico" : "mercadoria" });
  const [venda, setVenda] = useState<ProdutoVenda | null>(null);
  const calc = useCalcularPreco(empresaId);
  const classes = useClassesPreco();
  const set = (p: Partial<Form>) => { setF((x) => ({ ...x, ...p })); calc.reset(); };

  const escolherVenda = (v: ProdutoVenda) => {
    setVenda(v);
    set({ produto: v.descricao, preco: txt(v.preco), aliquota: txt(Math.round(v.aliquota * 100) / 100), mono: v.sem_pis_cofins,
      cclass: v.cclasstrib ?? "", novo: false, temCompra: false, origem: { venda: v.chave, item: v.id } });
  };
  const escolherCompra = (p: ProdutoCompra, fator: number) => set({
    temCompra: true, cPreco: txt(+(p.preco / fator).toFixed(6)), cFrete: txt(+(p.frete / fator).toFixed(6)),
    cIpi: txt(+(p.ipi / fator).toFixed(6)), cSt: txt(+(p.st / fator).toFixed(6)), cIcms: txt(+(p.icms / fator).toFixed(6)),
    cSimples: p.simples, origem: { ...(f.origem ?? {}), compra: p.nota_id, compra_item: p.n_item, fator },
  });

  const pedido = (salvar: boolean): PedidoPreco => ({
    produto: f.produto.trim() || "Produto sem nome", salvar,
    venda: { preco: f.novo ? null : String(n(f.preco)), aliquota: f.aliquota.trim() ? String(n(f.aliquota)) : null, tipo: f.tipo,
      sem_pis_cofins: f.mono, cclasstrib: f.cclass || null },
    compra: f.temCompra ? { preco: String(n(f.cPreco)), frete: String(n(f.cFrete)), ipi: String(n(f.cIpi)), st: String(n(f.cSt)),
      icms: String(n(f.cIcms)), tipo: f.tipo, simples: f.cSimples, credito_simples: String(n(f.cCredSimples)), cclasstrib: null } : null,
    margem: f.novo ? { percentual: String(n(f.margem)), sobre: f.sobre, despesas: String(n(f.despesas)) } : null,
    origem: f.origem,
  });
  const pode = c.regime === "presumido" || c.regime === "real";
  const falta = !pode ? "regime" : f.novo ? (!f.temCompra || !valido(f.cPreco) || !valido(f.margem)) : !valido(f.preco);

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <div className="space-y-6">
        <Passo n={1} titulo="Produto e preço de hoje">
          <Segmentado rotulo="Tipo de cálculo" className="mb-4" valor={f.novo ? "novo" : "atual"} aoTrocar={(v) => set({ novo: v === "novo" })}
            itens={[{ id: "atual", rotulo: "Produto que já vendo" }, { id: "novo", rotulo: "Produto novo (pela margem)" }]} />
          {!f.novo && <EscolherVenda empresaId={empresaId} escolher={escolherVenda} escolhido={venda} />}
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Campo rotulo="Produto" className="sm:col-span-2">{(p) => <Input {...p} value={f.produto} onChange={(e) => set({ produto: e.target.value })} />}</Campo>
            {!f.novo && <Campo rotulo="Preço de venda hoje (R$)" obrigatorio>{(p) => <Input {...p} inputMode="decimal" value={f.preco} onChange={(e) => set({ preco: e.target.value })} />}</Campo>}
            <Campo rotulo={f.tipo === "servico" ? "ISS da venda (%)" : "ICMS da venda (%)"} ajuda={c.aliquota_padrao !== null ? `Padrão da empresa: ${pct(c.aliquota_padrao)}` : undefined}>
              {(p) => <Input {...p} inputMode="decimal" value={f.aliquota} onChange={(e) => set({ aliquota: e.target.value })} />}
            </Campo>
            <Campo rotulo="Tipo">{(p) => <Select {...p} value={f.tipo} onChange={(e) => set({ tipo: e.target.value as Form["tipo"] })}><option value="mercadoria">Mercadoria</option><option value="servico">Serviço</option></Select>}</Campo>
            <Campo rotulo="Classificação (cClassTrib)" ajuda="Vazio: a padrão da empresa ou a tributação cheia.">
              {(p) => <Select {...p} value={f.cclass} onChange={(e) => set({ cclass: e.target.value })}>
                <option value="">Padrão</option>{classes.data?.classes.map((k) => <option key={k.codigo} value={k.codigo}>{k.codigo} · {k.descricao}</option>)}</Select>}
            </Campo>
            <label className="flex items-start gap-2 text-sm sm:col-span-2">
              <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.mono} onChange={(e) => set({ mono: e.target.checked })} />
              <span>Venda sem PIS e COFINS (monofásico, alíquota zero ou isenção)</span>
            </label>
          </div>
          {f.novo && (
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              <Campo rotulo="Margem (%)" obrigatorio>{(p) => <Input {...p} inputMode="decimal" value={f.margem} onChange={(e) => set({ margem: e.target.value })} />}</Campo>
              <Campo rotulo="Margem sobre">{(p) => <Select {...p} value={f.sobre} onChange={(e) => set({ sobre: e.target.value as Form["sobre"] })}><option value="preco">O preço de venda</option><option value="custo">O custo</option></Select>}</Campo>
              <Campo rotulo="Despesas (%)">{(p) => <Input {...p} inputMode="decimal" value={f.despesas} onChange={(e) => set({ despesas: e.target.value })} />}</Campo>
            </div>
          )}
        </Passo>

        <Passo n={2} titulo="Quanto você paga ao fornecedor">
          {venda && !f.novo && <CompraLigada empresaId={empresaId} venda={venda} escolher={escolherCompra} />}
          {(!venda || f.novo) && <BuscarCompra empresaId={empresaId} escolher={(p) => escolherCompra(p, 1)} />}
          <label className="mt-4 flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4 accent-destaque" checked={f.temCompra} onChange={(e) => set({ temCompra: e.target.checked })} />
            Informar o custo {c.regime === "real" && !f.novo && <span className="text-rejeitada">(obrigatório no Lucro Real)</span>}
          </label>
          {f.temCompra && (
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              <Campo rotulo="Preço da compra (R$)" obrigatorio>{(p) => <Input {...p} inputMode="decimal" value={f.cPreco} onChange={(e) => set({ cPreco: e.target.value })} />}</Campo>
              <Campo rotulo="ICMS da compra (R$)">{(p) => <Input {...p} inputMode="decimal" value={f.cIcms} onChange={(e) => set({ cIcms: e.target.value })} />}</Campo>
              <Campo rotulo="IPI (R$)">{(p) => <Input {...p} inputMode="decimal" value={f.cIpi} onChange={(e) => set({ cIpi: e.target.value })} />}</Campo>
              <Campo rotulo="ICMS-ST (R$)">{(p) => <Input {...p} inputMode="decimal" value={f.cSt} onChange={(e) => set({ cSt: e.target.value })} />}</Campo>
              <Campo rotulo="Frete e outras (R$)">{(p) => <Input {...p} inputMode="decimal" value={f.cFrete} onChange={(e) => set({ cFrete: e.target.value })} />}</Campo>
              <label className="flex items-start gap-2 self-end pb-3 text-sm">
                <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.cSimples} onChange={(e) => set({ cSimples: e.target.checked })} />
                Fornecedor do Simples
              </label>
            </div>
          )}
        </Passo>
      </div>

      <div className="space-y-4 xl:sticky xl:top-4 xl:self-start">
        <Passo n={3} titulo="Preço em 2027">
          <div className="flex flex-wrap gap-2">
            <Button variante="primario" disabled={!!falta || calc.isPending} onClick={() => calc.mutate(pedido(false))}>
              {calc.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Calculator aria-hidden />}Calcular
            </Button>
            {calc.data && !calc.data.id && <Button disabled={calc.isPending} onClick={() => calc.mutate(pedido(true))}><Save aria-hidden />Salvar o cálculo</Button>}
          </div>
          {calc.isError && <div className="mt-4"><Aviso tom="erro">{(calc.error as Error).message}</Aviso></div>}
          {!calc.data && !calc.isError && <p className="mt-4 text-sm text-texto-2">Preencha o produto e o preço de hoje e calcule. Com o custo, o resultado mostra também o fornecedor baixando o preço.</p>}
          {calc.data && <Resultado r={calc.data} />}
        </Passo>
        <p className="text-xs leading-relaxed text-texto-2">{AVISO} Início da cobrança: {c.parametros.fonte_inicio}</p>
      </div>
    </div>
  );
}

function Passo({ n: num, titulo, children }: { n: number; titulo: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-borda bg-superficie p-4 sm:p-5">
      <h2 className="mb-4 flex items-center gap-2 text-base font-bold">
        <span className="font-num flex size-7 items-center justify-center rounded-full bg-destaque-suave text-sm text-destaque">{num}</span>{titulo}
      </h2>
      {children}
    </section>
  );
}

function EscolherVenda({ empresaId, escolher, escolhido }: { empresaId: number; escolher: (v: ProdutoVenda) => void; escolhido: ProdutoVenda | null }) {
  const [q, setQ] = useState("");
  const [busca, setBusca] = useState("");
  useEffect(() => { const t = setTimeout(() => setBusca(q.trim()), 300); return () => clearTimeout(t); }, [q]);
  const vendas = useVendas(empresaId, busca);
  const enviar = useEnviarVendas(empresaId);
  const arquivo = useRef<HTMLInputElement>(null);
  const lista = vendas.data?.produtos ?? [];
  return (
    <div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
          <Input aria-label="Buscar produto vendido" className="pl-9" placeholder="Buscar nos produtos vendidos" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <input ref={arquivo} type="file" multiple accept=".xml,.zip,.rar" className="hidden"
          onChange={(e) => { const a = Array.from(e.target.files ?? []); if (a.length) enviar.mutate(a); e.target.value = ""; }} />
        <Button onClick={() => arquivo.current?.click()} disabled={enviar.isPending}>
          {enviar.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}Enviar XMLs de venda
        </Button>
      </div>
      <p className="mt-2 text-xs text-texto-2">NF-e de venda emitidas pela empresa (XML ou ZIP). Só os números de cada item ficam guardados, nunca o arquivo.</p>
      {vendas.isLoading && <Esqueleto className="mt-3 h-24 w-full" />}
      {vendas.isError && <div className="mt-3"><EstadoErro mensagem={(vendas.error as Error).message} tentarDeNovo={() => vendas.refetch()} /></div>}
      {vendas.data && lista.length === 0 && (
        <div className="mt-3 rounded-xl border border-dashed border-borda p-4 text-sm text-texto-2">
          {vendas.data.total_itens ? "Nenhum produto com esse nome." : "Ainda não há vendas. Envie os XMLs de venda ou digite o produto e o preço abaixo."}
        </div>
      )}
      {lista.length > 0 && (
        <ul className="mt-3 max-h-72 divide-y divide-borda overflow-y-auto rounded-xl border border-borda">
          {lista.map((v) => (
            <li key={v.id}>
              <button type="button" onClick={() => escolher(v)}
                className={cn("flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm hover:bg-superficie-2", escolhido?.id === v.id && "bg-destaque-suave")}>
                <span className="min-w-0 flex-1">
                  <span className="block font-medium [overflow-wrap:anywhere]">{v.descricao}</span>
                  <span className="block text-xs text-texto-2">{v.codigo && `${v.codigo} · `}NCM {v.ncm ?? "—"} · última venda em {formatarData(v.data)}{v.notas > 1 && ` · ${v.notas} vendas`}</span>
                </span>
                <span className="font-num shrink-0">{moeda(v.preco)}{v.unidade && <span className="text-xs text-texto-2"> /{v.unidade}</span>}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function LinhaCompra({ p, acao }: { p: ProdutoCompra; acao: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-borda p-3 text-sm sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <p className="font-medium [overflow-wrap:anywhere]">{p.descricao}</p>
        <p className="text-xs text-texto-2">{p.fornecedor} · NF {p.numero ?? "—"} de {formatarData(p.data)}{p.simples && " · Simples"}</p>
      </div>
      <span className="font-num shrink-0">{moeda(p.preco)}{p.unidade && <span className="text-xs text-texto-2"> /{p.unidade}</span>}</span>
      {acao}
    </div>
  );
}

function CompraLigada({ empresaId, venda, escolher }: { empresaId: number; venda: ProdutoVenda; escolher: (p: ProdutoCompra, fator: number) => void }) {
  const q = useCompras(empresaId, venda.id, "", true);
  const vinculo = useSalvarVinculo(empresaId);
  const [fator, setFator] = useState("1");
  const [usada, setUsada] = useState<string | null>(null);
  const lig = q.data?.ligada;
  useEffect(() => {
    setUsada(null);
    if (lig) { setFator(txt(lig.fator ?? 1)); if (lig.fator) { escolher(lig.compra, lig.fator); setUsada(lig.compra.chave_produto); } }
  }, [lig?.compra.chave_produto, venda.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const usar = (p: ProdutoCompra) => {
    const fa = n(fator) > 0 ? n(fator) : 1;
    escolher(p, fa); setUsada(p.chave_produto);
    vinculo.mutate({ venda: venda.id, produto_compra: p.chave_produto, fator: fa });
  };
  if (q.isLoading) return <Esqueleto className="h-20 w-full" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  return (
    <div className="space-y-3">
      {lig ? (
        <>
          <p className="flex items-center gap-2 text-sm"><Link2 className="size-4 text-destaque" aria-hidden />
            {lig.por === "ean" ? "Ligada pelo código de barras." : "Ligada pela escolha salva."}</p>
          <LinhaCompra p={lig.compra} acao={usada === lig.compra.chave_produto ? <Selo tom="ok" icone={Link2}>Em uso</Selo>
            : <Button tamanho="pequeno" onClick={() => usar(lig.compra)}>Usar</Button>} />
          {lig.fator === null && <Aviso tom="alerta">A unidade da compra ({lig.compra.unidade}) é diferente da venda ({venda.unidade}). Diga quantas unidades de venda vêm em uma de compra.</Aviso>}
        </>
      ) : q.data?.parecidas.length ? (
        <>
          <p className="text-sm text-texto-2">Não achamos a compra deste produto pelo código de barras. Estas são parecidas:</p>
          {q.data.parecidas.map((p) => <LinhaCompra key={p.chave_produto} p={p} acao={usada === p.chave_produto ? <Selo tom="ok" icone={Link2}>Em uso</Selo> : <Button tamanho="pequeno" onClick={() => usar(p)}>É esta</Button>} />)}
        </>
      ) : <p className="text-sm text-texto-2">Nenhuma compra parecida nas NF-e de entrada. Digite o custo abaixo.</p>}
      {(lig || q.data?.parecidas.length) ? (
        <Campo rotulo="Unidades de venda em uma unidade de compra" ajuda="Ex.: compra a caixa com 12 e vende a unidade: 12.">
          {(p) => <Input {...p} inputMode="decimal" className="max-w-40" value={fator} onChange={(e) => setFator(e.target.value)} />}
        </Campo>
      ) : null}
    </div>
  );
}

function BuscarCompra({ empresaId, escolher }: { empresaId: number; escolher: (p: ProdutoCompra) => void }) {
  const [q, setQ] = useState("");
  const [busca, setBusca] = useState("");
  useEffect(() => { const t = setTimeout(() => setBusca(q.trim()), 300); return () => clearTimeout(t); }, [q]);
  const r = useCompras(empresaId, null, busca, busca.length >= 2);
  return (
    <div>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
        <Input aria-label="Buscar nas compras" className="pl-9" placeholder="Buscar nas NF-e de entrada (produto ou fornecedor)" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {r.isFetching && <Esqueleto className="mt-3 h-16 w-full" />}
      {r.isError && <div className="mt-3"><EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} /></div>}
      {r.data && !r.isFetching && (r.data.compras.length === 0
        ? <p className="mt-3 text-sm text-texto-2">Nenhuma compra com esse nome nos últimos 12 meses.</p>
        : <div className="mt-3 max-h-72 space-y-2 overflow-y-auto">{r.data.compras.slice(0, 30).map((p) => <LinhaCompra key={p.chave_produto} p={p} acao={<Button tamanho="pequeno" onClick={() => escolher(p)}>Usar</Button>} />)}</div>)}
    </div>
  );
}

function Resultado({ r }: { r: ResultadoPreco }) {
  return (
    <div className="mt-4 space-y-4">
      {r.avisos.map((a) => <Aviso key={a} tom="info">{a}</Aviso>)}
      <div className="flex items-baseline justify-between gap-3 text-sm"><span className="text-texto-2">Preço de hoje</span><span className="font-num font-bold">{moeda(r.preco_hoje)}</span></div>
      <Bloco titulo="Se o fornecedor mantiver o preço" c={r.mantem} principal />
      {r.baixa && <Bloco titulo="Se o fornecedor baixar o preço" c={r.baixa} />}
      <p className="text-xs text-texto-2">Classificação {r.classe.codigo}{r.classe.descricao && ` · ${r.classe.descricao.replace(/\.+$/, "")}`}
        {(r.reducao_cbs > 0 || r.reducao_ibs > 0) && ` · redução de ${pct(r.reducao_cbs * 100, 0)} na CBS e ${pct(r.reducao_ibs * 100, 0)} no IBS`}.
        {" "}Custo de hoje {moeda(r.custo_hoje)}.</p>
      {r.nota_base && <p className="text-xs text-texto-2">{r.nota_base}</p>}
    </div>
  );
}

function Bloco({ titulo, c, principal }: { titulo: string; c: Cenario; principal?: boolean }) {
  return (
    <div className={cn("rounded-xl border p-3", principal ? "border-destaque/30 bg-destaque-suave" : "border-borda")}>
      <p className="text-xs font-bold">{titulo}</p>
      <p className="font-num mt-1 text-2xl font-bold">{moeda(c.nota)}</p>
      <p className="text-xs text-texto-2">total da nota, com CBS e IBS por fora</p>
      <dl className="mt-3 space-y-1 text-sm">
        <Linha rotulo="Preço do produto" valor={moeda(c.ps)} />
        <Linha rotulo="CBS" valor={moeda(c.cbs)} />
        <Linha rotulo="IBS" valor={moeda(c.ibs)} />
        {c.economia !== 0 && <Linha rotulo="Economia no custo" valor={moeda(c.economia)} />}
      </dl>
      <Variacao c={c} />
    </div>
  );
}

/** Por que o preço sem os tributos mudou: a saída do PIS e da Cofins e o efeito da compra, cada um com o seu número.
 *  As partes são arredondadas antes, para a soma bater com o total que aparece. */
export function textoVariacao(c: Cenario): string | null {
  const um = (x: number) => Math.round(x * 1000) / 10; // em pontos percentuais, uma casa
  const total = um(c.variacao_credito);
  if (total === 0) return null;
  const inicio = `O preço do produto, sem a CBS e o IBS, fica ${pct(Math.abs(total), 1)} ${total < 0 ? "menor" : "maior"} que hoje`;
  if (c.variacao_pis_cofins === undefined) return `${inicio}.`;
  const pis = um(c.variacao_pis_cofins);
  const compra = Math.round((total - pis) * 10) / 10;
  const partes: [string, string][] = []; // [com o número, sem o número (quando é a única causa)]
  if (pis < 0) partes.push([`${pct(-pis, 1)} porque o PIS e a Cofins saem do preço`, "porque o PIS e a Cofins saem do preço"]);
  if (compra < 0) partes.push([`${pct(-compra, 1)} pelo crédito da compra`, "pelo crédito da compra"]);
  if (compra > 0) partes.push([`o custo da compra sobe e devolve ${pct(compra, 1)}`, "porque o custo da compra sobe"]);
  if (partes.length === 1) return `${inicio}, ${partes[0][1]}.`;
  return partes.length ? `${inicio}: ${partes.map((x) => x[0]).join(" e ")}.` : `${inicio}.`;
}

function Variacao({ c }: { c: Cenario }) {
  const texto = textoVariacao(c);
  if (!texto) return null;
  const cai = c.variacao_credito < 0;
  return (
    <p className={cn("mt-2 flex items-start gap-1 text-xs", cai ? "text-autorizada" : "text-texto-2")}>
      {cai ? <ArrowDownRight className="mt-px size-3.5 shrink-0" aria-hidden /> : <ArrowUpRight className="mt-px size-3.5 shrink-0" aria-hidden />}
      {texto}
    </p>
  );
}

function Linha({ rotulo, valor }: { rotulo: string; valor: string }) {
  return <div className="flex justify-between gap-3"><dt className="text-texto-2">{rotulo}</dt><dd className="font-num">{valor}</dd></div>;
}

function Historico({ empresaId }: { empresaId: number }) {
  const h = useHistoricoPreco(empresaId);
  const [aberto, setAberto] = useState<number | null>(null);
  if (h.isLoading) return <Esqueleto className="h-64 w-full" />;
  if (h.isError) return <EstadoErro mensagem={(h.error as Error).message} tentarDeNovo={() => h.refetch()} />;
  const lista = h.data?.calculos ?? [];
  if (!lista.length) return <EstadoVazio icone={History} titulo="Nenhum cálculo salvo">Calcule um preço e use "Salvar o cálculo" para guardar aqui.</EstadoVazio>;
  return (
    <>
      <ul className="divide-y divide-borda rounded-2xl border border-borda bg-superficie">
        {lista.map((x) => (
          <li key={x.id}>
            <button type="button" onClick={() => setAberto(x.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-superficie-2 sm:flex-row sm:items-center sm:gap-4">
              <span className="min-w-0 flex-1">
                <span className="block font-medium [overflow-wrap:anywhere]">{x.produto}</span>
                <span className="block text-xs text-texto-2">{formatarDataHora(x.criado_em)}{x.usuario && ` · ${x.usuario}`}</span>
              </span>
              <span className="font-num text-sm">{moeda(x.preco_hoje)} → <strong>{moeda(x.preco_2027)}</strong></span>
            </button>
          </li>
        ))}
      </ul>
      <CalculoSalvo id={aberto} fechar={() => setAberto(null)} />
    </>
  );
}

function CalculoSalvo({ id, fechar }: { id: number | null; fechar: () => void }) {
  const q = useCalculoSalvo(id);
  return (
    <Dialog open={id !== null} onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo={q.data?.produto ?? "Cálculo salvo"} descricao="Como foi calculado, com os ajustes da empresa daquele dia.">
        {q.isLoading && <Esqueleto className="h-48 w-full" />}
        {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
        {q.data && <Resultado r={q.data.resultado} />}
      </DialogContent>
    </Dialog>
  );
}

function AjustesPreco({ aberto, fechar, empresaId, c }: { aberto: boolean; fechar: () => void; empresaId: number; c: ConfigPreco }) {
  const salvar = useSalvarConfigPreco(empresaId);
  const classes = useClassesPreco();
  const [f, setF] = useState({ regime: "", atividade: "", aproveita: true, aliquota: "", cclass: "", reducao: "" });
  useEffect(() => {
    if (aberto) setF({ regime: c.regime ?? "", atividade: c.atividade ?? "", aproveita: c.aproveita_icms, aliquota: txt(c.aliquota_padrao),
      cclass: c.cclasstrib_padrao ?? "", reducao: txt(c.reducao_fornecedor) });
  }, [aberto, c]);
  return (
    <Dialog open={aberto} onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo="Ajustes da empresa" descricao="Valem para todos os cálculos de preço desta empresa.">
        <form className="space-y-4" onSubmit={(e) => {
          e.preventDefault();
          salvar.mutate({ regime: (f.regime || null) as ConfigPreco["regime"], atividade: (f.atividade || null) as ConfigPreco["atividade"],
            aproveita_icms: f.aproveita, aliquota_padrao: f.aliquota.trim() ? n(f.aliquota) : null, cclasstrib_padrao: f.cclass || null,
            reducao_fornecedor: f.reducao.trim() ? n(f.reducao) : undefined }, { onSuccess: fechar });
        }}>
          <Campo rotulo="Regime" ajuda={c.regime_do_cadastro && c.regime ? "Veio do cadastro da empresa." : undefined}>
            {(p) => <Select {...p} value={f.regime} onChange={(e) => setF({ ...f, regime: e.target.value })}>
              <option value="">Escolha</option>{Object.entries(REGIMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
          </Campo>
          <Campo rotulo="Atividade" ajuda="Muda a presunção do IRPJ e da CSLL no Lucro Presumido.">
            {(p) => <Select {...p} value={f.atividade} onChange={(e) => setF({ ...f, atividade: e.target.value })}>
              <option value="">Escolha</option>{Object.entries(ATIVIDADES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
          </Campo>
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo rotulo="ICMS ou ISS padrão (%)">{(p) => <Input {...p} inputMode="decimal" value={f.aliquota} onChange={(e) => setF({ ...f, aliquota: e.target.value })} />}</Campo>
            <Campo rotulo="Fornecedor baixa o preço em (%)" ajuda="O PIS e a COFINS que saem da compra.">{(p) => <Input {...p} inputMode="decimal" value={f.reducao} onChange={(e) => setF({ ...f, reducao: e.target.value })} />}</Campo>
          </div>
          <Campo rotulo="Classificação padrão (cClassTrib)">
            {(p) => <Select {...p} value={f.cclass} onChange={(e) => setF({ ...f, cclass: e.target.value })}>
              <option value="">Tributação cheia (000001)</option>{classes.data?.classes.map((k) => <option key={k.codigo} value={k.codigo}>{k.codigo} · {k.descricao}</option>)}</Select>}
          </Campo>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.aproveita} onChange={(e) => setF({ ...f, aproveita: e.target.checked })} />
            <span>A empresa aproveita o crédito do ICMS das compras</span>
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" onClick={fechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={salvar.isPending}>{salvar.isPending && <Loader2 className="animate-spin" aria-hidden />}Salvar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

