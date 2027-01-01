import { Activity, Headset, CreditCard, PackageSearch, CalendarCheck2, Calculator, AlertOctagon, BarChart3, Bot, Code2, Database, MessageCircle, MessagesSquare, ArrowDownToLine, Inbox, ArrowUpFromLine, Package, PackageCheck, PackageOpen, Building2, FileArchive, LayoutDashboard, Landmark, Link2, Receipt, ReceiptText, Settings, ScrollText, ShieldCheck, ShoppingCart, Target, UserCog, type LucideIcon } from "lucide-react";

export interface ItemNav {
  rota: string;
  rotulo: string;
  icone: LucideIcon;
  descricao: string;
  /** só aparece quando o assistente está liberado para o usuário */
  assistente?: boolean;
  /** outras rotas que acendem este item (telas que moram dentro dele) */
  tambem?: string[];
}

export const NAVEGACAO: ItemNav[] = [
  { rota: "/dashboard", rotulo: "Dashboard", icone: LayoutDashboard, descricao: "Visão mensal da empresa" },
  { rota: "/tomados", rotulo: "Serviços Tomados", icone: ArrowDownToLine, descricao: "Notas recebidas (entradas)" },
  { rota: "/prestados", rotulo: "Serviços Prestados", icone: ArrowUpFromLine, descricao: "Notas emitidas (saídas)" },
  { rota: "/entradas", rotulo: "NF-e de entrada", icone: PackageOpen, descricao: "Compras de mercadorias (SEFAZ)" },
  { rota: "/saidas", rotulo: "NF-e de saída", icone: PackageCheck, descricao: "Vendas emitidas em outro sistema (XML importado)" },
  { rota: "/fechamento", rotulo: "Fechamento do mês", icone: CalendarCheck2, descricao: "Pendências, totais e retenções de cada empresa" },
  { rota: "/exportacoes", rotulo: "Exportações", icone: FileArchive, descricao: "ZIP com XMLs e relatório" },
  { rota: "/emissor", rotulo: "Emissor NFS-e", icone: ReceiptText, descricao: "Empresas emissoras, serviços e tomadores" },
  { rota: "/emissor-nfe", rotulo: "Emissor NF-e", icone: Package, descricao: "Notas de mercadoria, modelo 55" },
  { rota: "/emissor-nfce", rotulo: "Emissor NFC-e", icone: ShoppingCart, descricao: "Vendas ao consumidor, modelo 65" },
  { rota: "/assistente", rotulo: "Assistente", icone: MessagesSquare, descricao: "Emitir notas conversando", assistente: true },
  { rota: "/consulta", rotulo: "Consulta tributária", icone: Calculator, descricao: "IBS/CBS da reforma e retenções de um serviço" },
  { rota: "/reforma", rotulo: "Reforma tributária", icone: Landmark, descricao: "Simulador 2027, produtos, fornecedores e créditos (em teste)" },
  { rota: "/empresas", rotulo: "Empresas", icone: Building2, descricao: "Cadastro, certificados e procurações" },
  { rota: "/configuracoes", rotulo: "Configurações", icone: Settings, descricao: "Conta, WhatsApp, assistente, uso, plano e API", tambem: ["/perfil", "/assinatura", "/desenvolvedor"] },
];

/** Só na busca rápida (Ctrl+K): telas que moram dentro de Configurações. */
export const NAVEGACAO_EXTRA: ItemNav[] = [
  { rota: "/configuracoes?aba=whatsapp", rotulo: "WhatsApp", icone: MessageCircle, descricao: "Conectar o WhatsApp e pedir notas por lá" },
  { rota: "/configuracoes?aba=uso", rotulo: "Uso do plano", icone: BarChart3, descricao: "XMLs, CNPJs, notas e certidões do mês" },
  { rota: "/assinatura", rotulo: "Plano e pagamento", icone: CreditCard, descricao: "Plano, mensalidade e faturas" },
  { rota: "/desenvolvedor", rotulo: "Desenvolvedor", icone: Code2, descricao: "API, chaves e envio mensal dos XMLs" },
];

