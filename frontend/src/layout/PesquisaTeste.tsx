import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Gift, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

interface Pendente {
  mostrar: boolean;
  percentual?: number;
  meses?: number;
  funcoes?: Record<string, string>;
  motivos?: Record<string, string>;
}

const FACILIDADE = ["Muito difícil", "Difícil", "Normal", "Fácil", "Muito fácil"];
const PRETENDE = [{ valor: "sim", rotulo: "Sim" }, { valor: "talvez", rotulo: "Talvez" }, { valor: "nao", rotulo: "Não" }] as const;

function Opcao({ ativo, onClick, children, rotulo }: { ativo: boolean; onClick: () => void; children: React.ReactNode; rotulo?: string }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={ativo} aria-label={rotulo}
      className={cn("min-h-10 rounded-xl border px-3 py-2 text-sm transition-colors", ativo
        ? "border-destaque bg-destaque-suave text-texto" : "border-borda hover:bg-superficie-2")}>{children}</button>
  );
}

/** Pesquisa do teste grátis: aparece no 7º dia (regra em backend/app/pesquisa_teste.py) e dá 20% nas 3 primeiras mensalidades. */
export function PesquisaTeste() {
  const qc = useQueryClient();
  const pendente = useQuery({ queryKey: ["uso", "pesquisa-teste"], queryFn: () => api<Pendente>("/api/uso/pesquisa-teste"), staleTime: Infinity, retry: false });
  const [aberta, setAberta] = useState(false);
  const [nps, setNps] = useState<number | null>(null);
  const [facilidade, setFacilidade] = useState<number | null>(null);
  const [gostou, setGostou] = useState<string[]>([]);
  const [dificuldade, setDificuldade] = useState("");
  const [melhorias, setMelhorias] = useState("");
  const [novaFuncao, setNovaFuncao] = useState("");
  const [pretende, setPretende] = useState<string | null>(null);
  const [motivo, setMotivo] = useState<string | null>(null);
  const [pronto, setPronto] = useState<string | null>(null);
  const d = pendente.data;

  useEffect(() => {
    if (!d?.mostrar) return;
    const veioDoEmail = new URLSearchParams(window.location.search).get("pesquisa") === "teste";
    const t = window.setTimeout(() => setAberta(true), veioDoEmail ? 300 : 15_000); // não interrompe quem acabou de entrar
    return () => clearTimeout(t);
  }, [d?.mostrar]);

  const responder = useMutation({
    mutationFn: (adiada: boolean) => api<{ mensagem?: string }>("/api/uso/pesquisa-teste", {
      method: "POST", body: JSON.stringify(adiada ? { adiada: true } : {
        nps, facilidade, gostou, pretende, motivo: pretende && pretende !== "sim" ? motivo : null,
        dificuldade: dificuldade.trim() || null, melhorias: melhorias.trim() || null, nova_funcao: novaFuncao.trim() || null,
      }),
    }),
    onSuccess: (r, adiada) => {
      if (adiada) setAberta(false);
      else setPronto(r.mensagem ?? "Obrigado!");
      qc.invalidateQueries({ queryKey: ["assinatura"] });
    },
  });

  const temTexto = !!(dificuldade.trim() || melhorias.trim() || novaFuncao.trim());
  const podeEnviar = nps !== null && pretende !== null && temTexto && !responder.isPending;
  const fechar = () => {
    if (pronto) { setAberta(false); qc.setQueryData(["uso", "pesquisa-teste"], { mostrar: false }); return; }
    if (!responder.isPending) responder.mutate(true);
  };

  return (
    <Dialog open={aberta} onOpenChange={(v) => { if (!v) fechar(); }}>
      {aberta && d?.mostrar && (
        <DialogContent largo titulo={pronto ? "Obrigado pela sua opinião!" : "Como está sendo o seu teste?"}
          descricao={pronto ? undefined : `Leva uns 2 minutos. Respondendo, você ganha ${d.percentual}% de desconto nas ${d.meses} primeiras mensalidades.`}>
          {pronto ? (
            <div className="grid gap-4">
              <div className="flex items-start gap-3 rounded-xl bg-destaque-suave p-4">
                <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-destaque" aria-hidden />
                <p className="text-sm">{pronto}</p>
              </div>
              <p className="text-sm text-texto-2">A nossa equipe lê cada resposta. Se você contou uma dificuldade, a gente fala com você.</p>
              <div className="flex justify-end"><Button variante="primario" onClick={fechar}>Fechar</Button></div>
            </div>
          ) : (
            <div className="grid gap-5">
              <div className="flex items-center gap-2 rounded-xl border border-borda bg-superficie-2 px-3 py-2 text-sm">
                <Gift className="size-4 shrink-0 text-destaque" aria-hidden />
                <span>{d.percentual}% de desconto nas {d.meses} primeiras mensalidades, uma vez por conta.</span>
              </div>
              <fieldset>
                <legend className="mb-2 text-sm font-medium">De 0 a 10, quanto você recomendaria o Contask NF a um colega?</legend>
                <div className="grid grid-cols-11 gap-1">
                  {Array.from({ length: 11 }, (_, i) => (
                    <button key={i} type="button" onClick={() => setNps(i)} aria-pressed={nps === i} aria-label={`Nota ${i}`}
                      className={cn("h-10 rounded-lg border font-num text-sm tabular-nums transition-colors", nps === i
                        ? "border-destaque bg-primaria text-primaria-texto" : "border-borda hover:bg-superficie-2")}>{i}</button>
                  ))}
                </div>
                <div className="mt-1 flex justify-between text-xs text-texto-2"><span>Nada provável</span><span>Muito provável</span></div>
              </fieldset>
              <fieldset>
                <legend className="mb-2 text-sm font-medium">O sistema está sendo fácil de usar?</legend>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                  {FACILIDADE.map((r, i) => <Opcao key={r} ativo={facilidade === i + 1} onClick={() => setFacilidade(i + 1)}>{r}</Opcao>)}
                </div>
              </fieldset>
              <fieldset>
                <legend className="mb-2 text-sm font-medium">O que mais ajudou até agora? <span className="font-normal text-texto-2">(marque quantas quiser)</span></legend>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(d.funcoes ?? {}).map(([k, r]) => (
                    <Opcao key={k} ativo={gostou.includes(k)} onClick={() => setGostou((g) => g.includes(k) ? g.filter((x) => x !== k) : [...g, k])}>{r}</Opcao>
                  ))}
                </div>
              </fieldset>
              <Campo rotulo="Onde você travou ou achou difícil?">
                {(p) => <textarea {...p} rows={2} maxLength={2000} value={dificuldade} onChange={(e) => setDificuldade(e.target.value)} className={estiloTexto} placeholder="Ex.: não achei onde cadastrar o certificado" />}
              </Campo>
              <Campo rotulo="O que você melhoraria no que já existe?">
                {(p) => <textarea {...p} rows={2} maxLength={2000} value={melhorias} onChange={(e) => setMelhorias(e.target.value)} className={estiloTexto} />}
              </Campo>
              <Campo rotulo="Que função nova faria o Contask NF ainda mais útil para você?">
                {(p) => <textarea {...p} rows={2} maxLength={2000} value={novaFuncao} onChange={(e) => setNovaFuncao(e.target.value)} className={estiloTexto} />}
              </Campo>
              <fieldset>
                <legend className="mb-2 text-sm font-medium">Você pretende assinar depois do teste?</legend>
                <div className="grid grid-cols-3 gap-2">
                  {PRETENDE.map((o) => <Opcao key={o.valor} ativo={pretende === o.valor} onClick={() => setPretende(o.valor)}>{o.rotulo}</Opcao>)}
                </div>
              </fieldset>
              {pretende && pretende !== "sim" && (
                <fieldset>
                  <legend className="mb-2 text-sm font-medium">O que pesa mais na decisão?</legend>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(d.motivos ?? {}).map(([k, r]) => <Opcao key={k} ativo={motivo === k} onClick={() => setMotivo(k)}>{r}</Opcao>)}
                  </div>
                </fieldset>
              )}
              {responder.isError && <Aviso tom="erro">{(responder.error as Error).message}</Aviso>}
              {!temTexto && nps !== null && <p className="text-xs text-texto-2">Para ganhar o desconto, conte pelo menos uma dificuldade, melhoria ou função nova.</p>}
              <div className="sticky bottom-0 flex flex-wrap justify-end gap-2 bg-superficie pt-2">
                <Button variante="fantasma" disabled={responder.isPending} onClick={() => responder.mutate(true)}>Responder depois</Button>
                <Button variante="primario" disabled={!podeEnviar} onClick={() => responder.mutate(false)}>
                  {responder.isPending && <Loader2 className="animate-spin" />} Enviar e ganhar {d.percentual}%
                </Button>
              </div>
            </div>
          )}
        </DialogContent>
      )}
    </Dialog>
  );
}
