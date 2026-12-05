import { Monitor, Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { type PreferenciaTema, useTema } from "@/lib/tema";

const ROTULO: Record<PreferenciaTema, string> = { claro: "Claro", escuro: "Escuro", sistema: "Sistema" };

export function MenuTema() {
  const { preferencia, escuro, definir } = useTema();
  const Icone = preferencia === "sistema" ? Monitor : escuro ? Moon : Sun;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variante="fantasma" tamanho="icone" aria-label={`Tema: ${ROTULO[preferencia]}`} data-testid="menu-tema">
          <Icone />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>Tema</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={preferencia} onValueChange={(v) => definir(v as PreferenciaTema)}>
          <DropdownMenuRadioItem value="claro"><Sun /> Claro</DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="escuro"><Moon /> Escuro</DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="sistema"><Monitor /> Sistema</DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Gaveta do celular: os três temas lado a lado. */
export function TemaNaGaveta() {
  const { preferencia, definir } = useTema();
  const opcoes = [["claro", Sun], ["escuro", Moon], ["sistema", Monitor]] as const;
  return (
    <div className="flex items-center gap-3 px-3 py-1.5">
      <span className="flex-1 text-sm text-trilho-texto">Tema</span>
      <div role="group" aria-label="Tema" className="flex rounded-lg bg-white/[0.06] p-0.5">
        {opcoes.map(([v, Icone]) => (
          <button key={v} type="button" onClick={() => definir(v)} aria-pressed={preferencia === v} aria-label={ROTULO[v]}
            className={preferencia === v ? "flex size-9 items-center justify-center rounded-md bg-white/15 text-white" : "flex size-9 items-center justify-center rounded-md text-trilho-texto hover:text-white"}>
            <Icone className="size-4" aria-hidden />
          </button>
        ))}
      </div>
    </div>
  );
}
