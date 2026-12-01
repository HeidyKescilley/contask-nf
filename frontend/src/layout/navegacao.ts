import { Activity, BarChart3, Code2, Database, ArrowDownToLine, Inbox, ArrowUpFromLine, Building2, FileArchive, LayoutDashboard, ReceiptText, Settings, ShieldCheck, UserCog, type LucideIcon } from "lucide-react";

export interface ItemNav {
  rota: string;
  rotulo: string;
  icone: LucideIcon;
  descricao: string;
}

export const NAVEGACAO: ItemNav[] = [
  { rota: "/dashboard", rotulo: "Dashboard", icone: LayoutDashboard, descricao: "Visão mensal da empresa" },
  { rota: "/tomados", rotulo: "Serviços Tomados", icone: ArrowDownToLine, descricao: "Notas recebidas (entradas)" },
  { rota: "/prestados", rotulo: "Serviços Prestados", icone: ArrowUpFromLine, descricao: "Notas emitidas (saídas)" },
  { rota: "/exportacoes", rotulo: "Exportações", icone: FileArchive, descricao: "ZIP com XMLs e relatório" },
  { rota: "/emissor", rotulo: "Emissor NFS-e", icone: ReceiptText, descricao: "Empresas emissoras, serviços e tomadores" },
  { rota: "/empresas", rotulo: "Empresas", icone: Building2, descricao: "Cadastro, certificados e procurações" },
  { rota: "/desenvolvedor", rotulo: "Desenvolvedor", icone: Code2, descricao: "API, chaves e envio mensal dos XMLs" },
  { rota: "/configuracoes", rotulo: "Configurações", icone: Settings, descricao: "Sistema e preferências" },
];

/** Conta de empresa: o emissor primeiro e "Minha empresa" no lugar da lista de empresas. */
export const NAVEGACAO_EMPRESA: ItemNav[] = [
  { rota: "/emissor", rotulo: "Emissor NFS-e", icone: ReceiptText, descricao: "Emitir notas, serviços e tomadores" },
  { rota: "/dashboard", rotulo: "Dashboard", icone: LayoutDashboard, descricao: "Visão mensal da empresa" },
  { rota: "/prestados", rotulo: "Notas emitidas", icone: ArrowUpFromLine, descricao: "Serviços prestados (saídas)" },
  { rota: "/tomados", rotulo: "Notas recebidas", icone: ArrowDownToLine, descricao: "Serviços tomados (entradas)" },
  { rota: "/exportacoes", rotulo: "Exportações", icone: FileArchive, descricao: "ZIP com XMLs e relatório" },
  { rota: "/minha-empresa", rotulo: "Minha empresa", icone: Building2, descricao: "Dados e certificado digital" },
  { rota: "/desenvolvedor", rotulo: "Desenvolvedor", icone: Code2, descricao: "API, chaves e envio mensal dos XMLs" },
  { rota: "/configuracoes", rotulo: "Configurações", icone: Settings, descricao: "Sistema e preferências" },
];

/** Administração (ambiente separado, em /admin): gestão dos clientes, sem as telas do sistema. */
export const NAVEGACAO_ADMIN: ItemNav[] = [
  { rota: "/admin", rotulo: "Clientes", icone: ShieldCheck, descricao: "Escritórios, usuários, plano e mensalidade" },
  { rota: "/admin/volume", rotulo: "Volume", icone: Database, descricao: "XMLs capturados e notas emitidas" },
  { rota: "/admin/leads", rotulo: "Leads", icone: Inbox, descricao: "Pedidos de teste grátis do site" },
  { rota: "/admin/acessos", rotulo: "Acessos do site", icone: BarChart3, descricao: "Visitas, canais e conversão do site" },
  { rota: "/admin/monitoramento", rotulo: "Monitoramento", icone: Activity, descricao: "Uso da plataforma, gravações e suporte" },
  { rota: "/admin/administradores", rotulo: "Administradores", icone: UserCog, descricao: "Quem entra na administração" },
];
