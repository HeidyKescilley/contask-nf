import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BadgeDollarSign, Bot, CalendarRange, CheckCircle2, Clock, FileSpreadsheet, Flag, Loader2, Plus, RefreshCw, Target,
  Trash2, TrendingUp, TriangleAlert, Upload, Wallet,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { api, apiForm } from "@/lib/api";
import { formatarData, formatarDataHora } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";
import { cn } from "@/lib/utils";

type Unidade = "qtd" | "pct" | "brl";
type Fonte = "tokens" | "planilha" | "planilha_parcial" | "saldo" | "informado";
interface IaUsoMes {
  rotulo: string; valor: number; fonte: Fonte; estimado: number; chamadas: number; entrada: number; cache: number;
  saida: number; usd: number; sem_preco: string[]; cache_estimado: boolean;
}
interface MetaMes {
  indicador: string; rotulo: string; unidade: Unidade; explica: string; meta: number | null; realizado: number | null;
  progresso: number | null; situacao: "sem_meta" | "batida" | "no_ritmo" | "atras" | "andamento" | "abaixo" | "nao_batida";
  falta: number | null; ritmo: string | null;
}
interface Painel {
  mes: string; atual: boolean;
  funil: { visitantes: number; leads: number; testes: number; ativados: number; pagaram: number; novos_pagantes: number;
    visita_lead: number | null; lead_teste: number | null; teste_ativado: number | null; teste_pago: number | null };
  receita: { mrr: number; arr: number; recebido: number; pagantes: number; arpa: number | null; novos_mrr: number; cancelados: number };
  custos: {
    ia: Record<"assistente" | "atendimento" | "reforma", IaUsoMes>;
    ia_real: { moeda: string | null; valor: number | null; leituras: number; recargas: number; contas: number;
      ultimo: { usos: string; moeda: string; saldo: number; disponivel: boolean; lido_em: string }[] } | null;
    ia_real_cobre_mes: boolean; ia_planilha: { de: string; ate: string; dias: number; chaves: { nome: string; uso: string }[] } | null;
    dolar: number; certidoes: number; cnd: number | null; pagamentos: number; taxas: number | null;
    lancados: Record<string, number>; total: number;
  };
  contas: { pagantes: number; teste: number; cortesia: number };
  unidade: {
    custo_teste: number; custo_por_teste: number | null; custo_cortesia: number; custo_servir: number;
    custo_por_pagante: number | null; cac: number | null; cac_custo: number; cac_novos: number; margem: number | null;
    churn: number; churn_estimado: boolean; ltv: number | null; ltv_cac: number | null; payback: number | null; resultado: number;
  };
  conversoes: { escritorio: string; pago_em: string; plano: string | null; valor: number | null }[];
  metas: MetaMes[];
  avisos: string[];
  serie: { mes: string; testes: number; novos_pagantes: number; mrr: number; recebido: number; custos: number; resultado: number }[];
}
interface Config {
  dolar: number; cnd: number | null; taxa_cobranca: number | null; churn_estimado: number; chaves_ia: Record<string, string>;
  tabela_ia: { provedor: string; modelo: string; cache: number; entrada: number; saida: number }[]; tabela_conferida_em: string;
}
interface Custo { id: number; categoria: string; descricao: string; valor: number; inicio: string; fim: string | null; recorrente: boolean }
interface ResumoCustos { mes: string; fixo_mensal: number; fixo_por_categoria: Record<string, number>; gasto_total: number; gasto_por_categoria: Record<string, number> }
/** Atalhos para os custos mais comuns: preenchem o formulário, o valor fica com a equipe. */
const ATALHOS: { rotulo: string; categoria: string; descricao: string; recorrente: boolean }[] = [
  { rotulo: "Servidor (VPS)", categoria: "operacao", descricao: "Servidor (VPS)", recorrente: true },
  { rotulo: "Serviço de e-mail", categoria: "operacao", descricao: "Serviço de e-mail", recorrente: true },
  { rotulo: "FiscalAPI (certidões)", categoria: "operacao", descricao: "FiscalAPI: plano Starter (certidões)", recorrente: true },
  { rotulo: "Domínio", categoria: "operacao", descricao: "Domínio contasknf.com.br", recorrente: false },
  { rotulo: "Ferramenta ou assinatura", categoria: "operacao", descricao: "", recorrente: true },
  { rotulo: "Anúncios", categoria: "aquisicao", descricao: "Anúncios", recorrente: false },
  { rotulo: "Gasto já feito", categoria: "implantacao", descricao: "", recorrente: false },
];
type Edicao = { id: number; modo: "valor" | "fim"; valor: string; mes: string };
interface Indicador { rotulo: string; unidade: Unidade; explica: string }

