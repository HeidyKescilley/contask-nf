import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, Building2, CheckCircle2, Clock, CopyPlus, Download, FilePen, FileText, MoreHorizontal, Pencil, Plus, Search, Trash2, XCircle } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { EstadoErro, EstadoVazio, Esqueleto, Cabecalho } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Campo, Input, Select, Aviso, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api } from "@/lib/api";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import {
  nomeModelo, prefixoApi, rotaTela, useAtualizarMercadoria, useEmpresasMercadoria,
  type ListaNotasMercadoria, type ModeloMercadoria, type NotaMercadoria,
} from "@/lib/emissorMercadoria";
import { formatarData, formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasMercadoria } from "./Abas";

function mesAtual() {
  const h = new Date();
  const a = h.getFullYear(), m = h.getMonth();
  const inicio = `${a}-${String(m + 1).padStart(2, "0")}-01`;
  const fim = new Date(a, m + 1, 0);
  return { inicio, fim: `${fim.getFullYear()}-${String(fim.getMonth() + 1).padStart(2, "0")}-${String(fim.getDate()).padStart(2, "0")}` };
}

function SeloSituacao({ situacao }: { situacao: string }) {
  if (situacao === "autorizada") return <Selo tom="ok" icone={CheckCircle2}>Autorizada</Selo>;
  if (situacao === "cancelada") return <Selo tom="erro" icone={XCircle}>Cancelada</Selo>;
  if (situacao === "rejeitada") return <Selo tom="alerta" icone={AlertTriangle}>Rejeitada</Selo>;
  if (situacao === "rascunho") return <Selo tom="neutro" icone={FilePen}>Rascunho</Selo>;
  return <Selo tom="destaque" icone={Clock}>{situacao === "pendente" ? "Pendente" : "Enviando"}</Selo>;
}

