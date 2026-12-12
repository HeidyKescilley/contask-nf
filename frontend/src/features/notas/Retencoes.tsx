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

function Valor({ tipo, v, base }: { tipo: Tipo; v: number; base: number | null }) {
  const fora = foraDoPadrao(tipo, v, base);
  const conteudo = (
    <span className={cn("whitespace-nowrap tabular-nums", fora && "rounded bg-rejeitada-suave px-1 text-rejeitada")}>
      {num(v)}{base ? <> <span className={cn(!fora && "text-texto-2")}>({pct(aliquota(v, base))})</span></> : null}
    </span>
  );
  if (!fora) return conteudo;
  return <Dica texto={`${ROTULO[tipo]} com alíquota fora do padrão: ${pct(aliquota(v, base))} sobre o valor do serviço (o usual é ${PADRAO[tipo].texto}). Confira o preenchimento.`} lado="top">{conteudo}</Dica>;
}

const Nada = () => <span className="text-texto-2">—</span>;

export interface ValoresRet { ret_pis: number | null; ret_cofins: number | null; ret_csll: number | null; ret_irrf: number | null; ret_iss: number | null }

/** Coluna CRF: só o total (alíquota). PIS, COFINS e CSLL aparecem ao passar o mouse (na linha de totais, também ao focar ou tocar).
 *  Na nota, o painel de detalhes mostra tudo.
 *  `soma`: linha de totais, com a alíquota média sobre o valor das notas autorizadas do filtro. */
export function CelulaCrf({ r, base, soma = false }: { r: ValoresRet; base: number | null; soma?: boolean }) {
  const partes = ([["pis", r.ret_pis], ["cofins", r.ret_cofins], ["csll", r.ret_csll]] as const).map(([t, v]) => ({ t, v: Number(v ?? 0) }));
  const total = partes.reduce((a, x) => a + x.v, 0);
  if (!total) return <Nada />;
  // Com o detalhe escondido, o destaque do total também avisa quando só um dos impostos está fora do padrão
  const fora = soma ? [] : partes.filter((x) => foraDoPadrao(x.t, x.v, base));
  const alerta = !soma && (fora.length > 0 || foraDoPadrao("crf", total, base));
  const detalhe = (
    <div className="min-w-44">
      <table className="w-full font-num text-xs tabular-nums">
        <tbody>
          {partes.map(({ t, v }) => (
            <tr key={t} className={cn(fora.some((x) => x.t === t) && "font-semibold")}>
              <th scope="row" className="pr-4 text-left font-sans font-normal">{ROTULO[t]}</th>
              <td className="text-right">{v ? num(v) : "—"}</td>
              <td className="pl-2 text-right opacity-75">{v && base ? pct(aliquota(v, base)) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {soma && base ? <p className="mt-1 border-t border-current/20 pt-1">Percentual sobre R$ {num(base)}, o total das notas autorizadas do filtro.</p> : null}
      {alerta && <p className="mt-1 border-t border-current/20 pt-1">Fora do padrão: {fora.length ? fora.map((x) => `${ROTULO[x.t]} (o usual é ${PADRAO[x.t].texto})`).join(", ") : `o usual é ${PADRAO.crf.texto}`}. Confira o preenchimento.</p>}
    </div>
  );
  return (
    <Dica texto={detalhe} lado="top" toque={soma}>
      <span tabIndex={soma ? 0 : undefined} className={cn("cursor-help rounded font-medium tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-destaque",
        !soma && "whitespace-nowrap", alerta && "bg-rejeitada-suave px-1 text-rejeitada")}>
        {num(total)}{base ? <> <span className={cn("font-normal", !alerta && "text-texto-2")}>({pct(aliquota(total, base))})</span></> : null}
      </span>
    </Dica>
  );
}

export function CelulaRet({ tipo, v, base }: { tipo: "iss" | "irrf"; v: number | null; base: number | null }) {
  const x = Number(v ?? 0);
  return x ? <Valor tipo={tipo} v={x} base={base} /> : <Nada />;
}
