import { FileCode2, Lightbulb, Loader2, Lock } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Copiar } from "@/components/Copiar";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Dica } from "@/components/ui/tooltip";
import { formatarDoc } from "@/lib/formato";
import { useManifestoNota, useSalvarManifestoNota, type Opcao } from "@/lib/icms";
import { dataXml, moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { ManifestacaoSefaz } from "./ManifestacaoSefaz";

const rotulo = (lista: Opcao[], id: string | null | undefined) => lista.find((o) => o.id === id)?.rotulo ?? "—";

/** Manifesto de uma nota, item a item: a sugestão do sistema ao lado da destinação que vale. */
export function ManifestoNota({ notaId, fechar, destinacoes }: { notaId: number | null; fechar: () => void; destinacoes: Opcao[] }) {
  const q = useManifestoNota(notaId);
  const d = q.data;
  return (
    <Dialog open={notaId !== null} onOpenChange={(o) => !o && fechar()}>
      <DialogContent amplo titulo={d ? `Manifesto da NF-e ${d.numero ?? "—"}` : "Manifesto"}
        descricao={d && <>{d.emitente_nome ?? "Fornecedor"}{d.emitente_doc && ` · ${formatarDoc(d.emitente_doc)}`} · {moeda(d.valor_total)}</>}>
        {q.isLoading && <Esqueleto className="h-72 w-full" />}
        {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
        {d && notaId !== null && <Formulario key={d.id} notaId={notaId} d={d} destinacoes={destinacoes} fechar={fechar} />}
      </DialogContent>
    </Dialog>
  );
}

function Formulario({ notaId, d, destinacoes, fechar }: {
  notaId: number; d: NonNullable<ReturnType<typeof useManifestoNota>["data"]>; destinacoes: Opcao[]; fechar: () => void;
}) {
  const salvar = useSalvarManifestoNota(notaId);
  const [chegada, setChegada] = useState(d.data_chegada ?? "");
  const [escolhas, setEscolhas] = useState<Record<number, string>>({});
  useEffect(() => setEscolhas(Object.fromEntries(d.itens.map((i) => [i.n_item, i.destinacao ?? ""]))), [d]);
  const faltam = d.itens.filter((i) => !escolhas[i.n_item]).length;
  const comSugestao = d.itens.filter((i) => i.sugestao && escolhas[i.n_item] !== i.sugestao).length;
  const todas = useMemo(() => {
    const v = new Set(Object.values(escolhas));
    return v.size === 1 ? [...v][0] : "";
  }, [escolhas]);
  const travada = d.analisada;
  const definir = (n: number, v: string) => setEscolhas((e) => ({ ...e, [n]: v }));

  return (
    <form className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      salvar.mutate({ data_chegada: chegada || null, itens: d.itens.map((i) => ({ n_item: i.n_item, destinacao: escolhas[i.n_item] })) },
        { onSuccess: fechar });
    }}>
      {travada && <Aviso tom="info"><Lock className="mr-1 inline size-4" aria-hidden />Esta nota já foi analisada no cálculo do ICMS. Cancele a análise para mudar o manifesto.</Aviso>}
      <div className="grid gap-3 rounded-xl border border-borda bg-superficie-2/50 p-3 text-sm sm:grid-cols-[1fr_auto]">
        <div className="min-w-0 space-y-1">
          <p className="flex min-w-0 items-center gap-1.5"><span className="shrink-0 text-texto-2">Chave:</span><Copiar texto={d.chave} className="min-w-0 truncate font-num text-xs" /></p>
          <p><span className="text-texto-2">Emissão:</span> {dataXml(d.data_emissao)} · <span className="text-texto-2">Origem:</span>{" "}
            <strong>{d.emitente_uf ?? "—"}</strong>{d.interna && <span className="text-texto-2"> (compra dentro do estado: sem ICMS na entrada)</span>}</p>
        </div>
        <div className="flex items-end gap-2">
          <Campo rotulo="Data de chegada" ajuda="Fato gerador: decide o mês da guia.">
            {(p) => <Input {...p} type="date" value={chegada} disabled={travada} onChange={(e) => setChegada(e.target.value)} />}
          </Campo>
          <Button asChild tamanho="pequeno" className="mb-6"><a href={`/api/entradas/${d.id}/xml`}><FileCode2 aria-hidden />XML</a></Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-texto-2">Se algum item for de uso e consumo, ativo ou outra destinação, marque na coluna Destinação.</p>
        {comSugestao > 0 && !travada && (
          <Button type="button" tamanho="pequeno" onClick={() => setEscolhas(Object.fromEntries(d.itens.map((i) => [i.n_item, i.sugestao || escolhas[i.n_item]])))}>
            <Lightbulb aria-hidden />Usar as sugestões
          </Button>
        )}
      </div>

      <div className="overflow-x-auto rounded-xl border border-borda">
        <table className="w-full min-w-[920px] text-sm">
          <thead className="border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
            <tr>
              <th className="px-3 py-2 font-medium">NCM</th>
              <th className="px-3 py-2 font-medium">CFOP</th>
              <th className="px-3 py-2 font-medium">Descrição</th>
              <th className="px-3 py-2 text-right font-medium">Valor</th>
              <th className="px-3 py-2 text-right font-medium">ICMS</th>
              <th className="px-3 py-2 text-right font-medium">IPI</th>
              <th className="px-3 py-2 text-right font-medium">Frete</th>
              <th className="w-[190px] px-3 py-2 font-medium">Sugestão</th>
              <th className="w-[190px] px-3 py-2 font-medium">
                <label className="sr-only" htmlFor="dest-todas">Destinação de todos os itens</label>
                <Select id="dest-todas" className="h-8 text-xs" value={todas} disabled={travada}
                  onChange={(e) => e.target.value && setEscolhas(Object.fromEntries(d.itens.map((i) => [i.n_item, e.target.value])))}>
                  <option value="">Destinação (todos)</option>
                  {destinacoes.map((o) => <option key={o.id} value={o.id}>{o.rotulo}</option>)}
                </Select>
              </th>
            </tr>
          </thead>
          <tbody>
            {d.itens.map((i) => {
              const v = escolhas[i.n_item] ?? "";
              return (
                <tr key={i.n_item} className="border-b border-borda last:border-0">
                  <td className="px-3 py-2 font-num text-xs">{i.ncm || "—"}</td>
                  <td className="px-3 py-2 font-num text-xs">{i.cfop}</td>
                  <td className="px-3 py-2"><span className="line-clamp-2 [overflow-wrap:anywhere]">{i.descricao}</span></td>
                  <td className="px-3 py-2 text-right font-num text-xs tabular-nums">{moeda(i.valor)}</td>
                  <td className="px-3 py-2 text-right font-num text-xs tabular-nums">{i.p_icms ? `${i.p_icms.toLocaleString("pt-BR")}%` : "—"}</td>
                  <td className="px-3 py-2 text-right font-num text-xs tabular-nums">{moeda(i.v_ipi)}</td>
                  <td className="px-3 py-2 text-right font-num text-xs tabular-nums">{moeda(i.v_frete)}</td>
                  <td className="px-3 py-2">
                    {i.sugestao ? (
                      <div className="flex items-center gap-1.5">
                        <Dica texto={i.motivo_sugestao}><span><Selo tom="destaque" icone={Lightbulb}>{rotulo(destinacoes, i.sugestao)}</Selo></span></Dica>
                        {v !== i.sugestao && !travada && (
                          <Button type="button" tamanho="pequeno" variante="fantasma" className="h-7 px-2 text-xs" onClick={() => definir(i.n_item, i.sugestao!)}>Usar</Button>
                        )}
                      </div>
                    ) : <Dica texto={i.motivo_sugestao}><span className="text-xs text-texto-2">Sem sugestão</span></Dica>}
                    {i.segmento && <span className="mt-1 block text-[11px] leading-tight text-texto-2">Segmento: {i.segmento}</span>}
                  </td>
                  <td className="px-3 py-2">
                    <label className="sr-only" htmlFor={`dest-${i.n_item}`}>Destinação do item {i.n_item}</label>
                    <Select id={`dest-${i.n_item}`} className={cn("h-9", !v && "border-rejeitada/60")} value={v} disabled={travada}
                      onChange={(e) => definir(i.n_item, e.target.value)}>
                      <option value="">Escolha</option>
                      {destinacoes.map((o) => <option key={o.id} value={o.id}>{o.rotulo}</option>)}
                    </Select>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {d.manifesto?.nome && <p className="text-xs text-texto-2">Último manifesto por {d.manifesto.nome}.</p>}
      <div className="flex flex-wrap items-center justify-end gap-2">
        {faltam > 0 && !travada && <span className="mr-auto text-sm text-texto-2">Falta a destinação de {faltam} {faltam === 1 ? "item" : "itens"}.</span>}
        <Button type="button" onClick={fechar}>Cancelar</Button>
        <Button type="submit" variante="primario" disabled={travada || faltam > 0 || salvar.isPending}>
          {salvar.isPending && <Loader2 className="animate-spin" aria-hidden />}Salvar manifesto
        </Button>
      </div>
      <ManifestacaoSefaz notas={[notaId]} atual={d.manifestacao} desligado={d.situacao !== "autorizada"} />
    </form>
  );
}
