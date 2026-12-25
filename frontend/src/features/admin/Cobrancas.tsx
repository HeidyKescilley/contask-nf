import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BadgePercent, Ban, CheckCircle2, Clock, History, Pencil, UsersRound, ExternalLink, FileText, Loader2, Mail, Plus, Receipt, RefreshCw, Search, ShieldCheck, TriangleAlert,
} from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { formatarData, formatarDataHora, formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";
import { HistoricoCobrancas } from "./HistoricoCobrancas";

type Filtro = "abertas" | "vencidas" | "pagas" | "todas";
interface Cobranca {
  id: string; escritorio_id: number; escritorio: string | null; tipo: "mensalidade" | "avulsa"; descricao: string | null;
  valor: number; vencimento: string; forma: string | null; forma_nome: string | null; situacao: string; situacao_nome: string;
  link: string | null; boleto: string | null; pago_em: string | null; email_enviado_em: string | null; vencida: boolean;
}
interface ResumoAssinatura {
  plano: string; plano_nome: string; valor: number; ciclo?: "mensal" | "anual"; forma: string; forma_nome: string; situacao: string; situacao_nome: string;
  cpf_cnpj: string; vencimento: string | null; nome_cobranca: string | null; email_cobranca: string | null;
  valor_proxima: number; valor_aberto: number | null;
}
interface DescontoConta {
  tipo: "percentual" | "valor"; valor: number; meses: number; motivo: string | null; descricao: string; encerrado: boolean;
  primeiro_vencimento: string | null; ultimo_vencimento: string | null; valor_com_desconto: number | null;
}
const comDesconto = (preco: number, tipo: "percentual" | "valor", v: number) =>
  Math.max(5, Math.round((tipo === "percentual" ? preco * (100 - v) / 100 : preco - v) * 100) / 100);
const periodo = (d: DescontoConta) => d.primeiro_vencimento && d.ultimo_vencimento
  ? d.meses === 1 ? `mensalidade de ${formatarData(d.primeiro_vencimento)}` : `de ${formatarData(d.primeiro_vencimento)} a ${formatarData(d.ultimo_vencimento)}`
  : "começa na primeira mensalidade";
interface Conta {
  id: number; nome: string; tipo: "contador" | "empresa"; produto: string; situacao: string; plano: string | null; cnpjs: number;
  cpf_cnpj: string; email: string | null; assinatura: ResumoAssinatura | null; desconto: DescontoConta | null;
}
interface Plano { codigo: string; nome: string; tipo: string; produto: string; max_cnpjs: number; cnds: number; preco: number }
/** Planos que a conta pode contratar: os do produto dela e, no sistema completo, os do tipo. */
const serve = (p: Plano, c?: Conta) => !!c && p.produto === c.produto && (c.produto === "reforma" || p.tipo === c.tipo);
const inclui = (p: Plano) => p.produto === "reforma" ? `${p.cnds} certidões por mês` : `até ${p.max_cnpjs} CNPJ${p.max_cnpjs === 1 ? "" : "s"}`;
interface Resposta {
  disponivel: boolean; ambiente_testes: boolean; email_configurado: boolean; dia_vencimento: number;
  resumo: { abertas: number; valor_aberto: number; vencidas: number; valor_vencido: number; pagas_mes: number; valor_pago_mes: number };
  cobrancas: Cobranca[]; contas: Conta[]; planos: Plano[];
}

const PAGAS = new Set(["RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH", "DUNNING_RECEIVED"]);
const ABERTAS = new Set(["PENDING", "OVERDUE"]);
const FORMAS = [{ valor: "BOLETO", rotulo: "Boleto" }, { valor: "PIX", rotulo: "Pix" }, { valor: "CREDIT_CARD", rotulo: "Cartão de crédito" }];
const hojeISO = () => new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });

function SeloSituacao({ c }: { c: Cobranca }) {
  if (PAGAS.has(c.situacao)) return <Selo tom="ok" icone={CheckCircle2}>Paga{c.pago_em && ` em ${formatarData(c.pago_em)}`}</Selo>;
  if (c.vencida) return <Selo tom="erro" icone={TriangleAlert}>Vencida</Selo>;
  if (c.situacao === "PENDING") return <Selo tom="destaque" icone={Clock}>Em aberto</Selo>;
  return <Selo tom="neutro" icone={Ban}>{c.situacao_nome}</Selo>;
}

