import { FlaskConical } from "lucide-react";
import { useLocation } from "react-router-dom";
import { AbasNav } from "@/components/ui/abas";
import { Selo } from "@/components/selos";
import { useSoReforma } from "@/lib/sessao";

/** Abas do módulo Reforma tributária: a mesma faixa em todas as telas dele. */
export function NavReforma() {
  const { pathname } = useLocation();
  // A conta só da reforma já tem as ferramentas no menu
  const soReforma = useSoReforma();
  if (soReforma) return null;
  const itens = [
    { chave: "inicio", para: "/reforma", rotulo: "Início" },
    { chave: "simulador", para: "/reforma/simulador", rotulo: "Simulador 2027" },
    { chave: "produtos", para: "/reforma/produtos", rotulo: "Consulta de produtos" },
    { chave: "fornecedores", para: "/reforma/fornecedores", rotulo: "Check-up de fornecedor" },
    { chave: "creditos", para: "/reforma/creditos", rotulo: "Monitor de créditos" },
  ];
  return (
    <AbasNav rotulo="Ferramentas da reforma tributária"
      itens={itens.map((i) => ({ ...i, ativa: i.para === "/reforma" ? pathname === "/reforma" : pathname.startsWith(i.para) }))} />
  );
}

export function SeloTeste() {
  // Quem contratou só a reforma paga por ela: o aviso de teste é do módulo dentro do sistema completo
  const soReforma = useSoReforma();
  if (soReforma) return null;
  return <Selo tom="destaque" icone={FlaskConical}>Em teste</Selo>;
}

export const pct = (v: number | null | undefined, casas = 2) =>
  v === null || v === undefined ? "—" : `${v.toLocaleString("pt-BR", { maximumFractionDigits: casas })}%`;

export const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

/** Faixa do check-up de fornecedor: A e B bons, C atenção, D e E risco. Sempre com a letra escrita (nunca só a cor). */
export const TOM_FAIXA: Record<string, "ok" | "alerta" | "erro" | "neutro"> = { A: "ok", B: "ok", C: "alerta", D: "erro", E: "erro" };

export const AVISO_SIMULACAO =
  "Simulação com as regras conhecidas da reforma (LC 214/2025) e alíquotas de referência. Não substitui a análise de um contador.";
