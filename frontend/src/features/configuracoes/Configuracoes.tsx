import { useQuery } from "@tanstack/react-query";
import {
  BarChart3, Building2, FileArchive, ChevronLeft, Code2, CreditCard, FileStack, KeyRound, Landmark, MessageCircle, Plug, ReceiptText,
  Sparkles, UserRound,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Cabecalho, EstadoErro, Esqueleto } from "@/components/estados";
import { AbasNav } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { AbaAssistente } from "@/features/assistente/Perfil";
import { TabelaExportacoes, type ItemHistorico } from "@/features/exportacoes/Historico";
import { ConectarWhatsapp } from "@/features/assistente/ConectarWhatsapp";
import { abrirNovidades } from "@/features/novidades/Novidades";
import { api } from "@/lib/api";
import { nomeMes } from "@/lib/formato";
import { useSessao, useSoReforma, type Uso } from "@/lib/sessao";
import { cn } from "@/lib/utils";

type Aba = "conta" | "whatsapp" | "assistente" | "uso" | "exportacoes";
const ABAS: { id: Aba; rotulo: string; icone: typeof UserRound }[] = [
  { id: "conta", rotulo: "Conta", icone: UserRound },
  { id: "whatsapp", rotulo: "WhatsApp", icone: MessageCircle },
  { id: "assistente", rotulo: "Assistente e MCP", icone: Plug },
  { id: "uso", rotulo: "Uso", icone: BarChart3 },
  { id: "exportacoes", rotulo: "Exportações", icone: FileArchive },
];

/** Abas de Configurações. Plano e pagamento e Desenvolvedor são telas próprias, ligadas daqui. */
function AbasConfiguracoes({ aba }: { aba: Aba }) {
  const rot = (Icone: typeof UserRound, t: string) => <span className="flex items-center gap-2"><Icone className="size-4" aria-hidden />{t}</span>;
  return (
    <AbasNav rotulo="Seções de Configurações" className="mb-5" itens={[
      ...ABAS.map((a) => ({ chave: a.id, para: a.id === "conta" ? "/configuracoes" : `/configuracoes?aba=${a.id}`, ativa: aba === a.id, rotulo: rot(a.icone, a.rotulo) })),
      { chave: "plano", para: "/assinatura", ativa: false, rotulo: rot(CreditCard, "Plano e pagamento") },
      { chave: "dev", para: "/desenvolvedor", ativa: false, rotulo: rot(Code2, "Desenvolvedor") },
    ]} />
  );
}

export function Configuracoes() {
  const [params] = useSearchParams();
  const pedida = params.get("aba");
  const aba: Aba = ABAS.some((a) => a.id === pedida) ? (pedida as Aba) : "conta";
  return (
    <>
      <Cabecalho titulo="Configurações" descricao="Sua conta, o WhatsApp, o assistente, o uso do plano, as exportações do escritório e a integração." />
      <AbasConfiguracoes aba={aba} />
      {aba === "conta" && <Conta />}
      {aba === "whatsapp" && <ConectarWhatsapp />}
      {aba === "assistente" && <AbaAssistente />}
      {aba === "uso" && <AbaUso />}
      {aba === "exportacoes" && <AbaExportacoes />}
    </>
  );
}

/** Exportações de todas as empresas ou de várias escolhidas: o histórico é do escritório, não de cada empresa. */
function AbaExportacoes() {
  const q = useQuery({
    queryKey: ["exportacoes", "historico", "escritorio"],
    queryFn: () => api<ItemHistorico[]>("/api/exportacoes"),
    refetchInterval: (x) => (x.state.data?.some((i) => i.status === "fila" || i.status === "gerando") ? 1500 : false),
  });
  return (
    <section aria-labelledby="titulo-exp-escritorio">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="titulo-exp-escritorio" className="text-sm font-bold">Exportações do escritório</h2>
          <p className="text-sm text-texto-2">As de todas as empresas ou de várias de uma vez. As de uma empresa só ficam no histórico dela, em Exportações.</p>
        </div>
        <Button asChild><Link to="/exportacoes"><FileArchive /> Nova exportação</Link></Button>
      </div>
      <TabelaExportacoes itens={q.data} carregando={q.isLoading} erro={q.error as Error | null} tentarDeNovo={() => q.refetch()} doEscritorio
        vazio="Nenhuma exportação de várias empresas ainda. Em Exportações, escolha NF-e ou NFS-e e marque Todas as empresas." />
    </section>
  );
}

