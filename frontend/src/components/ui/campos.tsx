import { useId, type ComponentProps, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export const estiloCampo =
  "campo h-9 w-full rounded-xl border border-borda bg-superficie px-3 text-sm text-texto shadow-[inset_0_1px_1px_rgb(14_22_33/0.03)] outline-none transition-[border-color,box-shadow] duration-150 placeholder:text-texto-2/75 hover:border-borda-forte focus-visible:border-destaque focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-destaque/20 disabled:cursor-not-allowed disabled:bg-superficie-2/60 disabled:opacity-70 aria-[invalid=true]:border-cancelada aria-[invalid=true]:focus-visible:ring-cancelada/20";

/** Caixa de texto de várias linhas: mesma borda, foco e altura mínima no toque que os campos. */
export const estiloTexto = cn(estiloCampo, "h-auto min-h-[4.5rem] py-2 leading-relaxed");

/** Seta dos selects: a mesma em todos os navegadores e nos dois temas. */
export const estiloSelect = "select-seta";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(estiloCampo, className)} {...props} />;
}

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(estiloCampo, estiloSelect, className)} {...props} />;
}

/** Rótulo + controle + ajuda/erro, com ids ligados para leitores de tela. */
export function Campo({ rotulo, erro, ajuda, obrigatorio, className, children }: {
  rotulo: string;
  erro?: string;
  ajuda?: ReactNode;
  obrigatorio?: boolean;
  className?: string;
  children: (props: { id: string; "aria-invalid": boolean; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  const desc = erro || ajuda ? `${id}-desc` : undefined;
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={id} className="block text-[13px] font-medium text-texto">
        {rotulo}
        {obrigatorio && <span className="text-cancelada" aria-hidden> *</span>}
      </label>
      {children({ id, "aria-invalid": !!erro, "aria-describedby": desc })}
      {(erro || ajuda) && (
        <p id={desc} className={cn("text-xs", erro ? "text-cancelada" : "text-texto-2")}>
          {erro || ajuda}
        </p>
      )}
    </div>
  );
}

export function Aviso({ tom = "alerta", children }: { tom?: "alerta" | "info" | "erro"; children: ReactNode }) {
  return (
    <div
      role={tom === "erro" ? "alert" : "status"}
      className={cn(
        "rounded-xl border px-3.5 py-2.5 text-sm leading-relaxed [&_a]:font-medium [&_a]:underline",
        tom === "alerta" && "border-rejeitada/25 bg-rejeitada-suave",
        tom === "info" && "border-destaque/20 bg-destaque-suave",
        tom === "erro" && "border-cancelada/25 bg-cancelada-suave",
      )}
    >
      {children}
    </div>
  );
}