export function Cobrancas() {
  const sessao = useSessaoAdmin();
  const admin = !!sessao.data?.usuario;
  const [filtro, setFiltro] = useState<Filtro>("abertas");
  const [busca, setBusca] = useState("");
  const [aba, setAba] = useState<"cobrancas" | "clientes" | "historico">("cobrancas");
  const [clienteHist, setClienteHist] = useState<number | null>(null);
  const [nova, setNova] = useState<{ conta?: number; tipo?: "mensalidade" | "avulsa" } | null>(null);
  const [alterar, setAlterar] = useState<Conta | null>(null);
  const [cancelarAss, setCancelarAss] = useState<Conta | null>(null);
  const [descontoDe, setDescontoDe] = useState<Conta | null>(null);
  const [cancelar, setCancelar] = useState<Cobranca | null>(null);
  const qc = useQueryClient();
  const lista = useQuery({
    queryKey: ["admin", "cobrancas", filtro],
    queryFn: () => api<Resposta>(`/api/admin/cobrancas?situacao=${filtro}`),
    enabled: admin,
  });
  const atualizar = useMutation({
    mutationFn: () => api<{ conferidas: number }>("/api/admin/cobrancas/atualizar", { method: "POST" }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] }); toast.success(`Conferido no Asaas (${r.conferidas}).`); },
    onError: (e) => toast.error((e as Error).message),
  });
  const reenviar = useMutation({
    mutationFn: (c: Cobranca) => api<{ para: string[] }>(`/api/admin/cobrancas/${c.id}/reenviar`, { method: "POST" }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] }); toast.success(`Boleto enviado para ${r.para.join(", ")}.`); },
    onError: (e) => toast.error((e as Error).message),
  });

  const d = lista.data;
  const cobrancas = useMemo(() => {
    const t = busca.trim().toLowerCase();
    return (d?.cobrancas ?? []).filter((c) => !t || (c.escritorio ?? "").toLowerCase().includes(t) || (c.descricao ?? "").toLowerCase().includes(t));
  }, [d, busca]);

  if (sessao.isLoading) return <Esqueleto className="h-64 w-full" />;
  if (!admin) return <EstadoVazio icone={ShieldCheck} titulo="Área restrita">Só o administrador do sistema acessa esta página.</EstadoVazio>;

  return (
    <>
      <Cabecalho titulo="Cobranças"
        descricao={`Mensalidades e cobranças avulsas pelo Asaas. A mensalidade vence todo dia ${d?.dia_vencimento ?? 15}; o boleto vai por e-mail ao gerar e de novo no dia do vencimento, se não estiver pago.`}
        acoes={d?.disponivel && (
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => atualizar.mutate()} disabled={atualizar.isPending}>
              {atualizar.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} Atualizar do Asaas
            </Button>
            <Button variante="primario" onClick={() => setNova({})}><Plus /> Nova cobrança</Button>
          </div>
        )} />
      {d && !d.disponivel && (
        <div className="mb-4"><Aviso tom="alerta">O Asaas não está configurado no servidor. Grave a chave em segredos/asaas.env para gerar cobranças.</Aviso></div>
      )}
      {d?.ambiente_testes && (
        <div className="mb-4"><Aviso tom="info">Ambiente de testes do Asaas (sandbox): as cobranças daqui não são reais e nenhum dinheiro entra.</Aviso></div>
      )}
      {d && !d.email_configurado && (
        <div className="mb-4"><Aviso tom="alerta">O e-mail do sistema não está configurado: os boletos não vão para os clientes.</Aviso></div>
      )}
      {lista.isLoading && <Esqueleto className="h-64 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {d && (
        <>
          <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Indicador rotulo="Em aberto" valor={moeda(d.resumo.valor_aberto)} detalhe={`${d.resumo.abertas} cobrança${d.resumo.abertas === 1 ? "" : "s"}`} />
            <Indicador rotulo="Vencidas" valor={moeda(d.resumo.valor_vencido)} detalhe={`${d.resumo.vencidas} cobrança${d.resumo.vencidas === 1 ? "" : "s"}`} alerta={d.resumo.vencidas > 0} />
            <Indicador rotulo="Recebido no mês" valor={moeda(d.resumo.valor_pago_mes)} detalhe={`${d.resumo.pagas_mes} pagamento${d.resumo.pagas_mes === 1 ? "" : "s"}`} />
          </div>
          <div className="mb-3 flex flex-wrap gap-2" role="tablist" aria-label="O que ver">
            <Button role="tab" aria-selected={aba === "cobrancas"} variante={aba === "cobrancas" ? "primario" : "secundario"} tamanho="pequeno" onClick={() => setAba("cobrancas")}>
              <Receipt /> Cobranças
            </Button>
            <Button role="tab" aria-selected={aba === "clientes"} variante={aba === "clientes" ? "primario" : "secundario"} tamanho="pequeno" onClick={() => setAba("clientes")}>
              <UsersRound /> Clientes e planos
            </Button>
            <Button role="tab" aria-selected={aba === "historico"} variante={aba === "historico" ? "primario" : "secundario"} tamanho="pequeno" onClick={() => setAba("historico")}>
              <History /> Histórico
            </Button>
          </div>
          {aba === "historico" ? (
            <HistoricoCobrancas contas={d.contas} cliente={clienteHist} aoTrocarCliente={setClienteHist} />
          ) : <>
          <div className="mb-3 flex flex-col gap-2 sm:flex-row">
            <div className="relative sm:w-80">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
              <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder={aba === "clientes" ? "Cliente" : "Cliente ou descrição"} className="pl-9" aria-label="Buscar" />
            </div>
            {aba === "cobrancas" && <Select value={filtro} onChange={(e) => setFiltro(e.target.value as Filtro)} aria-label="Situação" className="sm:w-48">
              <option value="abertas">Em aberto</option>
              <option value="vencidas">Vencidas</option>
              <option value="pagas">Pagas</option>
              <option value="todas">Todas</option>
            </Select>}
          </div>
          {aba === "clientes" ? (
            <ListaClientes contas={d.contas} busca={busca} disponivel={d.disponivel}
              aoAlterar={setAlterar} aoGerar={(c) => setNova({ conta: c.id, tipo: "avulsa" })} aoCancelar={setCancelarAss} aoDesconto={setDescontoDe}
              aoHistorico={(c) => { setClienteHist(c.id); setAba("historico"); }} />
          ) : cobrancas.length === 0 ? (
            <EstadoVazio icone={Receipt} titulo={busca ? "Nada encontrado" : "Nenhuma cobrança aqui"}
              acao={!busca && d.disponivel ? <Button variante="primario" onClick={() => setNova({})}><Plus /> Nova cobrança</Button> : undefined}>
              {busca ? "Nenhuma cobrança com essa busca." : "As cobranças geradas aqui ou pelos clientes em Plano e pagamento aparecem nesta lista."}
            </EstadoVazio>
          ) : (
            <ul className="space-y-3">
              {cobrancas.map((c) => (
                <li key={c.id} className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium">{c.escritorio ?? `Conta ${c.escritorio_id}`}</span>
                        <Selo tom="neutro" icone={c.tipo === "mensalidade" ? Clock : FileText}>{c.tipo === "mensalidade" ? "Mensalidade" : "Avulsa"}</Selo>
                        <SeloSituacao c={c} />
                      </div>
                      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-texto-2">
                        <span className="font-num font-semibold text-texto tabular-nums">{moeda(c.valor)}</span>
                        <span>Vence em {formatarData(c.vencimento)}</span>
                        {c.forma_nome && <span>{c.forma_nome}</span>}
                        {c.descricao && <span className="min-w-0 truncate">{c.descricao}</span>}
                      </div>
                      {c.email_enviado_em && <div className="text-xs text-texto-2">Boleto enviado por e-mail em {formatarDataHora(c.email_enviado_em)}</div>}
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      {c.boleto && <Button tamanho="pequeno" asChild><a href={c.boleto} target="_blank" rel="noreferrer"><FileText /> Boleto</a></Button>}
                      {c.link && <Button tamanho="pequeno" asChild><a href={c.link} target="_blank" rel="noreferrer"><ExternalLink /> Fatura</a></Button>}
                      {ABERTAS.has(c.situacao) && (
                        <>
                          <Button tamanho="pequeno" onClick={() => reenviar.mutate(c)} disabled={!d.email_configurado || reenviar.isPending}>
                            {reenviar.isPending && reenviar.variables?.id === c.id ? <Loader2 className="animate-spin" /> : <Mail />} Enviar por e-mail
                          </Button>
                          <Button tamanho="pequeno" variante="fantasma" onClick={() => setCancelar(c)}><Ban /> Cancelar</Button>
                        </>
                      )}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
          </>}
          <Dialog open={!!nova} onOpenChange={(a) => !a && setNova(null)}>
            {nova && <NovaCobranca d={d} inicial={nova} aoFechar={() => setNova(null)} />}
          </Dialog>
          <Dialog open={!!alterar} onOpenChange={(a) => !a && setAlterar(null)}>
            {alterar && <AlterarAssinatura d={d} conta={alterar} aoFechar={() => setAlterar(null)} />}
          </Dialog>
          <CancelarAssinatura conta={cancelarAss} aoFechar={() => setCancelarAss(null)} />
          <Dialog open={!!descontoDe} onOpenChange={(a) => !a && setDescontoDe(null)}>
            {descontoDe && <DarDesconto d={d} conta={descontoDe} aoFechar={() => setDescontoDe(null)} />}
          </Dialog>
          <CancelarDialog c={cancelar} aoFechar={() => setCancelar(null)} />
        </>
      )}
    </>
  );
}

function Indicador({ rotulo, valor, detalhe, alerta }: { rotulo: string; valor: string; detalhe: string; alerta?: boolean }) {
  return (
    <div className="rounded-2xl border border-borda bg-superficie px-4 py-3 shadow-1">
      <div className="text-xs text-texto-2">{rotulo}</div>
      <div className={`font-num text-xl font-bold tabular-nums ${alerta ? "text-cancelada" : ""}`}>{valor}</div>
      <div className="text-xs text-texto-2">{detalhe}</div>
    </div>
  );
}

function proximoDia15(dia: number) {
  const [a, m, x] = hojeISO().split("-").map(Number);
  const [ano, mes] = x <= dia ? [a, m] : m === 12 ? [a + 1, 1] : [a, m + 1];
  return `${ano}-${String(mes).padStart(2, "0")}-${String(dia).padStart(2, "0")}`;
}

function NovaCobranca({ d, inicial, aoFechar }: { d: Resposta; inicial: { conta?: number; tipo?: "mensalidade" | "avulsa" }; aoFechar: () => void }) {
  const qc = useQueryClient();
  const c0 = d.contas.find((c) => c.id === inicial.conta);
  const [tipo, setTipo] = useState<"mensalidade" | "avulsa">(inicial.tipo ?? "mensalidade");
  const [contaId, setContaId] = useState(c0 ? String(c0.id) : "");
  const conta = d.contas.find((c) => String(c.id) === contaId);
  const [doc, setDoc] = useState(c0?.cpf_cnpj ? formatarDoc(c0.cpf_cnpj) : "");
  const [plano, setPlano] = useState(c0?.assinatura?.plano ?? c0?.plano ?? "");
  const [forma, setForma] = useState(c0?.assinatura?.forma ?? "BOLETO");
  const [ciclo, setCiclo] = useState<"mensal" | "anual">(c0?.assinatura?.ciclo ?? "mensal");
  const [valor, setValor] = useState(c0?.assinatura ? c0.assinatura.valor.toFixed(2).replace(".", ",") : "");
  const [vencimento, setVencimento] = useState(c0 ? proximoDia15(d.dia_vencimento) : "");
  const [descricao, setDescricao] = useState(c0?.assinatura ? `Mensalidade Contask NF - plano ${c0.assinatura.plano_nome}` : "");
  const planos = d.planos.filter((p) => serve(p, conta));

  const escolherConta = (id: string) => {
    setContaId(id);
    const c = d.contas.find((x) => String(x.id) === id);
    setDoc(c?.cpf_cnpj ? formatarDoc(c.cpf_cnpj) : "");
    const atual = d.planos.find((p) => p.codigo === c?.plano && serve(p, c));
    setPlano(atual?.codigo ?? d.planos.find((p) => serve(p, c) && p.max_cnpjs >= (c?.cnpjs ?? 0))?.codigo ?? "");
  };
  const enviar = useMutation({
    mutationFn: () => tipo === "mensalidade"
      ? api<{ enviados: number }>("/api/admin/cobrancas/assinatura", { method: "POST", body: JSON.stringify({ escritorio_id: Number(contaId), plano, cpf_cnpj: doc, forma, ciclo }) })
      : api("/api/admin/cobrancas/avulsa", { method: "POST", body: JSON.stringify({ escritorio_id: Number(contaId), valor: valor.replace(/\./g, "").replace(",", "."), vencimento, descricao, cpf_cnpj: doc, forma }) }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] });
      toast.success(d.email_configurado ? `Cobrança gerada e boleto enviado para ${conta?.email ?? "o cliente"}.` : "Cobrança gerada.");
      aoFechar();
    },
  });
  const p = d.planos.find((x) => x.codigo === plano);
  const pronto = !!conta && doc.replace(/\W/g, "").length >= 11 && (tipo === "mensalidade" ? !!plano : !!valor && !!vencimento);

  return (
    <DialogContent titulo="Nova cobrança" descricao="O boleto sai pelo Asaas e vai para o e-mail do cliente." largo>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (pronto) enviar.mutate(); }}>
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Tipo de cobrança">
          {(["mensalidade", "avulsa"] as const).map((t) => (
            <Button key={t} type="button" role="radio" aria-checked={tipo === t} variante={tipo === t ? "primario" : "secundario"} onClick={() => setTipo(t)}>
              {t === "mensalidade" ? "Mensalidade (assinatura)" : "Cobrança avulsa"}
            </Button>
          ))}
        </div>
        <Campo rotulo="Cliente" obrigatorio>
          {(cp) => <Select {...cp} value={contaId} onChange={(e) => escolherConta(e.target.value)} >
            <option value="">Escolha a conta</option>
            {d.contas.map((c) => <option key={c.id} value={c.id}>{c.nome}{c.assinatura ? ` · ${c.assinatura.situacao_nome}` : ""}</option>)}
          </Select>}
        </Campo>
        {conta && (
          <div className="rounded-lg bg-superficie-2 px-3 py-2 text-sm text-texto-2">
            {conta.produto === "reforma" ? "Só Reforma tributária" : conta.tipo === "empresa" ? "Conta de empresa" : "Conta de contador"} · {conta.cnpjs} CNPJ{conta.cnpjs === 1 ? "" : "s"} ativo{conta.cnpjs === 1 ? "" : "s"}
            {" · "}{conta.email ? `boleto para ${conta.email}` : "sem usuário ativo para receber o e-mail"}
            {conta.assinatura && <> · assinatura atual: {conta.assinatura.plano_nome}, {moeda(conta.assinatura.valor)} ({conta.assinatura.situacao_nome.toLowerCase()})</>}
          </div>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Campo rotulo="CPF ou CNPJ do pagador" obrigatorio ajuda="Sai no boleto.">
            {(cp) => <Input {...cp} value={doc} onChange={(e) => setDoc(e.target.value)} inputMode="numeric" autoComplete="off" />}
          </Campo>
          <Campo rotulo="Forma de pagamento">
            {(cp) => <Select {...cp} value={forma} onChange={(e) => setForma(e.target.value)}>
              {FORMAS.map((f) => <option key={f.valor} value={f.valor}>{f.rotulo}</option>)}
            </Select>}
          </Campo>
        </div>
        {tipo === "mensalidade" ? (
          <Campo rotulo="Cobrança">
            {(cp) => <Select {...cp} value={ciclo} onChange={(e) => setCiclo(e.target.value as "mensal" | "anual")}>
              <option value="mensal">Mensal</option>
              <option value="anual">Anual (12 meses pelo preço de 10, sem desconto extra)</option>
            </Select>}
          </Campo>
        ) : null}
        {tipo === "mensalidade" ? (
          <Campo rotulo="Plano" obrigatorio ajuda={p ? (ciclo === "anual" ? `${moeda(p.preco * 10)} por ano, ${inclui(p)}, vencimento no dia ${d.dia_vencimento}.` : `${moeda(p.preco)} por mês, ${inclui(p)}, vencimento todo dia ${d.dia_vencimento}.`) : undefined}>
            {(cp) => <Select {...cp} value={plano} onChange={(e) => setPlano(e.target.value)} disabled={!conta}>
              <option value="">{conta ? "Escolha o plano" : "Escolha o cliente primeiro"}</option>
              {planos.map((x) => <option key={x.codigo} value={x.codigo}>{x.nome} · {moeda(x.preco)}</option>)}
            </Select>}
          </Campo>
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Campo rotulo="Valor (R$)" obrigatorio ajuda="Mínimo de R$ 5,00.">
                {(cp) => <Input {...cp} value={valor} onChange={(e) => setValor(e.target.value.replace(/[^\d,.]/g, ""))} inputMode="decimal" placeholder="0,00" />}
              </Campo>
              <Campo rotulo="Vencimento" obrigatorio>
                {(cp) => <Input {...cp} type="date" value={vencimento} min={hojeISO()} onChange={(e) => setVencimento(e.target.value)} />}
              </Campo>
            </div>
            <Campo rotulo="Descrição" ajuda="Aparece no boleto e no e-mail.">
              {(cp) => <Input {...cp} value={descricao} onChange={(e) => setDescricao(e.target.value)} maxLength={200} placeholder="Ex.: implantação, mensalidade de novembro" />}
            </Campo>
          </>
        )}
        {enviar.isError && <Aviso tom="erro">{(enviar.error as Error).message}</Aviso>}
        <div className="flex justify-end gap-2">
          <Button type="button" variante="fantasma" onClick={aoFechar}>Cancelar</Button>
          <Button type="submit" variante="primario" disabled={!pronto || enviar.isPending}>
            {enviar.isPending && <Loader2 className="animate-spin" />} Gerar e enviar boleto
          </Button>
        </div>
      </form>
    </DialogContent>
  );
}

