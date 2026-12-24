import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle, ChevronLeft, ChevronRight, FileStack, FileText,
  LayoutDashboard, Loader2, ShieldX, Wallet,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Cabecalho, EstadoErro, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Dica } from "@/components/ui/tooltip";
import { AvisosCaptura } from "@/features/issnet/AvisosCaptura";
import { Atalhos } from "./Atalhos";
import { PrimeirosPassos } from "./PrimeirosPassos";
import { PendenciaEmpresa } from "@/features/issnet/Issnet";
import { api, type Empresa } from "@/lib/api";
import { useCentral } from "@/lib/buscas";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { deslocarMes, mesAtual, nomeMes } from "@/lib/formato";

interface Ponto { mes: string; quantidade: number; valor: number }
interface Bloco { quantidade: number; valor: number; canceladas: number; rejeitadas: number; serie: Ponto[] }
interface Especial { quantidade: number; valor: number; prestadas: number; tomadas: number }
interface DadosDashboard {
  mes: string; base: string; inicio: string; fim: string;
  total_xmls: number; total_nfse: number; eventos_mes: number; valor_autorizado: number;
  prestados: Bloco; tomados: Bloco; canceladas: Especial; rejeitadas: Especial;
  em_analise: number; outras: number; ultimo_mes_com_notas: string | null;
}

const num = (n: number) => n.toLocaleString("pt-BR");

