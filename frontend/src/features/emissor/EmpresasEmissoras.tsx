import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BadgeCheck, Building2, ChevronRight, FlaskConical, Handshake, Landmark, Loader2, Search, ShieldCheck, ShieldX } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Input } from "@/components/ui/campos";
import { Dica } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { useAtualizarEmissor, useEmpresasEmissoras, type EmpresaEmissora } from "@/lib/emissor";
import { nomeExibicao } from "@/lib/empresas";
import { formatarData, formatarDoc, limparCnpj } from "@/lib/formato";
import { useContaEmpresa } from "@/lib/sessao";
import { cn } from "@/lib/utils";
import { AbasEmissor } from "./Abas";

const FILTROS = [
  { id: "todas", rotulo: "Todas" },
  { id: "emitem", rotulo: "Emitem" },
  { id: "nao", rotulo: "Não emitem" },
  { id: "pendentes", rotulo: "Emitem com pendência" },
  { id: "desligadas", rotulo: "Usadas e desligadas" },
] as const;
type Filtro = (typeof FILTROS)[number]["id"];

export function SeloCertEmissor({ e }: { e: EmpresaEmissora }) {
  if (!e.certificado) return <Selo tom="erro" icone={ShieldX}>Sem certificado</Selo>;
  if (e.certificado.situacao === "vencido") return <Selo tom="erro" icone={ShieldX}>Vencido em {formatarData(e.certificado.validade)}</Selo>;
  const tom = e.certificado.situacao === "ok" ? "ok" : "alerta";
  if (e.certificado.procuracao) return <Selo tom={tom} icone={Handshake}>Procuração (contabilidade)</Selo>;
  return <Selo tom={tom} icone={ShieldCheck}>Válido até {formatarData(e.certificado.validade)}</Selo>;
}

/** Ambiente em que a empresa emite: produção (valor fiscal) ou homologação. */
export function SeloAmbienteEmissor({ e }: { e: EmpresaEmissora }) {
  return e.ambiente === 1
    ? <Selo tom="destaque" icone={Landmark}>Produção</Selo>
    : <Selo tom="neutro" icone={FlaskConical}>Homologação</Selo>;
}

export function SeloSituacaoEmissor({ e }: { e: EmpresaEmissora }) {
  if (!e.emite_nfse) return <span className="text-texto-2">—</span>;
  const situacao = e.pronta
    ? <Selo tom="ok" icone={BadgeCheck}>Pronta para emitir</Selo>
    : (
      <Dica texto={e.pendencias.join(" ")} lado="left">
        <span><Selo tom="alerta" icone={AlertTriangle}>{e.pendencias.length} pendência{e.pendencias.length > 1 ? "s" : ""}</Selo></span>
      </Dica>
    );
  return <span className="inline-flex flex-wrap items-center gap-1.5">{situacao}<SeloAmbienteEmissor e={e} /></span>;
}

