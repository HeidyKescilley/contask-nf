import { BellRing, Mail, MessageCircle } from "lucide-react";
import { useState } from "react";
import { Campo, Input } from "@/components/ui/campos";
import { VARIAVEIS, useCanaisAviso } from "@/lib/emissor";
import { cn } from "@/lib/utils";
import type { DadosRecorrencia } from "./EmitirNota";

/** Botões que inserem as variáveis de data ({mes_anterior}…) no assunto ou na mensagem do e-mail. */
export function ChipsVariaveis({ titulo, inserir, inserirAssunto, className }: {
  titulo: string; inserir: (v: string) => void; inserirAssunto?: (v: string) => void; className?: string;
}) {
  const [alvo, setAlvo] = useState<"assunto" | "mensagem">("mensagem");
  return (
    <div className={className}>
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-medium text-texto-2">{titulo}</p>
        {inserirAssunto && (
          <div className="inline-flex gap-0.5 rounded-lg border border-borda bg-superficie p-0.5" role="radiogroup" aria-label="Onde inserir a variável">
            {(["assunto", "mensagem"] as const).map((a) => (
              <button key={a} type="button" role="radio" aria-checked={alvo === a} onClick={() => setAlvo(a)}
                className={cn("botao h-7 rounded-md px-2.5 text-xs font-medium",
                  alvo === a ? "bg-primaria text-primaria-texto" : "text-texto-2 hover:text-texto")}>
                {a === "assunto" ? "No assunto" : "Na mensagem"}
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {VARIAVEIS.map((v) => (
          <button key={v.nome} type="button" title={v.descricao}
            onClick={() => (alvo === "assunto" && inserirAssunto ? inserirAssunto(v.nome) : inserir(v.nome))}
            className="rounded-md border border-borda bg-superficie-2 px-2 py-1 font-num text-xs text-texto hover:border-primaria hover:text-primaria">
            {`{${v.nome}}`}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Aviso a quem cuida da recorrência: quando a nota sai (com o PDF, se quiser) ou é recusada. */
export function AvisoRecorrencia({ rec, mudar, className }: {
  rec: DadosRecorrencia; mudar: (c: Partial<DadosRecorrencia>) => void; className?: string;
}) {
  const canais = useCanaisAviso();
  const zapLigado = !!canais.data?.whatsapp;
  return (
    <div className={cn("border-t border-borda pt-3", className)}>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" className="size-4 accent-destaque" checked={rec.aviso_ativo} onChange={(ev) => mudar({ aviso_ativo: ev.target.checked })} />
        <BellRing className="size-4 text-texto-2" aria-hidden /> Me avisar quando a nota for emitida
      </label>
      <p className="mt-1 pl-6 text-xs text-texto-2">Para você ou a equipe saber que a nota saiu. Se ela for recusada, o aviso conta o motivo.</p>
      {rec.aviso_ativo && (
        <div className="mt-3 grid grid-cols-6 gap-3 pl-6">
          <Campo rotulo={<span className="inline-flex items-center gap-1.5"><Mail className="size-3.5" aria-hidden /> E-mail</span>}
            className="col-span-6" ajuda="Até 5, separados por vírgula.">
            {(p) => <Input {...p} type="text" value={rec.aviso_email} maxLength={1200} placeholder="voce@escritorio.com.br"
              onChange={(ev) => mudar({ aviso_email: ev.target.value })} />}
          </Campo>
          <Campo
            rotulo={<span className="inline-flex items-center gap-1.5"><MessageCircle className="size-3.5" aria-hidden /> WhatsApp
              {!zapLigado && <span className="rounded-full bg-superficie-2 px-1.5 py-px text-[11px] font-medium text-texto-2">em breve</span>}</span>}
            className="col-span-6"
            ajuda={zapLigado ? "Com DDD. A nota vai em PDF na conversa." : "Ainda não ligado. O número fica salvo e os avisos começam sozinhos quando o envio for liberado."}>
            {(p) => <Input {...p} value={rec.aviso_whatsapp} inputMode="tel" maxLength={30} placeholder="(61) 99999-9999"
              onChange={(ev) => mudar({ aviso_whatsapp: ev.target.value })} />}
          </Campo>
          <label className="col-span-6 flex items-center gap-2 text-sm text-texto-2">
            <input type="checkbox" className="size-4 accent-destaque" checked={rec.aviso_anexo} onChange={(ev) => mudar({ aviso_anexo: ev.target.checked })} />
            Mandar a nota junto (PDF; no e-mail, também o XML)
          </label>
        </div>
      )}
    </div>
  );
}

/** Envio do DANFSe (PDF) ao tomador pelo WhatsApp do Contask, assim que a nota da recorrência for autorizada. */
export function EnvioWhatsappRecorrencia({ rec, mudar, telefoneTomador, className }: {
  rec: DadosRecorrencia; mudar: (c: Partial<DadosRecorrencia>) => void; telefoneTomador: string; className?: string;
}) {
  const canais = useCanaisAviso();
  const zapLigado = !!canais.data?.whatsapp;
  return (
    <div className={cn("border-t border-borda pt-3", className)}>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" className="size-4 accent-destaque" checked={rec.whatsapp_enviar} onChange={(ev) => mudar({ whatsapp_enviar: ev.target.checked })} />
        <MessageCircle className="size-4 text-texto-2" aria-hidden /> Enviar a nota ao tomador pelo WhatsApp assim que for autorizada
      </label>
      <p className="mt-1 pl-6 text-xs text-texto-2">
        {zapLigado ? "O DANFSe (PDF) sai do WhatsApp do Contask NF, com o número, o valor e a mensagem do e-mail, se houver."
          : "O WhatsApp do Contask está desconectado agora: a configuração fica salva e o envio volta quando ele reconectar."}
      </p>
      {rec.whatsapp_enviar && (
        <div className="mt-3 grid grid-cols-6 gap-3 pl-6">
          <Campo rotulo="WhatsApp do tomador" className="col-span-6"
            ajuda={telefoneTomador ? `Vazio: vai para o telefone do tomador (${telefoneTomador}).` : "Com DDD. Vazio: vai para o telefone do tomador (preencha no tomador abaixo)."}>
            {(p) => <Input {...p} value={rec.whatsapp_para} inputMode="tel" maxLength={30} placeholder={telefoneTomador || "(61) 99999-9999"}
              onChange={(ev) => mudar({ whatsapp_para: ev.target.value })} />}
          </Campo>
        </div>
      )}
    </div>
  );
}
