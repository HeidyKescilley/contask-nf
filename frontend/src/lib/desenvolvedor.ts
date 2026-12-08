import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export type AmbienteChave = "producao" | "homologacao";

export interface ChaveApi {
  id: number;
  nome: string;
  prefixo: string;
  ambiente: AmbienteChave;
  empresa: { id: number; nome: string; cnpj: string } | null;
  criado_por: string | null;
  criado_em: string;
  ultimo_uso_em: string | null;
  revogada_em: string | null;
  /** só na resposta da criação: a chave inteira, que não aparece de novo */
  chave?: string;
}

export interface EnvioMensalLog {
  id: number; mes: string; para: string; notas: number; situacao: "enviado" | "erro"; erro: string | null;
  automatico: boolean; criado_em: string;
}

export interface EnvioMensal {
  ativo: boolean;
  para: string;
  ultimo_mes: string | null;
  ultimo_erro: string | null;
  proximo: { data: string; mes: string } | null;
  mes_pendente: string | null;
  historico: EnvioMensalLog[];
}

export interface EmpresaApi {
  id: number;
  nome: string;
  razao_social: string;
  cnpj: string;
  ativa: boolean;
  /** certificado que a API usa: e-CNPJ da própria empresa ou, com procuracao, o da contabilidade; null = nenhum */
  certificado: { titular_nome: string; titular_doc: string; validade: string; situacao: import("./api").SituacaoCert; procuracao: boolean } | null;
  padroes: { servico_id: number | null; enviar_email: boolean };
  envio_mensal: EnvioMensal;
}

export interface Requisicao {
  id: number; chave: string | null; metodo: string; caminho: string; status: number; duracao_ms: number;
  nota_id: number | null; erro: string | null; criado_em: string;
}

export function useChaves() {
  return useQuery({ queryKey: ["dev", "chaves"], queryFn: () => api<ChaveApi[]>("/api/desenvolvedor/chaves") });
}

export function useEmpresasApi() {
  return useQuery({ queryKey: ["dev", "empresas"], queryFn: () => api<EmpresaApi[]>("/api/desenvolvedor/empresas") });
}

export function useRequisicoes(erros = false) {
  return useQuery({
    queryKey: ["dev", "requisicoes", erros],
    queryFn: () => api<Requisicao[]>(`/api/desenvolvedor/requisicoes?limite=200${erros ? "&erros=true" : ""}`),
  });
}

/** "2026-11" -> "11/2026" */
export function mesBr(mes: string | null | undefined) {
  if (!mes) return "";
  const [a, m] = mes.split("-");
  return `${m}/${a}`;
}
