import { useMutation } from "@tanstack/react-query";
import { Loader2, ReceiptText, type LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { EstadoVazio } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useAtualizarEmissor, type EmpresaEmissora } from "@/lib/emissor";
import { nomeExibicao } from "@/lib/empresas";
import { EstadoSemEmpresa } from "@/pages/paginas";

/** Empresa desmarcada no emissor: liga aqui mesmo, sem sair da tela nem perder o que a pessoa ia fazer. */
export function HabilitarEmissao({ empresa, icone = ReceiptText }: { empresa: EmpresaEmissora | null; icone?: LucideIcon }) {
  const atualizar = useAtualizarEmissor();
  const habilitar = useMutation({
    mutationFn: (e: EmpresaEmissora) =>
      api("/api/emissor/empresas/emissao", { method: "PUT", body: JSON.stringify({ empresa_ids: [e.id], emite: true }) }),
    onSuccess: (_, e) => { atualizar(); toast.success(`${nomeExibicao(e)} voltou a emitir pelo Contask.`); },
    onError: (err) => toast.error((err as Error).message),
  });
  if (!empresa) return <EstadoSemEmpresa icone={icone} />;
  return (
    <EstadoVazio icone={icone} titulo={`${nomeExibicao(empresa)} está desligada no emissor`}
      acao={
        <div className="flex flex-wrap justify-center gap-2">
          <Button variante="primario" disabled={habilitar.isPending || habilitar.isSuccess} onClick={() => habilitar.mutate(empresa)}>
            {habilitar.isPending && <Loader2 className="animate-spin" />} Ligar e continuar
          </Button>
          <Button asChild><Link to={`/emissor/empresas/${empresa.id}?empresa=${empresa.id}`}>Ver configuração</Link></Button>
        </div>
      }>
      {empresa.ja_usou_emissor
        ? "Ela já foi usada no emissor e foi desmarcada depois. Serviços, tomadores e notas continuam salvos: é só ligar de novo."
        : "Ligue para emitir NFS-e por ela ou escolha outra empresa no topo da página."}
    </EstadoVazio>
  );
}
