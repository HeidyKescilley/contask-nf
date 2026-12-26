import {
  AlertTriangle, BadgeCheck, Calculator, ChevronLeft, ChevronRight, CircleDashed, ClipboardCheck, ExternalLink, Landmark,
  Loader2, PackageOpen, Pencil, RotateCcw, Settings2, Trash2, Truck,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Copiar } from "@/components/Copiar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { deslocarMes, formatarData, formatarDoc, mesAtual, nomeMes } from "@/lib/formato";
import {
  useAjustarItem, useApagarGuia, useConfigIcms, useDesfazerAjuste, useDetalheIcms, useManifesto, useNotasIcms,
  useRegistrarGuia, useSalvarConfigIcms, type ConfigIcms, type Decisao, type Guia, type ItemIcms, type NotaIcms, type Opcao,
} from "@/lib/icms";
import { dataXml, moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasEntradas } from "./AbasEntradas";

const TITULO = "DIFAL, ST e antecipação";
const DESCRICAO = "ICMS a recolher na entrada das mercadorias, item a item, a partir do manifesto de cada nota.";

const TIPO_GUIA: Record<string, string> = { st: "ICMS-ST", fcp: "FCP ICMS-ST", difal: "ICMS DIFAL", fcp_difal: "FCP DIFAL", antecipacao: "ICMS antecipação" };
const rotulo = (lista: Opcao[] | undefined, id: string | null | undefined) => lista?.find((o) => o.id === id)?.rotulo ?? "—";

