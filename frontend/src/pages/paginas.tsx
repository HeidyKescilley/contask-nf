import { KeyRound, LayoutDashboard, Plus } from "lucide-react";
import { Link } from "react-router-dom";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { useContaEmpresa, useSessao } from "@/lib/sessao";

function IrParaContabilidade() {
  const contaEmpresa = useContaEmpresa();
  return (
    <Button variante="primario" asChild>
      <Link to="/contabilidade">
        <KeyRound /> {contaEmpresa ? "Cadastrar minha empresa" : "Cadastrar a contabilidade"}
      </Link>
    </Button>
  );
}

/** Sem contabilidade ou sem empresa selecionada (usado pelas páginas que dependem de empresa). */
export function EstadoSemEmpresa({ icone }: { icone: typeof LayoutDashboard }) {
  const sessao = useSessao();
  const contaEmpresa = sessao.data?.escritorio?.tipo === "empresa";
  if (sessao.isLoading) return <Esqueleto className="h-64 w-full" />;
  if (sessao.isError) return <EstadoErro mensagem={(sessao.error as Error).message} tentarDeNovo={() => sessao.refetch()} />;
  if (!sessao.data?.tem_contabilidade && contaEmpresa)
    return (
      <EstadoVazio icone={icone} titulo="Sua empresa ainda não foi cadastrada" acao={<IrParaContabilidade />}>
        Primeiro uso: cadastre sua empresa pelo CNPJ e envie o certificado digital (e-CNPJ A1) dela. Depois é só
        emitir as notas; as que você já emitiu e recebeu chegam sozinhas.
      </EstadoVazio>
    );
  if (!sessao.data?.tem_contabilidade)
    return (
      <EstadoVazio icone={icone} titulo="Nenhuma empresa cadastrada" acao={<IrParaContabilidade />}>
        Primeiro uso: cadastre a contabilidade e o certificado dela. Depois, cadastre as empresas pelo CNPJ e a
        busca das notas começa sozinha.
      </EstadoVazio>
    );
  if (contaEmpresa)
    return <EstadoVazio icone={icone} titulo="Carregando sua empresa">Selecione sua empresa no seletor do topo.</EstadoVazio>;
  return (
    <EstadoVazio icone={icone} titulo="Nenhuma empresa selecionada"
      acao={<Button variante="primario" asChild><Link to="/empresas/nova"><Plus /> Nova empresa</Link></Button>}>
      Escolha uma empresa no seletor do topo ou cadastre uma nova.
    </EstadoVazio>
  );
}

export function NaoEncontrada() {
  return (
    <EstadoVazio icone={LayoutDashboard} titulo="Página não encontrada" acao={<Button asChild><Link to="/dashboard">Ir para o Dashboard</Link></Button>}>
      O endereço não corresponde a nenhuma tela.
    </EstadoVazio>
  );
}
