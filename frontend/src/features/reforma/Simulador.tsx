import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Calculator, CheckCircle2, Download, FileArchive, Loader2, Plus, RefreshCw, Settings2, Sparkles, Trash2, Upload,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { AbasBotoes, Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { formatarData, formatarDoc, mascararCnpj, limparCnpj } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { useEmpresaSelecionada } from "@/lib/empresas";
import { useSoReforma } from "@/lib/sessao";
import { cn } from "@/lib/utils";
import { AVISO_SIMULACAO, BarraEscopo, MESES, NavReforma, SeloTeste, pct, useEscopo } from "./comum";

type Regime = "simples" | "presumido" | "real";
interface Premissas { crescimento_2027: number; credito_simples: number; das_aliquota: number; das_anexo: string | null }
interface Ponto { tipo: string; titulo: string; texto: string }
interface Mes { mes: number; receita: number; atual: number; reforma_debito: number; reforma_credito: number; reforma: number; saldo_credor: number }
interface ResultadoSim {
  regime_nome: string; aliquotas: { cbs: number; ibs: number; total: number; fonte: string }; aviso: string;
  notas: number; itens: number; das: { anexo: string; aliquota_efetiva: number; parte_pis_cofins: number } | null;
  totais: {
    receita: number; atual: number; reforma: number; reforma_debito: number; reforma_credito: number; diferenca: number;
    carga_atual_pct: number; carga_reforma_pct: number; saldo_credor_final: number; compras_total: number;
    compras: Record<string, number>; compras_de_simples: number; vendas_para_empresas_pct: number; exportacao: number;
  };
  meses: Mes[]; projecao_2027: { crescimento: number; receita: number; reforma: number; atual_equivalente: number };
  simples?: { no_das: number; por_fora: number; credito_para_clientes_no_das: number; credito_para_clientes_por_fora: number };
  pontos: Ponto[]; comentario_ia?: string;
}
interface Sim {
  id: number; nome: string; cnpj: string; empresa_id: number | null; ano: number; regime: Regime; regime_nome: string;
  atividade: string | null; situacao: string; premissas: Premissas; itens: number; itens_sistema: number; itens_arquivo: number;
  criado_em: string; atualizado_em: string;
  resumo: { receita: number; atual: number; reforma: number; diferenca: number } | null; resultado?: ResultadoSim | null;
}
interface Lista {
  simulacoes: Sim[]; empresas: { id: number; cnpj: string; nome: string; atividade: string | null; regime: Regime | null }[];
  regimes: Record<Regime, string>; ia: boolean; aliquotas: { total: number };
}
interface Grupo {
  grupo: string; papel: "venda" | "compra"; classe: string; classe_origem: string | null; documento: string; descricao: string;
  codigo: string | null; codigo_formatado: string | null; cfop: string | null; itens: number; valor: number;
  reducao: number | null; reducao_origem: string | null; fornecedores_simples: number; contrapartes: number;
  sugestao: { reducao: number; cclasstrib: string; anexo: string | null; condicao: string } | null;
}
interface Grupos { grupos: Grupo[]; classes: Record<string, string>; classes_venda: string[]; classes_compra: string[] }

const ORIGEM: Record<string, string> = { cfop: "CFOP", regra: "Regra do setor", ia: "IA", pessoa: "Revisado" };
const TOM_PONTO: Record<string, "ok" | "alerta" | "destaque" | "neutro"> = {
  economia: "ok", oportunidade: "destaque", atencao: "alerta", decisao: "destaque", dados: "alerta",
};
const ROTULO_PONTO: Record<string, string> = { economia: "Economia", oportunidade: "Oportunidade", atencao: "Atenção", decisao: "Decisão", dados: "Dados" };

// ---------------------------------------------------------------------------------------------------------------
// Lista de simulações
// ---------------------------------------------------------------------------------------------------------------

export function Simulador() {
  const r = useQuery({ queryKey: ["reforma", "simulacoes"], queryFn: () => api<Lista>("/api/reforma/simulacoes") });
  const escopo = useEscopo();
  const sims = (r.data?.simulacoes ?? []).filter((s) => !escopo.cnpj || s.empresa_id === escopo.id || s.cnpj === escopo.cnpj);
  const outras = (r.data?.simulacoes.length ?? 0) - sims.length;
  return (
    <>
      <Cabecalho titulo="Simulador 2027"
        descricao="Quanto a empresa pagaria de CBS e IBS com os créditos, comparado ao PIS e à COFINS de hoje, a partir das notas de um ano."
        acoes={<>{r.data && <NovaSimulacao lista={r.data} sugerida={escopo.id} />}<SeloTeste /></>} />
      <NavReforma />
      <BarraEscopo e={escopo} rotulo="Simulações de" />
      {r.isLoading || !escopo.pronto ? <div className="space-y-3"><Esqueleto className="h-20" /><Esqueleto className="h-20" /></div>
        : r.isError ? <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />
        : sims.length === 0 ? (
          <EstadoVazio icone={Calculator} titulo={escopo.cnpj ? `Nenhuma simulação de ${escopo.nome}` : "Nenhuma simulação ainda"} acao={<NovaSimulacao lista={r.data!} sugerida={escopo.id} />}>
            Escolha uma empresa (ou informe um CNPJ), envie os XMLs do ano (vendas, compras, NFC-e e NFS-e) e revise a
            classificação. O resultado compara o imposto de hoje com a CBS e o IBS de 2027 e sai em PDF.{outras > 0 && ` Há ${outras} de outras empresas.`}
          </EstadoVazio>
        ) : (
          <ul className="space-y-3">
            {sims.map((s) => (
              <li key={s.id}>
                <Link to={`/reforma/simulador/${s.id}`}
                  className="flex flex-col gap-3 rounded-2xl border border-borda bg-superficie p-4 transition-colors hover:border-destaque/40 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-bold">{s.nome}</p>
                    <p className="text-sm text-texto-2">{formatarDoc(s.cnpj)} · {s.regime_nome} · ano {s.ano} · {s.itens.toLocaleString("pt-BR")} itens</p>
                  </div>
                  {s.resumo ? (
                    <div className="flex gap-5 text-sm">
                      <div><p className="text-xs text-texto-2">Hoje</p><p className="font-num font-bold">{moeda(s.resumo.atual)}</p></div>
                      <div><p className="text-xs text-texto-2">Com a reforma</p><p className="font-num font-bold">{moeda(s.resumo.reforma)}</p></div>
                      <div><p className="text-xs text-texto-2">Diferença</p>
                        <p className={cn("font-num font-bold", s.resumo.diferenca > 0 ? "text-cancelada" : "text-autorizada")}>
                          {s.resumo.diferenca > 0 ? "+" : ""}{moeda(s.resumo.diferenca)}</p></div>
                    </div>
                  ) : <Selo tom="neutro" icone={Settings2}>{s.itens ? "Em revisão" : "Sem notas"}</Selo>}
                  <span className="text-xs text-texto-2">Atualizada em {formatarData(s.atualizado_em)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
    </>
  );
}

function NovaSimulacao({ lista, sugerida }: { lista: Lista; sugerida: number | null }) {
  const soReforma = useSoReforma();
  const [aberto, setAberto] = useState(false);
  const [empresa, setEmpresa] = useState<string>("");
  const [cnpj, setCnpj] = useState("");
  const [nome, setNome] = useState("");
  const [regime, setRegime] = useState<Regime | "">("");
  const [atividade, setAtividade] = useState("");
  const navegar = useNavigate();
  const qc = useQueryClient();
  const escolhida = lista.empresas.find((e) => String(e.id) === empresa);
  // Começa na empresa selecionada no topo; dá para trocar aqui
  const abrir = () => { setEmpresa(lista.empresas.some((e) => e.id === sugerida) ? String(sugerida) : ""); setAberto(true); };
  useEffect(() => {
    if (escolhida) { setAtividade(escolhida.atividade ?? ""); if (escolhida.regime) setRegime(escolhida.regime); }
  }, [escolhida]);
  const criar = useMutation({
    mutationFn: () => api<Sim>("/api/reforma/simulacoes", { method: "POST", body: JSON.stringify({
      empresa_id: escolhida?.id ?? null, cnpj: limparCnpj(cnpj), nome, regime, atividade, ano: 2026 }) }),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ["reforma", "simulacoes"] }); navegar(`/reforma/simulador/${s.id}`); },
  });
  const pronto = !!regime && (escolhida || limparCnpj(cnpj).length === 14);
  return (
    <Dialog open={aberto} onOpenChange={setAberto}>
      <Button variante="primario" onClick={abrir}><Plus /> Nova simulação</Button>
      <DialogContent titulo="Nova simulação"
        descricao={soReforma ? "Depois você envia os XMLs de 2026 (vendas, compras e serviços), em ZIP ou RAR." : "Usamos as notas de 2026. Se a empresa está no Contask, as notas que já temos entram sozinhas; depois você pode enviar mais XMLs."}>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (pronto) criar.mutate(); }}>
          <Campo rotulo="Empresa">
            {(p) => (
              <Select {...p} value={empresa} onChange={(e) => setEmpresa(e.target.value)}>
                <option value="">Outra empresa (informar o CNPJ)</option>
                {lista.empresas.map((e) => <option key={e.id} value={e.id}>{e.nome} · {formatarDoc(e.cnpj)}</option>)}
              </Select>
            )}
          </Campo>
          {!escolhida && (
            <div className="grid gap-4 sm:grid-cols-2">
              <Campo rotulo="CNPJ" obrigatorio>
                {(p) => <Input {...p} value={cnpj} inputMode="numeric" onChange={(e) => setCnpj(mascararCnpj(e.target.value))} placeholder="00.000.000/0000-00" />}
              </Campo>
              <Campo rotulo="Nome" ajuda="Se ficar vazio, buscamos nos dados públicos.">
                {(p) => <Input {...p} value={nome} onChange={(e) => setNome(e.target.value)} />}
              </Campo>
            </div>
          )}
          <Campo rotulo="Regime de hoje" obrigatorio ajuda="O imposto de hoje (PIS e COFINS) é calculado por ele.">
            {(p) => (
              <Select {...p} value={regime} onChange={(e) => setRegime(e.target.value as Regime)}>
                <option value="">Escolha</option>
                {Object.entries(lista.regimes).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </Select>
            )}
          </Campo>
          <Campo rotulo="Atividade (CNAE)" ajuda="Usada para separar insumo e revenda e achar reduções do setor (ex.: 1091102 Padaria).">
            {(p) => <Input {...p} value={atividade} onChange={(e) => setAtividade(e.target.value)} placeholder="Se ficar vazio, buscamos nos dados públicos" />}
          </Campo>
          {criar.isError && <EstadoErro mensagem={(criar.error as Error).message} />}
          <div className="flex justify-end gap-2">
            <Button type="button" variante="fantasma" onClick={() => setAberto(false)}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={!pronto || criar.isPending}>
              {criar.isPending && <Loader2 className="animate-spin" />} Criar e importar notas
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------------------------------------------
// Uma simulação: notas, revisão e resultado
// ---------------------------------------------------------------------------------------------------------------

type Etapa = "notas" | "revisao" | "resultado";

export function SimulacaoDetalhe() {
  const soReforma = useSoReforma();
  const { id } = useParams();
  const qc = useQueryClient();
  const navegar = useNavigate();
  const r = useQuery({ queryKey: ["reforma", "simulacao", id], queryFn: () => api<Sim>(`/api/reforma/simulacoes/${id}`) });
  const [etapa, setEtapa] = useState<Etapa | null>(null);
  const s = r.data;
  // O topo mostra a empresa da simulação aberta; se a pessoa troca de empresa ali, volta para a lista dela
  const { empresa, empresas, selecionar } = useEmpresaSelecionada(!soReforma);
  const alinhada = useRef<string | null>(null);
  const dona = s ? empresas.find((e) => e.id === s.empresa_id || e.cnpj === s.cnpj)?.id : undefined;
  useEffect(() => {
    if (!dona || !empresa) return;
    if (empresa.id === dona) alinhada.current = id ?? null;
    else if (alinhada.current === id) navegar(`/reforma/simulador?empresa=${empresa.id}`);
    else selecionar(dona);
  }, [dona, empresa, id, navegar, selecionar]);
  const atual: Etapa = etapa ?? (s?.resultado ? "resultado" : s?.itens ? "revisao" : "notas");
  const atualizar = () => {
    qc.invalidateQueries({ queryKey: ["reforma", "simulacao", id] });
    qc.invalidateQueries({ queryKey: ["reforma", "grupos", id] });
    qc.invalidateQueries({ queryKey: ["reforma", "simulacoes"] });
  };
  const calcular = useMutation({
    mutationFn: () => api<Sim>(`/api/reforma/simulacoes/${id}/calcular`, { method: "POST" }),
    onSuccess: (n) => { qc.setQueryData(["reforma", "simulacao", id], n); qc.invalidateQueries({ queryKey: ["reforma", "simulacoes"] }); setEtapa("resultado"); },
  });
  const apagar = async () => {
    if (!s || !(await confirmar({ titulo: "Apagar a simulação?", mensagem: `${s.nome}: as notas enviadas e o resultado somem.${soReforma ? "" : " As notas do sistema continuam no Contask."}`, acao: "Apagar", perigo: true }))) return;
    await api(`/api/reforma/simulacoes/${id}`, { method: "DELETE" });
    qc.invalidateQueries({ queryKey: ["reforma", "simulacoes"] });
    navegar("/reforma/simulador");
  };

  if (r.isLoading) return <><NavReforma /><Esqueleto className="h-64" /></>;
  if (r.isError) return <><NavReforma /><EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} /></>;
  return (
    <>
      <Link to="/reforma/simulador" className="mb-3 inline-flex items-center gap-1 text-sm font-medium text-texto-2 hover:text-texto">
        <ArrowLeft className="size-4" aria-hidden /> Simulações
      </Link>
      <Cabecalho titulo={s!.nome}
        descricao={`${formatarDoc(s!.cnpj)} · ${s!.regime_nome} · notas de ${s!.ano}${s!.atividade ? ` · ${s!.atividade}` : ""}`}
        acoes={<>
          <Premissas sim={s!} aoSalvar={(n) => qc.setQueryData(["reforma", "simulacao", id], n)} />
          <Button variante="fantasma" onClick={apagar}><Trash2 /> Apagar</Button>
        </>} />
      <AbasBotoes rotulo="Etapas da simulação" valor={atual} aoTrocar={setEtapa} className="mb-5"
        itens={[
          { id: "notas", rotulo: `1. Notas (${s!.itens.toLocaleString("pt-BR")} itens)` },
          { id: "revisao", rotulo: "2. Revisão" },
          { id: "resultado", rotulo: "3. Resultado" },
        ]} />
      {atual === "notas" && <EtapaNotas sim={s!} aoMudar={atualizar} seguir={() => setEtapa("revisao")} />}
      {atual === "revisao" && <EtapaRevisao sim={s!} calcular={() => calcular.mutate()} calculando={calcular.isPending}
        erro={calcular.isError ? (calcular.error as Error).message : null} />}
      {atual === "resultado" && (s!.resultado
        ? <EtapaResultado sim={s!} recalcular={() => calcular.mutate()} calculando={calcular.isPending} />
        : <EstadoVazio icone={Calculator} titulo="Ainda sem resultado"
            acao={<Button variante="primario" disabled={!s!.itens || calcular.isPending} onClick={() => calcular.mutate()}>
              {calcular.isPending && <Loader2 className="animate-spin" />} Calcular</Button>}>
            Inclua as notas do ano e revise a classificação. Depois é só calcular.
          </EstadoVazio>)}
    </>
  );
}

function EtapaNotas({ sim, aoMudar, seguir }: { sim: Sim; aoMudar: () => void; seguir: () => void }) {
  const soReforma = useSoReforma();
  const [arquivos, setArquivos] = useState<File[]>([]);
  const [arrastando, setArrastando] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);
  const sistema = useMutation({
    mutationFn: () => api<{ itens: number; notas_sem_xml: number; empresas: number }>(`/api/reforma/simulacoes/${sim.id}/importar-sistema`, { method: "POST" }),
    onSuccess: aoMudar,
  });
  const enviar = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      arquivos.forEach((f) => fd.append("arquivos", f));
      return api<{ itens: number; xmls: number; ignorados: number }>(`/api/reforma/simulacoes/${sim.id}/arquivos`, { method: "POST", body: fd });
    },
    onSuccess: () => { setArquivos([]); aoMudar(); },
  });
  const limpar = useMutation({
    mutationFn: (origem: "arquivo" | "sistema") => api(`/api/reforma/simulacoes/${sim.id}/itens?origem=${origem}`, { method: "DELETE" }),
    onSuccess: aoMudar,
  });
  const adicionar = (lista: FileList | null) => {
    if (!lista) return;
    const novos = Array.from(lista).filter((f) => /\.(xml|zip|rar)$/i.test(f.name) && f.size <= 20 * 1024 * 1024);
    setArquivos((a) => [...a, ...novos.filter((n) => !a.some((x) => x.name === n.name && x.size === n.size))].slice(0, 20));
    enviar.reset();
  };
  const soltar = (e: DragEvent) => { e.preventDefault(); setArrastando(false); adicionar(e.dataTransfer.files); };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        {!soReforma && <section className="rounded-2xl border border-borda bg-superficie p-4 sm:p-5">
          <h2 className="font-bold">Notas que já estão no Contask</h2>
          <p className="mt-1 text-sm text-texto-2">
            NFS-e prestadas e tomadas e NF-e de entrada de {sim.ano} das empresas com este CNPJ. {sim.itens_sistema.toLocaleString("pt-BR")} itens incluídos.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button onClick={() => sistema.mutate()} disabled={sistema.isPending}>
              {sistema.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} Buscar notas do sistema
            </Button>
            {sim.itens_sistema > 0 && <Button variante="fantasma" onClick={() => limpar.mutate("sistema")} disabled={limpar.isPending}>Tirar essas notas</Button>}
          </div>
          {sistema.data && (
            <p className="mt-3 text-sm">
              {sistema.data.empresas === 0 ? "Este CNPJ não está cadastrado no Contask: envie os XMLs ao lado."
                : `${sistema.data.itens.toLocaleString("pt-BR")} itens novos.${sistema.data.notas_sem_xml ? ` ${sistema.data.notas_sem_xml} notas sem XML completo ficaram de fora.` : ""}`}
            </p>
          )}
          {sistema.isError && <div className="mt-3"><EstadoErro mensagem={(sistema.error as Error).message} /></div>}
        </section>}
        <section className={cn("rounded-2xl border border-borda bg-superficie p-4 sm:p-5", soReforma && "lg:col-span-2")}>
          <h2 className="font-bold">Enviar XMLs</h2>
          <p className="mt-1 text-sm text-texto-2">
            NF-e de venda e de compra, NFC-e e NFS-e de {sim.ano}, em XML, ZIP ou RAR (até 20 MB por vez; mais que isso, envie em partes). Notas repetidas e de outros anos ficam de fora.
            {sim.itens_arquivo > 0 && ` ${sim.itens_arquivo.toLocaleString("pt-BR")} itens enviados.`}
          </p>
          <div onDragOver={(e) => { e.preventDefault(); setArrastando(true); }} onDragLeave={() => setArrastando(false)} onDrop={soltar}
            className={cn("mt-4 flex flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-6 text-center text-sm",
              arrastando ? "border-destaque bg-destaque-suave" : "border-borda")}>
            <FileArchive className="size-6 text-texto-2" aria-hidden />
            <span>Arraste os arquivos aqui ou</span>
            <Button tamanho="pequeno" onClick={() => entrada.current?.click()}><Upload /> Escolher arquivos</Button>
            <input ref={entrada} type="file" multiple accept=".xml,.zip,.rar" className="hidden" onChange={(e) => { adicionar(e.target.files); e.target.value = ""; }} />
          </div>
          {arquivos.reduce((t, f) => t + f.size, 0) > 20 * 1024 * 1024 && (
            <p className="mt-3 text-sm text-cancelada">Os arquivos passam de 20 MB juntos: envie em partes.</p>
          )}
          {arquivos.length > 0 && (
            <div className="mt-3 space-y-2">
              <ul className="max-h-32 space-y-1 overflow-y-auto text-sm">
                {arquivos.map((f) => <li key={f.name + f.size} className="truncate">{f.name} <span className="text-texto-2">({(f.size / 1024 / 1024).toFixed(1).replace(".", ",")} MB)</span></li>)}
              </ul>
              <div className="flex gap-2">
                <Button variante="primario" onClick={() => enviar.mutate()} disabled={enviar.isPending || arquivos.reduce((t, f) => t + f.size, 0) > 20 * 1024 * 1024}>
                  {enviar.isPending ? <Loader2 className="animate-spin" /> : <Upload />} Enviar {arquivos.length === 1 ? "1 arquivo" : `${arquivos.length} arquivos`}
                </Button>
                <Button variante="fantasma" onClick={() => setArquivos([])} disabled={enviar.isPending}>Limpar</Button>
              </div>
            </div>
          )}
          {enviar.data && (
            <p className="mt-3 flex items-start gap-2 text-sm">
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-autorizada" aria-hidden />
              {enviar.data.xmls.toLocaleString("pt-BR")} XMLs lidos, {enviar.data.itens.toLocaleString("pt-BR")} itens novos
              {enviar.data.ignorados ? `, ${enviar.data.ignorados} XMLs que não eram nota (ou de outra empresa) ignorados` : ""}.
            </p>
          )}
          {enviar.isError && <div className="mt-3"><EstadoErro mensagem={(enviar.error as Error).message} /></div>}
          {sim.itens_arquivo > 0 && (
            <button type="button" className="mt-3 text-sm font-medium text-cancelada hover:underline" onClick={() => limpar.mutate("arquivo")}>
              Tirar os XMLs enviados
            </button>
          )}
        </section>
      </div>
      {sim.itens > 0 && (
        <div className="flex justify-end"><Button variante="primario" onClick={seguir}>Revisar a classificação</Button></div>
      )}
    </div>
  );
}