function CancelarDialog({ c, aoFechar }: { c: Cobranca | null; aoFechar: () => void }) {
  const qc = useQueryClient();
  const ir = useMutation({
    mutationFn: () => api(`/api/admin/cobrancas/${c!.id}/cancelar`, { method: "POST" }),
    onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] }); toast.success("Cobrança cancelada no Asaas."); aoFechar(); },
  });
  return (
    <Dialog open={!!c} onOpenChange={(a) => { if (!a) { ir.reset(); aoFechar(); } }}>
      {c && (
        <DialogContent titulo="Cancelar cobrança" descricao={`${c.escritorio ?? ""} · ${moeda(c.valor)} · vence em ${formatarData(c.vencimento)}`}>
          <p className="text-sm text-texto-2">
            O boleto deixa de valer no Asaas e não dá para desfazer.
            {c.tipo === "mensalidade" && " A assinatura continua: as próximas mensalidades saem normalmente."}
          </p>
          {ir.isError && <div className="mt-3"><Aviso tom="erro">{(ir.error as Error).message}</Aviso></div>}
          <div className="mt-4 flex justify-end gap-2">
            <Button variante="fantasma" onClick={aoFechar}>Voltar</Button>
            <Button variante="perigo" onClick={() => ir.mutate()} disabled={ir.isPending}>{ir.isPending && <Loader2 className="animate-spin" />} Cancelar cobrança</Button>
          </div>
        </DialogContent>
      )}
    </Dialog>
  );
}


