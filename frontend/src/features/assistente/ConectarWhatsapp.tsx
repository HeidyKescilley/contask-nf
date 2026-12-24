import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, MessageCircle, ShieldCheck, Unplug } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { formatarDataHora, formatarFone } from "@/lib/formato";

interface Situacao {
  disponivel: boolean; motivo: string | null; numero_contask: string | null;
  conectado: { telefone: string; desde: string | null } | null;
  notas: string | null;
}
interface Codigo { codigo: string; mensagem: string; link: string; expira_em: string; numero_contask: string }

const CHAVE = ["perfil", "whatsapp"];

/**
 * Configurações > WhatsApp: conecta o número da pessoa ao usuário dela. O botão abre o WhatsApp com
 * "CONECTAR 123456" pronto para o número do Contask; quando a mensagem chega, o número fica conectado.
 */
export function ConectarWhatsapp() {
  const qc = useQueryClient();
  const [codigo, setCodigo] = useState<Codigo | null>(null);
  const [antes, setAntes] = useState<string | null>(null); // "desde" da conexão antes de gerar o código
  const q = useQuery({
    queryKey: CHAVE, queryFn: () => api<Situacao>("/api/perfil/whatsapp"),
    refetchInterval: codigo ? 4000 : false, // esperando a mensagem chegar
  });
  const d = q.data;
  useEffect(() => {
    if (codigo && d?.conectado?.desde && d.conectado.desde !== antes) {
      setCodigo(null);
      toast.success("WhatsApp conectado.");
    }
  }, [d?.conectado?.desde, codigo, antes]);
  const gerar = useMutation({
    mutationFn: () => api<Codigo>("/api/perfil/whatsapp/codigo", { method: "POST" }),
    onSuccess: (c) => { setAntes(d?.conectado?.desde ?? null); setCodigo(c); window.open(c.link, "_blank", "noopener"); },
    onError: (e) => toast.error((e as Error).message),
  });
  const sair = useMutation({
    mutationFn: () => api("/api/perfil/whatsapp", { method: "DELETE" }),
    onSuccess: () => { toast.success("WhatsApp desconectado."); qc.invalidateQueries({ queryKey: CHAVE }); },
    onError: (e) => toast.error((e as Error).message),
  });
  const desconectar = async () => {
    if (await confirmar({ titulo: "Desconectar o WhatsApp?", mensagem: "Pelo WhatsApp, você não vai mais conseguir pedir notas nem ver sua conta até conectar de novo.", acao: "Desconectar", perigo: true }))
      sair.mutate();
  };

  if (q.isLoading) return <Esqueleto className="h-64 max-w-3xl" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  return (
    <div className="max-w-3xl space-y-5">
      <section className="rounded-2xl border border-borda bg-superficie p-5 shadow-1">
        <div className="flex items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primaria/10 text-destaque"><MessageCircle className="size-5" aria-hidden /></span>
          <div className="min-w-0">
            <h2 className="font-medium">Notas pelo WhatsApp</h2>
            <p className="mt-0.5 text-sm text-texto-2">
              Conecte o seu WhatsApp e peça a nota como numa conversa: “emite uma nota de R$ 1.500,00 para a Clínica Modelo”. A Luiza,
              assistente do Contask NF, segue as mesmas regras do assistente do sistema: mostra o resumo e a nota só sai depois do seu “sim”.
              O PDF chega na conversa.
            </p>
          </div>
        </div>

        {d?.conectado ? (
          <div className="mt-4 flex flex-col gap-3 rounded-xl border border-borda bg-superficie-2 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-2 text-sm">
              <CheckCircle2 className="size-5 shrink-0 text-autorizada" aria-hidden />
              <span>Conectado: <b className="font-num">{formatarFone(d.conectado.telefone)}</b>
                {d.conectado.desde && <span className="text-texto-2"> · desde {formatarDataHora(d.conectado.desde)}</span>}</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {d.numero_contask && <Button tamanho="pequeno" asChild><a href={`https://wa.me/${d.numero_contask}`} target="_blank" rel="noreferrer"><MessageCircle /> Abrir a conversa</a></Button>}
              <Button tamanho="pequeno" variante="fantasma" onClick={desconectar} disabled={sair.isPending}><Unplug /> Desconectar</Button>
            </div>
          </div>
        ) : null}

        {!d?.disponivel ? (
          <div className="mt-4"><Aviso tom="info">{d?.motivo ?? "Indisponível no momento."}</Aviso></div>
        ) : (
          <div className="mt-4 space-y-3">
            <ol className="grid gap-2 text-sm sm:grid-cols-3">
              {["Toque em Conectar meu WhatsApp, no celular ou no computador.",
                "O WhatsApp abre com a mensagem CONECTAR e um código. É só enviar.",
                "Pronto: a resposta confirma a conexão e você recebe um e-mail."].map((t, i) => (
                <li key={i} className="flex gap-2 rounded-lg bg-superficie-2 p-3">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primaria text-xs font-bold text-primaria-texto">{i + 1}</span>
                  <span>{t}</span>
                </li>
              ))}
            </ol>
            <div className="flex flex-wrap items-center gap-2">
              <Button variante="primario" onClick={() => gerar.mutate()} disabled={gerar.isPending}>
                {gerar.isPending ? <Loader2 className="animate-spin" /> : <MessageCircle />} {d?.conectado ? "Conectar outro número" : "Conectar meu WhatsApp"}
              </Button>
              {codigo && <span className="flex items-center gap-2 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" aria-hidden /> Esperando a mensagem chegar…</span>}
            </div>
            {codigo && (
              <p className="text-sm text-texto-2">
                Se o WhatsApp não abriu, mande <b className="font-num text-texto">{codigo.mensagem}</b> para{" "}
                <a className="font-num text-destaque underline" href={codigo.link} target="_blank" rel="noreferrer">{formatarFone(codigo.numero_contask)}</a>.
                O código vale 10 minutos e serve uma vez.
              </p>
            )}
          </div>
        )}

        {d?.conectado && d.notas && <div className="mt-4"><Aviso tom="info">Pelo WhatsApp você tira dúvidas e vê sua conta. A emissão de notas por lá ainda não está liberada: {d.notas}</Aviso></div>}
      </section>

      <section className="flex gap-3 rounded-2xl border border-borda bg-superficie p-5 text-sm shadow-1">
        <ShieldCheck className="size-5 shrink-0 text-texto-2" aria-hidden />
        <ul className="space-y-1 text-texto-2">
          <li>Só você conecta o seu número: precisa estar dentro do sistema e mandar a mensagem do próprio celular.</li>
          <li>Um número por usuário. Conectar outro desliga o anterior.</li>
          <li>Pelo WhatsApp, você vê e emite só nas empresas que já pode usar no sistema.</li>
          <li>Certificado digital e senha nunca passam pelo WhatsApp.</li>
          <li>Perdeu o celular? Desconecte aqui e troque sua senha.</li>
        </ul>
      </section>
    </div>
  );
}
