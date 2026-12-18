import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, CheckCircle2, FileUp, Layers, Loader2, Upload, X } from "lucide-react";
import { type DragEvent, useEffect, useRef, useState } from "react";
import { confirmar } from "@/components/confirmar";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { Nota, ORDEM_CERTIDAO, SeloCertidao, resultadoCertidao, rotuloCertidao, type ComCertidao } from "./certidao";

export interface Certidoes { limite: number; usadas: number; restantes: number; teste: boolean; ativa: boolean }
export interface ResumoLote {
  total: number; prontos: number; falhas: number; andamento: number; na_fila: number; checkups?: ComCertidao[];
  erros: { cnpj: string; nome: string | null; erro: string }[];
}
interface DasNotas {
  compradores: { cnpj: string; nome: string | null }[];
  fornecedores: {
    cnpj: string; nome: string | null; notas: number; valor: number; fila: "fila" | "fazendo" | null; gasta: boolean; importado: boolean;
    checkup: (ComCertidao & { id: number; nota: number | null; faixa: string | null }) | null;
  }[];
}
type Fornecedor = DasNotas["fornecedores"][number];

export const useDasNotas = (empresa: string | null, ligado = true) => useQuery({
  queryKey: ["reforma", "das-notas", empresa], enabled: ligado,
  queryFn: () => api<DasNotas>(`/api/reforma/fornecedores/das-notas${empresa ? `?empresa=${empresa}` : ""}`),
});

const n = (v: number) => v.toLocaleString("pt-BR");
const qtd = (v: number, um: string, muitos: string) => `${n(v)} ${v === 1 ? um : muitos}`;
const MAX_LOTE = 300;
const MB20 = 20 * 1024 * 1024;

/** A conta de certidões é por empresa: matriz e filiais usam a mesma. */
const certidoesDe = (lista: Fornecedor[]) => new Set(lista.filter((f) => f.gasta).map((f) => f.cnpj.slice(0, 8))).size;

// ------------------------------------------------------------------------------------------------ andamento do lote

