import { FonteNasTelas } from "@/components/FonteOficial";
import { useEffect, useState } from "react";
import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { monitor } from "@/lib/monitoramento";
import { useSessao } from "@/lib/sessao";
import { PesquisaNoApp } from "./Pesquisa";
import { PesquisaTeste } from "./PesquisaTeste";
import { CentralBuscas } from "@/features/buscas/CentralBuscas";
import { CentralProvider, useEventosTempoReal } from "@/lib/buscas";
import { Aviso } from "@/components/ui/campos";
import { CONTRATE, useContaEmpresa, useSoReforma, useUso } from "@/lib/sessao";
import { gravarLocal, lerLocal } from "@/lib/utils";
import { BarraInferior } from "./BarraInferior";
import { BarraLateral } from "./BarraLateral";
import { Menu } from "lucide-react";
import { MenuTema, TemaNaGaveta } from "./MenuTema";
import { MenuUsuario } from "./MenuUsuario";
import { NAVEGACAO_REFORMA } from "./navegacao";
import { BotaoSuporte } from "./Suporte";
import { AssistenteFlutuante } from "@/features/assistente/Flutuante";
import { JanelaNovidades } from "@/features/novidades/Novidades";
import { Topo } from "./Topo";

const CHAVE = "contask-menu-recolhido";

/** No aviso do teste: a oferta do fim do teste (30% na primeira mensalidade) ou o convite para assinar já. */
function OfertaOuAssinar({ periodo }: { periodo: { oferta?: { percentual: number; ate: string } | null } }) {
  const o = periodo.oferta;
  if (o) return <>Assine até {o.ate.split("-").reverse().join("/")} e ganhe <strong>{o.percentual}% de desconto na primeira mensalidade</strong>. <Link to="/assinatura" className="font-medium">Assinar agora</Link></>;
  return <>Já decidiu? <Link to="/assinatura" className="font-medium">Assinar agora</Link>: o pagamento só vence depois do fim do teste.</>;
}

/** Aviso do limite mensal de XMLs do plano (a partir de 80%). */
function AvisoUso() {
  const { data } = useUso();
  const contaEmpresa = useContaEmpresa();
  const n = (v: number) => v.toLocaleString("pt-BR");
  const periodo = data?.periodo_teste;
  const fim = periodo ? periodo.ate.split("-").reverse().join("/") : null;
  if (periodo && !data?.teste)
    return (
      <div className="mb-5">
        <Aviso tom={periodo.dias_restantes <= 5 ? "alerta" : "info"}>
          <strong>Teste grátis com tudo liberado</strong> até {fim}{" "}
          ({periodo.dias_restantes === 1 ? "último dia" : `faltam ${periodo.dias_restantes} dias`}).{" "}
          <OfertaOuAssinar periodo={periodo} />
        </Aviso>
      </div>
    );
  if (data?.teste)
    return (
      <div className="mb-5">
        <Aviso tom="info">
          <strong>Teste grátis:</strong>{" "}
          {contaEmpresa ? "sua empresa" : <>o escritório e mais {data.teste.max_empresas} empresa</>}, com todas as notas buscadas
          ({n(data.usados)} até agora). Dá para ver cada nota e abrir o PDF, fazer{" "}
          {Math.max(data.teste.max_exportacoes - data.teste.exportacoes, 0)} exportação de até {data.teste.max_dias_exportacao} dias
          e {Math.max(data.teste.max_emissoes - data.teste.emissoes, 0)} emissão de nota{fim ? `, até ${fim}` : ""}. <strong>{CONTRATE}</strong>
        </Aviso>
      </div>
    );
  if (!data || (data.situacao !== "aviso" && data.situacao !== "atingido")) return null;
  return (
    <div className="mb-5">
      <Aviso tom={data.situacao === "atingido" ? "erro" : "alerta"}>
        {data.situacao === "atingido"
          ? <>Limite do plano atingido: {n(data.usados)} de {n(data.limite ?? 0)} XMLs neste mês. As buscas de notas novas
            voltam no dia 1º. Para continuar agora, fale com o suporte e amplie o plano.</>
          : <>Você já usou {n(data.usados)} de {n(data.limite ?? 0)} XMLs do plano neste mês ({data.percentual?.toLocaleString("pt-BR")}%).</>}
      </Aviso>
    </div>
  );
}

export function Estrutura() {
  if (useSoReforma()) return <EstruturaReforma />;
  return (
    <CentralProvider>
      <EstruturaInterna />
      <CentralBuscas />
    </CentralProvider>
  );
}

