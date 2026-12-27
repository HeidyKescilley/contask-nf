import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "./api";

export interface ConfigPreco {
  regime: "presumido" | "real" | "simples" | null; regime_do_cadastro: boolean;
  atividade: "comercio" | "industria" | "servico" | null; aproveita_icms: boolean;
  aliquota_padrao: number | null; cclasstrib_padrao: string | null; reducao_fornecedor: number;
  parametros: { inicio: string; cbs: number; ibs: number; fonte: string; fonte_inicio: string; versao: string };
}

export interface ProdutoVenda {
  id: number; chave_produto: string; codigo: string | null; descricao: string; ean: string | null; ncm: string | null;
  unidade: string | null; preco: number; aliquota: number; sem_pis_cofins: boolean; cclasstrib: string | null;
  data: string; numero: string | null; chave: string; notas: number;
}

export interface ProdutoCompra {
  nota_id: number; numero: string | null; data: string | null; n_item: number; fornecedor: string; chave_produto: string;
  codigo: string; descricao: string; ean: string; ncm: string; unidade: string; tipo: "mercadoria" | "servico";
  preco: number; frete: number; ipi: number; st: number; icms: number; simples: boolean; cclasstrib: string | null; notas: number;
}

export interface Cenario {
  preco_compra: number; imposto_compra: number; credito_compra: number; credito_icms: number; custo_2027: number;
  economia: number; ps: number; base: number; cbs: number; ibs: number; nota: number; variacao_final: number; variacao_credito: number;
  // a variação do preço sem os tributos em duas partes (ausentes nos cálculos salvos antes de 27/12/2026)
  variacao_pis_cofins?: number; variacao_compra?: number;
}

export interface ResultadoPreco {
  id?: number; preco_hoje: number; pis: number; irc: number; reducao_cbs: number; reducao_ibs: number; custo_hoje: number;
  credito_pis_compra: number; credito_icms_hoje: number; mantem: Cenario; baixa: Cenario | null; avisos: string[];
  classe: { codigo: string; descricao: string | null }; regime: string; nota_base?: string;
  parametros: { versao: string; inicio: string; cbs: number; ibs: number };
}

export interface PedidoPreco {
  produto: string; salvar: boolean;
  venda: { preco: string | null; aliquota: string | null; tipo: "mercadoria" | "servico"; sem_pis_cofins: boolean; cclasstrib: string | null };
  compra: { preco: string; frete: string; ipi: string; st: string; icms: string; tipo: "mercadoria" | "servico"; simples: boolean; credito_simples: string; cclasstrib: string | null } | null;
  margem: { percentual: string; sobre: "preco" | "custo"; despesas: string } | null;
  origem?: Record<string, unknown> | null;
}

export function useConfigPreco(empresaId: number | undefined) {
  return useQuery({
    queryKey: ["precificacao", empresaId, "config"], enabled: !!empresaId,
    queryFn: () => api<ConfigPreco>(`/api/empresas/${empresaId}/precificacao/config`),
  });
}

export function useSalvarConfigPreco(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (c: Partial<ConfigPreco>) => api<ConfigPreco>(`/api/empresas/${empresaId}/precificacao/config`, {
      method: "PUT", body: JSON.stringify({
        regime: c.regime || null, atividade: c.atividade || null, aproveita_icms: c.aproveita_icms ?? true,
        aliquota_padrao: c.aliquota_padrao ?? null, cclasstrib_padrao: c.cclasstrib_padrao || null,
        reducao_fornecedor: c.reducao_fornecedor ?? null,
      }),
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["precificacao", empresaId] }); toast.success("Ajustes salvos."); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useVendas(empresaId: number | undefined, q: string) {
  return useQuery({
    queryKey: ["precificacao", empresaId, "vendas", q], enabled: !!empresaId,
    queryFn: () => api<{ produtos: ProdutoVenda[]; total_itens: number }>(`/api/empresas/${empresaId}/precificacao/vendas?q=${encodeURIComponent(q)}`),
  });
}

export function useEnviarVendas(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (arquivos: File[]) => {
      const fd = new FormData();
      arquivos.forEach((f) => fd.append("arquivos", f));
      return api<{ arquivos_xml: number; itens_novos: number; ignorados: number; outras_notas: number }>(
        `/api/empresas/${empresaId}/precificacao/vendas`, { method: "POST", body: fd });
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["precificacao", empresaId, "vendas"] });
      toast.success(`${r.itens_novos} ${r.itens_novos === 1 ? "item novo" : "itens novos"} de ${r.arquivos_xml} XML.`
        + (r.outras_notas ? ` ${r.outras_notas} não são vendas desta empresa.` : ""));
    },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useCompras(empresaId: number | undefined, venda: number | null, q: string, buscar: boolean) {
  const p = venda ? `venda=${venda}` : `q=${encodeURIComponent(q)}`;
  return useQuery({
    queryKey: ["precificacao", empresaId, "compras", venda, q], enabled: !!empresaId && (!!venda || buscar),
    queryFn: () => api<{ compras: ProdutoCompra[]; ligada: { compra: ProdutoCompra; fator: number | null; por: string } | null; parecidas: ProdutoCompra[] }>(
      `/api/empresas/${empresaId}/precificacao/compras?${p}`),
  });
}

export function useSalvarVinculo(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: { venda: number; produto_compra: string; fator: number }) =>
      api(`/api/empresas/${empresaId}/precificacao/vinculo`, { method: "PUT", body: JSON.stringify(p) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["precificacao", empresaId, "compras"] }),
  });
}

export function useCalcularPreco(empresaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: PedidoPreco) => api<ResultadoPreco>(`/api/empresas/${empresaId}/precificacao/calcular`, { method: "POST", body: JSON.stringify(p) }),
    onSuccess: (_, p) => {
      if (p.salvar) { qc.invalidateQueries({ queryKey: ["precificacao", empresaId, "historico"] }); toast.success("Cálculo salvo no histórico."); }
    },
  });
}

export function useHistoricoPreco(empresaId: number | undefined) {
  return useQuery({
    queryKey: ["precificacao", empresaId, "historico"], enabled: !!empresaId,
    queryFn: () => api<{ calculos: { id: number; produto: string; criado_em: string; usuario: string | null; preco_hoje: number | null; preco_2027: number | null; versao: string }[] }>(
      `/api/empresas/${empresaId}/precificacao/historico`),
  });
}

export function useCalculoSalvo(id: number | null) {
  return useQuery({
    queryKey: ["precificacao", "calculo", id], enabled: !!id,
    queryFn: () => api<{ produto: string; entrada: PedidoPreco; resultado: ResultadoPreco }>(`/api/precificacao/calculos/${id}`),
  });
}

export function useClassesPreco() {
  return useQuery({
    queryKey: ["precificacao", "classes"], staleTime: Infinity,
    queryFn: () => api<{ classes: { codigo: string; descricao: string | null; reducao_cbs: number }[] }>("/api/precificacao/classes"),
  });
}