export function PainelLote({ lote }: { lote: ResumoLote }) {
  const qc = useQueryClient();
  const parar = useMutation({
    mutationFn: () => api("/api/reforma/fornecedores/lote", { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reforma"] }),
  });
  const rodando = lote.andamento > 0;
  const feitos = lote.total - lote.andamento;
  const contagem = new Map<string, number>();
  lote.checkups?.forEach((c) => {
    const id = resultadoCertidao(c).id;
    contagem.set(id, (contagem.get(id) ?? 0) + 1);
  });
  return (
    <section className="mb-5 rounded-2xl border border-borda bg-superficie p-4" aria-label="Check-up em lote">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="flex min-w-0 flex-1 items-center gap-2 font-bold" role="status">
          {rodando ? <Loader2 className="size-5 shrink-0 animate-spin text-destaque" aria-hidden /> : <CheckCircle2 className="size-5 shrink-0 text-autorizada" aria-hidden />}
          {rodando ? `Check-up em lote: ${n(feitos)} de ${n(lote.total)}` : `Lote terminado: ${qtd(lote.prontos, "check-up pronto", "check-ups prontos")}`}
        </p>
        {rodando ? lote.na_fila > 0 && <Button tamanho="pequeno" onClick={() => parar.mutate()} disabled={parar.isPending}>Parar a fila</Button>
          : <Button tamanho="pequeno" variante="fantasma" onClick={() => parar.mutate()} disabled={parar.isPending}><X /> Fechar</Button>}
      </div>
      {rodando && (
        <div className="mt-3 h-2 overflow-hidden rounded-full bg-superficie-2" aria-hidden>
          <div className="h-full rounded-full bg-destaque transition-[width] duration-500" style={{ width: `${Math.max(3, (feitos / lote.total) * 100)}%` }} />
        </div>
      )}
      {contagem.size > 0 && (
        <p className="mt-3 text-sm">
          {ORDEM_CERTIDAO.filter((id) => contagem.has(id)).map((id) => `${rotuloCertidao(id)}: ${contagem.get(id)}`).join(" · ")}
        </p>
      )}
      {rodando && <p className="mt-2 text-sm text-texto-2">Cada certidão leva até 1 minuto na Receita, algumas ao mesmo tempo. Pode sair desta tela: o lote continua.</p>}
      {lote.falhas > 0 && (
        <details className="mt-3 text-sm" open={!rodando}>
          <summary className="cursor-pointer font-medium text-cancelada">{qtd(lote.falhas, "fornecedor não foi concluído", "fornecedores não foram concluídos")}</summary>
          <ul className="mt-2 max-h-48 space-y-1.5 overflow-y-auto">
            {lote.erros.map((e) => <li key={e.cnpj}><strong className="font-medium">{e.nome ?? formatarDoc(e.cnpj)}</strong> <span className="text-texto-2">{e.erro}</span></li>)}
          </ul>
        </details>
      )}
      {parar.isError && <div className="mt-3"><EstadoErro mensagem={(parar.error as Error).message} /></div>}
    </section>
  );
}

// ---------------------------------------------------------------------------------------------- fornecedores das notas

interface Envio { xmls: number; notas: number; repetidas: number; ignorados: number; novos: number; fornecedores: number; compradores: string[] }

/** Divide a seleção em envios de até 20 MB e 400 arquivos: dá para soltar a pasta inteira de XMLs. */
function partes(arquivos: File[]): File[][] {
  const r: File[][] = [];
  let atual: File[] = [], soma = 0;
  for (const f of arquivos) {
    if (atual.length && (soma + f.size > MB20 * 0.95 || atual.length >= 400)) { r.push(atual); atual = []; soma = 0; }
    atual.push(f); soma += f.size;
  }
  return atual.length ? [...r, atual] : r;
}

function ImportarXmls({ importados, compacto, empresa, nomeEmpresa }: { importados: number; compacto: boolean; empresa: string | null; nomeEmpresa: string | null }) {
  const qc = useQueryClient();
  const entrada = useRef<HTMLInputElement>(null);
  const [arrastando, setArrastando] = useState(false);
  const [passo, setPasso] = useState<{ de: number; total: number } | null>(null);
  const enviar = useMutation({
    mutationFn: async (arquivos: File[]) => {
      const aceitos = arquivos.filter((f) => /\.(xml|zip|rar)$/i.test(f.name));
      const grande = aceitos.find((f) => f.size > MB20);
      if (grande) throw new Error(`${grande.name} passa de 20 MB. Divida em partes menores.`);
      if (!aceitos.length) throw new Error("Envie arquivos XML, ZIP ou RAR.");
      const total: Envio = { xmls: 0, notas: 0, repetidas: 0, ignorados: 0, novos: 0, fornecedores: 0, compradores: [] };
      const lista = partes(aceitos);
      for (const [i, p] of lista.entries()) {
        setPasso({ de: i + 1, total: lista.length });
        const fd = new FormData();
        p.forEach((f) => fd.append("arquivos", f));
        const r = await api<Envio>("/api/reforma/fornecedores/das-notas/arquivos", { method: "POST", body: fd });
        (["xmls", "notas", "repetidas", "ignorados", "novos", "fornecedores"] as const).forEach((k) => { total[k] += r[k]; });
        total.compradores.push(...r.compradores);
      }
      return total;
    },
    onSettled: () => { setPasso(null); qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] }); },
  });
  const limpar = useMutation({
    mutationFn: () => api(`/api/reforma/fornecedores/das-notas${empresa ? `?empresa=${empresa}` : ""}`, { method: "DELETE" }),
    onSuccess: () => { enviar.reset(); qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] }); },
  });
  const tirar = async () => {
    if (await confirmar({ titulo: "Tirar os fornecedores importados?", mensagem: `Saem da lista os que vieram dos XMLs enviados aqui${empresa ? `, das compras de ${nomeEmpresa}` : ""}. Os check-ups já feitos continuam.`, acao: "Tirar", perigo: true })) limpar.mutate();
  };
  const receber = (l: FileList | null) => { if (l?.length && !enviar.isPending) enviar.mutate(Array.from(l)); };
  const soltar = (e: DragEvent) => { e.preventDefault(); setArrastando(false); receber(e.dataTransfer.files); };
  const d = enviar.data;
  return (
    <section onDragOver={(e) => { e.preventDefault(); setArrastando(true); }} onDragLeave={() => setArrastando(false)} onDrop={soltar}
      className={cn("rounded-2xl border border-dashed p-4 transition-colors", arrastando ? "border-destaque bg-destaque-suave" : "border-borda bg-superficie", !compacto && "py-8")}>
      <div className={cn("flex flex-col gap-3", compacto ? "sm:flex-row sm:items-center" : "items-center text-center")}>
        <FileUp className={cn("shrink-0 text-destaque", compacto ? "hidden size-6 sm:block" : "size-8")} aria-hidden />
        <div className={cn("min-w-0", compacto && "flex-1")}>
          <p className="font-bold">Importar fornecedores pelos XMLs de compra</p>
          <p className="mt-0.5 max-w-xl text-sm text-texto-2">
            NF-e e notas de serviço, em XML, ZIP ou RAR. Importar não usa certidão, e o XML não fica guardado.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variante={compacto ? "secundario" : "primario"} onClick={() => entrada.current?.click()} disabled={enviar.isPending}>
            {enviar.isPending ? <Loader2 className="animate-spin" /> : <Upload />}
            {enviar.isPending ? (passo && passo.total > 1 ? `Lendo parte ${passo.de} de ${passo.total}` : "Lendo as notas") : "Escolher arquivos"}
          </Button>
          {importados > 0 && !enviar.isPending && <Button variante="fantasma" onClick={tirar} disabled={limpar.isPending}>Tirar importados</Button>}
        </div>
        <input ref={entrada} type="file" multiple accept=".xml,.zip,.rar" className="hidden" aria-label="XMLs de compra"
          onChange={(e) => { receber(e.target.files); e.target.value = ""; }} />
      </div>
      {d && (
        <p className="mt-3 flex items-start gap-2 text-sm" role="status">
          <CheckCircle2 className={cn("mt-0.5 size-4 shrink-0", d.notas ? "text-autorizada" : "text-texto-2")} aria-hidden />
          <span>
            {d.notas ? `${qtd(d.notas, "nota de compra lida", "notas de compra lidas")}, ${qtd(d.novos, "fornecedor novo", "fornecedores novos")} na lista.`
              : "Nenhuma nota de compra nova nesses arquivos."}
            {empresa && d.compradores.some((c) => c !== empresa) && (d.compradores.includes(empresa)
              ? ` Há também compras de outras empresas: elas aparecem na empresa que comprou.`
              : ` As compras são de outra empresa, não de ${nomeEmpresa}: escolha a que comprou no seletor ou veja todas.`)}
            {d.repetidas > 0 && ` ${qtd(d.repetidas, "nota repetida", "notas repetidas")}.`}
            {d.ignorados > 0 && ` ${qtd(d.ignorados, "arquivo ficou", "arquivos ficaram")} de fora (cupom, devolução, pessoa física ou outro documento).`}
          </span>
        </p>
      )}
      {enviar.isError && <div className="mt-3"><EstadoErro mensagem={(enviar.error as Error).message} /></div>}
      {limpar.isError && <div className="mt-3"><EstadoErro mensagem={(limpar.error as Error).message} /></div>}
    </section>
  );
}

