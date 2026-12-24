import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Loader2, Mail, MessageCircle, Send } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Esqueleto, EstadoErro } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { cn } from "@/lib/utils";

/** Nota a enviar: a emitida pelo Contask ("emitida") ou a que veio do ADN ("adn"), em qualquer tela. */
export type AlvoEmail = { origem: "adn" | "emitida"; id: number; rotulo: string } | null;

interface Envio { id: number; para: string; situacao: "enviado" | "erro"; erro: string | null; automatico: boolean; criado_em: string; por: string | null }
interface InfoEnvio { sugestao: string | null; configurado: boolean; whatsapp: boolean; sugestao_whatsapp: string | null; limite_destinatarios: number; envios: Envio[] }
type Canal = "email" | "whatsapp";

const caminho = (a: NonNullable<AlvoEmail>, canal: Canal = "email") => (a.origem === "adn" ? `/api/notas/${a.id}/${canal}` : `/api/emissor/notas/${a.id}/${canal}`);
const CLASSE_TEXTO = estiloTexto;

/** Envia a NFS-e por e-mail (DANFSe em PDF + XML, pela caixa do sistema) ou pelo WhatsApp do Contask (DANFSe em PDF)
 * e mostra os envios anteriores dos dois canais. */
export function EnviarEmailDialog({ alvo, aoFechar }: { alvo: AlvoEmail; aoFechar: () => void }) {
  const qc = useQueryClient();
  const chave = ["nota-email", alvo?.origem, alvo?.id];
  const info = useQuery({ queryKey: chave, queryFn: () => api<InfoEnvio>(caminho(alvo!)), enabled: !!alvo });
  const [para, setPara] = useState("");
  const [mensagem, setMensagem] = useState("");
  const [assunto, setAssunto] = useState("");
  const [tocado, setTocado] = useState(false);
  const [canal, setCanal] = useState<Canal>("email");
  const [fone, setFone] = useState("");
  const [foneTocado, setFoneTocado] = useState(false);
  // Sugestões (e-mail e telefone do tomador) entram nos campos até a pessoa mexer neles
  useEffect(() => { if (!tocado && info.data?.sugestao) setPara(info.data.sugestao); }, [info.data?.sugestao, tocado]);
  useEffect(() => { if (!foneTocado && info.data?.sugestao_whatsapp) setFone(info.data.sugestao_whatsapp); }, [info.data?.sugestao_whatsapp, foneTocado]);

  const enviar = useMutation({
    mutationFn: () => canal === "whatsapp"
      ? api<Envio>(caminho(alvo!, "whatsapp"), { method: "POST", body: JSON.stringify({ para: fone, mensagem: mensagem.trim() || null }) })
      : api<Envio>(caminho(alvo!), { method: "POST", body: JSON.stringify({ para, assunto: assunto.trim() || null, mensagem: mensagem.trim() || null }) }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: chave });
      toast.success(`Nota enviada para ${r.para}.`);
      fechar();
    },
    onSettled: () => qc.invalidateQueries({ queryKey: chave }),
  });
  const fechar = () => { setPara(""); setMensagem(""); setAssunto(""); setTocado(false); setFone(""); setFoneTocado(false); setCanal("email"); enviar.reset(); aoFechar(); };
  const zap = canal === "whatsapp";

  return (
    <Dialog open={!!alvo} onOpenChange={(v) => !v && !enviar.isPending && fechar()}>
      <DialogContent titulo="Enviar nota"
        descricao={<>{alvo?.rotulo}. {zap
          ? "Sai do WhatsApp do Contask NF com o DANFSe (PDF) e os dados da nota."
          : "Sai do e-mail do Contask NF com o DANFSe (PDF) e o XML em anexo. As respostas vão para o seu e-mail."}</>}>
        {info.isLoading && <Esqueleto className="h-40 w-full" />}
        {info.isError && <EstadoErro mensagem={(info.error as Error).message} tentarDeNovo={() => info.refetch()} />}
        {info.data && (
          <form className="space-y-4" onSubmit={(ev) => { ev.preventDefault(); enviar.mutate(); }}>
            <div role="radiogroup" aria-label="Enviar por" className="inline-flex rounded-md border border-borda p-0.5">
              {([["email", "E-mail", Mail], ["whatsapp", "WhatsApp", MessageCircle]] as const).map(([v, r, Icone]) => (
                <button key={v} type="button" role="radio" aria-checked={canal === v} onClick={() => { setCanal(v); enviar.reset(); }}
                  className={cn("inline-flex min-h-9 items-center gap-1.5 rounded px-3 text-sm font-medium transition-colors",
                    canal === v ? "bg-primaria text-primaria-texto" : "text-texto-2 hover:text-texto")}>
                  <Icone className="size-4" aria-hidden /> {r}
                </button>
              ))}
            </div>
            {!zap && !info.data.configurado && (
              <Aviso tom="alerta">O e-mail do sistema ainda não está configurado no servidor. O envio fica disponível assim que ele for ligado.</Aviso>
            )}
            {zap && !info.data.whatsapp && (
              <Aviso tom="alerta">O WhatsApp do Contask está desconectado agora. Tente de novo em alguns minutos ou envie por e-mail.</Aviso>
            )}
            {zap ? (
              <Campo rotulo="WhatsApp" obrigatorio ajuda="Celular com DDD. A nota sai do número do Contask NF.">
                {(p) => <Input {...p} value={fone} inputMode="tel" maxLength={30} autoFocus placeholder="(61) 99999-9999"
                  onChange={(ev) => { setFoneTocado(true); setFone(ev.target.value); }} required />}
              </Campo>
            ) : (<>
            <Campo rotulo="Para" obrigatorio ajuda={`Até ${info.data.limite_destinatarios} e-mails, separados por vírgula.`}>
              {(p) => <Input {...p} value={para} maxLength={1200} autoFocus placeholder="financeiro@cliente.com.br"
                onChange={(ev) => { setTocado(true); setPara(ev.target.value); }} required />}
            </Campo>
            <Campo rotulo="Assunto (opcional)" ajuda="Vazio: o assunto padrão, com o número da nota e o prestador.">
              {(p) => <Input {...p} value={assunto} maxLength={200} placeholder="NFS-e nº … - prestador" onChange={(ev) => setAssunto(ev.target.value)} />}
            </Campo>
            </>)}
            <Campo rotulo="Mensagem (opcional)" ajuda={zap ? "Vai junto com o PDF, depois do número, do valor e da chave de acesso da nota."
              : "Vai no corpo do e-mail, junto com número, valor e chave de acesso da nota."}>
              {(p) => <textarea {...p} rows={3} maxLength={2000} value={mensagem} onChange={(ev) => setMensagem(ev.target.value)} className={CLASSE_TEXTO} />}
            </Campo>
            {enviar.isError && <Aviso tom="erro">{(enviar.error as Error).message}</Aviso>}
            <div className="flex justify-end gap-2">
              <Button type="button" variante="fantasma" onClick={fechar} disabled={enviar.isPending}>Cancelar</Button>
              <Button type="submit" variante="primario"
                disabled={enviar.isPending || (zap ? !fone.trim() || !info.data.whatsapp : !para.trim() || !info.data.configurado)}>
                {enviar.isPending ? <Loader2 className="animate-spin" /> : <Send />} Enviar
              </Button>
            </div>
            <section className="border-t border-borda pt-3">
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-medium"><Mail className="size-4 text-texto-2" aria-hidden /> Envios desta nota</h3>
              {info.data.envios.length === 0 ? (
                <p className="text-sm text-texto-2">Esta nota ainda não foi enviada por e-mail nem pelo WhatsApp.</p>
              ) : (
                <ul className="max-h-48 space-y-2 overflow-y-auto">
                  {info.data.envios.map((e) => (
                    <li key={e.id} className="flex gap-2 text-sm">
                      {e.situacao === "enviado"
                        ? <CircleCheck className="mt-0.5 size-4 shrink-0 text-autorizada" aria-label="Enviado" />
                        : <CircleAlert className="mt-0.5 size-4 shrink-0 text-cancelada" aria-label="Não enviado" />}
                      <div className="min-w-0">
                        <div className="break-all">{e.para}</div>
                        <div className={cn("text-xs", e.situacao === "erro" ? "text-cancelada" : "text-texto-2")}>
                          {formatarDataHora(e.criado_em)}
                          {e.automatico ? " · automático (recorrente)" : e.por ? ` · por ${e.por}` : ""}
                          {e.situacao === "erro" && ` · não enviado: ${e.erro}`}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
