import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** NF-e de saída importada: emitida pela empresa fora do Contask (XML enviado). */
export interface NotaSaida {
  id: number;
  empresa_id: number;
  chave: string;
  numero: string | null;
  serie: string | null;
  modelo: string | null;
  destinatario_doc: string | null;
  destinatario_nome: string | null;
  destinatario_uf: string | null;
  natureza: string | null;
  tipo_operacao: string | null;
  finalidade: string | null;
  data_emissao: string | null;
  valor_total: number | null;
  valor_icms: number | null;
  valor_ipi: number | null;
  situacao: "autorizada" | "cancelada" | "denegada";
  origem: string | null;
  protocolo: string | null;
}

export interface ListaSaidas {
  total: number;
  pagina: number;
  por_pagina: number;
  totais: { valor_autorizado: number; canceladas: number };
  itens: NotaSaida[];
}

export interface FiltrosSaidas { q?: string; inicio?: string; fim?: string; situacao?: string; page?: number }

export function useSaidas(empresaId: number | undefined, f: FiltrosSaidas) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== "" && v !== null) params.set(k, String(v));
  return useQuery({
    queryKey: ["saidas", empresaId, params.toString()],
    queryFn: () => api<ListaSaidas>(`/api/empresas/${empresaId}/saidas?${params}`),
    enabled: !!empresaId,
    placeholderData: keepPreviousData,
  });
}

/** Link do emissor de NF-e já preenchido com a nota (nova nota, com novo número). */
export const linkDuplicar = (n: NotaSaida) => `/emissor-nfe/emitir?copiar_saida=${n.id}&empresa=${n.empresa_id}`;
