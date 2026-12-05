import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const variantes = cva(
  "botao inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-medium disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variante: {
        primario:
          "botao-passo bg-destaque text-destaque-texto shadow-[var(--sombra-1),inset_0_1px_0_rgb(255_255_255/0.12)] hover:bg-destaque-forte",
        secundario:
          "botao-passo border border-borda bg-superficie text-texto shadow-1 hover:border-borda-forte hover:bg-superficie-2/60",
        fantasma: "text-texto-2 hover:bg-superficie-2 hover:text-texto active:bg-borda/70",
        perigo:
          "botao-passo bg-cancelada text-white shadow-1 hover:bg-[color-mix(in_oklab,var(--cancelada)_86%,black)] dark:text-fundo",
      },
      tamanho: {
        padrao: "h-9 px-3.5",
        pequeno: "h-8 px-2.5 text-[13px]",
        grande: "h-11 px-5 text-[15px]",
        icone: "size-9",
      },
    },
    defaultVariants: { variante: "secundario", tamanho: "padrao" },
  },
);

export function Button({
  className,
  variante,
  tamanho,
  asChild,
  ...props
}: ComponentProps<"button"> & VariantProps<typeof variantes> & { asChild?: boolean }) {
  const C = asChild ? Slot : "button";
  return <C className={cn(variantes({ variante, tamanho }), className)} {...props} />;
}
