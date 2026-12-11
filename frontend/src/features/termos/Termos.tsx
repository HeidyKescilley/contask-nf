import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Loader2, LogOut, ShieldCheck } from "lucide-react";
import { Fragment, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { AbasBotoes } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { MenuTema } from "@/layout/MenuTema";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

export interface VersaoTermos {
  id: number;
  numero: number;
  titulo: string;
  resumo: string | null;
  termos: string;
  contrato: string;
  hash: string | null;
  publicado_em: string | null;
}

export const useTermosVigentes = () =>
  useQuery({ queryKey: ["termos-vigentes"], queryFn: () => api<VersaoTermos | null>("/api/termos/vigente"), staleTime: 60_000 });

export const dataHora = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "—";
export const dataBr = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleDateString("pt-BR") : "—");

// ---------------------------------------------------------------------------
// Markdown simples dos termos (títulos, listas, negrito, itálico, citações). Sem HTML vindo do texto.
// ---------------------------------------------------------------------------

function emLinha(t: string): ReactNode[] {
  const partes = t.split(/(\*\*[^*]+\*\*|_[^_]+_)/g);
  return partes.map((p, i) =>
    p.startsWith("**") && p.endsWith("**") && p.length > 4 ? <strong key={i}>{p.slice(2, -2)}</strong>
      : p.startsWith("_") && p.endsWith("_") && p.length > 2 ? <em key={i}>{p.slice(1, -1)}</em>
        : <Fragment key={i}>{p}</Fragment>);
}

