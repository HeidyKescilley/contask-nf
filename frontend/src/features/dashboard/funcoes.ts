import {
  ArrowUpFromLine, Calculator, CalendarCheck2, Code2, FileArchive, Building2, Landmark, MessageCircle, MessagesSquare,
  Package, PackageCheck, PackageOpen, PackageSearch, Plug, ReceiptText, Repeat, ShieldCheck, Sheet, ShoppingCart, Tag, Truck, type LucideIcon,
} from "lucide-react";

export interface Funcao { rota: string; rotulo: string; descricao: string; icone: LucideIcon }

/** Atalhos do início. Os ids são os de app/inicio.py (CATALOGO); id que o servidor mandar e não estiver aqui é ignorado. */
export const FUNCOES: Record<string, Funcao> = {
  notas: { rota: "/prestados", rotulo: "Notas prestadas e tomadas", descricao: "As NFS-e de cada empresa, buscadas sozinhas", icone: ArrowUpFromLine },
  entradas: { rota: "/entradas", rotulo: "NF-e de entrada", descricao: "Compras de mercadorias direto da SEFAZ", icone: PackageOpen },
  saidas_nfe: { rota: "/saidas", rotulo: "NF-e de saída", descricao: "Vendas emitidas em outro sistema, para duplicar", icone: PackageCheck },
  exportacao: { rota: "/exportacoes", rotulo: "Exportações", descricao: "ZIP com os XMLs e o relatório do mês", icone: FileArchive },
  fechamento: { rota: "/fechamento", rotulo: "Fechamento do mês", descricao: "Pendências, totais e retenções de cada empresa", icone: CalendarCheck2 },
  emissor: { rota: "/emissor", rotulo: "Emissor de NFS-e", descricao: "Emita e envie a nota ao cliente", icone: ReceiptText },
  emissor_nfe: { rota: "/emissor-nfe", rotulo: "Emissor de NF-e", descricao: "Emita a nota de mercadoria", icone: Package },
  emissor_nfce: { rota: "/emissor-nfce", rotulo: "Emissor de NFC-e", descricao: "Emita a venda ao consumidor", icone: ShoppingCart },
  lote: { rota: "/emissor/lote", rotulo: "Emissão em lote", descricao: "Uma planilha vira várias notas", icone: Sheet },
  recorrentes: { rota: "/emissor/recorrentes", rotulo: "Notas recorrentes", descricao: "Honorários e mensalidades saem sozinhos todo mês", icone: Repeat },
  consulta: { rota: "/consulta", rotulo: "Consulta tributária", descricao: "IBS/CBS e retenções de um serviço", icone: Calculator },
  assistente: { rota: "/assistente", rotulo: "Assistente de IA", descricao: "Peça a nota por escrito, áudio ou PDF", icone: MessagesSquare },
  whatsapp_conectar: { rota: "/configuracoes?aba=whatsapp", rotulo: "Notas pelo WhatsApp", descricao: "Peça a nota numa conversa e receba o PDF", icone: MessageCircle },
  mcp: { rota: "/configuracoes?aba=assistente", rotulo: "Conexão MCP", descricao: "Use o Claude ou o ChatGPT com as suas notas", icone: Plug },
  api: { rota: "/desenvolvedor", rotulo: "API e envio mensal", descricao: "Integre o seu sistema e mande os XMLs ao contador", icone: Code2 },
  empresas: { rota: "/empresas", rotulo: "Empresas", descricao: "Cadastro, certificados e procurações", icone: Building2 },
  reforma: { rota: "/reforma", rotulo: "Reforma tributária", descricao: "As ferramentas para 2027", icone: Landmark },
  reforma_simulador: { rota: "/reforma/simulador", rotulo: "Simulador 2027", descricao: "CBS e IBS das suas notas, com os créditos", icone: Calculator },
  reforma_fornecedores: { rota: "/reforma/fornecedores", rotulo: "Check-up de fornecedor", descricao: "Certidão e nota de risco de quem vende para você", icone: ShieldCheck },
  reforma_produtos: { rota: "/reforma/produtos", rotulo: "Consulta de produtos", descricao: "cClassTrib, CST e reduções", icone: PackageSearch },
  icms_entrada: { rota: "/entradas/icms", rotulo: "DIFAL, ST e antecipação", descricao: "ICMS das compras, item a item, com a guia pronta", icone: Truck },
  reforma_precificacao: { rota: "/reforma/precificacao", rotulo: "Precificação 2027", descricao: "O preço que mantém o seu lucro com CBS e IBS", icone: Tag },
};
