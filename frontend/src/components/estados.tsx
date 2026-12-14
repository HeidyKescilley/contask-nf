import { AlertTriangle, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function Esqueleto({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-2xl bg-superficie-2 dark:bg-superficie-2/80", className)} aria-hidden />;
}

export function EstadoVazio({ icone: Icone, titulo, children, acao }: {
  icone: LucideIcon;
  titulo: string;
  children?: ReactNode;
  acao?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-borda bg-superficie px-6 py-12 text-center sm:py-16">
      <div className="mb-4 flex size-14 items-center justify-center rounded-2xl bg-destaque-suave text-destaque">
        <Icone className="size-6" aria-hidden />
      </div>
      <h2 className="text-xl font-bold leading-7">{titulo}</h2>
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
        <Button tamanho="pequeno" onClick={tentarDeNovo}>Tentar de novo</Button>
      )}
    </div>
  );
}

export function Cabecalho({ titulo, descricao, acoes }: { titulo: string; descricao?: string; acoes?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:mb-6 sm:flex-row sm:items-end sm:justify-between sm:gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold leading-8 tracking-[-0.02em] sm:text-[28px] sm:leading-9">{titulo}</h1>
        {descricao && <p className="mt-1 max-w-3xl text-[15px] leading-6 text-texto-2">{descricao}</p>}
      </div>
      {acoes && <div className="flex flex-wrap items-center gap-2 [&>*]:max-sm:flex-1">{acoes}</div>}
    </div>
  );
}