export function Markdown({ texto }: { texto: string }) {
  const blocos: ReactNode[] = [];
  const linhas = texto.replace(/\r/g, "").split("\n");
  let i = 0;
  while (i < linhas.length) {
    const l = linhas[i];
    if (!l.trim()) { i++; continue; }
    const h = /^(#{1,4})\s+(.*)$/.exec(l);
    if (h) {
      const nivel = h[1].length;
      blocos.push(nivel <= 2
        ? <h3 key={i} className="mt-6 text-base font-semibold first:mt-0">{emLinha(h[2])}</h3>
        : <h4 key={i} className="mt-4 text-sm font-semibold">{emLinha(h[2])}</h4>);
      i++; continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(l)) {
      // lista (com subitens indentados)
      const itens: { nivel: number; ordenada: boolean; texto: string }[] = [];
      while (i < linhas.length && (/^\s*([-*]|\d+\.)\s+/.test(linhas[i]) || (/^\s{2,}\S/.test(linhas[i]) && itens.length))) {
        const m = /^(\s*)([-*]|\d+\.)\s+(.*)$/.exec(linhas[i]);
        if (m) itens.push({ nivel: m[1].length >= 2 ? 1 : 0, ordenada: /\d/.test(m[2]), texto: m[3] });
        else itens[itens.length - 1].texto += " " + linhas[i].trim();
        i++;
      }
      const Lista = itens[0].ordenada ? "ol" : "ul";
      blocos.push(
        <Lista key={i} className={cn("my-2 space-y-1 pl-5", itens[0].ordenada ? "list-decimal" : "list-disc")}>
          {itens.map((it, k) => (
            <li key={k} className={cn(it.nivel && "ml-5 list-[circle]")}>{emLinha(it.texto)}</li>
          ))}
        </Lista>);
      continue;
    }
    if (l.startsWith(">")) {
      const cit: string[] = [];
      while (i < linhas.length && linhas[i].startsWith(">")) cit.push(linhas[i++].replace(/^>\s?/, ""));
      blocos.push(<blockquote key={i} className="my-2 border-l-2 border-borda pl-3 text-texto-2">{emLinha(cit.join(" "))}</blockquote>);
      continue;
    }
    const par: string[] = [];
    while (i < linhas.length && linhas[i].trim() && !/^(#{1,4}\s|>|\s*([-*]|\d+\.)\s)/.test(linhas[i])) par.push(linhas[i++].trim());
    blocos.push(<p key={i} className="my-2">{emLinha(par.join(" "))}</p>);
  }
  return <div className="text-sm leading-relaxed text-texto">{blocos}</div>;
}

/** Texto dos termos com abas Termos de Uso / Contrato. */
export function TextoTermos({ versao, altura = "max-h-[50vh]" }: { versao: Pick<VersaoTermos, "termos" | "contrato">; altura?: string }) {
  const [aba, setAba] = useState<"termos" | "contrato">("termos");
  return (
    <div>
      <AbasBotoes rotulo="Documento" valor={aba} aoTrocar={setAba}
        itens={[{ id: "termos", rotulo: "Termos de Uso" }, { id: "contrato", rotulo: "Contrato" }]} />
      <div tabIndex={0} aria-label={aba === "termos" ? "Texto dos Termos de Uso" : "Texto do Contrato"}
        className={cn("mt-3 overflow-y-auto rounded-xl border border-borda bg-fundo px-4 py-3 sm:px-5", altura)}>
        <Markdown texto={aba === "termos" ? versao.termos : versao.contrato} />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Aceite obrigatório (quem já tem conta, ou conta criada pela administração no primeiro acesso)
// ---------------------------------------------------------------------------

export function AceiteTermos() {
  const qc = useQueryClient();
  const v = useTermosVigentes();
  const [li, setLi] = useState(false);
  const aceitar = useMutation({
    mutationFn: () => api("/api/termos/aceitar", { method: "POST", body: JSON.stringify({ versao: v.data?.numero }) }),
    onSuccess: () => qc.invalidateQueries(),
    onError: () => v.refetch(),
  });
  const sair = useMutation({
    mutationFn: () => api("/api/auth/sair", { method: "POST" }),
    onSettled: () => { qc.clear(); window.location.assign("/entrar"); },
  });

  return (
    <div className="flex min-h-dvh flex-col bg-fundo">
      <div className="flex items-center justify-between p-4">
        <span className="text-lg font-semibold tracking-tight">Contask <span className="text-destaque">NF</span></span>
        <MenuTema />
      </div>
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 pb-10">
        <section className="rounded-2xl border border-borda bg-superficie p-5 shadow-2 sm:p-7">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-destaque-suave px-2.5 py-1 text-xs font-medium text-destaque">
            <FileText className="size-3.5" aria-hidden /> {v.data ? `Versão ${v.data.numero}, de ${dataBr(v.data.publicado_em)}` : "Termos de Uso"}
          </span>
          <h1 className="mt-3 text-xl font-semibold tracking-[-0.015em]">{v.data?.titulo ?? "Termos de Uso e Contrato"}</h1>
          <p className="mt-1 text-sm text-texto-2">Para continuar usando o Contask NF, leia e aceite os Termos de Uso e o Contrato.</p>

          <div className="mt-5">
            {v.isLoading && <Esqueleto className="h-80 w-full" />}
            {v.isError && <EstadoErro mensagem={(v.error as Error).message} tentarDeNovo={() => v.refetch()} />}
            {v.data && (
              <>
                {v.data.resumo && <div className="mb-4"><Aviso tom="info"><strong>O que mudou:</strong> {v.data.resumo}</Aviso></div>}
                <TextoTermos versao={v.data} />
              </>
            )}
            {v.isSuccess && !v.data && (
              <Aviso tom="info">Não há termos para aceitar agora. <button className="text-destaque underline" onClick={() => qc.invalidateQueries()}>Continuar</button></Aviso>
            )}
          </div>

          {aceitar.isError && <div className="mt-4"><Aviso tom="erro">{(aceitar.error as Error).message}</Aviso></div>}
          <label className="mt-5 flex items-start gap-2.5 text-sm">
            <input type="checkbox" checked={li} onChange={(e) => setLi(e.target.checked)} disabled={!v.data} className="mt-0.5 size-4 shrink-0 accent-[var(--destaque)]" />
            <span>Li e aceito os Termos de Uso e o Contrato do Contask NF{v.data ? ` (versão ${v.data.numero})` : ""}.</span>
          </label>
          <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-between">
            <Button variante="fantasma" onClick={() => sair.mutate()} disabled={sair.isPending}><LogOut /> Sair</Button>
            <Button variante="primario" onClick={() => aceitar.mutate()} disabled={!li || !v.data || aceitar.isPending}>
              {aceitar.isPending ? <Loader2 className="animate-spin" /> : <ShieldCheck />} Aceitar e continuar
            </Button>
          </div>
          <p className="mt-4 text-xs text-texto-2">O aceite fica registrado com data, hora, IP e a versão aceita.</p>
        </section>
      </main>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Cadastro: caixa de aceite com o texto numa janela
// ---------------------------------------------------------------------------

export function AceiteNoCadastro({ versao, aceito, mudar }: { versao: VersaoTermos; aceito: boolean; mudar: (v: boolean) => void }) {
  const [aberto, setAberto] = useState(false);
  return (
    <>
      <label className="flex items-start gap-2.5 text-sm">
        <input type="checkbox" checked={aceito} onChange={(e) => mudar(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--destaque)]" required />
        <span>
          Li e aceito os{" "}
          <button type="button" onClick={() => setAberto(true)} className="text-destaque hover:underline">Termos de Uso e o Contrato</button>
          {" "}(versão {versao.numero}).
        </span>
      </label>
      <Dialog open={aberto} onOpenChange={setAberto}>
        <DialogContent titulo={versao.titulo} descricao={`Versão ${versao.numero}, de ${dataBr(versao.publicado_em)}`} largo>
          <TextoTermos versao={versao} altura="max-h-[60vh]" />
          <div className="mt-4 flex justify-end">
            <Button variante="primario" onClick={() => { mudar(true); setAberto(false); }}><ShieldCheck /> Li e aceito</Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

// ---------------------------------------------------------------------------
// Página pública /termos
// ---------------------------------------------------------------------------

export function PaginaTermos() {
  const v = useTermosVigentes();
  return (
    <div className="min-h-dvh bg-fundo">
      <div className="mx-auto flex max-w-3xl items-center justify-between p-4">
        <Link to="/entrar" className="text-lg font-semibold tracking-tight">Contask <span className="text-destaque">NF</span></Link>
        <MenuTema />
      </div>
      <main className="mx-auto max-w-3xl px-4 pb-12">
        <section className="rounded-2xl border border-borda bg-superficie p-5 shadow-1 sm:p-7">
          {v.isLoading && <Esqueleto className="h-96 w-full" />}
          {v.isError && <EstadoErro mensagem={(v.error as Error).message} tentarDeNovo={() => v.refetch()} />}
          {v.isSuccess && !v.data && (
            <>
              <h1 className="text-xl font-semibold">Termos de Uso</h1>
              <p className="mt-2 text-sm text-texto-2">Os Termos de Uso estão sendo atualizados. Fale com o suporte do Contask NF para recebê-los.</p>
            </>
          )}
          {v.data && (
            <>
              <h1 className="text-xl font-semibold tracking-[-0.015em]">{v.data.titulo}</h1>
              <p className="mt-1 text-sm text-texto-2">Versão {v.data.numero}, em vigor desde {dataBr(v.data.publicado_em)}.</p>
              <div className="mt-5"><TextoTermos versao={v.data} altura="max-h-none" /></div>
            </>
          )}
        </section>
      </main>
    </div>
  );
}
