import { AlertTriangle, BadgeCheck, ListChecks, Lock } from "lucide-react";
import { Selo } from "@/components/selos";
import { cn } from "@/lib/utils";

/** Prazo, requisitos e consequências de uma classificação tributária (backend/app/consulta/condicoes.py). */
export interface CondicoesUso {
  nivel: "regra" | "condicao" | "restrita"; resumo: string; exige: string[]; atencao: string[]; base: string;
}

/** Diz, ao lado da alíquota, se ela vale para todos ou só para quem cumpre requisitos. */
export function SeloCondicao({ c }: { c: CondicoesUso | null }) {
  if (!c) return <Selo tom="ok" icone={BadgeCheck}>Tributação integral</Selo>;
  if (c.nivel === "regra") return <Selo tom="ok" icone={BadgeCheck}>Regra da atividade</Selo>;
  if (c.nivel === "condicao") return <Selo tom="alerta" icone={ListChecks}>Só com requisitos</Selo>;
  return <Selo tom="erro" icone={Lock}>Só casos específicos</Selo>;
}

/** As condições ficam abertas na tela: quem lê a alíquota precisa ler o requisito junto. */
export function Condicoes({ c, lei, className }: { c: CondicoesUso | null; lei?: { curto: string; texto: string } | null; className?: string }) {
  if (!c && !lei) return null;
  const alerta = c && c.nivel !== "regra";
  return (
    <div className={cn("text-sm leading-relaxed", className)}>
      {c && (
        <div className={cn("rounded-xl px-3.5 py-3", alerta ? "bg-rejeitada-suave" : "bg-superficie-2/70")}>
          <p className="flex items-start gap-2 font-bold">
            {alerta && <AlertTriangle className="mt-1 size-4 shrink-0 text-rejeitada" aria-hidden />}
            <span>{c.resumo}</span>
          </p>
          {c.exige.length > 0 && (
            <>
              <p className="mt-2.5 text-xs font-bold text-texto-2">Para usar</p>
              <ul className="mt-1 list-disc space-y-1 pl-5">{c.exige.map((t) => <li key={t}>{t}</li>)}</ul>
            </>
          )}
          {c.atencao.length > 0 && (
            <>
              <p className="mt-2.5 text-xs font-bold text-texto-2">Atenção</p>
              <ul className="mt-1 list-disc space-y-1 pl-5">{c.atencao.map((t) => <li key={t}>{t}</li>)}</ul>
            </>
          )}
        </div>
      )}
      <p className="mt-2 text-xs text-texto-2">Base legal: {c?.base ?? `LC 214/2025, ${lei?.curto}`}</p>
      {lei?.texto && (
        <details className="mt-1 text-xs">
          <summary className="cursor-pointer text-destaque">Ver o trecho da lei na tabela da Receita ({lei.curto})</summary>
          <p className="mt-1 whitespace-pre-line leading-relaxed text-texto-2">{lei.texto}</p>
        </details>
      )}
    </div>
  );
}
