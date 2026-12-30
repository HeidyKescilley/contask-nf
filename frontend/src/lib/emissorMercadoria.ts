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
  ambiente: "homologacao";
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
  destinatario: { documento?: string; nome?: string } | null;
  itens: ItemMercadoria[];
  qr_code: string | null;
  criado_em: string | null;
  links: { xml: string };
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
