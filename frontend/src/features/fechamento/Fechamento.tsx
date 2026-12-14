import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowRight, BadgeCheck, CalendarCheck2, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight, CircleAlert, CircleCheck,
  Download, FileSpreadsheet, FileText, Info, Loader2, Mail, RefreshCcw, RotateCcw, Search, type LucideIcon,
} from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Input } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api } from "@/lib/api";
import { deslocarMes, formatarDataHora, formatarDoc, mesAtual, nomeMes } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";

type Situacao = "pendente" | "conferir" | "pronta" | "concluida" | "mudou";
interface Pendencia { codigo: string; nivel: "impede" | "atencao" | "info"; texto: string; rota: string | null }
interface Retencoes { iss: number; irrf: number; crf: number; inss: number }
interface Servicos { quantidade: number; valor: number; iss: number; canceladas: number; retencoes: Retencoes }
interface Entradas { quantidade: number; valor: number; canceladas: number }
interface Item {
  empresa_id: number; nome: string; razao_social: string; cnpj: string; situacao: Situacao; pendencias: Pendencia[];
  prestadas: Servicos; tomadas: Servicos; entradas: Entradas;
  fechamento: { concluido_em: string; por: string | null; observacao: string | null; mudancas: string[] } | null;
}
type Frequencia = "diario" | "semanal" | null;
interface Painel {
  mes: string; inicio: string; fim: string; em_andamento: boolean; empresas: Item[];
  totais: { prestadas: Servicos; tomadas: Servicos; entradas: Entradas };
  contagem: Record<Situacao | "total", number>;
  resumo_email: { frequencia: Frequencia; email: string; disponivel: boolean };
}

const SITUACAO: Record<Situacao, ["ok" | "alerta" | "erro" | "destaque", LucideIcon, string]> = {
  pendente: ["erro", CircleAlert, "Com pendência"],
  conferir: ["alerta", AlertTriangle, "Conferir"],
  pronta: ["destaque", CircleCheck, "Pronta"],
  concluida: ["ok", BadgeCheck, "Concluída"],
  mudou: ["alerta", RefreshCcw, "Mudou depois"],
};
const ORDEM: Record<Situacao, number> = { mudou: 0, pendente: 1, conferir: 2, pronta: 3, concluida: 4 };
const ICONE_NIVEL: Record<Pendencia["nivel"], [LucideIcon, string]> = {
  impede: [CircleAlert, "text-cancelada"], atencao: [AlertTriangle, "text-rejeitada"], info: [Info, "text-texto-2"],
};
const somaRetencoes = (r: Retencoes) => r.iss + r.irrf + r.crf + r.inss;
const notas = (n: number) => `${n.toLocaleString("pt-BR")} nota${n === 1 ? "" : "s"}`;
const empresasTexto = (n: number) => `${n.toLocaleString("pt-BR")} empresa${n === 1 ? "" : "s"}`;
const normalizar = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const GRADE = "lg:grid lg:grid-cols-[1.25rem_minmax(0,1fr)_8.5rem_8.5rem_8rem_8.5rem_2rem] lg:items-center lg:gap-4";

