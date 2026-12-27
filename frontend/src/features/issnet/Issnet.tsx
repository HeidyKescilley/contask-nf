import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ChevronDown, Clock, Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Campo, Input } from "@/components/ui/campos";
import { LinhaResumo, Painel } from "@/features/empresas/Passos";
import { api } from "@/lib/api";
import { formatarData, formatarDataHora, formatarDoc } from "@/lib/formato";
import { cn } from "@/lib/utils";

/** Notas do DF que o Portal Nacional não mostra, buscadas direto no ISSNet (app/jobs/issnet.py). */
interface EmpresaIssnet {
  empresa_id: number;
  nome: string;
  cnpj: string;
  do_df: boolean;
  situacao: "nunca" | "buscando" | "em_dia" | "sem_autorizacao" | "erro";
  pendente: boolean;
  inscricao: string | null;
  falta_inscricao: boolean;
  simples: boolean;
  ultima_busca_em: string | null;
  notas_novas: number;
  ultimo_erro: string | null;
  proxima_em: string | null;
  numeros_faltando: string | null;
  recebidas_falha_desde: string | null;
}

interface PainelGeral {
  desde: string;
  empresas: number;
  notas_novas: number;
  em_dia: number;
  buscando: number;
  na_fila: number;
  sem_inscricao: EmpresaIssnet[];
  sem_autorizacao: EmpresaIssnet[];
  com_erro: EmpresaIssnet[];
  com_numeros_faltando: EmpresaIssnet[];
  recebidas_sem_resposta: EmpresaIssnet[];
}

const formatarInscricao = (v: string) => v.replace(/^(\d{2})(\d{3})(\d{3})(\d{3})(\d{2})$/, "$1.$2.$3/$4-$5");
const notas = (n: number) => `${n.toLocaleString("pt-BR")} ${n === 1 ? "nota" : "notas"}`;

function SeloIssnet({ e }: { e: EmpresaIssnet }) {
  if (e.situacao === "buscando") return <Selo tom="destaque" icone={Loader2} className="[&_svg]:animate-spin">Buscando</Selo>;
  if (e.pendente) return <Selo tom="neutro" icone={Clock}>Na fila</Selo>;
  if (e.situacao === "em_dia" && e.falta_inscricao && !e.simples) return <Selo tom="alerta" icone={AlertTriangle}>Falta a inscrição</Selo>;
  if (e.situacao === "em_dia") return <Selo tom="ok" icone={CheckCircle2}>Em dia</Selo>;
  if (e.situacao === "sem_autorizacao") return <Selo tom="alerta" icone={AlertTriangle}>Sem autorização</Selo>;
  if (e.situacao === "erro") return <Selo tom="erro" icone={AlertTriangle}>Erro</Selo>;
  return <Selo tom="neutro" icone={Clock}>Ainda não buscada</Selo>;
}

