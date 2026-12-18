import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, BadgeCheck, Bell, BellOff, Download, FileCheck2, FileX2, Loader2, RefreshCw, Search, ShieldCheck, Trash2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Input } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { cnpjValido, formatarData, formatarDoc, limparCnpj, mascararCnpj } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { useSoReforma } from "@/lib/sessao";
import { cn } from "@/lib/utils";
import { NavReforma, SeloTeste, TOM_FAIXA } from "./comum";

interface Fator { chave: string; nome: string; peso: number; pontos: number | null; resultado: string; explicacao: string }
interface Checkup {
  id: number; cnpj: string; nome: string | null; nome_fantasia: string | null; nota: number | null; faixa: string | null;
  significado: string; parcial: boolean; eliminatorio: string | null; limite_nota: string | null; fatores: Fator[];
  credito: { nivel: "integral" | "parcial" | "baixo"; regime: string; texto: string };
  cnd: { resultado: string; nome: string; data: string; validade: string | null; protocolo: string | null; tem_pdf: boolean; vencida: boolean } | null;
  cnd_consultando: boolean; cnd_erro: string | null; aviso?: string | null;
  historico: { data: string; nota: number; faixa: string }[]; vigiar: boolean; consultado_em: string | null;
  situacao: string | null; abertura: string | null; atividade: string | null; cidade: string;
}
interface Certidoes { limite: number; usadas: number; restantes: number; teste: boolean; ativa: boolean }
interface Lista { checkups: Checkup[]; certidoes: Certidoes }
interface DasNotas { fornecedores: { cnpj: string; nome: string | null; notas: number; valor: number; checkup: { id: number; nota: number | null; faixa: string | null } | null }[] }

export function Fornecedores() {
  const qc = useQueryClient();
  const [aba, setAba] = useState<"checkups" | "notas">("checkups");
  const [cnpj, setCnpj] = useState("");
  const [aberto, setAberto] = useState<number | null>(null);
  const r = useQuery({
    queryKey: ["reforma", "fornecedores"], queryFn: () => api<Lista>("/api/reforma/fornecedores"),
    // A certidão sai em segundo plano: confere a cada 4 s enquanto houver alguma a caminho
    refetchInterval: (q) => q.state.data?.checkups.some((c) => c.cnd_consultando) ? 4000 : false,
  });
  const consultando = !!r.data?.checkups.some((c) => c.cnd_consultando);
  const antes = useRef(false);
  useEffect(() => {
    if (antes.current && !consultando) qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] });
    antes.current = consultando;
  }, [consultando, qc]);
  const checar = useMutation({
    mutationFn: (doc: string) => api<Checkup>("/api/reforma/fornecedores", { method: "POST", body: JSON.stringify({ cnpj: doc }) }),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["reforma", "fornecedores"] });
      qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] });
      setCnpj(""); setAba("checkups"); setAberto(c.id);
      if (c.aviso) toast.warning(c.aviso);
    },
  });
  const valido = cnpjValido(cnpj);
  return (
    <>
      <Cabecalho titulo="Check-up de fornecedor"
        descricao="Digite o CNPJ: a certidão de débitos federais (CND) é emitida na hora e vira uma nota de 0 a 100 para o risco de comprar e perder o crédito."
        acoes={<SeloTeste />} />
      <NavReforma />
      {r.data && <SaldoCertidoes c={r.data.certidoes} />}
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
            Digite o CNPJ de um fornecedor ou escolha um dos que aparecem nas notas de compra, na aba ao lado.
          </EstadoVazio>
        ) : (
          <div className="space-y-3">
            {r.data!.checkups.map((c) => (
              <CartaoCheckup key={c.id} c={c} certidoes={r.data!.certidoes} aberto={aberto === c.id} alternar={() => setAberto(aberto === c.id ? null : c.id)} />
            ))}
          </div>
        )}
    </>
  );
}