export function NotasMercadoria({ modelo }: { modelo: ModeloMercadoria }) {
  const nome = nomeModelo(modelo);
  const base = rotaTela(modelo);
  const apiBase = prefixoApi(modelo);
  const { empresa: selecionada, carregando } = useEmpresaSelecionada();
  const empresas = useEmpresasMercadoria(modelo);
  const empresa = (empresas.data ?? []).find((e) => e.id === selecionada?.id) ?? null;
  const [params, setParams] = useSearchParams();
  const padrao = mesAtual();
  const inicio = params.get("inicio") ?? padrao.inicio;
  const fim = params.get("fim") ?? padrao.fim;
  const q = params.get("q") ?? "";
  const numero = params.get("numero") ?? "";
  const situacao = params.get("situacao") ?? "";
  const definir = (valores: Record<string, string>) => setParams((p) => {
    const n = new URLSearchParams(p);
    for (const [k, v] of Object.entries(valores)) { if (v) n.set(k, v); else n.delete(k); }
    return n;
  }, { replace: true });
  const notas = useQueryNotas(modelo, empresa?.pronta ? empresa.id : null, { inicio, fim, q, numero, situacao });
  const [cancelando, setCancelando] = useState<NotaMercadoria | null>(null);
  const atualizar = useAtualizarMercadoria();
  const consultar = useMutation({
    mutationFn: (id: number) => api<NotaMercadoria>(`${apiBase}/notas/${id}/consulta`, { method: "POST" }),
    onSuccess: (n) => { atualizar(); toast.success(`${nome} nº ${n.numero}: ${n.situacao}.`); },
    onError: (e) => toast.error((e as Error).message),
  });
  const apagar = useMutation({
    mutationFn: (id: number) => api(`${apiBase}/notas/${id}`, { method: "DELETE" }),
    onSuccess: () => { atualizar(); toast.success("Rascunho apagado."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const comEmpresa = (rota: string) => `${rota}${rota.includes("?") ? "&" : "?"}empresa=${empresa?.id ?? selecionada?.id ?? ""}`;

  return (
    <>
      <Cabecalho titulo={`Emissor de ${nome}`}
        descricao={empresa ? `Notas de ${nomeExibicao(empresa)}: ${modelo === 65 ? "vendas ao consumidor, modelo 65." : "mercadorias, modelo 55."}` : `Notas de ${nome} emitidas pelo Contask.`}
        acoes={empresa?.pronta && <Button variante="primario" asChild><Link to={comEmpresa(`${base}/emitir`)}><Plus /> Emitir nota</Link></Button>} />
      <AbasMercadoria modelo={modelo} />
      {(carregando || empresas.isLoading) && <Esqueleto className="h-64 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {!carregando && empresas.data && !selecionada && <EstadoSemEmpresa icone={Building2} />}
      {empresa && !empresa.emite && (
        <EstadoVazio icone={Building2} titulo={`${nomeExibicao(empresa)} está desligada no emissor de ${nome}`}
          acao={<Button variante="primario" asChild><Link to={comEmpresa(`${base}/empresas/${empresa.id}`)}>Ligar e configurar</Link></Button>}>
          Ligue a emissão e confira a inscrição estadual, o endereço e o certificado próprio da empresa.
        </EstadoVazio>
      )}
      {empresa?.emite && !empresa.pronta && (
        <EstadoVazio icone={Building2} titulo={`${nomeExibicao(empresa)} ainda não está pronta para emitir ${nome}`}
          acao={<Button variante="primario" asChild><Link to={comEmpresa(`${base}/empresas/${empresa.id}`)}>Completar cadastro</Link></Button>}>
          {empresa.pendencias.join(" ")}
        </EstadoVazio>
      )}
      {empresa?.pronta && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-borda bg-superficie p-3 shadow-1 sm:p-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Campo rotulo="De">{(p) => <Input {...p} type="date" value={inicio} onChange={(e) => definir({ inicio: e.target.value })} />}</Campo>
              <Campo rotulo="Até">{(p) => <Input {...p} type="date" value={fim} onChange={(e) => definir({ fim: e.target.value })} />}</Campo>
              <Campo rotulo={modelo === 65 ? "Consumidor ou item" : "Destinatário ou item"} className="col-span-2">
                {(p) => <Input {...p} value={q} placeholder="Nome, CNPJ/CPF ou parte da descrição" onChange={(e) => definir({ q: e.target.value })} />}
              </Campo>
              <Campo rotulo="Número">{(p) => <Input {...p} value={numero} placeholder={nome} onChange={(e) => definir({ numero: e.target.value })} />}</Campo>
              <Campo rotulo="Situação">
                {(p) => (
                  <Select {...p} value={situacao} onChange={(e) => definir({ situacao: e.target.value })}>
                    <option value="">Todas</option>
                    <option value="autorizada">Autorizada</option>
                    <option value="cancelada">Cancelada</option>
                    <option value="rejeitada">Rejeitada</option>
                    <option value="rascunho">Rascunho</option>
                    <option value="pendente">Pendente</option>
                  </Select>
                )}
              </Campo>
            </div>
          </div>
          {notas.isLoading && <Esqueleto className="h-40 w-full" />}
          {notas.isError && <EstadoErro mensagem={(notas.error as Error).message} tentarDeNovo={() => notas.refetch()} />}
          {notas.data && notas.data.total === 0 && (
            <EstadoVazio icone={Search} titulo={`Nenhuma ${nome} neste período`}>Quando emitir, as notas aparecem aqui.</EstadoVazio>
          )}
          {notas.data && notas.data.total > 0 && (
            <>
              <p className="text-sm text-texto-2">{notas.data.total} nota{notas.data.total === 1 ? "" : "s"} no período · {notas.data.totais.autorizadas} autorizada{notas.data.totais.autorizadas === 1 ? "" : "s"}: <strong className="font-num text-texto">{moeda(notas.data.totais.valor_autorizado)}</strong></p>
              <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1">
                <table className="w-full text-sm">
                  <thead className="bg-superficie-2 text-left text-xs text-texto-2">
                    <tr>
                      <th className="px-3 py-2.5 font-medium">{nome}</th>
                      <th className="px-3 py-2.5 font-medium">Emissão</th>
                      <th className="px-3 py-2.5 font-medium">{modelo === 65 ? "Consumidor" : "Destinatário"}</th>
                      <th className="px-3 py-2.5 text-right font-medium">Valor</th>
                      <th className="px-3 py-2.5 font-medium">Situação</th>
                      <th className="px-3 py-2.5"><span className="sr-only">Ações</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {notas.data.dados.map((n) => (
                      <tr key={n.id} className="border-t border-borda">
                        <td className="px-3 py-2.5">{n.situacao === "rascunho" ? <div className="font-medium text-texto-2">Sem número</div> : <><div className="font-medium">nº {n.numero}</div><div className="text-xs text-texto-2">Série {n.serie}</div></>}</td>
                        <td className="px-3 py-2.5 font-num">{formatarData(n.criado_em)}</td>
                        <td className="px-3 py-2.5">
                          <div>{n.destinatario?.nome || (modelo === 65 ? "Consumidor não identificado" : "—")}</div>
                          {n.destinatario?.documento && <div className="text-xs text-texto-2">{formatarDoc(n.destinatario.documento)}</div>}
                        </td>
                        <td className="px-3 py-2.5 text-right font-num">{moeda(n.valor)}</td>
                        <td className="px-3 py-2.5"><SeloSituacao situacao={n.situacao} /></td>
                        <td className="px-3 py-2.5 text-right">
                          <DropdownMenu>
                            <DropdownMenuTrigger asChild><Button tamanho="icone" variante="fantasma" aria-label={n.situacao === "rascunho" ? `Ações do rascunho de ${nome}` : `Ações da ${nome} nº ${n.numero}`}><MoreHorizontal /></Button></DropdownMenuTrigger>
                            <DropdownMenuContent align="end">
                              {n.situacao === "autorizada" && <DropdownMenuItem asChild><a href={n.links.xml}><Download /> Baixar XML</a></DropdownMenuItem>}
                              {["autorizada", "cancelada"].includes(n.situacao) && n.links.danfe && <DropdownMenuItem asChild><a href={n.links.danfe} target="_blank" rel="noreferrer"><FileText /> Ver DANFE</a></DropdownMenuItem>}
                              {(n.situacao === "pendente" || n.situacao === "enviando") && <DropdownMenuItem onSelect={() => consultar.mutate(n.id)}>Consultar na SEFAZ</DropdownMenuItem>}
                              {n.situacao === "autorizada" && <DropdownMenuItem onSelect={() => setCancelando(n)}>Cancelar</DropdownMenuItem>}
                              {(n.situacao === "rascunho" || n.situacao === "rejeitada") && (
                                <DropdownMenuItem asChild><Link to={comEmpresa(`${base}/emitir?nota=${n.id}`)}><Pencil /> {n.situacao === "rascunho" ? "Continuar e emitir" : "Corrigir e emitir de novo"}</Link></DropdownMenuItem>
                              )}
                              {["autorizada", "cancelada", "denegada"].includes(n.situacao) && (
                                <DropdownMenuItem asChild><Link to={comEmpresa(`${base}/emitir?copiar=${n.id}`)}><CopyPlus /> Duplicar</Link></DropdownMenuItem>
                              )}
                              {n.situacao === "rascunho" && <DropdownMenuItem onSelect={() => apagar.mutate(n.id)}><Trash2 /> Apagar rascunho</DropdownMenuItem>}
                              {n.situacao === "rejeitada" && n.mensagem && <DropdownMenuItem disabled>{n.c_stat} {n.mensagem}</DropdownMenuItem>}
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}
      <CancelarDialog modelo={modelo} nota={cancelando} aoFechar={() => setCancelando(null)} />
    </>
  );
}

function useQueryNotas(modelo: ModeloMercadoria, empresaId: number | null, f: { inicio: string; fim: string; q: string; numero: string; situacao: string }) {
  const busca = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v) busca.set(k, v);
  return useQueryLista(modelo, empresaId, busca.toString());
}

function useQueryLista(modelo: ModeloMercadoria, empresaId: number | null, busca: string) {
  return useQuery({
    queryKey: ["emissor-mercadoria", modelo, "notas", empresaId, busca],
    queryFn: () => api<ListaNotasMercadoria>(`${prefixoApi(modelo)}/empresas/${empresaId}/notas?${busca}`),
    enabled: !!empresaId,
  });
}

function CancelarDialog({ modelo, nota, aoFechar }: { modelo: ModeloMercadoria; nota: NotaMercadoria | null; aoFechar: () => void }) {
  const [just, setJust] = useState("");
  const atualizar = useAtualizarMercadoria();
  const nome = nomeModelo(modelo);
  const cancelar = useMutation({
    mutationFn: () => api<NotaMercadoria>(`${prefixoApi(modelo)}/notas/${nota!.id}/cancelamento`, {
      method: "POST", body: JSON.stringify({ justificativa: just.trim() }),
    }),
    onSuccess: (n) => { atualizar(); toast.success(`${nome} nº ${n.numero} cancelada.`); fechar(); },
  });
  const fechar = () => { setJust(""); cancelar.reset(); aoFechar(); };
  const tam = just.trim().length;
  return (
    <Dialog open={!!nota} onOpenChange={(v) => !v && !cancelar.isPending && fechar()}>
      <DialogContent titulo={`Cancelar a ${nome} nº ${nota?.numero ?? ""}`}
        descricao="A SEFAZ exige uma justificativa de 15 a 255 caracteres. O cancelamento não pode ser desfeito.">
        <form className="space-y-4" onSubmit={(ev) => { ev.preventDefault(); if (tam >= 15) cancelar.mutate(); }}>
          <Campo rotulo="Justificativa" obrigatorio ajuda={tam < 15 ? `Mínimo de 15 caracteres: faltam ${15 - tam}.` : `${tam}/255 caracteres.`}>
            {(p) => <textarea {...p} rows={3} maxLength={255} value={just} onChange={(e) => setJust(e.target.value)} className={estiloTexto} />}
          </Campo>
          {cancelar.isError && <Aviso tom="erro">{(cancelar.error as Error).message}</Aviso>}
          <div className="flex justify-end gap-2">
            <Button type="button" onClick={fechar}>Voltar</Button>
            <Button type="submit" variante="primario" disabled={tam < 15 || cancelar.isPending}>Cancelar nota</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
