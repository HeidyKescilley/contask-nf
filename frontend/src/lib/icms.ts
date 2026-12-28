import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "./api";

export type Resposta = "sim" | "nao" | "conferir";
export interface Opcao { id: string; rotulo: string }

export interface ConfigIcms {
  contribuinte: boolean | null; simples: boolean | null; simples_cadastro: boolean | null;
  antecipacao: boolean; credenciada: boolean; destinacao_padrao: string | null;
  uf: string | null; uf_atendida: string; liberado: boolean; motivo: string; cnaes: string[];
  sugestao_contribuinte: { sugestao: boolean | null; texto: string };
  destinacoes: Opcao[]; tratamentos: Opcao[]; portal_dar: string;
}

export interface Totais { st: number; difal: number; antecipacao: number; conferir: number; sim: number; st_destacada: number }

export interface NotaIcms {
  id: number; chave: string; numero: string | null; serie: string | null; emitente_nome: string | null;
  emitente_doc: string | null; emitente_uf: string | null; data_emissao: string | null; valor_total: number | null;
  completa: boolean; manifesto: { destinacao: string; data_chegada: string } | null; itens: number; totais: Totais;
  situacao: Situacao; analisada: boolean; imposto: number;
}

export type Situacao = "sem_xml" | "aguardando_manifesto" | "aguardando_analise" | "aguardando_guia" | "analisada";
export const SITUACOES_ICMS: Record<Situacao, string> = {
  aguardando_manifesto: "Aguardando manifesto", aguardando_analise: "Aguardando análise",
  aguardando_guia: "Aguardando guia", analisada: "Analisada", sem_xml: "Aguardando XML",
};

export interface Guia {
  id: string; tipo: string; titulo: string; codigo: string | null; receita: string | null; mes: string; prazo: string;
  valor: number; notas: string[]; observacao: string; itens: string[];
}

export interface ListaIcms {
  mes: string; limite: number; notas: NotaIcms[];
  resumo: { a_recolher: number; previsto: number; situacoes: Record<Situacao, number>; total: number; internas: number;
    sem_manifesto: number; sem_xml: number };
  guias: Guia[]; emitidas: { id: number; tipo: string; mes: string; valor: number; itens: number; criado_em: string }[];
}

export interface Decisao { resposta: Resposta; valor: number; fcp: number; motivo: string; calculo: Record<string, number | string> | null }
export interface Regra {
  id: string; item: string; linha: string; grupo: string | null; descricao: string; titulo_item: string | null;
  tipo_base: string; base_legal: string | null; mva_original: number | null; origem: string | null;
  mva_inter_4?: number | null; mva_inter_7?: number | null; mva_inter_12?: number | null; mva_int_atac?: number | null; mva_int_ind?: number | null;
}
export interface Ajuste { destinacao: string | null; tratamento: string; regra_id: string | null; aliquota_interna: number | null; mva: number | null }

export interface OpcaoItem {
  id: string; tipo: "st" | "difal" | "antecipacao" | "nenhum"; titulo: string; indicada: boolean;
  valor: number; fcp: number; resposta: Resposta; motivo: string; calculo: Record<string, number | string> | null;
  regra?: Regra; obs?: string; aliquota_interna?: number; mva_tipo?: "Ajustada" | "Original" | "Tabela"; mva_pct: number | null;
  mvas?: { original: number; ajustada_4: number; ajustada_7: number; ajustada_12: number };
}

export interface ItemIcms {
  n_item: number; codigo: string; descricao: string; ncm: string; cest: string; cfop: string; cst: string; orig: string;
  valor_operacao: number; v_ipi: number; v_icms: number; v_frete: number; p_icms: number;
  v_prod: number; v_desc: number; v_seg: number; v_outro: number; quantidade: number; unidade: string;
  opcoes: OpcaoItem[]; sugerida: { opcao: string | null; valor: number; motivo: string }; escolha: string | null;
  imposto: { tipo: string; valor: number; fcp: number };
  st_na_nota: { tipo: "nenhuma" | "destacada" | "retida_antes"; valor: number; fcp: number; texto?: string };
  destinacao: string | null; destinacao_origem: string | null; sugestao: string | null; motivo_sugestao: string | null;
  regra: Regra | null; achou_por: string | null; regras_possiveis: Regra[]; ajuste: Ajuste | null;
  st: Decisao; difal: Decisao; antecipacao: Decisao; avisos: string[];
}

export interface DetalheIcms extends NotaIcms {
  finalidade_nota: string; ind_ie_dest: string; fornecedor_simples: boolean; regime_fornecedor: string;
  manifesto_por: { nome: string | null; em: string } | null;
  analise: { nome: string | null; em: string; observacao: string | null; sem_incidencia: boolean; total: number } | null;
  itens_detalhe: ItemIcms[];
}

export interface ItemManifesto {
  n_item: number; descricao: string; ncm: string; cest: string; cfop: string; valor: number; v_icms: number; p_icms: number;
  v_ipi: number; v_frete: number; sugestao: string | null; motivo_sugestao: string; destinacao: string | null; segmento?: string | null;
}

export interface ManifestoNota {
  id: number; chave: string; numero: string | null; serie: string | null; emitente_nome: string | null; emitente_doc: string | null;
  emitente_uf: string | null; valor_total: number | null; data_emissao: string | null; interna: boolean;
  manifesto: { destinacao: string; data_chegada: string; nome: string | null; em: string } | null;
  data_chegada: string | null; analisada: boolean; situacao?: string; manifestacao?: string | null; itens: ItemManifesto[];
}

