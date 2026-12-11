import { FlaskConical } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { AbasNav } from "@/components/ui/abas";
import { useEmpresasEmissoras } from "@/lib/emissor";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { useContaEmpresa } from "@/lib/sessao";

const ABAS = [
  { rota: "/emissor", rotulo: "Notas", ativa: (p: string) => p === "/emissor" },
  { rota: "/emissor/emitir", rotulo: "Emitir nota", ativa: (p: string) => p === "/emissor/emitir" },
  { rota: "/emissor/lote", rotulo: "Emitir em lote", ativa: (p: string) => p === "/emissor/lote" },
  { rota: "/emissor/recorrentes", rotulo: "Recorrentes", ativa: (p: string) => p.startsWith("/emissor/recorrentes") },
  { rota: "/emissor/empresas", rotulo: "Empresas emissoras", ativa: (p: string) => p.startsWith("/emissor/empresas") },
  { rota: "/emissor/tomadores", rotulo: "Tomadores", ativa: (p: string) => p === "/emissor/tomadores" },
];

/** Aviso de homologação: só aparece quando a empresa selecionada emite na homologação. */
export function FaixaAmbiente({ empresaId }: { empresaId?: number | null }) {
  const { empresa: selecionada } = useEmpresaSelecionada();
  const empresas = useEmpresasEmissoras();
  const id = empresaId ?? selecionada?.id;
  const e = empresas.data?.find((x) => x.id === id);
  if (!e || !e.emite_nfse || e.ambiente !== 2) return null;
  return (
    <div role="status" className="mb-4 flex items-start gap-2.5 rounded-xl border border-rejeitada/25 bg-rejeitada-suave px-3.5 py-2.5 text-sm">
      <FlaskConical className="mt-0.5 size-4 shrink-0 text-rejeitada" aria-hidden />
      <p className="min-w-0 flex-1"><strong>Homologação.</strong> As notas desta empresa vão para a produção restrita da Sefin e não têm valor fiscal.{" "}
      <Link to={`/emissor/empresas/${e.id}?empresa=${e.id}`} className="whitespace-nowrap font-medium text-destaque underline-offset-2 hover:underline">Mudar o ambiente</Link></p>
    </div>
  );
}

/** Abas da área do emissor de NFS-e. */
export function AbasEmissor({ empresaId }: { empresaId?: number | null }) {
  const { pathname, search } = useLocation();
  // Só a empresa selecionada segue entre as abas; filtros e ids de uma página não vão para a outra
  const empresa = new URLSearchParams(search).get("empresa");
  const busca = empresa ? `?empresa=${empresa}` : "";
  const contaEmpresa = useContaEmpresa();
  return (
    <>
      <FaixaAmbiente empresaId={empresaId} />
      <AbasNav rotulo="Seções do emissor" itens={ABAS.map((a) => ({
        chave: a.rota, para: { pathname: a.rota, search: busca }, ativa: a.ativa(pathname),
        rotulo: contaEmpresa && a.rota === "/emissor/empresas" ? "Dados de emissão" : a.rotulo,
      }))} />
    </>
  );
}
