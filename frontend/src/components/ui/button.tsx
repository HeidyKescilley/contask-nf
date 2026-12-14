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
          "botao-passo bg-primaria text-primaria-texto hover:bg-primaria-forte",
        secundario:
          "botao-passo border-[1.5px] border-borda bg-superficie text-texto hover:border-borda-forte hover:bg-superficie-2",
        fantasma: "text-texto-2 hover:bg-superficie-2 hover:text-texto active:bg-borda/70",
        perigo:
          "botao-passo bg-cancelada text-white hover:bg-[color-mix(in_oklab,var(--cancelada)_86%,black)] dark:text-fundo",
      },
      tamanho: {
        padrao: "h-11 px-5",
        pequeno: "h-9 px-3 text-[13px]",
        grande: "h-12 px-6 text-base",
        icone: "size-11",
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
