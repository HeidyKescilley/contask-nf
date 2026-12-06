import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileArchive, FileCode2, Loader2, Upload, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { Button } from "@/components/ui/button";
import { Aviso } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

interface Resultado {
  arquivos_xml: number; notas_novas: number; completadas: number; duplicadas: number; eventos_novos: number;
  outro_destinatario: number; sem_autorizacao: number; nao_nfe: number; avisos: string[];
}

const ACEITOS = [".xml", ".zip", ".rar"];
const MAX_MB = 100;
const plural = (n: number, s: string, p: string) => `${n.toLocaleString("pt-BR")} ${n === 1 ? s : p}`;

/** XMLs de NF-e de entrada anteriores à captura (a SEFAZ não entrega pela fila o que veio antes do 1º uso). */
export function ImportarNfe({ empresaId }: { empresaId: number }) {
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
      return api<Resultado>(`/api/empresas/${empresaId}/entradas/importar`, { method: "POST", body: fd });
    },
    onSuccess: (r) => {
      if (r.notas_novas || r.completadas || r.eventos_novos) qc.invalidateQueries({ queryKey: ["entradas", empresaId] });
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
      <Button onClick={() => setAberto(true)}><Upload /> Importar XML</Button>
      <DialogContent titulo="Importar XML de NF-e de entrada" largo
        descricao="Para as notas de antes da captura: a SEFAZ só entrega pela consulta automática as notas a partir da primeira consulta. Aceita XML (nfeProc), ZIP e RAR; notas repetidas são ignoradas e nenhuma ciência é registrada.">
        {r ? (
          <div className="space-y-4">
            <div className="flex items-start gap-3 rounded-xl border border-autorizada/30 bg-autorizada-suave p-3">
              <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-autorizada" aria-hidden />
              <div className="text-sm">
                <p className="font-medium">{r.notas_novas ? `${plural(r.notas_novas, "nota adicionada", "notas adicionadas")}` : "Nenhuma nota nova"}
                  {r.completadas ? `, ${plural(r.completadas, "resumo completado", "resumos completados")} com o XML` : ""}
                  {r.eventos_novos ? `, ${plural(r.eventos_novos, "evento", "eventos")} (cancelamentos etc.)` : ""}.</p>
                <p className="text-texto-2">{plural(r.arquivos_xml, "XML lido", "XMLs lidos")}.</p>
              </div>
            </div>
            <dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
              {[
                ["Já existiam (ignoradas)", r.duplicadas],
                ["Destinadas a outra empresa", r.outro_destinatario],
                ["Sem autorização", r.sem_autorizacao],
                ["Não são NF-e", r.nao_nfe],
              ].map(([rot, v]) => (
                <div key={rot as string} className="rounded-lg border border-borda bg-superficie-2 px-3 py-2">
                  <dt className="text-xs text-texto-2">{rot}</dt>
                  <dd className="font-num text-base tabular-nums">{(v as number).toLocaleString("pt-BR")}</dd>
                </div>
              ))}
            </dl>
            {r.outro_destinatario > 0 && <p className="text-xs text-texto-2">"Destinadas a outra empresa": a destinatária da nota não é esta empresa. Selecione a empresa certa e envie de novo.</p>}
            {r.avisos.length > 0 && (
              <details className="text-xs text-texto-2"><summary className="cursor-pointer">Arquivos não importados ({r.avisos.length})</summary>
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
            <p className="text-xs text-texto-2">Só entram as NF-e em que esta empresa é a destinatária, com o protocolo de autorização. Cancelamentos e outros eventos enviados junto atualizam a situação das notas.</p>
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
