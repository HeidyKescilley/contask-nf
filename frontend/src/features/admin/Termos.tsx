import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, FileCheck2, FilePen, FileText, Loader2, Plus, Send, Trash2, Users } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { TextoTermos, dataHora, type VersaoTermos } from "@/features/termos/Termos";
import { api } from "@/lib/api";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";
import { cn } from "@/lib/utils";

interface VersaoAdm extends VersaoTermos {
  criado_em: string;
  aceites: number;
  usuarios: number;
  vigente: boolean;
  campos_pendentes: string[];
}
interface Resposta { versoes: VersaoAdm[]; modelo: { titulo: string; resumo: string; termos: string; contrato: string } }
interface Aceite { id: number; nome: string; email: string; escritorio: string | null; aceito_em: string; ip: string | null; origem: string }
interface Form { titulo: string; resumo: string; termos: string; contrato: string }

const CHAVE = ["admin", "termos"];

/** Versões dos Termos de Uso e do contrato: rascunho, publicação e aceite de cada usuário. */
export function TermosAdmin() {
  const sessao = useSessaoAdmin();
  const qc = useQueryClient();
  const lista = useQuery({ queryKey: CHAVE, queryFn: () => api<Resposta>("/api/admin/termos"), enabled: !!sessao.data?.usuario });
  const [editando, setEditando] = useState<{ id: number | null; form: Form } | null>(null);
  const [vendo, setVendo] = useState<VersaoAdm | null>(null);
  const [aceitesDe, setAceitesDe] = useState<VersaoAdm | null>(null);

  const publicar = useMutation({
    mutationFn: (v: VersaoAdm) => api<VersaoAdm>(`/api/admin/termos/${v.id}/publicar`, { method: "POST" }),
    onSuccess: (v) => { qc.invalidateQueries({ queryKey: CHAVE }); qc.invalidateQueries({ queryKey: ["admin", "escritorios"] }); toast.success(`Versão ${v.numero} publicada: cada usuário vai aceitar no próximo acesso.`); },
    onError: (e) => toast.error((e as Error).message),
  });
  const apagar = useMutation({
    mutationFn: (v: VersaoAdm) => api(`/api/admin/termos/${v.id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: CHAVE }); toast.success("Rascunho apagado."); },
    onError: (e) => toast.error((e as Error).message),
  });

  const versoes = lista.data?.versoes ?? [];
  const rascunho = versoes.find((v) => !v.publicado_em);
  const novo = () => lista.data && setEditando({ id: null, form: { ...lista.data.modelo } });

  return (
    <>
      <Cabecalho titulo="Termos e contrato"
        descricao="Publique a versão dos Termos de Uso e do contrato. Depois de publicada, cada usuário só volta a usar o sistema depois de aceitar; contas novas aceitam no cadastro."
        acoes={!rascunho && lista.data ? <Button variante="primario" onClick={novo}><Plus /> Nova versão</Button> : undefined} />
      {lista.isLoading && <Esqueleto className="h-64 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data && versoes.length === 0 && (
        <EstadoVazio icone={FileText} titulo="Nenhuma versão publicada"
          acao={<Button variante="primario" onClick={novo}><Plus /> Criar a primeira versão</Button>}>
          Enquanto não houver versão publicada, ninguém precisa aceitar nada. A primeira versão começa com os rascunhos
          de docs/juridico: preencha os campos entre colchetes antes de publicar.
        </EstadoVazio>
      )}
      {versoes.length > 0 && (
        <ul className="space-y-3">
          {versoes.map((v) => {
            const pct = v.usuarios ? Math.round((v.aceites / v.usuarios) * 100) : 0;
            return (
              <li key={v.id} className={cn("rounded-xl border bg-superficie p-4", v.vigente ? "border-destaque/40" : "border-borda")}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-medium">Versão {v.numero} · {v.titulo}</h2>
                      {v.vigente && <Selo tom="ok" icone={FileCheck2}>Vigente</Selo>}
                      {!v.publicado_em && <Selo tom="alerta" icone={FilePen}>Rascunho</Selo>}
                      {v.publicado_em && !v.vigente && <Selo tom="neutro" icone={FileText}>Substituída</Selo>}
                    </div>
                    <p className="mt-1 text-xs text-texto-2">
                      {v.publicado_em ? `Publicada em ${dataHora(v.publicado_em)}` : `Criada em ${dataHora(v.criado_em)}`}
                      {v.hash && <> · hash <span className="font-mono">{v.hash.slice(0, 12)}</span></>}
                    </p>
                    {v.resumo && <p className="mt-1 text-sm text-texto-2">{v.resumo}</p>}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    <Button tamanho="pequeno" variante="fantasma" onClick={() => setVendo(v)}><Eye /> Ler</Button>
                    {v.publicado_em && <Button tamanho="pequeno" variante="fantasma" onClick={() => setAceitesDe(v)}><Users /> Aceites</Button>}
                    {!v.publicado_em && (
                      <>
                        <Button tamanho="pequeno" variante="fantasma" onClick={() => setEditando({ id: v.id, form: { titulo: v.titulo, resumo: v.resumo ?? "", termos: v.termos, contrato: v.contrato } })}><FilePen /> Editar</Button>
                        <Button tamanho="pequeno" variante="fantasma" className="text-cancelada" disabled={apagar.isPending}
                          onClick={() => { void confirmar({ titulo: "Apagar o rascunho?", mensagem: "O texto deste rascunho será apagado.", acao: "Apagar", perigo: true }).then((s) => s && apagar.mutate(v)); }}>
                          <Trash2 /> Apagar
                        </Button>
                        <Button tamanho="pequeno" variante="primario" disabled={publicar.isPending || v.campos_pendentes.length > 0}
                          onClick={() => { void confirmar({ titulo: `Publicar a versão ${v.numero}?`, mensagem: `Os ${v.usuarios} usuários do sistema vão precisar aceitar para continuar usando. Versão publicada não pode ser editada.`, acao: "Publicar" }).then((s) => s && publicar.mutate(v)); }}>
                          {publicar.isPending ? <Loader2 className="animate-spin" /> : <Send />} Publicar
                        </Button>
                      </>
                    )}
                  </div>
                </div>
                {!v.publicado_em && v.campos_pendentes.length > 0 && (
                  <div className="mt-3"><Aviso tom="alerta">
                    Preencha antes de publicar: {v.campos_pendentes.slice(0, 10).join(", ")}{v.campos_pendentes.length > 10 ? " e outros" : ""}.
                  </Aviso></div>
                )}
                {v.publicado_em && (
                  <div className="mt-3">
                    <div className="flex justify-between text-xs text-texto-2">
                      <span>Aceite dos usuários ativos</span>
                      <span className="font-num">{v.aceites} de {v.usuarios} ({pct}%)</span>
                    </div>
                    <div className="mt-1 h-2 overflow-hidden rounded-full bg-superficie-2" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
                      <div className="h-full rounded-full bg-destaque" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <EditarVersao dados={editando} aoFechar={() => setEditando(null)} />
      <Dialog open={!!vendo} onOpenChange={(a) => !a && setVendo(null)}>
        {vendo && (
          <DialogContent titulo={`Versão ${vendo.numero} · ${vendo.titulo}`} largo>
            <TextoTermos versao={vendo} altura="max-h-[65vh]" />
          </DialogContent>
        )}
      </Dialog>
      <Aceites versao={aceitesDe} aoFechar={() => setAceitesDe(null)} />
    </>
  );
}

function EditarVersao({ dados, aoFechar }: { dados: { id: number | null; form: Form } | null; aoFechar: () => void }) {
  return (
    <Dialog open={!!dados} onOpenChange={(a) => !a && aoFechar()}>
      {dados && <FormVersao key={dados.id ?? "nova"} id={dados.id} inicial={dados.form} aoFechar={aoFechar} />}
    </Dialog>
  );
}

function FormVersao({ id, inicial, aoFechar }: { id: number | null; inicial: Form; aoFechar: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<Form>(inicial);
  const salvar = useMutation({
    mutationFn: () => api(id ? `/api/admin/termos/${id}` : "/api/admin/termos", { method: id ? "PUT" : "POST", body: JSON.stringify(f) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: CHAVE }); toast.success("Rascunho salvo."); aoFechar(); },
  });
  const campo = (k: keyof Form) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <DialogContent titulo={id ? "Editar rascunho" : "Nova versão (rascunho)"} descricao="Texto em Markdown: ## título, - lista, **negrito**. Nada muda para os clientes até publicar." largo>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
        {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
        <Campo rotulo="Título">{(p) => <Input {...p} value={f.titulo} onChange={campo("titulo")} required />}</Campo>
        <Campo rotulo="O que mudou" ajuda="Aparece no topo da tela de aceite. Opcional na primeira versão.">
          {(p) => <textarea {...p} className={estiloTexto} rows={2} value={f.resumo} onChange={campo("resumo")} />}
        </Campo>
        <Campo rotulo="Termos de Uso">{(p) => <textarea {...p} className={cn(estiloTexto, "font-mono text-xs")} rows={12} value={f.termos} onChange={campo("termos")} required />}</Campo>
        <Campo rotulo="Contrato">{(p) => <textarea {...p} className={cn(estiloTexto, "font-mono text-xs")} rows={12} value={f.contrato} onChange={campo("contrato")} required />}</Campo>
        <div className="flex justify-end gap-2">
          <Button type="button" variante="fantasma" onClick={aoFechar}>Cancelar</Button>
          <Button type="submit" variante="primario" disabled={salvar.isPending}>{salvar.isPending ? <Loader2 className="animate-spin" /> : <FilePen />} Salvar rascunho</Button>
        </div>
      </form>
    </DialogContent>
  );
}

function Aceites({ versao, aoFechar }: { versao: VersaoAdm | null; aoFechar: () => void }) {
  const q = useQuery({ queryKey: [...CHAVE, "aceites", versao?.id], queryFn: () => api<Aceite[]>(`/api/admin/termos/${versao!.id}/aceites`), enabled: !!versao });
  return (
    <Dialog open={!!versao} onOpenChange={(a) => !a && aoFechar()}>
      {versao && (
        <DialogContent titulo={`Aceites da versão ${versao.numero}`} descricao={`${versao.aceites} de ${versao.usuarios} usuários ativos. Quem falta aparece em Clientes, com o selo "Termos pendentes".`} largo>
          {q.isLoading && <Esqueleto className="h-40 w-full" />}
          {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
          {q.data?.length === 0 && <EstadoVazio icone={Users} titulo="Ninguém aceitou ainda">Cada usuário aceita no próximo acesso ao sistema.</EstadoVazio>}
          {!!q.data?.length && (
            <div className="overflow-x-auto rounded-lg border border-borda">
              <table className="w-full min-w-[560px] text-sm">
                <thead className="bg-superficie-2/60 text-left text-xs text-texto-2">
                  <tr><th className="px-3 py-2 font-medium">Usuário</th><th className="px-3 py-2 font-medium">Escritório</th><th className="px-3 py-2 font-medium">Aceito em</th><th className="px-3 py-2 font-medium">IP</th></tr>
                </thead>
                <tbody>
                  {q.data.map((a) => (
                    <tr key={a.id} className="border-t border-borda align-top">
                      <td className="px-3 py-2"><div className="font-medium">{a.nome || a.email}</div><div className="text-xs text-texto-2">{a.email}</div></td>
                      <td className="px-3 py-2">{a.escritorio ?? "—"}</td>
                      <td className="px-3 py-2 font-num">{dataHora(a.aceito_em)}<div className="text-xs text-texto-2">{a.origem === "cadastro" ? "no cadastro" : "no sistema"}</div></td>
                      <td className="px-3 py-2 font-mono text-xs">{a.ip ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </DialogContent>
      )}
    </Dialog>
  );
}