export function Dashboard() {
  const { empresa, carregando } = useEmpresaSelecionada();
  const [params, setParams] = useSearchParams();
  const mes = params.get("mes") || mesAtual();
  const irPara = (m: string) => setParams((p) => { const n = new URLSearchParams(p); m === mesAtual() ? n.delete("mes") : n.set("mes", m); return n; }, { replace: true });

  const q = useQuery({
    queryKey: ["dashboard", empresa?.id, mes],
    queryFn: () => api<DadosDashboard>(`/api/empresas/${empresa!.id}/dashboard?mes=${mes}`),
    enabled: !!empresa,
    placeholderData: (ant) => ant,
  });

  const navegacao = (
    <div className="flex items-center gap-2">
      <div className="flex flex-1 items-center rounded-2xl border border-borda bg-superficie p-0.5 shadow-1 sm:flex-none">
        <Button tamanho="icone" variante="fantasma" className="size-8 rounded-[9px]" onClick={() => irPara(deslocarMes(mes, -1))} aria-label="Mês anterior"><ChevronLeft /></Button>
        <div className="min-w-36 flex-1 text-center text-sm font-medium" aria-live="polite">{nomeMes(mes)}</div>
        <Button tamanho="icone" variante="fantasma" className="size-8 rounded-[9px]" onClick={() => irPara(deslocarMes(mes, 1))} aria-label="Próximo mês"><ChevronRight /></Button>
      </div>
      {mes !== mesAtual() && <Button tamanho="pequeno" variante="fantasma" className="flex-none" onClick={() => irPara(mesAtual())}>Mês atual</Button>}
    </div>
  );

  if (carregando) return <><Cabecalho titulo="Visão geral" /><Esqueleto className="h-96 w-full" /></>;
  if (!empresa) return <><Cabecalho titulo="Visão geral" descricao="Indicadores mensais da empresa selecionada." /><PrimeirosPassos className="mb-4" /><EstadoSemEmpresa icone={LayoutDashboard} /></>;

  const d = q.data;
  return (
    <>
      <Cabecalho titulo="Visão geral" descricao={`${nomeExibicao(empresa)} · mês por competência`} acoes={navegacao} />
      <PrimeirosPassos className="mb-4" />
      <AvisoEmpresa e={empresa} />
      <PendenciaEmpresa empresaId={empresa.id} className="mb-4" />
      <AvisosCaptura className="mb-4" />
      {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
      {q.isLoading && <EsqueletoDashboard />}
      {d && (
        <div className={cn("space-y-5 transition-opacity duration-150", q.isFetching && "opacity-70")}>
          {d.total_nfse === 0 && (
            <div className="flex flex-col gap-3 rounded-2xl border border-dashed border-borda-forte bg-superficie/60 p-4 sm:flex-row sm:items-center sm:p-5">
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-destaque/15 bg-destaque-suave text-destaque">
                <FileText className="size-5" aria-hidden />
              </div>
              <div className="min-w-0 flex-1">
                <h2 className="text-[15px] font-bold tracking-tight">Nenhuma nota com competência em {nomeMes(mes).toLowerCase()}</h2>
                <p className="mt-0.5 text-sm text-texto-2">
                  {d.ultimo_mes_com_notas ? `O mês mais recente com notas é ${nomeMes(d.ultimo_mes_com_notas).toLowerCase()}.`
                    : empresa.busca.situacao === "em_dia" ? "Nenhuma nota encontrada para esta empresa." : "A busca ainda não trouxe notas desta empresa."}
                </p>
              </div>
              {d.ultimo_mes_com_notas && d.ultimo_mes_com_notas !== mes && (
                <Button onClick={() => irPara(d.ultimo_mes_com_notas!)}>Ir para {nomeMes(d.ultimo_mes_com_notas).toLowerCase()}</Button>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 divide-y divide-borda overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
            <Indicador icone={FileStack} rotulo="Total de XMLs" valor={num(d.total_xmls)}
              dica="Notas com competência no mês + eventos (cancelamentos, manifestações…) registrados no mês."
              detalhe={`${num(d.total_nfse)} nota${d.total_nfse === 1 ? "" : "s"} + ${num(d.eventos_mes)} evento${d.eventos_mes === 1 ? "" : "s"}`} />
            <Indicador icone={FileText} rotulo="Total de NFS-e" valor={num(d.total_nfse)}
              dica="Todas as notas com competência no mês, de qualquer status."
              detalhe={[d.canceladas.quantidade && `${d.canceladas.quantidade} cancelada(s)`, d.rejeitadas.quantidade && `${d.rejeitadas.quantidade} rejeitada(s)`,
                d.outras && `${d.outras} de outro papel`].filter(Boolean).join(" · ") || "todas autorizadas"} />
            <Indicador icone={Wallet} rotulo="Valor autorizado" valor={moeda(d.valor_autorizado)} mono
              dica="Soma do valor do serviço das notas autorizadas (prestadas + tomadas). Canceladas e rejeitadas ficam fora."
              detalhe={`${moeda(d.prestados.valor)} prestados · ${moeda(d.tomados.valor)} tomados`} />
          </div>

          <Atalhos />
        </div>
      )}
    </>
  );
}

function AvisoEmpresa({ e }: { e: Empresa }) {
  const { abrir } = useCentral();
  let conteudo: ReactNode = null;
  if (!e.certificado) conteudo = <><ShieldX className="size-4 text-cancelada" /> Esta empresa está sem certificado: as notas não são atualizadas. <Link className="inline-flex min-h-6 items-center font-medium text-destaque underline" to={`/empresas/${e.id}?empresa=${e.id}`}>Configurar</Link></>;
  else if (e.certificado.situacao === "vencido") conteudo = <><ShieldX className="size-4 text-cancelada" /> O certificado usado na busca venceu: as notas não são atualizadas.</>;
  else if (e.busca.situacao === "sem_procuracao") conteudo = <><AlertTriangle className="size-4 text-rejeitada" /> Procuração pendente: a empresa precisa outorgar procuração com o serviço da NFS-e. <Link className="font-medium text-destaque underline" to={`/empresas/${e.id}?empresa=${e.id}`}>Ver instruções</Link></>;
  else if (e.busca.situacao === "buscando" || e.busca.job_pendente) conteudo = <><Loader2 className="size-4 animate-spin text-destaque" /> Busca em andamento: os números podem mudar. <button className="font-medium text-destaque underline" onClick={() => abrir(e.id)}>Acompanhar</button></>;
  else if (e.busca.situacao === "erro" || e.busca.situacao === "erro_certificado") conteudo = <><AlertTriangle className="size-4 text-cancelada" /> A última busca terminou com erro: os números podem estar desatualizados. <button className="font-medium text-destaque underline" onClick={() => abrir(e.id)}>Ver detalhes</button></>;
  if (!conteudo) return null;
  return <div role="status" className="mb-4 rounded-2xl border border-borda bg-superficie px-4 py-2.5 text-sm leading-relaxed shadow-1 [&>svg]:-mt-0.5 [&>svg]:mr-1.5 [&>svg]:inline [&>svg]:align-middle">{conteudo}</div>;
}

function Indicador({ icone: Icone, rotulo, valor, detalhe, dica, mono }: { icone: typeof FileText; rotulo: string; valor: string; detalhe: string; dica: string; mono?: boolean }) {
  return (
    <div className="min-w-0 p-4 sm:p-5">
      <Dica texto={dica} lado="top">
        <div tabIndex={0} className="inline-flex items-center gap-2 rounded text-[13px] text-texto-2">
          <Icone className="size-4" aria-hidden /> {rotulo}
        </div>
      </Dica>
      <div className={cn("font-num mt-1.5 text-[26px] font-bold leading-tight tracking-[-0.02em]", mono && "text-2xl")}>{valor}</div>
      <div className="mt-1 truncate text-xs text-texto-2" title={detalhe}>{detalhe}</div>
    </div>
  );
}

function EsqueletoDashboard() {
  return (
    <div className="space-y-4" aria-label="Carregando indicadores">
      <Esqueleto className="h-28 rounded-2xl" />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">{[0, 1].map((i) => <Esqueleto key={i} className="h-48" />)}</div>
    </div>
  );
}