export function IcmsEntradas() {
  const { empresa, carregando } = useEmpresaSelecionada();
  const config = useConfigIcms(empresa?.id);
  const [mes, setMes] = useState(mesAtual());
  const lista = useNotasIcms(empresa?.id, mes, !!config.data?.liberado);
  const [ajustes, setAjustes] = useState(false);

  if (carregando) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo={TITULO} descricao={DESCRICAO} /><EstadoSemEmpresa icone={PackageOpen} /></>;

  const c = config.data;
  return (
    <>
      <Cabecalho titulo={TITULO} descricao={DESCRICAO}
        acoes={c && c.contribuinte !== null && <Button onClick={() => setAjustes(true)}><Settings2 aria-hidden />Ajustes do ICMS</Button>} />
      <AbasEntradas />
      {config.isLoading && <Esqueleto className="h-48 w-full" />}
      {config.isError && <EstadoErro mensagem={(config.error as Error).message} tentarDeNovo={() => config.refetch()} />}
      {c && c.contribuinte === null && <PerguntaContribuinte empresaId={empresa.id} c={c} />}
      {c && c.contribuinte !== null && !c.liberado && (
        <Aviso tom="info">
          <p className="font-medium">{c.motivo}</p>
          {c.contribuinte === false && <p className="mt-1">Se a empresa passou a ter inscrição estadual, mude em Ajustes do ICMS.</p>}
        </Aviso>
      )}
      {c?.liberado && (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center rounded-xl border border-borda bg-superficie p-1">
              <Button variante="fantasma" tamanho="icone" className="size-9" aria-label="Mês anterior" onClick={() => setMes(deslocarMes(mes, -1))}><ChevronLeft aria-hidden /></Button>
              <span className="min-w-36 px-2 text-center text-sm font-bold">{nomeMes(mes)}</span>
              <Button variante="fantasma" tamanho="icone" className="size-9" aria-label="Próximo mês" onClick={() => setMes(deslocarMes(mes, 1))}><ChevronRight aria-hidden /></Button>
            </div>
            <p className="text-xs text-texto-2">O mês é o da chegada da mercadoria (fato gerador). Sem manifesto, a nota aparece no mês da emissão.</p>
          </div>
          {lista.isLoading && <Esqueleto className="h-80 w-full" />}
          {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
          {lista.data && <Mes empresaId={empresa.id} c={c} d={lista.data} />}
        </>
      )}
      {c && <AjustesIcms aberto={ajustes} fechar={() => setAjustes(false)} empresaId={empresa.id} c={c} />}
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

function AjustesIcms({ aberto, fechar, empresaId, c }: { aberto: boolean; fechar: () => void; empresaId: number; c: ConfigIcms }) {
  const salvar = useSalvarConfigIcms(empresaId);
  const [f, setF] = useState(c);
  useEffect(() => { if (aberto) setF(c); }, [aberto, c]);
  const sim = (v: boolean | null) => (v === null ? "" : v ? "sim" : "nao");
  const valor = (v: string) => (v === "" ? null : v === "sim");
  return (
    <Dialog open={aberto} onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo="Ajustes do ICMS" descricao="Valem para todas as notas de entrada desta empresa.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); salvar.mutate(f, { onSuccess: fechar }); }}>
          <Campo rotulo="Contribuinte do ICMS" ajuda={c.sugestao_contribuinte.texto}>
            {(p) => <Select {...p} value={sim(f.contribuinte)} onChange={(e) => setF({ ...f, contribuinte: valor(e.target.value) })}>
              <option value="sim">Sim, tem inscrição estadual</option><option value="nao">Não</option></Select>}
          </Campo>
          <Campo rotulo="Simples Nacional" ajuda={c.simples_cadastro === null ? "O cadastro não diz." : `Pelo cadastro: ${c.simples_cadastro ? "optante" : "não optante"}.`}>
            {(p) => <Select {...p} value={sim(f.simples)} onChange={(e) => setF({ ...f, simples: valor(e.target.value) })}>
              <option value="">Usar o cadastro</option><option value="sim">Optante</option><option value="nao">Não optante</option></Select>}
          </Campo>
          <Campo rotulo="Destinação padrão das notas" ajuda="Sugerida no manifesto em lote. Vazio: a sugestão vem do CNAE de cada item.">
            {(p) => <Select {...p} value={f.destinacao_padrao ?? ""} onChange={(e) => setF({ ...f, destinacao_padrao: e.target.value || null })}>
              <option value="">Pelo CNAE</option>{c.destinacoes.map((d) => <option key={d.id} value={d.id}>{d.rotulo}</option>)}</Select>}
          </Campo>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.antecipacao} onChange={(e) => setF({ ...f, antecipacao: e.target.checked })} />
            <span><strong>Recolhe antecipação parcial</strong><span className="block text-texto-2">Compras para revenda de outra UF, fora da ST (RICMS-DF, art. 320). Marque só se a empresa está nesse regime.</span></span>
          </label>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.credenciada} onChange={(e) => setF({ ...f, credenciada: e.target.checked })} />
            <span><strong>Credenciada para pagar a ST depois</strong><span className="block text-texto-2">A guia da ST sai por quinzena da chegada, e não nota a nota.</span></span>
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

function Mes({ empresaId, c, d }: { empresaId: number; c: ConfigIcms; d: NonNullable<ReturnType<typeof useNotasIcms>["data"]> }) {
  const [marcadas, setMarcadas] = useState<number[]>([]);
  const [manifestar, setManifestar] = useState(false);
  const [aberta, setAberta] = useState<number | null>(null);
  useEffect(() => setMarcadas([]), [d.mes]);
  const r = d.resumo;
  const todas = d.notas.length > 0 && marcadas.length === d.notas.length;
  const sem = d.notas.filter((n) => !n.manifesto).map((n) => n.id);

  return (
    <>
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Total rotulo="ST a recolher" valor={moeda(r.st)} />
        <Total rotulo="DIFAL" valor={moeda(r.difal)} />
        <Total rotulo="Antecipação" valor={c.antecipacao ? moeda(r.antecipacao) : "Não se aplica"} />
        <Total rotulo="Para conferir" valor={`${r.conferir} ${r.conferir === 1 ? "item" : "itens"}`} alerta={r.conferir > 0} />
      </div>
      {r.sem_manifesto > 0 && (
        <div className="mb-4">
          <Aviso tom="alerta">
            <span className="font-medium">{r.sem_manifesto} {r.sem_manifesto === 1 ? "nota está" : "notas estão"} sem manifesto.</span>{" "}
            Sem a destinação e a data de chegada, o item não é calculado.{" "}
            <button type="button" className="font-medium underline" onClick={() => { setMarcadas(sem); setManifestar(true); }}>Manifestar todas</button>
          </Aviso>
        </div>
      )}
      {d.notas.length >= d.limite && <div className="mb-4"><Aviso tom="info">Mostrando as primeiras {d.limite} notas do mês.</Aviso></div>}

      {d.notas.length === 0 ? (
        <EstadoVazio icone={PackageOpen} titulo={`Nenhuma NF-e de entrada em ${nomeMes(d.mes)}`}>
          As notas capturadas da SEFAZ ou importadas por XML aparecem aqui.
        </EstadoVazio>
      ) : (
        <section className="mb-8 overflow-hidden rounded-2xl border border-borda bg-superficie">
          <div className="flex flex-wrap items-center gap-3 border-b border-borda px-4 py-3">
            <label className="flex min-h-9 items-center gap-2 text-sm font-medium">
              <input type="checkbox" className="size-4 accent-destaque" checked={todas}
                onChange={(e) => setMarcadas(e.target.checked ? d.notas.map((n) => n.id) : [])} />
              {marcadas.length ? `${marcadas.length} marcadas` : "Marcar todas"}
            </label>
            {marcadas.length > 0 && (
              <Button tamanho="pequeno" variante="primario" onClick={() => setManifestar(true)}><ClipboardCheck aria-hidden />Manifestar {marcadas.length}</Button>
            )}
          </div>
          <ul className="divide-y divide-borda">
            {d.notas.map((n) => (
              <LinhaNota key={n.id} n={n} c={c} marcada={marcadas.includes(n.id)}
                marcar={(v) => setMarcadas((m) => (v ? [...m, n.id] : m.filter((x) => x !== n.id)))} abrir={() => setAberta(n.id)} />
            ))}
          </ul>
        </section>
      )}

      <Guias empresaId={empresaId} d={d} portal={c.portal_dar} />
      <Manifestar aberto={manifestar} fechar={() => setManifestar(false)} empresaId={empresaId} c={c}
        notas={d.notas.filter((n) => marcadas.includes(n.id))} aoSalvar={() => setMarcadas([])} />
      <DetalheNota notaId={aberta} fechar={() => setAberta(null)} c={c} />
    </>
  );
}

function Total({ rotulo, valor, alerta }: { rotulo: string; valor: string; alerta?: boolean }) {
  return (
    <div className="rounded-2xl border border-borda bg-superficie p-4">
      <p className="text-xs font-medium text-texto-2">{rotulo}</p>
      <p className={cn("font-num mt-1 text-xl font-bold", alerta && "text-rejeitada")}>{valor}</p>
    </div>
  );
}

function LinhaNota({ n, c, marcada, marcar, abrir }: { n: NotaIcms; c: ConfigIcms; marcada: boolean; marcar: (v: boolean) => void; abrir: () => void }) {
  const t = n.totais;
  const recolher = t.st + t.difal + t.antecipacao;
  return (
    <li className="flex items-start gap-3 px-4 py-3">
      <input type="checkbox" aria-label={`Marcar a nota ${n.numero ?? ""}`} className="mt-1.5 size-4 shrink-0 accent-destaque" checked={marcada} onChange={(e) => marcar(e.target.checked)} />
      <button type="button" onClick={abrir} disabled={!n.completa} className="flex min-w-0 flex-1 flex-col gap-2 rounded-lg text-left sm:flex-row sm:items-center sm:gap-4 disabled:cursor-default">
        <div className="min-w-0 flex-1">
          <p className="font-medium [overflow-wrap:anywhere]">{n.emitente_nome ?? "Fornecedor"} <span className="text-texto-2">· NF {n.numero ?? "—"}</span></p>
          <p className="text-xs text-texto-2">
            {n.emitente_doc ? formatarDoc(n.emitente_doc) : ""}{n.emitente_uf ? ` · ${n.emitente_uf}` : ""} · emitida em {dataXml(n.data_emissao)}
            {n.manifesto && <> · chegou em {formatarData(n.manifesto.data_chegada)}</>}
          </p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {!n.completa ? <Selo tom="neutro" icone={CircleDashed}>Sem XML completo</Selo>
              : n.manifesto ? <Selo tom="ok" icone={BadgeCheck}>{rotulo(c.destinacoes, n.manifesto.destinacao)}</Selo>
                : <Selo tom="alerta" icone={AlertTriangle}>Sem manifesto</Selo>}
            {t.st_destacada > 0 && <Selo tom="destaque" icone={Truck}>ST na nota em {t.st_destacada} {t.st_destacada === 1 ? "item" : "itens"}</Selo>}
            {n.manifesto && t.conferir > 0 && <Selo tom="alerta" icone={AlertTriangle}>{t.conferir} para conferir</Selo>}
          </div>
        </div>
        <div className="shrink-0 sm:text-right">
          <p className="font-num text-sm">{moeda(n.valor_total)}</p>
          {n.manifesto && <p className="font-num text-xs text-texto-2">{recolher > 0 ? `${moeda(recolher)} a recolher` : "Nada a recolher"}</p>}
        </div>
      </button>
    </li>
  );
}

function Manifestar({ aberto, fechar, empresaId, c, notas, aoSalvar }: {
  aberto: boolean; fechar: () => void; empresaId: number; c: ConfigIcms; notas: NotaIcms[]; aoSalvar: () => void;
}) {
  const m = useManifesto(empresaId);
  const [destinacao, setDestinacao] = useState("");
  const [chegada, setChegada] = useState("");
  useEffect(() => {
    if (!aberto) return;
    const ja = notas.find((n) => n.manifesto)?.manifesto;
    setDestinacao(ja?.destinacao ?? c.destinacao_padrao ?? "");
    setChegada(notas.length === 1 ? notas[0].manifesto?.data_chegada ?? "" : "");
  }, [aberto]); // eslint-disable-line react-hooks/exhaustive-deps
  const ok = () => { aoSalvar(); fechar(); };
  const ids = notas.map((n) => n.id);
  return (
    <Dialog open={aberto} onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo={`Manifesto de ${notas.length} ${notas.length === 1 ? "nota" : "notas"}`}
        descricao="A destinação muda o cálculo de cada item. A data de chegada é o fato gerador e decide o mês da guia.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); m.mutate({ notas: ids, destinacao, data_chegada: chegada || null }, { onSuccess: ok }); }}>
          <Campo rotulo="Destinação da mercadoria" obrigatorio>
            {(p) => <Select {...p} required value={destinacao} onChange={(e) => setDestinacao(e.target.value)}>
              <option value="" disabled>Escolha</option>{c.destinacoes.map((d) => <option key={d.id} value={d.id}>{d.rotulo}</option>)}</Select>}
          </Campo>
          <Campo rotulo="Data de chegada" ajuda={notas.length > 1 ? "Vazio: mantém a chegada já marcada ou usa a emissão de cada nota." : "Vazio: a data de emissão da nota."}>
            {(p) => <Input {...p} type="date" value={chegada} onChange={(e) => setChegada(e.target.value)} />}
          </Campo>
          <p className="text-xs text-texto-2">Um item pode ter destinação própria depois, no detalhe da nota.</p>
          <div className="flex flex-wrap justify-end gap-2 pt-2">
            {notas.some((n) => n.manifesto) && (
              <Button type="button" variante="fantasma" disabled={m.isPending} onClick={() => m.mutate({ notas: ids, destinacao: null, data_chegada: null }, { onSuccess: ok })}>Tirar o manifesto</Button>
            )}
            <Button type="button" onClick={fechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={m.isPending || !destinacao}>{m.isPending && <Loader2 className="animate-spin" aria-hidden />}Salvar manifesto</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

const TOM: Record<Decisao["resposta"], "ok" | "alerta" | "neutro"> = { sim: "alerta", conferir: "alerta", nao: "neutro" };

function Resultado({ nome, d }: { nome: string; d: Decisao }) {
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-bold">{nome}</span>
        {d.resposta === "sim" ? <Selo tom="alerta" icone={Calculator}>Recolher {moeda(d.valor)}</Selo>
          : <Selo tom={TOM[d.resposta]} icone={d.resposta === "conferir" ? AlertTriangle : BadgeCheck}>{d.resposta === "conferir" ? "Conferir" : "Não"}</Selo>}
      </div>
      <p className="mt-1 text-xs leading-relaxed text-texto-2">{d.motivo}{d.fcp > 0 && ` (inclui FCP de ${moeda(d.fcp)})`}</p>
    </div>
  );
}

function DetalheNota({ notaId, fechar, c }: { notaId: number | null; fechar: () => void; c: ConfigIcms }) {
  const q = useDetalheIcms(notaId);
  const [editar, setEditar] = useState<ItemIcms | null>(null);
  const d = q.data;
  return (
    <Dialog open={notaId !== null} onOpenChange={(o) => !o && fechar()}>
      <DialogContent largo titulo={d ? `NF ${d.numero ?? "—"} · ${d.emitente_nome ?? ""}` : "Itens da nota"}
        descricao={d && <>{d.manifesto ? <>{rotulo(c.destinacoes, d.manifesto.destinacao)} · chegou em {formatarData(d.manifesto.data_chegada)}</> : "Sem manifesto: marque a destinação para calcular."}
          {d.fornecedor_simples && " · fornecedor do Simples"}</>}>
        {q.isLoading && <Esqueleto className="h-64 w-full" />}
        {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
        {d && (
          <ul className="space-y-3">
            {d.itens_detalhe.map((i) => (
              <li key={i.n_item} className="rounded-xl border border-borda p-3">
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium [overflow-wrap:anywhere]">{i.n_item}. {i.descricao}</p>
                    <p className="font-num mt-0.5 text-xs text-texto-2">NCM {i.ncm || "—"}{i.cest && ` · CEST ${i.cest}`} · CFOP {i.cfop} · CST {i.orig}{i.cst} · {moeda(i.valor_operacao)}</p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {i.st_na_nota.tipo === "destacada" && <Selo tom="destaque" icone={Truck}>ST destacada {moeda(i.st_na_nota.valor)}</Selo>}
                      {i.st_na_nota.tipo === "retida_antes" && <Selo tom="destaque" icone={Truck}>ST recolhida antes</Selo>}
                      {i.destinacao && <Selo tom="neutro" icone={ClipboardCheck}>{rotulo(c.destinacoes, i.destinacao)}{i.destinacao_origem === "item" && " (só este item)"}</Selo>}
                      {i.ajuste && i.ajuste.tratamento !== "auto" && <Selo tom="neutro" icone={Pencil}>{rotulo(c.tratamentos, i.ajuste.tratamento)}</Selo>}
                    </div>
                  </div>
                  <Button tamanho="pequeno" variante="fantasma" onClick={() => setEditar(i)} aria-label={`Ajustar o item ${i.n_item}`}><Pencil aria-hidden />Ajustar</Button>
                </div>
                {d.manifesto && (
                  <div className="mt-3 grid gap-3 border-t border-borda pt-3 sm:grid-cols-3">
                    <Resultado nome="ST" d={i.st} />
                    <Resultado nome="DIFAL" d={i.difal} />
                    {c.antecipacao && <Resultado nome="Antecipação" d={i.antecipacao} />}
                  </div>
                )}
                {i.regra && <p className="mt-2 text-xs text-texto-2">Tabela de ST do DF: item {i.regra.item}, linha {i.regra.linha} · {i.regra.descricao}</p>}
                {i.avisos.map((a) => <p key={a} className="mt-1 text-xs text-rejeitada">{a}</p>)}
              </li>
            ))}
          </ul>
        )}
        {d && editar && <AjustarItem nota={d.id} item={editar} itens={d.itens_detalhe} c={c} fechar={() => setEditar(null)} />}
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