const BASE = "/api/admin/resultados";
const n = (v: number) => v.toLocaleString("pt-BR");
const pct = (v: number | null | undefined) => v === null || v === undefined ? "—" : `${v.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`;
const brl = (v: number | null | undefined) => v === null || v === undefined ? "—" : moeda(v);
const NOMES_MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const nomeMes = (m: string) => { const [a, mm] = m.split("-"); return `${NOMES_MES[Number(mm) - 1]}/${a.slice(2)}`; };
const mesAtual = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const somarMes = (m: string, k: number) => {
  const [a, mm] = m.split("-").map(Number); const d = new Date(a, mm - 1 + k, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};
const valorMeta = (u: Unidade, v: number | null) => v === null ? "—" : u === "brl" ? brl(v) : u === "pct" ? pct(v) : n(v);

const FONTE: Record<Fonte, { texto: string; tom: "ok" | "neutro" | "destaque" }> = {
  informado: { texto: "Informado pela equipe", tom: "ok" },
  planilha: { texto: "Planilha da DeepSeek", tom: "ok" },
  planilha_parcial: { texto: "Planilha e estimativa", tom: "destaque" },
  saldo: { texto: "Saldo da conta", tom: "ok" },
  tokens: { texto: "Estimado pelos tokens", tom: "neutro" },
};

function Cartao({ titulo, children, className, acao }: { titulo: string; children: React.ReactNode; className?: string; acao?: React.ReactNode }) {
  return (
    <section className={cn("rounded-2xl border border-borda bg-superficie shadow-1 p-5", className)}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium">{titulo}</h2>
        {acao}
      </div>
      {children}
    </section>
  );
}

function Numero({ rotulo, valor, detalhe, icone: I }: { rotulo: string; valor: string; detalhe?: string; icone: typeof Wallet }) {
  return (
    <div className="rounded-2xl border border-borda bg-superficie shadow-1 p-5">
      <p className="flex items-center gap-2 text-sm text-texto-2"><I className="size-4" aria-hidden />{rotulo}</p>
      <p className="mt-2 font-num text-3xl font-bold tabular-nums">{valor}</p>
      {detalhe && <p className="mt-1 text-xs text-texto-2">{detalhe}</p>}
    </div>
  );
}

function Barra({ valor, tom = "primaria" }: { valor: number; tom?: "primaria" | "autorizada" | "rejeitada" }) {
  const cor = { primaria: "bg-primaria", autorizada: "bg-autorizada", rejeitada: "bg-rejeitada" }[tom];
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-superficie-2" role="presentation">
      <div className={cn("h-full rounded-full transition-[width] duration-500", cor)} style={{ width: `${Math.max(0, Math.min(100, valor))}%` }} />
    </div>
  );
}

const SITUACAO_META: Record<MetaMes["situacao"], { texto: string; tom: "ok" | "alerta" | "erro" | "neutro" | "destaque"; icone: typeof Flag }> = {
  batida: { texto: "Meta batida", tom: "ok", icone: CheckCircle2 },
  no_ritmo: { texto: "No ritmo", tom: "ok", icone: TrendingUp },
  andamento: { texto: "Em andamento", tom: "neutro", icone: Clock },
  atras: { texto: "Abaixo do ritmo", tom: "alerta", icone: TriangleAlert },
  abaixo: { texto: "Ficou abaixo", tom: "alerta", icone: TriangleAlert },
  nao_batida: { texto: "Não batida", tom: "erro", icone: Flag },
  sem_meta: { texto: "Sem meta", tom: "neutro", icone: Target },
};

