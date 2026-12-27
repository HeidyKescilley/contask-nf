import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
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
  /** null: capturada da SEFAZ; importada: XML enviado pela pessoa */
  origem: "importada" | null;
  /** Manifesto interno (destinação da mercadoria), não a manifestação da SEFAZ */
  manifesto: { destinacao: string; rotulo: string; data_chegada: string } | null;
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
  totais: { valor_autorizado: number; sem_xml: number; canceladas: number; sem_destinacao: number; com_destinacao: number };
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
  destinacao?: string;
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
    onSuccess: (c) => {
      qc.setQueryData(["entradas-captura", empresaId], c);
      qc.invalidateQueries({ queryKey: ["empresas"] });
      qc.invalidateQueries({ queryKey: ["empresa", empresaId] });
    },
  });
}

/** O que a pessoa aceita ao ligar a captura (uma empresa ou várias). */
export const AVISO_CIENCIA = "A SEFAZ só libera o XML completo depois da Ciência da Operação. O Contask registra essa ciência sozinho, " +
        "em nome da empresa, em cada NF-e nova. A ciência não confirma nem recusa a compra. A confirmação, o desconhecimento " +
        "ou a operação não realizada continuam com a empresa, em até 90 dias da autorização (sem isso, a operação é " +
        "considerada confirmada). A SEFAZ só entrega pela fila as notas a partir da primeira consulta: se o CNPJ ficou " +
        "mais de 60 dias sem usar esse serviço, as notas anteriores não vêm sozinhas. Se outro sistema já captura as NF-e desta empresa, desligue a captura nele: a SEFAZ " +
        "limita as consultas por CNPJ e os dois se atrapalham. Você declara ter poderes para autorizar isso em nome da " +
        "empresa (Termos de Uso, seção 5).";

/** Liga ou desliga a captura pedindo confirmação. Ao ligar, a pessoa aceita a Ciência da Operação automática. */
export function useAlternarCaptura(empresaId: number | undefined) {
  const mudar = useMudarCaptura(empresaId);
  const alternar = async (ligar: boolean, nome?: string) => {
    const sim = await confirmar(ligar ? {
      titulo: nome ? `Ligar a captura de NF-e de ${nome}?` : "Ligar a captura de NF-e de entrada?",
      mensagem: AVISO_CIENCIA,
      acao: "Ligar e registrar a ciência",
    } : {
      titulo: nome ? `Desligar a captura de ${nome}?` : "Desligar a captura?",
      mensagem: "Nenhuma consulta nem ciência nova será feita para esta empresa. As notas já capturadas continuam no Contask.",
      acao: "Desligar", perigo: true,
    });
    if (!sim) return;
    mudar.mutate(ligar, {
      onSuccess: () => toast.success(ligar ? "Captura ligada. A primeira consulta sai em alguns minutos." : "Captura desligada."),
      onError: (e) => toast.error((e as Error).message),
    });
  };
  return { alternar, pendente: mudar.isPending };
}
