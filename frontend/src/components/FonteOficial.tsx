import { Landmark } from "lucide-react";
import { useLocation } from "react-router-dom";
import { cn } from "@/lib/utils";

/** Nota discreta no pé das telas com dados capturados: de onde vêm as informações. */
export function FonteOficial({ className }: { className?: string }) {
  return (
    <p className={cn("mt-8 flex items-start gap-1.5 text-xs leading-relaxed text-texto-2/80", className)}>
      <Landmark className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      <span>Informações obtidas pelos canais oficiais e públicos da Receita Federal (Ambiente Nacional da NFS-e e NF-e) e da SEFAZ do DF.</span>
    </p>
  );
}

const TELAS = ["/dashboard", "/tomados", "/prestados", "/entradas", "/exportacoes", "/fechamento"];

/** No layout: mostra a nota só nas telas com notas capturadas. */
export function FonteNasTelas() {
  const { pathname } = useLocation();
  return TELAS.includes(pathname) ? <FonteOficial className="mb-4" /> : null;
}