function EtapaRevisao({ sim, calcular, calculando, erro }: { sim: Sim; calcular: () => void; calculando: boolean; erro: string | null }) {
  const qc = useQueryClient();
  const [papel, setPapel] = useState<"venda" | "compra">("compra");
  const [busca, setBusca] = useState("");
  const r = useQuery({ queryKey: ["reforma", "grupos", String(sim.id)], queryFn: () => api<Grupos>(`/api/reforma/simulacoes/${sim.id}/grupos`) });
  const ia = useQuery({ queryKey: ["reforma", "ia"], queryFn: () => api<{ disponivel: boolean }>("/api/reforma/ia"), staleTime: 600_000 });
  const alterar = useMutation({
    mutationFn: ({ g, corpo }: { g: string; corpo: object }) => api(`/api/reforma/simulacoes/${sim.id}/grupos/${g}`, { method: "PUT", body: JSON.stringify(corpo) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reforma", "grupos", String(sim.id)] }),
  });
  const classificar = useMutation({
    mutationFn: () => api<{ grupos: number; alterados: number }>(`/api/reforma/simulacoes/${sim.id}/ia`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reforma", "grupos", String(sim.id)] }),
  });
  const lista = useMemo(() => {
    const t = busca.trim().toLowerCase();
    return (r.data?.grupos ?? []).filter((g) => g.papel === papel && (!t || g.descricao.toLowerCase().includes(t) || (g.codigo ?? "").includes(t.replace(/\D/g, "") || "§")));
  }, [r.data, papel, busca]);
  if (r.isLoading) return <Esqueleto className="h-80" />;
  if (r.isError) return <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />;
  const d = r.data!;
  if (!d.grupos.length) return <EstadoVazio icone={FileArchive} titulo="Sem notas para revisar">Inclua as notas do ano na etapa 1.</EstadoVazio>;
  const opcoes = papel === "venda" ? d.classes_venda : d.classes_compra;
  const vendas = d.grupos.filter((g) => g.papel === "venda").length;
  const sugestoes = d.grupos.filter((g) => g.papel === "venda" && g.sugestao && g.reducao === null).length;
  return (
    <div className="space-y-4">
      <Aviso tom="info">
        Os itens iguais estão agrupados. Confira o uso de cada compra (revenda, insumo, ativo, uso e consumo ou uso pessoal) e as
        reduções das vendas: é isso que define o crédito e o débito da CBS e do IBS. O que já veio certo pelo CFOP pode ficar como está.
        {sugestoes > 0 && ` ${sugestoes} produtos vendidos podem ter redução pela tabela oficial: confirme na coluna Redução.`}
      </Aviso>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Segmentado rotulo="Tipo" valor={papel} aoTrocar={setPapel}
          itens={[{ id: "compra", rotulo: "Compras", contagem: d.grupos.length - vendas }, { id: "venda", rotulo: "Vendas", contagem: vendas }]} />
        <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Buscar item ou código" aria-label="Buscar item" className="sm:max-w-xs" />
        <div className="flex flex-1 flex-wrap justify-end gap-2">
          {ia.data?.disponivel && papel === "compra" && (
            <Button onClick={() => classificar.mutate()} disabled={classificar.isPending}>
              {classificar.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} Classificar compras com IA
            </Button>
          )}
          <Button variante="primario" onClick={calcular} disabled={calculando}>
            {calculando ? <Loader2 className="animate-spin" /> : <Calculator />} Calcular
          </Button>
        </div>
      </div>
      {classificar.data && <p className="text-sm text-texto-2">A IA olhou {classificar.data.grupos} grupos e mudou {classificar.data.alterados}. Os que você revisou não mudam.</p>}
      {classificar.isError && <EstadoErro mensagem={(classificar.error as Error).message} />}
      {erro && <EstadoErro mensagem={erro} />}
      {alterar.isError && <EstadoErro mensagem={(alterar.error as Error).message} />}
      <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie">
        <table className="w-full min-w-[760px] text-sm">
          <thead className="border-b border-borda text-left text-xs text-texto-2">
            <tr>
              <th className="px-3 py-2.5 font-medium">Item</th>
              <th className="px-3 py-2.5 font-medium">Código</th>
              <th className="px-3 py-2.5 text-right font-medium">Valor no ano</th>
              <th className="px-3 py-2.5 font-medium">Classificação</th>
              <th className="px-3 py-2.5 font-medium">{papel === "venda" ? "Redução" : "Fornecedor"}</th>
            </tr>
          </thead>
          <tbody>
            {lista.slice(0, 300).map((g) => (
              <tr key={g.grupo} className="border-b border-borda last:border-0">
                <td className="max-w-[320px] px-3 py-2.5">
                  <p className="line-clamp-2 font-medium">{g.descricao}</p>
                  <p className="text-xs text-texto-2">{g.itens} {g.itens === 1 ? "item" : "itens"}{g.cfop ? ` · CFOP ${g.cfop}` : ""} · {g.documento.toUpperCase()}</p>
                </td>
                <td className="whitespace-nowrap px-3 py-2.5 font-num text-xs">{g.codigo_formatado ?? "—"}</td>
                <td className="whitespace-nowrap px-3 py-2.5 text-right font-num">{moeda(g.valor)}</td>
                <td className="px-3 py-2.5">
                  <Select aria-label={`Classificação de ${g.descricao}`} value={g.classe} className="h-9 min-w-40"
                    onChange={(e) => alterar.mutate({ g: g.grupo, corpo: { classe: e.target.value } })}>
                    {!opcoes.includes(g.classe) && <option value={g.classe}>{d.classes[g.classe] ?? g.classe}</option>}
                    {opcoes.map((c) => <option key={c} value={c}>{d.classes[c]}</option>)}
                  </Select>
                  {g.classe_origem && <p className="mt-1 text-[11px] text-texto-2">por {ORIGEM[g.classe_origem] ?? g.classe_origem}</p>}
                </td>
                <td className="px-3 py-2.5">
                  {papel === "venda" ? <Reducao g={g} salvar={(corpo) => alterar.mutate({ g: g.grupo, corpo })} />
                    : g.fornecedores_simples > 0 ? <Selo tom="alerta" icone={Settings2}>Simples Nacional</Selo>
                    : <span className="text-xs text-texto-2">Regime normal</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {lista.length === 0 && <p className="px-4 py-6 text-center text-sm text-texto-2">Nenhum item com esse filtro.</p>}
        {lista.length > 300 && <p className="px-4 py-3 text-center text-xs text-texto-2">Mostrando os 300 maiores. Use a busca para achar os outros.</p>}
      </div>
    </div>
  );
}

function Reducao({ g, salvar }: { g: Grupo; salvar: (corpo: object) => void }) {
  const valor = g.reducao === null ? "" : String(g.reducao);
  return (
    <div className="space-y-1">
      <Select aria-label={`Redução de ${g.descricao}`} value={valor} className="h-9 min-w-36"
        onChange={(e) => salvar(e.target.value === "" ? { limpar_reducao: true } : { reducao: Number(e.target.value) })}>
        <option value="">Sem redução</option>
        {[30, 40, 60, 100].map((v) => <option key={v} value={v}>{v === 100 ? "Alíquota zero" : `${v}%`}</option>)}
        {valor && ![30, 40, 60, 100].includes(Number(valor)) && <option value={valor}>{valor}%</option>}
      </Select>
      {g.sugestao && g.reducao === null && (
        <button type="button" onClick={() => salvar({ reducao: g.sugestao!.reducao })}
          className="block text-left text-[11px] font-medium text-destaque hover:underline" title={g.sugestao.condicao}>
          Tabela oficial: {g.sugestao.reducao === 100 ? "alíquota zero" : `${g.sugestao.reducao}%`}{g.sugestao.anexo ? ` (${g.sugestao.anexo})` : ""}. Aplicar
        </button>
      )}
      {g.reducao_origem && g.reducao !== null && <p className="text-[11px] text-texto-2">{g.reducao_origem === "nota" ? "pela nota" : "revisado"}</p>}
    </div>
  );
}

function EtapaResultado({ sim, recalcular, calculando }: { sim: Sim; recalcular: () => void; calculando: boolean }) {
  const qc = useQueryClient();
  const res = sim.resultado!;
  const t = res.totais;
  const ia = useQuery({ queryKey: ["reforma", "ia"], queryFn: () => api<{ disponivel: boolean }>("/api/reforma/ia"), staleTime: 600_000 });
  const comentar = useMutation({
    mutationFn: () => api<{ comentario: string }>(`/api/reforma/simulacoes/${sim.id}/comentario`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reforma", "simulacao", String(sim.id)] }),
  });
  const maior = Math.max(...res.meses.map((m) => Math.max(m.atual, m.reforma)), 1);
  const cartoes = [
    { rotulo: "Receita do ano (com nota)", valor: moeda(t.receita), nota: `${res.notas.toLocaleString("pt-BR")} notas` },
    { rotulo: sim.regime === "simples" ? "Hoje: PIS e COFINS no DAS" : "Hoje: PIS e COFINS", valor: moeda(t.atual), nota: `${pct(t.carga_atual_pct)} da receita` },
    { rotulo: "Com a reforma: CBS e IBS", valor: moeda(t.reforma), nota: `${pct(t.carga_reforma_pct)} da receita` },
    { rotulo: "Diferença no ano", valor: `${t.diferenca > 0 ? "+" : ""}${moeda(t.diferenca)}`, nota: t.diferenca > 0 ? "a mais com a reforma" : "a menos com a reforma", tom: t.diferenca > 0 ? "text-cancelada" : "text-autorizada" },
  ];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button variante="fantasma" onClick={recalcular} disabled={calculando}>{calculando ? <Loader2 className="animate-spin" /> : <RefreshCw />} Recalcular</Button>
        <Button variante="primario" asChild><a href={`/api/reforma/simulacoes/${sim.id}/pdf`} download><Download /> Baixar PDF</a></Button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {cartoes.map((c) => (
          <div key={c.rotulo} className="rounded-2xl border border-borda bg-superficie p-4">
            <p className="text-xs text-texto-2">{c.rotulo}</p>
            <p className={cn("mt-1 font-num text-xl font-bold", c.tom)}>{c.valor}</p>
            <p className="mt-0.5 text-xs text-texto-2">{c.nota}</p>
          </div>
        ))}
      </div>
      <p className="text-sm text-texto-2">
        Alíquotas de 2027: CBS {pct(res.aliquotas.cbs)} + IBS {pct(res.aliquotas.ibs)}. Débito de {moeda(t.reforma_debito)} menos créditos de {moeda(t.reforma_credito)}
        {t.saldo_credor_final > 0 ? `; sobra crédito de ${moeda(t.saldo_credor_final)} no fim do ano` : ""}.
        {" "}Projeção 2027 ({res.projecao_2027.crescimento.toLocaleString("pt-BR")}% de crescimento): {moeda(res.projecao_2027.reforma)}.
      </p>

      <section className="rounded-2xl border border-borda bg-superficie p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold">Mês a mês</h2>
          <div className="flex gap-4 text-xs text-texto-2">
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-texto-2/50" aria-hidden /> Hoje</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-destaque" aria-hidden /> Com a reforma</span>
          </div>
        </div>
        <div className="flex h-40 items-end gap-1.5 sm:gap-3" role="img" aria-label="Imposto de hoje e com a reforma em cada mês; os valores estão na tabela abaixo">
          {res.meses.map((m) => (
            <div key={m.mes} className="flex flex-1 flex-col items-center gap-1">
              <div className="flex h-32 w-full items-end justify-center gap-0.5">
                <div className="w-1/2 max-w-4 rounded-t bg-texto-2/50" style={{ height: `${(m.atual / maior) * 100}%` }} title={`Hoje: ${moeda(m.atual)}`} />
                <div className="w-1/2 max-w-4 rounded-t bg-destaque" style={{ height: `${(m.reforma / maior) * 100}%` }} title={`Reforma: ${moeda(m.reforma)}`} />
              </div>
              <span className="text-[11px] text-texto-2">{MESES[m.mes - 1]}</span>
            </div>
          ))}
        </div>
        <details className="mt-4">
          <summary className="cursor-pointer text-sm font-medium text-destaque">Ver a tabela</summary>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="text-left text-xs text-texto-2">
                <tr>{["Mês", "Receita", "Hoje", "Débito", "Crédito", "Com a reforma", "Crédito acumulado"].map((h, i) => <th key={h} className={cn("px-2 py-2 font-medium", i && "text-right")}>{h}</th>)}</tr>
              </thead>
              <tbody className="font-num">
                {res.meses.map((m) => (
                  <tr key={m.mes} className="border-t border-borda">
                    <td className="px-2 py-1.5 font-sans">{MESES[m.mes - 1]}</td>
                    {[m.receita, m.atual, m.reforma_debito, m.reforma_credito, m.reforma, m.saldo_credor].map((v, i) => <td key={i} className="px-2 py-1.5 text-right">{v ? moeda(v) : "—"}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>

      {res.simples && (
        <section className="rounded-2xl border border-borda bg-superficie p-4 sm:p-5">
          <h2 className="font-bold">Simples Nacional: no DAS ou por fora</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl bg-fundo p-3"><p className="text-xs text-texto-2">Continuar com tudo no DAS</p>
              <p className="font-num text-lg font-bold">{moeda(res.simples.no_das)}</p>
              <p className="text-xs text-texto-2">Clientes empresa aproveitam cerca de {moeda(res.simples.credito_para_clientes_no_das)} de crédito</p></div>
            <div className="rounded-xl bg-fundo p-3"><p className="text-xs text-texto-2">Recolher CBS e IBS por fora</p>
              <p className="font-num text-lg font-bold">{moeda(res.simples.por_fora)}</p>
              <p className="text-xs text-texto-2">Clientes empresa aproveitam {moeda(res.simples.credito_para_clientes_por_fora)} de crédito</p></div>
          </div>
          {res.das && <p className="mt-2 text-xs text-texto-2">DAS estimado com {pct(res.das.aliquota_efetiva)} (anexo {res.das.anexo}); {pct(res.das.parte_pis_cofins, 1)} dele é PIS e COFINS. Ajuste em Premissas.</p>}
        </section>
      )}

      {res.pontos.length > 0 && (
        <section className="space-y-3">
          <h2 className="font-bold">Pontos de atenção</h2>
          <div className="grid gap-3 lg:grid-cols-2">
            {res.pontos.map((p) => (
              <div key={p.titulo} className="rounded-2xl border border-borda bg-superficie p-4">
                <Selo tom={TOM_PONTO[p.tipo] ?? "neutro"} icone={Sparkles}>{ROTULO_PONTO[p.tipo] ?? "Ponto"}</Selo>
                <h3 className="mt-2 font-bold">{p.titulo}</h3>
                <p className="mt-1 text-sm leading-relaxed text-texto-2">{p.texto}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-2xl border border-borda bg-superficie p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold">Leitura da simulação por IA</h2>
          {ia.data?.disponivel && (
            <Button tamanho="pequeno" onClick={() => comentar.mutate()} disabled={comentar.isPending}>
              {comentar.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} {res.comentario_ia ? "Gerar de novo" : "Gerar leitura"}
            </Button>
          )}
        </div>
        {comentar.isError && <div className="mt-3"><EstadoErro mensagem={(comentar.error as Error).message} /></div>}
        {res.comentario_ia
          ? <p className="mt-3 whitespace-pre-line text-sm leading-relaxed">{res.comentario_ia}</p>
          : <p className="mt-2 text-sm text-texto-2">{ia.data?.disponivel
              ? "Um resumo em linguagem simples para mandar ao cliente, que também vai no PDF. Confira antes de usar."
              : "A IA não está liberada no seu plano. Os pontos de atenção acima já vêm das regras da reforma."}</p>}
      </section>
      <Aviso>{res.aviso}</Aviso>
    </div>
  );
}

function Premissas({ sim, aoSalvar }: { sim: Sim; aoSalvar: (s: Sim) => void }) {
  const [aberto, setAberto] = useState(false);
  const [p, setP] = useState(sim.premissas);
  const [nome, setNome] = useState(sim.nome);
  const [regime, setRegime] = useState<Regime>(sim.regime);
  const [atividade, setAtividade] = useState(sim.atividade ?? "");
  useEffect(() => { if (aberto) { setP(sim.premissas); setNome(sim.nome); setRegime(sim.regime); setAtividade(sim.atividade ?? ""); } }, [aberto, sim]);
  const salvar = useMutation({
    mutationFn: () => api<Sim>(`/api/reforma/simulacoes/${sim.id}`, { method: "PUT", body: JSON.stringify({ nome, regime, atividade, premissas: p }) }),
    onSuccess: (n) => { aoSalvar(n); setAberto(false); },
  });
  const num = (k: keyof Premissas) => (e: React.ChangeEvent<HTMLInputElement>) => setP({ ...p, [k]: Number(e.target.value.replace(",", ".")) || 0 });
  return (
    <Dialog open={aberto} onOpenChange={setAberto}>
      <Button onClick={() => setAberto(true)}><Settings2 /> Premissas</Button>
      <DialogContent titulo="Dados e premissas" descricao="Se a simulação já foi calculada, ela é refeita com os novos valores.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
          <Campo rotulo="Nome">{(pp) => <Input {...pp} value={nome} onChange={(e) => setNome(e.target.value)} />}</Campo>
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo rotulo="Regime de hoje">
              {(pp) => <Select {...pp} value={regime} onChange={(e) => setRegime(e.target.value as Regime)}>
                <option value="simples">Simples Nacional</option><option value="presumido">Lucro Presumido</option><option value="real">Lucro Real</option>
              </Select>}
            </Campo>
            <Campo rotulo="Crescimento em 2027 (%)">{(pp) => <Input {...pp} inputMode="decimal" value={p.crescimento_2027} onChange={num("crescimento_2027")} />}</Campo>
          </div>
          <Campo rotulo="Atividade (CNAE)">{(pp) => <Input {...pp} value={atividade} onChange={(e) => setAtividade(e.target.value)} />}</Campo>
          <Campo rotulo="Crédito de fornecedor do Simples (% da compra)" ajuda="Quem compra do Simples aproveita só o IBS e a CBS que o fornecedor paga no DAS. Padrão: 1%.">
            {(pp) => <Input {...pp} inputMode="decimal" value={p.credito_simples} onChange={num("credito_simples")} />}
          </Campo>
          {regime === "simples" && (
            <div className="grid gap-4 sm:grid-cols-2">
              <Campo rotulo="Alíquota efetiva do DAS (%)">{(pp) => <Input {...pp} inputMode="decimal" value={p.das_aliquota} onChange={num("das_aliquota")} />}</Campo>
              <Campo rotulo="Anexo do Simples">
                {(pp) => <Select {...pp} value={p.das_anexo ?? ""} onChange={(e) => setP({ ...p, das_anexo: e.target.value || null })}>
                  <option value="">Pela atividade</option>{["I", "II", "III", "IV", "V"].map((a) => <option key={a} value={a}>Anexo {a}</option>)}
                </Select>}
              </Campo>
            </div>
          )}
          <p className="text-xs text-texto-2">{AVISO_SIMULACAO}</p>
          {salvar.isError && <EstadoErro mensagem={(salvar.error as Error).message} />}
          <div className="flex justify-end gap-2">
            <Button type="button" variante="fantasma" onClick={() => setAberto(false)}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={salvar.isPending || nome.trim().length < 2}>{salvar.isPending && <Loader2 className="animate-spin" />} Salvar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