/** Certidões do mês (ou do teste): cada check-up novo usa uma. */
function SaldoCertidoes({ c }: { c: Certidoes }) {
  if (!c.ativa) return (
    <div className="mb-5"><Aviso tom="alerta">A emissão automática da certidão ainda não está ligada. O check-up mostra os dados públicos, mas fica sem nota.</Aviso></div>
  );
  const pct = c.limite ? Math.min(100, (c.usadas / c.limite) * 100) : 100;
  return (
    <div className="mb-5 flex flex-col gap-2 rounded-2xl border border-borda bg-superficie p-4 sm:flex-row sm:items-center sm:gap-5">
      <p className="text-sm"><strong className="font-num">{c.restantes}</strong> de <span className="font-num">{c.limite}</span> certidões {c.teste ? "do teste grátis" : "deste mês"} disponíveis</p>
      <div className="h-2 flex-1 overflow-hidden rounded-full bg-superficie-2" aria-hidden>
        <div className={cn("h-full rounded-full", c.restantes === 0 ? "bg-cancelada" : "bg-destaque")} style={{ width: `${pct}%` }} />
      </div>
      {c.restantes <= c.limite * 0.2
        ? <Link to="/assinatura" className="text-sm font-medium text-destaque hover:underline">{c.teste ? "Escolher plano" : "Ver planos com mais certidões"}</Link>
        : <span className="text-xs text-texto-2">{c.teste ? "Valem para o teste inteiro" : "Voltam ao total no dia 1º"}</span>}
    </div>
  );
}

function Nota({ c }: { c: Pick<Checkup, "nota" | "faixa"> & { cnd_consultando?: boolean } }) {
  if (c.cnd_consultando) return (
    <span className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-xl bg-destaque-suave px-3 py-2 text-xs font-bold text-destaque sm:self-center">
      <Loader2 className="size-3.5 animate-spin" aria-hidden /> emitindo
    </span>
  );
  if (c.nota === null || !c.faixa) return <span className="inline-flex shrink-0 self-start rounded-xl bg-superficie-2 px-3 py-2 text-xs font-bold text-texto-2 sm:self-center">sem nota</span>;
  const tom = TOM_FAIXA[c.faixa] ?? "neutro";
  return (
    <span className={cn("inline-flex shrink-0 items-baseline gap-1.5 self-start rounded-xl px-3 py-1.5 sm:self-center",
      tom === "ok" ? "bg-autorizada-suave text-autorizada" : tom === "alerta" ? "bg-rejeitada-suave text-rejeitada" : "bg-cancelada-suave text-cancelada")}>
      <span className="font-num text-xl font-bold leading-none">{c.nota}</span>
      <span className="text-xs font-bold">faixa {c.faixa}</span>
    </span>
  );
}

