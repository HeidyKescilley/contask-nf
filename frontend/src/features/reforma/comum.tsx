import { Building2, FlaskConical } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { AbasNav } from "@/components/ui/abas";
import { Selo } from "@/components/selos";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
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
    { chave: "precificacao", para: "/reforma/precificacao", rotulo: "Precificação" },
  ];
  return (
    <AbasNav rotulo="Ferramentas da reforma tributária"
      itens={itens.map((i) => ({ ...i, ativa: i.para === "/reforma" ? pathname === "/reforma" : pathname.startsWith(i.para) }))} />
  );
}

export interface Escopo {
  /** CNPJ e id que filtram a tela; vazios quando valem todas as empresas. */
  cnpj: string | null; id: number | null; nome: string | null;
  pronto: boolean; todas: boolean; verTodas: (v: boolean) => void; varias: boolean;
}

/** As telas da reforma seguem a empresa escolhida no topo, com a opção de ver todas. Trocar de empresa volta para ela.
 *  A conta só da reforma não tem empresas cadastradas: nada é filtrado por aqui. */
export function useEscopo(): Escopo {
  const soReforma = useSoReforma();
  const { empresa, empresas, carregando } = useEmpresaSelecionada(!soReforma);
  const [todas, verTodas] = useState(false);
  useEffect(() => { verTodas(false); }, [empresa?.id]);
  const varias = !soReforma && empresas.length > 1;
  const filtra = varias && !todas && !!empresa;
  return {
    cnpj: filtra ? empresa.cnpj : null, id: filtra ? empresa.id : null, nome: empresa ? nomeExibicao(empresa) : null,
    pronto: soReforma || (!carregando && (empresas.length === 0 || !!empresa)), todas, verTodas, varias,
  };
}

export function BarraEscopo({ e, rotulo }: { e: Escopo; rotulo: string }) {
  if (!e.varias || !e.nome) return null;
  return (
    <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" data-escopo>
      <span className="flex min-w-0 items-center gap-2">
        <Building2 className="size-4 shrink-0 text-texto-2" aria-hidden />
        <span className="min-w-0"><span className="text-texto-2">{rotulo} </span><strong className="break-words">{e.todas ? "todas as empresas" : e.nome}</strong></span>
      </span>
      <button type="button" onClick={() => e.verTodas(!e.todas)} className="min-h-9 font-medium text-destaque hover:underline">
        {e.todas ? `Ver só ${e.nome}` : "Ver todas as empresas"}
      </button>
    </div>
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
