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
}

export interface Guia {
  id: string; tipo: string; titulo: string; codigo: string | null; receita: string | null; mes: string; prazo: string;
  valor: number; notas: string[]; observacao: string; itens: string[];
}

export interface ListaIcms {
  mes: string; limite: number; notas: NotaIcms[];
  resumo: Totais & { sem_manifesto: number; sem_xml: number };
  guias: Guia[]; emitidas: { id: number; tipo: string; mes: string; valor: number; itens: number; criado_em: string }[];
}

export interface Decisao { resposta: Resposta; valor: number; fcp: number; motivo: string; calculo: Record<string, number | string> | null }
export interface Regra {
  id: string; item: string; linha: string; grupo: string | null; descricao: string; titulo_item: string | null;
  tipo_base: string; base_legal: string | null; mva_original: number | null; origem: string | null;
}
export interface Ajuste { destinacao: string | null; tratamento: string; regra_id: string | null; aliquota_interna: number | null; mva: number | null }

export interface ItemIcms {
  n_item: number; codigo: string; descricao: string; ncm: string; cest: string; cfop: string; cst: string; orig: string;
  valor_operacao: number; v_ipi: number; v_icms: number;
  st_na_nota: { tipo: "nenhuma" | "destacada" | "retida_antes"; valor: number; fcp: number; texto?: string };
  destinacao: string | null; destinacao_origem: string | null; sugestao: string | null; motivo_sugestao: string | null;
  regra: Regra | null; achou_por: string | null; regras_possiveis: Regra[]; ajuste: Ajuste | null;
  st: Decisao; difal: Decisao; antecipacao: Decisao; avisos: string[];
}

export interface DetalheIcms extends NotaIcms {
  finalidade_nota: string; ind_ie_dest: string; fornecedor_simples: boolean; itens_detalhe: ItemIcms[];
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

export function useNotasIcms(empresaId: number | undefined, mes: string, liberado: boolean) {
  return useQuery({
    queryKey: [...chave(empresaId), "notas", mes], enabled: !!empresaId && liberado, placeholderData: keepPreviousData,
    queryFn: () => api<ListaIcms>(`/api/empresas/${empresaId}/icms/notas?mes=${mes}`),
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
