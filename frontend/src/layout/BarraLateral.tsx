import { PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { Dica } from "@/components/ui/tooltip";
import { useEstadoAssistente } from "@/features/assistente/estado";
import { useContaEmpresa, useVariosCnpjs } from "@/lib/sessao";
import { cn, useCelular, useMidia } from "@/lib/utils";
import { type ItemNav, NAVEGACAO, NAVEGACAO_EMPRESA } from "./navegacao";

/** Marca do Contask NF (o "NF" na cor da conta). */
export function Marca({ area, compacta }: { area?: string; compacta?: boolean }) {
  return (
    <span className="flex min-w-0 items-center gap-2.5">
      <svg viewBox="0 0 32 32" aria-hidden className="size-8 shrink-0">
        <rect width="32" height="32" rx="9" className="fill-marca" />
        <path d="M10 8h8l5 5v11a2 2 0 0 1-2 2H10a2 2 0 0 1-2-2V10a2 2 0 0 1 2-2z" fill="none" stroke="#fff" strokeWidth="2" strokeLinejoin="round" />
        <path d="M12 17l3 3 5-6" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {!compacta && (
        <span className="min-w-0 leading-tight">
          <span className="block text-[15px] font-semibold tracking-[-0.01em] text-trilho-texto-forte">
            Contask <span className="text-trilho-destaque">NF</span>
          </span>
          {area && <span className="block truncate text-[11px] font-medium uppercase tracking-[0.06em] text-trilho-texto">{area}</span>}
        </span>
      )}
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
  const { search, pathname } = useLocation();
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
    {celular && aberta && <div className="anima-fundo fixed inset-0 z-40 bg-[rgb(8_12_18/0.5)]" data-state="open" onClick={fechar} aria-hidden />}
    <aside
      className={cn(
        "flex h-dvh shrink-0 flex-col bg-trilho text-trilho-texto",
        celular
          ? cn("fixed inset-y-0 left-0 z-50 w-[min(17rem,86vw)] pb-[env(safe-area-inset-bottom)] transition-transform duration-200 ease-suave",
            aberta ? "translate-x-0 shadow-3" : "-translate-x-full")
          : cn("sticky top-0 border-r border-trilho-borda transition-[width] duration-200 ease-suave", recolhida ? "w-[68px]" : "w-60"),
      )}
      aria-label="Navegação principal"
      aria-hidden={celular && !aberta ? true : undefined}
      inert={celular && !aberta ? true : undefined}
    >
      <div className={cn("flex h-14 shrink-0 items-center gap-2.5", recolhida ? "justify-center" : "px-4")}>
        <Marca area={area} compacta={recolhida} />
        {celular && (
          <button onClick={fechar} aria-label="Fechar menu" className="ml-auto flex size-10 items-center justify-center rounded-lg text-trilho-texto hover:bg-white/10 hover:text-white">
            <X className="size-5" />
          </button>
        )}
      </div>

      <nav className="sem-barra flex-1 space-y-0.5 overflow-y-auto px-2.5 pb-3 pt-2">
        {itens.map(({ rota, rotulo, icone: Icone }) => {
          const casa = (r: string) => pathname === r || pathname.startsWith(`${r}/`);
          // /admin/leads e /admin/monitoramento acendem só o próprio item, não o de /admin
          const ativa = casa(rota) && !itens.some((o) => o.rota.length > rota.length && o.rota.startsWith(rota) && casa(o.rota));
          return (
          <Dica key={rota} texto={rotulo} ativo={recolhida}>
            <NavLink
              to={{ pathname: rota, search }}
              aria-label={recolhida ? rotulo : undefined}
              className={cn(
                "group flex items-center gap-3 rounded-lg text-sm transition-colors duration-150",
                celular ? "h-11 px-3" : "h-9",
                recolhida ? "justify-center" : "px-3",
                ativa
                  ? "bg-white/[0.09] font-medium text-trilho-texto-forte shadow-[inset_0_0_0_1px_rgb(255_255_255/0.06)]"
                  : "text-trilho-texto hover:bg-white/[0.05] hover:text-trilho-texto-forte",
              )}
            >
              <Icone className={cn("size-[18px] shrink-0", ativa ? "text-trilho-destaque" : "opacity-80 group-hover:opacity-100")} aria-hidden />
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
              "flex h-9 w-full items-center gap-3 rounded-lg text-sm text-trilho-texto transition-colors duration-150 hover:bg-white/[0.05] hover:text-trilho-texto-forte",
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
