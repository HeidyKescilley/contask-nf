import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileArchive, FileCode2, Loader2, Upload, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { Button } from "@/components/ui/button";
import { Aviso } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

interface Resultado {
  arquivos_xml: number; notas_novas: number; duplicadas: number; eventos_novos: number;
  sem_empresa: number; invalidos: number; nao_nfse: number; nfe_novas: number; nfe_completadas: number;
  empresas: { id: number; nome: string; prestadas: number; tomadas: number; entradas: number }[];
  avisos: string[];
}

const ACEITOS = [".xml", ".zip", ".rar"];
const MAX_MB = 100;
const plural = (n: number, s: string, p: string) => `${n.toLocaleString("pt-BR")} ${n === 1 ? s : p}`;

/** Envio único de XMLs (XML, ZIP ou RAR): NFS-e que não vieram do ADN e NF-e de entrada anteriores à captura.
 * O sistema reconhece cada documento e grava no lugar certo. */
export function ImportarXml() {
  const [aberto, setAberto] = useState(false);
  const [arquivos, setArquivos] = useState<File[]>([]);
  const [arrastando, setArrastando] = useState(false);
  const [erroLocal, setErroLocal] = useState<string | null>(null);
  const entrada = useRef<HTMLInputElement>(null);
  const qc = useQueryClient();

  const enviar = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      arquivos.forEach((f) => fd.append("arquivos", f));
      return api<Resultado>("/api/notas/importar", { method: "POST", body: fd });
    },
    onSuccess: (r) => {
      if (r.notas_novas || r.eventos_novos) {
        qc.invalidateQueries({ queryKey: ["notas"] });
        qc.invalidateQueries({ queryKey: ["dashboard"] });
      }
      if (r.nfe_novas || r.nfe_completadas || r.eventos_novos) qc.invalidateQueries({ queryKey: ["entradas"] });
    },
  });

  const adicionar = (lista: FileList | null) => {
    if (!lista) return;
    const novos = Array.from(lista);
    const ruim = novos.find((f) => !ACEITOS.some((ext) => f.name.toLowerCase().endsWith(ext)));
    const grande = novos.find((f) => f.size > MAX_MB * 1024 * 1024);
    setErroLocal(ruim ? `${ruim.name}: envie XML, ZIP ou RAR.` : grande ? `${grande.name}: passa de ${MAX_MB} MB.` : null);
    const validos = novos.filter((f) => ACEITOS.some((ext) => f.name.toLowerCase().endsWith(ext)) && f.size <= MAX_MB * 1024 * 1024);
    setArquivos((atual) => [...atual, ...validos.filter((v) => !atual.some((a) => a.name === v.name && a.size === v.size))].slice(0, 50));
    enviar.reset();
  };
  const soltar = (e: DragEvent) => { e.preventDefault(); setArrastando(false); adicionar(e.dataTransfer.files); };
  const fechar = (v: boolean) => {
    setAberto(v);
    if (!v && !enviar.isPending) { setArquivos([]); setErroLocal(null); enviar.reset(); }
  };
  const r = enviar.data;

  return (
    <Dialog open={aberto} onOpenChange={fechar}>
      <Button onClick={() => setAberto(true)}><Upload /> Enviar XML</Button>
      <DialogContent titulo="Enviar XML de notas" largo
        descricao="Envie NFS-e e NF-e juntas: o sistema reconhece cada XML. NFS-e que não estão no Portal Nacional (municipais antigas, padrão ABRASF, ou nacionais que faltaram) e NF-e de entrada anteriores à captura. Aceita XML, ZIP e RAR; notas repetidas são ignoradas.">
        {r ? (
          <div className="space-y-4">
            <div className="flex items-start gap-3 rounded-xl border border-autorizada/30 bg-autorizada-suave p-3">
              <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-autorizada" aria-hidden />
              <div className="text-sm">
                <p className="font-medium">{r.notas_novas || r.nfe_novas
                  ? [r.notas_novas ? plural(r.notas_novas, "NFS-e adicionada", "NFS-e adicionadas") : "",
                     r.nfe_novas ? plural(r.nfe_novas, "NF-e de entrada adicionada", "NF-e de entrada adicionadas") : ""].filter(Boolean).join(" e ")
                  : "Nenhuma nota nova"}
                  {r.nfe_completadas ? `, ${plural(r.nfe_completadas, "NF-e completada", "NF-e completadas")} com o XML` : ""}
                  {r.eventos_novos ? `, ${plural(r.eventos_novos, "evento", "eventos")} (cancelamentos etc.)` : ""}.</p>
                <p className="text-texto-2">{plural(r.arquivos_xml, "XML lido", "XMLs lidos")}.</p>
              </div>
            </div>
            <dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
              {[
                ["Já existiam (ignoradas)", r.duplicadas],
                ["De outras empresas", r.sem_empresa],
                ["Não reconhecidos", r.nao_nfse],
                ["Com erro", r.invalidos],
              ].map(([rot, v]) => (
                <div key={rot as string} className="rounded-lg border border-borda bg-superficie-2 px-3 py-2">
                  <dt className="text-xs text-texto-2">{rot}</dt>
                  <dd className="font-num text-base tabular-nums">{(v as number).toLocaleString("pt-BR")}</dd>
                </div>
              ))}
            </dl>
            {r.sem_empresa > 0 && <p className="text-xs text-texto-2">"De outras empresas": na NFS-e, nem o prestador nem o tomador estão cadastrados na sua conta; na NF-e, a destinatária não está. Cadastre a empresa e envie de novo.</p>}
            {r.empresas.length > 0 && (
              <div className="overflow-hidden rounded-xl border border-borda">
                <table className="w-full text-sm">
                  <thead className="bg-superficie-2/50 text-left text-xs text-texto-2"><tr><th className="px-3 py-2 font-medium">Empresa</th><th className="px-3 py-2 text-right font-medium">Prestadas</th><th className="px-3 py-2 text-right font-medium">Tomadas</th><th className="px-3 py-2 text-right font-medium">NF-e entrada</th></tr></thead>
                  <tbody>
                    {r.empresas.map((e) => (
                      <tr key={e.id} className="border-t border-borda"><td className="px-3 py-2">{e.nome}</td>
                        <td className="px-3 py-2 text-right font-num tabular-nums">{e.prestadas}</td><td className="px-3 py-2 text-right font-num tabular-nums">{e.tomadas}</td>
                        <td className="px-3 py-2 text-right font-num tabular-nums">{e.entradas}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {r.avisos.length > 0 && (
              <details className="text-xs text-texto-2"><summary className="cursor-pointer">Arquivos com erro ({r.avisos.length})</summary>
                <ul className="mt-1 list-disc space-y-0.5 pl-5">{r.avisos.map((a) => <li key={a}>{a}</li>)}</ul></details>
            )}
            <div className="flex justify-end gap-2">
              <Button onClick={() => { setArquivos([]); enviar.reset(); }}>Enviar mais</Button>
              <Button variante="primario" onClick={() => fechar(false)}>Concluir</Button>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <button type="button" onClick={() => entrada.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setArrastando(true); }} onDragLeave={() => setArrastando(false)} onDrop={soltar}
              className={cn("flex w-full flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-8 text-center text-sm transition-colors",
                arrastando ? "border-destaque bg-destaque-suave" : "border-borda hover:border-borda-forte hover:bg-superficie-2")}>
              <Upload className="size-6 text-texto-2" aria-hidden />
              <span className="font-medium">Arraste os arquivos aqui ou clique para escolher</span>
              <span className="text-xs text-texto-2">XML, ZIP ou RAR · até {MAX_MB} MB cada · até 50 arquivos por vez</span>
            </button>
            <input ref={entrada} type="file" multiple accept=".xml,.zip,.rar" className="hidden" aria-label="Escolher arquivos"
              onChange={(e) => { adicionar(e.target.files); e.target.value = ""; }} />
            {erroLocal && <Aviso tom="erro">{erroLocal}</Aviso>}
            {arquivos.length > 0 && (
              <ul className="max-h-48 space-y-1 overflow-y-auto">
                {arquivos.map((f) => (
                  <li key={f.name + f.size} className="flex items-center gap-2 rounded-lg bg-superficie-2 px-3 py-1.5 text-sm">
                    {f.name.toLowerCase().endsWith(".xml") ? <FileCode2 className="size-4 shrink-0 text-texto-2" aria-hidden /> : <FileArchive className="size-4 shrink-0 text-texto-2" aria-hidden />}
                    <span className="min-w-0 flex-1 truncate">{f.name}</span>
                    <span className="shrink-0 font-num text-xs text-texto-2">{f.size < 1024 * 1024 ? `${Math.max(1, Math.round(f.size / 1024))} KB` : `${(f.size / 1024 / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB`}</span>
                    <button type="button" onClick={() => setArquivos((a) => a.filter((x) => x !== f))} disabled={enviar.isPending}
                      className="rounded p-0.5 text-texto-2 hover:text-cancelada" aria-label={`Tirar ${f.name}`}><X className="size-4" /></button>
                  </li>
                ))}
              </ul>
            )}
            {enviar.isError && <Aviso tom="erro">{(enviar.error as Error).message}</Aviso>}
            <p className="text-xs text-texto-2">Cada NFS-e entra na empresa da sua conta que é prestadora ou tomadora dela; cada NF-e autorizada, na empresa destinatária (NF-e de entrada, sem registrar ciência). Notas do padrão municipal não têm DANFSe nacional: ficam com o XML.</p>
            <div className="flex justify-end gap-2">
              <Button onClick={() => fechar(false)} disabled={enviar.isPending}>Cancelar</Button>
              <Button variante="primario" onClick={() => enviar.mutate()} disabled={!arquivos.length || enviar.isPending}>
                {enviar.isPending ? <><Loader2 className="animate-spin" /> Lendo os arquivos…</> : <><Upload /> Enviar {arquivos.length ? `(${arquivos.length})` : ""}</>}
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
