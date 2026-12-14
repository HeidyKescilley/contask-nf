import * as TT from "@radix-ui/react-tooltip";
import { useState, type ReactNode } from "react";

export const TooltipProvider = TT.Provider;

export function Dica({ texto, lado = "right", children, ativo = true, toque = false }: {
  texto: ReactNode;
  lado?: "top" | "right" | "bottom" | "left";
  children: ReactNode;
  ativo?: boolean;
  /** Abre também com o toque ou o clique (no celular não existe passar o mouse). */
  toque?: boolean;
}) {
  const [aberta, setAberta] = useState(false);
  if (!ativo) return <>{children}</>;
  return (
    <TT.Root open={aberta} onOpenChange={setAberta}>
      <TT.Trigger asChild onClick={toque ? (e) => { e.preventDefault(); setAberta(true); } : undefined}>{children}</TT.Trigger>
      <TT.Portal>
        <TT.Content
          side={lado}
          sideOffset={8}
          className="anima-painel z-50 max-w-72 rounded-lg bg-[var(--brand-900)] px-3 py-2 text-xs leading-relaxed text-white shadow-2 dark:bg-[var(--brand-50)] dark:text-[var(--brand-900)]"
        >
          {texto}
        </TT.Content>
      </TT.Portal>
    </TT.Root>
  );
}
