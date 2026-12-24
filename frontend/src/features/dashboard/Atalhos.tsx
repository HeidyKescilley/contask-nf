import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { Esqueleto } from "@/components/estados";
import { api } from "@/lib/api";
import { monitor } from "@/lib/monitoramento";
import { cn } from "@/lib/utils";
import { FUNCOES, type Funcao } from "./funcoes";

interface Resposta { mais_usadas: { id: string; vezes: number }[]; sugeridas: { id: string; por: string | null }[] }

/** O que a pessoa mais usa (últimos 90 dias) e o que combina com isso. Os dados vêm de /api/uso/funcoes. */
export function Atalhos() {
  const q = useQuery({ queryKey: ["funcoes-do-usuario"], queryFn: () => api<Resposta>("/api/uso/funcoes"), staleTime: 10 * 60_000 });
  if (q.isLoading) return <div className="grid grid-cols-1 gap-4 lg:grid-cols-2"><Esqueleto className="h-48" /><Esqueleto className="h-48" /></div>;
  if (q.isError || !q.data) return null; // atalho é ajuda: sem ele, a tela segue normal
  const mais = q.data.mais_usadas.filter((f) => FUNCOES[f.id]).slice(0, 6);
  const sug = q.data.sugeridas.filter((f) => FUNCOES[f.id]);
  if (!mais.length && !sug.length) return null;
  const dois = mais.length > 0 && sug.length > 0;
  return (
    <div className={cn("grid grid-cols-1 gap-4", dois && "lg:grid-cols-2")}>
      {mais.length > 0 && (
        <section aria-labelledby="t-mais" className="rounded-2xl border border-borda bg-superficie p-4 shadow-1 sm:p-5">
          <h2 id="t-mais" className="text-[15px] font-bold">O que você mais usa</h2>
          <ul className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {mais.map((f) => <li key={f.id}><Atalho f={FUNCOES[f.id]} /></li>)}
          </ul>
        </section>
      )}
      {sug.length > 0 && (
        <section aria-labelledby="t-sug" className="rounded-2xl border border-borda bg-superficie p-4 shadow-1 sm:p-5">
          <h2 id="t-sug" className="flex items-center gap-2 text-[15px] font-bold"><Sparkles className="size-4 text-destaque" aria-hidden /> Você pode gostar</h2>
          <ul className={cn("mt-3 grid grid-cols-1 gap-2", !dois && "sm:grid-cols-2")}>
            {sug.map((s) => (
              <li key={s.id}>
                <Atalho f={FUNCOES[s.id]} motivo={s.por && FUNCOES[s.por] ? `Combina com ${FUNCOES[s.por].rotulo.toLowerCase()}, que você usa` : undefined} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Atalho({ f, motivo }: { f: Funcao; motivo?: string }) {
  const usar = () => monitor.acao("atalho_inicio", { destino: f.rota, sugerida: !!motivo });
  const Icone = f.icone;
  return (
    <Link to={f.rota} onClick={usar} className="group flex items-center gap-3 rounded-xl border border-borda px-3 py-2.5 transition-colors duration-150 hover:border-borda-forte hover:bg-superficie-2">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-destaque-suave text-destaque"><Icone className="size-4" aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{f.rotulo}</span>
        <span className="block truncate text-xs text-texto-2">{motivo ?? f.descricao}</span>
      </span>
      <ArrowRight className="size-4 shrink-0 text-texto-2 transition-transform duration-150 group-hover:translate-x-0.5" aria-hidden />
    </Link>
  );
}
