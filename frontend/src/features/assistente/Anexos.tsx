import { AudioLines, FileText, Image as ImageIcon, Mic, Paperclip, Square, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dica } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

/** Arquivo como o servidor devolve na mensagem (o texto lido só vem no áudio: é a transcrição). */
export interface AnexoMsg { nome: string; tipo: "pdf" | "imagem" | "audio"; tamanho: number; detalhe?: string; aviso?: string | null; texto?: string }

export const ACEITOS = ".pdf,.jpg,.jpeg,.png,.webp,.mp3,.m4a,.ogg,.opus,.wav,.webm,application/pdf,image/jpeg,image/png,image/webp,audio/*";
export const MAX_ARQUIVOS = 3;
export const TAMANHO_MAX = 10 * 1024 * 1024;
export const AUDIO_MAX_S = 180;

export const tipoDoArquivo = (f: File): AnexoMsg["tipo"] =>
  f.type === "application/pdf" || /\.pdf$/i.test(f.name) ? "pdf" : f.type.startsWith("image/") || /\.(jpe?g|png|webp)$/i.test(f.name) ? "imagem" : "audio";

const ICONE = { pdf: FileText, imagem: ImageIcon, audio: AudioLines } as const;
const ROTULO = { pdf: "PDF", imagem: "Imagem", audio: "Áudio" } as const;

