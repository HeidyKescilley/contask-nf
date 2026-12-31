import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, LogOut, MessageCircle, QrCode, RefreshCw, Send, Smartphone, WifiOff } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { AbasBotoes } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { formatarFone } from "@/lib/formato";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";

interface Situacao {
  configurado: boolean;
  instancia: string;
  estado: "open" | "connecting" | "close" | "sem_instancia" | "nao_configurado" | "erro";
  numero: string | null;
  nome: string | null;
  erro: string | null;
}
interface Conexao extends Situacao { qr: string | null; codigo_pareamento: string | null }

const CHAVE = ["admin", "whatsapp"];
const RENOVA_QR_S = 40; // o WhatsApp troca o QR Code a cada minuto, mais ou menos

/** Número de WhatsApp do Contask: conectar pelo QR Code, ver a situação, testar e desconectar. */
export function WhatsAppAdmin() {
  const sessao = useSessaoAdmin();
  const qc = useQueryClient();
  const [qr, setQr] = useState<Conexao | null>(null);
  const [pareamento, setPareamento] = useState("");
  const [forma, setForma] = useState<"qr" | "codigo">("qr");
  const [teste, setTeste] = useState("");
  const conectando = !!qr;

  const sit = useQuery({
    queryKey: CHAVE, queryFn: () => api<Situacao>("/api/admin/whatsapp"), enabled: !!sessao.data?.usuario,
    refetchInterval: conectando ? 3000 : false,
  });
  const conectar = useMutation({
    mutationFn: (numero?: string) => api<Conexao>("/api/admin/whatsapp/conectar", { method: "POST", body: JSON.stringify({ numero: numero || null }) }),
    onSuccess: (r) => { setQr(r); qc.setQueryData(CHAVE, r); },
    onError: (e) => toast.error((e as Error).message),
  });
  const desconectar = useMutation({
    mutationFn: () => api<Situacao>("/api/admin/whatsapp/desconectar", { method: "POST" }),
    onSuccess: (r) => { qc.setQueryData(CHAVE, r); toast.success("WhatsApp desconectado. Os avisos por WhatsApp param até conectar de novo."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const testar = useMutation({
    mutationFn: () => api("/api/admin/whatsapp/teste", { method: "POST", body: JSON.stringify({ numero: teste }) }),
    onSuccess: () => toast.success("Mensagem de teste enviada."),
    onError: (e) => toast.error((e as Error).message),
  });

  const estado = sit.data?.estado;
  // Número que estava conectado: já vem preenchido para gerar o código.
  useEffect(() => {
    if (!pareamento && sit.data?.numero && sit.data.estado !== "open") setPareamento(formatarFone(sit.data.numero));
  }, [sit.data?.numero, sit.data?.estado]); // eslint-disable-line react-hooks/exhaustive-deps

  // Conectou: some o QR Code. Enquanto espera, o QR Code é renovado antes de vencer.
  useEffect(() => {
    if (estado === "open" && qr) { setQr(null); setPareamento(""); toast.success("WhatsApp conectado."); }
  }, [estado, qr]);
  useEffect(() => {
    if (!qr || qr.codigo_pareamento) return;
    const t = setTimeout(() => conectar.mutate(undefined), RENOVA_QR_S * 1000);
    return () => clearTimeout(t);
  }, [qr]); // eslint-disable-line react-hooks/exhaustive-deps

  const sair = async () => {
    if (await confirmar({ titulo: "Desconectar o WhatsApp?", mensagem: "Os avisos das notas recorrentes por WhatsApp param até o número ser conectado de novo. O e-mail continua.", acao: "Desconectar", perigo: true }))
      desconectar.mutate();
  };

  return (
    <>
      <Cabecalho titulo="WhatsApp"
        descricao="O número conectado aqui manda as notas e os avisos das notas recorrentes pelo WhatsApp, para todas as contas que ligarem essa opção." />
      {sit.isLoading && <Esqueleto className="h-64 w-full" />}
      {sit.isError && <EstadoErro mensagem={(sit.error as Error).message} tentarDeNovo={() => sit.refetch()} />}
      {sit.data && !sit.data.configurado && (
        <EstadoVazio icone={WifiOff} titulo="Serviço de WhatsApp não instalado">
          Instale a Evolution API no servidor com <code className="rounded bg-superficie-2 px-1">deploy/evolution.sh instalar</code> e
          publique de novo. Depois volte aqui para conectar o número.
        </EstadoVazio>
      )}
      {sit.data?.configurado && (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
          <section className="rounded-xl border border-borda bg-superficie p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primaria/10 text-destaque"><MessageCircle className="size-5" aria-hidden /></span>
                <div className="min-w-0">
                  <h2 className="font-medium">Número do Contask</h2>
                  <p className="truncate text-sm text-texto-2">
                    {estado === "open" ? [sit.data.numero && formatarFone(sit.data.numero), sit.data.nome].filter(Boolean).join(" · ") || "Conectado" : "Nenhum número conectado"}
                  </p>
                </div>
              </div>
              <SeloEstado estado={estado!} />
            </div>

            {estado === "erro" && <div className="mt-4"><Aviso tom="erro">{sit.data.erro}</Aviso></div>}

            {estado === "open" && (
              <div className="mt-5 flex flex-wrap gap-2">
                <Button variante="secundario" onClick={sair} disabled={desconectar.isPending}>
                  {desconectar.isPending ? <Loader2 className="animate-spin" /> : <LogOut />} Desconectar
                </Button>
              </div>
            )}

            {estado !== "open" && estado !== "erro" && !qr && (
              <div className="mt-5 space-y-4">
                <p className="text-sm text-texto-2">
                  Use um número só para o Contask (o comercial, por exemplo), com o WhatsApp instalado no celular.
                  O celular precisa ficar com internet para as mensagens saírem.
                </p>
                <AbasBotoes<"qr" | "codigo"> rotulo="Forma de conectar" valor={forma} aoTrocar={setForma}
                  itens={[{ id: "qr", rotulo: <><QrCode className="size-4" aria-hidden /> QR Code</> }, { id: "codigo", rotulo: <><Smartphone className="size-4" aria-hidden /> Código no celular</> }]} />
                {forma === "qr" ? (
                  <div className="space-y-2">
                    <p className="text-xs text-texto-2">Mostra um QR Code para ler com a câmera do celular do número.</p>
                    <Button variante="primario" onClick={() => conectar.mutate(undefined)} disabled={conectar.isPending}>
                      {conectar.isPending ? <Loader2 className="animate-spin" /> : <QrCode />} Mostrar o QR Code
                    </Button>
                  </div>
                ) : (
                  <div className="space-y-2">
                    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2">
                      <Campo rotulo="Número do WhatsApp do Contask">
                        {(p) => <Input {...p} inputMode="tel" value={pareamento} placeholder="(61) 99999-9999" onChange={(e) => setPareamento(e.target.value)} />}
                      </Campo>
                      <Button variante="primario" onClick={() => conectar.mutate(pareamento)} disabled={!pareamento.trim() || conectar.isPending}>
                        {conectar.isPending ? <Loader2 className="animate-spin" /> : <Smartphone />} Gerar código
                      </Button>
                    </div>
                    <p className="text-xs text-texto-2">Sem câmera: o sistema mostra um código de 8 letras para digitar no celular, em Conectar com número de telefone.</p>
                  </div>
                )}
              </div>
            )}

            {qr && estado !== "open" && (
              <div className="mt-5 grid gap-5 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-center">
                {qr.codigo_pareamento ? (
                  <p className="rounded-xl border border-borda bg-superficie-2 px-5 py-4 text-center font-mono text-2xl font-bold tracking-[0.3em]">{qr.codigo_pareamento}</p>
                ) : qr.qr ? (
                  // O QR Code fica sobre fundo branco nos dois temas: o celular não lê o código invertido
                  <img src={qr.qr} alt="QR Code para conectar o WhatsApp" className="size-56 rounded-xl border border-borda bg-white p-2" />
                ) : (
                  <Esqueleto className="size-56" />
                )}
                <div className="space-y-3 text-sm">
                  <ol className="list-decimal space-y-1.5 pl-5 text-texto-2">
                    <li>No celular do número, abra o WhatsApp.</li>
                    <li>Toque em <b className="text-texto">Aparelhos conectados</b> e depois em <b className="text-texto">Conectar aparelho</b>.</li>
                    <li>{qr.codigo_pareamento ? <>Escolha <b className="text-texto">Conectar com número de telefone</b> e digite o código ao lado.</> : "Aponte a câmera para o QR Code."}</li>
                  </ol>
                  <p className="flex items-center gap-2 text-texto-2"><Loader2 className="size-4 animate-spin" aria-hidden /> Esperando o celular…</p>
                  <div className="flex flex-wrap gap-2">
                    <Button variante="secundario" tamanho="pequeno" onClick={() => conectar.mutate(qr.codigo_pareamento ? pareamento : undefined)} disabled={conectar.isPending}>
                      <RefreshCw /> Gerar outro
                    </Button>
                    <Button variante="fantasma" tamanho="pequeno" onClick={() => setQr(null)}>Cancelar</Button>
                  </div>
                </div>
              </div>
            )}
          </section>

          <section className="space-y-4 rounded-xl border border-borda bg-superficie p-5">
            <h2 className="font-medium">Enviar um teste</h2>
            <Campo rotulo="Para o número" ajuda={estado === "open" ? "Manda uma mensagem curta de teste." : "Conecte o número para testar."}>
              {(p) => <Input {...p} inputMode="tel" value={teste} placeholder="(61) 99999-9999" onChange={(e) => setTeste(e.target.value)} />}
            </Campo>
            <Button variante="primario" className="w-full" onClick={() => testar.mutate()} disabled={estado !== "open" || !teste.trim() || testar.isPending}>
              {testar.isPending ? <Loader2 className="animate-spin" /> : <Send />} Enviar teste
            </Button>
          </section>
        </div>
      )}
    </>
  );
}

function SeloEstado({ estado }: { estado: Situacao["estado"] }) {
  if (estado === "open") return <Selo tom="ok" icone={CheckCircle2}>Conectado</Selo>;
  if (estado === "connecting") return <Selo tom="alerta" icone={QrCode}>Esperando conexão</Selo>;
  if (estado === "erro") return <Selo tom="erro" icone={WifiOff}>Serviço fora do ar</Selo>;
  return <Selo tom="neutro" icone={WifiOff}>Desconectado</Selo>;
}
