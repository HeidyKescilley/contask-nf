import { Dica } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

/** Conferência de retenções: valor retido e, entre parênteses, a alíquota calculada sobre o valor do serviço. */

type Tipo = "pis" | "cofins" | "csll" | "crf" | "iss" | "irrf";
const PADRAO: Record<Tipo, { aceitas: number[]; texto: string } | { faixa: [number, number]; texto: string }> = {
  pis: { aceitas: [0.65], texto: "0,65%" },
  cofins: { aceitas: [3], texto: "3,00%" },
  csll: { aceitas: [1], texto: "1,00%" },
  crf: { aceitas: [4.65, 3.65, 1, 0.65, 3, 1.65, 4], texto: "4,65% (PIS 0,65 + COFINS 3,00 + CSLL 1,00)" },
  irrf: { aceitas: [1.5, 1], texto: "1,50% ou 1,00%" },
  iss: { faixa: [2, 5], texto: "entre 2,00% e 5,00%" },
};

const num = (v: number) => v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const aliquota = (v: number, base: number | null) => (base ? (v / base) * 100 : null);
const pct = (a: number | null) => (a === null ? "" : `${num(a)}%`);

/** Fora do padrão quando nem a alíquota (±0,01 p.p.) nem o valor (±R$ 0,02) batem com as alíquotas usuais. */
export function foraDoPadrao(tipo: Tipo, v: number, base: number | null): boolean {
  if (!v || !base) return false;
  const a = (v / base) * 100;
  const p = PADRAO[tipo];
  if ("faixa" in p) return a < p.faixa[0] - 0.01 || a > p.faixa[1] + 0.01;
  return !p.aceitas.some((x) => Math.abs(a - x) <= 0.01 || Math.abs(v - (base * x) / 100) <= 0.02);
}

const ROTULO: Record<Tipo, string> = { pis: "PIS", cofins: "COFINS", csll: "CSLL", crf: "CRF", iss: "ISS", irrf: "IRRF" };

function Valor({ tipo, v, base, forte }: { tipo: Tipo; v: number; base: number | null; forte?: boolean }) {
  const fora = foraDoPadrao(tipo, v, base);
  const conteudo = (
    <span className={cn("whitespace-nowrap tabular-nums", forte && "font-medium", fora && "rounded bg-rejeitada-suave px-1 text-rejeitada")}>
      {num(v)}{base ? <> <span className={cn(!fora && "text-texto-2")}>({pct(aliquota(v, base))})</span></> : null}
    </span>
  );
  if (!fora) return conteudo;
  return <Dica texto={`${ROTULO[tipo]} com alíquota fora do padrão: ${pct(aliquota(v, base))} sobre o valor do serviço (o usual é ${PADRAO[tipo].texto}). Confira o preenchimento.`} lado="top">{conteudo}</Dica>;
}

const Nada = () => <span className="text-texto-2">—</span>;

export interface ValoresRet { ret_pis: number | null; ret_cofins: number | null; ret_csll: number | null; ret_irrf: number | null; ret_iss: number | null }

/** Coluna CRF: total (alíquota) e, abaixo, PIS, COFINS e CSLL separados. */
export function CelulaCrf({ r, base }: { r: ValoresRet; base: number | null }) {
  if (r.ret_pis === null && r.ret_cofins === null && r.ret_csll === null) return <Nada />;
  const pis = Number(r.ret_pis ?? 0), cof = Number(r.ret_cofins ?? 0), csll = Number(r.ret_csll ?? 0);
  const total = pis + cof + csll;
  if (!total) return <Nada />;
  return (
    <div className="space-y-0.5">
      <Valor tipo="crf" v={total} base={base} forte />
      <div className="flex flex-col text-[11px] leading-4 text-texto-2">
        {([["pis", pis], ["cofins", cof], ["csll", csll]] as const).map(([t, v]) => (
          <span key={t} className="whitespace-nowrap"><span className="inline-block w-12">{ROTULO[t]}</span>{v ? <Valor tipo={t} v={v} base={base} /> : "—"}</span>
        ))}
      </div>
    </div>
  );
}

export function CelulaRet({ tipo, v, base }: { tipo: "iss" | "irrf"; v: number | null; base: number | null }) {
  const x = Number(v ?? 0);
  return x ? <Valor tipo={tipo} v={x} base={base} /> : <Nada />;
}
