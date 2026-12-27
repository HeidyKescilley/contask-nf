import * as D from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export const Dialog = D.Root;
export const DialogTrigger = D.Trigger;
export const DialogClose = D.Close;

/** Janela: no computador, centralizada; no celular, folha que sobe da borda de baixo. */
export function DialogContent({ titulo, descricao, children, largo, amplo }: {
  titulo: string; descricao?: ReactNode; children: ReactNode; largo?: boolean;
  /** Tabelas de itens (manifesto e análise da NF-e): quase a tela toda no computador. */
  amplo?: boolean;
}) {
  return (
    <D.Portal>
      <D.Overlay className="anima-fundo fixed inset-0 z-50 bg-cortina" />
      <D.Content
        className={cn(
          "anima-painel folha fixed z-50 flex flex-col border border-borda bg-superficie text-texto shadow-3 outline-none",
          // celular: folha de baixo, larga, com alça e área segura
          "inset-x-0 bottom-0 max-h-[92dvh] rounded-t-3xl pb-[env(safe-area-inset-bottom)]",
          // computador: centralizada
          "sm:inset-x-auto sm:bottom-auto sm:left-1/2 sm:-translate-x-1/2 sm:rounded-3xl sm:pb-0",
          amplo ? "sm:top-[4vh] sm:max-h-[92vh] sm:w-[min(1280px,96vw)]"
            : largo ? "sm:top-[6vh] sm:max-h-[88vh] sm:w-[min(720px,94vw)]" : "sm:top-[12vh] sm:max-h-[80vh] sm:w-[min(500px,92vw)]",
        )}
      >
        <div className="mx-auto mt-2 h-1 w-10 shrink-0 rounded-full bg-borda-forte sm:hidden" aria-hidden />
        <div className="flex items-start gap-3 px-5 pb-1 pt-4 sm:px-6 sm:pt-6">
          <div className="min-w-0 flex-1">
            <D.Title className="text-xl font-bold leading-7">{titulo}</D.Title>
            {descricao && <D.Description className="mt-1 text-sm text-texto-2">{descricao}</D.Description>}
          </div>
          <D.Close className="-mr-1.5 -mt-1 flex size-9 shrink-0 items-center justify-center rounded-lg text-texto-2 transition-colors duration-150 hover:bg-superficie-2 hover:text-texto" aria-label="Fechar">
            <X className="size-4" />
          </D.Close>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-5 pt-3 sm:px-6 sm:pb-6">{children}</div>
      </D.Content>
    </D.Portal>
  );
}
