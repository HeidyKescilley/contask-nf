import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ListPlus, Loader2, Pause, Play, Trash2, Upload, Users } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { pedir, type Lista } from "./tipos";

const CHAVE = ["admin", "atendimento", "listas"];
const SIT: Record<string, string> = { pendente: "a enviar", na_fila: "na fila", enviado: "enviados", ignorado: "pulados", erro: "com erro" };

export function Listas() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: CHAVE, queryFn: () => pedir<{ listas: Lista[] }>("/listas") });
  const [editar, setEditar] = useState<Lista | "nova" | null>(null);
  const [importar, setImportar] = useState<Lista | null>(null);
  const atualizar = () => qc.invalidateQueries({ queryKey: CHAVE });
  const alternar = useMutation({
    mutationFn: (l: Lista) => pedir(`/listas/${l.id}`, "PUT", { ...l, ativa: !l.ativa }),
    onSuccess: atualizar, onError: (e) => toast.error((e as Error).message),
  });
  const apagar = useMutation({
    mutationFn: (l: Lista) => pedir(`/listas/${l.id}`, "DELETE"),
    onSuccess: () => { toast.success("Lista apagada."); atualizar(); }, onError: (e) => toast.error((e as Error).message),
  });
  const lista = q.data?.listas ?? [];
  return (
    <div className="space-y-4">
      <Aviso tom="info">
        A prospecção manda <b>primeiras mensagens</b> para as listas ativas, todo dia, dentro do limite diário e do horário configurados em <b>Luiza e IA</b>.
        Cada mensagem leva a opção de responder SAIR. Use só contatos que podem ser procurados pela empresa: envio em massa para quem não conhece o Contask pode fazer o WhatsApp bloquear o número.
      </Aviso>
      <div className="flex justify-end"><Button variante="primario" onClick={() => setEditar("nova")}><ListPlus /> Nova lista</Button></div>
      {q.isLoading ? <Esqueleto className="h-40" /> : q.isError ? <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />
        : lista.length === 0 ? <EstadoVazio icone={Users} titulo="Nenhuma lista">Crie uma lista, cole os contatos (nome; telefone; empresa) e ative quando quiser começar.</EstadoVazio>
        : (
          <ul className="grid gap-3 lg:grid-cols-2">{lista.map((l) => (
            <li key={l.id} className="flex flex-col gap-3 rounded-2xl border border-borda bg-superficie p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="truncate font-medium">{l.nome}</h3>
                  <p className="text-xs text-texto-2">{l.total} contatos{Object.entries(l.por_situacao).map(([k, v]) => ` · ${v} ${SIT[k] ?? k}`).join("")}</p>
                </div>
                {l.ativa ? <Selo tom="ok" icone={Play}>Ativa</Selo> : <Selo tom="neutro" icone={Pause}>Pausada</Selo>}
              </div>
              {l.objetivo && <p className="line-clamp-3 text-sm text-texto-2">{l.objetivo}</p>}
              <div className="mt-auto flex flex-wrap gap-2">
                <Button tamanho="pequeno" onClick={() => setImportar(l)}><Upload /> Adicionar contatos</Button>
                <Button tamanho="pequeno" onClick={() => setEditar(l)}>Editar</Button>
                <Button tamanho="pequeno" variante={l.ativa ? "secundario" : "primario"} onClick={() => alternar.mutate(l)} disabled={alternar.isPending}>
                  {l.ativa ? <><Pause /> Pausar</> : <><Play /> Ativar</>}</Button>
                <Button tamanho="pequeno" variante="fantasma" aria-label={`Apagar ${l.nome}`} onClick={async () => {
                  if (await confirmar({ titulo: "Apagar a lista?", mensagem: "As mensagens dela que ainda estão na fila são canceladas. Os contatos e as conversas continuam.", acao: "Apagar", perigo: true })) apagar.mutate(l);
                }}><Trash2 /></Button>
              </div>
            </li>))}</ul>
        )}
      {editar && <EditarLista lista={editar === "nova" ? null : editar} fechar={() => setEditar(null)} aoSalvar={atualizar} />}
      {importar && <ImportarContatos lista={importar} fechar={() => setImportar(null)} aoSalvar={atualizar} />}
    </div>
  );
}