export function DasNotasLista({ checar, abrir, ocupado, certidoes, loteRodando, empresa, nomeEmpresa }: {
  empresa: string | null; nomeEmpresa: string | null;
  checar: (cnpj: string) => void; abrir: (id: number) => void; ocupado: boolean; certidoes?: Certidoes; loteRodando: boolean;
}) {
  const qc = useQueryClient();
  const [marcados, setMarcados] = useState<Set<string>>(new Set());
  const [mostrar, setMostrar] = useState(100);
  const r = useDasNotas(empresa);
  const lote = useMutation({
    mutationFn: (cnpjs: string[]) => api("/api/reforma/fornecedores/lote", { method: "POST", body: JSON.stringify({ cnpjs, empresa }) }),
    onSuccess: () => { setMarcados(new Set()); window.scrollTo({ top: 0, behavior: "smooth" }); },
    onSettled: () => qc.invalidateQueries({ queryKey: ["reforma"] }),
  });
  const todos = useRef<HTMLInputElement>(null);
  const lista = r.data?.fornecedores ?? [];
  // Com certidão recente não há o que refazer; na fila já está a caminho
  const livre = (f: Fornecedor) => !f.fila && !f.checkup?.cnd_consultando && (f.gasta || !f.checkup);
  const livres = lista.filter(livre);
  const escolhidos = livres.filter((f) => marcados.has(f.cnpj));
  const custo = certidoesDe(escolhidos);
  const restam = certidoes?.ativa ? certidoes.restantes : Infinity;
  const naoCabe = custo > restam || escolhidos.length > MAX_LOTE;
  useEffect(() => { if (todos.current) todos.current.indeterminate = escolhidos.length > 0 && escolhidos.length < livres.length; });
  if (r.isLoading) return <Esqueleto className="h-64" />;
  if (r.isError) return <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />;

  const marcar = (cnpj: string) => setMarcados((m) => { const x = new Set(m); if (!x.delete(cnpj)) x.add(cnpj); return x; });
  /** Os maiores em valor, até onde o plano alcança. */
  const marcarMaiores = () => {
    const x: Fornecedor[] = [];
    for (const f of livres) if (x.length < MAX_LOTE && certidoesDe([...x, f]) <= restam) x.push(f);
    setMarcados(new Set(x.map((f) => f.cnpj)));
  };
  const comecar = async () => {
    const ok = await confirmar({
      titulo: `Fazer o check-up de ${qtd(escolhidos.length, "fornecedor", "fornecedores")}?`,
      mensagem: !certidoes?.ativa ? "A emissão da certidão ainda não está ligada: os check-ups ficam sem nota."
        : `${custo ? `Usa ${custo === 1 ? "até 1 certidão" : `até ${n(custo)} certidões`}. Você tem ${n(certidoes.restantes)}.` : "Não usa certidão nova: a empresa já tem uma recente."} A certidão que não sair não é descontada.`,
      acao: "Começar",
    });
    if (ok) lote.mutate(escolhidos.map((f) => f.cnpj));
  };
  const caixa = (f: Fornecedor) => (
    <input type="checkbox" className="size-5 shrink-0 accent-destaque disabled:opacity-30" checked={marcados.has(f.cnpj) && livre(f)} disabled={!livre(f)}
      onChange={() => marcar(f.cnpj)} aria-label={`Selecionar ${f.nome ?? formatarDoc(f.cnpj)}`} title={livre(f) ? undefined : "A certidão deste fornecedor é recente ou já está a caminho"} />
  );
  const certidao = (f: Fornecedor) => f.checkup || f.fila ? <SeloCertidao c={f.checkup} fila={f.fila} detalhe /> : <SeloCertidao c={null} />;
  const acao = (f: Fornecedor) => f.checkup
    ? <button type="button" onClick={() => abrir(f.checkup!.id)} aria-label={`Abrir o check-up de ${f.nome ?? formatarDoc(f.cnpj)}`} className="inline-flex items-center rounded-lg hover:underline">
        <Nota nota={f.checkup.nota} faixa={f.checkup.faixa} consultando={f.checkup.cnd_consultando || f.fila === "fazendo"} />
      </button>
    : f.fila ? <span className="text-xs text-texto-2">{f.fila === "fila" ? "Na fila" : "Em andamento"}</span>
    : <Button tamanho="pequeno" onClick={() => checar(f.cnpj)} disabled={ocupado}><BadgeCheck /> Fazer check-up</Button>;
  const visiveis = lista.slice(0, mostrar);
  return (
    <div className="space-y-4">
      <ImportarXmls importados={lista.filter((f) => f.importado).length} compacto={lista.length > 0} empresa={empresa} nomeEmpresa={nomeEmpresa} />
      {lista.length === 0 ? empresa && (
        <p className="text-center text-sm text-texto-2">Ainda não há notas de compra de {nomeEmpresa} por aqui.</p>
      ) : (
        <>
          {livres.length > 0 && <div className="flex flex-col gap-3 rounded-2xl border border-borda bg-superficie p-3 sm:flex-row sm:items-center sm:px-4" data-lote>
            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-sm">
              <input ref={todos} type="checkbox" className="size-5 shrink-0 accent-destaque" checked={escolhidos.length === livres.length}
                onChange={() => setMarcados(escolhidos.length === livres.length ? new Set() : new Set(livres.map((f) => f.cnpj)))} />
              <span>
                {escolhidos.length ? <><strong>{qtd(escolhidos.length, "selecionado", "selecionados")}</strong>{certidoes?.ativa && <span className="text-texto-2"> · usa até {qtd(custo, "certidão", "certidões")} de {n(certidoes.restantes)}</span>}</>
                  : "Selecionar todos"}
              </span>
            </label>
            <div className="flex flex-wrap gap-2">
              {restam > 0 && certidoesDe(livres) > restam && <Button onClick={marcarMaiores}>Selecionar os maiores que cabem</Button>}
              <Button variante="primario" onClick={comecar} disabled={!escolhidos.length || naoCabe || lote.isPending}>
                {lote.isPending ? <Loader2 className="animate-spin" /> : <Layers />} {loteRodando ? "Incluir no lote" : "Check-up em lote"}
              </Button>
            </div>
          </div>}
          {naoCabe && (
            <p className="-mt-1 text-sm text-cancelada" role="alert">
              {escolhidos.length > MAX_LOTE ? `O lote vai até ${MAX_LOTE} fornecedores por vez.` : `A seleção precisa de ${qtd(custo, "certidão", "certidões")} e ${restam === 1 ? "resta 1" : `restam ${n(restam)}`}. Desmarque alguns ou mude de plano.`}
            </p>
          )}
          {lote.isError && <EstadoErro mensagem={(lote.error as Error).message} />}
          {/* No celular a tabela escondia o botão do check-up: vira lista */}
          <ul className="space-y-2 sm:hidden">
            {visiveis.map((f) => (
              <li key={f.cnpj} data-fornecedor className="rounded-2xl border border-borda bg-superficie p-4 text-sm">
                <div className="flex items-start gap-3">
                  {caixa(f)}
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{f.nome ?? "—"}</p>
                    <p className="text-xs text-texto-2">{formatarDoc(f.cnpj)} · {qtd(f.notas, "nota", "notas")} · <span className="font-num">{moeda(f.valor)}</span></p>
                  </div>
                </div>
                <div className="mt-3 flex items-center justify-between gap-3">{certidao(f)}{acao(f)}</div>
              </li>
            ))}
          </ul>
          <div className="hidden overflow-x-auto rounded-2xl border border-borda bg-superficie sm:block">
            <table className="w-full min-w-[760px] text-sm">
              <thead className="border-b border-borda text-left text-xs text-texto-2">
                <tr><th className="w-12 px-4 py-2.5"><span className="sr-only">Selecionar</span></th><th className="px-3 py-2.5 font-medium">Fornecedor</th>
                  <th className="px-3 py-2.5 text-right font-medium">Valor comprado</th><th className="px-3 py-2.5 font-medium">Certidão federal</th>
                  <th className="px-3 py-2.5 text-center font-medium">Nota</th></tr>
              </thead>
              <tbody>
                {visiveis.map((f) => (
                  <tr key={f.cnpj} data-fornecedor className={cn("border-b border-borda last:border-0", marcados.has(f.cnpj) && livre(f) && "bg-destaque-suave")}>
                    <td className="px-4 py-2.5">{caixa(f)}</td>
                    <td className="max-w-[260px] px-3 py-2.5"><p className="line-clamp-2 font-medium">{f.nome ?? "—"}</p><p className="text-xs text-texto-2">{formatarDoc(f.cnpj)}</p></td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right"><p className="font-num">{moeda(f.valor)}</p><p className="text-xs text-texto-2">{qtd(f.notas, "nota", "notas")}</p></td>
                    <td className="max-w-[240px] px-3 py-2.5">{certidao(f)}</td>
                    <td className="px-3 py-2.5 text-center">{acao(f)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {lista.length > mostrar && (
            <div className="flex justify-center"><Button onClick={() => setMostrar((m) => m + 200)}>Mostrar mais ({n(lista.length - mostrar)})</Button></div>
          )}
        </>
      )}
    </div>
  );
}
