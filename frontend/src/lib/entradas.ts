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

/** Manifestação conclusiva do destinatário na SEFAZ. Só sai com a pessoa confirmando na tela. */
export const MANIFESTACOES_SEFAZ = [
  { id: "210200", rotulo: "Confirmar a operação", curto: "Confirmada", texto: "Confirmação da Operação",
    explica: "A mercadoria chegou e a compra está certa." },
  { id: "210220", rotulo: "Desconhecer a operação", curto: "Desconhecida", texto: "Desconhecimento da Operação",
    explica: "A empresa não reconhece esta compra (nota emitida contra o CNPJ sem pedido)." },
  { id: "210240", rotulo: "Operação não realizada", curto: "Não realizada", texto: "Operação não Realizada",
    explica: "A compra existiu, mas não se concretizou (devolvida, recusada, cancelada). Pede justificativa." },
] as const;

export const MANIFESTACAO_CURTA: Record<string, string> = {
  "210210": "Ciência", ...Object.fromEntries(MANIFESTACOES_SEFAZ.map((m) => [m.id, m.curto])),
};

export function useManifestarSefaz() {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: (p: { notas: number[]; tipo: string; justificativa?: string | null }) =>
      api<{ registradas: number; falhas: number; resultados: { id: number; numero: string | null; ok: boolean; mensagem: string }[] }>(
        "/api/entradas/manifestacao", { method: "POST", body: JSON.stringify({ ...p, confirmado: true }) }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["entradas"] });
      qc.invalidateQueries({ queryKey: ["icms"] });
      if (r.registradas) toast.success(`Manifestação registrada na SEFAZ em ${r.registradas} ${r.registradas === 1 ? "nota" : "notas"}.`);
      const f = r.resultados.filter((x) => !x.ok);
      if (f.length) toast.error(f.length === 1 ? `Nota ${f[0].numero ?? ""}: ${f[0].mensagem}` : `${f.length} notas não foram manifestadas. ${f[0].mensagem}`);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  /** Pede a confirmação da pessoa e envia. Devolve true se enviou. */
  const enviar = async (notas: number[], tipo: string, justificativa?: string | null) => {
    const def = MANIFESTACOES_SEFAZ.find((x) => x.id === tipo)!;
    const sim = await confirmar({
      titulo: `${def.texto} em ${notas.length} ${notas.length === 1 ? "nota" : "notas"}?`,
      mensagem: `${def.explica} O evento vai para a SEFAZ em nome da empresa, com o certificado dela, e é definitivo: não dá para desfazer.`,
      acao: "Registrar na SEFAZ", perigo: tipo !== "210200",
    });
    if (!sim) return false;
    await m.mutateAsync({ notas, tipo, justificativa });
    return true;
  };
  return { enviar, pendente: m.isPending };
}