function EditarLista({ lista, fechar, aoSalvar }: { lista: Lista | null; fechar: () => void; aoSalvar: () => void }) {
  const [f, setF] = useState({ nome: lista?.nome ?? "", objetivo: lista?.objetivo ?? "", mensagem_base: lista?.mensagem_base ?? "",
    personalizar: lista?.personalizar ?? true, ativa: lista?.ativa ?? false });
  const salvar = useMutation({
    mutationFn: () => lista ? pedir(`/listas/${lista.id}`, "PUT", f) : pedir("/listas", "POST", f),
    onSuccess: () => { toast.success("Lista salva."); aoSalvar(); fechar(); }, onError: (e) => toast.error((e as Error).message),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo={lista ? "Editar lista" : "Nova lista"} descricao="O objetivo orienta a IA a escrever a primeira mensagem de cada contato.">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
          <Campo rotulo="Nome" obrigatorio>{(p) => <Input {...p} value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} maxLength={120} required />}</Campo>
          <Campo rotulo="Objetivo da campanha" ajuda="Para quem é e o que oferecer. Ex.: escritórios contábeis do DF que ainda baixam notas no portal; oferecer o teste grátis.">
            {(p) => <textarea {...p} className={estiloTexto} value={f.objetivo} onChange={(e) => setF({ ...f, objetivo: e.target.value })} maxLength={4000} />}</Campo>
          <Campo rotulo="Mensagem base" ajuda="Use {nome} e {empresa}. Sem personalização, sai exatamente assim.">
            {(p) => <textarea {...p} className={estiloTexto} value={f.mensagem_base} onChange={(e) => setF({ ...f, mensagem_base: e.target.value })} maxLength={2000} />}</Campo>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-destaque" checked={f.personalizar} onChange={(e) => setF({ ...f, personalizar: e.target.checked })} />A IA adapta a mensagem a cada contato</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-destaque" checked={f.ativa} onChange={(e) => setF({ ...f, ativa: e.target.checked })} />Lista ativa (entra na prospecção diária)</label>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variante="fantasma" onClick={fechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={salvar.isPending || f.nome.trim().length < 2}>{salvar.isPending && <Loader2 className="animate-spin" />}Salvar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ImportarContatos({ lista, fechar, aoSalvar }: { lista: Lista; fechar: () => void; aoSalvar: () => void }) {
  const [texto, setTexto] = useState("");
  const lerArquivo = async (arq: File | undefined) => { if (arq) setTexto(await arq.text()); };
  const enviar = useMutation({
    mutationFn: () => pedir<{ novos: number; repetidos: number; invalidos: number }>(`/listas/${lista.id}/contatos`, "POST", { texto }),
    onSuccess: (r) => { toast.success(`${r.novos} contatos novos · ${r.repetidos} já estavam · ${r.invalidos} sem telefone válido.`); aoSalvar(); fechar(); },
    onError: (e) => toast.error((e as Error).message),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo={`Adicionar contatos em ${lista.nome}`} descricao="Uma pessoa por linha: nome; telefone; empresa. Também aceita CSV exportado da planilha.">
        <div className="space-y-3">
          <textarea className={estiloTexto + " min-h-48 font-mono text-xs"} value={texto} onChange={(e) => setTexto(e.target.value)}
            placeholder={"Ana Souza; (61) 99999-0000; Contábil Exemplo\nBruno Lima; 61988880000"} aria-label="Contatos" />
          <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-primaria hover:underline">
            <Upload className="size-4" aria-hidden /> Escolher arquivo CSV ou TXT
            <input type="file" accept=".csv,.txt,text/csv,text/plain" className="sr-only" onChange={(e) => lerArquivo(e.target.files?.[0])} />
          </label>
          <div className="flex justify-end gap-2">
            <Button variante="fantasma" onClick={fechar}>Cancelar</Button>
            <Button variante="primario" onClick={() => enviar.mutate()} disabled={enviar.isPending || texto.trim().length < 5}>{enviar.isPending && <Loader2 className="animate-spin" />}Adicionar</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
