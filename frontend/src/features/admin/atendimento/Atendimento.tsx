import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Bot, Clock, MessagesSquare, Send, Sparkles } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { Cabecalho } from "@/components/estados";
import { AbasBotoes } from "@/components/ui/abas";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";
import { cn } from "@/lib/utils";
import { Agenda, Funil } from "./Agenda";
import { Comunicados } from "./Comunicados";
import { Conversas } from "./Conversas";
import { Followups, Gestor } from "./Followups";
import { Listas } from "./Listas";
import { Luiza } from "./Luiza";
import { pedir, type Painel } from "./tipos";

type Aba = "conversas" | "agenda" | "followups" | "listas" | "comunicados" | "gestor" | "luiza";
const ABAS: { id: Aba; rotulo: string }[] = [
  { id: "conversas", rotulo: "Conversas" }, { id: "agenda", rotulo: "Agenda" }, { id: "followups", rotulo: "Follow-ups" }, { id: "listas", rotulo: "Listas" },
  { id: "comunicados", rotulo: "Comunicados" }, { id: "gestor", rotulo: "Gestor" }, { id: "luiza", rotulo: "Luiza e IA" },
];

/** Atendimento pelo WhatsApp: a Luiza (vendas e suporte), o gestor de follow-ups, listas e comunicados. */
export function Atendimento() {
  const sessao = useSessaoAdmin();
  const [params, setParams] = useSearchParams();
  const aba = (ABAS.find((a) => a.id === params.get("aba"))?.id ?? "conversas") as Aba;
  const trocar = (id: Aba) => setParams((p) => { const n = new URLSearchParams(p); n.set("aba", id); n.delete("contato"); return n; }, { replace: true });
  const painel = useQuery({ queryKey: ["admin", "atendimento", "painel"], queryFn: () => pedir<Painel>("/painel"),
    enabled: !!sessao.data?.usuario, refetchInterval: 20_000 });
  const p = painel.data;
  return (
    <>
      <Cabecalho titulo="Atendimento"
        descricao="A Luiza atende pelo WhatsApp do Contask 24 horas: vende para quem ainda não é cliente e resolve o suporte de quem é. Quando não consegue seguir, chama a equipe pelo WhatsApp." />
      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-5">
        <Numero icone={MessagesSquare} rotulo="Conversas hoje" valor={p?.conversas_hoje} />
        <Numero icone={AlertTriangle} rotulo="Esperando humano" valor={p?.esperando_humano} alerta={!!p?.esperando_humano}
          aoClicar={() => setParams({ aba: "conversas", filtro: "humano" })} />
        <Numero icone={Bot} rotulo="Respostas da Luiza hoje" valor={p?.respostas_luiza_hoje} />
        <Numero icone={Sparkles} rotulo="Follow-ups para aprovar" valor={p?.followups_sugeridos} aoClicar={() => trocar("followups")} />
        <Numero icone={Send} rotulo="Na fila de envio" valor={p?.fila} />
      </div>
      {p?.funil && <Funil linhas={p.funil.canais} />}
      <AbasBotoes rotulo="Seções do atendimento" itens={ABAS} valor={aba} aoTrocar={trocar} className="mb-5" />
      {aba === "conversas" && <Conversas />}
      {aba === "agenda" && <Agenda />}
      {aba === "followups" && <Followups />}
      {aba === "listas" && <Listas />}
      {aba === "comunicados" && <Comunicados />}
      {aba === "gestor" && <Gestor />}
      {aba === "luiza" && <Luiza />}
    </>
  );
}

function Numero({ icone: Icone, rotulo, valor, alerta, aoClicar }: {
  icone: typeof Clock; rotulo: string; valor: number | undefined; alerta?: boolean; aoClicar?: () => void;
}) {
  const Tag = aoClicar ? "button" : "div";
  return (
    <Tag type={aoClicar ? "button" : undefined} onClick={aoClicar}
      className={cn("flex min-w-0 items-center gap-3 rounded-xl border border-borda bg-superficie p-3 text-left",
        aoClicar && "transition-colors hover:border-borda-forte", alerta && "border-rejeitada/40 bg-rejeitada-suave")}>
      <span className={cn("grid size-9 shrink-0 place-items-center rounded-lg bg-primaria/10 text-destaque", alerta && "bg-rejeitada/15 text-rejeitada")}>
        <Icone className="size-4" aria-hidden />
      </span>
      <span className="min-w-0">
        <span className="block text-xl font-bold tabular-nums leading-tight">{valor ?? "–"}</span>
        <span className="block text-xs leading-tight text-texto-2">{rotulo}</span>
      </span>
    </Tag>
  );
}
