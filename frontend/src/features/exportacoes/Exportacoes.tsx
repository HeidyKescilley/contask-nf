import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, FileArchive, FileSpreadsheet, FileText, Loader2, Lock, PackageOpen, ReceiptText } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Segmentado } from "@/components/ui/abas";
import { Aviso, Input, estiloCampo, estiloSelect } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { AvisosCaptura } from "@/features/issnet/AvisosCaptura";
import { api } from "@/lib/api";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import { CONTRATE, useTesteGratis } from "@/lib/sessao";
import { AreaImportacao } from "@/features/notas/ImportarXml";
import { moeda, periodo } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { TabelaExportacoes, type ItemHistorico } from "./Historico";

type Documento = "nfe" | "nfse";
interface Filtros {
  documento: Documento;
  por_destinacao: boolean;
  tipo: "prestados" | "tomados" | "ambos";
  inicio: string;
  fim: string;
  campo_data: "competencia" | "emissao";
  status: "todas" | "autorizada" | "cancelada" | "rejeitada";
  relatorio: "xlsx" | "pdf";
  incluir_xml: boolean;
  incluir_eventos: boolean;
  incluir_pdf: boolean;
  incluir_nfe: boolean;
  escopo: "empresa" | "todas" | "selecionadas";
}
interface Previa {
  total: number; nfe?: number; prestadas: number; tomadas: number; eventos: number; arquivos_xml: number; arquivos_pdf: number;
  por_status: Record<"autorizada" | "cancelada" | "rejeitada", { quantidade: number; valor: number }>;
  empresas?: { id: number; cnpj: string; nome: string; pasta: string; total: number; nfe?: number; arquivos_xml: number; valor_autorizado: number }[];
  empresas_com_notas?: number;
  destinacoes?: Record<string, number>;
}

const PADRAO = (documento: Documento): Filtros => {
  const [ini, fim] = periodo("mes_passado");
  return {
    documento, por_destinacao: documento === "nfe", tipo: documento === "nfe" ? "tomados" : "ambos", inicio: ini, fim,
    campo_data: documento === "nfe" ? "emissao" : "competencia", status: "autorizada", relatorio: "xlsx", incluir_xml: true,
    incluir_eventos: false, incluir_pdf: false, incluir_nfe: false, escopo: "empresa",
  };
};

const TIPOS: { id: Documento; titulo: string; texto: string; icone: typeof FileText }[] = [
  { id: "nfe", titulo: "NF-e", texto: "Notas de entrada (produtos), com uma pasta por destinação: revenda, uso e consumo e as outras.", icone: PackageOpen },
  { id: "nfse", titulo: "NFS-e", texto: "Notas de serviço prestadas e tomadas, com os PDFs, os eventos e o relatório.", icone: ReceiptText },
];

/** Dias do período, contando o primeiro e o último (null sem as duas datas). */
function diasDoPeriodo(f: Filtros): number | null {
  if (!f.inicio || !f.fim) return null;
  return Math.round((Date.parse(f.fim) - Date.parse(f.inicio)) / 86_400_000) + 1;
}

function corpo(f: Filtros) {
  return JSON.stringify({ ...f, inicio: f.inicio || null, fim: f.fim || null });
}

function Grupo({ rotulo, children, ajuda }: { rotulo: string; children: ReactNode; ajuda?: ReactNode }) {
  return (
    <div role="group" aria-label={rotulo} className="space-y-2 border-b border-borda py-4 first:pt-0 last:border-0 last:pb-0">
      <p className="text-sm font-medium" aria-hidden>{rotulo}</p>
      {children}
      {ajuda && <p className="text-xs text-texto-2">{ajuda}</p>}
    </div>
  );
}

function Opcoes<T extends string>({ valor, opcoes, aoMudar, nome }: { valor: T; opcoes: { id: T; rotulo: string; icone?: typeof FileText }[]; aoMudar: (v: T) => void; nome: string }) {
  return (
    <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={nome}>
      {opcoes.map((o) => (
        <button key={o.id} type="button" role="radio" aria-checked={valor === o.id} onClick={() => aoMudar(o.id)}
          className={cn("inline-flex h-9 items-center gap-2 rounded-xl border px-3 text-sm transition-colors duration-150",
            valor === o.id ? "border-destaque bg-destaque-suave font-medium text-destaque" : "border-borda bg-superficie hover:border-borda-forte")}>
          {o.icone && <o.icone className="size-4" aria-hidden />} {o.rotulo}
        </button>
      ))}
    </div>
  );
}