export function Fechamento() {
  const [params, setParams] = useSearchParams();
  const pedido = params.get("mes");
  const mesPedido = pedido && pedido > mesAtual() ? mesAtual() : pedido;
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["fechamento", mesPedido],
    queryFn: () => api<Painel>(`/api/fechamento${mesPedido ? `?mes=${mesPedido}` : ""}`),
    placeholderData: keepPreviousData,
  });
  const d = q.data;
  const mes = mesPedido ?? d?.mes ?? deslocarMes(mesAtual(), -1);
  const [filtro, setFiltro] = useState<Situacao | "">("");
  const [busca, setBusca] = useState("");
  const [marcadas, setMarcadas] = useState<Set<number>>(new Set());
  const [abertas, setAbertas] = useState<Set<number>>(new Set());
  const [emailAberto, setEmailAberto] = useState(false);

  const irPara = (m: string) => {
    setMarcadas(new Set());
    setParams((p) => { const n = new URLSearchParams(p); n.set("mes", m); return n; }, { replace: true });
  };

  const visiveis = useMemo(() => {
    const t = normalizar(busca.trim()), doc = busca.replace(/[^0-9A-Za-z]/g, "").toUpperCase();
    return (d?.empresas ?? [])
      .filter((i) => (!filtro || i.situacao === filtro)
        && (!t || normalizar(`${i.nome} ${i.razao_social}`).includes(t) || (doc.length > 2 && i.cnpj.includes(doc))))
      .sort((a, b) => ORDEM[a.situacao] - ORDEM[b.situacao] || a.nome.localeCompare(b.nome, "pt-BR"));
  }, [d, filtro, busca]);

  const recarregar = () => { setMarcadas(new Set()); void qc.invalidateQueries({ queryKey: ["fechamento"] }); };
  const concluir = useMutation({
    mutationFn: (c: { empresas: number[]; observacao?: string }) =>
      api<{ concluidas: number }>("/api/fechamento/concluir", { method: "POST", body: JSON.stringify({ mes, ...c }) }),
    onSuccess: (r) => { toast.success(`${empresasTexto(r.concluidas)} com o mês concluído.`); recarregar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const reabrir = useMutation({
    mutationFn: (empresas: number[]) => api("/api/fechamento/reabrir", { method: "POST", body: JSON.stringify({ mes, empresas }) }),
    onSuccess: () => { toast.success("Mês reaberto."); recarregar(); },
    onError: (e) => toast.error((e as Error).message),
  });

  const escolhidas = visiveis.filter((i) => marcadas.has(i.empresa_id));
  const concluirVarias = async () => {
    const pend = escolhidas.filter((i) => i.situacao === "pendente").length;
    const sim = await confirmar({
      titulo: `Concluir ${nomeMes(mes).toLowerCase()} em ${empresasTexto(escolhidas.length)}?`,
      mensagem: `${pend ? `${empresasTexto(pend)} ainda ${pend === 1 ? "tem" : "têm"} pendência: as notas do mês podem estar incompletas. ` : ""}Concluir só marca o mês como conferido. Se chegar nota nova ou cancelamento depois, o sistema avisa aqui.`,
      acao: "Concluir",
    });
    if (sim) concluir.mutate({ empresas: escolhidas.map((i) => i.empresa_id) });
  };
  const alternar = (id: number, lista: Set<number>, definir: (s: Set<number>) => void) => {
    const n = new Set(lista);
    n.has(id) ? n.delete(id) : n.add(id);
    definir(n);
  };
  const todas = visiveis.length > 0 && escolhidas.length === visiveis.length;

  return (
    <>
      <Cabecalho titulo="Fechamento do mês" descricao="O que está pronto e o que falta em cada empresa, com os totais e as retenções."
        acoes={
          <>
            <Button onClick={() => setEmailAberto(true)} disabled={!d}><Mail /> Resumo por e-mail</Button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild><Button disabled={!d || d.empresas.length === 0}><Download /> Relatório <ChevronDown /></Button></DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem asChild><a href={`/api/fechamento/relatorio?mes=${mes}&formato=xlsx`} download><FileSpreadsheet /> Planilha (XLSX)</a></DropdownMenuItem>
                <DropdownMenuItem asChild><a href={`/api/fechamento/relatorio?mes=${mes}&formato=pdf`} download><FileText /> PDF</a></DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </>
        } />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex flex-1 items-center rounded-xl border border-borda bg-superficie p-0.5 shadow-1 sm:flex-none">
          <Button tamanho="icone" variante="fantasma" className="size-8 rounded-[9px]" onClick={() => irPara(deslocarMes(mes, -1))} aria-label="Mês anterior"><ChevronLeft /></Button>
          <div className="min-w-40 flex-1 text-center text-sm font-medium" aria-live="polite">{nomeMes(mes)}</div>
          <Button tamanho="icone" variante="fantasma" className="size-8 rounded-[9px]" disabled={mes >= mesAtual()} onClick={() => irPara(deslocarMes(mes, 1))} aria-label="Próximo mês"><ChevronRight /></Button>
        </div>
        {q.isFetching && d && <Loader2 className="size-4 animate-spin text-texto-2" aria-label="Atualizando" />}
      </div>

      {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => void q.refetch()} />}
      {q.isLoading && <div className="space-y-3"><Esqueleto className="h-28 w-full rounded-2xl" /><Esqueleto className="h-96 w-full rounded-2xl" /></div>}
      {d && d.empresas.length === 0 && (
        <EstadoVazio icone={CalendarCheck2} titulo="Nenhuma empresa ativa" acao={<Button asChild variante="primario"><Link to="/empresas">Ver empresas</Link></Button>}>
          Cadastre ou reative uma empresa para acompanhar o fechamento.
        </EstadoVazio>
      )}

      {d && d.empresas.length > 0 && !q.isError && (
        <div className={cn("space-y-4 transition-opacity", q.isPlaceholderData && "pointer-events-none opacity-60")}>
          {d.em_andamento && <Aviso tom="info">Este mês ainda não terminou. Os números mudam até o último dia, e a conclusão fica liberada a partir do dia 1º.</Aviso>}
          <Resumo d={d} />

          <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
            <Segmentado rotulo="Situação" valor={filtro} aoTrocar={setFiltro} itens={[
              { id: "", rotulo: "Todas", contagem: d.contagem.total },
              ...(["pendente", "conferir", "pronta", "mudou", "concluida"] as const)
                .filter((s) => d.contagem[s] > 0 || s === filtro)
                .map((s) => ({ id: s, rotulo: { pendente: "Com pendência", conferir: "Conferir", pronta: "Prontas", mudou: "Mudaram", concluida: "Concluídas" }[s], contagem: d.contagem[s] })),
            ]} />
            <div className="relative w-full lg:w-72">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
              <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Nome ou CNPJ" className="pl-9" aria-label="Buscar empresa" />
            </div>
          </div>

          {visiveis.length === 0 ? (
            <EstadoVazio icone={Search} titulo="Nenhuma empresa com esse filtro">Troque a situação ou o termo da busca.</EstadoVazio>
          ) : (
            <section aria-label="Empresas" className="rounded-2xl border border-borda bg-superficie shadow-1">
              <div className={cn("sticky top-14 z-10 flex min-h-12 flex-wrap items-center gap-x-3 gap-y-2 rounded-t-2xl border-b border-borda bg-superficie px-4 py-2 text-xs font-medium text-texto-2", escolhidas.length === 0 && GRADE)}>
                <input type="checkbox" className="size-4 accent-destaque" aria-label="Marcar todas as empresas da lista" checked={todas}
                  ref={(el) => { if (el) el.indeterminate = !todas && escolhidas.length > 0; }}
                  onChange={() => setMarcadas(todas ? new Set() : new Set(visiveis.map((i) => i.empresa_id)))} />
                {escolhidas.length > 0 ? (
                  <>
                    <span className="text-[13px] text-texto">{empresasTexto(escolhidas.length)} marcada{escolhidas.length === 1 ? "" : "s"}</span>
                    <Button tamanho="pequeno" variante="primario" className="ml-auto" disabled={d.em_andamento || concluir.isPending} onClick={() => void concluirVarias()}>
                      {concluir.isPending ? <Loader2 className="animate-spin" /> : <CheckCircle2 />} Concluir o mês
                    </Button>
                  </>
                ) : (
                  <>
                    <span>Empresa</span>
                    <span className="hidden text-right lg:block">Prestados</span><span className="hidden text-right lg:block">Tomados</span>
                    <span className="hidden text-right lg:block">Retido nos tomados</span><span className="hidden lg:block">Situação</span><span className="hidden lg:block" />
                  </>
                )}
              </div>
              <ul className="divide-y divide-borda">
                {visiveis.map((i) => (
                  <Linha key={i.empresa_id} i={i} d={d} marcada={marcadas.has(i.empresa_id)} aberta={abertas.has(i.empresa_id)}
                    ocupado={concluir.isPending || reabrir.isPending}
                    aoMarcar={() => alternar(i.empresa_id, marcadas, setMarcadas)} aoAbrir={() => alternar(i.empresa_id, abertas, setAbertas)}
                    concluir={(observacao) => concluir.mutate({ empresas: [i.empresa_id], observacao })} reabrir={() => reabrir.mutate([i.empresa_id])} />
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
      {d && <ResumoEmail aberto={emailAberto} fechar={() => setEmailAberto(false)} atual={d.resumo_email} />}
    </>
  );
}

function Resumo({ d }: { d: Painel }) {
  const { contagem: c, totais: t } = d;
  const r = t.tomadas.retencoes;
  const pct = c.total ? Math.round((c.concluida / c.total) * 100) : 0;
  return (
    <section aria-label="Totais do mês" className="grid gap-px overflow-hidden rounded-2xl border border-borda bg-borda shadow-1 grid-cols-2 xl:grid-cols-4">
      <Numero titulo="Concluídas" valor={`${c.concluida} de ${c.total}`}>
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-superficie-2" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Empresas concluídas">
          <div className="h-full rounded-full bg-autorizada transition-[width] duration-300" style={{ width: `${pct}%` }} />
        </div>
      </Numero>
      <Numero titulo="Serviços prestados" valor={moeda(t.prestadas.valor)}>{notas(t.prestadas.quantidade)} · ISS {moeda(t.prestadas.iss)}</Numero>
      <Numero titulo="Serviços tomados" valor={moeda(t.tomadas.valor)}>{notas(t.tomadas.quantidade)}{t.entradas.quantidade > 0 && <> · mais {t.entradas.quantidade.toLocaleString("pt-BR")} NF-e de entrada</>}</Numero>
      <Numero titulo="Retido nos tomados" valor={moeda(somaRetencoes(r))}>
        <span className="flex flex-wrap gap-x-2.5">
          {([["ISS", r.iss], ["IRRF", r.irrf], ["CRF", r.crf], ["INSS", r.inss]] as const).map(([k, v]) => <span key={k} className="whitespace-nowrap">{k} {moeda(v)}</span>)}
        </span>
      </Numero>
    </section>
  );
}

function Numero({ titulo, valor, children }: { titulo: string; valor: string; children: ReactNode }) {
  return (
    <div className="min-w-0 bg-superficie p-3.5 sm:p-4">
      <p className="text-[13px] text-texto-2">{titulo}</p>
      <p className="mt-1 font-num text-[17px] font-semibold tracking-tight sm:text-xl">{valor}</p>
      <div className="mt-1 text-xs leading-relaxed text-texto-2">{children}</div>
    </div>
  );
}

function Linha({ i, d, marcada, aberta, ocupado, aoMarcar, aoAbrir, concluir, reabrir }: {
  i: Item; d: Painel; marcada: boolean; aberta: boolean; ocupado: boolean;
  aoMarcar: () => void; aoAbrir: () => void; concluir: (observacao: string) => void; reabrir: () => void;
}) {
  const [tom, icone, texto] = SITUACAO[i.situacao];
  const retido = somaRetencoes(i.tomadas.retencoes);
  const falta = i.pendencias.filter((p) => p.nivel !== "info");
  const resumo = i.fechamento?.mudancas.length ? `Depois de concluída: ${i.fechamento.mudancas.join(", ")}.`
    : i.situacao === "concluida" ? null
    : falta.length ? `${falta[0].texto}${falta.length > 1 ? ` E mais ${falta.length - 1}.` : ""}` : null;
  return (
    <li>
      <div className={cn("relative flex gap-3 px-4 py-3 transition-colors hover:bg-superficie-2/40", GRADE, marcada && "bg-destaque-suave/40")}>
        <input type="checkbox" className="relative z-[1] mt-1 size-4 shrink-0 accent-destaque lg:mt-0" checked={marcada} onChange={aoMarcar} aria-label={`Marcar ${i.nome}`} />
        <div className="min-w-0 flex-1">
          <button type="button" onClick={aoAbrir} aria-expanded={aberta} aria-controls={`fech-${i.empresa_id}`}
            className="block w-full text-left after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:rounded-lg focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-destaque">
            <span className="block truncate text-sm font-medium" title={i.razao_social}>{i.nome}</span>
            <span className="block font-num text-xs text-texto-2">{formatarDoc(i.cnpj)}</span>
          </button>
          {resumo && <p className="mt-1 text-xs leading-relaxed text-texto-2 lg:line-clamp-2">{resumo}</p>}
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-texto-2 lg:hidden">
            <Selo tom={tom} icone={icone}>{texto}</Selo>
            <span>Prestados <span className="font-num font-medium text-texto">{moeda(i.prestadas.valor)}</span></span>
            <span>Tomados <span className="font-num font-medium text-texto">{moeda(i.tomadas.valor)}</span></span>
          </div>
        </div>
        <Valor v={i.prestadas.valor} apoio={notas(i.prestadas.quantidade)} />
        <Valor v={i.tomadas.valor} apoio={notas(i.tomadas.quantidade)} />
        <Valor v={retido} />
        <div className="hidden lg:block"><Selo tom={tom} icone={icone}>{texto}</Selo></div>
        <ChevronDown className={cn("mt-1 size-4 shrink-0 text-texto-2 transition-transform lg:mt-0", aberta && "rotate-180")} aria-hidden />
      </div>
      {aberta && <Detalhe id={`fech-${i.empresa_id}`} i={i} d={d} ocupado={ocupado} concluir={concluir} reabrir={reabrir} />}
    </li>
  );
}

function Valor({ v, apoio }: { v: number; apoio?: string }) {
  return (
    <div className="hidden text-right lg:block">
      <p className={cn("font-num text-sm", v ? "font-medium" : "text-texto-2")}>{v ? moeda(v) : "—"}</p>
      {apoio && v > 0 && <p className="text-xs text-texto-2">{apoio}</p>}
    </div>
  );
}

function Detalhe({ id, i, d, ocupado, concluir, reabrir }: {
  id: string; i: Item; d: Painel; ocupado: boolean; concluir: (observacao: string) => void; reabrir: () => void;
}) {
  const [obs, setObs] = useState(i.fechamento?.observacao ?? "");
  const link = (papel: "prestados" | "tomados") => `/${papel}?${new URLSearchParams({ empresa: String(i.empresa_id), campo_data: "competencia", inicio: d.inicio, fim: d.fim })}`;
  return (
    <div id={id} className="grid gap-5 border-t border-borda bg-superficie-2/40 px-4 py-4 lg:grid-cols-2 lg:pl-[3.25rem]">
      <div>
        <h3 className="text-[13px] font-semibold">O que falta</h3>
        {i.pendencias.length === 0 && !i.fechamento?.mudancas.length
          ? <p className="mt-2 flex items-center gap-2 text-sm text-texto-2"><CircleCheck className="size-4 text-autorizada" aria-hidden /> Nada pendente.</p>
          : (
            <ul className="mt-2 space-y-2">
              {i.fechamento?.mudancas.map((m) => (
                <li key={m} className="flex items-start gap-2 text-sm"><RefreshCcw className="mt-0.5 size-4 shrink-0 text-rejeitada" aria-hidden />Depois de concluída: {m}.</li>
              ))}
              {i.pendencias.map((p) => {
                const [Icone, cor] = ICONE_NIVEL[p.nivel];
                return (
                  <li key={p.codigo} className="flex items-start gap-2 text-sm">
                    <Icone className={cn("mt-0.5 size-4 shrink-0", cor)} aria-hidden />
                    <span>{p.texto}{p.rota && <> <Link to={p.rota} className="whitespace-nowrap font-medium text-destaque hover:underline">Abrir<span className="sr-only"> para resolver</span></Link></>}</span>
                  </li>
                );
              })}
            </ul>
          )}
        <div className="mt-4 space-y-2">
          {i.fechamento && (
            <p className="text-xs text-texto-2">Concluída em {formatarDataHora(i.fechamento.concluido_em)}{i.fechamento.por && <> por {i.fechamento.por}</>}.</p>
          )}
          <label className="block text-[13px] font-medium" htmlFor={`${id}-obs`}>Observação</label>
          <Input id={`${id}-obs`} value={obs} onChange={(e) => setObs(e.target.value)} maxLength={500} placeholder="Opcional. Ex.: guias enviadas ao cliente" />
          <div className="flex flex-wrap gap-2 pt-1">
            <Button tamanho="pequeno" variante={i.situacao === "concluida" ? "secundario" : "primario"} disabled={ocupado || d.em_andamento} onClick={() => concluir(obs)}>
              <CheckCircle2 /> {i.situacao === "mudou" ? "Conferi, concluir de novo" : i.fechamento ? "Salvar observação" : "Concluir o mês"}
            </Button>
            {i.fechamento && <Button tamanho="pequeno" variante="fantasma" disabled={ocupado} onClick={reabrir}><RotateCcw /> Reabrir</Button>}
          </div>
        </div>
      </div>
      <div className="space-y-3">
        <div className="overflow-x-auto rounded-xl border border-borda bg-superficie">
          <table className="w-full text-sm">
            <thead><tr className="border-b border-borda text-xs text-texto-2"><th className="px-3 py-2 text-left font-medium">Notas autorizadas</th><th className="px-3 py-2 text-right font-medium">Prestados</th><th className="px-3 py-2 text-right font-medium">Tomados</th></tr></thead>
            <tbody className="[&_td]:px-3 [&_td]:py-1.5 [&_td:not(:first-child)]:text-right [&_td:not(:first-child)]:font-num [&_td:first-child]:text-texto-2">
              <tr><td>Quantidade</td><td>{i.prestadas.quantidade}</td><td>{i.tomadas.quantidade}</td></tr>
              <tr><td>Valor dos serviços</td><td>{moeda(i.prestadas.valor)}</td><td>{moeda(i.tomadas.valor)}</td></tr>
              <tr><td>ISS retido</td><td>{moeda(i.prestadas.retencoes.iss)}</td><td>{moeda(i.tomadas.retencoes.iss)}</td></tr>
              <tr><td>IRRF</td><td>{moeda(i.prestadas.retencoes.irrf)}</td><td>{moeda(i.tomadas.retencoes.irrf)}</td></tr>
              <tr><td>PIS, COFINS e CSLL</td><td>{moeda(i.prestadas.retencoes.crf)}</td><td>{moeda(i.tomadas.retencoes.crf)}</td></tr>
              <tr><td>INSS</td><td>{moeda(i.prestadas.retencoes.inss)}</td><td>{moeda(i.tomadas.retencoes.inss)}</td></tr>
              <tr><td>Canceladas</td><td>{i.prestadas.canceladas}</td><td>{i.tomadas.canceladas}</td></tr>
            </tbody>
          </table>
        </div>
        {i.entradas.quantidade + i.entradas.canceladas > 0 && (
          <p className="text-sm text-texto-2">NF-e de entrada: {notas(i.entradas.quantidade)}, {moeda(i.entradas.valor)}{i.entradas.canceladas > 0 && <>, {i.entradas.canceladas} cancelada{i.entradas.canceladas === 1 ? "" : "s"}</>}.</p>
        )}
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          <Link to={link("prestados")} className="inline-flex items-center gap-1 font-medium text-destaque hover:underline">Ver prestados <ArrowRight className="size-3.5" /></Link>
          <Link to={link("tomados")} className="inline-flex items-center gap-1 font-medium text-destaque hover:underline">Ver tomados <ArrowRight className="size-3.5" /></Link>
        </div>
        <p className="text-xs leading-relaxed text-texto-2">As retenções são as destacadas nas notas com competência no mês. IRRF e PIS, COFINS e CSLL dependem também da data do pagamento.</p>
      </div>
    </div>
  );
}

function ResumoEmail({ aberto, fechar, atual }: { aberto: boolean; fechar: () => void; atual: Painel["resumo_email"] }) {
  const qc = useQueryClient();
  const salvar = useMutation({
    mutationFn: (frequencia: Frequencia) => api("/api/fechamento/resumo-email", { method: "PUT", body: JSON.stringify({ frequencia }) }),
    onSuccess: (_r, f) => { toast.success(f ? "Resumo por e-mail ligado." : "Resumo por e-mail desligado."); void qc.invalidateQueries({ queryKey: ["fechamento"] }); fechar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  const opcoes: [Frequencia, string, string][] = [
    [null, "Não receber", "Você acompanha só por esta tela."],
    ["semanal", "Toda segunda-feira", "Um e-mail por semana com o que falta no mês anterior."],
    ["diario", "Todo dia útil", "Um e-mail pela manhã, só quando houver algo a resolver."],
  ];
  return (
    <Dialog open={aberto} onOpenChange={(v) => { if (!v) fechar(); }}>
      <DialogContent titulo="Resumo por e-mail" descricao={<>Empresas com pendência, certificados perto de vencer e notas que mudaram depois de concluir o mês. Vai para <strong className="font-medium text-texto">{atual.email}</strong>.</>}>
        {!atual.disponivel && <div className="mb-3"><Aviso>O envio de e-mails ainda não está configurado no servidor. A escolha fica salva e passa a valer quando estiver.</Aviso></div>}
        <div className="space-y-2" role="radiogroup" aria-label="Frequência do resumo">
          {opcoes.map(([v, titulo, texto]) => (
            <button key={String(v)} type="button" role="radio" aria-checked={atual.frequencia === v} disabled={salvar.isPending} onClick={() => salvar.mutate(v)}
              className={cn("flex w-full items-start gap-3 rounded-xl border p-3 text-left transition-colors hover:border-borda-forte", atual.frequencia === v ? "border-destaque bg-destaque-suave" : "border-borda")}>
              <span className={cn("mt-1 size-3 shrink-0 rounded-full border-2", atual.frequencia === v ? "border-destaque bg-destaque" : "border-borda-forte")} aria-hidden />
              <span><span className="block text-sm font-medium">{titulo}</span><span className="block text-[13px] text-texto-2">{texto}</span></span>
            </button>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}