export function EmpresasEmissoras() {
  const lista = useEmpresasEmissoras();
  const atualizar = useAtualizarEmissor();
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const contaEmpresa = useContaEmpresa();

  const marcar = useMutation({
    mutationFn: (v: { ids: number[]; emite: boolean }) =>
      api<{ atualizadas: number }>("/api/emissor/empresas/emissao", { method: "PUT", body: JSON.stringify({ empresa_ids: v.ids, emite: v.emite }) }),
    // Atualização otimista: o checkbox responde na hora, mesmo marcando muitas de uma vez
    onMutate: ({ ids, emite }) => {
      qc.setQueryData<EmpresaEmissora[]>(["emissor", "empresas"], (ant) =>
        ant?.map((e) => (ids.includes(e.id) ? { ...e, emite_nfse: emite } : e)));
    },
    onSuccess: (r, v) => {
      if (v.ids.length < 2) return;
      toast.success(`${r.atualizadas} empresas ${v.emite ? "ligadas no emissor" : "desligadas do emissor"}.`, {
        duration: 12_000,
        action: { label: "Desfazer", onClick: () => marcar.mutate({ ids: v.ids, emite: !v.emite }) },
      });
    },
    onError: (err) => toast.error((err as Error).message),
    onSettled: () => atualizar(),
  });

  /** Marcar ou desmarcar várias sempre pede confirmação e só mexe nas que mudam (o "Desfazer" volta exatamente elas). */
  async function marcarVarias(lista: EmpresaEmissora[], emite: boolean) {
    const mudam = lista.filter((e) => e.emite_nfse !== emite);
    if (mudam.length === 0) return;
    if (mudam.length > 1) {
      const emUso = mudam.filter((e) => e.ja_usou_emissor).length;
      const sim = await confirmar(emite
        ? { titulo: `Ligar ${mudam.length} empresas no emissor?`, mensagem: "Elas passam a aparecer como emissoras de NFS-e. Nenhuma nota é emitida agora.", acao: "Ligar" }
        : {
          titulo: `Desligar ${mudam.length} empresas do emissor?`, acao: "Desligar", perigo: true,
          mensagem: (emUso ? `${emUso} delas já usam o emissor. ` : "") + "Enquanto estiverem desligadas, não emitem nota. Serviços e notas continuam salvos.",
        });
      if (!sim) return;
    }
    marcar.mutate({ ids: mudam.map((e) => e.id), emite });
  }

  const visiveis = useMemo(() => {
    const termo = q.trim().toLowerCase();
    const doc = limparCnpj(q);
    return (lista.data ?? []).filter((e) => {
      if (filtro === "emitem" && !e.emite_nfse) return false;
      if (filtro === "nao" && e.emite_nfse) return false;
      if (filtro === "pendentes" && !(e.emite_nfse && !e.pronta)) return false;
      if (filtro === "desligadas" && !(e.ja_usou_emissor && !e.emite_nfse && e.ativa)) return false;
      if (!termo) return true;
      return [e.razao_social, e.nome_fantasia, e.apelido].some((t) => t?.toLowerCase().includes(termo)) ||
        (doc.length > 0 && e.cnpj.includes(doc));
    });
  }, [lista.data, q, filtro]);

  const total = lista.data?.length ?? 0;
  const emitem = lista.data?.filter((e) => e.emite_nfse).length ?? 0;
  const todasMarcadas = visiveis.length > 0 && visiveis.every((e) => e.emite_nfse);
  const desligadas = (lista.data ?? []).filter((e) => e.ja_usou_emissor && !e.emite_nfse && e.ativa);
  const algumaMarcada = visiveis.some((e) => e.emite_nfse);

  // Conta de empresa: um CNPJ só, então vai direto para os dados de emissão dele
  if (contaEmpresa && lista.data?.length === 1) {
    const id = lista.data[0].id;
    return <Navigate to={`/emissor/empresas/${id}?empresa=${id}`} replace />;
  }

  return (
    <>
      <Cabecalho titulo="Emissor de NFS-e" descricao="Escolha quais empresas emitem nota pelo Contask e configure cada uma." />
      <AbasEmissor />

      {lista.isLoading && <Esqueleto className="h-64 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data && total === 0 && (
        <EstadoVazio icone={Building2} titulo="Nenhuma empresa cadastrada"
          acao={<Button variante="primario" asChild>
            <Link to={contaEmpresa ? "/contabilidade" : "/empresas/nova"}>{contaEmpresa ? "Cadastrar minha empresa" : "Cadastrar empresa"}</Link>
          </Button>}>
          {contaEmpresa ? "Cadastre sua empresa e o certificado digital dela para começar a emitir."
            : "As empresas do cadastro aparecem aqui para você marcar quais emitem NFS-e."}
        </EstadoVazio>
      )}

      {lista.data && total > 0 && (
        <>
          {desligadas.length > 0 && filtro !== "desligadas" && (
            <div className="mb-4">
              <Aviso tom="alerta">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="min-w-0 flex-1 basis-64">
                    {desligadas.length === 1 ? "1 empresa já usou o emissor e está desligada." : `${desligadas.length} empresas já usaram o emissor e estão desligadas.`}{" "}
                    Confira se foi sem querer.
                  </span>
                  <Button tamanho="pequeno" onClick={() => { setQ(""); setFiltro("desligadas"); }}>Ver empresas</Button>
                </div>
              </Aviso>
            </div>
          )}
          {filtro === "desligadas" && visiveis.length > 1 && (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-borda bg-superficie p-4">
              <p className="text-sm">Já emitiram nota ou têm serviço cadastrado, e hoje não emitem.</p>
              <Button variante="primario" disabled={marcar.isPending} onClick={() => void marcarVarias(visiveis, true)}>Ligar as {visiveis.length}</Button>
            </div>
          )}
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <div className="relative w-full sm:w-80">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
              <Input value={q} onChange={(ev) => setQ(ev.target.value)} placeholder="Nome, apelido ou CNPJ" className="pl-9" aria-label="Filtrar empresas" />
            </div>
            <div className="flex max-w-full gap-1 overflow-x-auto rounded-xl border border-borda bg-superficie shadow-1 p-1" role="group" aria-label="Filtro rápido">
              {FILTROS.map((f) => (
                <button key={f.id} onClick={() => setFiltro(f.id)} aria-pressed={filtro === f.id}
                  className={cn("h-7 shrink-0 whitespace-nowrap rounded-lg px-2.5 text-[13px]", filtro === f.id ? "bg-destaque-suave font-medium text-destaque" : "text-texto-2 hover:text-texto")}>
                  {f.rotulo}
                </button>
              ))}
            </div>
            <span className="text-sm text-texto-2 sm:ml-auto">{emitem} de {total} emitem NFS-e</span>
          </div>

          {visiveis.length === 0 ? (
            <EstadoVazio icone={Search} titulo="Nenhuma empresa neste filtro">Tente outro filtro ou termo.</EstadoVazio>
          ) : (
            <div className="overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
              <table className="w-full text-sm">
                <thead className="border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
                  <tr>
                    <th className="w-16 px-3 py-2.5 font-medium sm:w-24 sm:px-4">
                      <label className="flex cursor-pointer items-center gap-2">
                        <input type="checkbox" className="size-4 cursor-pointer accent-destaque"
                          checked={todasMarcadas}
                          ref={(el) => { if (el) el.indeterminate = algumaMarcada && !todasMarcadas; }}
                          disabled={marcar.isPending}
                          onChange={() => void marcarVarias(visiveis, !todasMarcadas)}
                          aria-label={todasMarcadas ? "Desmarcar todas as empresas listadas" : "Marcar todas as empresas listadas"} />
                        Emite
                      </label>
                    </th>
                    <th className="px-3 py-2.5 font-medium">Empresa</th>
                    <th className="px-3 py-2.5 font-medium">Certificado para emitir</th>
                    <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Serviços</th>
                    <th className="px-3 py-2.5 font-medium">Situação</th>
                    <th className="w-10 px-2" aria-label="Configurar" />
                  </tr>
                </thead>
                <tbody>
                  {visiveis.map((e) => (
                    <tr key={e.id} className={cn("border-b border-borda last:border-0 hover:bg-superficie-2/60", !e.ativa && "opacity-60")}>
                      <td className="px-4 py-2.5">
                        <input type="checkbox" className="size-4 cursor-pointer accent-destaque" checked={e.emite_nfse}
                          onChange={() => marcar.mutate({ ids: [e.id], emite: !e.emite_nfse })}
                          aria-label={`${nomeExibicao(e)} emite NFS-e`} />
                      </td>
                      <td className="px-3 py-2.5">
                        <Link to={`/emissor/empresas/${e.id}`} className="font-medium hover:text-destaque">{nomeExibicao(e)}</Link>
                        {e.is_contabilidade && <span className="ml-2 rounded bg-destaque-suave px-1.5 py-0.5 text-[11px] font-medium text-destaque">Contabilidade</span>}
                        {!e.ativa && <span className="ml-2 text-xs text-texto-2">(inativa)</span>}
                        <div className="font-num text-xs text-texto-2">{formatarDoc(e.cnpj)}</div>
                      </td>
                      <td className="px-3 py-2.5"><SeloCertEmissor e={e} /></td>
                      <td className="hidden px-3 py-2.5 text-right font-num tabular-nums sm:table-cell">{e.servicos}</td>
                      <td className="px-3 py-2.5"><SeloSituacaoEmissor e={e} /></td>
                      <td className="px-2 py-2.5">
                        <Link to={`/emissor/empresas/${e.id}`} aria-label={`Configurar ${nomeExibicao(e)}`}
                          className="flex size-8 items-center justify-center rounded-lg text-texto-2 hover:bg-superficie-2 hover:text-texto">
                          <ChevronRight className="size-4" aria-hidden />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {marcar.isPending && <p className="mt-2 flex items-center gap-2 text-xs text-texto-2"><Loader2 className="size-3.5 animate-spin" /> Salvando…</p>}
        </>
      )}
    </>
  );
}
