import { RefreshCw } from "lucide-react";
import { Dica } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { useBuscas, useCentral } from "@/lib/buscas";
import { BuscaRapida } from "./BuscaRapida";
import { MenuTema } from "./MenuTema";
import { MenuUsuario } from "./MenuUsuario";
import { SeletorEmpresa } from "./SeletorEmpresa";
import { StatusNfse } from "./StatusNfse";
import { BotaoSuporte } from "./Suporte";
import { BotaoNovidades } from "@/features/novidades/Novidades";

/** Indicador da Central de Buscas: abre o painel lateral em qualquer tela. */
function IndicadorBuscas() {
  const { data } = useBuscas();
  const { abrir } = useCentral();
  const ativas = data?.rodando ?? 0;
  const naFila = data?.na_fila ?? 0;
  const texto = ativas ? `${ativas} busca(s) em andamento` : naFila ? `${naFila} busca(s) na fila` : "Nenhuma busca em andamento";
  return (
    <Dica texto={texto} lado="bottom">
      <button
        onClick={() => abrir()}
        className={cn("h-9 shrink-0 items-center gap-2 rounded-xl px-2 text-sm text-texto-2 transition-colors duration-150 hover:bg-superficie-2 hover:text-texto xl:px-3",
          ativas ? "flex" : "hidden sm:flex")}
        aria-label={`Central de Buscas: ${texto}`}
      >
        <RefreshCw className={ativas ? "size-4 animate-spin text-destaque" : "size-4"} aria-hidden />
        <span className="hidden xl:inline">Buscas</span>
        <span className={cn("font-num rounded-full px-1.5 text-[11px]", ativas ? "bg-destaque-suave text-destaque" : "bg-superficie-2", !(ativas || naFila) && "hidden sm:inline")}>{ativas || naFila}</span>
      </button>
    </Dica>
  );
}

export function Topo() {
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-borda bg-superficie/85 px-3 pt-[env(safe-area-inset-top)] backdrop-blur-md sm:gap-2 md:gap-2.5 md:px-5">
      {/* data-privado: nomes de empresa e de usuário nunca viram rótulo de clique no monitoramento */}
      <div data-privado className="min-w-0 flex-1 md:flex-none"><SeletorEmpresa /></div>
      <div className="hidden flex-1 md:block" />
      <div data-privado className="shrink-0"><BuscaRapida /></div>
      <IndicadorBuscas />
      <StatusNfse />
      {/* No celular, Ajuda e Tema ficam na gaveta do menu */}
      <div className="hidden shrink-0 md:block"><BotaoNovidades /></div>
      <div className="hidden shrink-0 md:block"><BotaoSuporte /></div>
      <div className="hidden shrink-0 md:block"><MenuTema /></div>
      <div data-privado className="shrink-0"><MenuUsuario /></div>
    </header>
  );
}
