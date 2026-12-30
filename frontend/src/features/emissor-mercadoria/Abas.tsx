import { FlaskConical } from "lucide-react";
import { useLocation } from "react-router-dom";
import { AbasNav } from "@/components/ui/abas";
import { useContaEmpresa } from "@/lib/sessao";
import { nomeModelo, rotaTela, type ModeloMercadoria } from "@/lib/emissorMercadoria";

export function FaixaHomologacao({ modelo }: { modelo: ModeloMercadoria }) {
  return (
    <div role="status" className="mb-4 flex items-start gap-2.5 rounded-xl border border-rejeitada/25 bg-rejeitada-suave px-3.5 py-2.5 text-sm">
      <FlaskConical className="mt-0.5 size-4 shrink-0 text-rejeitada" aria-hidden />
      <p><strong>Homologação.</strong> As {nomeModelo(modelo)} desta tela vão para a homologação da SEFAZ e não têm valor fiscal. A produção ainda não está liberada.</p>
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
