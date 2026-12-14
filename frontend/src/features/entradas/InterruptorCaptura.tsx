import { Loader2 } from "lucide-react";
import { Dica } from "@/components/ui/tooltip";
import type { Empresa } from "@/lib/api";
import { nomeExibicao } from "@/lib/empresas";
import { useAlternarCaptura } from "@/lib/entradas";
import { cn } from "@/lib/utils";

/** Liga/desliga da captura de NF-e de entrada, usado na listagem e no cadastro da empresa. */
export function InterruptorCaptura({ e, comRotulo = false }: { e: Empresa; comRotulo?: boolean }) {
  const { alternar, pendente } = useAlternarCaptura(e.id);
  const bloqueado = !e.captura_nfe && !e.captura_nfe_disponivel;
  const dica = bloqueado
    ? "Precisa do certificado e-CNPJ da própria empresa (a SEFAZ não aceita procuração)."
    : e.captura_nfe ? "Captura de NF-e ligada. Clique para desligar." : "Captura de NF-e desligada. Clique para ligar.";
  const botao = (
    <button type="button" role="switch" aria-checked={e.captura_nfe} aria-disabled={bloqueado || pendente}
      aria-label={`Captura de NF-e de entrada de ${nomeExibicao(e)}`}
      onClick={(ev) => { ev.stopPropagation(); ev.preventDefault(); if (!bloqueado && !pendente) void alternar(!e.captura_nfe, nomeExibicao(e)); }}
      className={cn("toque group inline-flex items-center gap-2 rounded-full p-0.5 outline-none focus-visible:ring-2 focus-visible:ring-destaque",
        bloqueado ? "cursor-not-allowed" : "cursor-pointer")}>
      <span className={cn("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors",
        e.captura_nfe ? "border-primaria bg-primaria" : "border-borda-forte bg-borda-forte", bloqueado && "opacity-60")}>
        <span className={cn("absolute flex size-4 items-center justify-center rounded-full bg-white shadow-1 transition-transform",
          e.captura_nfe ? "translate-x-[17px]" : "translate-x-[1px]")}>
          {pendente && <Loader2 className="size-3 animate-spin text-texto-2" aria-hidden />}
        </span>
      </span>
      {comRotulo && <span className="text-sm">{e.captura_nfe ? "Ligada" : "Desligada"}</span>}
    </button>
  );
  return <Dica texto={dica} lado="top">{botao}</Dica>;
}
