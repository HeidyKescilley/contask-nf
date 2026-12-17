import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, BadgeCheck, Bell, BellOff, ExternalLink, FileCheck2, Loader2, RefreshCw, Search, ShieldCheck, Trash2,
} from "lucide-react";
import { useState } from "react";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { cnpjValido, formatarData, formatarDoc, limparCnpj, mascararCnpj } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { NavReforma, SeloTeste, TOM_FAIXA } from "./comum";

interface Fator { chave: string; nome: string; peso: number; pontos: number | null; resultado: string; explicacao: string }
interface Checkup {
  id: number; cnpj: string; nome: string | null; nome_fantasia: string | null; nota: number | null; faixa: string | null;
  significado: string; parcial: boolean; eliminatorio: string | null; fatores: Fator[];
  cnd: { resultado: string; data: string; validade: string; origem: string } | null;
  historico: { data: string; nota: number; faixa: string }[]; vigiar: boolean; consultado_em: string | null;
  situacao: string | null; abertura: string | null; atividade: string | null; cidade: string; url_cnd: string;
}
interface Lista { checkups: Checkup[]; resultados_cnd: Record<string, string>; url_cnd: string; cnd_automatica: boolean }
interface DasNotas { fornecedores: { cnpj: string; nome: string | null; notas: number; valor: number; checkup: { id: number; nota: number | null; faixa: string | null } | null }[] }

export function Fornecedores() {
  const qc = useQueryClient();
  const [aba, setAba] = useState<"checkups" | "notas">("checkups");
  const [cnpj, setCnpj] = useState("");
  const [aberto, setAberto] = useState<number | null>(null);
  const r = useQuery({ queryKey: ["reforma", "fornecedores"], queryFn: () => api<Lista>("/api/reforma/fornecedores") });
  const checar = useMutation({
    mutationFn: (doc: string) => api<Checkup>("/api/reforma/fornecedores", { method: "POST", body: JSON.stringify({ cnpj: doc }) }),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["reforma", "fornecedores"] });
      qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] });
      setCnpj(""); setAba("checkups"); setAberto(c.id);
    },
  });
  const valido = cnpjValido(cnpj);
  return (
    <>
      <Cabecalho titulo="Check-up de fornecedor"
        descricao="Nota de 0 a 100 para o risco de comprar e não aproveitar o crédito: certidão, tempo de empresa, regime, sanções e capital."
        acoes={<SeloTeste />} />
      <NavReforma />
      <form className="mb-5 flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); if (valido) checar.mutate(limparCnpj(cnpj)); }}>
        <div className="relative flex-1 sm:max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
          <Input value={cnpj} onChange={(e) => setCnpj(mascararCnpj(e.target.value))} inputMode="numeric" className="pl-9"
            placeholder="CNPJ do fornecedor" aria-label="CNPJ do fornecedor" aria-invalid={cnpj.length >= 18 && !valido} />
        </div>
        <Button type="submit" variante="primario" className="h-10 px-5" disabled={!valido || checar.isPending}>
          {checar.isPending ? <Loader2 className="animate-spin" /> : <ShieldCheck />} Fazer check-up
        </Button>
      </form>
      {cnpj.length >= 18 && !valido && <p className="-mt-3 mb-4 text-sm text-cancelada">CNPJ inválido. Confira os números.</p>}
      {checar.isError && <div className="mb-4"><EstadoErro mensagem={(checar.error as Error).message} /></div>}
      <Segmentado rotulo="Lista" valor={aba} aoTrocar={setAba} className="mb-4"
        itens={[{ id: "checkups", rotulo: "Check-ups feitos", contagem: r.data?.checkups.length }, { id: "notas", rotulo: "Fornecedores das notas" }]} />
      {aba === "notas" ? <DasNotasLista checar={(d) => checar.mutate(d)} abrir={(id) => { setAba("checkups"); setAberto(id); }} ocupado={checar.isPending} />
        : r.isLoading ? <div className="space-y-3"><Esqueleto className="h-20" /><Esqueleto className="h-20" /></div>
        : r.isError ? <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />
        : r.data!.checkups.length === 0 ? (
          <EstadoVazio icone={ShieldCheck} titulo="Nenhum check-up ainda">
            Digite o CNPJ de um fornecedor ou veja os fornecedores que aparecem nas notas de entrada das suas empresas.
          </EstadoVazio>
        ) : (
          <div className="space-y-3">
            {!r.data!.cnd_automatica && (
              <Aviso tom="info">
                A certidão (CND) da Receita tem verificação contra robôs, então ela é informada por você: emita no site da Receita e
                registre o resultado no check-up. Sem a certidão a nota fica parcial.
              </Aviso>
            )}
            {r.data!.checkups.map((c) => (
              <CartaoCheckup key={c.id} c={c} lista={r.data!} aberto={aberto === c.id} alternar={() => setAberto(aberto === c.id ? null : c.id)} />
            ))}
          </div>
        )}
    </>
  );
}