/** Conta só da reforma: menu curto, sem empresas, buscas de nota nem assistente. Outra rota volta para o início. */
function EstruturaReforma() {
  const medido = useMonitoramento();
  const uso = useUso();
  const [recolhida, setRecolhida] = useState(() => lerLocal(CHAVE) === "1");
  const alternar = () => setRecolhida((r) => { gravarLocal(CHAVE, r ? "0" : "1"); return !r; });
  const [menuAberto, setMenuAberto] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => { setMenuAberto(false); }, [pathname]);
  const liberada = NAVEGACAO_REFORMA.some((i) => pathname === i.rota || (i.rota !== "/reforma" && pathname.startsWith(`${i.rota}/`)));
  const periodo = uso.data?.periodo_teste;
  return (
    <div className="flex min-h-screen">
      <BarraLateral itens={NAVEGACAO_REFORMA} area="Reforma tributária" recolhida={recolhida} alternar={alternar}
        aberta={menuAberto} fechar={() => setMenuAberto(false)} rodape={<><BotaoSuporte naGaveta /><TemaNaGaveta /></>} />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b border-borda bg-superficie px-3 pt-[env(safe-area-inset-top)] md:px-5">
          <button onClick={() => setMenuAberto(true)} aria-label="Abrir menu"
            className="flex size-9 shrink-0 items-center justify-center rounded-xl text-texto-2 hover:bg-superficie-2 md:hidden">
            <Menu className="size-5" aria-hidden />
          </button>
          <span className="min-w-0 flex-1 truncate text-sm font-medium text-texto-2">Reforma tributária</span>
          <div className="hidden shrink-0 md:block"><BotaoSuporte /></div>
          <div className="hidden shrink-0 md:block"><MenuTema /></div>
          <div data-privado className="shrink-0"><MenuUsuario /></div>
        </header>
        <main className="respiro-barra-inferior mx-auto w-full min-w-0 max-w-[1280px] flex-1 px-4 pt-4 sm:px-6 sm:pt-8 min-[1800px]:max-w-[1600px]">
          {periodo && pathname !== "/assinatura" && (
            <div className="mb-5">
              <Aviso tom={periodo.dias_restantes <= 2 ? "alerta" : "info"}>
                <strong>Teste grátis</strong> até {periodo.ate.split("-").reverse().join("/")}{" "}
                ({periodo.dias_restantes === 1 ? "último dia" : `faltam ${periodo.dias_restantes} dias`}).
                <OfertaOuAssinar periodo={periodo} />
              </Aviso>
            </div>
          )}
          {liberada ? <Outlet /> : <Navigate to="/reforma" replace />}
        </main>
        {medido && <PesquisaNoApp />}
        {medido && <PesquisaTeste />}
      </div>
      <BarraInferior abrirMenu={() => setMenuAberto(true)} />
    </div>
  );
}

/** Monitoramento do uso: liga para quem não é o suporte do Contask (o admin não é medido nem gravado). */
function useMonitoramento() {
  const sessao = useSessao();
  const local = useLocation();
  const usuario = sessao.data?.usuario;
  // A conta de demonstração também não é medida: o uso dela não é de cliente
  const medir = !!usuario && !usuario.admin_sistema && !sessao.data?.escritorio?.demonstracao;
  useEffect(() => {
    if (!medir) return;
    monitor.iniciar(true);
    return () => monitor.parar();
  }, [medir]);
  useEffect(() => {
    if (medir) monitor.pagina(local.pathname);
  }, [medir, local.pathname]);
  return medir;
}

/** Conta de demonstração: dados fictícios e emissão simulada (pode fechar; volta na próxima sessão). */
function AvisoDemonstracao() {
  const demo = !!useSessao().data?.escritorio?.demonstracao;
  const [fechado, setFechado] = useState(() => sessionStorage.getItem("contask-aviso-demo") === "1");
  if (!demo || fechado) return null;
  return (
    <div className="mb-4">
      <Aviso tom="info">
        <span className="font-medium">Conta de demonstração.</span> Empresas, notas e valores são fictícios. A emissão é simulada:
        nada vai para a Sefin, o ADN ou a SEFAZ, e nenhum e-mail sai.{" "}
        <button type="button" className="toque font-medium text-destaque underline"
          onClick={() => { sessionStorage.setItem("contask-aviso-demo", "1"); setFechado(true); }}>Ocultar</button>
      </Aviso>
    </div>
  );
}

function EstruturaInterna() {
  useEventosTempoReal();
  const medido = useMonitoramento();
  const [recolhida, setRecolhida] = useState(() => lerLocal(CHAVE) === "1");
  const alternar = () =>
    setRecolhida((r) => {
      gravarLocal(CHAVE, r ? "0" : "1");
      return !r;
    });

  const [menuAberto, setMenuAberto] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => { setMenuAberto(false); }, [pathname]);

  return (
    <div className="flex min-h-screen">
      <BarraLateral recolhida={recolhida} alternar={alternar} aberta={menuAberto} fechar={() => setMenuAberto(false)}
        rodape={<><BotaoSuporte naGaveta /><TemaNaGaveta /></>} />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topo />
        {/* Telas grandes: mais largura útil; celular: margens menores e espaço para a barra de baixo */}
        <main className="respiro-barra-inferior mx-auto w-full min-w-0 max-w-[1280px] flex-1 px-4 pt-4 sm:px-6 sm:pt-8 min-[1800px]:max-w-[1600px] min-[2400px]:max-w-[1920px]">
          <AvisoDemonstracao />
          <AvisoUso />
          <Outlet />
          <FonteNasTelas />
        </main>
        {medido && <PesquisaNoApp />}
        {medido && <PesquisaTeste />}
      </div>
      <BarraInferior abrirMenu={() => setMenuAberto(true)} />
      <AssistenteFlutuante />
      <JanelaNovidades />
    </div>
  );
}
