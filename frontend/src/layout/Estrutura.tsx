import { useEffect, useState } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { monitor } from "@/lib/monitoramento";
import { useSessao } from "@/lib/sessao";
import { PesquisaNoApp } from "./Pesquisa";
import { CentralBuscas } from "@/features/buscas/CentralBuscas";
import { CentralProvider, useEventosTempoReal } from "@/lib/buscas";
import { Aviso } from "@/components/ui/campos";
import { CONTRATE, useContaEmpresa, useUso } from "@/lib/sessao";
import { gravarLocal, lerLocal } from "@/lib/utils";
import { BarraInferior } from "./BarraInferior";
import { BarraLateral } from "./BarraLateral";
import { TemaNaGaveta } from "./MenuTema";
import { BotaoSuporte } from "./Suporte";
import { AssistenteFlutuante } from "@/features/assistente/Flutuante";
import { JanelaNovidades } from "@/features/novidades/Novidades";
import { Topo } from "./Topo";

const CHAVE = "contask-menu-recolhido";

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
          ({periodo.dias_restantes === 1 ? "último dia" : `faltam ${periodo.dias_restantes} dias`}).
          Para continuar depois, <Link to="/assinatura">assine em Plano e pagamento</Link>.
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
  return (
    <CentralProvider>
      <EstruturaInterna />
      <CentralBuscas />
    </CentralProvider>
  );
}

/** Monitoramento do uso: liga para quem não é o suporte do Contask (o admin não é medido nem gravado). */
function useMonitoramento() {
  const sessao = useSessao();
  const local = useLocation();
  const usuario = sessao.data?.usuario;
  const medir = !!usuario && !usuario.admin_sistema;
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
          <AvisoUso />
          <Outlet />
        </main>
        {medido && <PesquisaNoApp />}
      </div>
      <BarraInferior abrirMenu={() => setMenuAberto(true)} />
      <AssistenteFlutuante />
      <JanelaNovidades />
    </div>
  );
}
