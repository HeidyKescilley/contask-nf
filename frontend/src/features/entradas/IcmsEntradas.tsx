import {
  AlertTriangle, BadgeCheck, Calculator, Check, ChevronLeft, ChevronRight, CircleDashed, ClipboardCheck, ExternalLink, FileCode2,
  Info, Landmark, Lightbulb, Loader2, Lock, PackageOpen, Pencil, RotateCcw, Search, Settings2, Trash2, Truck, X,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Copiar } from "@/components/Copiar";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Dica } from "@/components/ui/tooltip";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { deslocarMes, formatarData, formatarDataHora, formatarDoc, mesAtual, nomeMes } from "@/lib/formato";
import {
  SITUACOES_ICMS, useAjustarItem, useApagarGuia, useCancelarAnalise, useConcluirAnalise, useConfigIcms, useDesfazerAjuste,
  useDetalheIcms, useEscolherOpcao, useNotasIcms, useRegistrarGuia, useSalvarConfigIcms, useSalvarManifestoNota,
  type ConfigIcms, type DetalheIcms, type Guia, type ItemIcms, type ListaIcms, type NotaIcms, type Opcao, type OpcaoItem, type Situacao,
} from "@/lib/icms";
import { dataXml, moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasEntradas } from "./AbasEntradas";
import { ManifestoNota } from "./ManifestoNota";

const TITULO = "NF-e de entrada";
const DESCRICAO = "Cálculo do ICMS: ST, antecipação e DIFAL das compras de outros estados, nota a nota.";

const TIPO_GUIA: Record<string, string> = { st: "ICMS-ST", fcp: "FCP ICMS-ST", difal: "ICMS DIFAL", fcp_difal: "FCP DIFAL", antecipacao: "ICMS antecipação" };
const rotulo = (lista: Opcao[] | undefined, id: string | null | undefined) => lista?.find((o) => o.id === id)?.rotulo ?? "—";
const pct = (v: number | null | undefined, casas = 2) => (v == null ? "—" : `${v.toLocaleString("pt-BR", { maximumFractionDigits: casas })}%`);

type Aba = "" | Situacao;
const ABAS: Aba[] = ["", "aguardando_manifesto", "aguardando_analise", "aguardando_guia", "analisada"];
const TOM_SITUACAO: Record<Situacao, "ok" | "alerta" | "neutro" | "destaque"> = {
  aguardando_manifesto: "alerta", aguardando_analise: "destaque", aguardando_guia: "alerta", analisada: "ok", sem_xml: "neutro",
};

export function IcmsEntradas() {
  const { empresa, carregando } = useEmpresaSelecionada();
  const config = useConfigIcms(empresa?.id);
  const [mes, setMes] = useState(mesAtual());
  const [aba, setAba] = useState<Aba>("");
  const [busca, setBusca] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => { const t = setTimeout(() => setQ(busca), 300); return () => clearTimeout(t); }, [busca]);
  const lista = useNotasIcms(empresa?.id, mes, !!config.data?.liberado, aba, q);

  if (carregando) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><EstadoSemEmpresa icone={PackageOpen} /></>;

  const c = config.data;
  const sit = lista.data?.resumo.situacoes;
  return (
    <>
      <Cabecalho titulo={TITULO} descricao={DESCRICAO}
        acoes={c && c.contribuinte !== null && <Button asChild><Link to={`/empresas/${empresa.id}`}><Settings2 aria-hidden />Ajustes no cadastro da empresa</Link></Button>} />
      <AbasEntradas />
      {config.isLoading && <Esqueleto className="h-48 w-full" />}
      {config.isError && <EstadoErro mensagem={(config.error as Error).message} tentarDeNovo={() => config.refetch()} />}
      {c && c.contribuinte === null && <PerguntaContribuinte empresaId={empresa.id} c={c} />}
      {c && c.contribuinte !== null && !c.liberado && (
        <Aviso tom="info">
          <p className="font-medium">{c.motivo}</p>
          {c.contribuinte === false && <p className="mt-1">Se a empresa passou a ter inscrição estadual, mude nos ajustes do ICMS, no <Link to={`/empresas/${empresa.id}`} className="font-medium underline">cadastro da empresa</Link>.</p>}
        </Aviso>
      )}
      {c?.liberado && (
        <>
          <div className="mb-3 flex flex-col gap-3 lg:flex-row lg:items-center">
            <div className="inline-flex shrink-0 items-center self-start rounded-xl border border-borda bg-superficie p-1">
              <Button variante="fantasma" tamanho="icone" className="size-9" aria-label="Mês anterior" onClick={() => setMes(deslocarMes(mes, -1))}><ChevronLeft aria-hidden /></Button>
              <span className="min-w-36 px-2 text-center text-sm font-bold">{nomeMes(mes)}</span>
              <Button variante="fantasma" tamanho="icone" className="size-9" aria-label="Próximo mês" onClick={() => setMes(deslocarMes(mes, 1))}><ChevronRight aria-hidden /></Button>
            </div>
            <div className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
              <Input aria-label="Buscar notas" placeholder="Chave, número, fornecedor, valor ou produto" className="pl-9" value={busca} onChange={(e) => setBusca(e.target.value)} />
            </div>
          </div>
          <Segmentado<Aba> rotulo="Situação das notas" className="mb-4" valor={aba} aoTrocar={setAba} itens={[...ABAS, ...(sit?.sem_xml || aba === "sem_xml" ? ["sem_xml" as const] : [])].map((id) => ({
            id, rotulo: id ? SITUACOES_ICMS[id] : "Todas",
            contagem: sit ? (id ? sit[id] : lista.data!.resumo.total) : undefined,
          }))} />
          {lista.isLoading && <Esqueleto className="h-80 w-full" />}
          {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
          {lista.data && <Mes empresaId={empresa.id} c={c} d={lista.data} filtrado={!!(aba || q)} carregando={lista.isFetching} />}
        </>
      )}
    </>
  );
}

function PerguntaContribuinte({ empresaId, c }: { empresaId: number; c: ConfigIcms }) {
  const salvar = useSalvarConfigIcms(empresaId);
  const s = c.sugestao_contribuinte;
  return (
    <section className="rounded-2xl border border-borda bg-superficie p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-destaque-suave text-destaque"><Landmark className="size-5" aria-hidden /></span>
        <div className="min-w-0">
          <h2 className="text-lg font-bold">A empresa é contribuinte do ICMS?</h2>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-texto-2">
            Só quem é contribuinte do ICMS (tem inscrição estadual) recolhe ST, DIFAL e antecipação na entrada. Confirme antes do primeiro cálculo.
          </p>
          <p className="mt-3 text-sm"><span className="text-texto-2">Nas notas: </span>{s.texto}
            {s.sugestao !== null && <strong> Sugestão: {s.sugestao ? "contribuinte" : "não contribuinte"}.</strong>}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variante="primario" disabled={salvar.isPending} onClick={() => salvar.mutate({ ...c, contribuinte: true })}>Sim, é contribuinte</Button>
            <Button disabled={salvar.isPending} onClick={() => salvar.mutate({ ...c, contribuinte: false })}>Não é contribuinte</Button>
          </div>
        </div>
      </div>
    </section>
  );
}

