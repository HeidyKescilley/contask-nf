import { FlaskConical } from "lucide-react";
import { useLocation } from "react-router-dom";
import { AbasNav } from "@/components/ui/abas";
import { useContaEmpresa } from "@/lib/sessao";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { nomeModelo, rotaTela, useEmpresasMercadoria, type ModeloMercadoria } from "@/lib/emissorMercadoria";

/** Aviso de homologação da empresa selecionada. Em produção não aparece: a nota tem valor fiscal. */
export function FaixaHomologacao({ modelo }: { modelo: ModeloMercadoria }) {
  const { empresa: selecionada } = useEmpresaSelecionada();
  const empresas = useEmpresasMercadoria(modelo);
  const empresa = (empresas.data ?? []).find((e) => e.id === selecionada?.id);
  if (!empresa || !empresa.emite || empresa.ambiente === "producao") return null;
  return (
    <div role="status" className="mb-4 flex items-start gap-2.5 rounded-xl border border-rejeitada/25 bg-rejeitada-suave px-3.5 py-2.5 text-sm">
      <FlaskConical className="mt-0.5 size-4 shrink-0 text-rejeitada" aria-hidden />
      <p><strong>Homologação.</strong> As {nomeModelo(modelo)} desta empresa vão para a homologação da SEFAZ e não têm valor fiscal.
        {empresa.producao_disponivel ? " Para emitir notas de verdade, escolha Produção no cadastro da empresa." : " A produção ainda não está liberada."}</p>
    </div>
  );
}

export function AbasMercadoria({ modelo }: { modelo: ModeloMercadoria }) {
  const { pathname, search } = useLocation();
  const empresa = new URLSearchParams(search).get("empresa");
  const busca = empresa ? `?empresa=${empresa}` : "";
  const base = rotaTela(modelo);
  const contaEmpresa = useContaEmpresa();
  const abas = [
    { rota: base, rotulo: "Notas", ativa: pathname === base },
    { rota: `${base}/emitir`, rotulo: "Emitir nota", ativa: pathname === `${base}/emitir` },
    { rota: `${base}/cadastros`, rotulo: "Produtos e clientes", ativa: pathname === `${base}/cadastros` },
    { rota: `${base}/empresas`, rotulo: contaEmpresa ? "Dados de emissão" : "Empresas emissoras", ativa: pathname.startsWith(`${base}/empresas`) },
  ];
  return (
    <>
      <FaixaHomologacao modelo={modelo} />
      <AbasNav rotulo={`Seções do emissor de ${nomeModelo(modelo)}`} itens={abas.map((a) => ({
        chave: a.rota, para: { pathname: a.rota, search: busca }, ativa: a.ativa, rotulo: a.rotulo,
      }))} />
    </>
  );
}
