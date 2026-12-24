import { PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { buscaDaEmpresa } from "@/lib/empresas";
import { Dica } from "@/components/ui/tooltip";
import { useEstadoAssistente } from "@/features/assistente/estado";
import { useContaEmpresa, useVariosCnpjs } from "@/lib/sessao";
import { cn, useCelular, useMidia } from "@/lib/utils";
import { type ItemNav, NAVEGACAO, NAVEGACAO_EMPRESA } from "./navegacao";

/**
 * Logo oficial do Contask NF (arquivos em public/brand, nunca redesenhado). `sobre="indigo"`: fundo sempre escuro
 * (trilho, painel de entrada); `sobre="pagina"`: acompanha o tema. Compacta: só o ícone do app.
 */
export function Marca({ area, compacta, sobre = "indigo" }: { area?: string; compacta?: boolean; sobre?: "indigo" | "pagina" }) {
  if (compacta) return <img src="/brand/contasknf-icone-app.svg" alt="Contask NF" width={36} height={36} className="size-9" />;
  return (
    <span className="min-w-0">
      {sobre === "pagina" && <img src="/brand/contasknf-logo-horizontal.svg" alt="Contask NF" width={150} height={32} className="h-8 w-auto dark:hidden" />}
      <img src="/brand/contasknf-logo-horizontal-dark.svg" alt="Contask NF" width={150} height={32}
        className={cn("h-8 w-auto", sobre === "pagina" && "hidden dark:block")} />
      {area && <span className={cn("mt-1 block truncate text-xs font-medium", sobre === "indigo" ? "text-trilho-texto" : "text-texto-2")}>{area}</span>}
    </span>
  );
}

/** Menu da conta ou da administração. No computador fica fixo (e recolhe para os ícones); no celular é uma gaveta. */
export function BarraLateral({ recolhida: recolhidaDesktop, alternar, aberta, fechar, itens: itensFixos, area, rodape }: {
  recolhida: boolean; alternar: () => void; aberta: boolean; fechar: () => void;
  /** itens do menu da administração; sem eles, o menu do tipo de conta */
  itens?: ItemNav[];
  /** nome do ambiente abaixo da marca (ex.: Administração) */
  area?: string;
  /** conteúdo extra no pé da gaveta do celular (ajuda, tema) */
  rodape?: ReactNode;
}) {
  const celular = useCelular();
  // Tablet (768 a 1023 px): o menu fica só com os ícones, para sobrar largura às tabelas
  const tablet = useMidia("(min-width: 768px) and (max-width: 1023px)");
  const recolhida = (recolhidaDesktop || tablet) && !celular;
  // Rota ativa calculada aqui: o Slot do tooltip não aceita className em forma de função.
  const { search: busca, pathname } = useLocation();
  const search = buscaDaEmpresa(busca);
  const contaEmpresa = useContaEmpresa();
  const varios = useVariosCnpjs();
  // Empresa Plus e Pro: "Empresas" (a lista) logo depois de "Minha empresa"
  const base = !contaEmpresa ? NAVEGACAO : varios
    ? NAVEGACAO_EMPRESA.flatMap((i) => i.rota === "/minha-empresa" ? [i, { ...NAVEGACAO.find((n) => n.rota === "/empresas")!, descricao: "As outras empresas do plano" }] : [i])
    : NAVEGACAO_EMPRESA;
  const assistente = useEstadoAssistente(!itensFixos);
  const itens = itensFixos ?? base.filter((i) => !i.assistente || assistente.data?.disponivel);
  // Gaveta aberta no celular: Esc fecha
  useEffect(() => {
    if (!celular || !aberta) return;
    const tecla = (e: KeyboardEvent) => { if (e.key === "Escape") fechar(); };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [celular, aberta, fechar]);
  return (
    <>
    {celular && aberta && <div className="anima-fundo fixed inset-0 z-40 bg-cortina" data-state="open" onClick={fechar} aria-hidden />}
    <aside
      className={cn(
        "flex h-dvh shrink-0 flex-col bg-trilho text-trilho-texto",
        celular
          ? cn("fixed inset-y-0 left-0 z-50 w-[min(17rem,86vw)] pb-[env(safe-area-inset-bottom)] transition-transform duration-200 ease-suave",
            aberta ? "translate-x-0 shadow-3" : "-translate-x-full")
          : cn("sticky top-0 border-r border-trilho-borda transition-[width] duration-200 ease-suave", recolhida ? "w-[72px]" : "w-60"),
      )}
      aria-label="Navegação principal"
      aria-hidden={celular && !aberta ? true : undefined}
      inert={celular && !aberta ? true : undefined}
    >
      <div className={cn("flex h-20 shrink-0 items-center gap-2.5", recolhida ? "justify-center" : "px-5")}>
        <Marca area={area} compacta={recolhida} />
        {celular && (
          <button onClick={fechar} aria-label="Fechar menu" className="ml-auto flex size-10 items-center justify-center rounded-lg text-trilho-texto hover:bg-white/10 hover:text-white">
            <X className="size-5" />
          </button>
        )}
      </div>

      <nav className="sem-barra flex-1 space-y-1 overflow-y-auto px-3 pb-3 pt-1">
        {itens.map(({ rota, rotulo, icone: Icone, tambem }) => {
          const casa = (r: string) => pathname === r || pathname.startsWith(`${r}/`);
          // /admin/leads e /admin/monitoramento acendem só o próprio item, não o de /admin
          const ativa = (casa(rota) || !!tambem?.some(casa)) && !itens.some((o) => o.rota.length > rota.length && o.rota.startsWith(rota) && casa(o.rota));
          return (
          <Dica key={rota} texto={rotulo} ativo={recolhida}>
            <NavLink
              to={{ pathname: rota, search }}
              aria-label={recolhida ? rotulo : undefined}
              className={cn(
                "group flex items-center gap-3 rounded-lg text-sm font-medium transition-colors duration-150",
                celular ? "h-11 px-3" : "h-10",
                recolhida ? "justify-center" : "px-3",
                ativa
                  ? "bg-trilho-ativo text-trilho-texto-forte"
                  : "text-trilho-texto hover:bg-white/[0.07] hover:text-trilho-texto-forte",
              )}
            >
              <Icone className={cn("size-[18px] shrink-0", !ativa && "opacity-80 group-hover:opacity-100")} aria-hidden />
              {!recolhida && <span className="truncate">{rotulo}</span>}
            </NavLink>
          </Dica>
          );
        })}
      </nav>

      {celular && rodape && <div className="border-t border-trilho-borda p-2.5">{rodape}</div>}

      <div className={cn("border-t border-trilho-borda p-2.5", (celular || tablet) && "hidden")}>
        <Dica texto="Expandir menu" ativo={recolhida}>
          <button
            onClick={alternar}
            aria-expanded={!recolhida}
            aria-label={recolhida ? "Expandir menu" : "Recolher menu"}
            className={cn(
              "flex h-9 w-full items-center gap-3 rounded-lg text-sm text-trilho-texto transition-colors duration-150 hover:bg-white/[0.07] hover:text-trilho-texto-forte",
              recolhida ? "justify-center" : "px-3",
            )}
          >
            {recolhida ? <PanelLeftOpen className="size-[18px]" /> : <PanelLeftClose className="size-[18px]" />}
            {!recolhida && <span>Recolher menu</span>}
          </button>
        </Dica>
      </div>
    </aside>
    </>
  );
}