export function Exportacoes() {
  const { empresa, empresas, carregando } = useEmpresaSelecionada();
  const teste = useTesteGratis();
  const [doc, setDoc] = useState<Documento | null>(null);
  const [f, setF] = useState<Filtros>(() => PADRAO("nfse"));
  const [verEmpresas, setVerEmpresas] = useState(false);
  const ativas = empresas.filter((e) => e.ativa).length;
  const [fDeb, setFDeb] = useState(f);
  const qc = useQueryClient();
  useEffect(() => { const t = setTimeout(() => setFDeb(f), 250); return () => clearTimeout(t); }, [f]);
  const set = <K extends keyof Filtros>(k: K, v: Filtros[K]) => setF((x) => ({ ...x, [k]: v }));

  const previa = useQuery({
    queryKey: ["exportacoes", "previa", empresa?.id, corpo(fDeb)],
    queryFn: () => api<Previa>(`/api/empresas/${empresa!.id}/exportacoes/previa`, { method: "POST", body: corpo(fDeb) }),
    enabled: !!empresa && !!doc, placeholderData: keepPreviousData, retry: false,
  });
  const [params, setParams] = useSearchParams();
  const abaHistorico = params.get("historico") === "gerais" ? "gerais" : "empresa";
  const trocarAba = (a: string) => setParams((x) => { const n = new URLSearchParams(x); a === "gerais" ? n.set("historico", "gerais") : n.delete("historico"); return n; }, { replace: true });
  const emAndamento = (d?: ItemHistorico[]) => (d?.some((x) => x.status === "fila" || x.status === "gerando") ? 1500 : false);
  const historico = useQuery({
    queryKey: ["exportacoes", "historico", empresa?.id],
    queryFn: () => api<ItemHistorico[]>(`/api/empresas/${empresa!.id}/exportacoes`),
    enabled: !!empresa && abaHistorico === "empresa",
    refetchInterval: (q) => emAndamento(q.state.data),
  });
  const gerais = useQuery({
    queryKey: ["exportacoes", "historico", "escritorio"],
    queryFn: () => api<ItemHistorico[]>("/api/exportacoes"),
    enabled: abaHistorico === "gerais",
    refetchInterval: (q) => emAndamento(q.state.data),
  });
  const gerar = useMutation({
    mutationFn: () => api<ItemHistorico>(`/api/empresas/${empresa!.id}/exportacoes`, { method: "POST", body: corpo(f) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["exportacoes", "historico"] }); qc.invalidateQueries({ queryKey: ["uso"] });
      trocarAba(f.escopo === "empresa" ? "empresa" : "gerais");
      setDoc(null);
      toast.success(f.escopo === "empresa" ? "Exportação na fila. O download aparece no histórico ao terminar."
        : "Exportação na fila. Ela fica no histórico, na aba Gerais.");
    },
    onError: (e) => toast.error((e as Error).message),
  });

  const DESCRICAO = "Exporte os XMLs em ZIP, com relatório em PDF ou XLSX, e importe XMLs de NF-e e NFS-e.";
  if (carregando || teste.carregando) return <><Cabecalho titulo="Exportações" /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo="Exportações" descricao={DESCRICAO} /><EstadoSemEmpresa icone={FileArchive} /></>;
  const escolher = (d: Documento) => {
    setDoc(d);
    setF((x) => ({ ...PADRAO(d), inicio: x.inicio, fim: x.fim, escopo: x.escopo, relatorio: x.relatorio }));
  };
  const nfe = f.documento === "nfe";

  const p = doc ? previa.data : undefined;
  const qtd = p ? (nfe ? p.nfe ?? 0 : p.total) : 0;
  const atalhoAtivo = (["mes", "mes_passado", "trimestre", "ano"] as const).find((a) => { const [i, fi] = periodo(a); return i === f.inicio && fi === f.fim; });
  const desatualizada = corpo(f) !== corpo(fDeb) || previa.isFetching;
  const maxDias = teste.emTeste ? teste.maxDiasExportacao ?? 30 : null;
  const dias = diasDoPeriodo(f);
  const semExportacao = teste.emTeste && teste.exportacoesRestantes === 0;
  const foraDoPeriodo = maxDias !== null && (dias === null || dias > maxDias);

  return (
    <>
      <Cabecalho titulo="Exportações" descricao={DESCRICAO} />
      <AvisosCaptura className="mb-5" />
      <div className="mb-6"><AreaImportacao /></div>
      {teste.emTeste && (
        <div className="mb-5">
          <Aviso tom={semExportacao ? "alerta" : "info"}>
            {semExportacao
              ? <><Lock className="mr-1 inline size-4 align-[-3px]" aria-hidden />A exportação do teste grátis já foi usada. <strong>{CONTRATE}</strong></>
              : <><strong>Teste grátis:</strong> você pode fazer 1 exportação, de um período de até {maxDias} dias. {CONTRATE}</>}
          </Aviso>
        </div>
      )}
      <section aria-labelledby="titulo-nova" className="mb-8">
        <h2 id="titulo-nova" className="mb-2 text-sm font-bold">Nova exportação</h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {TIPOS.map((t) => (
            <button key={t.id} type="button" onClick={() => escolher(t.id)} aria-haspopup="dialog"
              className="toque flex items-start gap-3 rounded-2xl border border-borda bg-superficie p-4 text-left shadow-1 transition-colors hover:border-borda-forte">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-destaque-suave text-destaque">
                <t.icone className="size-5" aria-hidden />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-base font-bold">{t.titulo}</span>
                <span className="mt-0.5 block text-sm text-texto-2">{t.texto}</span>
              </span>
              <ChevronRight className="mt-2.5 size-4 shrink-0 text-texto-2" aria-hidden />
            </button>
          ))}
        </div>

      </section>

      <Dialog open={doc !== null} onOpenChange={(o) => { if (!o && !gerar.isPending) setDoc(null); }}>
        <DialogContent largo titulo={`Exportar ${nfe ? "NF-e" : "NFS-e"}`}
          descricao={nfe ? "XMLs das NF-e de entrada e de saída importadas em ZIP, com relatório." : "XMLs das NFS-e prestadas e tomadas em ZIP, com relatório."}>
        {doc && (
        <form id="form-exportacao" onSubmit={(e) => { e.preventDefault(); gerar.mutate(); }}>
          <Grupo rotulo="Empresas" ajuda={nfe
            ? (f.escopo === "todas"
              ? "Um único ZIP: tomados/NF-e (entradas) e prestados/NF-e (saídas), com uma pasta por empresa (número-nome, ex.: 1001-Contelb). Fica na aba Gerais do histórico."
              : "Pastas: tomados/NF-e (entradas) e prestados/NF-e (saídas), com a pasta da empresa (número-nome, ex.: 1001-Contelb).")
            : f.escopo === "todas"
              ? "Um único ZIP: prestados e tomados, dentro deles NFS-e e uma pasta por empresa (número-nome, ex.: 1001-Contelb). Os relatórios ficam em relatorios/ e o resumo geral na raiz. Fica na aba Gerais do histórico."
              : "Pastas: prestados e tomados, depois NFS-e e a pasta da empresa (número-nome, ex.: 1001-Contelb)."}>
            <Opcoes nome="Empresas" valor={f.escopo} aoMudar={(v) => set("escopo", v)}
              opcoes={[{ id: "empresa", rotulo: `Só ${nomeExibicao(empresa)}` }, { id: "todas", rotulo: `Todas as empresas (${ativas} ${ativas === 1 ? "ativa" : "ativas"})` }]} />
          </Grupo>
          {nfe && (
            <Grupo rotulo="Notas" ajuda="Saídas: as NF-e que a empresa emitiu em outro sistema e foram enviadas por XML.">
              <Opcoes nome="Notas" valor={f.tipo} aoMudar={(v) => set("tipo", v)}
                opcoes={[{ id: "tomados", rotulo: "Entradas" }, { id: "prestados", rotulo: "Saídas" }, { id: "ambos", rotulo: "Entradas e saídas" }]} />
            </Grupo>
          )}
          {nfe && f.tipo !== "prestados" && (
            <Grupo rotulo="Pastas" ajuda="A destinação vem do manifesto de cada nota (NF-e de entrada: marque as notas e indique a destinação). Nota sem destinação vai para a pasta Sem destinação.">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.por_destinacao} onChange={(e) => set("por_destinacao", e.target.checked)} className="size-4 accent-[var(--destaque)]" /> Separar por destinação (Revenda, Uso e consumo, Ativo imobilizado…)</label>
            </Grupo>
          )}
          {!nfe && <Grupo rotulo="Tipo">
            <Opcoes nome="Tipo" valor={f.tipo} aoMudar={(v) => set("tipo", v)}
              opcoes={[{ id: "prestados", rotulo: "Prestados (saídas)" }, { id: "tomados", rotulo: "Tomados (entradas)" }, { id: "ambos", rotulo: "Ambos" }]} />
          </Grupo>}
          <Grupo rotulo="Período" ajuda={maxDias !== null
            ? (foraDoPeriodo ? <span className="text-cancelada">No teste grátis, escolha um período de até {maxDias} dias, com data inicial e final.</span> : `Até ${maxDias} dias no teste grátis.`)
            : !f.inicio && !f.fim ? "Sem período: exporta todas as notas." : undefined}>
            <div className="flex flex-wrap items-center gap-2">
              {nfe ? <span className="text-sm text-texto-2">Emissão</span> : (
                <select value={f.campo_data} onChange={(e) => set("campo_data", e.target.value as Filtros["campo_data"])} aria-label="Data usada no período"
                  className={cn(estiloCampo, estiloSelect, "w-auto")}>
                  <option value="competencia">Competência</option><option value="emissao">Emissão</option>
                </select>
              )}
              <Input type="date" value={f.inicio} onChange={(e) => set("inicio", e.target.value)} className="w-[150px]" aria-label="Início" />
              <span className="text-texto-2">a</span>
              <Input type="date" value={f.fim} onChange={(e) => set("fim", e.target.value)} className="w-[150px]" aria-label="Fim" />
            </div>
            <div className="flex flex-wrap gap-1">
              {([["mes", "Este mês"], ["mes_passado", "Mês passado"], ["trimestre", "Trimestre"], ["ano", "Ano"]] as const)
                .filter(([id]) => maxDias === null || id === "mes" || id === "mes_passado").map(([id, rot]) => (
                <button key={id} type="button" aria-pressed={atalhoAtivo === id} onClick={() => { const [i, fi] = periodo(id); setF((x) => ({ ...x, inicio: i, fim: fi })); }}
                  className={cn("toque h-7 rounded-lg px-2 text-[13px]", atalhoAtivo === id ? "bg-destaque-suave font-medium text-destaque" : "text-texto-2 hover:bg-superficie-2 hover:text-texto")}>{rot}</button>
              ))}
              {maxDias === null && <button type="button" onClick={() => setF((x) => ({ ...x, inicio: "", fim: "" }))} className="toque h-7 rounded-lg px-2 text-[13px] text-texto-2 hover:bg-superficie-2 hover:text-texto">Tudo</button>}
            </div>
          </Grupo>
          <Grupo rotulo="Status">
            <Opcoes nome="Status" valor={f.status} aoMudar={(v) => set("status", v)}
              opcoes={[{ id: "autorizada", rotulo: "Autorizadas" }, { id: "todas", rotulo: "Todas" }, { id: "cancelada", rotulo: "Canceladas" },
                ...(nfe ? [] : [{ id: "rejeitada" as const, rotulo: "Rejeitadas" }])]} />
            {f.status === "todas" && (
              <Aviso>"Todas" inclui notas <strong>canceladas e rejeitadas</strong>. Alguns sistemas importam o XML sem saber do cancelamento; prefira "Autorizadas" para importação.</Aviso>
            )}
          </Grupo>
          <Grupo rotulo="Relatório">
            <Opcoes nome="Relatório" valor={f.relatorio} aoMudar={(v) => set("relatorio", v)}
              opcoes={[{ id: "xlsx", rotulo: "Planilha XLSX", icone: FileSpreadsheet }, { id: "pdf", rotulo: "PDF", icone: FileText }]} />
          </Grupo>
          {!nfe && <Grupo rotulo="Conteúdo do ZIP">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.incluir_xml} onChange={(e) => set("incluir_xml", e.target.checked)} className="size-4 accent-[var(--destaque)]" /> XMLs das notas</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.incluir_pdf} disabled={teste.emTeste} onChange={(e) => set("incluir_pdf", e.target.checked)} className="size-4 accent-[var(--destaque)] disabled:opacity-50" /> PDFs das notas (DANFSe){teste.emTeste && <span className="text-xs text-texto-2"> · só no plano contratado</span>}</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.incluir_eventos} onChange={(e) => set("incluir_eventos", e.target.checked)} className="size-4 accent-[var(--destaque)]" /> XMLs dos eventos (cancelamentos, manifestações…)</label>
          </Grupo>}

          <div className="mt-4 rounded-xl bg-fundo p-4" aria-live="polite">
            {previa.isError ? (
              <p className="text-sm text-cancelada">{(previa.error as Error).message}</p>
            ) : !p ? (
              <Esqueleto className="h-10 w-full" />
            ) : (
              <div className={cn("transition-opacity duration-150", desatualizada && "opacity-60")}>
                {nfe ? (<>
                  <div className="text-sm"><span className="font-num text-lg font-bold tabular-nums">{qtd.toLocaleString("pt-BR")}</span> NF-e de entrada</div>
                  {qtd > 0 && p.destinacoes && (
                    <ul className="mt-2 flex flex-wrap gap-1.5 text-xs">
                      {Object.entries(p.destinacoes).map(([d, q]) => (
                        <li key={d} className="rounded-lg border border-borda bg-superficie px-2 py-1">{d} <span className="font-num font-bold tabular-nums">{q.toLocaleString("pt-BR")}</span></li>
                      ))}
                    </ul>
                  )}
                </>) : (<>
                <div className="text-sm">
                  <span className="font-num text-lg font-bold tabular-nums">{p.total.toLocaleString("pt-BR")}</span> nota{p.total === 1 ? "" : "s"}
                  {f.tipo === "ambos" && <span className="text-texto-2">: {p.prestadas} prestada{p.prestadas === 1 ? "" : "s"} e {p.tomadas} tomada{p.tomadas === 1 ? "" : "s"}</span>}
                  {!!p.nfe && <span className="text-texto-2"> + {p.nfe.toLocaleString("pt-BR")} NF-e de entrada</span>}
                </div>
                <div className="mt-1 text-xs text-texto-2">
                  {p.arquivos_xml.toLocaleString("pt-BR")} arquivo(s) XML{f.incluir_eventos && ` (${p.eventos} de eventos)`}{f.incluir_pdf && ` + ${p.arquivos_pdf.toLocaleString("pt-BR")} PDF(s)`} + relatório {f.relatorio.toUpperCase()}
                  {p.por_status.autorizada.quantidade > 0 && <> · {moeda(p.por_status.autorizada.valor)} autorizado</>}
                  {p.por_status.cancelada.quantidade > 0 && <> · {p.por_status.cancelada.quantidade} cancelada(s)</>}
                  {p.por_status.rejeitada.quantidade > 0 && <> · {p.por_status.rejeitada.quantidade} rejeitada(s)</>}
                </div>
                </>)}
                {p.empresas && (
                  <div className="mt-2 text-xs">
                    <button type="button" onClick={() => setVerEmpresas((v) => !v)} aria-expanded={verEmpresas} className="font-medium text-destaque hover:underline">
                      {p.empresas_com_notas} de {p.empresas.length} empresa(s) com notas · {verEmpresas ? "ocultar" : "ver por empresa"}
                    </button>
                    {verEmpresas && (
                      <ul className="mt-2 max-h-56 space-y-1 overflow-auto rounded-lg border border-borda bg-superficie p-2">
                        {p.empresas.map((e) => (
                          <li key={e.id} className={cn("flex items-center justify-between gap-3", (nfe ? e.nfe : e.total) === 0 && "text-texto-2")}>
                            <span className="truncate font-num text-[11px]" title={e.pasta}>{(nfe ? e.nfe : e.total) ? `${e.pasta}/` : `${e.nome} (sem notas: sem pasta)`}</span>
                            <span className="shrink-0 font-num tabular-nums">{(nfe ? e.nfe ?? 0 : e.total).toLocaleString("pt-BR")}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
          <Button type="submit" variante="primario" className="mt-4 w-full" disabled={gerar.isPending || !p || qtd === 0 || previa.isError || semExportacao || foraDoPeriodo}>
            {gerar.isPending ? <Loader2 className="animate-spin" /> : semExportacao ? <Lock /> : <FileArchive />}{" "}
            {semExportacao ? "Exportação do teste já usada" : p && qtd === 0 ? "Nenhuma nota para exportar" : `Gerar exportação de ${nfe ? "NF-e" : "NFS-e"}`}
          </Button>
        </form>
        )}
        </DialogContent>
      </Dialog>

      <section aria-labelledby="titulo-historico">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 id="titulo-historico" className="text-sm font-bold">Histórico</h2>
          <Segmentado rotulo="Histórico de exportações" valor={abaHistorico} aoTrocar={trocarAba}
            itens={[{ id: "empresa", rotulo: nomeExibicao(empresa) }, { id: "gerais", rotulo: "Gerais (várias empresas)" }]} />
        </div>
        {abaHistorico === "empresa" ? (
          <TabelaExportacoes itens={historico.data} carregando={historico.isLoading} erro={historico.error as Error | null}
            tentarDeNovo={() => historico.refetch()} vazio="Nenhuma exportação desta empresa ainda. Escolha NF-e ou NFS-e acima para pedir a primeira." />
        ) : (
          <TabelaExportacoes itens={gerais.data} carregando={gerais.isLoading} erro={gerais.error as Error | null} doEscritorio
            tentarDeNovo={() => gerais.refetch()} vazio="Nenhuma exportação de várias empresas ainda. Escolha NF-e ou NFS-e acima e marque Todas as empresas." />
        )}
      </section>
    </>
  );
}
