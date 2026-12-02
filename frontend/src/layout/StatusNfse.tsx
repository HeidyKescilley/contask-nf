import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { toast } from "sonner";
import { Dica } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { cn } from "@/lib/utils";

type Cor = "verde" | "amarelo" | "vermelho" | "cinza";
interface Componente { id: string; nome: string; status: Cor; mensagem: string; latencia_ms: number | null; principal: boolean }
interface Situacao { status: Cor; titulo: string; mensagem: string; desde: string | null; verificado_em: string | null; componentes: Componente[] }

const COR: Record<Cor, string> = {
  verde: "bg-autorizada",
  amarelo: "bg-rejeitada",
  vermelho: "bg-cancelada",
  cinza: "bg-texto-2",
};
const ROTULO: Record<Cor, string> = { verde: "No ar", amarelo: "Instável", vermelho: "Fora do ar", cinza: "Verificando" };

function useSituacao() {
  return useQuery({
    queryKey: ["status-nfse"],
    queryFn: () => api<Situacao>("/api/status-nfse"),
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
    retry: 1,
  });
}

/** Aviso ao entrar (e quando piora): uma vez por situação, guardado na aba do navegador. */
function useAviso(s: Situacao | undefined) {
  useEffect(() => {
    if (!s || (s.status !== "amarelo" && s.status !== "vermelho")) return;
    const chave = `status-nfse:${s.status}:${s.desde ?? ""}`;
    try {
      if (sessionStorage.getItem(chave)) return;
      sessionStorage.setItem(chave, "1");
    } catch { /* sem armazenamento: avisa mesmo assim */ }
    const mostrar = s.status === "vermelho" ? toast.error : toast.warning;
    mostrar(s.titulo, { description: s.mensagem, duration: 15_000, id: "status-nfse" });
  }, [s]);
}

function Detalhes({ s }: { s: Situacao }) {
  return (
    <div className="space-y-1.5 py-0.5">
      <p className="font-medium">{s.titulo}</p>
      <p className="opacity-80">{s.mensagem}</p>
      <ul className="space-y-1 pt-1">
        {s.componentes.map((c) => (
          <li key={c.id} className="flex items-start gap-1.5">
            <span className={cn("mt-1 size-2 shrink-0 rounded-full", COR[c.status])} aria-hidden />
            <span><span className="font-medium">{c.nome}</span>: {ROTULO[c.status].toLowerCase()}
              {c.status !== "verde" && c.status !== "cinza" ? <span className="opacity-80"> ({c.mensagem})</span> : null}</span>
          </li>
        ))}
      </ul>
      {s.verificado_em && <p className="pt-1 opacity-70">Verificado em {formatarDataHora(s.verificado_em)}{s.status !== "verde" && s.desde ? ` · desde ${formatarDataHora(s.desde)}` : ""}</p>}
    </div>
  );
}

/** Bolinha do Sistema Nacional da NFS-e (ADN e Sefin Nacional): verde no ar, amarela instável, vermelha fora do ar. */
export function StatusNfse() {
  const q = useSituacao();
  useAviso(q.data);
  const s = q.data;
  const cor: Cor = s?.status ?? "cinza";
  const titulo = q.isError ? "Não foi possível verificar o Sistema Nacional da NFS-e" : s?.titulo ?? "Verificando o Sistema Nacional da NFS-e";
  const texto = s && !q.isError ? <Detalhes s={s} /> : titulo;
  return (
    <Dica texto={texto} lado="bottom">
      <button
        type="button"
        onClick={() => s && (s.status === "verde" ? toast.success : s.status === "vermelho" ? toast.error : s.status === "amarelo" ? toast.warning : toast)(s.titulo, { description: s.mensagem, id: "status-nfse" })}
        className="flex h-9 shrink-0 items-center gap-2 rounded-xl px-2 text-sm text-texto-2 hover:bg-superficie-2 hover:text-texto"
        aria-label={`${titulo}. ${s?.mensagem ?? ""}`}
      >
        <span className="relative flex size-3" aria-hidden>
          {(cor === "amarelo" || cor === "vermelho") && <span className={cn("absolute inline-flex size-full animate-ping rounded-full opacity-60", COR[cor])} />}
          <span className={cn("relative inline-flex size-3 rounded-full ring-2 ring-superficie", q.isError ? COR.cinza : COR[cor])} />
        </span>
        <span className="hidden 2xl:inline">NFS-e Nacional</span>
      </button>
    </Dica>
  );
}
