import { useMutation } from "@tanstack/react-query";
import { FileUp, Loader2, Mic, Send, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { apiForm } from "@/lib/api";
import { BASE } from "./tipos";

const LIMITE = 16 * 1024 * 1024;
const tamanho = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1).replace(".", ",")} MB`);

/** Anexo da resposta da equipe: PDF, imagem, documento ou áudio (arquivo ou gravado aqui). O texto vira a legenda. */
export function Anexar({ contatoId, legenda, aoEnviar }: { contatoId: number; legenda: string; aoEnviar: () => void }) {
  const entrada = useRef<HTMLInputElement>(null);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [gravando, setGravando] = useState(false);
  const [segundos, setSegundos] = useState(0);
  const gravador = useRef<MediaRecorder | null>(null);
  const partes = useRef<Blob[]>([]);

  useEffect(() => {
    if (!gravando) return;
    const t = setInterval(() => setSegundos((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [gravando]);
  useEffect(() => () => gravador.current?.stream.getTracks().forEach((t) => t.stop()), []);

  const enviar = useMutation({
    mutationFn: (f: File) => apiForm(`${BASE}/contatos/${contatoId}/arquivos`, { arquivo: f, legenda: f.type.startsWith("audio/") ? "" : legenda.trim() }),
    onSuccess: () => { setArquivo(null); aoEnviar(); toast.success("Enviado."); },
    onError: (e) => toast.error((e as Error).message),
  });

  const escolher = (f: File | undefined) => {
    if (!f) return;
    if (f.size > LIMITE) { toast.error("Arquivo grande demais: o limite é 16 MB."); return; }
    setArquivo(f);
  };

  const gravar = async () => {
    if (!navigator.mediaDevices?.getUserMedia) { toast.error("Este navegador não grava áudio."); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const tipo = ["audio/ogg;codecs=opus", "audio/webm;codecs=opus", "audio/webm"].find((t) => MediaRecorder.isTypeSupported(t)) ?? "";
      const r = new MediaRecorder(stream, tipo ? { mimeType: tipo } : undefined);
      partes.current = [];
      r.ondataavailable = (e) => { if (e.data.size) partes.current.push(e.data); };
      r.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const mime = (r.mimeType || "audio/webm").split(";")[0];
        const blob = new Blob(partes.current, { type: mime });
        if (blob.size) setArquivo(new File([blob], `audio.${mime.includes("ogg") ? "ogg" : "webm"}`, { type: mime }));
      };
      gravador.current = r;
      r.start();
      setSegundos(0);
      setGravando(true);
    } catch {
      toast.error("Sem acesso ao microfone. Libere o microfone para este site no navegador.");
    }
  };
  const parar = () => { gravador.current?.stop(); setGravando(false); };

  if (gravando) {
    return (
      <div className="flex h-11 shrink-0 items-center gap-2 rounded-xl border border-cancelada/40 bg-cancelada-suave px-3 text-sm" role="status">
        <span className="size-2 animate-pulse rounded-full bg-cancelada" aria-hidden />
        <span className="tabular-nums">{Math.floor(segundos / 60)}:{String(segundos % 60).padStart(2, "0")}</span>
        <Button type="button" variante="fantasma" tamanho="pequeno" onClick={parar} aria-label="Parar a gravação"><Square /> Parar</Button>
      </div>
    );
  }
  if (arquivo) {
    const audio = arquivo.type.startsWith("audio/");
    return (
      <div className="flex min-w-0 max-w-[60%] shrink items-center gap-2 rounded-xl border border-borda bg-superficie-2 py-1 pl-3 pr-1 text-sm">
        <span className="min-w-0 truncate" title={arquivo.name}>{audio ? "Áudio" : arquivo.name}</span>
        <span className="shrink-0 text-xs text-texto-2">{tamanho(arquivo.size)}</span>
        <Button type="button" variante="primario" tamanho="pequeno" onClick={() => enviar.mutate(arquivo)} disabled={enviar.isPending}
          aria-label={audio ? "Enviar o áudio" : "Enviar o arquivo com o texto como legenda"}>
          {enviar.isPending ? <Loader2 className="animate-spin" /> : <Send />}<span className="max-sm:hidden">Enviar</span>
        </Button>
        <Button type="button" variante="fantasma" tamanho="pequeno" onClick={() => setArquivo(null)} aria-label="Tirar o anexo" disabled={enviar.isPending}><X /></Button>
      </div>
    );
  }
  return (
    <div className="flex shrink-0 gap-1">
      <input ref={entrada} type="file" className="sr-only" tabIndex={-1} aria-hidden
        onChange={(e) => { escolher(e.target.files?.[0]); e.target.value = ""; }} />
      <Button type="button" variante="fantasma" tamanho="icone" onClick={() => entrada.current?.click()} aria-label="Anexar PDF, imagem, documento ou áudio" title="Anexar arquivo"><FileUp /></Button>
      <Button type="button" variante="fantasma" tamanho="icone" onClick={gravar} aria-label="Gravar áudio" title="Gravar áudio"><Mic /></Button>
    </div>
  );
}