function CartaoCheckup({ c, certidoes, aberto, alternar }: { c: Checkup; certidoes: Certidoes; aberto: boolean; alternar: () => void }) {
  const qc = useQueryClient();
  const invalidar = () => { qc.invalidateQueries({ queryKey: ["reforma", "fornecedores"] }); qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] }); };
  const atualizar = useMutation({ mutationFn: () => api<Checkup>(`/api/reforma/fornecedores/${c.id}/atualizar`, { method: "POST" }),
    onSuccess: (r) => { invalidar(); if (r.aviso) toast.warning(r.aviso); } });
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
          <p className="text-sm text-texto-2">{formatarDoc(c.cnpj)}{c.cidade ? ` · ${c.cidade}` : ""} · {c.cnd_consultando ? "Emitindo a certidão na Receita" : c.significado}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {c.eliminatorio && <Selo tom="erro" icone={AlertTriangle}>Impeditivo</Selo>}
          {c.cnd && !c.cnd.vencida && c.cnd.resultado === "positiva" && <Selo tom="erro" icone={FileX2}>Com débitos</Selo>}
          {c.cnd && !c.cnd.vencida && c.cnd.resultado === "nao_liberada" && <Selo tom="erro" icone={FileX2}>Certidão não liberada</Selo>}
          {c.cnd && !c.cnd.vencida && c.cnd.resultado.endsWith("_nao_renovada") && <Selo tom="alerta" icone={FileX2}>Não renovada</Selo>}
          {c.cnd?.vencida && !c.cnd_consultando && <Selo tom="alerta" icone={FileX2}>Certidão vencida</Selo>}
          {c.vigiar && <Selo tom="destaque" icone={Bell}>Vigiando</Selo>}
        </div>
      </button>
      {aberto && (
        <div className="space-y-4 border-t border-borda p-4">
          {c.eliminatorio && <Aviso tom="erro">{c.eliminatorio}</Aviso>}
          <BlocoCertidao c={c} />
          {c.limite_nota && <Aviso tom="alerta">{c.limite_nota}</Aviso>}
          <ul className="grid gap-2 md:grid-cols-2">
            {c.fatores.filter((f) => f.chave !== "cnd" || f.pontos !== null).map((f) => (
              <li key={f.chave} className="rounded-xl bg-fundo p-3">
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-sm font-bold">{f.nome}</p>
                  <p className="shrink-0 font-num text-sm">{f.pontos === null ? <span className="text-texto-2">{f.peso ? `— de ${f.peso}` : "—"}</span> : <>{f.pontos} de {f.peso}</>}</p>
                </div>
                <p className="mt-0.5 text-sm">{f.resultado}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-texto-2">{f.explicacao}</p>
              </li>
            ))}
          </ul>
          <div className="rounded-xl border border-borda p-3">
            <p className="text-sm font-bold">Crédito que a compra gera: {c.credito.nivel} <span className="font-medium text-texto-2">({c.credito.regime})</span></p>
            <p className="mt-0.5 text-xs leading-relaxed text-texto-2">{c.credito.texto} Não entra na nota: regime não diz se o fornecedor é confiável.</p>
          </div>
          {c.historico.length > 1 && (
            <p className="text-sm text-texto-2">Histórico: {c.historico.slice(-6).map((h) => `${formatarData(h.data)} ${h.nota} (${h.faixa})`).join(" · ")}</p>
          )}
          {erro && <EstadoErro mensagem={(erro as Error).message} />}
          <div className="flex flex-wrap gap-2">
            <Button variante={c.nota === null && certidoes.ativa ? "primario" : "secundario"} onClick={() => atualizar.mutate()}
              disabled={atualizar.isPending || c.cnd_consultando}>
              {atualizar.isPending || c.cnd_consultando ? <Loader2 className="animate-spin" /> : <RefreshCw />}
              {c.eliminatorio || !certidoes.ativa ? "Atualizar dados" : c.cnd ? "Emitir nova certidão (usa 1)" : "Emitir certidão (usa 1)"}
            </Button>
            <Button onClick={() => vigiar.mutate()} disabled={vigiar.isPending}>
              {c.vigiar ? <><BellOff /> Parar de vigiar</> : <><Bell /> Vigiar todo mês</>}
            </Button>
            <Button variante="fantasma" onClick={apagar}><Trash2 /> Apagar</Button>
          </div>
          <p className="text-xs text-texto-2">
            Consultado em {formatarData(c.consultado_em)}. Fontes: certidão da Receita e da PGFN, cadastro público do CNPJ e Portal da Transparência.
            Vigiando, uma certidão nova é emitida a cada 30 dias (usa 1 do plano) e você recebe um e-mail se a nota cair. A nota é uma
            estimativa de risco e não garante o pagamento do imposto pelo fornecedor.
          </p>
        </div>
      )}
    </article>
  );
}

function BlocoCertidao({ c }: { c: Checkup }) {
  if (c.cnd_consultando) return (
    <div className="flex items-start gap-3 rounded-xl bg-destaque-suave p-3 text-sm" role="status">
      <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin text-destaque" aria-hidden />
      <p><strong>Emitindo a certidão na Receita.</strong> Leva até 1 minuto. Pode sair desta tela: a nota aparece sozinha.</p>
    </div>
  );
  return (
    <>
      {c.cnd_erro && <Aviso tom="alerta">{c.cnd_erro}</Aviso>}
      {c.cnd ? (
        <div className="flex flex-col gap-3 rounded-xl border border-borda p-3 sm:flex-row sm:items-center">
          <FileCheck2 className={cn("hidden size-5 shrink-0 sm:block", c.cnd.resultado === "negativa" && !c.cnd.vencida ? "text-autorizada" : "text-texto-2")} aria-hidden />
          <div className="min-w-0 flex-1 text-sm">
            <p className="font-bold">{c.cnd.nome}</p>
            <p className="text-texto-2">
              {c.cnd.resultado === "nao_liberada" ? "Consultada" : "Emitida"} em {formatarData(c.cnd.data)}{c.cnd.validade ? `, ${c.cnd.vencida ? "venceu em" : "válida até"} ${formatarData(c.cnd.validade)}` : ""}
              {c.cnd.protocolo ? ` · código ${c.cnd.protocolo}` : ""}
            </p>
          </div>
          {c.cnd.tem_pdf && <Button asChild tamanho="pequeno"><a href={`/api/reforma/fornecedores/${c.id}/cnd.pdf`} download><Download /> Baixar certidão</a></Button>}
        </div>
      ) : !c.eliminatorio && !c.cnd_erro && (
        <Aviso tom="info"><strong>Sem nota.</strong> Falta a certidão de débitos federais: sem ela não dá para saber se o fornecedor paga os impostos.</Aviso>
      )}
    </>
  );
}

