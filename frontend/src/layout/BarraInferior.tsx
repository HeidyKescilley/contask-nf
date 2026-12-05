import { ArrowDownToLine, ArrowUpFromLine, LayoutDashboard, Menu, ReceiptText, type LucideIcon } from "lucide-react";
import { NavLink, useLocation } from "react-router-dom";
import { useContaEmpresa } from "@/lib/sessao";
import { cn } from "@/lib/utils";

interface Atalho { rota: string; rotulo: string; icone: LucideIcon }

const CONTADOR: Atalho[] = [
  { rota: "/dashboard", rotulo: "Visão geral", icone: LayoutDashboard },
  { rota: "/tomados", rotulo: "Tomados", icone: ArrowDownToLine },
  { rota: "/prestados", rotulo: "Prestados", icone: ArrowUpFromLine },
  { rota: "/emissor", rotulo: "Emissor", icone: ReceiptText },
];
const EMPRESA: Atalho[] = [
  { rota: "/emissor", rotulo: "Emissor", icone: ReceiptText },
  { rota: "/prestados", rotulo: "Emitidas", icone: ArrowUpFromLine },
  { rota: "/tomados", rotulo: "Recebidas", icone: ArrowDownToLine },
  { rota: "/dashboard", rotulo: "Visão geral", icone: LayoutDashboard },
];

const ITEM = "flex min-w-0 flex-1 flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors duration-150";

/** Celular: as telas mais usadas ao alcance do polegar; "Menu" abre a gaveta com o resto. */
export function BarraInferior({ abrirMenu }: { abrirMenu: () => void }) {
  const { pathname, search } = useLocation();
  const atalhos = useContaEmpresa() ? EMPRESA : CONTADOR;
  const algumAtivo = atalhos.some((a) => pathname === a.rota || pathname.startsWith(`${a.rota}/`));
  return (
    <nav aria-label="Atalhos"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-borda bg-superficie/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden">
      <div className="flex h-16 items-stretch px-1">
        {atalhos.map(({ rota, rotulo, icone: Icone }) => {
          const ativa = pathname === rota || pathname.startsWith(`${rota}/`);
          return (
            <NavLink key={rota} to={{ pathname: rota, search }} aria-current={ativa ? "page" : undefined}
              className={cn(ITEM, ativa ? "text-destaque" : "text-texto-2 active:text-texto")}>
              <span className={cn("flex h-7 w-12 items-center justify-center rounded-full transition-colors duration-150", ativa && "bg-destaque-suave")}>
                <Icone className="size-5" aria-hidden />
              </span>
              <span className="max-w-full truncate px-0.5">{rotulo}</span>
            </NavLink>
          );
        })}
        <button type="button" onClick={abrirMenu} aria-label="Abrir menu com todas as telas"
          className={cn(ITEM, !algumAtivo ? "text-destaque" : "text-texto-2 active:text-texto")}>
          <span className={cn("flex h-7 w-12 items-center justify-center rounded-full", !algumAtivo && "bg-destaque-suave")}>
            <Menu className="size-5" aria-hidden />
          </span>
          Menu
        </button>
      </div>
    </nav>
  );
}