function Mes({ empresaId, c, d, filtrado, carregando }: { empresaId: number; c: ConfigIcms; d: ListaIcms; filtrado: boolean; carregando: boolean }) {
  const [analisar, setAnalisar] = useState<number | null>(null);
  const [manifestar, setManifestar] = useState<number | null>(null);
  const r = d.resumo;
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Total rotulo="A recolher (analisadas)" valor={moeda(r.a_recolher)} />
        <Total rotulo="Previsto nas pendentes" valor={moeda(r.previsto)} ajuda="Estimativa do cálculo automático. Só conta depois da análise." />
        <Total rotulo="Aguardando análise" valor={`${r.situacoes.aguardando_analise} ${r.situacoes.aguardando_analise === 1 ? "nota" : "notas"}`} alerta={r.situacoes.aguardando_analise > 0} />
        <Total rotulo="Aguardando guia" valor={`${r.situacoes.aguardando_guia} ${r.situacoes.aguardando_guia === 1 ? "nota" : "notas"}`} />
      </div>
      {r.internas > 0 && (
        <p className="mb-3 flex items-start gap-2 text-sm text-texto-2"><Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          {r.internas} {r.internas === 1 ? "compra de dentro do DF fica fora" : "compras de dentro do DF ficam fora"}: a ST, a antecipação e o DIFAL na entrada são só da mercadoria de outro estado.</p>
      )}
      {d.notas.length >= d.limite && <div className="mb-4"><Aviso tom="info">Mostrando as primeiras {d.limite} notas do mês.</Aviso></div>}

      {d.notas.length === 0 ? (
        <EstadoVazio icone={PackageOpen} titulo={filtrado ? "Nenhuma nota com esses filtros" : `Nenhuma compra de outro estado em ${nomeMes(d.mes)}`}>
          {filtrado ? "Tente outra situação ou outro termo de busca." : "As NF-e de entrada de outros estados aparecem aqui pelo mês da chegada (ou da emissão, antes do manifesto)."}
        </EstadoVazio>
      ) : (
        <>
          <Tabela notas={d.notas} carregando={carregando} analisar={setAnalisar} manifestar={setManifestar} />
          <Cartoes notas={d.notas} analisar={setAnalisar} manifestar={setManifestar} />
        </>
      )}

      <div className="mt-8"><Guias empresaId={empresaId} d={d} portal={c.portal_dar} /></div>
      <AnalisarNota notaId={analisar} fechar={() => setAnalisar(null)} c={c} manifestar={(id) => setManifestar(id)} />
      <ManifestoNota notaId={manifestar} fechar={() => setManifestar(null)} destinacoes={c.destinacoes} />
    </>
  );
}

function Total({ rotulo, valor, alerta, ajuda }: { rotulo: string; valor: string; alerta?: boolean; ajuda?: string }) {
  return (
    <div className="flex flex-col justify-between gap-1 rounded-2xl border border-borda bg-superficie p-4">
      <p className="flex items-center gap-1 text-xs font-medium text-texto-2">{rotulo}
        {ajuda && <Dica texto={ajuda} toque><button type="button" aria-label={ajuda} className="text-texto-2"><Info className="size-3.5" aria-hidden /></button></Dica>}</p>
      <p className={cn("font-num mt-1 text-xl font-bold", alerta && "text-rejeitada")}>{valor}</p>
    </div>
  );
}

function SeloSituacao({ n }: { n: NotaIcms }) {
  const icone = n.situacao === "analisada" ? BadgeCheck : n.situacao === "sem_xml" ? CircleDashed : n.situacao === "aguardando_guia" ? Landmark : AlertTriangle;
  return <Selo tom={TOM_SITUACAO[n.situacao]} icone={icone}>{SITUACOES_ICMS[n.situacao]}</Selo>;
}

function Imposto({ n }: { n: NotaIcms }) {
  if (n.situacao === "sem_xml" || n.situacao === "aguardando_manifesto") return <span className="text-texto-2">—</span>;
  return (
    <span className={cn("font-num tabular-nums", !n.analisada && "text-texto-2")}>
      {moeda(n.imposto)}{!n.analisada && <span className="block text-[11px]">previsto</span>}
    </span>
  );
}

type AcoesProps = { analisar: (id: number) => void; manifestar: (id: number) => void };

function Acoes({ n, analisar, manifestar, compacto }: AcoesProps & { n: NotaIcms; compacto?: boolean }) {
  const cls = cn(compacto && "h-11 flex-1");
  return (
    <div className={cn("flex items-center gap-1", compacto && "w-full")}>
      {n.situacao === "aguardando_manifesto" ? (
        <Button tamanho="pequeno" variante={compacto ? "fantasma" : "primario"} className={cls} onClick={() => manifestar(n.id)}><ClipboardCheck aria-hidden />Manifestar</Button>
      ) : (
        <Button tamanho="pequeno" variante={compacto ? "fantasma" : n.analisada ? "secundario" : "primario"} className={cls} disabled={!n.completa} onClick={() => analisar(n.id)}>
          <Calculator aria-hidden />{n.analisada ? "Ver análise" : "Analisar"}
        </Button>
      )}
      <Button asChild tamanho="pequeno" variante="fantasma" className={cls}>
        <a href={`/api/entradas/${n.id}/xml`} aria-label={`Baixar o XML da nota ${n.numero ?? ""}`}><FileCode2 aria-hidden />XML</a>
      </Button>
    </div>
  );
}