function ListaClientes({ contas, busca, disponivel, aoAlterar, aoGerar, aoCancelar, aoDesconto, aoHistorico }: {
  contas: Conta[]; busca: string; disponivel: boolean;
  aoAlterar: (c: Conta) => void; aoGerar: (c: Conta) => void; aoCancelar: (c: Conta) => void; aoDesconto: (c: Conta) => void;
  aoHistorico: (c: Conta) => void;
}) {
  const t = busca.trim().toLowerCase();
  const lista = contas.filter((c) => !t || c.nome.toLowerCase().includes(t) || (c.email ?? "").includes(t));
  if (lista.length === 0) return <EstadoVazio icone={Search} titulo="Nada encontrado">Nenhum cliente com essa busca.</EstadoVazio>;
  return (
    <ul className="space-y-3">
      {lista.map((c) => {
        const a = c.assinatura;
        const ativa = a && a.situacao !== "cancelada";
        return (
          <li key={c.id} className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
            <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{c.nome}</span>
                  {ativa
                    ? <Selo tom={a.situacao === "ativa" ? "ok" : a.situacao === "atrasada" ? "erro" : "destaque"} icone={a.situacao === "ativa" ? CheckCircle2 : Clock}>{a.situacao_nome}</Selo>
                    : <Selo tom="neutro" icone={Ban}>{a ? "Assinatura cancelada" : "Sem assinatura"}</Selo>}
                </div>
                <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-texto-2">
                  {ativa ? (
                    <>
                      <span className="text-texto">Plano {a.plano_nome}</span>
                      <span className="font-num tabular-nums">{moeda(a.valor)} por mês</span>
                      <span>{a.forma_nome}</span>
                      {a.vencimento && <span>Boleto em aberto{a.valor_aberto != null && a.valor_aberto !== a.valor ? ` de ${moeda(a.valor_aberto)}` : ""} vence em {formatarData(a.vencimento)}</span>}
                    </>
                  ) : <span>{c.tipo === "empresa" ? "Conta de empresa" : "Conta de contador"} · situação {c.situacao}</span>}
                  <span>{c.cnpjs} CNPJ{c.cnpjs === 1 ? "" : "s"} ativo{c.cnpjs === 1 ? "" : "s"}</span>
                </div>
                {c.desconto && (
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                    <Selo tom={c.desconto.encerrado ? "neutro" : "ok"} icone={BadgePercent}>{c.desconto.encerrado ? "Desconto encerrado" : "Desconto"}</Selo>
                    <span className="text-texto-2">
                      {c.desconto.descricao}
                      {c.desconto.valor_com_desconto != null && <> · <span className="font-num tabular-nums text-texto">{moeda(c.desconto.valor_com_desconto)}</span> por mês</>}
                      {" · "}{periodo(c.desconto)}
                      {c.desconto.motivo && <> · {c.desconto.motivo}</>}
                    </span>
                  </div>
                )}
                <div className="text-xs text-texto-2 [overflow-wrap:anywhere]">
                  Cobrança: {a?.nome_cobranca || c.nome}{(a?.cpf_cnpj || c.cpf_cnpj) && ` · ${formatarDoc(a?.cpf_cnpj || c.cpf_cnpj)}`} · {a?.email_cobranca || c.email || "sem e-mail"}
                </div>
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-2">
                <Button tamanho="pequeno" onClick={() => aoAlterar(c)} disabled={!disponivel}>
                  <Pencil /> {ativa ? "Alterar plano e dados" : "Criar assinatura"}
                </Button>
                <Button tamanho="pequeno" onClick={() => aoDesconto(c)} disabled={!disponivel}>
                  <BadgePercent /> {c.desconto ? "Desconto" : "Dar desconto"}
                </Button>
                <Button tamanho="pequeno" onClick={() => aoGerar(c)} disabled={!disponivel}><Plus /> Gerar boleto</Button>
                <Button tamanho="pequeno" variante="fantasma" onClick={() => aoHistorico(c)}><History /> Histórico</Button>
                {ativa && <Button tamanho="pequeno" variante="fantasma" onClick={() => aoCancelar(c)}><Ban /> Cancelar assinatura</Button>}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function AlterarAssinatura({ d, conta, aoFechar }: { d: Resposta; conta: Conta; aoFechar: () => void }) {
  const qc = useQueryClient();
  const a = conta.assinatura && conta.assinatura.situacao !== "cancelada" ? conta.assinatura : null;
  const planos = d.planos.filter((p) => serve(p, conta));
  const [plano, setPlano] = useState(a?.plano ?? planos.find((p) => p.codigo === conta.plano)?.codigo ?? planos.find((p) => p.max_cnpjs >= conta.cnpjs)?.codigo ?? "");
  const [forma, setForma] = useState(a?.forma ?? "BOLETO");
  const [ciclo, setCiclo] = useState<"mensal" | "anual">(a?.ciclo ?? "mensal");
  const [doc, setDoc] = useState(formatarDoc(a?.cpf_cnpj || conta.cpf_cnpj || ""));
  const [nome, setNome] = useState(conta.assinatura?.nome_cobranca ?? "");
  const [email, setEmail] = useState(conta.assinatura?.email_cobranca ?? "");
  const p = d.planos.find((x) => x.codigo === plano);
  const salvar = useMutation({
    mutationFn: () => api(`/api/admin/cobrancas/assinatura/${conta.id}`, {
      method: "PUT", body: JSON.stringify({ plano, forma, ciclo, cpf_cnpj: doc, nome_cobranca: nome, email_cobranca: email }),
    }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] });
      toast.success(a ? "Assinatura e dados de cobrança atualizados no Asaas." : "Assinatura criada e boleto gerado.");
      aoFechar();
    },
  });
  const excede = p && conta.cnpjs > p.max_cnpjs;
  return (
    <DialogContent titulo={a ? "Alterar plano e dados" : "Criar assinatura"} descricao={conta.nome} largo>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Campo rotulo="Cobrança">
            {(cp) => <Select {...cp} value={ciclo} onChange={(e) => setCiclo(e.target.value as "mensal" | "anual")}>
              <option value="mensal">Mensal</option>
              <option value="anual">Anual (12 meses pelo preço de 10, sem desconto extra)</option>
            </Select>}
          </Campo>
          <Campo rotulo="Plano" obrigatorio ajuda={p ? (ciclo === "anual" ? `${moeda(p.preco * 10)} por ano, ${inclui(p)}.` : `${moeda(p.preco)} por mês, ${inclui(p)}.`) : undefined}
            erro={excede ? `A conta tem ${conta.cnpjs} CNPJs ativos.` : undefined}>
            {(cp) => <Select {...cp} value={plano} onChange={(e) => setPlano(e.target.value)}>
              <option value="">Escolha o plano</option>
              {planos.map((x) => <option key={x.codigo} value={x.codigo}>{x.nome} · {moeda(x.preco)}</option>)}
            </Select>}
          </Campo>
          <Campo rotulo="Forma de pagamento">
            {(cp) => <Select {...cp} value={forma} onChange={(e) => setForma(e.target.value)}>
              {FORMAS.map((f) => <option key={f.valor} value={f.valor}>{f.rotulo}</option>)}
            </Select>}
          </Campo>
          <Campo rotulo="CPF ou CNPJ do pagador" obrigatorio>
            {(cp) => <Input {...cp} value={doc} onChange={(e) => setDoc(e.target.value)} inputMode="numeric" autoComplete="off" />}
          </Campo>
          <Campo rotulo="Nome no boleto" ajuda={`Vazio: ${conta.nome}.`}>
            {(cp) => <Input {...cp} value={nome} onChange={(e) => setNome(e.target.value)} maxLength={200} autoComplete="off" />}
          </Campo>
        </div>
        <Campo rotulo="E-mail de cobrança" ajuda={`Para onde vão boletos e avisos. Vazio: ${conta.email ?? "os usuários da conta"}.`}>
          {(cp) => <Input {...cp} type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={200} autoComplete="off" />}
        </Campo>
        {a && a.plano !== plano && (
          <Aviso tom="info">O valor novo vale a partir do boleto em aberto (o Asaas atualiza) e das próximas mensalidades. O vencimento continua no dia {d.dia_vencimento}.</Aviso>
        )}
        {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
        <div className="flex justify-end gap-2">
          <Button type="button" variante="fantasma" onClick={aoFechar}>Cancelar</Button>
          <Button type="submit" variante="primario" disabled={!plano || !!excede || doc.replace(/\W/g, "").length < 11 || salvar.isPending}>
            {salvar.isPending && <Loader2 className="animate-spin" />} {a ? "Salvar no Asaas" : "Criar e enviar boleto"}
          </Button>
        </div>
      </form>
    </DialogContent>
  );
}

function CancelarAssinatura({ conta, aoFechar }: { conta: Conta | null; aoFechar: () => void }) {
  const qc = useQueryClient();
  const ir = useMutation({
    mutationFn: () => api(`/api/admin/cobrancas/assinatura/${conta!.id}/cancelar`, { method: "POST" }),
    onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] }); toast.success("Assinatura cancelada no Asaas."); aoFechar(); },
  });
  return (
    <Dialog open={!!conta} onOpenChange={(a) => { if (!a) { ir.reset(); aoFechar(); } }}>
      {conta && (
        <DialogContent titulo="Cancelar assinatura" descricao={conta.nome}>
          <p className="text-sm text-texto-2">
            As mensalidades em aberto são canceladas no Asaas e não saem novos boletos. O acesso continua até o fim do período já pago.
          </p>
          {ir.isError && <div className="mt-3"><Aviso tom="erro">{(ir.error as Error).message}</Aviso></div>}
          <div className="mt-4 flex justify-end gap-2">
            <Button variante="fantasma" onClick={aoFechar}>Voltar</Button>
            <Button variante="perigo" onClick={() => ir.mutate()} disabled={ir.isPending}>{ir.isPending && <Loader2 className="animate-spin" />} Cancelar assinatura</Button>
          </div>
        </DialogContent>
      )}
    </Dialog>
  );
}


