import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export interface EstadoAssistente { disponivel: boolean; motivo: string | null }

/** O assistente está liberado para o usuário? (menu e tela do chat) */
export function useEstadoAssistente(ativo = true) {
  return useQuery({
    queryKey: ["assistente", "estado"], enabled: ativo, staleTime: 60_000, retry: false,
    queryFn: () => api<EstadoAssistente>("/api/assistente/estado"),
  });
}
