import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Loader2, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import {
  apenasDigitos, useAtualizarEmissor, type CanalEmissao, type CodigoMunicipalDf, type CodigoNbs, type CodigoServico, type CodigosServico, type Servico,
  type Sugestao,
} from "@/lib/emissor";
import { cn } from "@/lib/utils";
import { CamposIbsCbs } from "./CamposIbsCbs";

function useAtraso<T>(valor: T, ms = 250) {
  const [v, setV] = useState(valor);
  useEffect(() => { const t = setTimeout(() => setV(valor), ms); return () => clearTimeout(t); }, [valor, ms]);
  return v;
}

/** Busca com lista de resultados (código ou descrição). */
function BuscaCodigo<T extends { codigo: string; codigo_formatado: string; descricao: string }>({ id, rotulo, url, aoEscolher, placeholder }: {
  id: string; rotulo: string; url: string; aoEscolher: (item: T) => void; placeholder: string;
}) {
  const [q, setQ] = useState("");
  const termo = useAtraso(q.trim());
  const res = useQuery({
    queryKey: ["emissor", "codigos", url, termo],
    queryFn: () => api<T[]>(`${url}?${new URLSearchParams({ q: termo, limite: "12" })}`),
    enabled: termo.length >= 2,
  });
  return (
    <div>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
        <Input id={id} value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} className="pl-9" aria-label={rotulo} autoComplete="off" />
      </div>
      {termo.length >= 2 && (
        <div className="mt-1.5 max-h-56 overflow-y-auto rounded-xl border border-borda" role="listbox" aria-label={`Resultados: ${rotulo}`}>
          {res.isLoading && <p className="flex items-center gap-2 px-3 py-2 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" /> Buscando…</p>}
          {res.isError && <p className="px-3 py-2 text-sm text-cancelada">{(res.error as Error).message}</p>}
          {res.data?.length === 0 && <p className="px-3 py-2 text-sm text-texto-2">Nada encontrado. Tente outra palavra ou o código.</p>}
          {res.data?.map((item) => (
            <button key={item.codigo} type="button" role="option" aria-selected={false}
              onClick={() => { aoEscolher(item); setQ(""); }}
              className="flex w-full gap-3 border-b border-borda px-3 py-2 text-left text-sm last:border-0 hover:bg-superficie-2">
              <span className="shrink-0 font-num text-texto-2">{item.codigo_formatado}</span>
              <span>{item.descricao}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Escolhido({ codigo, descricao, limpar }: { codigo: string; descricao: string | null; limpar: () => void }) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-destaque/40 bg-destaque-suave/50 px-3 py-2 text-sm">
      <Check className="mt-0.5 size-4 shrink-0 text-destaque" aria-hidden />
      <span className="flex-1"><span className="font-num">{codigo}</span> · {descricao ?? "—"}</span>
      <button type="button" onClick={limpar} className="rounded p-0.5 text-texto-2 hover:text-texto" aria-label="Trocar código"><X className="size-4" /></button>
    </div>
  );
}

const VAZIO = { nome: "", descricao: "", ctribnac: "", ctribnac_formatado: "", ctribnac_descricao: null as string | null,
  cnbs: "", cnbs_formatado: "", cnbs_descricao: null as string | null, ctribmun: "", cindop: "", cclasstrib: "", ativo: true };

export function ServicoDialog({ empresaId, servico, aberto, aoFechar, aoSalvar, canal = "nacional", modelo = null, exigeIbsCbs = false }: {
  empresaId: number; servico: Servico | null; aberto: boolean; aoFechar: () => void; aoSalvar?: (s: Servico) => void;
  /** serviço novo já preenchido (códigos e descrição de uma nota) */
  modelo?: (CodigosServico & { descricao: string }) | null;
  /** issnet_df: cTribMun do DF (até 10 dígitos), cIndOp e cClassTrib são obrigatórios */
  canal?: CanalEmissao;
  /** empresa fora do Simples: cIndOp e cClassTrib obrigatórios (grupo IBS/CBS da nota) */
  exigeIbsCbs?: boolean;
}) {
  const issnet = canal === "issnet_df";
  const saoPaulo = canal === "sao_paulo";
  const ibsObrigatorio = issnet || exigeIbsCbs;
  const atualizar = useAtualizarEmissor();
  const [f, setF] = useState(VAZIO);
  useEffect(() => {
    const base = servico ?? (modelo ? {
      ...modelo, ctribnac_formatado: modelo.ctribnac_formatado ?? modelo.ctribnac, ctribnac_descricao: modelo.ctribnac_descricao ?? null,
      cnbs_formatado: modelo.cnbs_formatado ?? modelo.cnbs, cnbs_descricao: modelo.cnbs_descricao ?? null, ativo: true,
    } : null);
    if (aberto) setF(base ? { ...VAZIO, ...base, nome: (base as { nome?: string | null }).nome ?? "", ctribmun: base.ctribmun ?? "", cindop: base.cindop ?? "", cclasstrib: base.cclasstrib ?? "" } : VAZIO);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [aberto, servico]);

  const sugestoes = useQuery({
    queryKey: ["emissor", "sugestoes", f.ctribnac],
    queryFn: () => api<Sugestao[]>(`/api/emissor/codigos/sugestoes/${f.ctribnac}`),
    enabled: f.ctribnac.length === 6,
  });

  const salvar = useMutation({
    mutationFn: () => {
      const corpo = JSON.stringify({ nome: f.nome.trim() || null, descricao: f.descricao, ctribnac: f.ctribnac, cnbs: f.cnbs, ctribmun: f.ctribmun,
        cindop: f.cindop, cclasstrib: f.cclasstrib, ativo: f.ativo });
      return servico
        ? api<Servico>(`/api/emissor/servicos/${servico.id}`, { method: "PUT", body: corpo })
        : api<Servico>(`/api/emissor/empresas/${empresaId}/servicos`, { method: "POST", body: corpo });
    },
    onSuccess: (s) => { atualizar(); toast.success(servico ? "Serviço atualizado." : "Serviço cadastrado."); aoSalvar?.(s); aoFechar(); },
  });

  const escolherNbs = (s: { nbs: string; nbs_formatado: string; nbs_descricao: string | null; cindop?: string | null; cclasstrib?: string | null }) =>
    setF((a) => ({ ...a, cnbs: s.nbs, cnbs_formatado: s.nbs_formatado, cnbs_descricao: s.nbs_descricao,
      cindop: s.cindop ?? a.cindop, cclasstrib: s.cclasstrib ?? a.cclasstrib }));

  const tamMun = apenasDigitos(f.ctribmun).length;
  const valido = f.descricao.trim().length > 0 && f.ctribnac.length === 6 && f.cnbs.length === 9
    && (issnet ? tamMun >= 1 && tamMun <= 10 : saoPaulo ? tamMun === 5 : [0, 3].includes(tamMun))
    && (!ibsObrigatorio || (f.cindop.length === 6 && f.cclasstrib.length === 6));

  return (
    <Dialog open={aberto} onOpenChange={(v) => !v && aoFechar()}>
      <DialogContent largo titulo={servico ? "Editar serviço" : "Novo serviço"}
        descricao="A descrição e os códigos ficam salvos. Valor, retenções e tributos são informados em cada emissão.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (valido) salvar.mutate(); }}>
          <Campo rotulo="Nome do serviço" ajuda="Opcional. Nome curto para escolher na emissão, na API e no assistente (ex.: Exame e consulta). Não vai na nota.">
            {(p) => <Input {...p} value={f.nome} maxLength={80} placeholder="Ex.: Procedimento cirúrgico"
              onChange={(e) => setF({ ...f, nome: e.target.value })} />}
          </Campo>
          <Campo rotulo="Descrição do serviço" obrigatorio ajuda={`${f.descricao.length}/2000. Vai no campo "Discriminação" da nota.`}>
            {(p) => (
              <textarea {...p} value={f.descricao} maxLength={2000} rows={3}
                onChange={(e) => setF({ ...f, descricao: e.target.value })}
                className={estiloTexto}
                placeholder="Ex.: Honorários de serviços contábeis referentes ao mês." />
            )}
          </Campo>

          <Campo rotulo="Código de tributação nacional (item da LC 116)" obrigatorio>
            {(p) => f.ctribnac
              ? <Escolhido codigo={f.ctribnac_formatado} descricao={f.ctribnac_descricao}
                  limpar={() => setF({ ...f, ctribnac: "", ctribnac_formatado: "", ctribnac_descricao: null, cnbs: "", cnbs_formatado: "", cnbs_descricao: null, cindop: "", cclasstrib: "" })} />
              : <BuscaCodigo<CodigoServico> id={p.id} rotulo="Código de tributação nacional" url="/api/emissor/codigos/servicos"
                  placeholder="Digite o código (17.19) ou uma palavra (contabilidade)"
                  aoEscolher={(i) => setF({ ...f, ctribnac: i.codigo, ctribnac_formatado: i.codigo_formatado, ctribnac_descricao: i.descricao })} />}
          </Campo>

          {f.ctribnac && (
            <Campo rotulo="NBS (Nomenclatura Brasileira de Serviços)" obrigatorio
              ajuda={!f.cnbs && sugestoes.data && sugestoes.data.length > 0 ? "Sugestões da tabela oficial para este item (Anexo VIII):" : undefined}>
              {(p) => f.cnbs
                ? <Escolhido codigo={f.cnbs_formatado} descricao={f.cnbs_descricao}
                    limpar={() => setF({ ...f, cnbs: "", cnbs_formatado: "", cnbs_descricao: null })} />
                : (
                  <div className="space-y-2">
                    {sugestoes.data && sugestoes.data.length > 0 && (
                      <div className="flex flex-col gap-1.5">
                        {sugestoes.data.map((s) => (
                          <button key={s.nbs} type="button" onClick={() => escolherNbs(s)}
                            className="flex gap-3 rounded-xl border border-borda px-3 py-2 text-left text-sm hover:border-destaque hover:bg-destaque-suave/40">
                            <span className="shrink-0 font-num text-texto-2">{s.nbs_formatado}</span>
                            <span>{s.nbs_descricao}</span>
                          </button>
                        ))}
                      </div>
                    )}
                    <BuscaCodigo<CodigoNbs> id={p.id} rotulo="Buscar outra NBS" url="/api/emissor/codigos/nbs"
                      placeholder="Ou busque outra NBS pelo código ou descrição"
                      aoEscolher={(i) => escolherNbs({ nbs: i.codigo, nbs_formatado: i.codigo_formatado, nbs_descricao: i.descricao })} />
                  </div>
                )}
            </Campo>
          )}

          {issnet && f.ctribnac && (
            <CodigoMunicipalDf ctribnac={f.ctribnac} valor={f.ctribmun} aoMudar={(v) => setF({ ...f, ctribmun: v })} />
          )}
          {saoPaulo && (
            <Campo rotulo="Código do serviço na Prefeitura de São Paulo" obrigatorio className="max-w-xs"
              ajuda="Os 5 dígitos da tabela de serviços da Prefeitura (ex.: 02919). Tem que estar no cadastro da empresa na Prefeitura; a alíquota vem desse código.">
              {(p) => <Input {...p} value={f.ctribmun} inputMode="numeric" maxLength={5}
                onChange={(e) => setF({ ...f, ctribmun: apenasDigitos(e.target.value) })} placeholder="Ex.: 02919" />}
            </Campo>
          )}
          {!issnet && !saoPaulo && (
            <Campo rotulo="Código municipal" ajuda="Complementar, se o município usar (3 dígitos)." className="max-w-xs">
              {(p) => <Input {...p} value={f.ctribmun} inputMode="numeric" maxLength={3}
                onChange={(e) => setF({ ...f, ctribmun: apenasDigitos(e.target.value) })} placeholder="Opcional" />}
            </Campo>
          )}
          <CamposIbsCbs ctribnac={f.ctribnac} cnbs={f.cnbs} cindop={f.cindop} cclasstrib={f.cclasstrib} obrigatorio={ibsObrigatorio}
            aoMudar={(c) => setF((a) => ({ ...a, ...c }))} />
          {saoPaulo && <Aviso tom="info">Na Prefeitura de São Paulo, o código do serviço, a NBS e o grupo IBS/CBS (cIndOp e cClassTrib) vão em toda nota.</Aviso>}
          {exigeIbsCbs && !issnet && !saoPaulo && <Aviso tom="info">Empresa fora do Simples: a nota leva o grupo IBS/CBS com esses códigos. Os valores de IBS e CBS (em 2026, CBS 0,9% e IBS 0,1%, só informativos) são calculados pela Sefin na autorização.</Aviso>}
          {issnet && <Aviso tom="info">No ISSNet do DF, o código municipal e o grupo IBS/CBS (cIndOp e cClassTrib) são obrigatórios. A alíquota do ISS vem do cadastro da empresa no ISSNet.</Aviso>}

          {servico && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-destaque" checked={f.ativo} onChange={(e) => setF({ ...f, ativo: e.target.checked })} />
              Serviço ativo (aparece na emissão)
            </label>
          )}

          {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
          <div className={cn("flex justify-end gap-2 pt-1")}>
            <Button type="button" variante="fantasma" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={!valido || salvar.isPending}>
              {salvar.isPending && <Loader2 className="animate-spin" />} {servico ? "Salvar" : "Cadastrar serviço"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** cTribMun do DF: os códigos ligados ao item nacional (planilha de correlação do ISSNet) ou outro de até 10 dígitos. */
function CodigoMunicipalDf({ ctribnac, valor, aoMudar }: { ctribnac: string; valor: string; aoMudar: (v: string) => void }) {
  const lista = useQuery({
    queryKey: ["emissor", "ctribmun-df", ctribnac],
    queryFn: () => api<CodigoMunicipalDf[]>(`/api/emissor/codigos/ctribmun-df?${new URLSearchParams({ ctribnac })}`),
  });
  return (
    <Campo rotulo="Código de tributação municipal do DF (cTribMun)" obrigatorio
      ajuda="Da tabela de correlação do ISSNet do DF. Se a atividade do cadastro da empresa no ISSNet tiver outro código, digite-o (até 10 dígitos).">
      {(p) => (
        <div className="space-y-2">
          {lista.isLoading && <p className="flex items-center gap-2 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" /> Carregando os códigos do DF…</p>}
          {lista.isError && <Aviso tom="erro">{(lista.error as Error).message}</Aviso>}
          {lista.data?.length === 0 && <p className="text-sm text-texto-2">Nenhum código do DF ligado a este item na tabela de correlação. Digite o código abaixo.</p>}
          {lista.data && lista.data.length > 0 && (
            <div className="flex flex-col gap-1.5" role="radiogroup" aria-label="Códigos do DF para este item">
              {lista.data.map((c) => {
                const marcado = valor === c.codigo;
                return (
                  <button key={c.codigo} type="button" role="radio" aria-checked={marcado} onClick={() => aoMudar(c.codigo)}
                    className={cn("flex gap-3 rounded-xl border px-3 py-2 text-left text-sm",
                      marcado ? "border-destaque bg-destaque-suave" : "border-borda hover:border-destaque hover:bg-destaque-suave/40")}>
                    <span className="shrink-0 font-num text-texto-2">{c.codigo}</span>
                    <span className="flex-1">{c.descricao}</span>
                    {c.aliquota && <span className="shrink-0 text-texto-2">{c.aliquota.replace(".", ",")}%</span>}
                  </button>
                );
              })}
            </div>
          )}
          <Input {...p} value={valor} inputMode="numeric" maxLength={10} placeholder="Código (até 10 dígitos)"
            onChange={(e) => aoMudar(apenasDigitos(e.target.value))} />
        </div>
      )}
    </Campo>
  );
}
