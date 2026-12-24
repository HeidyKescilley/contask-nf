import { api } from "@/lib/api";

export interface Provedor {
  id: string; nome: string; aviso: string | null; tem_chave: boolean; final_chave: string | null;
  teste_ok: boolean | null; teste_msg: string | null; testado_em: string | null;
}
export interface Config {
  ligado: boolean; provedor: string | null; modelo: string | null; esforco: string | null;
  provedor_reserva: string | null; modelo_reserva: string | null; nome_agente: string; playbook: string;
  playbook_padrao: string; link_agenda: string; equipe_whatsapp: string[]; pausa_humano_min: number;
  followup_dias: number; followup_max: number; followup_automatico: boolean; prospeccao_ligada: boolean;
  prospeccao_dia: number; hora_inicio: number; hora_fim: number; so_dias_uteis: boolean; cobranca_whatsapp: boolean;
  respostas_hora: number; tokens_mes: number; precos: Record<string, [number, number]>; ultimo_gestor_em: string | null;
  provedores: Provedor[]; esforcos: string[]; ia_pronta: boolean; versao_instrucao: string;
  whatsapp: { configurado: boolean; conectado: boolean; webhook: { ligado: boolean; url: string | null; nosso?: boolean } | null };
}
export type Tipo = "lead" | "teste" | "cliente";
export interface Contato {
  id: number; telefone: string; nome: string | null; nome_whatsapp: string | null; empresa: string | null;
  email: string | null; segmento: string | null; tipo: Tipo; etapa: string; origem: string; interesse: string | null;
  resumo: string | null; observacoes: string | null; optout: boolean; pausada_ate: string | null;
  precisa_humano: boolean; motivo_humano: string | null; ultima_entrada_em: string | null; ultima_saida_em: string | null;
  criado_em: string; conta: { id: number; nome: string; situacao: string; plano: string | null; teste_ate: string | null } | null;
  ultima: { texto: string; direcao: string; autor: string; em: string } | null;
}
export interface Mensagem {
  id: number; direcao: "entrada" | "saida"; autor: "contato" | "luiza" | "humano" | "sistema"; texto: string;
  tipo: string; origem: string; erro: string | null; criado_em: string;
}
export interface Followup {
  id: number; contato_id: number; contato: string | null; telefone: string | null; quando: string; motivo: string | null;
  texto: string; situacao: string; origem: string; criado_em: string; enviado_em: string | null;
}
export interface Lista {
  id: number; nome: string; objetivo: string; mensagem_base: string; personalizar: boolean; ativa: boolean;
  criado_em: string; total: number; por_situacao: Record<string, number>;
}
export interface Comunicado {
  id: number; titulo: string; texto: string; publico: string; lista_id: number | null; agendado_para: string | null;
  situacao: string; total: number; enviados: number; erros: number; pendentes: number; criado_em: string;
}
export interface Painel {
  conversas_hoje: number; esperando_humano: number; fila: number; followups_sugeridos: number;
  por_etapa: Record<string, number>; tokens_mes: number; respostas_luiza_hoje: number; erros_ia_mes: number;
}

export const BASE = "/api/admin/atendimento";
export const pedir = <T,>(caminho: string, metodo = "GET", corpo?: unknown) =>
  api<T>(`${BASE}${caminho}`, { method: metodo, body: corpo === undefined ? undefined : JSON.stringify(corpo) });

export const ETAPAS: Record<string, string> = {
  novo: "Novo", conversando: "Conversando", interessado: "Interessado", teste: "Em teste", negociando: "Negociando",
  cliente: "Cliente", perdido: "Perdido",
};
export const TIPOS: Record<Tipo, string> = { lead: "Lead", teste: "Em teste", cliente: "Cliente" };
export const ORIGEM_FOLLOWUP: Record<string, string> = { ia: "Sugerido pelo gestor", equipe: "Equipe", luiza: "Agendado pela Luiza", regra: "Sem resposta" };
