import * as TT from "@radix-ui/react-tooltip";
import type { ReactNode } from "react";

export const TooltipProvider = TT.Provider;

export function Dica({ texto, lado = "right", children, ativo = true }: {
  texto: ReactNode;
  lado?: "top" | "right" | "bottom" | "left";
  children: ReactNode;
  ativo?: boolean;
}) {
  if (!ativo) return <>{children}</>;
  return (
    <TT.Root>
      <TT.Trigger asChild>{children}</TT.Trigger>
      <TT.Portal>
        <TT.Content
          side={lado}
          sideOffset={8}
          className="anima-painel z-50 max-w-72 rounded-lg bg-[#0e1621] px-2.5 py-1.5 text-xs leading-relaxed text-white shadow-2 dark:bg-[#e7ecf2] dark:text-[#0e1621]"
        >
          {texto}
        </TT.Content>
      </TT.Portal>
    </TT.Root>
  );
}
