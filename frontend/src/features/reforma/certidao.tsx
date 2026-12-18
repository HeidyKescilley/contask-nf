import {
  CircleDashed, CircleMinus, Clock, FileCheck2, FileClock, FileQuestion, FileWarning, FileX2, Loader2, type LucideIcon,
} from "lucide-react";
import { Selo } from "@/components/selos";
import { formatarData } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { Medidor } from "./Medidor";
import { TOM_FAIXA } from "./comum";

export interface Certidao {
  resultado: string; nome: string; data: string; validade: string | null; protocolo: string | null; tem_pdf: boolean; vencida: boolean;
}
/** O que a tela precisa para mostrar a certidão: vale para o cartão do check-up e para a tabela das notas. */
export interface ComCertidao {
  cnd: Certidao | null; cnd_consultando: boolean; cnd_erro: string | null; eliminatorio: string | null;
}

interface Resultado { id: string; tom: "ok" | "alerta" | "erro" | "neutro" | "destaque"; icone: LucideIcon; rotulo: string; texto: string }

/** Resultado da certidão em poucas palavras. O mesmo texto em todas as telas, sempre com ícone (nunca só a cor). */
const RESULTADOS: Record<string, Resultado> = {
  negativa: { id: "negativa", tom: "ok", icone: FileCheck2, rotulo: "Negativa", texto: "Sem débitos federais" },
  positiva_efeito_negativa: { id: "positiva_efeito_negativa", tom: "alerta", icone: FileWarning, rotulo: "Positiva com efeitos de negativa", texto: "Deve, mas está parcelado ou suspenso" },
  negativa_nao_renovada: { id: "negativa_nao_renovada", tom: "alerta", icone: FileClock, rotulo: "Negativa, não renovada", texto: "Ainda vale, mas a Receita não liberou uma nova" },
  efeito_negativa_nao_renovada: { id: "efeito_negativa_nao_renovada", tom: "alerta", icone: FileClock, rotulo: "Positiva com efeitos, não renovada", texto: "Ainda vale, mas a Receita não liberou uma nova" },
  positiva: { id: "positiva", tom: "erro", icone: FileX2, rotulo: "Positiva", texto: "Com débitos federais em aberto" },
  nao_liberada: { id: "nao_liberada", tom: "erro", icone: FileX2, rotulo: "Não liberada", texto: "Há pendência; a Receita não informa qual" },
  nao_contribuinte: { id: "nao_contribuinte", tom: "neutro", icone: CircleMinus, rotulo: "Não contribuinte", texto: "A Receita não trata este CNPJ como contribuinte" },
};
const OUTROS: Record<string, Resultado> = {
  emitindo: { id: "emitindo", tom: "destaque", icone: Loader2, rotulo: "Emitindo", texto: "Leva até 1 minuto" },
  fila: { id: "fila", tom: "neutro", icone: Clock, rotulo: "Na fila", texto: "O check-up começa sozinho" },
  vencida: { id: "vencida", tom: "alerta", icone: FileClock, rotulo: "Vencida", texto: "Emita uma nova" },
  falhou: { id: "falhou", tom: "alerta", icone: FileQuestion, rotulo: "Não saiu", texto: "Tente de novo; não foi descontada" },
  dispensada: { id: "dispensada", tom: "neutro", icone: CircleMinus, rotulo: "Não consultada", texto: "O CNPJ já tem um impedimento" },
  sem: { id: "sem", tom: "neutro", icone: CircleDashed, rotulo: "Sem certidão", texto: "Faça o check-up" },
};
/** Ordem do filtro: do que pede mais atenção para o que está certo. */
export const ORDEM_CERTIDAO = ["positiva", "nao_liberada", "vencida", "falhou", "positiva_efeito_negativa", "efeito_negativa_nao_renovada",
  "negativa_nao_renovada", "negativa", "nao_contribuinte", "dispensada", "sem", "fila", "emitindo"];
export const rotuloCertidao = (id: string) => (RESULTADOS[id] ?? OUTROS[id])?.rotulo ?? id;

export function resultadoCertidao(c: ComCertidao | null, fila?: string | null): Resultado {
  if (c?.cnd_consultando || fila === "fazendo") return OUTROS.emitindo;
  if (fila === "fila") return OUTROS.fila;
  if (c?.cnd) return c.cnd.vencida ? OUTROS.vencida : RESULTADOS[c.cnd.resultado] ?? OUTROS.sem;
  if (c?.eliminatorio) return OUTROS.dispensada;
  return c?.cnd_erro ? OUTROS.falhou : OUTROS.sem;
}

export function SeloCertidao({ c, fila, detalhe, className }: { c: ComCertidao | null; fila?: string | null; detalhe?: boolean; className?: string }) {
  const r = resultadoCertidao(c, fila);
  return (
    <span className={cn("inline-flex flex-col items-start gap-0.5", className)} data-certidao={r.id}>
      <Selo tom={r.tom} icone={r.icone} className={cn("h-auto min-h-6 whitespace-normal py-0.5 text-left", r.id === "emitindo" && "[&_svg]:animate-spin")}>
        <span className="sr-only">Certidão: </span>{r.rotulo}
      </Selo>
      {detalhe && (
        <span className="text-xs leading-snug text-texto-2">
          {r.texto}{c?.cnd?.validade && r.id !== "emitindo" && r.id !== "fila" ? `${r.id === "vencida" ? ". Venceu em" : ". Até"} ${formatarData(c.cnd.validade)}` : ""}
        </span>
      )}
    </span>
  );
}

/** Nos cartões e na tabela: o medidor pequeno com a faixa escrita embaixo. */
export function Nota({ nota, faixa, consultando }: { nota: number | null; faixa: string | null; consultando?: boolean }) {
  const tom = faixa ? TOM_FAIXA[faixa] : null;
  return (
    <span className="inline-flex w-20 shrink-0 flex-col items-center gap-0.5">
      <Medidor nota={nota} faixa={faixa} consultando={consultando} />
      {consultando ? <span className="text-[11px] font-bold leading-4 text-destaque">emitindo</span>
        : nota !== null && faixa && (
          <span className={cn("text-[11px] font-bold leading-4", tom === "ok" ? "text-autorizada" : tom === "alerta" ? "text-rejeitada" : "text-cancelada")}>faixa {faixa}</span>
        )}
    </span>
  );
}
