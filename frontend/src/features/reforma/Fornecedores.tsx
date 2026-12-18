import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, Bell, BellOff, Download, FileUp, Loader2, RefreshCw, Search, ShieldCheck, Trash2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Input, Select } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { useSoReforma } from "@/lib/sessao";
import { cnpjValido, formatarData, formatarDoc, limparCnpj, mascararCnpj } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { DasNotasLista, PainelLote, useDasNotas, type Certidoes, type ResumoLote } from "./Lote";
import { EscalaFaixas, Medidor } from "./Medidor";
import { Nota, ORDEM_CERTIDAO, SeloCertidao, resultadoCertidao, rotuloCertidao, type ComCertidao } from "./certidao";
import { BarraEscopo, NavReforma, SeloTeste, TOM_FAIXA, useEscopo } from "./comum";

interface Fator { chave: string; nome: string; peso: number; pontos: number | null; resultado: string; explicacao: string }
interface Checkup extends ComCertidao {
  id: number; cnpj: string; nome: string | null; nome_fantasia: string | null; nota: number | null; faixa: string | null;
  significado: string; parcial: boolean; limite_nota: string | null; fatores: Fator[];
  credito: { nivel: "integral" | "parcial" | "baixo"; regime: string; texto: string };
  aviso?: string | null;
  historico: { data: string; nota: number; faixa: string }[]; vigiar: boolean; consultado_em: string | null;
  situacao: string | null; abertura: string | null; atividade: string | null; cidade: string;
}
interface Lista { checkups: Checkup[]; outros: number; certidoes: Certidoes; lote: ResumoLote | null }