/** Bloco da tela da empresa. */
export function PainelIssnet({ empresaId }: { empresaId: number }) {
  const q = useQuery({
    queryKey: ["issnet", empresaId], queryFn: () => api<EmpresaIssnet>(`/api/empresas/${empresaId}/issnet`),
    refetchInterval: (x) => (x.state.data?.pendente || x.state.data?.situacao === "buscando" ? 10_000 : false),
  });
  const e = q.data;
  const { hash } = useLocation();
  const alvo = useRef<HTMLDivElement>(null);
  const pronto = !!e;
  useEffect(() => { if (pronto && hash === "#issnet") alvo.current?.scrollIntoView({ block: "center" }); }, [pronto, hash]);
  return (
    <div id="issnet" ref={alvo} className="scroll-mt-20">
    <Painel titulo="Notas do ISSNet (DF)"
      descricao="Em fase de teste. Completa as notas do Distrito Federal, desde 10/2026, que não aparecem no Portal Nacional. É uma busca separada: uma não trava a outra.">
      {q.isLoading && <div className="h-24 animate-pulse rounded-lg bg-superficie-2" aria-label="Carregando" />}
      {q.isError && (
        <p className="text-sm">{(q.error as Error).message}{" "}
          <button className="font-medium text-destaque" onClick={() => q.refetch()}>Tentar de novo</button></p>
      )}
      {e && (
        <>
          <dl>
            <LinhaResumo rotulo="Situação"><SeloIssnet e={e} /></LinhaResumo>
            <LinhaResumo rotulo="Última busca">{formatarDataHora(e.ultima_busca_em)}</LinhaResumo>
            {e.situacao === "erro" && !e.pendente && e.proxima_em && <LinhaResumo rotulo="Nova tentativa">{formatarDataHora(e.proxima_em)}, sozinha</LinhaResumo>}
            <LinhaResumo rotulo="Trazidas só por aqui"><span className="font-num">{notas(e.notas_novas)}</span></LinhaResumo>
            {e.do_df && e.inscricao && <LinhaResumo rotulo="Inscrição (CF/DF)"><span className="font-num">{formatarInscricao(e.inscricao)}</span></LinhaResumo>}
            {e.numeros_faltando && (
              <LinhaResumo rotulo="Números sem resposta">
                <span className="font-num">{e.numeros_faltando}</span>
                <span className="block text-xs text-texto-2">Faltam na sequência das notas emitidas e o ISSNet não devolveu. O sistema pede de novo; confira no site do ISSNet.</span>
              </LinhaResumo>
            )}
            {e.recebidas_falha_desde && (
              <LinhaResumo rotulo="Notas recebidas">
                <span>O ISSNet não responde a consulta desde {formatarData(e.recebidas_falha_desde)}</span>
                <span className="block text-xs text-texto-2">Erro E232 do próprio ISSNet. As recebidas que não chegaram ao Portal Nacional não puderam ser conferidas: confira no site do ISSNet. O sistema tenta de novo sozinho.</span>
              </LinhaResumo>
            )}
            {e.ultimo_erro && <LinhaResumo rotulo="Aviso"><span className="text-cancelada">{e.ultimo_erro}</span></LinhaResumo>}
          </dl>
          {e.do_df && <FormInscricao key={e.inscricao ?? ""} e={e} />}
        </>
      )}
    </Painel>
    </div>
  );
}

function useSalvarInscricao(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (inscricao: string) => api<EmpresaIssnet>(`/api/empresas/${empresaId}/issnet`, { method: "PUT", body: JSON.stringify({ inscricao }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["issnet"] }); toast.success("Inscrição salva. A busca das notas emitidas já entrou na fila."); },
  });
}

function FormInscricao({ e }: { e: EmpresaIssnet }) {
  const [aberto, setAberto] = useState(false);
  const [valor, setValor] = useState("");
  const salvar = useSalvarInscricao(e.empresa_id);
  if (!e.falta_inscricao && !aberto) {
    return <div className="mt-3"><Button variante="fantasma" tamanho="pequeno" onClick={() => setAberto(true)}>{e.inscricao ? "Corrigir inscrição" : "Informar inscrição"}</Button></div>;
  }
  return (
    <form className={cn("mt-4 rounded-xl border p-3.5", e.falta_inscricao ? "border-rejeitada/30 bg-rejeitada-suave" : "border-borda")}
      onSubmit={(ev) => { ev.preventDefault(); if (valor.trim()) salvar.mutate(valor); }}>
      {e.falta_inscricao && (
        <p className="mb-3 text-sm">
          {e.inscricao ? "O ISSNet não reconheceu a inscrição desta empresa." : "Falta a inscrição no CF/DF: ainda não há nota emitida de onde tirá-la."}{" "}
          As notas recebidas são buscadas sem ela.
        </p>
      )}
      <div className="flex flex-wrap items-end gap-2">
        <Campo rotulo="Inscrição no CF/DF" className="min-w-0 flex-1 basis-56" erro={salvar.isError ? (salvar.error as Error).message : undefined}>
          {(p) => <Input {...p} value={valor} onChange={(ev) => setValor(ev.target.value)} inputMode="numeric" placeholder="07.000.000/001-00" className="font-num" autoComplete="off" />}
        </Campo>
        <Button type="submit" variante="primario" disabled={!valor.trim() || salvar.isPending}>
          {salvar.isPending && <Loader2 className="animate-spin" />} Salvar e buscar
        </Button>
        {aberto && <Button variante="fantasma" type="button" onClick={() => setAberto(false)}>Cancelar</Button>}
      </div>
    </form>
  );
}