function Metas({ metas, atual, irParaMetas }: { metas: MetaMes[]; atual: boolean; irParaMetas: () => void }) {
  const comMeta = metas.filter((m) => m.meta !== null);
  const batidas = comMeta.filter((m) => m.situacao === "batida").length;
  return (
    <Cartao titulo={atual ? "Metas do mês" : "Metas do mês escolhido"}
      acao={<Button tamanho="pequeno" variante="secundario" onClick={irParaMetas}><Target className="size-4" aria-hidden />Ajustar metas</Button>}>
      {!comMeta.length ? (
        <EstadoVazio icone={Target} titulo="Nenhuma meta neste mês" acao={<Button variante="primario" onClick={irParaMetas}>Definir metas</Button>}>
          Defina as metas da equipe (testes, conversão, clientes e receita) para acompanhar o ritmo do mês aqui.
        </EstadoVazio>
      ) : (
        <>
          <p className="mb-4 text-sm text-texto-2">
            <span className="font-num font-bold text-texto tabular-nums">{batidas}</span> de {comMeta.length} metas batidas
            {batidas === comMeta.length && batidas > 0 ? ". Mês fechado com todas as metas: parabéns, equipe!" : ""}
          </p>
          <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {comMeta.map((m) => {
              const s = SITUACAO_META[m.situacao];
              const tom = m.situacao === "batida" || m.situacao === "no_ritmo" ? "autorizada" : m.situacao === "atras" || m.situacao === "abaixo" || m.situacao === "nao_batida" ? "rejeitada" : "primaria";
              return (
                <li key={m.indicador} className="rounded-xl border border-borda p-4">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-sm font-medium" title={m.explica}>{m.rotulo}</p>
                    <Selo tom={s.tom} icone={s.icone}>{s.texto}</Selo>
                  </div>
                  <p className="mt-2 font-num text-2xl font-bold tabular-nums">
                    {valorMeta(m.unidade, m.realizado ?? 0)}
                    <span className="ml-1 text-sm font-normal text-texto-2">de {valorMeta(m.unidade, m.meta)}</span>
                  </p>
                  <div className="mt-2"><Barra valor={m.progresso ?? 0} tom={tom} /></div>
                  <p className="mt-2 text-xs text-texto-2">
                    {m.situacao === "batida" ? "Meta alcançada." : m.ritmo ? `Faltam ${m.ritmo}.`
                      : m.falta !== null ? `Faltam ${valorMeta(m.unidade, m.falta)}.` : m.explica}
                  </p>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </Cartao>
  );
}

function Funil({ f }: { f: Painel["funil"] }) {
  const etapas = [
    { rotulo: "Visitantes do site", v: f.visitantes, taxa: null as number | null, de: "" },
    { rotulo: "Leads (pedidos de teste)", v: f.leads, taxa: f.visita_lead, de: "das visitas" },
    { rotulo: "Contas em teste criadas", v: f.testes, taxa: f.lead_teste, de: "dos leads" },
    { rotulo: "Testes que usaram de verdade", v: f.ativados, taxa: f.teste_ativado, de: "dos testes" },
    { rotulo: "Testes que viraram pagantes", v: f.pagaram, taxa: f.teste_pago, de: "dos testes" },
  ];
  const max = Math.max(1, ...etapas.map((e) => e.v));
  return (
    <Cartao titulo="Funil do mês">
      <ul className="space-y-3">
        {etapas.map((e) => (
          <li key={e.rotulo}>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
              <span>{e.rotulo}</span>
              <span className="whitespace-nowrap"><span className="font-num font-bold tabular-nums">{n(e.v)}</span>
                {e.taxa !== null && <span className="ml-2 text-xs text-texto-2">{pct(e.taxa)} {e.de}</span>}</span>
            </div>
            <Barra valor={(e.v / max) * 100} />
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-texto-2">
        Usou de verdade = emitiu nota, criou recorrência, terminou uma busca ou tirou certidão. Novos pagantes no mês (de qualquer safra): <span className="font-num tabular-nums text-texto">{n(f.novos_pagantes)}</span>.
      </p>
    </Cartao>
  );
}

function Indicadores({ p }: { p: Painel }) {
  const u = p.unidade;
  const itens = [
    { r: "CAC", v: brl(u.cac), d: u.cac_novos ? `${brl(u.cac_custo)} de aquisição e teste grátis em 3 meses ÷ ${n(u.cac_novos)} novo(s) pagante(s)` : "Sem novos pagantes nos últimos 3 meses" },
    { r: "LTV", v: brl(u.ltv), d: "Receita média × margem ÷ churn" },
    { r: "LTV ÷ CAC", v: u.ltv_cac === null ? "—" : `${u.ltv_cac.toLocaleString("pt-BR")}×`, d: "Saudável a partir de 3×" },
    { r: "Payback", v: u.payback === null ? "—" : `${u.payback.toLocaleString("pt-BR")} meses`, d: "Meses para o cliente pagar o CAC" },
    { r: "Margem bruta", v: pct(u.margem), d: "Receita menos o custo de servir os pagantes" },
    { r: "Churn", v: pct(u.churn), d: u.churn_estimado ? "Estimado (sem histórico de cancelamentos)" : "Cancelamentos ÷ pagantes, 6 meses" },
    { r: "Custo do teste grátis", v: brl(u.custo_teste), d: u.custo_por_teste !== null ? `${brl(u.custo_por_teste)} por conta em teste` : "Sem contas em teste" },
    { r: "Custo por pagante", v: brl(u.custo_por_pagante), d: "IA, certidões, taxas e rateio da operação" },
    { r: "Contas de cortesia", v: brl(u.custo_cortesia), d: `${n(p.contas.cortesia)} conta(s) ativa(s) que nunca pagaram` },
  ];
  return (
    <Cartao titulo="Custo e retorno por cliente">
      <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
        {itens.map((i) => (
          <div key={i.r}>
            <dt className="text-xs text-texto-2">{i.r}</dt>
            <dd className="font-num text-xl font-bold tabular-nums">{i.v}</dd>
            <dd className="text-xs text-texto-2">{i.d}</dd>
          </div>
        ))}
      </dl>
    </Cartao>
  );
}

function Custos({ p }: { p: Painel }) {
  const c = p.custos;
  const ia = (["assistente", "atendimento", "reforma"] as const).map((k) => ({ k, ...c.ia[k] }));
  return (
    <Cartao titulo="Custos do mês">
      <ul className="divide-y divide-borda">
        {ia.map((i) => (
          <li key={i.k} className="flex flex-wrap items-start justify-between gap-2 py-2.5">
            <div className="min-w-0">
              <p className="flex items-center gap-2 text-sm"><Bot className="size-4 text-texto-2" aria-hidden />{i.rotulo}</p>
              <p className="mt-0.5 text-xs text-texto-2">
                {n(i.chamadas)} chamada(s) · {n(i.entrada)} tokens de entrada ({i.entrada ? pct(Math.round((i.cache / i.entrada) * 1000) / 10) : "0%"} do cache{i.cache_estimado ? ", em parte estimado" : ""}) · {n(i.saida)} de saída
                {i.fonte !== "tokens" && i.estimado > 0 ? ` · estimativa pelos tokens: ${brl(i.estimado)}` : ""}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Selo tom={FONTE[i.fonte].tom} icone={i.fonte === "tokens" ? Clock : CheckCircle2}>{FONTE[i.fonte].texto}</Selo>
              <span className="font-num font-medium tabular-nums">{brl(i.valor)}</span>
            </div>
          </li>
        ))}
        <Linha rotulo={`Certidões da FiscalAPI (${n(c.certidoes)})`} valor={c.cnd} vazio="sem preço" />
        <Linha rotulo={`Taxa do Asaas (${n(c.pagamentos)} pagamento(s))`} valor={c.taxas} vazio="sem preço" />
        <Linha rotulo="Aquisição lançada (anúncios, comissões)" valor={c.lancados.aquisicao} />
        <Linha rotulo="Operação lançada (servidor, ferramentas)" valor={c.lancados.operacao} />
        <Linha rotulo="Equipe lançada" valor={c.lancados.equipe} />
        <Linha rotulo="Implantação e gastos únicos" valor={c.lancados.implantacao ?? 0} />
        <li className="flex items-center justify-between gap-2 py-2.5 text-sm font-medium">
          <span>Total do mês</span><span className="font-num tabular-nums">{brl(c.total)}</span>
        </li>
      </ul>
      <p className="mt-2 text-xs text-texto-2">
        IA em reais pelo dólar a {brl(c.dolar)}. {c.ia_planilha ? `Planilha da DeepSeek importada de ${formatarData(c.ia_planilha.de)} a ${formatarData(c.ia_planilha.ate)}.` : "Sem planilha da DeepSeek neste mês."}
        {c.ia_real?.ultimo?.length ? ` Saldo da conta DeepSeek: ${c.ia_real.ultimo.map((s) => `${s.moeda} ${s.saldo.toLocaleString("pt-BR", { minimumFractionDigits: 2 })}`).join(" · ")} (lido em ${formatarDataHora(c.ia_real.ultimo[0].lido_em)}).` : ""}
      </p>
    </Cartao>
  );
}

function Linha({ rotulo, valor, vazio = "—" }: { rotulo: string; valor: number | null | undefined; vazio?: string }) {
  return (
    <li className="flex items-center justify-between gap-2 py-2.5 text-sm">
      <span>{rotulo}</span>
      <span className={cn("font-num tabular-nums", !valor && "text-texto-2")}>{valor === null || valor === undefined ? vazio : brl(valor)}</span>
    </li>
  );
}

function Serie({ serie }: { serie: Painel["serie"] }) {
  return (
    <Cartao titulo="Últimos 6 meses">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[36rem] text-sm">
          <thead>
            <tr className="border-b border-borda text-left text-xs text-texto-2">
              <th className="py-2 pr-3 font-medium">Mês</th>
              <th className="px-3 py-2 text-right font-medium">Testes</th>
              <th className="px-3 py-2 text-right font-medium">Novos pagantes</th>
              <th className="px-3 py-2 text-right font-medium">MRR</th>
              <th className="px-3 py-2 text-right font-medium">Recebido</th>
              <th className="px-3 py-2 text-right font-medium">Custos</th>
              <th className="py-2 pl-3 text-right font-medium">Resultado</th>
            </tr>
          </thead>
          <tbody>
            {serie.map((s) => (
              <tr key={s.mes} className="border-b border-borda last:border-0">
                <td className="py-2 pr-3">{nomeMes(s.mes)}</td>
                <td className="px-3 py-2 text-right font-num tabular-nums">{n(s.testes)}</td>
                <td className="px-3 py-2 text-right font-num tabular-nums">{n(s.novos_pagantes)}</td>
                <td className="px-3 py-2 text-right font-num tabular-nums">{brl(s.mrr)}</td>
                <td className="px-3 py-2 text-right font-num tabular-nums">{brl(s.recebido)}</td>
                <td className="px-3 py-2 text-right font-num tabular-nums">{brl(s.custos)}</td>
                <td className={cn("py-2 pl-3 text-right font-num font-medium tabular-nums", s.resultado < 0 ? "text-cancelada" : "text-autorizada")}>{brl(s.resultado)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Cartao>
  );
}

function VisaoGeral({ p, irParaMetas }: { p: Painel; irParaMetas: () => void }) {
  return (
    <div className="space-y-5">
      {p.avisos.length > 0 && (
        <Aviso tom="info"><ul className="list-disc space-y-1 pl-4">{p.avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Numero icone={TrendingUp} rotulo="Receita recorrente (MRR)" valor={brl(p.receita.mrr)} detalhe={`ARR ${brl(p.receita.arr)} · ${n(p.receita.pagantes)} pagante(s)`} />
        <Numero icone={Wallet} rotulo="Recebido no mês" valor={brl(p.receita.recebido)} detalhe={p.receita.arpa !== null ? `Receita média por cliente: ${brl(p.receita.arpa)}` : "Sem pagantes ainda"} />
        <Numero icone={BadgeDollarSign} rotulo="Custos do mês" valor={brl(p.custos.total)} detalhe="IA, certidões, taxas e custos lançados" />
        <Numero icone={Flag} rotulo="Resultado do mês" valor={brl(p.unidade.resultado)} detalhe="Recebido menos os custos" />
      </div>
      <Metas metas={p.metas} atual={p.atual} irParaMetas={irParaMetas} />
      <div className="grid gap-5 xl:grid-cols-2">
        <Funil f={p.funil} />
        <Custos p={p} />
      </div>
      <Indicadores p={p} />
      <Serie serie={p.serie} />
      <Cartao titulo="Novos clientes pagantes do mês">
        {!p.conversoes.length ? <p className="text-sm text-texto-2">Nenhum pagante novo neste mês ainda.</p> : (
          <ul className="divide-y divide-borda">
            {p.conversoes.map((c) => (
              <li key={c.escritorio + c.pago_em} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span className="font-medium">{c.escritorio}</span>
                <span className="text-texto-2">{c.plano ?? "Plano"} · {brl(c.valor)} · pago em {formatarData(c.pago_em)}</span>
              </li>
            ))}
          </ul>
        )}
      </Cartao>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------------------------

function EditarMetas({ inicio }: { inicio: string }) {
  const qc = useQueryClient();
  const meses = useMemo(() => Array.from({ length: 6 }, (_, i) => somarMes(inicio, i)), [inicio]);
  const q = useQuery({ queryKey: ["admin", "resultados", "metas", inicio],
    queryFn: () => api<{ indicadores: Record<string, Indicador>; itens: { mes: string; indicador: string; valor: number }[] }>(`${BASE}/metas?inicio=${inicio}&meses=6`) });
  const [valores, setValores] = useState<Record<string, string>>({});
  useEffect(() => {
    if (q.data) setValores(Object.fromEntries(q.data.itens.map((x) => [`${x.mes}|${x.indicador}`, String(x.valor)])));
  }, [q.data]);
  const sugerir = useMutation({
    mutationFn: () => api<{ itens: { mes: string; indicador: string; valor: number }[] }>(`${BASE}/metas/sugestao?inicio=${inicio}&meses=6`),
    onSuccess: (r) => {
      setValores((v) => ({ ...Object.fromEntries(r.itens.map((x) => [`${x.mes}|${x.indicador}`, String(x.valor)])), ...Object.fromEntries(Object.entries(v).filter(([, x]) => x !== "")) }));
      toast.success("Sugestão preenchida nos campos vazios. Confira e salve.");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const salvar = useMutation({
    mutationFn: () => api(`${BASE}/metas`, { method: "PUT", body: JSON.stringify({ itens: meses.flatMap((m) => Object.keys(q.data?.indicadores ?? {}).map((ind) => {
      const t = (valores[`${m}|${ind}`] ?? "").replace(",", ".").trim();
      return { mes: m, indicador: ind, valor: t === "" ? null : Number(t) };
    })) }) }),
    onSuccess: () => { toast.success("Metas salvas."); qc.invalidateQueries({ queryKey: ["admin", "resultados"] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  if (q.isLoading) return <Esqueleto className="h-80" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  const ind = Object.entries(q.data!.indicadores);
  return (
    <Cartao titulo="Metas dos próximos 6 meses" acao={
      <div className="flex flex-wrap gap-2">
        <Button tamanho="pequeno" onClick={() => sugerir.mutate()} disabled={sugerir.isPending}>
          {sugerir.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <TrendingUp className="size-4" aria-hidden />}Sugerir metas
        </Button>
        <Button tamanho="pequeno" variante="primario" onClick={() => salvar.mutate()} disabled={salvar.isPending}>
          {salvar.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}Salvar metas
        </Button>
      </div>}>
      <p className="mb-3 text-xs text-texto-2">
        A sugestão parte do mês atual: testes crescendo 20% ao mês, 60% de ativação e 15% de conversão em pagantes (referências de software por assinatura com teste grátis), e a receita somando os novos clientes menos o churn estimado. Campo vazio = sem meta.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[60rem] text-sm">
          <thead>
            <tr className="border-b border-borda text-left text-xs text-texto-2">
              <th className="w-64 min-w-[14rem] py-2 pr-3 font-medium">Indicador</th>
              {meses.map((m) => <th key={m} className="px-2 py-2 text-right font-medium">{nomeMes(m)}</th>)}
            </tr>
          </thead>
          <tbody>
            {ind.map(([k, i]) => (
              <tr key={k} className="border-b border-borda last:border-0">
                <td className="py-2 pr-3">
                  <p className="font-medium">{i.rotulo}</p>
                  <p className="text-xs text-texto-2">{i.explica}{i.unidade === "pct" ? " (%)" : i.unidade === "brl" ? " (R$)" : ""}</p>
                </td>
                {meses.map((m) => (
                  <td key={m} className="px-2 py-2">
                    <Input inputMode="decimal" aria-label={`${i.rotulo} em ${nomeMes(m)}`} className="w-24 text-right font-num tabular-nums"
                      value={valores[`${m}|${k}`] ?? ""} onChange={(e) => setValores((v) => ({ ...v, [`${m}|${k}`]: e.target.value }))} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Cartao>
  );
}

// ---------------------------------------------------------------------------------------------------------------

function CustosEPrecos({ mes }: { mes: string }) {
  const qc = useQueryClient();
  const recarregar = () => qc.invalidateQueries({ queryKey: ["admin", "resultados"] });
  const cfg = useQuery({ queryKey: ["admin", "resultados", "config"], queryFn: () => api<Config>(`${BASE}/config`) });
  const lista = useQuery({ queryKey: ["admin", "resultados", "custos"],
    queryFn: () => api<{ categorias: Record<string, string>; resumo: ResumoCustos; itens: Custo[] }>(`${BASE}/custos`) });
  const [ed, setEd] = useState<Edicao | null>(null);
  const reajustar = useMutation({
    mutationFn: (e: Edicao) => e.modo === "valor"
      ? api(`${BASE}/custos/${e.id}/reajuste`, { method: "POST", body: JSON.stringify({ valor: e.valor.replace(",", "."), a_partir: e.mes }) })
      : api(`${BASE}/custos/${e.id}`, { method: "PUT", body: JSON.stringify({ encerrar: true, fim: e.mes || null }) }),
    onSuccess: (_r, e) => { toast.success(e.modo === "valor" ? "Novo valor salvo; os meses anteriores ficam como estavam." : e.mes ? "Custo encerrado." : "Custo sem fim."); setEd(null); recarregar(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const [f, setF] = useState({ categoria: "operacao", descricao: "", valor: "", inicio: mes, fim: "", recorrente: true });
  const [c, setC] = useState<Config | null>(null);
  useEffect(() => { if (cfg.data) setC(cfg.data); }, [cfg.data]);
  const arquivo = useRef<HTMLInputElement>(null);

  const lancar = useMutation({
    mutationFn: () => api(`${BASE}/custos`, { method: "POST", body: JSON.stringify({ ...f, valor: f.valor.replace(",", "."), fim: f.fim || null }) }),
    onSuccess: () => { toast.success("Custo lançado."); setF((x) => ({ ...x, descricao: "", valor: "" })); recarregar(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const apagar = useMutation({
    mutationFn: (id: number) => api(`${BASE}/custos/${id}`, { method: "DELETE" }),
    onSuccess: () => { toast.success("Custo apagado."); recarregar(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const salvarCfg = useMutation({
    mutationFn: (novo?: Config) => api(`${BASE}/config`, { method: "PUT", body: JSON.stringify(novo ?? c) }),
    onSuccess: () => { toast.success("Preços salvos."); recarregar(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const importar = useMutation({
    mutationFn: (a: File) => apiForm<{ inicio: string; fim: string; dias: number; chaves: string[]; custo_usd: number }>(`${BASE}/planilha-ia`, { arquivo: a }),
    onSuccess: (r) => { toast.success(`Planilha importada: ${formatarData(r.inicio)} a ${formatarData(r.fim)}, US$ ${r.custo_usd.toFixed(4)} em ${r.chaves.length} chave(s).`); recarregar(); },
    onError: (e: Error) => toast.error(e.message),
    onSettled: () => { if (arquivo.current) arquivo.current.value = ""; },
  });
  const saldo = useMutation({
    mutationFn: () => api(`${BASE}/saldo-ia`, { method: "POST" }),
    onSuccess: () => { toast.success("Saldo lido."); recarregar(); },
    onError: (e: Error) => toast.error(e.message),
  });

  const ehIa = f.categoria.startsWith("ia_");
  const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(",", ".")));
  return (
    <div className="space-y-5">
      <Cartao titulo="Gasto real da IA (DeepSeek)">
        <p className="text-sm text-texto-2">
          No painel da DeepSeek, em Usage, exporte o período e envie o arquivo .zip (ou o amount-....csv). Os dias da planilha passam a valer o custo exato de cada chave; os outros ficam estimados pelos tokens. A chave do atendimento também paga a emissão pelo WhatsApp, que conta no assistente.
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input ref={arquivo} type="file" accept=".zip,.csv" className="sr-only" id="planilha-ia"
            onChange={(e) => { const a = e.target.files?.[0]; if (a) importar.mutate(a); }} />
          <Button variante="primario" onClick={() => arquivo.current?.click()} disabled={importar.isPending}>
            {importar.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Upload className="size-4" aria-hidden />}Importar planilha
          </Button>
          <Button onClick={() => saldo.mutate()} disabled={saldo.isPending}>
            {saldo.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <RefreshCw className="size-4" aria-hidden />}Ler saldo agora
          </Button>
        </div>
        {c && Object.keys(c.chaves_ia).length > 0 && (
          <div className="mt-4">
            <h3 className="text-xs font-medium text-texto-2">Chaves da planilha</h3>
            <ul className="mt-2 grid gap-2 xl:grid-cols-2">
              {Object.entries(c.chaves_ia).map(([nome, uso]) => (
                <li key={nome} className="flex items-center justify-between gap-2 rounded-xl border border-borda p-3 text-sm">
                  <span className="flex min-w-0 items-center gap-2"><FileSpreadsheet className="size-4 text-texto-2" aria-hidden />{nome}</span>
                  <Select aria-label={`Uso da chave ${nome}`} className="w-56 shrink-0" value={uso}
                    onChange={(e) => { const novo = { ...c, chaves_ia: { ...c.chaves_ia, [nome]: e.target.value } }; setC(novo); salvarCfg.mutate(novo); }}>
                    <option value="assistente">Assistente de emissão</option>
                    <option value="atendimento">Atendimento</option>
                    <option value="reforma">Reforma</option>
                  </Select>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Cartao>

      <Cartao titulo="Preços usados nas estimativas">
        {cfg.isLoading || !c ? <Esqueleto className="h-40" /> : cfg.isError ? <EstadoErro mensagem={(cfg.error as Error).message} tentarDeNovo={() => cfg.refetch()} /> : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Campo rotulo="Dólar (R$ por US$)">{(a) => <Input {...a} inputMode="decimal" value={c.dolar} onChange={(e) => setC({ ...c, dolar: Number(e.target.value.replace(",", ".")) })} />}</Campo>
              <Campo rotulo="Certidão da FiscalAPI (R$)" ajuda="Vazio = não conta">{(a) => <Input {...a} inputMode="decimal" value={c.cnd ?? ""} onChange={(e) => setC({ ...c, cnd: num(e.target.value) })} />}</Campo>
              <Campo rotulo="Taxa do Asaas por pagamento (R$)">{(a) => <Input {...a} inputMode="decimal" value={c.taxa_cobranca ?? ""} onChange={(e) => setC({ ...c, taxa_cobranca: num(e.target.value) })} />}</Campo>
              <Campo rotulo="Churn estimado (% ao mês)" ajuda="Vale até haver cancelamentos">{(a) => <Input {...a} inputMode="decimal" value={c.churn_estimado} onChange={(e) => setC({ ...c, churn_estimado: Number(e.target.value.replace(",", ".")) })} />}</Campo>
            </div>
            <div className="mt-3 flex justify-end">
              <Button variante="primario" onClick={() => salvarCfg.mutate(undefined)} disabled={salvarCfg.isPending}>
                {salvarCfg.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}Salvar preços
              </Button>
            </div>
            <p className="mt-4 text-xs text-texto-2">
              Tabela oficial da DeepSeek (US$ por milhão de tokens no horário de pico; fora do pico, metade), conferida em {c.tabela_conferida_em}:{" "}
              {c.tabela_ia.filter((t, i, l) => l.findIndex((x) => x.cache === t.cache && x.entrada === t.entrada) === i)
                .map((t) => `${t.modelo}: cache ${t.cache}, entrada ${t.entrada}, saída ${t.saida}`).join(" · ")}.
              O pico vai de 22h à 1h e de 3h às 7h no horário de Brasília, de segunda a sexta.
            </p>
          </>
        )}
      </Cartao>

      <Cartao titulo="Custos fixos e gastos até aqui">
        {lista.isLoading ? <Esqueleto className="h-20" /> : lista.isError ? <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} /> : (
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-xl border border-borda p-4">
              <p className="text-xs text-texto-2">Custo fixo por mês hoje ({nomeMes(lista.data!.resumo.mes)})</p>
              <p className="mt-1 font-num text-2xl font-semibold tabular-nums">{brl(lista.data!.resumo.fixo_mensal)}</p>
              <p className="mt-1 text-xs text-texto-2">Só os custos que repetem todo mês e estão valendo agora. A IA entra à parte, pelo uso.</p>
            </div>
            <div className="rounded-xl border border-borda p-4">
              <p className="text-xs text-texto-2">Gasto lançado desde o início</p>
              <p className="mt-1 font-num text-2xl font-semibold tabular-nums">{brl(lista.data!.resumo.gasto_total)}</p>
              <p className="mt-1 text-xs text-texto-2">
                {Object.entries(lista.data!.resumo.gasto_por_categoria).map(([k, v]) => `${(lista.data!.categorias[k] ?? k).split(" (")[0]}: ${brl(v)}`).join(" · ") || "Nada lançado ainda."}
              </p>
            </div>
          </div>
        )}
      </Cartao>

      <Cartao titulo="Lançar custo">
        <p className="text-sm text-texto-2">Lance o que já foi gasto (no mês em que aconteceu) e o que repete todo mês. Atalhos:</p>
        <div className="mt-2 mb-4 flex flex-wrap gap-2">
          {ATALHOS.map((x) => (
            <Button key={x.rotulo} tamanho="pequeno" onClick={() => setF({ ...f, categoria: x.categoria, descricao: x.descricao, recorrente: x.recorrente, fim: "" })}>{x.rotulo}</Button>
          ))}
        </div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
          <Campo rotulo="Categoria" className="xl:col-span-2">{(a) => (
            <Select {...a} value={f.categoria} onChange={(e) => setF({ ...f, categoria: e.target.value })}>
              {Object.entries(lista.data?.categorias ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>)}</Campo>
          <Campo rotulo="Descrição" className="xl:col-span-2">{(a) => <Input {...a} value={f.descricao} maxLength={200} placeholder={ehIa ? "Ex.: painel da DeepSeek" : "Ex.: servidor"} onChange={(e) => setF({ ...f, descricao: e.target.value })} />}</Campo>
          <Campo rotulo="Valor (R$)">{(a) => <Input {...a} inputMode="decimal" value={f.valor} onChange={(e) => setF({ ...f, valor: e.target.value })} />}</Campo>
          <Campo rotulo={f.recorrente && !ehIa ? "A partir de" : "Mês"}>{(a) => <Input {...a} type="month" value={f.inicio} onChange={(e) => setF({ ...f, inicio: e.target.value })} />}</Campo>
        </div>
        <div className="mt-3 flex flex-wrap items-end justify-between gap-3">
          {!ehIa ? (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.recorrente} onChange={(e) => setF({ ...f, recorrente: e.target.checked })} className="size-4 accent-[var(--color-primaria)]" />Repete todo mês</label>
              {f.recorrente && <Campo rotulo="Até (vazio = sem fim)">{(a) => <Input {...a} type="month" value={f.fim} onChange={(e) => setF({ ...f, fim: e.target.value })} />}</Campo>}
            </div>
          ) : <p className="text-xs text-texto-2">O gasto real da IA vale só para o mês escolhido e substitui a estimativa daquele uso.</p>}
          <Button variante="primario" onClick={() => lancar.mutate()} disabled={lancar.isPending || !f.descricao.trim() || !f.valor}>
            {lancar.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Plus className="size-4" aria-hidden />}Lançar custo
          </Button>
        </div>
      </Cartao>

      <Cartao titulo="Custos lançados">
        {lista.isLoading ? <Esqueleto className="h-32" /> : lista.isError ? <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />
          : !lista.data!.itens.length ? <EstadoVazio icone={BadgeDollarSign} titulo="Nenhum custo lançado">Lance o servidor, o e-mail, a FiscalAPI, os anúncios e o que já foi gasto para o resultado ficar completo.</EstadoVazio> : (
            <div className="space-y-5">
              {([["Repetem todo mês e estão valendo", (x: Custo) => x.recorrente && (!x.fim || x.fim >= lista.data!.resumo.mes)],
                 ["Gastos únicos e custos encerrados", (x: Custo) => !(x.recorrente && (!x.fim || x.fim >= lista.data!.resumo.mes))]] as const).map(([titulo, filtro]) => {
                const itens = lista.data!.itens.filter(filtro);
                if (!itens.length) return null;
                return (
                  <section key={titulo}>
                    <h3 className="text-xs font-medium text-texto-2">{titulo}</h3>
                    <ul className="mt-1 divide-y divide-borda">
                      {itens.map((x) => (
                        <li key={x.id} className="py-2 text-sm">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="min-w-0">
                              <p className="font-medium">{x.descricao}</p>
                              <p className="text-xs text-texto-2">{lista.data!.categorias[x.categoria] ?? x.categoria} · {x.recorrente ? `todo mês de ${nomeMes(x.inicio)}${x.fim ? ` a ${nomeMes(x.fim)}` : " em diante"}` : nomeMes(x.inicio)}</p>
                            </div>
                            <div className="flex flex-wrap items-center gap-1">
                              <span className="mr-1 font-num tabular-nums">{brl(x.valor)}{x.recorrente ? "/mês" : ""}</span>
                              {x.recorrente && <>
                                <Button variante="fantasma" tamanho="pequeno" onClick={() => setEd({ id: x.id, modo: "valor", valor: "", mes: mesAtual() })}>Mudar valor</Button>
                                <Button variante="fantasma" tamanho="pequeno" onClick={() => setEd({ id: x.id, modo: "fim", valor: "", mes: x.fim ?? mesAtual() })}>{x.fim ? "Mudar fim" : "Encerrar"}</Button>
                              </>}
                              <Button variante="fantasma" tamanho="pequeno" aria-label={`Apagar ${x.descricao}`} onClick={() => { if (window.confirm(`Apagar "${x.descricao}" de todos os meses? Para parar de contar daqui para a frente, use Encerrar.`)) apagar.mutate(x.id); }} disabled={apagar.isPending}><Trash2 className="size-4" aria-hidden /></Button>
                            </div>
                          </div>
                          {ed?.id === x.id && (
                            <div className="mt-2 flex flex-wrap items-end gap-3 rounded-xl bg-superficie-2 p-3">
                              {ed.modo === "valor" && <Campo rotulo="Novo valor (R$)">{(a) => <Input {...a} inputMode="decimal" className="w-32" value={ed.valor} onChange={(e) => setEd({ ...ed, valor: e.target.value })} />}</Campo>}
                              <Campo rotulo={ed.modo === "valor" ? "A partir de" : "Último mês (vazio = sem fim)"}>{(a) => <Input {...a} type="month" value={ed.mes} onChange={(e) => setEd({ ...ed, mes: e.target.value })} />}</Campo>
                              <Button variante="primario" tamanho="pequeno" onClick={() => reajustar.mutate(ed)} disabled={reajustar.isPending || (ed.modo === "valor" && (!ed.valor || !ed.mes))}>
                                {reajustar.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}Salvar
                              </Button>
                              <Button variante="fantasma" tamanho="pequeno" onClick={() => setEd(null)}>Cancelar</Button>
                              <p className="w-full text-xs text-texto-2">{ed.modo === "valor" ? "Os meses anteriores ficam com o valor antigo. Use para troca de plano (ex.: FiscalAPI Starter para Pro) ou reajuste." : "Depois desse mês o custo para de contar; os meses anteriores continuam."}</p>
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          )}
      </Cartao>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------------------------

type Aba = "geral" | "metas" | "custos";

/** Administração > Resultados: funil, receita, custos (IA separada por uso), CAC, LTV e metas da equipe. */
export function Resultados() {
  const sessao = useSessaoAdmin();
  const [mes, setMes] = useState(mesAtual());
  const [aba, setAba] = useState<Aba>("geral");
  const q = useQuery({ queryKey: ["admin", "resultados", "painel", mes], queryFn: () => api<Painel>(`${BASE}?mes=${mes}`),
    enabled: !!sessao.data?.usuario && aba === "geral" });
  const meses = useMemo(() => Array.from({ length: 12 }, (_, i) => somarMes(mesAtual(), -i)), []);
  return (
    <>
      <Cabecalho titulo="Resultados" descricao="Custo e retorno do Contask: funil, receita, custos com a IA separada por uso, CAC, LTV e as metas da equipe."
        acoes={aba !== "custos" ? (
          <label className="flex items-center gap-2 text-sm"><CalendarRange className="size-4 text-texto-2" aria-hidden /><span className="sr-only">Mês</span>
            <Select value={mes} onChange={(e) => setMes(e.target.value)} className="w-36">
              {meses.map((m) => <option key={m} value={m}>{nomeMes(m)}</option>)}
            </Select>
          </label>) : undefined} />
      <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="O que ver">
        {([["geral", "Visão geral"], ["metas", "Metas"], ["custos", "Custos e preços"]] as [Aba, string][]).map(([k, t]) => (
          <Button key={k} role="tab" aria-selected={aba === k} variante={aba === k ? "primario" : "secundario"} tamanho="pequeno" onClick={() => setAba(k)}>{t}</Button>
        ))}
      </div>
      {aba === "metas" ? <EditarMetas inicio={mes} /> : aba === "custos" ? <CustosEPrecos mes={mes} /> :
        q.isLoading || sessao.isLoading ? (
          <div className="space-y-4"><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Esqueleto key={i} className="h-32" />)}</div><Esqueleto className="h-64" /><Esqueleto className="h-80" /></div>
        ) : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
          : q.data ? <VisaoGeral p={q.data} irParaMetas={() => setAba("metas")} /> : null}
    </>
  );
}