const MESES = [1, 3, 6, 12];

function DarDesconto({ d, conta, aoFechar }: { d: Resposta; conta: Conta; aoFechar: () => void }) {
  const qc = useQueryClient();
  const atual = conta.desconto;
  const ativa = conta.assinatura && conta.assinatura.situacao !== "cancelada" ? conta.assinatura : null;
  const preco = ativa?.valor ?? d.planos.find((p) => p.codigo === conta.plano)?.preco ?? null;
  const nomePlano = ativa?.plano_nome ?? d.planos.find((p) => p.codigo === conta.plano)?.nome;
  const [tipo, setTipo] = useState<"percentual" | "valor">(atual?.tipo ?? "percentual");
  const [valor, setValor] = useState(atual ? String(atual.valor).replace(".", ",") : "");
  const [meses, setMeses] = useState(String(atual?.meses ?? 3));
  const [motivo, setMotivo] = useState(atual?.motivo ?? "");
  const v = Number(valor.replace(/\./g, "").replace(",", "."));
  const m = Number(meses);
  const valido = v > 0 && (tipo === "valor" || v < 100) && Number.isInteger(m) && m >= 1 && m <= 36;
  const novo = preco != null && valido ? comDesconto(preco, tipo, v) : null;
  const abaixo = preco != null && valido && (tipo === "percentual" ? preco * (100 - v) / 100 : preco - v) < 5;
  const salvar = useMutation({
    mutationFn: () => api(`/api/admin/cobrancas/desconto/${conta.id}`, {
      method: "PUT", body: JSON.stringify({ tipo, valor: v.toFixed(2), meses: m, motivo }),
    }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] });
      toast.success(ativa ? "Desconto aplicado no Asaas." : "Desconto guardado: vale quando o cliente contratar.");
      aoFechar();
    },
  });
  const remover = useMutation({
    mutationFn: () => api(`/api/admin/cobrancas/desconto/${conta.id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["admin", "cobrancas"] });
      toast.success("Desconto removido. As mensalidades voltam ao preço do plano.");
      aoFechar();
    },
  });
  const erro = (salvar.error ?? remover.error) as Error | null;

  return (
    <DialogContent titulo={atual ? "Desconto do cliente" : "Dar desconto"} descricao={conta.nome} largo>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (valido && !abaixo) salvar.mutate(); }}>
        {atual && (
          <Aviso tom="info">
            Desconto atual: {atual.descricao}, {periodo(atual)}{atual.encerrado ? " (já terminou)" : ""}. Salvar troca pelo novo, que começa na próxima mensalidade em aberto ou a vencer.
          </Aviso>
        )}
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Tipo de desconto">
          <Button type="button" role="radio" aria-checked={tipo === "percentual"} variante={tipo === "percentual" ? "primario" : "secundario"} onClick={() => setTipo("percentual")}>Porcentagem (%)</Button>
          <Button type="button" role="radio" aria-checked={tipo === "valor"} variante={tipo === "valor" ? "primario" : "secundario"} onClick={() => setTipo("valor")}>Valor (R$)</Button>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Campo rotulo={tipo === "percentual" ? "Desconto (%)" : "Desconto por mês (R$)"} obrigatorio
            erro={abaixo ? "A mensalidade fica abaixo de R$ 5,00, o mínimo do Asaas." : undefined}>
            {(cp) => <Input {...cp} value={valor} onChange={(e) => setValor(e.target.value.replace(/[^\d,.]/g, ""))} inputMode="decimal"
              placeholder={tipo === "percentual" ? "Ex.: 20" : "Ex.: 10,00"} autoComplete="off" />}
          </Campo>
          <Campo rotulo="Por quantos meses" obrigatorio ajuda="De 1 a 36 mensalidades seguidas.">
            {(cp) => (
              <div className="flex flex-wrap items-center gap-2">
                {MESES.map((x) => (
                  <Button key={x} type="button" tamanho="pequeno" variante={meses === String(x) ? "primario" : "secundario"} aria-pressed={meses === String(x)} onClick={() => setMeses(String(x))}>
                    {x} {x === 1 ? "mês" : "meses"}
                  </Button>
                ))}
                <Input {...cp} value={meses} onChange={(e) => setMeses(e.target.value.replace(/\D/g, "").slice(0, 2))} inputMode="numeric" className="w-20" aria-label="Número de meses" />
              </div>
            )}
          </Campo>
        </div>
        <Campo rotulo="Motivo" ajuda="Só a administração vê. Ex.: indicação, contrato de 12 meses.">
          {(cp) => <Input {...cp} value={motivo} onChange={(e) => setMotivo(e.target.value)} maxLength={200} autoComplete="off" />}
        </Campo>
        <div className="rounded-xl bg-superficie-2 px-4 py-3 text-sm">
          {preco == null ? (
            <span className="text-texto-2">A conta ainda não tem plano. O desconto vale sobre o plano que o cliente contratar.</span>
          ) : novo == null ? (
            <span className="text-texto-2">Plano {nomePlano}: {moeda(preco)} por mês. Informe o desconto para ver o valor.</span>
          ) : (
            <>
              <div>
                Plano {nomePlano}: <span className="font-num font-bold tabular-nums">{moeda(novo)}</span> por mês
                {m === 1 ? " na próxima mensalidade" : ` nas próximas ${m} mensalidades`}, depois volta para <span className="font-num tabular-nums">{moeda(preco)}</span>.
              </div>
              <div className="text-texto-2">
                Economia de {moeda(Math.round((preco - novo) * m * 100) / 100)} no período.{" "}
                {ativa ? "Começa na mensalidade em aberto ou na próxima a vencer; mensalidade já paga não muda." : "Começa na primeira mensalidade, quando o cliente contratar."}
              </div>
            </>
          )}
        </div>
        {erro && <Aviso tom="erro">{erro.message}</Aviso>}
        <div className="flex flex-wrap justify-between gap-2">
          <div>
            {atual && (
              <Button type="button" variante="perigo" onClick={() => remover.mutate()} disabled={remover.isPending || salvar.isPending}>
                {remover.isPending && <Loader2 className="animate-spin" />} Remover desconto
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            <Button type="button" variante="fantasma" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={!valido || abaixo || salvar.isPending || remover.isPending}>
              {salvar.isPending && <Loader2 className="animate-spin" />} {ativa ? "Aplicar no Asaas" : "Guardar desconto"}
            </Button>
          </div>
        </div>
      </form>
    </DialogContent>
  );
}