/** Resumo na Central de Buscas, com as empresas que ainda precisam da inscrição. */
export function ResumoIssnet({ aoNavegar }: { aoNavegar: () => void }) {
  const q = useQuery({ queryKey: ["issnet", "geral"], queryFn: () => api<PainelGeral>("/api/issnet"), refetchInterval: 30_000 });
  const d = q.data;
  if (q.isLoading) return <div className="h-24 animate-pulse rounded-xl bg-superficie-2" />;
  if (q.isError) {
    return (
      <div className="rounded-xl bg-cancelada-suave p-3 text-sm">
        Não foi possível ler a busca do ISSNet. <button className="font-medium text-destaque" onClick={() => q.refetch()}>Tentar de novo</button>
      </div>
    );
  }
  if (!d || d.empresas === 0) return null;
  return (
    <section>
      <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-texto-2">ISSNet do Distrito Federal · em teste</h3>
      <div className="rounded-xl border border-borda bg-superficie p-3.5 text-sm">
        <p><strong className="font-num font-bold">{notas(d.notas_novas)}</strong> {d.notas_novas === 1 ? "trazida" : "trazidas"} direto do ISSNet desde 10/2026, sem esperar o Portal Nacional.</p>
        <p className="mt-1 text-xs text-texto-2">
          {d.em_dia} em dia
          {d.buscando > 0 && ` · ${d.buscando} buscando`}
          {d.na_fila > 0 && ` · ${d.na_fila} na fila`}
        </p>
        <Pendencia itens={d.sem_inscricao} aoNavegar={aoNavegar} tom="alerta" comInscricao
          titulo={(n) => `${n === 1 ? "1 empresa precisa" : `${n} empresas precisam`} da inscrição no CF/DF`}
          ajuda="O sistema usa a inscrição da última nota emitida. Estas empresas não têm nenhuma nota com ela: digite o número aqui, e a busca das emitidas começa na hora. O CF/DF está no cartão de inscrição da empresa." />
        <Pendencia itens={d.sem_autorizacao} aoNavegar={aoNavegar} tom="alerta"
          titulo={(n) => `${n} ${n === 1 ? "empresa" : "empresas"} sem autorização no ISSNet`}
          ajuda="Confira a procuração da empresa para a contabilidade ou cadastre o certificado dela. O sistema tenta de novo a cada 12 horas." />
        <Pendencia itens={d.com_numeros_faltando} aoNavegar={aoNavegar} tom="alerta"
          titulo={(n) => `${n} ${n === 1 ? "empresa" : "empresas"} com números pulados nas notas emitidas`}
          ajuda="O ISSNet não devolveu estes números. Confira no site do ISSNet se as notas existem; se existirem, use Enviar XML em Serviços Prestados." />
        <Pendencia itens={d.recebidas_sem_resposta} aoNavegar={aoNavegar} tom="alerta"
          titulo={(n) => `${n} ${n === 1 ? "empresa" : "empresas"} sem resposta do ISSNet nas notas recebidas`}
          ajuda="O ISSNet responde erro (E232) a toda consulta das notas recebidas por estas empresas. As que não chegaram ao Portal Nacional podem estar faltando: confira no site do ISSNet e, se houver, use Enviar XML. O sistema tenta de novo sozinho." />
        <Pendencia itens={d.com_erro} aoNavegar={aoNavegar} tom="espera"
          titulo={(n) => `${n} ${n === 1 ? "empresa" : "empresas"} com falha do ISSNet`}
          ajuda="A falha é do ISSNet, e o sistema tenta de novo sozinho. Não é preciso fazer nada." />
      </div>
    </section>
  );
}