/** Volta a Configurações nas telas que moram lá dentro (Plano e pagamento, Desenvolvedor). */
export function VoltarConfiguracoes() {
  const soReforma = useSoReforma();
  if (soReforma) return null;
  return (
    <Link to="/configuracoes" className="toque mb-2 inline-flex items-center gap-1 rounded-md text-sm font-medium text-texto-2 hover:text-texto">
      <ChevronLeft className="size-4" aria-hidden /> Configurações
    </Link>
  );
}

function Conta() {
  const { data } = useSessao();
  const u = data?.usuario;
  if (!u) return <Esqueleto className="h-32 max-w-xl" />;
  return (
    <section className="max-w-xl rounded-2xl border border-borda bg-superficie p-5 text-sm shadow-1">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2" data-privado>
        <dt className="text-texto-2">Nome</dt><dd className="truncate font-medium">{u.nome}</dd>
        <dt className="text-texto-2">E-mail</dt><dd className="truncate font-medium">{u.email}</dd>
      </dl>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button asChild><Link to="/trocar-senha"><KeyRound /> Trocar senha</Link></Button>
        <Button variante="fantasma" onClick={() => abrirNovidades()}><Sparkles /> Ver as novidades</Button>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Uso do plano
// ---------------------------------------------------------------------------

interface Consumo {
  mes: string;
  xmls: Uso;
  plano: { nome: string; max_cnpjs: number; ia: boolean; cnds: number; vale_agora: boolean } | null;
  cnpjs: number;
  serie: { mes: string; xmls: number; notas: number }[];
  certidoes: { usadas: number; limite: number; teste: boolean } | null;
}

const n = (v: number) => v.toLocaleString("pt-BR");
const mesCurto = (m: string) => `${m.slice(5)}/${m.slice(2, 4)}`;

function AbaUso() {
  const q = useQuery({ queryKey: ["consumo"], queryFn: () => api<Consumo>("/api/uso/consumo") });
  if (q.isLoading) return <Esqueleto className="h-72 w-full" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  const d = q.data!;
  const x = d.xmls;
  const t = x.teste;
  const atual = d.serie[d.serie.length - 1];
  const maior = Math.max(1, ...d.serie.map((s) => s.xmls));
  return (
    <div className="space-y-5">
      <p className="text-sm text-texto-2">
        {d.plano ? <>Plano <strong className="text-texto">{d.plano.nome}</strong>{t ? " (escolhido; no teste valem as regras do teste)" : ""}. </> : t ? "Teste grátis. " : ""}
        Uso de {nomeMes(d.mes).toLowerCase()}. <Link to="/assinatura" className="font-medium text-destaque hover:underline">Ver plano e pagamento</Link>
      </p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Cartao icone={FileStack} rotulo={t ? "XMLs baixados no teste" : "XMLs novos no mês"} valor={n(x.usados)}
          detalhe={x.limite ? `de ${n(x.limite)} do plano` : "sem limite de XMLs"}
          pct={x.limite ? Math.min(100, (x.usados / x.limite) * 100) : null} alerta={x.situacao === "atingido" || x.situacao === "aviso"} />
        <Cartao icone={Building2} rotulo="CNPJs ativos" valor={n(d.cnpjs)}
          detalhe={d.plano ? `de ${n(d.plano.max_cnpjs)} do plano` : "conta sem limite de CNPJs"}
          pct={d.plano ? Math.min(100, (d.cnpjs / d.plano.max_cnpjs) * 100) : null} alerta={!!d.plano && d.cnpjs >= d.plano.max_cnpjs} />
        <Cartao icone={ReceiptText} rotulo={t ? "Emissões no teste" : "Notas emitidas no mês"}
          valor={n(t ? t.emissoes : atual.notas)} detalhe={t ? `de ${n(t.max_emissoes)} do teste` : "autorizadas em produção"}
          pct={t ? Math.min(100, (t.emissoes / Math.max(1, t.max_emissoes)) * 100) : null} />
        {d.certidoes ? (
          <Cartao icone={Landmark} rotulo={d.certidoes.teste ? "Certidões no teste" : "Certidões no mês"} valor={n(d.certidoes.usadas)}
            detalhe={`de ${n(d.certidoes.limite)} do plano`} pct={Math.min(100, (d.certidoes.usadas / Math.max(1, d.certidoes.limite)) * 100)}
            alerta={d.certidoes.usadas >= d.certidoes.limite} />
        ) : t ? (
          <Cartao icone={FileStack} rotulo="Exportações no teste" valor={n(t.exportacoes)} detalhe={`de ${n(t.max_exportacoes)} do teste`}
            pct={Math.min(100, (t.exportacoes / Math.max(1, t.max_exportacoes)) * 100)} />
        ) : (
          <Cartao icone={Sparkles} rotulo="Assistente de IA e MCP" valor={d.plano ? (d.plano.ia ? "Incluídos" : "Fora do plano") : "Incluídos"}
            detalhe={d.plano && !d.plano.ia ? "Nos planos Empresa Pro, Contador Plus e Pro" : "Também pelo WhatsApp"} pct={null} />
        )}
      </div>

      <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1 sm:p-5" aria-labelledby="t-meses">
        <h2 id="t-meses" className="text-[15px] font-bold">Últimos 6 meses</h2>
        <p className="mt-0.5 text-xs text-texto-2">XMLs novos que chegaram nas buscas (a carga inicial de cada empresa não conta) e notas emitidas em produção.</p>
        <table className="mt-3 w-full text-sm">
          <thead><tr className="text-left text-xs text-texto-2"><th className="py-1.5 font-medium">Mês</th><th className="py-1.5 font-medium">XMLs</th><th className="w-20 py-1.5 text-right font-medium">Notas</th></tr></thead>
          <tbody className="divide-y divide-borda">
            {d.serie.map((s) => (
              <tr key={s.mes}>
                <td className="w-16 py-2 tabular-nums text-texto-2">{mesCurto(s.mes)}</td>
                <td className="py-2">
                  <div className="flex items-center gap-2">
                    <div className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-superficie-2">
                      <div className="h-full rounded-full bg-primaria" style={{ width: `${(s.xmls / maior) * 100}%` }} />
                    </div>
                    <span className="w-16 shrink-0 text-right tabular-nums">{n(s.xmls)}</span>
                  </div>
                </td>
                <td className="py-2 text-right tabular-nums">{n(s.notas)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function Cartao({ icone: Icone, rotulo, valor, detalhe, pct, alerta }: {
  icone: typeof UserRound; rotulo: string; valor: ReactNode; detalhe: string; pct: number | null; alerta?: boolean;
}) {
  return (
    <div className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
      <div className="flex items-center gap-2 text-xs font-medium text-texto-2"><Icone className="size-4" aria-hidden />{rotulo}</div>
      <div className="mt-1.5 text-2xl font-bold tabular-nums tracking-tight">{valor}</div>
      <div className="text-xs text-texto-2">{detalhe}</div>
      {pct !== null && (
        <div className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-superficie-2" role="presentation">
          <div className={cn("h-full rounded-full", alerta ? "bg-rejeitada" : "bg-primaria")} style={{ width: `${Math.max(2, pct)}%` }} />
        </div>
      )}
    </div>
  );
}
