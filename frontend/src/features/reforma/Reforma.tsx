import { ArrowRight, Calculator, PackageSearch, ShieldCheck, Tag, Wallet, type LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { Cabecalho } from "@/components/estados";
import { Aviso } from "@/components/ui/campos";
import { useSoReforma } from "@/lib/sessao";
import { cn } from "@/lib/utils";
import { NavReforma, SeloTeste } from "./comum";

const FERRAMENTAS: { rota: string; icone: LucideIcon; titulo: string; texto: string; quando: string }[] = [
  { rota: "/reforma/simulador", icone: Calculator, titulo: "Simulador 2027",
    texto: "Envie as notas de um ano (compras, vendas e serviços) e veja quanto a empresa pagaria de CBS e IBS com os créditos, comparado ao PIS e à COFINS de hoje. Sai em PDF para levar ao cliente.",
    quando: "Planejamento e conversa com o cliente" },
  { rota: "/reforma/produtos", icone: PackageSearch, titulo: "Consulta de produtos",
    texto: "Busque pelo NCM ou pelo nome do produto: classificação (cClassTrib), CST do IBS e da CBS, redução, alíquota zero e Imposto Seletivo, pela tabela oficial da Receita.",
    quando: "Cadastro de produtos e conferência de notas" },
  { rota: "/reforma/fornecedores", icone: ShieldCheck, titulo: "Check-up de fornecedor",
    texto: "Um CNPJ ou vários de uma vez, pelos XMLs de compra. A certidão de débitos (CND) sai sozinha e vira uma nota de risco. Na reforma, o seu crédito depende de o fornecedor pagar o imposto.",
    quando: "Antes de fechar compras grandes" },
  { rota: "/reforma/creditos", icone: Wallet, titulo: "Monitor de créditos",
    texto: "CBS e IBS destacados nas notas de entrada de cada fornecedor e quanto está em fornecedores de risco. Quando a Receita liberar a apuração assistida, mostra o crédito já liberado.",
    quando: "Acompanhamento mensal (prévia)" },
  { rota: "/reforma/precificacao", icone: Tag, titulo: "Precificação",
    texto: "Quanto cobrar em 2027 para manter o lucro em reais de hoje, com a CBS e o IBS por fora e o crédito das compras. Os preços vêm das NF-e de venda e o custo das NF-e de entrada.",
    quando: "Tabela de preços para 2027" },
];

export function Reforma() {
  const soReforma = useSoReforma();
  // O monitor usa as notas que o Contask NF busca: a conta só da reforma não tem empresas
  const ferramentas = soReforma ? ["/reforma/fornecedores", "/reforma/simulador", "/reforma/produtos"].map((r) => FERRAMENTAS.find((f) => f.rota === r)!) : FERRAMENTAS;
  return (
    <>
      <Cabecalho titulo="Reforma tributária"
        descricao="Ferramentas para preparar as empresas para a CBS e o IBS: o que muda no imposto, nos produtos e nos fornecedores."
        acoes={<SeloTeste />} />
      <NavReforma />
      <div className={cn("grid gap-4 md:grid-cols-2", soReforma && "xl:grid-cols-3")}>
        {ferramentas.map((f) => (
          <Link key={f.rota} to={f.rota}
            className="group flex flex-col rounded-2xl border border-borda bg-superficie p-5 transition-[border-color,transform] duration-150 hover:-translate-y-0.5 hover:border-destaque/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-destaque">
            <div className="mb-3 flex items-center gap-3">
              <span className="flex size-10 items-center justify-center rounded-xl bg-destaque-suave text-destaque">
                <f.icone className="size-5" aria-hidden />
              </span>
              <h2 className="text-lg font-bold">{f.titulo}</h2>
            </div>
            <p className="flex-1 text-sm leading-relaxed text-texto-2">{f.texto}</p>
            <div className="mt-4 flex items-center justify-between gap-3 text-sm">
              <span className="text-xs text-texto-2">{f.quando}</span>
              <span className="inline-flex items-center gap-1 font-medium text-destaque">
                Abrir <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </span>
            </div>
          </Link>
        ))}
      </div>
      <div className="mt-6">
        <Aviso tom="info">
          <strong>{soReforma ? "Como usar os resultados." : "Módulo em teste."}</strong> Em 2026 a CBS (0,9%) e o IBS (0,1%) são só destacados na nota, sem cobrança. Em 2027 a
          CBS passa a valer de verdade e o PIS e a COFINS acabam. As ferramentas usam a tabela oficial da Receita (calculadora de
          tributos) e as regras da LC 214/2025; os resultados são estimativas para orientar, não substituem a análise de um contador.
        </Aviso>
      </div>
    </>
  );
}
