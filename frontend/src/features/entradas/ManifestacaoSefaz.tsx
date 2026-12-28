import { Loader2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { estiloTexto } from "@/components/ui/campos";
import { MANIFESTACAO_CURTA, MANIFESTACOES_SEFAZ, useManifestarSefaz } from "@/lib/entradas";
import { cn } from "@/lib/utils";

/** Escolha da manifestação conclusiva na SEFAZ (confirmar, desconhecer, não realizada). Envia só depois da
 *  confirmação da pessoa. `atual`: a manifestação que a nota já tem (uma nota só). */
export function ManifestacaoSefaz({ notas, atual, desligado }: { notas: number[]; atual?: string | null; desligado?: boolean }) {
  const { enviar, pendente } = useManifestarSefaz();
  const [tipo, setTipo] = useState<string | null>(null);
  const [just, setJust] = useState("");
  const precisaJust = tipo === "210240";
  const justOk = !precisaJust || just.trim().length >= 15;
  const conclusiva = atual && atual !== "210210";
  return (
    <section className="space-y-2 border-t border-borda pt-4" aria-labelledby="manif-sefaz">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 id="manif-sefaz" className="text-sm font-semibold">Manifestação na SEFAZ</h3>
        {notas.length === 1 && (
          <span className="whitespace-nowrap text-xs text-texto-2">Hoje: {atual ? MANIFESTACAO_CURTA[atual] ?? atual : "sem manifestação"}</span>
        )}
      </div>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Manifestação">
        {MANIFESTACOES_SEFAZ.map((m) => (
          <button key={m.id} type="button" role="radio" aria-checked={tipo === m.id} disabled={desligado || pendente || atual === m.id}
            onClick={() => setTipo(tipo === m.id ? null : m.id)}
            className={cn("h-9 whitespace-nowrap rounded-lg border px-3 text-sm transition-colors disabled:opacity-50",
              tipo === m.id ? "border-primaria bg-destaque-suave font-medium text-destaque" : "border-borda hover:bg-superficie-2")}>
            {m.rotulo}
          </button>
        ))}
      </div>
      {tipo && <p className="text-xs text-texto-2">{MANIFESTACOES_SEFAZ.find((m) => m.id === tipo)?.explica}{conclusiva && " A nota já tem uma manifestação conclusiva: a SEFAZ pode recusar a troca."}</p>}
      {precisaJust && (
        <div>
          <label htmlFor="just-sefaz" className="mb-1 block text-xs font-medium">Justificativa (15 a 255 caracteres)</label>
          <textarea id="just-sefaz" className={estiloTexto} rows={2} maxLength={255} value={just} onChange={(e) => setJust(e.target.value)} placeholder="Ex.: mercadoria devolvida ao fornecedor por avaria" />
        </div>
      )}
      {tipo && (
        <div className="flex justify-end">
          <Button type="button" variante="primario" disabled={pendente || !justOk}
            onClick={async () => { if (await enviar(notas, tipo, precisaJust ? just : null)) { setTipo(null); setJust(""); } }}>
            {pendente && <Loader2 className="animate-spin" aria-hidden />}Registrar na SEFAZ
          </Button>
        </div>
      )}
    </section>
  );
}