/** Grupo de empresas com a mesma pendência: o que fazer e, na inscrição, o campo para resolver ali mesmo. */
function Pendencia({ itens, titulo, ajuda, tom, comInscricao, aoNavegar }: {
  itens: EmpresaIssnet[]; titulo: (n: number) => string; ajuda: string; tom: "alerta" | "espera"; comInscricao?: boolean; aoNavegar: () => void;
}) {
  const [aberto, setAberto] = useState(false);
  if (!itens.length) return null;
  const Icone = tom === "alerta" ? AlertTriangle : Clock;
  return (
    <div className="mt-3 border-t border-borda pt-3">
      <button type="button" onClick={() => setAberto((a) => !a)} aria-expanded={aberto} className="flex w-full items-center gap-2 text-left">
        <Icone className={cn("size-4 shrink-0", tom === "alerta" ? "text-rejeitada" : "text-texto-2")} aria-hidden />
        <span className="flex-1">{titulo(itens.length)}</span>
        <ChevronDown className={cn("size-4 shrink-0 text-texto-2 transition-transform", aberto && "rotate-180")} aria-hidden />
      </button>
      {aberto && (
        <>
          <p className="mt-2 text-xs leading-relaxed text-texto-2">{ajuda}</p>
          <ul className="mt-2 max-h-72 overflow-auto rounded-lg border border-borda">
            {itens.map((e) => (
              <li key={e.empresa_id} className="border-b border-borda px-3 py-2 last:border-0">
                <Link to={`/empresas/${e.empresa_id}?empresa=${e.empresa_id}#issnet`} onClick={aoNavegar} className="flex items-center justify-between gap-3 hover:text-destaque">
                  <span className="min-w-0 truncate" title={e.nome}>{e.nome}</span>
                  <span className="shrink-0 font-num text-xs text-texto-2">{formatarDoc(e.cnpj)}</span>
                </Link>
                {comInscricao && <InscricaoRapida e={e} />}
                {e.numeros_faltando && !comInscricao && <p className="mt-0.5 break-words font-num text-xs text-texto-2">{e.numeros_faltando}</p>}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function InscricaoRapida({ e }: { e: EmpresaIssnet }) {
  const [valor, setValor] = useState("");
  const salvar = useSalvarInscricao(e.empresa_id);
  return (
    <form className="mt-1.5" onSubmit={(ev) => { ev.preventDefault(); if (valor.trim()) salvar.mutate(valor); }}>
      <div className="flex items-center gap-2">
        <Input value={valor} onChange={(ev) => setValor(ev.target.value)} inputMode="numeric" placeholder="07.000.000/001-00" autoComplete="off"
          aria-label={`Inscrição no CF/DF de ${e.nome}`} aria-invalid={salvar.isError} className="h-8 min-w-0 flex-1 font-num" />
        <Button type="submit" tamanho="pequeno" disabled={!valor.trim() || salvar.isPending}>
          {salvar.isPending && <Loader2 className="animate-spin" />} Salvar
        </Button>
      </div>
      {salvar.isError && <p role="alert" className="mt-1 text-xs text-cancelada">{(salvar.error as Error).message}</p>}
    </form>
  );
}

/** Aviso nas telas da empresa escolhida, quando há algo a resolver para as notas do ISSNet virem. */
export function PendenciaEmpresa({ empresaId, className }: { empresaId: number; className?: string }) {
  const { data: e } = useQuery({ queryKey: ["issnet", empresaId], queryFn: () => api<EmpresaIssnet>(`/api/empresas/${empresaId}/issnet`) });
  if (!e?.do_df) return null;
  const texto = e.falta_inscricao && !e.simples ? "Falta a inscrição no CF/DF desta empresa: sem ela, as notas emitidas no ISSNet não são buscadas."
    : e.situacao === "sem_autorizacao" ? "O sistema está sem autorização para buscar as notas desta empresa no ISSNet do DF." : null;
  if (!texto) return null;
  return (
    <div role="status" className={cn("flex items-start gap-2.5 rounded-xl border border-rejeitada/25 bg-rejeitada-suave px-3.5 py-2.5 text-sm leading-relaxed", className)}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-rejeitada" aria-hidden />
      <p>{texto} <Link className="font-medium text-destaque underline" to={`/empresas/${empresaId}?empresa=${empresaId}#issnet`}>Resolver</Link></p>
    </div>
  );
}