export function Fornecedores() {
  const qc = useQueryClient();
  const [aba, setAba] = useState<"checkups" | "notas">("checkups");
  const [cnpj, setCnpj] = useState("");
  const [aberto, setAberto] = useState<number | null>(null);
  const escopo = useEscopo();
  // Conta só da reforma: não tem empresas cadastradas, escolhe entre as que compram nos XMLs enviados
  const soReforma = useSoReforma();
  const [comprador, setComprador] = useState("");
  const compradores = useDasNotas(null, soReforma).data?.compradores ?? [];
  const empresa = soReforma ? (compradores.some((c) => c.cnpj === comprador) ? comprador : null) : escopo.cnpj;
  const nomeEmpresa = soReforma ? compradores.find((c) => c.cnpj === empresa)?.nome ?? (empresa && formatarDoc(empresa)) : escopo.nome;
  const r = useQuery({
    queryKey: ["reforma", "fornecedores", empresa], queryFn: () => api<Lista>(`/api/reforma/fornecedores${empresa ? `?empresa=${empresa}` : ""}`),
    enabled: escopo.pronto,
    // A certidão sai em segundo plano: confere a cada 4 s enquanto houver alguma a caminho
    refetchInterval: (q) => q.state.data?.checkups.some((c) => c.cnd_consultando) || q.state.data?.lote?.andamento ? 4000 : false,
  });
  // A tabela das notas acompanha: muda quando uma certidão ou um fornecedor do lote anda
  const lote = r.data?.lote ?? null;
  const passo = `${r.data?.checkups.filter((c) => c.cnd_consultando).map((c) => c.id).join()}|${lote?.andamento ?? 0}|${lote?.na_fila ?? 0}`;
  const antes = useRef(passo);
  useEffect(() => {
    if (antes.current !== passo) qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] });
    antes.current = passo;
  }, [passo, qc]);
  const [filtro, setFiltro] = useState("");
  const porResultado = new Map<string, number>();
  r.data?.checkups.forEach((c) => { const id = resultadoCertidao(c).id; porResultado.set(id, (porResultado.get(id) ?? 0) + 1); });
  const ativo = porResultado.has(filtro) ? filtro : "";
  const checar = useMutation({
    mutationFn: (doc: string) => api<Checkup>("/api/reforma/fornecedores", { method: "POST", body: JSON.stringify({ cnpj: doc, empresa }) }),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["reforma", "fornecedores"] });
      qc.invalidateQueries({ queryKey: ["reforma", "das-notas"] });
      setCnpj(""); setFiltro(""); setAba("checkups"); setAberto(c.id);
      if (c.aviso) toast.warning(c.aviso);
    },
  });
  const valido = cnpjValido(cnpj);
  return (
    <>
      <Cabecalho titulo="Check-up de fornecedor"
        descricao="Digite um CNPJ ou importe os XMLs de compra e confira vários de uma vez. A certidão de débitos federais (CND) vira uma nota de 0 a 100 para o risco de perder o crédito."
        acoes={<SeloTeste />} />
      <NavReforma />
      <BarraEscopo e={escopo} rotulo="Fornecedores de" />
      {soReforma && compradores.length > 1 && (
        <Select value={empresa ?? ""} onChange={(e) => setComprador(e.target.value)} aria-label="Empresa que comprou" className="mb-5 sm:w-auto sm:min-w-72">
          <option value="">Fornecedores de todas as empresas</option>
          {compradores.map((c) => <option key={c.cnpj} value={c.cnpj}>{c.nome ? `${c.nome} · ` : ""}{formatarDoc(c.cnpj)}</option>)}
        </Select>
      )}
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
        {aba !== "notas" && <Button className="h-10 px-5" onClick={() => setAba("notas")}><FileUp /> Importar XMLs e fazer em lote</Button>}
      </form>
      {cnpj.length >= 18 && !valido && <p className="-mt-3 mb-4 text-sm text-cancelada">CNPJ inválido. Confira os números.</p>}
      {checar.isError && <div className="mb-4"><EstadoErro mensagem={(checar.error as Error).message} /></div>}
      {lote && <PainelLote lote={lote} />}
      <Segmentado rotulo="Lista" valor={aba} aoTrocar={setAba} className="mb-4"
        itens={[{ id: "checkups", rotulo: "Check-ups feitos", contagem: r.data?.checkups.length }, { id: "notas", rotulo: "Fornecedores das notas" }]} />
      {aba === "notas" ? <DasNotasLista key={empresa ?? "todas"} empresa={empresa} nomeEmpresa={nomeEmpresa ?? null} checar={(d) => checar.mutate(d)} ocupado={checar.isPending} certidoes={r.data?.certidoes} loteRodando={!!lote?.andamento}
          abrir={(id) => { setFiltro(""); setAba("checkups"); setAberto(id); }} />
        : r.isPending ? <div className="space-y-3"><Esqueleto className="h-20" /><Esqueleto className="h-20" /></div>
        : r.isError ? <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />
        : r.data!.checkups.length === 0 ? (
          <EstadoVazio icone={ShieldCheck} titulo={empresa ? `Nenhum check-up de ${nomeEmpresa}` : "Nenhum check-up ainda"}>
            Digite o CNPJ de um fornecedor ou importe os XMLs de compra na aba Fornecedores das notas.{r.data!.outros > 0 && ` Há ${r.data!.outros} de outras empresas.`}
          </EstadoVazio>
        ) : (
          <div className="space-y-3">
            {porResultado.size > 1 && (
              <Select value={ativo} onChange={(e) => setFiltro(e.target.value)} aria-label="Filtrar pelo resultado da certidão" className="sm:w-auto sm:min-w-72">
                <option value="">Todas as certidões ({r.data!.checkups.length})</option>
                {ORDEM_CERTIDAO.filter((id) => porResultado.has(id)).map((id) => <option key={id} value={id}>{rotuloCertidao(id)} ({porResultado.get(id)})</option>)}
              </Select>
            )}
            {r.data!.checkups.filter((c) => !ativo || resultadoCertidao(c).id === ativo).map((c) => (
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

/** Abertura do check-up: o medidor grande, o que ele quer dizer e onde a nota cai. */
function PainelNota({ c }: { c: Checkup }) {
  const tom = c.faixa && !c.cnd_consultando ? TOM_FAIXA[c.faixa] : null;
  return (
    <div className="flex flex-col items-center gap-4 rounded-2xl bg-fundo p-5 sm:flex-row sm:gap-8">
      <Medidor grande nota={c.nota} faixa={c.faixa} consultando={c.cnd_consultando} />
      <div className="flex w-full min-w-0 flex-1 flex-col items-center gap-3 text-center sm:items-start sm:text-left">
        <div>
          <p className={cn("text-xl font-bold", tom === "ok" ? "text-autorizada" : tom === "alerta" ? "text-rejeitada" : tom === "erro" ? "text-cancelada" : "")}>
            {c.cnd_consultando ? "Calculando a nota" : c.faixa ? `${c.significado} (faixa ${c.faixa})` : c.significado}
          </p>
          <p className="mt-0.5 text-sm text-texto-2">Risco de comprar deste fornecedor e perder o crédito. Quanto maior a nota, menor o risco.</p>
        </div>
        <EscalaFaixas faixa={c.cnd_consultando ? null : c.faixa} />
      </div>
    </div>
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
        className="flex w-full flex-wrap items-center gap-x-4 gap-y-3 p-4 text-left sm:flex-nowrap">
        <Nota nota={c.nota} faixa={c.faixa} consultando={c.cnd_consultando} />
        <div className="min-w-0 flex-1">
          <p className="line-clamp-2 font-bold sm:line-clamp-1">{c.nome ?? "Fornecedor"}</p>
          <p className="text-sm text-texto-2"><span className="whitespace-nowrap">{formatarDoc(c.cnpj)}</span>{c.cidade ? ` · ${c.cidade}` : ""} · {c.cnd_consultando ? "Emitindo a certidão na Receita" : c.significado}</p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-1.5 sm:w-auto sm:max-w-[45%] sm:justify-end">
          <span className="text-xs text-texto-2" aria-hidden>Certidão</span><SeloCertidao c={c} />
          {c.eliminatorio && <Selo tom="erro" icone={AlertTriangle}>Impeditivo</Selo>}
          {c.vigiar && <Selo tom="destaque" icone={Bell}>Vigiando</Selo>}
        </div>
      </button>
      {aberto && (
        <div className="space-y-4 border-t border-borda p-4">
          <PainelNota c={c} />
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
                {f.peso > 0 && (
                  <div className="my-2 h-1.5 overflow-hidden rounded-full bg-borda" aria-hidden>
                    <div className={cn("h-full rounded-full", (f.pontos ?? 0) >= f.peso * 0.7 ? "bg-autorizada" : (f.pontos ?? 0) >= f.peso * 0.4 ? "bg-[var(--accent-500)]" : "bg-cancelada")}
                      style={{ width: `${((f.pontos ?? 0) / f.peso) * 100}%` }} />
                  </div>
                )}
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
          <SeloCertidao c={c} className="shrink-0 sm:max-w-52" />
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
