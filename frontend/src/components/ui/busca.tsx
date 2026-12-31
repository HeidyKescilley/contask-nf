import { Loader2 } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentProps } from "react";
import { cn } from "@/lib/utils";
import { estiloCampo } from "./campos";

export interface OpcaoBusca { valor: string; rotulo: string; detalhe?: string | null }

/**
 * Campo de texto com lista para escolher (combobox): digita o código ou as palavras e escolhe na lista.
 * O texto digitado só vira valor ao escolher (ou ao sair do campo, se for um código válido, via `aoSair`).
 */
export function CampoBusca({ texto, aoDigitar, opcoes, aoEscolher, carregando, vazio = "Nada encontrado.",
  aoSair, className, ...props }: Omit<ComponentProps<"input">, "value" | "onChange" | "onBlur"> & {
  texto: string;
  aoDigitar: (t: string) => void;
  opcoes: OpcaoBusca[];
  aoEscolher: (o: OpcaoBusca) => void;
  carregando?: boolean;
  vazio?: string;
  aoSair?: () => void;
}) {
  const [aberto, setAberto] = useState(false);
  const [ativo, setAtivo] = useState(0);
  const lista = useId();
  const raiz = useRef<HTMLDivElement>(null);

  useEffect(() => { setAtivo(0); }, [opcoes]);
  useEffect(() => {
    if (!aberto) return;
    const fora = (ev: MouseEvent) => { if (raiz.current && !raiz.current.contains(ev.target as Node)) setAberto(false); };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);

  const escolher = (o: OpcaoBusca) => { aoEscolher(o); setAberto(false); };
  const mostrar = aberto && texto.trim().length > 0;

  return (
    <div ref={raiz} className="relative">
      <input
        {...props}
        role="combobox"
        aria-expanded={mostrar}
        aria-controls={lista}
        aria-autocomplete="list"
        aria-activedescendant={mostrar && opcoes[ativo] ? `${lista}-${ativo}` : undefined}
        autoComplete="off"
        className={cn(estiloCampo, className)}
        value={texto}
        onFocus={() => setAberto(true)}
        onChange={(ev) => { aoDigitar(ev.target.value); setAberto(true); }}
        onBlur={() => aoSair?.()}
        onKeyDown={(ev) => {
          if (ev.key === "ArrowDown") { ev.preventDefault(); setAberto(true); setAtivo((a) => Math.min(a + 1, opcoes.length - 1)); }
          else if (ev.key === "ArrowUp") { ev.preventDefault(); setAtivo((a) => Math.max(a - 1, 0)); }
          else if (ev.key === "Enter" && mostrar && opcoes[ativo]) { ev.preventDefault(); escolher(opcoes[ativo]); }
          else if (ev.key === "Escape") setAberto(false);
        }}
      />
      {mostrar && (
        <ul id={lista} role="listbox"
          className="absolute z-30 mt-1 max-h-72 w-full min-w-[18rem] overflow-y-auto rounded-xl border border-borda bg-superficie p-1 shadow-2">
          {carregando && <li className="flex items-center gap-2 px-3 py-2 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" /> Buscando…</li>}
          {!carregando && opcoes.length === 0 && <li className="px-3 py-2 text-sm text-texto-2">{vazio}</li>}
          {opcoes.map((o, i) => (
            <li key={o.valor} id={`${lista}-${i}`} role="option" aria-selected={i === ativo}
              onMouseDown={(ev) => { ev.preventDefault(); escolher(o); }}
              onMouseEnter={() => setAtivo(i)}
              className={cn("cursor-pointer rounded-lg px-3 py-2 text-sm", i === ativo && "bg-destaque-suave")}>
              <div className="font-medium font-num">{o.rotulo}</div>
              {o.detalhe && <div className="text-xs leading-snug text-texto-2">{o.detalhe}</div>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
