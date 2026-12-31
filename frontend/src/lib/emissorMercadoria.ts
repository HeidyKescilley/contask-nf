import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { api } from "./api";

export type ModeloMercadoria = 55 | 65;

export function prefixoApi(modelo: ModeloMercadoria) {
  return modelo === 65 ? "/api/emissor-nfce" : "/api/emissor-nfe";
}

export function rotaTela(modelo: ModeloMercadoria) {
  return modelo === 65 ? "/emissor-nfce" : "/emissor-nfe";
}

export function nomeModelo(modelo: ModeloMercadoria) {
  return modelo === 65 ? "NFC-e" : "NF-e";
}

export interface EnderecoMercadoria {
  logradouro: string | null;
  numero: string | null;
  complemento: string | null;
  bairro: string | null;
  cep: string | null;
  codigo_municipio: string | null;
  municipio: string | null;
  uf: string | null;
}

export interface EmpresaMercadoria {
  id: number;
  cnpj: string;
  razao_social: string;
  nome_fantasia: string | null;
  apelido: string | null;
  ativa: boolean;
  emite: boolean;
  inscricao_estadual: string | null;
  crt: string | null;
  endereco: EnderecoMercadoria;
  serie: number;
  proximo_numero: number;
  p_cred_sn: number | null;
  ambiente: "producao" | "homologacao";
  /** o servidor permite produção (a empresa escolhe no cadastro) */
  producao_disponivel: boolean;
  /** tem logo para o DANFE */
  logo: boolean;
  certificado: { titular_nome: string; validade: string; situacao: string } | null;
  pendencias: string[];
  pronta: boolean;
}

export interface ItemMercadoria {
  codigo: string;
  descricao: string;
  ncm: string;
  cfop: string;
  unidade: string;
  quantidade: number;
  valor_unitario: number;
  csosn: string;
  desconto: number;
  origem?: string;
  cest?: string | null;
  ean?: string | null;
}

/** Produto cadastrado da empresa (Emissor NF-e > Produtos e clientes). */
export interface ProdutoNfe {
  id: number;
  empresa_id: number;
  codigo: string;
  descricao: string;
  ncm: string;
  cest: string | null;
  gtin: string | null;
  unidade: string;
  valor_unitario: number | null;
  csosn: string;
  cfop: string | null;
  origem: string;
  ativo: boolean;
}

export const ORIGENS = [
  ["0", "0 · Nacional"], ["1", "1 · Estrangeira, importação direta"], ["2", "2 · Estrangeira, adquirida no mercado interno"],
  ["3", "3 · Nacional, conteúdo de importação acima de 40%"], ["4", "4 · Nacional, processo produtivo básico"],
  ["5", "5 · Nacional, conteúdo de importação até 40%"], ["6", "6 · Estrangeira, importação direta sem similar (CAMEX)"],
  ["7", "7 · Estrangeira, mercado interno sem similar (CAMEX)"], ["8", "8 · Nacional, conteúdo de importação acima de 70%"],
] as const;

export const CSOSN = [
  ["101", "101 · Tributada com permissão de crédito"], ["102", "102 · Tributada sem permissão de crédito"],
  ["400", "400 · Não tributada"], ["500", "500 · ICMS cobrado antes por substituição tributária"],
] as const;

export const SITUACOES_ICMS = [
  ["9", "Não contribuinte (sem inscrição estadual)"], ["1", "Contribuinte do ICMS (com inscrição estadual)"],
  ["2", "Isento de inscrição estadual"],
] as const;

/** Produto -> item da nota (o CFOP vem da operação, salvo o do cadastro se a operação for venda). */
export function itemDoProduto(p: ProdutoNfe, cfopOperacao: string): Partial<ItemMercadoria> {
  return {
    codigo: p.codigo, descricao: p.descricao, ncm: p.ncm, unidade: p.unidade || "UN",
    valor_unitario: p.valor_unitario ?? 0, csosn: p.csosn || "102", origem: p.origem || "0",
    cest: p.cest, ean: p.gtin, cfop: cfopOperacao,
  };
}

export interface VolumeNota { quantidade?: number | null; especie?: string; marca?: string; numeracao?: string; peso_liquido?: number | null; peso_bruto?: number | null }

export interface TransporteNota {
  modalidade: string; // 0 emitente, 1 destinatário, 2 terceiros, 3 próprio remetente, 4 próprio destinatário, 9 sem frete
  valor_frete?: number | string | null;
  valor_seguro?: number | string | null;
  transportadora?: { documento?: string; nome?: string; inscricao_estadual?: string; endereco?: string; municipio?: string; uf?: string } | null;
  veiculo?: { placa?: string; uf?: string } | null;
  volumes?: VolumeNota[] | null;
}

export interface DestinatarioNota {
  documento?: string; nome?: string; inscricao_estadual?: string | null; indicador_ie?: string | null; email?: string | null;
  endereco?: { logradouro?: string; numero?: string; complemento?: string; bairro?: string; cep?: string; cod_municipio?: string; codigo_municipio?: string; municipio?: string; uf?: string } | null;
}

export interface NotaMercadoria {
  id: number;
  modelo: number;
  situacao: string;
  ambiente: string;
  serie: number;
  numero: number;
  chave: string | null;
  protocolo: string | null;
  c_stat: string | null;
  mensagem: string | null;
  valor: number;
  destinatario: DestinatarioNota | null;
  itens: ItemMercadoria[];
  natureza: string | null;
  pagamento: { forma?: string; valor?: number | null } | null;
  transporte: TransporteNota | null;
  informacoes: string | null;
  finalidade: number | null;
  tipo_operacao: number | null;
  nfe_referenciada: string | null;
  operacao: string | null;
  qr_code: string | null;
  criado_em: string | null;
  links: { xml: string; danfe?: string };
}

export interface ListaNotasMercadoria {
  dados: NotaMercadoria[];
  total: number;
  totais: { autorizadas: number; valor_autorizado: number };
}

export function useEmpresasMercadoria(modelo: ModeloMercadoria) {
  return useQuery({
    queryKey: ["emissor-mercadoria", modelo, "empresas"],
    queryFn: () => api<EmpresaMercadoria[]>(`${prefixoApi(modelo)}/empresas`),
  });
}

export function useAtualizarMercadoria() {
  const qc = useQueryClient();
  return useCallback(() => {
    qc.invalidateQueries({ queryKey: ["emissor-mercadoria"] });
  }, [qc]);
}
