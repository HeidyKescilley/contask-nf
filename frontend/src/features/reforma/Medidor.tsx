import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Medidor em arco da nota do fornecedor (0 a 100): vermelho até 49, âmbar de 50 a 69, verde de 70 em diante.
 * Os cortes são os das faixas em backend/app/reforma/fornecedor.py (E e D, C, B e A). O mesmo desenho está em site/reforma-tributaria.
 */
const TRECHOS = [
  { de: 0, ate: 50, cor: "stroke-cancelada" },
  { de: 50, ate: 70, cor: "stroke-[var(--accent-500)]" },
  { de: 70, ate: 100, cor: "stroke-autorizada" },
];
const RAIO = 84, FOLGA = 3.4; // a folga deixa o vão entre os trechos, contando as pontas redondas

const ponto = (v: number) => {
  const a = Math.PI * (1 - v / 100);
  return `${(100 + RAIO * Math.cos(a)).toFixed(2)} ${(100 - RAIO * Math.sin(a)).toFixed(2)}`;
};
const arco = (de: number, ate: number) => `M ${ponto(de)} A ${RAIO} ${RAIO} 0 0 1 ${ponto(ate)}`;

export function Medidor({ nota, faixa, consultando, grande }: { nota: number | null; faixa: string | null; consultando?: boolean; grande?: boolean }) {
  const valor = consultando ? null : nota;
  const rotulo = consultando ? "Emitindo a certidão" : valor === null ? "Sem nota: falta a certidão" : `Nota ${valor} de 100, faixa ${faixa}`;
  return (
    <span role="img" aria-label={rotulo} className={cn("relative block shrink-0", grande ? "w-56" : "w-20")}>
      <svg viewBox="0 0 200 112" className="block w-full" aria-hidden>
        {TRECHOS.map((t) => {
          const de = t.de === 0 ? 0 : t.de + FOLGA, ate = t.ate === 100 ? 100 : t.ate - FOLGA;
          const cheio = valor === null || valor < t.de ? null : Math.max(de + 0.1, Math.min(ate, valor));
          return (
            <g key={t.de} fill="none" strokeWidth={14} strokeLinecap="round">
              <path d={arco(de, ate)} className="stroke-borda" />
              {cheio !== null && <path d={arco(de, cheio)} className={t.cor} />}
            </g>
          );
        })}
        {valor !== null && (
          <text x="100" y={grande ? 84 : 98} textAnchor="middle" className="fill-texto font-num font-bold" fontSize={grande ? 52 : 58} letterSpacing="-1.5">{valor}</text>
        )}
        {grande && valor !== null && <text x="100" y="106" textAnchor="middle" className="fill-texto-2" fontSize="15">de 100</text>}
      </svg>
      {valor === null && (
        <span className={cn("absolute inset-x-0 bottom-0 flex justify-center font-bold text-texto-2", grande ? "pb-3 text-base" : "text-[11px] leading-4")}>
          {consultando ? <Loader2 className={cn("animate-spin text-destaque", grande ? "size-8" : "size-5")} aria-hidden /> : "sem nota"}
        </span>
      )}
    </span>
  );
}

/** Onde a nota cai, com a letra e o texto: a cor nunca informa sozinha. */
export function EscalaFaixas({ faixa }: { faixa: string | null }) {
  const itens = [
    { f: "E", t: "0 a 29" }, { f: "D", t: "30 a 49" }, { f: "C", t: "50 a 69" }, { f: "B", t: "70 a 84" }, { f: "A", t: "85 a 100" },
  ];
  const cor = (f: string) => (f === "A" || f === "B" ? "bg-autorizada" : f === "C" ? "bg-[var(--accent-500)]" : "bg-cancelada");
  return (
    <ol className="grid w-full max-w-md grid-cols-5 gap-1.5 text-center text-[11px] leading-4" aria-label="Faixas da nota">
      {itens.map((i) => {
        const aqui = i.f === faixa;
        return (
          <li key={i.f} aria-current={aqui || undefined} className={cn("rounded-lg px-1 pb-1.5 pt-1", aqui ? "bg-superficie-2 text-texto" : "text-texto-2")}>
            <span className={cn("mx-auto mb-1 block h-1.5 rounded-full", cor(i.f), !aqui && "opacity-30")} aria-hidden />
            <b className="block text-sm">{i.f}</b>{i.t}
          </li>
        );
      })}
    </ol>
  );
}
