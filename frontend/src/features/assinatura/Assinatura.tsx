import { VoltarConfiguracoes } from "@/features/configuracoes/Configuracoes";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, BadgePercent, Ban, CreditCard, ExternalLink, FlaskConical, Loader2, LogOut, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input } from "@/components/ui/campos";
import { Marca } from "@/layout/BarraLateral";
import { MenuTema } from "@/layout/MenuTema";
import { api } from "@/lib/api";
import { formatarData, formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";

interface PlanoVenda { codigo: string; nome: string; tipo: string; max_cnpjs: number; ia: boolean; preco: number; cnds: number; produto: string }
interface AssinaturaAtual {
  plano: string; plano_nome: string; valor: number; ciclo: Ciclo; forma: string; forma_nome: string;
  situacao: "aguardando" | "ativa" | "atrasada" | "cancelada"; situacao_nome: string; cpf_cnpj: string;
  link_pagamento: string | null; vencimento: string | null; ultimo_pagamento_em: string | null;
  /** valor da mensalidade em aberto (com desconto, quando houver) */
  valor_aberto: number | null;
}
type Ciclo = "mensal" | "anual";
interface Oferta { percentual: number; ate: string }
interface Desconto {
  tipo: "percentual" | "valor"; valor: number; meses: number; descricao: string;
  primeiro_vencimento: string | null; ultimo_vencimento: string | null;
}
/** Preço com o desconto dado pela administração (nunca abaixo de R$ 5,00, o mínimo do Asaas). */
const comDesconto = (preco: number, d: Desconto) =>
  Math.max(5, Math.round((d.tipo === "percentual" ? preco * (100 - d.valor) / 100 : preco - d.valor) * 100) / 100);
interface Estado {
  disponivel: boolean;
  ambiente_testes: boolean;
  /** a emissão automática de certidão (CND) está ligada */
  certidoes_ativas: boolean;
  conta: { tipo: "contador" | "empresa"; produto?: "completo" | "reforma"; situacao: "teste" | "ativo" | "suspenso"; teste_ate: string | null; plano: string | null; uso_livre?: boolean; pago_ate: string | null; cnpjs: number };
  bloqueio: string | null;
  assinatura: AssinaturaAtual | null;
  planos: PlanoVenda[];
  formas: { codigo: string; nome: string }[];
  cpf_cnpj_sugerido: string;
  desconto: Desconto | null;
  /** oferta do fim do teste: 30% na primeira mensalidade do plano mensal */
  oferta: Oferta | null;
  meses_cobrados_no_anual: number;
}

const WHATSAPP = "https://wa.me/5561996543664?text=" + encodeURIComponent("Olá! Quero assinar o Contask NF.");
const AJUDA_FORMA: Record<string, string> = {
  PIX: "Paga pelo QR Code ou copia e cola. A confirmação chega em minutos.",
  BOLETO: "A confirmação leva até 3 dias úteis depois do pagamento.",
  CREDIT_CARD: "Você informa o cartão na página do Asaas e as próximas mensalidades são cobradas nele.",
};
/** "Pix" é nome próprio; boleto e cartão vão em minúscula no meio da frase. */
const formaNaFrase = (f: string, nome: string) => (f === "PIX" ? nome : nome.toLowerCase());
const dataIso = (iso: string | null) => (iso ? formatarData(iso + "T12:00:00") : "—");

function useAssinatura(aguardando: boolean) {
  return useQuery({
    queryKey: ["assinatura"],
    queryFn: () => api<Estado>("/api/assinatura"),
    refetchInterval: aguardando ? 20_000 : false,
  });
}

function SituacaoConta({ e }: { e: Estado }) {
  const c = e.conta;
  if (c.situacao === "suspenso") return <Selo tom="erro" icone={Ban}>Suspensa</Selo>;
  if (c.uso_livre) return <Selo tom="ok" icone={BadgeCheck}>Uso livre</Selo>;
  if (c.situacao === "teste")
    return e.bloqueio ? <Selo tom="erro" icone={FlaskConical}>Teste encerrado</Selo>
      : <Selo tom="destaque" icone={FlaskConical}>Teste grátis até {dataIso(c.teste_ate)}</Selo>;
  if (e.bloqueio) return <Selo tom="erro" icone={Ban}>Mensalidade em aberto</Selo>;
  return <Selo tom="ok" icone={BadgeCheck}>Ativa{c.pago_ate ? `, paga até ${dataIso(c.pago_ate)}` : ""}</Selo>;
}

/** Plano, forma de pagamento e cobrança em aberto. Usado na tela /assinatura e quando o acesso está travado. */
export function PainelAssinatura() {
  const qc = useQueryClient();
  const [aguardando, setAguardando] = useState(false);
  const q = useAssinatura(aguardando);
  const e = q.data;
  const a = e?.assinatura ?? null;
  const [plano, setPlano] = useState("");
  const [forma, setForma] = useState("PIX");
  const [ciclo, setCiclo] = useState<Ciclo>("mensal");
  const [doc, setDoc] = useState("");
  const [erroDoc, setErroDoc] = useState("");

  useEffect(() => {
    if (!e) return;
    setPlano((p) => p || a?.plano || e.conta.plano || sugerirPlano(e));
    setForma((f) => (a?.forma && a.situacao !== "cancelada" ? a.forma : f));
    if (a?.ciclo && a.situacao !== "cancelada") setCiclo(a.ciclo);
    setDoc((d) => d || (e.cpf_cnpj_sugerido ? formatarDoc(e.cpf_cnpj_sugerido) : ""));
  }, [e, a]);

  const temCobranca = !!a?.link_pagamento && a.situacao !== "cancelada";
  useEffect(() => setAguardando(temCobranca), [temCobranca]);

  const depois = async (novo: Estado) => {
    qc.setQueryData(["assinatura"], novo);
    // Pagou: o resto do sistema volta (sessão, uso e o aviso do teste)
    if (!novo.bloqueio) await qc.invalidateQueries({ predicate: (x) => x.queryKey[0] !== "assinatura" });
  };
  const contratar = useMutation({
    mutationFn: () => api<Estado>("/api/assinatura", { method: "POST", body: JSON.stringify({ plano, forma, cpf_cnpj: doc, ciclo }) }),
    onSuccess: async (novo) => {
      await depois(novo);
      toast.success(novo.assinatura?.link_pagamento ? "Pronto. Agora é só pagar no Asaas." : "Assinatura atualizada.");
    },
    onError: (x) => toast.error((x as Error).message),
  });
  const atualizar = useMutation({
    mutationFn: () => api<Estado>("/api/assinatura/atualizar", { method: "POST" }),
    onSuccess: async (novo) => {
      await depois(novo);
      if (novo.assinatura?.link_pagamento && novo.bloqueio) toast.info("Ainda não recebemos a confirmação. O Pix leva alguns minutos; o boleto, até 3 dias úteis.");
      else if (!novo.bloqueio) toast.success("Pagamento confirmado. Obrigado!");
    },
    onError: (x) => toast.error((x as Error).message),
  });
  const cancelar = useMutation({
    mutationFn: () => api<Estado>("/api/assinatura/cancelar", { method: "POST" }),
    onSuccess: async (novo) => { await depois(novo); toast.success("Assinatura cancelada."); },
    onError: (x) => toast.error((x as Error).message),
  });

  if (q.isLoading) return <Esqueleto className="h-96 w-full" />;
  if (q.isError || !e) return <EstadoErro mensagem={(q.error as Error)?.message ?? "Não foi possível carregar."} tentarDeNovo={() => q.refetch()} />;

  const soReforma = e.conta.produto === "reforma";
  const ativa = !!a && a.situacao !== "cancelada";
  const escolhido = e.planos.find((p) => p.codigo === plano);
  const mudou = !ativa || a.plano !== plano || a.forma !== forma || a.ciclo !== ciclo;
  const anual = ciclo === "anual";
  const nAnual = e.meses_cobrados_no_anual;
  // desconto que vale para esta escolha: o da administração ou a oferta do fim do teste; o anual não soma nenhum
  const desc: Desconto | null = anual ? null : e.desconto ?? (e.oferta ? { tipo: "percentual", valor: e.oferta.percentual, meses: 1,
    descricao: `${e.oferta.percentual}% de desconto`, primeiro_vencimento: null, ultimo_vencimento: null } : null);
  const enviar = () => {
    const d = doc.replace(/\W/g, "");
    if (d.length !== 11 && d.length !== 14) return setErroDoc("Informe o CPF ou o CNPJ de quem paga.");
    setErroDoc("");
    contratar.mutate();
  };

  return (
    <div className="space-y-5">
      {e.bloqueio && <Aviso tom="erro"><strong>{e.bloqueio}</strong> Escolha o plano abaixo e pague: o acesso volta assim que o pagamento for confirmado.</Aviso>}
      {e.ambiente_testes && <Aviso tom="alerta"><strong>Ambiente de testes do Asaas:</strong> nenhuma cobrança aqui é real.</Aviso>}

      <section className="rounded-2xl border border-borda bg-superficie p-5 shadow-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-base font-bold">Sua conta</h2>
          <SituacaoConta e={e} />
        </div>
        <p className="mt-2 text-sm text-texto-2">
          {soReforma ? "Ferramentas da Reforma tributária" : `${e.conta.cnpjs} CNPJ${e.conta.cnpjs === 1 ? "" : "s"} ativo${e.conta.cnpjs === 1 ? "" : "s"}`}
          {a && <> · Assinatura: plano {a.plano_nome}, {formaNaFrase(a.forma, a.forma_nome)}, {moeda(a.valor)} {a.ciclo === "anual" ? "por ano" : "por mês"} ({a.situacao_nome.toLowerCase()})</>}
        </p>
        {e.desconto && (
          <div className="mt-4 flex items-start gap-3 rounded-xl border border-autorizada/30 bg-autorizada-suave p-4 text-sm">
            <BadgePercent className="mt-0.5 size-5 shrink-0 text-autorizada" aria-hidden />
            <div>
              <div className="font-bold">Você tem {e.desconto.descricao}</div>
              <div className="text-texto-2">
                {e.desconto.primeiro_vencimento && e.desconto.ultimo_vencimento
                  ? e.desconto.meses === 1 ? `Vale na mensalidade de ${dataIso(e.desconto.primeiro_vencimento)}.`
                    : `Vale nas mensalidades de ${dataIso(e.desconto.primeiro_vencimento)} a ${dataIso(e.desconto.ultimo_vencimento)}.`
                  : `Vale a partir da primeira mensalidade.`}{" "}Depois volta o preço normal do plano.
              </div>
            </div>
          </div>
        )}
        {e.oferta && !ativa && (
          <div className="mt-4 flex items-start gap-3 rounded-xl border border-autorizada/30 bg-autorizada-suave p-4 text-sm">
            <BadgePercent className="mt-0.5 size-5 shrink-0 text-autorizada" aria-hidden />
            <div>
              <div className="font-bold">Oferta do fim do teste: {e.oferta.percentual}% de desconto na primeira mensalidade</div>
              <div className="text-texto-2">Vale para quem assinar o plano mensal até {dataIso(e.oferta.ate)}. Depois volta o preço normal do plano.</div>
            </div>
          </div>
        )}
        {temCobranca && a && (
          <div className="mt-4 flex flex-col gap-3 rounded-xl border border-destaque/25 bg-destaque-suave p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="text-sm">
              <div className="font-bold">Cobrança de {moeda(a.valor_aberto ?? a.valor)} {a.situacao === "atrasada" ? "vencida em" : "com vencimento em"} {dataIso(a.vencimento)}</div>
              <div className="text-texto-2">O pagamento é feito na página segura do Asaas. A confirmação aparece aqui sozinha.</div>
            </div>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button variante="secundario" onClick={() => atualizar.mutate()} disabled={atualizar.isPending}>
                {atualizar.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} Já paguei
              </Button>
              <Button asChild variante="primario">
                <a href={a.link_pagamento!} target="_blank" rel="noopener noreferrer"><ExternalLink /> Pagar agora</a>
              </Button>
            </div>
          </div>
        )}
      </section>

      {e.conta.uso_livre && e.conta.situacao !== "suspenso" ? (
        <Aviso tom="info">Sua conta é de uso livre: o Contask NF é gratuito e sem limites para ela, sem mensalidade e sem cobrança.</Aviso>
      ) : !e.disponivel ? (
        <Aviso tom="info">
          O pagamento pelo sistema ainda não está disponível. Para assinar, <a href={WHATSAPP} target="_blank" rel="noopener noreferrer">fale com a gente pelo WhatsApp</a>.
        </Aviso>
      ) : e.conta.situacao === "suspenso" ? (
        <Aviso tom="info">A conta está suspensa. Fale com o suporte do Contask NF.</Aviso>
      ) : (
        <section className="rounded-2xl border border-borda bg-superficie p-5 shadow-1">
          <h2 className="text-base font-bold">{ativa ? "Mudar plano ou forma de pagamento" : "Escolha o plano"}</h2>
          <fieldset className="mt-4">
            <legend className="text-sm font-medium">Cobrança</legend>
            <div className="mt-2 grid max-w-md grid-cols-2 gap-2">
              {(["mensal", "anual"] as const).map((c) => (
                <label key={c} className={cn(
                  "flex min-h-11 cursor-pointer flex-col justify-center rounded-xl border-[1.5px] px-3.5 py-2 text-sm",
                  ciclo === c ? "border-destaque bg-destaque-suave font-medium" : "border-borda hover:border-borda-forte",
                )}>
                  <input type="radio" name="ciclo" value={c} checked={ciclo === c} onChange={() => setCiclo(c)} className="sr-only" />
                  {c === "mensal" ? "Mensal" : "Anual"}
                  <span className="text-xs font-normal text-texto-2">{c === "mensal" ? "Sem fidelidade" : `12 meses pelo preço de ${nAnual} (2 meses grátis)`}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="mt-4">
            <legend className="sr-only">Plano</legend>
            <div className="grid gap-3 sm:grid-cols-3">
              {e.planos.map((p) => {
                const cabe = e.conta.cnpjs <= p.max_cnpjs;
                return (
                  <label key={p.codigo} className={cn(
                    "relative flex cursor-pointer flex-col rounded-xl border-[1.5px] p-4 transition-colors",
                    plano === p.codigo ? "border-destaque bg-destaque-suave" : "border-borda hover:border-borda-forte",
                    !cabe && "cursor-not-allowed opacity-60",
                  )}>
                    <input type="radio" name="plano" value={p.codigo} checked={plano === p.codigo} disabled={!cabe}
                      onChange={() => setPlano(p.codigo)} className="sr-only" />
                    <span className="text-sm font-bold">{p.nome}</span>
                    {anual ? (
                      <>
                        <span className="mt-1 font-num text-xl font-bold">{moeda(p.preco * nAnual)}<span className="text-xs font-medium text-texto-2"> /ano</span></span>
                        <span className="text-xs text-texto-2">equivale a {moeda(Math.round((p.preco * nAnual / 12) * 100) / 100)} por mês</span>
                      </>
                    ) : desc ? (
                      <>
                        <span className="mt-1 font-num text-xl font-bold">{moeda(comDesconto(p.preco, desc))}<span className="text-xs font-medium text-texto-2"> /mês</span></span>
                        <span className="text-xs text-texto-2">
                          {desc.meses === 1 ? "na 1ª mensalidade" : `por ${desc.meses} meses`}, depois {moeda(p.preco)}
                        </span>
                      </>
                    ) : <span className="mt-1 font-num text-xl font-bold">{moeda(p.preco)}<span className="text-xs font-medium text-texto-2"> /mês</span></span>}
                    {soReforma ? (
                      <>
                        <span className="mt-2 text-sm font-medium">{p.cnds} certidões por mês</span>
                        <span className="text-xs text-texto-2">{moeda(p.preco / p.cnds)} por fornecedor conferido</span>
                        <span className="text-xs text-texto-2">Simulador 2027 e consulta de produtos à vontade</span>
                      </>
                    ) : <>
                    <span className="mt-2 text-xs text-texto-2">Até {p.max_cnpjs} CNPJ{p.max_cnpjs === 1 ? "" : "s"}</span>
                    {e.certidoes_ativas && <span className="text-xs text-texto-2">{p.cnds} certidões de fornecedor por mês</span>}
                    <span className="text-xs text-texto-2">{p.ia ? <><Sparkles className="inline size-3" aria-hidden /> Com IA e MCP</> : "Sem IA e MCP"}</span>
                    </>}
                    {!cabe && <span className="mt-1 text-xs text-cancelada">A conta tem {e.conta.cnpjs} CNPJs</span>}
                  </label>
                );
              })}
            </div>
          </fieldset>

          <fieldset className="mt-5">
            <legend className="text-sm font-medium">Forma de pagamento</legend>
            <div className="mt-2 grid gap-2 sm:grid-cols-3">
              {e.formas.map((f) => (
                <label key={f.codigo} className={cn(
                  "flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border-[1.5px] px-3.5 text-sm",
                  forma === f.codigo ? "border-destaque bg-destaque-suave font-medium" : "border-borda hover:border-borda-forte",
                )}>
                  <input type="radio" name="forma" value={f.codigo} checked={forma === f.codigo} onChange={() => setForma(f.codigo)} className="size-4 accent-[var(--destaque)]" />
                  {f.nome}
                </label>
              ))}
            </div>
            <p className="mt-2 text-xs text-texto-2">{AJUDA_FORMA[forma]}</p>
          </fieldset>

          <Campo rotulo="CPF ou CNPJ de quem paga" erro={erroDoc} ajuda="Vai na cobrança do Asaas." className="mt-5 max-w-xs" obrigatorio>
            {(p) => <Input {...p} value={doc} inputMode="numeric" autoComplete="off" onChange={(x) => setDoc(x.target.value)} />}
          </Campo>

          <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-texto-2">
              {escolhido && (anual
                ? <>Anual, {moeda(escolhido.preco * nAnual)} por 12 meses, cobrado uma vez por ano{e.desconto || e.oferta ? " (o anual não soma desconto)" : ""}. </>
                : desc
                  ? <>Mensal, {moeda(comDesconto(escolhido.preco, desc))} com desconto ({desc.meses === 1 ? "1 mensalidade" : `${desc.meses} mensalidades`}), depois {moeda(escolhido.preco)}. </>
                  : <>Mensal, {moeda(escolhido.preco)}. </>)}
              {e.conta.situacao === "teste" && !e.bloqueio ? `A primeira cobrança vence no dia seguinte ao fim do teste (${dataIso(e.conta.teste_ate)}); dá para pagar antes.` : anual ? "Renova uma vez por ano; cancelando, não renova e o acesso vai até o fim do período pago." : "Sem fidelidade: cancele quando quiser."}
            </p>
            <Button variante="primario" onClick={enviar} disabled={!plano || !mudou || contratar.isPending}>
              {contratar.isPending ? <Loader2 className="animate-spin" /> : <CreditCard />} {ativa ? "Salvar mudança" : "Assinar"}
            </Button>
          </div>
        </section>
      )}

      {ativa && e.disponivel && (
        <p className="text-xs text-texto-2">
          Quer parar?{" "}
          <button type="button" className="text-destaque underline underline-offset-2" disabled={cancelar.isPending}
            onClick={() => { void confirmar({
              titulo: "Cancelar a assinatura?",
              mensagem: e.conta.pago_ate ? `As próximas cobranças param. O acesso continua até ${dataIso(e.conta.pago_ate)} e os dados ficam guardados.` : "As próximas cobranças param e os dados ficam guardados.",
              acao: "Cancelar assinatura", perigo: true,
            }).then((sim) => sim && cancelar.mutate()); }}>
            Cancelar a assinatura
          </button>
        </p>
      )}
    </div>
  );
}

function sugerirPlano(e: Estado) {
  if (e.conta.produto === "reforma") return e.planos[0]?.codigo ?? "";
  return e.planos.find((p) => p.max_cnpjs >= Math.max(e.conta.cnpjs, 1))?.codigo ?? e.planos[e.planos.length - 1]?.codigo ?? "";
}

export function Assinatura() {
  return (
    <div className="mx-auto max-w-4xl">
      <VoltarConfiguracoes />
      <Cabecalho titulo="Plano e pagamento" descricao="Assine, mude de plano e pague a mensalidade pelo Asaas, com Pix, boleto ou cartão." />
      <PainelAssinatura />
    </div>
  );
}

/** Teste vencido ou mensalidade em aberto: só esta tela, até o pagamento ser confirmado. */
export function TelaPagamentoPendente() {
  const qc = useQueryClient();
  const sair = useMutation({
    mutationFn: () => api("/api/auth/sair", { method: "POST" }),
    onSettled: () => { qc.clear(); window.location.assign("/entrar"); },
  });
  return (
    <div className="flex min-h-dvh flex-col bg-fundo">
      <div className="flex items-center justify-between gap-2 p-4">
        <Marca sobre="pagina" />
        <div className="flex items-center gap-1">
          <MenuTema />
          <Button variante="fantasma" onClick={() => sair.mutate()} disabled={sair.isPending}><LogOut /> Sair</Button>
        </div>
      </div>
      <main className="mx-auto w-full max-w-4xl flex-1 px-4 pb-10">
        <h1 className="mb-4 text-xl font-bold tracking-[-0.015em]">Plano e pagamento</h1>
        <PainelAssinatura />
      </main>
    </div>
  );
}
