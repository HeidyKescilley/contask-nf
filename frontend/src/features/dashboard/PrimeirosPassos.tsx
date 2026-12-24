import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Circle, Rocket, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { monitor } from "@/lib/monitoramento";
import { cn } from "@/lib/utils";

interface Passo { id: string; titulo: string; ajuda: string; link: string; opcional: boolean; feito: boolean }
interface Resposta { passos: Passo[]; feitos?: number; total?: number; concluido?: boolean }

const CHAVE = "contask:primeiros-passos-fechado";

/** Roteiro de ativação do teste grátis (GET /api/uso/primeiros-passos). Some fora do teste, quando tudo foi feito
 *  ou quando a pessoa fecha. Cada passo é conferido no servidor, nada é marcado à mão. */
export function PrimeirosPassos({ className }: { className?: string }) {
  const [fechado, setFechado] = useState(() => localStorage.getItem(CHAVE) === "1");
  const q = useQuery({ queryKey: ["primeiros-passos"], queryFn: () => api<Resposta>("/api/uso/primeiros-passos"),
    staleTime: 60_000, enabled: !fechado });
  const d = q.data;
  if (fechado || !d || !d.passos.length || d.concluido) return null; // ajuda: com erro ou carregando, não aparece
  const proximo = d.passos.find((p) => !p.feito && !p.opcional) ?? d.passos.find((p) => !p.feito);
  const fechar = () => { localStorage.setItem(CHAVE, "1"); setFechado(true); };
  const pct = d.total ? Math.round(((d.feitos ?? 0) / d.total) * 100) : 0;
  return (
    <section aria-labelledby="pp-titulo" className={cn("rounded-2xl border border-borda bg-superficie p-4 shadow-1 sm:p-5", className)}>
      <div className="flex items-start gap-3">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-destaque-suave text-destaque">
          <Rocket className="size-5" aria-hidden />
        </div>
        <div className="min-w-0 flex-1">
          <h2 id="pp-titulo" className="text-[15px] font-bold tracking-tight">Primeiros passos no Contask NF</h2>
          <p className="mt-0.5 text-sm text-texto-2">{d.feitos} de {d.total} feitos. Cada passo é marcado sozinho quando você conclui.</p>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-superficie-2" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Progresso dos primeiros passos">
            <div className="h-full rounded-full bg-primaria transition-[width] duration-300" style={{ width: `${pct}%` }} />
          </div>
        </div>
        <Button variante="fantasma" tamanho="icone" className="size-8" aria-label="Fechar os primeiros passos" onClick={fechar}><X className="size-4" /></Button>
      </div>
      <ol className="mt-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {d.passos.map((p) => {
          const atual = p === proximo;
          return (
            <li key={p.id}>
              <Link to={p.link} onClick={() => monitor.acao("primeiro_passo", { passo: p.id, feito: p.feito })}
                className={cn("flex h-full items-start gap-2.5 rounded-xl border p-3 text-sm transition-colors hover:bg-superficie-2",
                  atual ? "border-destaque/40 bg-destaque-suave" : "border-borda")}>
                {p.feito ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-autorizada" aria-hidden /> : <Circle className="mt-0.5 size-4 shrink-0 text-texto-2" aria-hidden />}
                <span className="min-w-0">
                  <span className={cn("block font-medium", p.feito && "text-texto-2 line-through decoration-texto-2")}>
                    {p.titulo}{p.opcional && <span className="font-normal text-texto-2"> (opcional)</span>}
                    <span className="sr-only">{p.feito ? ": feito" : ": a fazer"}</span>
                  </span>
                  {!p.feito && <span className="mt-0.5 block text-xs text-texto-2">{p.ajuda}</span>}
                  {atual && <span className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-destaque">Fazer agora <ArrowRight className="size-3.5" aria-hidden /></span>}
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
