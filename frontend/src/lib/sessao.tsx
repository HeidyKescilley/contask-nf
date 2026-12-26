import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { api } from "./api";
import { useCorDaConta } from "./tema";
import { AceiteTermos } from "@/features/termos/Termos";
import { TelaPagamentoPendente } from "@/features/assinatura/Assinatura";

export interface Usuario {
  id: number;
  email: string;
  nome: string;
  trocar_senha: boolean;
  /** suporte do Contask: vê o painel de administração (concedido só no servidor) */
  admin_sistema?: boolean;
}

export type TipoConta = "contador" | "empresa";

export interface Sessao {
  usuario: Usuario | null;
  /** tipo: contador (escritório com várias empresas) | empresa (a própria empresa, um CNPJ só) */
  escritorio: { id: number; nome: string; tipo: TipoConta; produto?: "completo" | "reforma"; plano?: PlanoConta | null; demonstracao?: boolean; uso_livre?: boolean } | null;
  tem_contabilidade: boolean;
  empresas: number;
  /** versão vigente dos Termos de Uso ainda não aceita por este usuário: o sistema fica travado até aceitar */
  termos_pendentes?: boolean;
  /** teste vencido ou mensalidade em aberto: o sistema mostra só a tela de pagamento */
  pagamento_pendente?: string | null;
  /** só sem login: aberto (local) | convite | fechado (servidor: contas criadas pelo suporte) */
  cadastro?: "aberto" | "convite" | "fechado";
  /** só sem login: dias de teste grátis de quem se cadastra pela tela (0 = conta já ativa) */
  teste_dias?: number;
  /** só sem login: formulário de teste grátis do site */
  teste_url?: string | null;
}

export interface Uso {
  mes: string;
  usados: number;
  limite: number | null;
  percentual: number | null;
  situacao: "sem_limite" | "ok" | "aviso" | "atingido" | "teste";
  teste: {
    max_empresas: number; max_emissoes: number; emissoes: number;
    max_exportacoes: number; exportacoes: number; max_dias_exportacao: number;
  } | null;
  /** teste grátis do escritório: último dia (aaaa-mm-dd) e dias que faltam, contando hoje */
  periodo_teste?: { ate: string; dias_restantes: number; oferta?: { percentual: number; ate: string } | null } | null;
}

/** Frase única de todo recurso fechado no teste grátis. */
export const CONTRATE = "Contrate um plano para ter acesso completo ao sistema.";

/** Teste grátis do escritório: XML avulso fechado, PDF só para ver, uma exportação curta e uma emissão. */
export function useTesteGratis() {
  const { data, isLoading } = useUso();
  const t = data?.teste ?? null;
  return {
    carregando: isLoading,
    emTeste: !!t,
    emissoesRestantes: t ? Math.max(t.max_emissoes - t.emissoes, 0) : null,
    maxEmissoes: t?.max_emissoes ?? null,
    exportacoesRestantes: t ? Math.max(t.max_exportacoes - t.exportacoes, 0) : null,
    maxDiasExportacao: t?.max_dias_exportacao ?? null,
  };
}

/** Conta da própria empresa: um CNPJ só e foco no emissor. */
/** Plano contratado (número de CNPJs e IA); vazio nas contas sem plano escolhido. */
export interface PlanoConta { codigo: string; nome: string; max_cnpjs: number; ia: boolean; cnpjs: number; vale_agora: boolean }

/** Conta de empresa com plano de mais de um CNPJ (Empresa Plus e Empresa Pro): lista e cadastra empresas. */
export function useVariosCnpjs() {
  const e = useSessao().data?.escritorio;
  return e?.tipo === "empresa" && (e.plano?.max_cnpjs ?? 1) > 1;
}

export function useContaEmpresa() {
  return useSessao().data?.escritorio?.tipo === "empresa";
}

/** Conta que contratou só as ferramentas da reforma tributária: menu próprio, sem as outras telas. */
export function useSoReforma() {
  return useSessao().data?.escritorio?.produto === "reforma";
}

/** Disparado pelo cliente da API quando o servidor responde 401/403 de sessão. */
export const EVENTO_SESSAO = "contask:sessao";

export function useSessao() {
  return useQuery({ queryKey: ["sessao"], queryFn: () => api<Sessao>("/api/auth/eu"), staleTime: 5 * 60_000 });
}

export function useUso(ativo = true) {
  return useQuery({ queryKey: ["uso"], queryFn: () => api<Uso>("/api/uso"), enabled: ativo, refetchInterval: 5 * 60_000 });
}

/** Reconsulta a sessão quando a API avisa que ela caiu (expirou, saiu em outra aba, troca de senha). */
function useOuvirSessao() {
  const qc = useQueryClient();
  useEffect(() => {
    const f = () => qc.invalidateQueries({ queryKey: ["sessao"] });
    window.addEventListener(EVENTO_SESSAO, f);
    return () => window.removeEventListener(EVENTO_SESSAO, f);
  }, [qc]);
}

/** Envolve as telas do sistema: sem sessão vai para /entrar; com troca pendente, para /trocar-senha. */
export function Protegido({ children }: { children: ReactNode }) {
  useOuvirSessao();
  const { data, isLoading, isError, refetch } = useSessao();
  useCorDaConta(data?.escritorio?.tipo);
  const local = useLocation();
  if (isLoading)
    return (
      <div className="mx-auto max-w-sm px-6 py-24" aria-busy="true">
        <Esqueleto className="h-48 w-full" />
      </div>
    );
  if (isError)
    return (
      <div className="mx-auto max-w-sm px-6 py-24">
        <EstadoErro mensagem="Não foi possível confirmar a sessão." tentarDeNovo={() => refetch()} />
      </div>
    );
  if (!data?.usuario) return <Navigate to="/entrar" replace state={{ voltar: local.pathname + local.search }} />;
  if (data.usuario.trocar_senha) return <Navigate to="/trocar-senha" replace />;
  if (data.termos_pendentes) return <AceiteTermos />;
  if (data.pagamento_pendente) return <TelaPagamentoPendente />;
  return <>{children}</>;
}