function Nota({ c }: { c: Pick<Checkup, "nota" | "faixa"> }) {
  if (c.nota === null || !c.faixa) return <span className="text-sm text-texto-2">—</span>;
  const tom = TOM_FAIXA[c.faixa] ?? "neutro";
  return (
    <span className={cn("inline-flex shrink-0 items-baseline gap-1.5 self-start rounded-xl px-3 py-1.5 sm:self-center",
      tom === "ok" ? "bg-autorizada-suave text-autorizada" : tom === "alerta" ? "bg-rejeitada-suave text-rejeitada" : "bg-cancelada-suave text-cancelada")}>
      <span className="font-num text-xl font-bold leading-none">{c.nota}</span>
      <span className="text-xs font-bold">faixa {c.faixa}</span>
    </span>
  );
}

function CartaoCheckup({ c, lista, aberto, alternar }: { c: Checkup; lista: Lista; aberto: boolean; alternar: () => void }) {
  const qc = useQueryClient();
  const invalidar = () => { qc.invalidateQueries({ queryKey: ["reforma", "fornecedores"] }); qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] }); };
  const atualizar = useMutation({ mutationFn: () => api<Checkup>(`/api/reforma/fornecedores/${c.id}/atualizar`, { method: "POST" }), onSuccess: invalidar });
  const vigiar = useMutation({
    mutationFn: () => api<Checkup>(`/api/reforma/fornecedores/${c.id}/vigiar`, { method: "PUT", body: JSON.stringify({ vigiar: !c.vigiar }) }),
    onSuccess: invalidar,
  });
  const apagar = async () => {
    if (!(await confirmar({ titulo: "Apagar o check-up?", mensagem: `${c.nome ?? formatarDoc(c.cnpj)} sai da lista, com o histórico de notas.`, acao: "Apagar", perigo: true }))) return;
    await api(`/api/reforma/fornecedores/${c.id}`, { method: "DELETE" });
    invalidar();
  };
  const erro = atualizar.error || vigiar.error;
  return (
    <article className="rounded-2xl border border-borda bg-superficie">
      <button type="button" onClick={alternar} aria-expanded={aberto}
        className="flex w-full flex-col gap-3 p-4 text-left sm:flex-row sm:items-center">
        <Nota c={c} />
        <div className="min-w-0 flex-1">
          <p className="truncate font-bold">{c.nome ?? "Fornecedor"}</p>
          <p className="text-sm text-texto-2">{formatarDoc(c.cnpj)}{c.cidade ? ` · ${c.cidade}` : ""} · {c.significado}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {c.eliminatorio && <Selo tom="erro" icone={AlertTriangle}>Impeditivo</Selo>}
          {c.parcial && !c.eliminatorio && <Selo tom="neutro" icone={FileCheck2}>Sem certidão</Selo>}
          {c.vigiar && <Selo tom="destaque" icone={Bell}>Vigiando</Selo>}
        </div>
      </button>
      {aberto && (
        <div className="space-y-4 border-t border-borda p-4">
          {c.eliminatorio && <Aviso tom="erro">{c.eliminatorio}</Aviso>}
          <ul className="grid gap-2 md:grid-cols-2">
            {c.fatores.map((f) => (
              <li key={f.chave} className="rounded-xl bg-fundo p-3">
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-sm font-bold">{f.nome}</p>
                  <p className="font-num text-sm">{f.pontos === null ? <span className="text-texto-2">{f.peso ? `— de ${f.peso}` : "—"}</span> : <>{f.pontos} de {f.peso}</>}</p>
                </div>
                <p className="mt-0.5 text-sm">{f.resultado}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-texto-2">{f.explicacao}</p>
              </li>
            ))}
          </ul>
          {c.historico.length > 1 && (
            <p className="text-sm text-texto-2">Histórico: {c.historico.slice(-6).map((h) => `${formatarData(h.data)} ${h.nota} (${h.faixa})`).join(" · ")}</p>
          )}
          {erro && <EstadoErro mensagem={(erro as Error).message} />}
          <div className="flex flex-wrap gap-2">
            <InformarCnd c={c} lista={lista} />
            <Button onClick={() => atualizar.mutate()} disabled={atualizar.isPending}>
              {atualizar.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} Consultar de novo
            </Button>
            <Button onClick={() => vigiar.mutate()} disabled={vigiar.isPending}>
              {c.vigiar ? <><BellOff /> Parar de vigiar</> : <><Bell /> Vigiar todo mês</>}
            </Button>
            <Button variante="fantasma" onClick={apagar}><Trash2 /> Apagar</Button>
          </div>
          <p className="text-xs text-texto-2">
            Consultado em {formatarData(c.consultado_em)}. Dados públicos da Receita (cadastro do CNPJ) e do Portal da Transparência. Vigiando, o
            check-up é refeito a cada 30 dias e você recebe um e-mail se a nota cair.
          </p>
        </div>
      )}
    </article>
  );
}

