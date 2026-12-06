import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type SituacaoEntrada = "autorizada" | "cancelada" | "denegada";
export type SituacaoCaptura = "nunca" | "buscando" | "em_dia" | "bloqueada" | "sem_certificado" | "erro";

export interface NotaEntrada {
  id: number;
  chave: string;
  numero: string | null;
  serie: string | null;
  modelo: string | null;
  emitente_doc: string | null;
  emitente_nome: string | null;
  emitente_uf: string | null;
  natureza: string | null;
  data_emissao: string | null;
  valor_total: number | null;
  valor_icms: number | null;
  valor_ipi: number | null;
  situacao: SituacaoEntrada;
  completa: boolean;
  manifestacao: string | null;
  manifestacao_descricao: string | null;
  ciencia_em: string | null;
  ciencia_erro: string | null;
  prazo_manifestacao: string | null;
  dias_para_prazo: number | null;
}

export interface ListaEntradas {
  total: number;
  pagina: number;
  por_pagina: number;
  totais: { valor_autorizado: number; sem_xml: number; canceladas: number };
  itens: NotaEntrada[];
}

export interface Captura {
  ligada: boolean;
  situacao: SituacaoCaptura;
  ultima_consulta_em: string | null;
  proxima_consulta_em: string | null;
  ultimo_erro: string | null;
  certificado: { ok: boolean; titular: string | null; validade: string | null };
}

export interface FiltrosEntradas {
  q?: string;
  inicio?: string;
  fim?: string;
  situacao?: string;
  page?: number;
}

export function useEntradas(empresaId: number | undefined, f: FiltrosEntradas) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== "" && v !== null) params.set(k, String(v));
  return useQuery({
    queryKey: ["entradas", empresaId, params.toString()],
    queryFn: () => api<ListaEntradas>(`/api/empresas/${empresaId}/entradas?${params}`),
    enabled: !!empresaId,
    placeholderData: keepPreviousData,
  });
}

export function useCaptura(empresaId: number | undefined) {
  return useQuery({
    queryKey: ["entradas-captura", empresaId],
    queryFn: () => api<Captura>(`/api/empresas/${empresaId}/entradas/captura`),
    enabled: !!empresaId,
    refetchInterval: 60_000,
  });
}

export function useMudarCaptura(empresaId: number | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ligar: boolean) =>
      api<Captura>(`/api/empresas/${empresaId}/entradas/captura`, { method: "PUT", body: JSON.stringify({ ligar }) }),
    onSuccess: (c) => qc.setQueryData(["entradas-captura", empresaId], c),
  });
}
