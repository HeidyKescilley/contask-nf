import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BarChart3, CreditCard, KeyRound, MessageCircle, LogOut, Plug, Sparkles, UserRound } from "lucide-react";
import { abrirNovidades } from "@/features/novidades/Novidades";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { api } from "@/lib/api";
import { useSessao, useSoReforma } from "@/lib/sessao";

/** Conta da sessão: e-mail e saída. */
export function MenuUsuario() {
  const { data } = useSessao();
  const qc = useQueryClient();
  const navegar = useNavigate();
  const sair = useMutation({
    mutationFn: () => api<void>("/api/auth/sair", { method: "POST" }),
    onSuccess: async () => {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "sessao" });
      await qc.invalidateQueries({ queryKey: ["sessao"] });
      navegar("/entrar", { replace: true });
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const soReforma = useSoReforma();
  const u = data?.usuario;
  if (!u) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variante="fantasma" tamanho="icone" aria-label={`Conta: ${u.nome}`}>
          <UserRound />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-56">
        <DropdownMenuLabel data-privado>
          <div className="truncate text-sm font-medium text-texto">{u.nome}</div>
          <div className="truncate text-xs font-normal text-texto-2">{u.email}</div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {!soReforma && <DropdownMenuItem onSelect={() => navegar("/configuracoes")}><UserRound /> Meu perfil</DropdownMenuItem>}
        {!soReforma && <DropdownMenuItem onSelect={() => navegar("/configuracoes?aba=whatsapp")}><MessageCircle /> WhatsApp</DropdownMenuItem>}
        {!soReforma && <DropdownMenuItem onSelect={() => navegar("/configuracoes?aba=uso")}><BarChart3 /> Uso do plano</DropdownMenuItem>}
        <DropdownMenuItem onSelect={() => navegar("/assinatura")}><CreditCard /> Plano e pagamento</DropdownMenuItem>
        {!soReforma && <DropdownMenuItem onSelect={() => navegar("/configuracoes?aba=assistente")}><Plug /> Assistente e MCP</DropdownMenuItem>}
        {!soReforma && <DropdownMenuItem onSelect={() => abrirNovidades()}><Sparkles /> Novidades</DropdownMenuItem>}
        <DropdownMenuItem onSelect={() => navegar("/trocar-senha")}><KeyRound /> Trocar senha</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => sair.mutate()} disabled={sair.isPending}><LogOut /> Sair</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
