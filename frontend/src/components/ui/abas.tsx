import { useEffect, useRef, type ReactNode } from "react";
import { NavLink, type To } from "react-router-dom";
import { cn } from "@/lib/utils";

/** No celular a faixa de abas rola de lado: a aba ativa (vinda de um link, como ?aba=uso) entra na tela sozinha. */
function useAbaAtivaVisivel(indice: number) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const faixa = ref.current;
    const aba = faixa?.children[indice] as HTMLElement | undefined;
    if (!faixa || !aba) return;
    // Depois do primeiro desenho (ícones e fonte já no lugar); sem animação, que a troca de endereço interromperia.
    const quadro = requestAnimationFrame(() => {
      if (faixa.scrollWidth <= faixa.clientWidth) return;
      const f = faixa.getBoundingClientRect(), a = aba.getBoundingClientRect();
      if (a.left < f.left || a.right > f.right - 28) faixa.scrollLeft += a.left - f.left - 16;
    });
    return () => cancelAnimationFrame(quadro);
  }, [indice]);
  return ref;
}

/** Abas de navegação entre seções de uma área. No celular a faixa rola de lado, sem barra e sem quebrar linha. */
export function AbasNav({ rotulo, itens, className }: {
  rotulo: string;
  itens: { para: To; rotulo: ReactNode; ativa: boolean; chave: string }[];
  className?: string;
}) {
  const faixa = useAbaAtivaVisivel(itens.findIndex((a) => a.ativa));
  return (
    <nav aria-label={rotulo} className={cn("relative mb-6 border-b border-borda", className)}>
      <div ref={faixa} className="sem-barra -mb-px flex gap-1 overflow-x-auto overflow-y-hidden max-sm:-mx-4 max-sm:px-4 max-sm:pr-8 max-sm:[mask-image:linear-gradient(to_right,#000_calc(100%-28px),transparent)]">
        {itens.map((a) => (
          <NavLink key={a.chave} to={a.para} end aria-current={a.ativa ? "page" : false}
            className={cn(
              "relative flex h-11 shrink-0 items-center whitespace-nowrap rounded-t-lg px-3 text-sm transition-colors duration-150",
              "after:absolute after:inset-x-2 after:bottom-0 after:h-0.5 after:rounded-full after:transition-colors after:duration-150",
              a.ativa
                ? "font-bold text-destaque after:bg-destaque"
                : "font-medium text-texto-2 after:bg-transparent hover:text-texto hover:after:bg-borda-forte",
            )}>
            {a.rotulo}
          </NavLink>
        ))}
      </div>
    </nav>
  );
}

/** Abas que trocam o conteúdo na mesma tela (role=tab). */
export function AbasBotoes<T extends string>({ rotulo, itens, valor, aoTrocar, className }: {
  rotulo: string;
  itens: { id: T; rotulo: ReactNode }[];
  valor: T;
  aoTrocar: (id: T) => void;
  className?: string;
}) {
  const faixa = useAbaAtivaVisivel(itens.findIndex((a) => a.id === valor));
  return (
    <div ref={faixa} role="tablist" aria-label={rotulo} className={cn("sem-barra -mb-px flex gap-1 overflow-x-auto overflow-y-hidden border-b border-borda", className)}>
      {itens.map((a) => {
        const ativa = a.id === valor;
        return (
          <button key={a.id} type="button" role="tab" aria-selected={ativa} onClick={() => aoTrocar(a.id)}
            className={cn(
              "relative flex h-10 shrink-0 items-center whitespace-nowrap px-3 text-sm transition-colors duration-150",
              "after:absolute after:inset-x-2 after:bottom-0 after:h-0.5 after:rounded-full",
              ativa ? "font-bold text-destaque after:bg-destaque" : "font-medium text-texto-2 hover:text-texto",
            )}>
            {a.rotulo}
          </button>
        );
      })}
    </div>
  );
}

/** Controle segmentado (filtros de situação, períodos): uma escolha entre poucas, sem quebrar linha. */
export function Segmentado<T extends string>({ rotulo, itens, valor, aoTrocar, className, pequeno }: {
  rotulo: string;
  itens: { id: T; rotulo: ReactNode; contagem?: number }[];
  valor: T | undefined;
  aoTrocar: (id: T) => void;
  className?: string;
  pequeno?: boolean;
}) {
  return (
    <div role="group" aria-label={rotulo}
      className={cn("sem-barra inline-flex max-w-full gap-0.5 overflow-x-auto rounded-xl border border-borda bg-superficie p-1 max-sm:[mask-image:linear-gradient(to_right,#000_calc(100%-20px),transparent)] max-sm:pr-4", className)}>
      {itens.map((s) => {
        const ativo = valor === s.id;
        return (
          <button key={s.id} type="button" onClick={() => aoTrocar(s.id)} aria-pressed={ativo}
            className={cn(
              "botao flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-3 text-[13px] font-medium",
              pequeno ? "h-7" : "h-[34px]",
              ativo ? "bg-primaria text-primaria-texto" : "text-texto-2 hover:bg-superficie-2 hover:text-texto",
            )}>
            {s.rotulo}
            {s.contagem !== undefined && (
              <span className={cn("font-num rounded-md px-1 text-[11px]", ativo ? "bg-white text-[var(--brand-700)]" : "bg-superficie-2 text-texto-2")}>
                {s.contagem.toLocaleString("pt-BR")}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
