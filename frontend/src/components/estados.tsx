import { AlertTriangle, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function Esqueleto({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-superficie-2 dark:bg-superficie-2/80", className)} aria-hidden />;
}

export function EstadoVazio({ icone: Icone, titulo, children, acao }: {
  icone: LucideIcon;
  titulo: string;
  children?: ReactNode;
  acao?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-borda-forte bg-superficie/60 px-6 py-12 text-center sm:py-16">
      <div className="mb-4 flex size-12 items-center justify-center rounded-2xl border border-destaque/15 bg-destaque-suave text-destaque shadow-1">
        <Icone className="size-5" aria-hidden />
      </div>
      <h2 className="text-[15px] font-semibold tracking-tight">{titulo}</h2>
      {children && <p className="mt-1.5 max-w-md text-sm leading-relaxed text-texto-2">{children}</p>}
      {acao && <div className="mt-5">{acao}</div>}
    </div>
  );
}

export function EstadoErro({ mensagem, tentarDeNovo }: { mensagem: string; tentarDeNovo?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 rounded-xl border border-cancelada/25 bg-cancelada-suave px-4 py-3 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-cancelada" aria-hidden />
      <div className="flex-1">
        <p className="font-medium">Algo deu errado</p>
        <p className="text-texto-2">{mensagem}</p>
      </div>
      {tentarDeNovo && (
        <button onClick={tentarDeNovo} className="botao botao-passo h-8 rounded-lg border border-borda bg-superficie px-3 font-medium text-texto shadow-1 hover:border-borda-forte">
          Tentar de novo
        </button>
      )}
    </div>
  );
}

export function Cabecalho({ titulo, descricao, acoes }: { titulo: string; descricao?: string; acoes?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:mb-6 sm:flex-row sm:items-end sm:justify-between sm:gap-4">
      <div className="min-w-0">
        <h1 className="text-[22px] font-semibold leading-tight tracking-[-0.02em] sm:text-2xl">{titulo}</h1>
        {descricao && <p className="mt-1 text-sm text-texto-2">{descricao}</p>}
      </div>
      {acoes && <div className="flex flex-wrap items-center gap-2 [&>*]:max-sm:flex-1">{acoes}</div>}
    </div>
  );
}