const chave = (empresaId: number | undefined) => ["icms", empresaId];

export function useConfigIcms(empresaId: number | undefined) {
  return useQuery({
    queryKey: [...chave(empresaId), "config"], enabled: !!empresaId,
    queryFn: () => api<ConfigIcms>(`/api/empresas/${empresaId}/icms/config`),
  });
}

export function useSalvarConfigIcms(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (c: Partial<ConfigIcms>) => api<ConfigIcms>(`/api/empresas/${empresaId}/icms/config`, {
      method: "PUT", body: JSON.stringify({
        contribuinte: c.contribuinte ?? null, simples: c.simples ?? null, antecipacao: !!c.antecipacao,
        credenciada: !!c.credenciada, destinacao_padrao: c.destinacao_padrao || null,
      }),
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: chave(empresaId) }); toast.success("Ajustes salvos."); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useNotasIcms(empresaId: number | undefined, mes: string, liberado: boolean, situacao = "", q = "") {
  const params = new URLSearchParams({ mes });
  if (situacao) params.set("situacao", situacao);
  if (q.trim()) params.set("q", q.trim());
  return useQuery({
    queryKey: [...chave(empresaId), "notas", params.toString()], enabled: !!empresaId && liberado, placeholderData: keepPreviousData,
    queryFn: () => api<ListaIcms>(`/api/empresas/${empresaId}/icms/notas?${params}`),
  });
}

export function useManifestoNota(notaId: number | null) {
  return useQuery({
    queryKey: ["icms", "manifesto", notaId], enabled: !!notaId,
    queryFn: () => api<ManifestoNota>(`/api/icms/notas/${notaId}/manifesto`),
  });
}

export function useSalvarManifestoNota(notaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: { data_chegada: string | null; itens: { n_item: number; destinacao: string }[] }) =>
      api<{ destinacao: string; data_chegada: string }>(`/api/icms/notas/${notaId}/manifesto`, { method: "PUT", body: JSON.stringify(p) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["icms"] });
      qc.invalidateQueries({ queryKey: ["entradas"] });
      toast.success("Manifesto salvo.");
    },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useEscolherOpcao(notaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ n_item, ...p }: { n_item: number; opcao: string; mesmo_ncm: boolean }) =>
      api<{ itens: number[] }>(`/api/icms/notas/${notaId}/itens/${n_item}/opcao`, { method: "PUT", body: JSON.stringify(p) }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["icms"] });
      if (r.itens.length > 1) toast.success(`Aplicado a ${r.itens.length} itens com o mesmo NCM.`);
    },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useConcluirAnalise(notaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: { observacao: string | null; sem_incidencia: boolean }) =>
      api<{ total: number }>(`/api/icms/notas/${notaId}/analise`, { method: "POST", body: JSON.stringify(p) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["icms"] }); toast.success("Nota analisada."); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useCancelarAnalise(notaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api(`/api/icms/notas/${notaId}/analise`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["icms"] }); toast.success("Análise cancelada: a nota pode ser mudada de novo."); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useDetalheIcms(notaId: number | null) {
  return useQuery({
    queryKey: ["icms", "nota", notaId], enabled: !!notaId,
    queryFn: () => api<DetalheIcms>(`/api/icms/notas/${notaId}`),
  });
}

export function useManifesto(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: { notas: number[]; destinacao: string | null; data_chegada: string | null }) =>
      api<{ notas: number }>(`/api/empresas/${empresaId}/icms/manifesto`, { method: "PUT", body: JSON.stringify(p) }),
    onSuccess: (r, p) => {
      qc.invalidateQueries({ queryKey: ["icms"] });
      qc.invalidateQueries({ queryKey: ["entradas"] });
      toast.success(p.destinacao ? `Manifesto salvo em ${r.notas} ${r.notas === 1 ? "nota" : "notas"}.` : "Manifesto retirado.");
    },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useAjustarItem(notaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ n_item, ...p }: Ajuste & { n_item: number; mesmo_ncm: boolean }) =>
      api<{ itens: number[] }>(`/api/icms/notas/${notaId}/itens/${n_item}`, { method: "PUT", body: JSON.stringify(p) }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["icms"] });
      toast.success(r.itens.length > 1 ? `Aplicado a ${r.itens.length} itens com o mesmo NCM.` : "Item ajustado.");
    },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useDesfazerAjuste(notaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (n_item: number) => api(`/api/icms/notas/${notaId}/itens/${n_item}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["icms"] }); toast.success("O item voltou ao cálculo automático."); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useRegistrarGuia(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (g: Guia) => api(`/api/empresas/${empresaId}/icms/guias`, {
      method: "POST", body: JSON.stringify({ tipo: g.tipo, mes: g.mes, valor: g.valor, itens: g.itens }),
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["icms"] }); toast.success("Guia marcada como emitida."); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useApagarGuia() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api(`/api/icms/guias/${id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["icms"] }); toast.success("Registro da guia apagado."); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useRegrasSt(q: string) {
  return useQuery({
    queryKey: ["icms", "regras", q], enabled: q.trim().length >= 2,
    queryFn: () => api<{ regras: Regra[] }>(`/api/icms/regras?q=${encodeURIComponent(q.trim())}`),
  });
}
