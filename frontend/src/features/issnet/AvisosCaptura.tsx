import { AlertTriangle, ChevronDown, FlaskConical, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { useCentral } from "@/lib/buscas";
import { useEmpresas } from "@/lib/empresas";
import { cn, gravarLocal, lerLocal } from "@/lib/utils";

/**
 * Avisos sobre a captura das notas, enquanto durarem a falha do Portal Nacional e o teste do ISSNet.
 * Nas telas, cada um pode ser fechado (fica guardado no navegador); na Central de Buscas, ficam sempre.
 * Mudou o texto de um aviso? Troque a versão dele, para aparecer de novo a quem já fechou.
 */
const VERSAO = { portal: "2026-12-a", issnet: "2026-12-a" };
type Id = keyof typeof VERSAO;
const chave = (id: Id) => `contask-aviso-${id}`;

export function AvisosCaptura({ fixo = false, className }: { fixo?: boolean; className?: string }) {
  const { data: empresas } = useEmpresas();
  const { abrir } = useCentral();
  const temDf = !!empresas?.some((e) => e.ativa && e.uf === "DF");
  return (
    <div className={cn("space-y-2 empty:hidden", className)}>
      <AvisoCaptura id="portal" fixo={fixo} icone={<AlertTriangle className="size-4 text-rejeitada" aria-hidden />}
        titulo="Portal Nacional com notas faltando desde outubro de 2026"
        resumo="Afeta as empresas que não são obrigadas a emitir pelo Portal Nacional, como as do Lucro Presumido.">
        <p>
          Desde 10/2026, parte das notas que essas empresas emitem não aparece no Portal Nacional, nem para elas nem para quem recebeu. Algumas chegam, outras não, e os totais
          ficam incompletos. A falha é do sistema do governo, não do Contask NF nem da sua conta: quem entra no Portal Nacional
          manualmente também não encontra essas notas.
        </p>
        <p>
          Até a correção, confira os totais antes de fechar o mês. Se faltar alguma nota, inclua o arquivo
          em <strong>Serviços Prestados</strong> ou <strong>Serviços Tomados</strong>, no botão <strong>Enviar XML</strong>.
        </p>
      </AvisoCaptura>
      {temDf && (
        <AvisoCaptura id="issnet" fixo={fixo} icone={<FlaskConical className="size-4 text-destaque" aria-hidden />}
          titulo="Em fase de teste: notas buscadas direto no ISSNet do DF"
          resumo="Para as empresas do Distrito Federal que não optam pelo Simples Nacional.">
          <p>
            Para cobrir a falha do Portal Nacional e manter tudo em um só lugar, o Contask NF também busca as notas direto no
            ISSNet, desde 10/2026. Elas aparecem nas listas com a etiqueta <strong>ISSNet DF</strong>.
          </p>
          <p>
            O ISSNet é instável. Quando ele falha, o sistema tenta de novo sozinho, sem atrapalhar a busca no Portal Nacional, mas
            durante o teste ainda pode faltar alguma nota. Confira com o ISSNet antes de fechar o mês.
          </p>
          {!fixo && <Button tamanho="pequeno" onClick={() => abrir()}>Ver a situação das buscas</Button>}
        </AvisoCaptura>
      )}
    </div>
  );
}

function AvisoCaptura({ id, titulo, resumo, icone, fixo, children }: {
  id: Id; titulo: string; resumo: string; icone: ReactNode; fixo: boolean; children: ReactNode;
}) {
  const [fechado, setFechado] = useState(() => !fixo && lerLocal(chave(id)) === VERSAO[id]);
  const [aberto, setAberto] = useState(false);
  if (fechado) return null;
  return (
    <section aria-label={titulo} className={cn("rounded-xl border text-sm", id === "portal" ? "border-rejeitada/25 bg-rejeitada-suave" : "border-destaque/20 bg-destaque-suave")}>
      <div className="flex items-start gap-1 pr-1.5">
        <button type="button" onClick={() => setAberto((a) => !a)} aria-expanded={aberto} className="flex min-w-0 flex-1 items-start gap-2.5 rounded-xl px-3.5 py-2.5 text-left">
          <span className="mt-0.5 shrink-0">{icone}</span>
          <span className="min-w-0 flex-1 leading-relaxed"><strong className="font-medium">{titulo}.</strong> {resumo}</span>
          <span className="mt-0.5 inline-flex shrink-0 items-center gap-1 text-[13px] font-medium text-destaque">
            <span className="hidden sm:inline">{aberto ? "Ver menos" : "Entenda"}</span>
            <ChevronDown className={cn("size-4 transition-transform", aberto && "rotate-180")} aria-hidden />
          </span>
        </button>
        {!fixo && (
          <button type="button" aria-label={`Fechar aviso: ${titulo}`} onClick={() => { gravarLocal(chave(id), VERSAO[id]); setFechado(true); }}
            className="toque mt-1 flex size-8 max-md:-mt-0.5 shrink-0 items-center justify-center rounded-lg text-texto-2 hover:bg-superficie hover:text-texto">
            <X className="size-4" aria-hidden />
          </button>
        )}
      </div>
      {aberto && <div className="max-w-3xl space-y-2 px-3.5 pb-3.5 leading-relaxed sm:pl-10">{children}</div>}
    </section>
  );
}