function InformarCnd({ c, lista }: { c: Checkup; lista: Lista }) {
  const qc = useQueryClient();
  const [aberto, setAberto] = useState(false);
  const [resultado, setResultado] = useState(c.cnd?.resultado ?? "negativa");
  const [data, setData] = useState(c.cnd?.data ?? new Date().toISOString().slice(0, 10));
  const [validade, setValidade] = useState(c.cnd?.validade ?? "");
  const salvar = useMutation({
    mutationFn: () => api<Checkup>(`/api/reforma/fornecedores/${c.id}/cnd`, { method: "PUT", body: JSON.stringify({ resultado, data, validade: validade || null }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["reforma", "fornecedores"] }); setAberto(false); },
  });
  return (
    <Dialog open={aberto} onOpenChange={setAberto}>
      <Button variante="primario" onClick={() => setAberto(true)}><FileCheck2 /> {c.cnd ? "Atualizar certidão" : "Informar certidão (CND)"}</Button>
      <DialogContent titulo="Certidão de débitos federais"
        descricao={<>Emita a certidão do CNPJ {formatarDoc(c.cnpj)} no site da Receita e registre aqui o resultado. <a className="inline-flex items-center gap-1 font-medium text-destaque underline" href={lista.url_cnd} target="_blank" rel="noreferrer">Emitir no site da Receita <ExternalLink className="size-3.5" aria-hidden /></a></>}>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
          <Campo rotulo="Resultado">
            {(p) => <Select {...p} value={resultado} onChange={(e) => setResultado(e.target.value)}>
              {Object.entries(lista.resultados_cnd).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>}
          </Campo>
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo rotulo="Emitida em">{(p) => <Input {...p} type="date" value={data} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setData(e.target.value)} />}</Campo>
            <Campo rotulo="Válida até" ajuda="Se ficar vazio: 180 dias.">{(p) => <Input {...p} type="date" value={validade} onChange={(e) => setValidade(e.target.value)} />}</Campo>
          </div>
          {salvar.isError && <EstadoErro mensagem={(salvar.error as Error).message} />}
          <div className="flex justify-end gap-2">
            <Button type="button" variante="fantasma" onClick={() => setAberto(false)}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={!data || salvar.isPending}>{salvar.isPending && <Loader2 className="animate-spin" />} Salvar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function DasNotasLista({ checar, abrir, ocupado }: { checar: (cnpj: string) => void; abrir: (id: number) => void; ocupado: boolean }) {
  const r = useQuery({ queryKey: ["reforma", "das-notas"], queryFn: () => api<DasNotas>("/api/reforma/fornecedores/das-notas") });
  if (r.isLoading) return <Esqueleto className="h-64" />;
  if (r.isError) return <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />;
  const lista = r.data!.fornecedores;
  if (!lista.length) return (
    <EstadoVazio icone={ShieldCheck} titulo="Nenhum fornecedor nas notas">
      Os fornecedores aparecem aqui quando as empresas têm NF-e de entrada ou serviços tomados no Contask.
    </EstadoVazio>
  );
  return (
    <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie">
      <table className="w-full min-w-[640px] text-sm">
        <thead className="border-b border-borda text-left text-xs text-texto-2">
          <tr><th className="px-3 py-2.5 font-medium">Fornecedor</th><th className="px-3 py-2.5 text-right font-medium">Notas</th>
            <th className="px-3 py-2.5 text-right font-medium">Valor comprado</th><th className="px-3 py-2.5 font-medium">Check-up</th></tr>
        </thead>
        <tbody>
          {lista.map((f) => (
            <tr key={f.cnpj} className="border-b border-borda last:border-0">
              <td className="px-3 py-2.5"><p className="font-medium">{f.nome ?? "—"}</p><p className="text-xs text-texto-2">{formatarDoc(f.cnpj)}</p></td>
              <td className="px-3 py-2.5 text-right font-num">{f.notas.toLocaleString("pt-BR")}</td>
              <td className="px-3 py-2.5 text-right font-num">{moeda(f.valor)}</td>
              <td className="px-3 py-2.5">
                {f.checkup
                  ? <button type="button" onClick={() => abrir(f.checkup!.id)} className="inline-flex items-center gap-2 hover:underline"><Nota c={f.checkup} /></button>
                  : <Button tamanho="pequeno" onClick={() => checar(f.cnpj)} disabled={ocupado}><BadgeCheck /> Fazer check-up</Button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