export const tamanhoLegivel = (b: number) => (b < 1024 * 1024 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1024 / 1024).toFixed(1).replace(".", ",")} MB`);

/** Confere os arquivos antes de juntar aos que já estão na mensagem (o servidor confere de novo). */
export function juntarArquivos(atuais: File[], novos: File[]): File[] {
  const lista = [...atuais];
  for (const f of novos) {
    if (lista.length >= MAX_ARQUIVOS) { toast.error(`Envie no máximo ${MAX_ARQUIVOS} arquivos por mensagem.`); break; }
    if (f.size > TAMANHO_MAX) { toast.error(`${f.name}: arquivo grande demais (máximo de 10 MB).`); continue; }
    if (/\.(heic|heif)$/i.test(f.name)) { toast.error(`${f.name}: envie a foto em JPG ou PNG.`); continue; }
    if (!/\.(pdf|jpe?g|png|webp|mp3|m4a|ogg|opus|wav|webm)$/i.test(f.name) && !/^(application\/pdf|image\/(jpeg|png|webp)|audio\/)/.test(f.type)) {
      toast.error(`${f.name}: envie PDF, imagem ou áudio.`); continue;
    }
    lista.push(f);
  }
  return lista;
}

/** Arquivos escolhidos, ainda não enviados (com o botão de tirar). */
export function ArquivosPendentes({ arquivos, tirar, desligado }: { arquivos: File[]; tirar: (i: number) => void; desligado?: boolean }) {
  if (!arquivos.length) return null;
  return (
    <ul className="flex flex-wrap gap-1.5 px-3 pt-3" aria-label="Arquivos que vão com a mensagem">
      {arquivos.map((f, i) => {
        const t = tipoDoArquivo(f), I = ICONE[t];
        return (
          <li key={`${f.name}-${i}`} className="flex max-w-full items-center gap-1.5 rounded-lg border border-borda bg-superficie-2 py-1 pl-2 pr-1 text-xs">
            <I className="size-3.5 shrink-0 text-primaria" aria-hidden />
            <span className="min-w-0 truncate">{f.name}</span>
            <span className="shrink-0 text-texto-2">{tamanhoLegivel(f.size)}</span>
            <button type="button" onClick={() => tirar(i)} disabled={desligado} aria-label={`Tirar ${f.name}`}
              className="flex size-6 shrink-0 items-center justify-center rounded text-texto-2 hover:bg-superficie hover:text-texto disabled:opacity-50">
              <X className="size-3.5" />
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** Arquivos de uma mensagem já enviada (dentro do balão do usuário). */
export function AnexosDaMensagem({ anexos }: { anexos: AnexoMsg[] }) {
  return (
    <div className="mt-1.5 space-y-1.5">
      {anexos.map((a, i) => {
        const I = ICONE[a.tipo] ?? FileText;
        return (
          <div key={i} className="rounded-xl bg-white/12 px-2.5 py-1.5 text-xs ring-1 ring-white/20">
            <p className="flex items-center gap-1.5 font-medium">
              <I className="size-3.5 shrink-0" aria-hidden />
              <span className="min-w-0 truncate">{a.tipo === "audio" ? "Áudio" : a.nome}</span>
              <span className="shrink-0 font-normal opacity-80">{a.detalhe || (a.tipo === "audio" ? "" : ROTULO[a.tipo])}</span>
            </p>
            {a.tipo === "audio" && a.texto && <p className="mt-1 whitespace-pre-wrap text-[13px] leading-snug"><span className="opacity-80">Entendido: </span>“{a.texto}”</p>}
            {a.aviso && <p className="mt-1 opacity-90">{a.aviso}</p>}
          </div>
        );
      })}
    </div>
  );
}

/** Gravação pelo microfone (MediaRecorder). Ao parar, entrega o arquivo; cancelar descarta. */
export function useGravador(aoTerminar: (f: File) => void) {
  const [segundos, setSegundos] = useState<number | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const partes = useRef<Blob[]>([]);
  const descartar = useRef(false);
  const relogio = useRef<number | null>(null);
  const suportado = typeof window !== "undefined" && typeof window.MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

  const limpar = useCallback(() => {
    if (relogio.current) window.clearInterval(relogio.current);
    relogio.current = null;
    rec.current?.stream.getTracks().forEach((t) => t.stop());
    rec.current = null;
    setSegundos(null);
  }, []);
  useEffect(() => () => { descartar.current = true; if (rec.current?.state === "recording") rec.current.stop(); limpar(); }, [limpar]);

  const parar = useCallback((enviar: boolean) => {
    descartar.current = !enviar;
    if (rec.current?.state === "recording") rec.current.stop(); else limpar();
  }, [limpar]);

  const iniciar = useCallback(async () => {
    if (!suportado || rec.current) return;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      toast.error("Não consegui usar o microfone. Libere o acesso ao microfone no navegador e tente de novo.");
      return;
    }
    const tipo = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
    const r = new MediaRecorder(stream, tipo ? { mimeType: tipo } : undefined);
    partes.current = [];
    descartar.current = false;
    r.ondataavailable = (e) => { if (e.data.size) partes.current.push(e.data); };
    r.onstop = () => {
      const mime = r.mimeType || "audio/webm";
      const ext = mime.includes("ogg") ? "ogg" : mime.includes("mp4") ? "m4a" : "webm";
      const blob = new Blob(partes.current, { type: mime });
      const curto = blob.size < 2000;
      limpar();
      if (descartar.current) return;
      if (curto) { toast.error("Áudio curto demais. Segure um pouco mais e fale perto do microfone."); return; }
      aoTerminar(new File([blob], `audio-gravado.${ext}`, { type: mime }));
    };
    rec.current = r;
    r.start(1000);
    setSegundos(0);
    const inicio = Date.now();
    relogio.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - inicio) / 1000);
      setSegundos(s);
      if (s >= AUDIO_MAX_S) parar(true);
    }, 250);
  }, [suportado, aoTerminar, limpar, parar]);

  return { suportado, gravando: segundos !== null, segundos: segundos ?? 0, iniciar, parar };
}

export const relogio = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

/** Botões de anexar e gravar, ao lado do campo da mensagem. */
export function BotoesAnexo({ escolher, gravar, podeGravar, desligado }: { escolher: () => void; gravar: () => void; podeGravar: boolean; desligado: boolean }) {
  return (
    <>
      <Dica texto="Anexar PDF, imagem ou áudio">
        <Button type="button" variante="fantasma" tamanho="icone" aria-label="Anexar PDF, imagem ou áudio" onClick={escolher} disabled={desligado}><Paperclip /></Button>
      </Dica>
      {podeGravar && (
        <Dica texto="Gravar áudio">
          <Button type="button" variante="fantasma" tamanho="icone" aria-label="Gravar áudio" onClick={gravar} disabled={desligado}><Mic /></Button>
        </Dica>
      )}
    </>
  );
}

/** Barra que substitui o campo durante a gravação. */
export function BarraGravando({ segundos, cancelar, enviar }: { segundos: number; cancelar: () => void; enviar: () => void }) {
  return (
    <div className="flex flex-1 items-center gap-2" role="status" aria-live="polite">
      <Button type="button" variante="fantasma" tamanho="icone" aria-label="Descartar a gravação" onClick={cancelar}><Trash2 /></Button>
      <span className="flex min-h-[2.75rem] flex-1 items-center gap-2 rounded-xl border border-cancelada/40 bg-cancelada-suave px-3 text-sm">
        <span className="size-2.5 animate-pulse rounded-full bg-cancelada" aria-hidden />
        Gravando <span className="font-num">{relogio(segundos)}</span>
        <span className="ml-auto hidden text-xs text-texto-2 sm:inline">até {relogio(AUDIO_MAX_S)}</span>
      </span>
      <Button type="button" variante="primario" tamanho="icone" aria-label="Parar e enviar o áudio" onClick={enviar}><Square className="fill-current" /></Button>
    </div>
  );
}

/** Contorno que aparece ao arrastar um arquivo sobre o chat. */
export function AreaSoltar({ ativa }: { ativa: boolean }) {
  return (
    <div aria-hidden className={cn("pointer-events-none absolute inset-2 z-10 flex items-center justify-center rounded-2xl border-2 border-dashed border-primaria bg-superficie/90 text-sm font-medium text-primaria transition-opacity duration-150",
      ativa ? "opacity-100" : "opacity-0")}>
      Solte o PDF, a imagem ou o áudio aqui
    </div>
  );
}