/** Conta de empresa: o emissor primeiro e "Minha empresa" no lugar da lista de empresas. */
export const NAVEGACAO_EMPRESA: ItemNav[] = [
  { rota: "/emissor", rotulo: "Emissor NFS-e", icone: ReceiptText, descricao: "Emitir notas, serviços e tomadores" },
  { rota: "/emissor-nfe", rotulo: "Emissor NF-e", icone: Package, descricao: "Notas de mercadoria, modelo 55" },
  { rota: "/emissor-nfce", rotulo: "Emissor NFC-e", icone: ShoppingCart, descricao: "Vendas ao consumidor, modelo 65" },
  { rota: "/assistente", rotulo: "Assistente", icone: MessagesSquare, descricao: "Emitir notas conversando", assistente: true },
  { rota: "/dashboard", rotulo: "Dashboard", icone: LayoutDashboard, descricao: "Visão mensal da empresa" },
  { rota: "/prestados", rotulo: "Notas emitidas", icone: ArrowUpFromLine, descricao: "Serviços prestados (saídas)" },
  { rota: "/tomados", rotulo: "Notas recebidas", icone: ArrowDownToLine, descricao: "Serviços tomados (entradas)" },
  { rota: "/entradas", rotulo: "NF-e de entrada", icone: PackageOpen, descricao: "Compras de mercadorias (SEFAZ)" },
  { rota: "/saidas", rotulo: "NF-e de saída", icone: PackageCheck, descricao: "Vendas emitidas em outro sistema (XML importado)" },
  { rota: "/fechamento", rotulo: "Fechamento do mês", icone: CalendarCheck2, descricao: "Pendências, totais e retenções de cada empresa" },
  { rota: "/exportacoes", rotulo: "Exportações", icone: FileArchive, descricao: "ZIP com XMLs e relatório" },
  { rota: "/consulta", rotulo: "Consulta tributária", icone: Calculator, descricao: "IBS/CBS da reforma e retenções de um serviço" },
  { rota: "/reforma", rotulo: "Reforma tributária", icone: Landmark, descricao: "Simulador 2027, produtos, fornecedores e créditos (em teste)" },
  { rota: "/minha-empresa", rotulo: "Minha empresa", icone: Building2, descricao: "Dados e certificado digital" },
  { rota: "/configuracoes", rotulo: "Configurações", icone: Settings, descricao: "Conta, WhatsApp, assistente, uso, plano e API", tambem: ["/perfil", "/assinatura", "/desenvolvedor"] },
];

/** Conta só da reforma tributária: poucas telas, todas da reforma. */
export const NAVEGACAO_REFORMA: ItemNav[] = [
  { rota: "/reforma", rotulo: "Início", icone: Landmark, descricao: "As ferramentas da reforma" },
  { rota: "/reforma/fornecedores", rotulo: "Fornecedores", icone: ShieldCheck, descricao: "Certidão e nota de risco" },
  { rota: "/reforma/simulador", rotulo: "Simulador 2027", icone: Calculator, descricao: "CBS e IBS com os créditos" },
  { rota: "/reforma/produtos", rotulo: "Consulta de produtos", icone: PackageSearch, descricao: "cClassTrib, CST e reduções" },
  { rota: "/assinatura", rotulo: "Plano e pagamento", icone: CreditCard, descricao: "Plano, certidões e mensalidade" },
];

/** Administração (ambiente separado, em /admin): gestão dos clientes, sem as telas do sistema. */
export const NAVEGACAO_ADMIN: ItemNav[] = [
  { rota: "/admin", rotulo: "Clientes", icone: ShieldCheck, descricao: "Escritórios, usuários, plano e mensalidade" },
  { rota: "/admin/volume", rotulo: "Volume", icone: Database, descricao: "XMLs capturados e notas emitidas" },
  { rota: "/admin/cobrancas", rotulo: "Cobranças", icone: Receipt, descricao: "Mensalidades, boletos e pagamentos pelo Asaas" },
  { rota: "/admin/resultados", rotulo: "Resultados", icone: Target, descricao: "Funil, custos, CAC, LTV e metas da equipe" },
  { rota: "/admin/leads", rotulo: "Leads", icone: Inbox, descricao: "Pedidos de teste grátis do site" },
  { rota: "/admin/links", rotulo: "Links rastreados", icone: Link2, descricao: "Links curtos de divulgação, cliques e resultado" },
  { rota: "/admin/acessos", rotulo: "Acessos do site", icone: BarChart3, descricao: "Visitas, canais e conversão do site" },
  { rota: "/admin/erros", rotulo: "Erros de emissão", icone: AlertOctagon, descricao: "Rejeições da Sefin e do ISSNet, com a solução" },
  { rota: "/admin/atendimento", rotulo: "Atendimento", icone: Headset, descricao: "Luiza no WhatsApp: conversas, follow-ups, listas e comunicados" },
  { rota: "/admin/whatsapp", rotulo: "WhatsApp", icone: MessageCircle, descricao: "Número que manda as notas pelo WhatsApp" },
  { rota: "/admin/assistente", rotulo: "Assistente IA", icone: Bot, descricao: "LLM do chat, chaves, limites e uso" },
  { rota: "/admin/monitoramento", rotulo: "Monitoramento", icone: Activity, descricao: "Uso da plataforma, gravações e suporte" },
  { rota: "/admin/termos", rotulo: "Termos e contrato", icone: ScrollText, descricao: "Versões publicadas e aceite de cada usuário" },
  { rota: "/admin/administradores", rotulo: "Administradores", icone: UserCog, descricao: "Quem entra na administração" },
];