function DasNotasLista({ checar, abrir, ocupado }: { checar: (cnpj: string) => void; abrir: (id: number) => void; ocupado: boolean }) {
  const soReforma = useSoReforma();
  const r = useQuery({ queryKey: ["reforma", "das-notas"], queryFn: () => api<DasNotas>("/api/reforma/fornecedores/das-notas") });
  if (r.isLoading) return <Esqueleto className="h-64" />;
  if (r.isError) return <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />;
  const lista = r.data!.fornecedores;
  if (!lista.length) return (
    <EstadoVazio icone={ShieldCheck} titulo="Nenhum fornecedor nas notas">
      {soReforma ? "Envie os XMLs de compra no Simulador 2027: os fornecedores dessas notas aparecem aqui, do maior valor para o menor."
        : "Os fornecedores aparecem aqui quando as empresas têm NF-e de entrada ou serviços tomados, ou quando você envia XMLs de compra no Simulador 2027."}
    </EstadoVazio>
  );
  const acao = (f: DasNotas["fornecedores"][number]) => f.checkup
    ? <button type="button" onClick={() => abrir(f.checkup!.id)} aria-label={`Abrir o check-up de ${f.nome ?? formatarDoc(f.cnpj)}`} className="inline-flex items-center gap-2 hover:underline"><Nota c={f.checkup} /></button>
    : <Button tamanho="pequeno" onClick={() => checar(f.cnpj)} disabled={ocupado}><BadgeCheck /> Fazer check-up</Button>;
  return (
    <>
    {/* No celular a tabela escondia o botão do check-up: vira lista */}
    <ul className="space-y-2 sm:hidden">
      {lista.map((f) => (
        <li key={f.cnpj} data-fornecedor className="rounded-2xl border border-borda bg-superficie p-4 text-sm">
          <p className="font-medium">{f.nome ?? "—"}</p>
          <p className="text-xs text-texto-2">{formatarDoc(f.cnpj)} · {f.notas.toLocaleString("pt-BR")} {f.notas === 1 ? "nota" : "notas"}</p>
          <div className="mt-3 flex items-center justify-between gap-3"><span className="font-num font-bold">{moeda(f.valor)}</span>{acao(f)}</div>
        </li>
      ))}
    </ul>
    <div className="hidden overflow-x-auto rounded-2xl border border-borda bg-superficie sm:block">
      <table className="w-full min-w-[640px] text-sm">
        <thead className="border-b border-borda text-left text-xs text-texto-2">
          <tr><th className="px-3 py-2.5 font-medium">Fornecedor</th><th className="px-3 py-2.5 text-right font-medium">Notas</th>
            <th className="px-3 py-2.5 text-right font-medium">Valor comprado</th><th className="px-3 py-2.5 font-medium">Check-up</th></tr>
        </thead>
        <tbody>
          {lista.map((f) => (
            <tr key={f.cnpj} data-fornecedor className="border-b border-borda last:border-0">
              <td className="px-3 py-2.5"><p className="font-medium">{f.nome ?? "—"}</p><p className="text-xs text-texto-2">{formatarDoc(f.cnpj)}</p></td>
              <td className="px-3 py-2.5 text-right font-num">{f.notas.toLocaleString("pt-BR")}</td>
              <td className="px-3 py-2.5 text-right font-num">{moeda(f.valor)}</td>
              <td className="px-3 py-2.5">{acao(f)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  );
}