function Tabela({ notas, carregando, ...acoes }: AcoesProps & { notas: NotaIcms[]; carregando: boolean }) {
  return (
    <div className={cn("hidden overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 transition-opacity xl:block", carregando && "opacity-70")}>
      <table className="w-full min-w-[1120px] table-fixed text-sm">
        <colgroup>
          <col /><col className="w-14" /><col className="w-[105px]" /><col className="w-[110px]" /><col className="w-[120px]" />
          <col className="w-[120px]" /><col className="w-[175px]" /><col className="w-[200px]" />
        </colgroup>
        <thead className="whitespace-nowrap border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
          <tr>
            <th className="px-4 py-2.5 font-medium">Fornecedor</th>
            <th className="px-3 py-2.5 font-medium">UF</th>
            <th className="px-3 py-2.5 font-medium">Emissão</th>
            <th className="px-3 py-2.5 font-medium">Número / Série</th>
            <th className="px-3 py-2.5 text-right font-medium">Valor</th>
            <th className="px-3 py-2.5 text-right font-medium">Imposto</th>
            <th className="px-3 py-2.5 font-medium">Situação</th>
            <th className="px-3 py-2.5"><span className="sr-only">Ações</span></th>
          </tr>
        </thead>
        <tbody>
          {notas.map((n) => (
            <tr key={n.id} className="group border-b border-borda last:border-0 hover:bg-superficie-2 focus-within:bg-superficie-2">
              <td className="min-w-0 px-4 py-2">
                <div className="truncate font-medium">{n.emitente_nome ?? "—"}</div>
                <div className="flex min-w-0 items-center gap-2 text-xs text-texto-2">
                  {n.emitente_doc && <span className="shrink-0 font-num">{formatarDoc(n.emitente_doc)}</span>}
                  <span className="min-w-0 truncate"><Copiar texto={n.chave} className="max-w-full truncate text-[11px]" /></span>
                </div>
              </td>
              <td className="px-3 py-2 font-num text-[13px] font-bold">{n.emitente_uf ?? "—"}</td>
              <td className="px-3 py-2 font-num text-[13px] tabular-nums text-texto-2">{dataXml(n.data_emissao)}</td>
              <td className="px-3 py-2 font-num text-[13px] tabular-nums">{n.numero ?? "—"}<span className="text-texto-2"> / {n.serie ?? "—"}</span></td>
              <td className="px-3 py-2 text-right font-num text-[13px] tabular-nums">{moeda(n.valor_total)}</td>
              <td className="px-3 py-2 text-right text-[13px]"><Imposto n={n} /></td>
              <td className="px-3 py-2"><SeloSituacao n={n} /></td>
              <td className="px-3 py-2">
                <div className="opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100 [@media(hover:none)]:opacity-100">
                  <Acoes n={n} {...acoes} />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Cartoes({ notas, ...acoes }: AcoesProps & { notas: NotaIcms[] }) {
  return (
    <ul className="grid gap-2 md:grid-cols-2 xl:hidden">
      {notas.map((n) => (
        <li key={n.id} className="overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
          <div className="px-4 pb-3 pt-3.5">
            <div className="flex items-start gap-3">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{n.emitente_nome ?? "—"}</div>
                <div className="font-num text-xs text-texto-2">{n.emitente_doc ? formatarDoc(n.emitente_doc) : ""} · <strong>{n.emitente_uf}</strong></div>
              </div>
              <div className="shrink-0 text-right font-num text-[15px] font-bold">{moeda(n.valor_total)}</div>
            </div>
            <div className="mt-2 font-num text-xs text-texto-2">Nº {n.numero ?? "—"} · {dataXml(n.data_emissao)}</div>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2"><SeloSituacao n={n} /><span className="text-sm"><Imposto n={n} /></span></div>
          </div>
          <div className="flex border-t border-borda"><Acoes n={n} {...acoes} compacto /></div>
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------------------------------------------------------
// Janela "Analisar NF-e": a tributação de cada item, escolhida entre as opções, e a conclusão
// ---------------------------------------------------------------------------------------------------------------

function nomeOpcao(i: ItemIcms, id: string | null): string {
  if (!id) return "—";
  if (id === "manual") return "Ajuste manual";
  const o = i.opcoes.find((x) => x.id === id);
  if (!o) return "—";
  return o.tipo === "st" ? `ST · item ${o.regra?.item}${o.mva_tipo && o.mva_tipo !== "Tabela" ? ` · MVA ${o.mva_tipo.toLowerCase()}` : ""}` : o.titulo;
}

function AnalisarNota({ notaId, fechar, c, manifestar }: { notaId: number | null; fechar: () => void; c: ConfigIcms; manifestar: (id: number) => void }) {
  const q = useDetalheIcms(notaId);
  const d = q.data;
  return (
    <Dialog open={notaId !== null} onOpenChange={(o) => !o && fechar()}>
      <DialogContent amplo titulo={d ? `${d.analisada ? "Análise" : "Analisar"} · NF-e nº ${d.numero ?? "—"}` : "Analisar NF-e"}
        descricao={d && <>{d.emitente_nome ?? "Fornecedor"}{d.emitente_doc && ` · ${formatarDoc(d.emitente_doc)}`} · {d.emitente_uf} · {moeda(d.valor_total)}</>}>
        {q.isLoading && <Esqueleto className="h-72 w-full" />}
        {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
        {d && notaId !== null && <Analise key={d.id} d={d} c={c} fechar={fechar} manifestar={() => { fechar(); manifestar(d.id); }} />}
      </DialogContent>
    </Dialog>
  );
}

function Analise({ d, c, fechar, manifestar }: { d: DetalheIcms; c: ConfigIcms; fechar: () => void; manifestar: () => void }) {
  const concluir = useConcluirAnalise(d.id);
  const cancelar = useCancelarAnalise(d.id);
  const salvarManifesto = useSalvarManifestoNota(d.id);
  const escolher = useEscolherOpcao(d.id);
  const [obs, setObs] = useState(d.analise?.observacao ?? "");
  const [semIncidencia, setSemIncidencia] = useState(d.analise?.sem_incidencia ?? false);
  const [chegada, setChegada] = useState(d.manifesto?.data_chegada ?? "");
  const [item, setItem] = useState<ItemIcms | null>(null);
  const [memoria, setMemoria] = useState<ItemIcms | null>(null);
  const [manual, setManual] = useState<ItemIcms | null>(null);
  const travada = d.analisada;
  const faltam = d.itens_detalhe.filter((i) => !i.escolha).length;
  const sugeridas = d.itens_detalhe.filter((i) => !i.escolha && i.sugerida.opcao);
  const total = d.itens_detalhe.reduce((s, i) => s + (i.escolha ? i.imposto.valor : 0), 0);

  if (!d.manifesto) {
    return (
      <div className="space-y-4">
        <Aviso tom="alerta">Falta o manifesto desta nota: a destinação de cada item decide o que é calculado.</Aviso>
        <div className="flex justify-end gap-2"><Button onClick={fechar}>Fechar</Button><Button variante="primario" onClick={manifestar}><ClipboardCheck aria-hidden />Fazer o manifesto</Button></div>
      </div>
    );
  }

  const usarSugestoes = async () => {
    for (const i of sugeridas) await escolher.mutateAsync({ n_item: i.n_item, opcao: i.sugerida.opcao!, mesmo_ncm: false });
  };

  return (
    <div className="space-y-4">
      {!travada && (
        <p className="flex items-start gap-2 text-xs leading-relaxed text-texto-2">
          <Info className="mt-px size-4 shrink-0" aria-hidden />
          Ao concluir a análise, você declara estar apto e assume a responsabilidade pela incidência e pelo cálculo dos impostos. O cálculo é uma estimativa para conferência.
        </p>
      )}
      {travada && (
        <p className="flex items-start gap-2 text-xs leading-relaxed text-texto-2">
          <Lock className="mt-px size-4 shrink-0" aria-hidden />
          Nota analisada: os valores estão guardados e vão para a guia. Para mudar, cancele a análise.
        </p>
      )}

      <div className="grid gap-3 rounded-xl border border-borda p-3 text-sm md:grid-cols-[1fr_auto]">
        <div className="min-w-0 space-y-1">
          <p className="flex min-w-0 items-center gap-1.5"><span className="shrink-0 text-texto-2">Chave:</span><Copiar texto={d.chave} className="min-w-0 truncate font-num text-xs" /></p>
          <p><span className="text-texto-2">Emissão:</span> {dataXml(d.data_emissao)} · <span className="text-texto-2">Regime do fornecedor:</span> <strong>{d.regime_fornecedor}</strong></p>
          <p><span className="text-texto-2">Destinação da nota:</span> {rotulo(c.destinacoes, d.manifesto.destinacao)}
            {!travada && <> · <button type="button" className="font-medium text-destaque hover:underline" onClick={manifestar}>Mudar no manifesto</button></>}</p>
        </div>
        {travada ? (
          <div className="space-y-1 md:text-right">
            <p><span className="text-texto-2">Data de chegada:</span> <strong className="font-num">{d.manifesto.data_chegada ? formatarData(d.manifesto.data_chegada) : "—"}</strong></p>
            {d.analise?.sem_incidencia && <p className="text-texto-2">Sem incidência de ICMS-ST, antecipação, DIFAL e FCP</p>}
          </div>
        ) : (
          <div className="space-y-2">
            <div className="flex items-end gap-2">
              <Campo rotulo="Data de chegada">
                {(p) => <Input {...p} type="date" className="w-[160px]" value={chegada} disabled={travada} onChange={(e) => setChegada(e.target.value)} />}
              </Campo>
              {!travada && chegada !== d.manifesto.data_chegada && (
                <Button tamanho="icone" variante="primario" className="mb-0 size-11" aria-label="Salvar a data de chegada" disabled={salvarManifesto.isPending}
                  onClick={() => salvarManifesto.mutate({ data_chegada: chegada, itens: d.itens_detalhe.map((i) => ({ n_item: i.n_item, destinacao: i.destinacao || d.manifesto!.destinacao })) })}>
                  <Pencil aria-hidden />
                </Button>
              )}
            </div>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={semIncidencia} disabled={travada} onChange={(e) => setSemIncidencia(e.target.checked)} />
              Não há incidência de ICMS-ST, antecipação, DIFAL nem FCP nesta nota
            </label>
          </div>
        )}
      </div>

      {!semIncidencia && !travada && sugeridas.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-borda px-3 py-2 text-sm">
          <span><Lightbulb className="mr-1 inline size-4 text-destaque" aria-hidden />O sistema tem sugestão para {sugeridas.length} {sugeridas.length === 1 ? "item ainda sem escolha" : "itens ainda sem escolha"}. Confira antes de usar.</span>
          <Button tamanho="pequeno" disabled={escolher.isPending} onClick={usarSugestoes}>{escolher.isPending && <Loader2 className="animate-spin" aria-hidden />}Usar as sugestões</Button>
        </div>
      )}

      <div className={cn("overflow-x-auto rounded-xl border border-borda", semIncidencia && !travada && "opacity-60")}>
        <table className={cn("w-full text-sm", travada ? "min-w-[1040px]" : "min-w-[1180px]")}>
          <thead className="border-b border-borda text-left text-xs text-texto-2">
            <tr>
              <th className="px-3 py-2 font-medium">Item</th>
              <th className="px-3 py-2 font-medium">NCM</th>
              <th className="px-3 py-2 font-medium">CFOP</th>
              <th className="px-3 py-2 font-medium">CEST</th>
              <th className="px-3 py-2 font-medium">Destinação</th>
              <th className="px-3 py-2 text-right font-medium">Valor</th>
              <th className="px-3 py-2 text-right font-medium">ICMS</th>
              <th className="px-3 py-2 text-right font-medium">IPI</th>
              <th className="px-3 py-2 text-right font-medium">Frete</th>
              {!travada && <th className="px-3 py-2 font-medium">Sugestão</th>}
              <th className="px-3 py-2 font-medium">Tributação</th>
              <th className="px-3 py-2 text-right font-medium">Imposto</th>
              <th className="w-12 px-2 py-2"><span className="sr-only">Memória do cálculo</span></th>
            </tr>
          </thead>
          <tbody>
            {d.itens_detalhe.map((i) => {
              const s = i.sugerida;
              return (
                <tr key={i.n_item} className="border-b border-borda align-top last:border-0">
                  <td className="min-w-[220px] max-w-[300px] px-3 py-2.5">
                    <span className="line-clamp-2 font-medium [overflow-wrap:anywhere]">{i.descricao}</span>
                    {i.st_na_nota.tipo === "destacada" && <span className="mt-1 inline-flex"><Selo tom="destaque" icone={Truck}>ST na nota {moeda(i.st_na_nota.valor)}</Selo></span>}
                    {i.st_na_nota.tipo === "retida_antes" && <span className="mt-1 inline-flex"><Selo tom="destaque" icone={Truck}>ST recolhida antes</Selo></span>}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 font-num text-xs tabular-nums">{i.ncm || "—"}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 font-num text-xs tabular-nums">{i.cfop || "—"}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 font-num text-xs tabular-nums">{i.cest || "—"}</td>
                  <td className="px-3 py-2.5 text-xs">{rotulo(c.destinacoes, i.destinacao)}{i.destinacao_origem === "item" && <span className="block text-texto-2">só este item</span>}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-num text-xs tabular-nums">{moeda(i.valor_operacao)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-num text-xs tabular-nums">{pct(i.p_icms)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-num text-xs tabular-nums">{moeda(i.v_ipi)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-num text-xs tabular-nums">{moeda(i.v_frete)}</td>
                  {!travada && <td className="px-3 py-2.5 text-xs">
                    {s.opcao ? (
                      <div>
                        <Dica texto={s.motivo}><span className="font-medium">{nomeOpcao(i, s.opcao)}</span></Dica>
                        <span className="block font-num text-texto-2">{moeda(s.valor)}</span>
                        {!travada && i.escolha !== s.opcao && (
                          <button type="button" className="mt-0.5 font-medium text-destaque hover:underline disabled:opacity-50" disabled={escolher.isPending}
                            onClick={() => escolher.mutate({ n_item: i.n_item, opcao: s.opcao!, mesmo_ncm: false })}>Usar</button>
                        )}
                      </div>
                    ) : <Dica texto={s.motivo}><span className="text-rejeitada">Conferir</span></Dica>}
                  </td>}
                  <td className="px-3 py-2.5">
                    {travada ? (
                      <span className="text-xs font-medium">{i.escolha ? nomeOpcao(i, i.escolha) : d.analise?.sem_incidencia ? "Sem incidência" : "—"}</span>
                    ) : (
                    <div className="flex items-center gap-2">
                      <Button tamanho="icone" variante={i.escolha ? "primario" : "secundario"} className={cn("size-9 shrink-0", !i.escolha && "border-rejeitada/50 text-rejeitada")}
                        disabled={travada || semIncidencia} aria-label={i.escolha ? `Tributação do item ${i.n_item}: ${nomeOpcao(i, i.escolha)}. Mudar` : `Escolher a tributação do item ${i.n_item}`}
                        onClick={() => setItem(i)}>
                        {i.escolha ? <Check aria-hidden /> : <X aria-hidden />}
                      </Button>
                      <span className={cn("text-xs leading-tight", i.escolha ? "text-texto" : "text-rejeitada")}>{i.escolha ? nomeOpcao(i, i.escolha) : "Escolher"}</span>
                    </div>
                    )}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-num text-sm font-medium tabular-nums">{i.escolha ? moeda(i.imposto.valor) : "—"}</td>
                  <td className="px-2 py-2.5 text-center">
                    <Dica texto="Memória do cálculo">
                      <Button tamanho="icone" variante="fantasma" className="size-9" aria-label={`Memória do cálculo do item ${i.n_item}`} onClick={() => setMemoria(i)}><Calculator aria-hidden /></Button>
                    </Dica>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {travada ? (
        <div className="space-y-1 text-sm">
          <p><span className="text-texto-2">Observações:</span> {d.analise?.observacao || <span className="text-texto-2">nenhuma</span>}</p>
          <p className="text-xs text-texto-2">
            {[d.manifesto_por && `Manifesto por ${d.manifesto_por.nome ?? "—"} em ${formatarDataHora(d.manifesto_por.em)}`,
              d.analise && `Análise por ${d.analise.nome ?? "—"} em ${formatarDataHora(d.analise.em)}`].filter(Boolean).join(" · ")}
          </p>
        </div>
      ) : (
        <>
          <Campo rotulo="Observações">
            {(p) => <textarea {...p} className={estiloTexto} maxLength={2000} value={obs} onChange={(e) => setObs(e.target.value)} />}
          </Campo>
          {d.manifesto_por && <p className="text-xs text-texto-2">Manifesto por {d.manifesto_por.nome ?? "—"} em {formatarDataHora(d.manifesto_por.em)}</p>}
        </>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-borda pt-3">
        <p className="mr-auto text-sm">
          {travada ? <>Imposto guardado: <strong className="font-num">{moeda(d.analise?.total ?? 0)}</strong></>
            : semIncidencia ? "Nota sem incidência: nada a recolher."
              : faltam > 0 ? <span className="text-texto-2">Falta escolher a tributação de {faltam} {faltam === 1 ? "item" : "itens"}.</span>
                : <>Imposto da nota: <strong className="font-num">{moeda(total)}</strong></>}
        </p>
        <Button onClick={fechar}>Fechar</Button>
        {travada ? (
          <Button variante="perigo" disabled={cancelar.isPending} onClick={async () => {
            if (await confirmar({ titulo: "Cancelar a análise?", mensagem: "A nota volta para Aguardando análise e pode ser mudada. Os valores guardados deixam de valer.", acao: "Cancelar a análise", perigo: true })) cancelar.mutate();
          }}><RotateCcw aria-hidden />Cancelar análise</Button>
        ) : (
          <Button variante="primario" disabled={(!semIncidencia && faltam > 0) || concluir.isPending}
            onClick={() => concluir.mutate({ observacao: obs.trim() || null, sem_incidencia: semIncidencia }, { onSuccess: fechar })}>
            {concluir.isPending && <Loader2 className="animate-spin" aria-hidden />}Concluir análise
          </Button>
        )}
      </div>

      {item && <OpcoesItem notaId={d.id} item={item} itens={d.itens_detalhe} fechar={() => setItem(null)} ajustarAMao={() => { setManual(item); setItem(null); }} />}
      {memoria && <Memoria item={memoria} d={d} c={c} fechar={() => setMemoria(null)} />}
      {manual && <AjustarItem nota={d.id} item={manual} itens={d.itens_detalhe} c={c} fechar={() => setManual(null)} />}
    </div>
  );
}

function OpcoesItem({ notaId, item, itens, fechar, ajustarAMao }: { notaId: number; item: ItemIcms; itens: ItemIcms[]; fechar: () => void; ajustarAMao: () => void }) {
  const escolher = useEscolherOpcao(notaId);
  const [todas, setTodas] = useState(false);
  const [mesmo, setMesmo] = useState(false);
  const iguais = useMemo(() => itens.filter((i) => i.ncm === item.ncm).length, [itens, item.ncm]);
  const indicadas = item.opcoes.filter((o) => o.indicada);
  const lista = todas ? item.opcoes : indicadas;
  return (
    <Dialog open onOpenChange={(o) => !o && fechar()}>
      <DialogContent amplo titulo={`Análise do item: ${item.ncm} – ${item.descricao}`}
        descricao={<>As tributações que podem valer para este NCM com a destinação do item. {item.sugerida.opcao && <>Sugestão do sistema: <strong>{nomeOpcao(item, item.sugerida.opcao)}</strong>.</>}</>}>
        <ul className="divide-y divide-borda overflow-hidden rounded-xl border border-borda">
          {lista.map((o) => <LinhaOpcao key={o.id} o={o} escolhida={item.escolha === o.id} sugerida={item.sugerida.opcao === o.id} ocupado={escolher.isPending}
            escolher={() => escolher.mutate({ n_item: item.n_item, opcao: o.id, mesmo_ncm: mesmo }, { onSuccess: fechar })} />)}
        </ul>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-3">
            {item.opcoes.length > indicadas.length && (
              <Button tamanho="pequeno" variante="fantasma" onClick={() => setTodas(!todas)}>{todas ? "Só as indicadas para a destinação" : `Ver todas as opções (${item.opcoes.length})`}</Button>
            )}
            <Button tamanho="pequeno" variante="fantasma" onClick={ajustarAMao}><Pencil aria-hidden />Ajustar à mão (MVA, alíquota)</Button>
          </div>
          {iguais > 1 && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-destaque" checked={mesmo} onChange={(e) => setMesmo(e.target.checked)} />
              Aplicar aos {iguais} itens com o NCM {item.ncm}
            </label>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function LinhaOpcao({ o, escolhida, sugerida, ocupado, escolher }: { o: OpcaoItem; escolhida: boolean; sugerida: boolean; ocupado: boolean; escolher: () => void }) {
  return (
    <li className={cn("grid gap-3 p-3 sm:grid-cols-[1fr_110px_120px_120px] sm:items-start", escolhida && "bg-destaque-suave/40")}>
      <div className="min-w-0 text-sm">
        <p className="font-medium">
          {o.tipo === "st" && o.regra ? <>{o.regra.descricao} <span className="font-normal text-texto-2">· item {o.regra.item}, linha {o.regra.linha}</span></> : o.titulo}
          {sugerida && <span className="ml-2 inline-flex align-middle"><Selo tom="destaque" icone={Lightbulb}>Sugestão</Selo></span>}
        </p>
        {o.tipo === "st" && (
          <div className="mt-1 space-y-0.5 text-xs leading-relaxed text-texto-2">
            {o.obs && <p><strong className="text-texto">Observação:</strong> {o.obs}</p>}
            {o.regra?.base_legal && <p><strong className="text-texto">Base legal:</strong> {o.regra.base_legal}</p>}
            <p><strong className="text-texto">Alíquota interna:</strong> {pct(o.aliquota_interna)}</p>
          </div>
        )}
        <p className={cn("mt-1 text-xs", o.resposta === "conferir" ? "text-rejeitada" : "text-texto-2")}>{o.motivo}</p>
      </div>
      <div className="text-sm sm:text-right">
        {o.tipo === "st" ? <><span className="font-num">{pct(o.mva_pct)}</span><span className="block text-xs text-texto-2">MVA {o.mva_tipo?.toLowerCase()}</span></> : <span className="text-texto-2">—</span>}
      </div>
      <div className="font-num text-sm sm:text-right">{moeda(o.valor)}{o.fcp > 0 && <span className="block text-xs text-texto-2">FCP {moeda(o.fcp)}</span>}</div>
      <div className="sm:text-right">
        <Button tamanho="pequeno" variante={escolhida ? "primario" : "secundario"} disabled={ocupado} onClick={escolher}>
          {escolhida ? <><Check aria-hidden />Selecionada</> : "Selecionar"}
        </Button>
      </div>
    </li>
  );
}

const FINALIDADE: Record<string, string> = { "1": "Normal", "2": "Complementar", "3": "Ajuste", "4": "Devolução" };
const ORIGEM: Record<string, string> = {
  "0": "Nacional", "1": "Estrangeira, importação direta", "2": "Estrangeira, mercado interno", "3": "Nacional, mais de 40% importado",
  "4": "Nacional, processo produtivo básico", "5": "Nacional, até 40% importado", "6": "Estrangeira sem similar, importação direta",
  "7": "Estrangeira sem similar, mercado interno", "8": "Nacional, mais de 70% importado",
};
const FORMULA: Record<string, string> = {
  st: "(valor da operação + IPI) × (1 + MVA) × (alíquota interna + FCP) − crédito do ICMS",
  difal: "base = (valor da operação + IPI − ICMS da origem) ÷ (1 − alíquota do DF); DIFAL = base × alíquota do DF − ICMS da origem",
  antecipacao: "(valor da operação + IPI) × alíquota interna − ICMS da origem",
};

/** Par rótulo e valor da memória do cálculo. */
function Dado({ r, children, largo }: { r: string; children: ReactNode; largo?: boolean }) {
  return (
    <div className={cn("min-w-0", largo && "sm:col-span-2")}>
      <dt className="text-xs text-texto-2">{r}</dt>
      <dd className="mt-0.5 text-sm [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

function Bloco({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="border-t border-borda pt-3">
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-texto-2">{titulo}</h3>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 sm:grid-cols-3">{children}</dl>
    </section>
  );
}

function Memoria({ item, d, c, fechar }: { item: ItemIcms; d: DetalheIcms; c: ConfigIcms; fechar: () => void }) {
  const o = item.opcoes.find((x) => x.id === (item.escolha ?? item.sugerida.opcao));
  const k = (o?.calculo ?? {}) as Record<string, number | string | boolean>;
  const n = (campo: string) => (k[campo] == null ? null : Number(k[campo]));
  const r = (campo: string) => (n(campo) == null ? "—" : moeda(n(campo)!));
  const p = (campo: string) => (n(campo) == null ? "—" : pct(n(campo)! * 100));
  const tipo = o?.tipo ?? "nenhum";
  const regra = o?.regra ?? item.regra;
  const interna = tipo === "st" ? n("aliquota") : n("aliquota_df");
  const inter = tipo === "st" ? (k.mva_interna ? null : n("aliquota_origem")) : n("aliquota_origem");
  const fcpAliq = n("fcp");
  const valorFinal = item.escolha ? item.imposto.valor : (o?.valor ?? 0);
  const mvasTabela = regra && regra.tipo_base !== "MVA"
    ? ([["Interna atacado", regra.mva_int_atac], ["Interna indústria", regra.mva_int_ind], ["Origem 4%", regra.mva_inter_4],
      ["Origem 7%", regra.mva_inter_7], ["Origem 12%", regra.mva_inter_12]] as [string, number | null | undefined][]).filter(([, v]) => v != null)
    : [];
  return (
    <Dialog open onOpenChange={(v) => !v && fechar()}>
      <DialogContent largo titulo="Detalhes do item e memória do cálculo" descricao={`Item ${item.n_item} · NF-e nº ${d.numero ?? "—"}${d.serie ? ` · série ${d.serie}` : ""}`}>
        <div className="space-y-4">
          <p className="flex min-w-0 items-center gap-1.5 text-sm"><span className="shrink-0 text-texto-2">Chave:</span><Copiar texto={d.chave} className="min-w-0 truncate font-num text-xs" /></p>

          <div className="overflow-x-auto rounded-xl border border-borda">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="border-b border-borda text-left text-xs text-texto-2">
                <tr><th className="px-3 py-2 font-medium">NCM</th><th className="px-3 py-2 font-medium">CFOP</th><th className="px-3 py-2 font-medium">CEST</th>
                  <th className="px-3 py-2 font-medium">Descrição</th><th className="px-3 py-2 text-right font-medium">Valor</th><th className="px-3 py-2 text-right font-medium">Imposto</th></tr>
              </thead>
              <tbody><tr className="align-top">
                <td className="px-3 py-2 font-num text-xs">{item.ncm || "—"}</td><td className="px-3 py-2 font-num text-xs">{item.cfop}</td>
                <td className="px-3 py-2 font-num text-xs">{item.cest || "—"}</td><td className="px-3 py-2">{item.descricao}</td>
                <td className="whitespace-nowrap px-3 py-2 text-right font-num text-xs">{moeda(item.valor_operacao)}</td>
                <td className="whitespace-nowrap px-3 py-2 text-right font-num text-xs font-medium">{moeda(valorFinal)}</td>
              </tr></tbody>
            </table>
          </div>

          <section className="rounded-xl border border-borda p-3">
            <h3 className="mb-2 text-sm font-semibold">Resumo</h3>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 sm:grid-cols-3">
              <Dado r="Tributação">{o ? nomeOpcao(item, o.id) : "Sem escolha"}{!item.escolha && o && <span className="block text-xs text-texto-2">sugestão do sistema</span>}</Dado>
              <Dado r="Valor final"><strong className="font-num">{moeda(valorFinal)}</strong></Dado>
              {tipo === "st" && <Dado r="MVA usada">{p("mva")}{o?.mva_tipo && <span className="text-texto-2"> · {o.mva_tipo.toLowerCase()}</span>}</Dado>}
              {tipo === "st" && regra && <Dado r="Regra" largo>Item {regra.item}{regra.linha ? `, linha ${regra.linha}` : ""} · {regra.descricao}</Dado>}
              {tipo === "st" && regra?.base_legal && <Dado r="Base legal">{regra.base_legal}</Dado>}
              {FORMULA[tipo] && <Dado r="Fórmula" largo><span className="text-texto-2">{FORMULA[tipo]}</span></Dado>}
            </dl>
            {o?.motivo && <p className="mt-2.5 text-xs text-texto-2">{o.motivo}</p>}
          </section>

          <Bloco titulo="Identificação do item">
            <Dado r="Produto" largo>{item.descricao}</Dado>
            <Dado r="Código do produto">{item.codigo || "—"}</Dado>
            <Dado r="NCM"><span className="font-num">{item.ncm || "—"}</span></Dado>
            <Dado r="CEST"><span className="font-num">{item.cest || "—"}</span></Dado>
            <Dado r="CFOP"><span className="font-num">{item.cfop}</span></Dado>
            <Dado r="CST/CSOSN"><span className="font-num">{item.cst || "—"}</span></Dado>
            <Dado r="Origem">{item.orig ? `${item.orig} · ${ORIGEM[item.orig] ?? ""}` : "—"}</Dado>
            <Dado r="Quantidade"><span className="font-num">{item.quantidade.toLocaleString("pt-BR")} {item.unidade}</span></Dado>
            <Dado r="Valor do produto"><span className="font-num">{moeda(item.v_prod)}</span></Dado>
            <Dado r="Valor da operação"><span className="font-num">{moeda(item.valor_operacao)}</span></Dado>
          </Bloco>

          <Bloco titulo="Dados da NF-e e contexto tributário">
            <Dado r="Número">{d.numero ?? "—"}</Dado>
            <Dado r="Série">{d.serie ?? "—"}</Dado>
            <Dado r="Emissão">{dataXml(d.data_emissao)}</Dado>
            <Dado r="UF de origem">{d.emitente_uf ?? "—"}</Dado>
            <Dado r="UF de destino">DF</Dado>
            <Dado r="Regime do fornecedor">{d.regime_fornecedor}</Dado>
            <Dado r="Frete"><span className="font-num">{moeda(item.v_frete)}</span></Dado>
            <Dado r="Seguro"><span className="font-num">{moeda(item.v_seg)}</span></Dado>
            <Dado r="Outras despesas"><span className="font-num">{moeda(item.v_outro)}</span></Dado>
            <Dado r="Desconto"><span className="font-num">{moeda(item.v_desc)}</span></Dado>
            <Dado r="Finalidade">{FINALIDADE[d.finalidade_nota] ?? d.finalidade_nota ?? "—"}</Dado>
            <Dado r="Destinação">{rotulo(c.destinacoes, item.destinacao)}</Dado>
          </Bloco>

          {tipo !== "nenhum" && o?.calculo && (
            <>
              <Bloco titulo="Alíquotas">
                <Dado r={tipo === "st" ? "Alíquota interna" : "Alíquota do DF (com FCP)"}><span className="font-num">{interna == null ? "—" : pct(interna * 100)}</span></Dado>
                <Dado r="Alíquota interestadual"><span className="font-num">{inter == null ? "— (MVA interna)" : pct(inter * 100)}</span></Dado>
                <Dado r="Diferença entre alíquotas"><span className="font-num">{interna != null && inter != null ? pct((interna - inter) * 100) : "—"}</span></Dado>
                <Dado r="Alíquota do FCP"><span className="font-num">{fcpAliq == null ? "—" : pct(fcpAliq * 100)}</span></Dado>
              </Bloco>

              <Bloco titulo={tipo === "st" ? "Composição do cálculo por MVA" : tipo === "difal" ? "Composição do DIFAL (base dupla)" : "Composição da antecipação"}>
                <Dado r="Valor da operação"><span className="font-num">{r("operacao")}</span></Dado>
                <Dado r="IPI na base"><span className="font-num">{r("ipi")}</span></Dado>
                {tipo === "st" && <>
                  <Dado r="MVA utilizada"><span className="font-num">{p("mva")}</span></Dado>
                  <Dado r="Base de débito"><span className="font-num">{r("base")}</span></Dado>
                  <Dado r="Valor do débito"><span className="font-num">{r("debito")}</span></Dado>
                  <Dado r="Base de crédito"><span className="font-num">{r("base_credito")}</span></Dado>
                  <Dado r="Valor do crédito"><span className="font-num">{r("icms_proprio")}</span></Dado>
                  <Dado r="ST devida"><strong className="font-num">{r("devida")}</strong></Dado>
                </>}
                {tipo === "difal" && <>
                  <Dado r="ICMS da origem"><span className="font-num">{r("icms_origem")}</span></Dado>
                  <Dado r="Base de cálculo"><span className="font-num">{r("base")}</span></Dado>
                  <Dado r="Valor do débito"><span className="font-num">{r("debito")}</span></Dado>
                  <Dado r="DIFAL"><strong className="font-num">{r("difal")}</strong></Dado>
                  {n("st_descontada") ? <Dado r="ST da nota descontada"><span className="font-num">{r("st_descontada")}</span></Dado> : null}
                </>}
                {tipo === "antecipacao" && <>
                  <Dado r="Base de cálculo"><span className="font-num">{r("base")}</span></Dado>
                  <Dado r="Valor do débito"><span className="font-num">{r("debito")}</span></Dado>
                  <Dado r="Crédito (ICMS da origem)"><span className="font-num">{r("credito")}</span></Dado>
                  <Dado r="Antecipação devida"><strong className="font-num">{r("devida")}</strong></Dado>
                </>}
                <Dado r="FCP devido"><span className="font-num">{r("fcp_devido")}</span></Dado>
              </Bloco>

              {tipo === "st" && (o.mvas || mvasTabela.length > 0) && (
                <section className="border-t border-borda pt-3">
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-texto-2">MVAs cadastradas</h3>
                  <div className="flex flex-wrap gap-1.5">
                    {(o.mvas ? [["Original", o.mvas.original], ["Ajustada 4%", o.mvas.ajustada_4], ["Ajustada 7%", o.mvas.ajustada_7], ["Ajustada 12%", o.mvas.ajustada_12]] as [string, number][]
                      : mvasTabela.map(([a, v]) => [a, Number(v) * 100] as [string, number])).map(([a, v]) => (
                      <span key={a} className="rounded-md border border-borda px-2 py-1 text-xs"><span className="text-texto-2">{a}:</span> <span className="font-num font-medium">{pct(v)}</span></span>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}

          <Bloco titulo="ST e FCP na nota do fornecedor">
            <Dado r="Situação" largo>{item.st_na_nota.texto || (item.st_na_nota.tipo === "nenhuma" ? "Sem ST destacada na nota" : "—")}</Dado>
            <Dado r="ST destacada"><span className="font-num">{moeda(item.st_na_nota.valor)}</span></Dado>
            <Dado r="FCP-ST destacado"><span className="font-num">{moeda(item.st_na_nota.fcp)}</span></Dado>
            <Dado r="ICMS próprio da nota"><span className="font-num">{moeda(item.v_icms)} ({pct(item.p_icms)})</span></Dado>
          </Bloco>

          <p className="border-t border-borda pt-3 text-xs text-texto-2">
            {item.avisos.length ? item.avisos.map((a) => <span key={a} className="block text-rejeitada">{a}</span>) : "Avisos: nenhum."}
          </p>
          <div className="flex justify-end"><Button onClick={fechar}>Fechar</Button></div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function AjustarItem({ nota, item, itens, c, fechar }: { nota: number; item: ItemIcms; itens: ItemIcms[]; c: ConfigIcms; fechar: () => void }) {
  const ajustar = useAjustarItem(nota);
  const desfazer = useDesfazerAjuste(nota);
  const a = item.ajuste;
  const [f, setF] = useState({
    destinacao: a?.destinacao ?? "", tratamento: a?.tratamento ?? "auto",
    mva: a?.mva?.toString() ?? "", aliquota: a?.aliquota_interna?.toString() ?? "", mesmo: false,
  });
  const iguais = useMemo(() => itens.filter((i) => i.ncm === item.ncm).length, [itens, item.ncm]);
  const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(",", ".")));
  return (
    <Dialog open onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo={`Ajustar o item ${item.n_item}`} descricao={`${item.descricao} · NCM ${item.ncm}`}>
        <form className="space-y-4" onSubmit={(e) => {
          e.preventDefault();
          ajustar.mutate({ n_item: item.n_item, destinacao: f.destinacao || null, tratamento: f.tratamento, regra_id: a?.regra_id ?? null,
            mva: num(f.mva), aliquota_interna: num(f.aliquota), mesmo_ncm: f.mesmo }, { onSuccess: fechar });
        }}>
          <Campo rotulo="Destinação deste item" ajuda="Vazio: a destinação do manifesto da nota.">
            {(p) => <Select {...p} value={f.destinacao} onChange={(e) => setF({ ...f, destinacao: e.target.value })}>
              <option value="">A da nota</option>{c.destinacoes.map((d) => <option key={d.id} value={d.id}>{d.rotulo}</option>)}</Select>}
          </Campo>
          <Campo rotulo="Tributação">
            {(p) => <Select {...p} value={f.tratamento} onChange={(e) => setF({ ...f, tratamento: e.target.value })}>
              {c.tratamentos.map((t) => <option key={t.id} value={t.id}>{t.rotulo}</option>)}</Select>}
          </Campo>
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo rotulo="MVA (%)" ajuda="Vazio: a da tabela do DF.">
              {(p) => <Input {...p} inputMode="decimal" value={f.mva} onChange={(e) => setF({ ...f, mva: e.target.value })} />}
            </Campo>
            <Campo rotulo="Alíquota interna (%)" ajuda="Vazio: a do NCM.">
              {(p) => <Input {...p} inputMode="decimal" value={f.aliquota} onChange={(e) => setF({ ...f, aliquota: e.target.value })} />}
            </Campo>
          </div>
          {iguais > 1 && (
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.mesmo} onChange={(e) => setF({ ...f, mesmo: e.target.checked })} />
              <span>Aplicar aos {iguais} itens desta nota com o NCM {item.ncm}<span className="block text-texto-2">Depois, cada item ainda pode ser ajustado sozinho.</span></span>
            </label>
          )}
          <div className="flex flex-wrap justify-end gap-2 pt-2">
            {a && <Button type="button" variante="fantasma" disabled={desfazer.isPending} onClick={() => desfazer.mutate(item.n_item, { onSuccess: fechar })}><RotateCcw aria-hidden />Voltar ao automático</Button>}
            <Button type="button" onClick={fechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={ajustar.isPending}>{ajustar.isPending && <Loader2 className="animate-spin" aria-hidden />}Salvar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Guias({ empresaId, d, portal }: { empresaId: number; d: NonNullable<ReturnType<typeof useNotasIcms>["data"]>; portal: string }) {
  const registrar = useRegistrarGuia(empresaId);
  const apagar = useApagarGuia();
  if (!d.guias.length && !d.emitidas.length) return null;
  return (
    <section>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold">Guias (DAR) de {nomeMes(d.mes)}</h2>
        <Button asChild tamanho="pequeno"><a href={portal} target="_blank" rel="noreferrer"><ExternalLink aria-hidden />Portal do DAR</a></Button>
      </div>
      <p className="mb-3 text-sm text-texto-2">O DAR é emitido por você no portal da Receita do DF. Copie o código, o valor e a observação, e marque a guia como emitida.</p>
      <ul className="grid gap-3 lg:grid-cols-2">
        {d.guias.map((g: Guia) => (
          <li key={g.id} className="rounded-2xl border border-borda bg-superficie p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-bold">{g.titulo}</p>
                <p className="text-xs text-texto-2">{g.prazo}</p>
              </div>
              <p className="font-num shrink-0 text-lg font-bold">{moeda(g.valor)}</p>
            </div>
            <dl className="mt-3 space-y-1.5 text-sm">
              <div className="flex flex-wrap items-center gap-x-2"><dt className="text-texto-2">Código da receita:</dt><dd className="font-num">{g.codigo ?? "—"} {g.codigo && <Copiar texto={g.codigo} />}</dd></div>
              <div className="flex flex-wrap items-center gap-x-2"><dt className="text-texto-2">Observação:</dt><dd className="min-w-0 [overflow-wrap:anywhere]">{g.observacao} <Copiar texto={g.observacao} /></dd></div>
            </dl>
            {g.tipo === "antecipacao" && <p className="mt-2 text-xs text-rejeitada">Confira o código e o prazo no regime de antecipação da empresa antes de emitir.</p>}
            <Button className="mt-3" tamanho="pequeno" variante="primario" disabled={registrar.isPending} onClick={() => registrar.mutate(g)}>
              <BadgeCheck aria-hidden />Marcar como emitida
            </Button>
          </li>
        ))}
      </ul>
      {d.emitidas.length > 0 && (
        <div className="mt-5">
          <h3 className="mb-2 text-sm font-bold">Já emitidas</h3>
          <ul className="divide-y divide-borda rounded-2xl border border-borda bg-superficie">
            {d.emitidas.map((g) => (
              <li key={g.id} className="flex items-center gap-3 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1">{TIPO_GUIA[g.tipo] ?? g.tipo} · {g.itens} {g.itens === 1 ? "item" : "itens"}</span>
                <span className="font-num">{moeda(g.valor)}</span>
                <Button tamanho="icone" variante="fantasma" className="size-9" aria-label="Apagar o registro da guia" disabled={apagar.isPending} onClick={() => apagar.mutate(g.id)}><Trash2 aria-hidden /></Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
