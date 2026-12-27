import { AlertTriangle, Building2, CheckCircle2, CircleDashed, FileKey2, KeyRound, Loader2, ShieldX, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Input } from "@/components/ui/campos";
import { apiFormData } from "@/lib/api";
import { useCentral } from "@/lib/buscas";
import { useAtualizarEmpresas } from "@/lib/empresas";
import { formatarData } from "@/lib/formato";
import { cn } from "@/lib/utils";

type Situacao = "adicionado" | "existente" | "precisa_senha" | "senha_errada" | "erro";
interface EmpresaRef { id: number; cnpj: string; cnpj_formatado: string; razao_social: string; ativa: boolean }
interface ItemServidor {
  indice: number; arquivo: string; situacao: Situacao; acao: "criada" | "vinculada" | "atualizada" | "existente" | null;
  empresa: EmpresaRef | null; filiais: EmpresaRef[]; titular: string | null; titular_doc: string | null;
  tipo: string | null; validade: string | null; senha_do_nome: boolean; mensagem: string | null;
}
interface RespostaServidor { itens: ItemServidor[] }

interface Linha {
  id: number;
  arquivo: File;
  nome: string;
  enviando: boolean;
  resultado: ItemServidor | null;
  senha: string;
}

const MAX_POR_ENVIO = 100;
const ACAO: Record<string, string> = {
  criada: "Empresa cadastrada", vinculada: "Certificado ligado à empresa", atualizada: "Certificado renovado", existente: "Já estava cadastrado",
};

let proximoId = 1;

function enviar(arquivos: File[], senhas?: Record<number, string>) {
  const fd = new FormData();
  arquivos.forEach((a) => fd.append("arquivos", a, a.name));
  if (senhas) fd.append("senhas", JSON.stringify(senhas));
  return apiFormData<RespostaServidor>("/api/importacao/certificados", fd);
}

export function ImportarCertificados() {
  const [linhas, setLinhas] = useState<Linha[]>([]);
  const [arrastando, setArrastando] = useState(false);
  const [erroGeral, setErroGeral] = useState<string | null>(null);
  const entrada = useRef<HTMLInputElement>(null);
  const atualizar = useAtualizarEmpresas();
  const { abrir } = useCentral();

  const mudar = (id: number, dados: Partial<Linha>) => setLinhas((ls) => ls.map((l) => (l.id === id ? { ...l, ...dados } : l)));

  const adicionarArquivos = async (lista: FileList | File[] | null) => {
    const arquivos = Array.from(lista ?? []);
    if (!arquivos.length) return;
    setErroGeral(null);
    const novas: Linha[] = arquivos.map((a) => ({ id: proximoId++, arquivo: a, nome: a.name, enviando: true, resultado: null, senha: "" }));
    setLinhas((ls) => [...novas, ...ls]);
    let adicionados = 0;
    for (let i = 0; i < novas.length; i += MAX_POR_ENVIO) {
      const parte = novas.slice(i, i + MAX_POR_ENVIO);
      try {
        const r = await enviar(parte.map((l) => l.arquivo));
        r.itens.forEach((it) => {
          const l = parte[it.indice];
          if (l) mudar(l.id, { enviando: false, resultado: it, nome: it.arquivo });
        });
        adicionados += r.itens.filter((it) => it.situacao === "adicionado").length;
      } catch (e) {
        setErroGeral((e as Error).message);
        parte.forEach((l) => mudar(l.id, { enviando: false }));
        setLinhas((ls) => ls.filter((l) => !parte.some((p) => p.id === l.id) || l.resultado));
      }
    }
    if (entrada.current) entrada.current.value = "";
    if (adicionados) {
      atualizar();
      toast.success(`${adicionados} certificado(s) adicionado(s). As buscas das notas foram agendadas.`);
      abrir();
    }
  };

  // Validação automática: quando o campo da senha perde o foco
  const validarSenha = async (l: Linha) => {
    if (!l.senha || l.enviando) return;
    mudar(l.id, { enviando: true });
    try {
      const r = await enviar([l.arquivo], { 0: l.senha });
      const it = r.itens[0];
      mudar(l.id, { enviando: false, resultado: { ...it, arquivo: l.nome }, senha: it.situacao === "senha_errada" ? l.senha : "" });
      if (it.situacao === "adicionado") {
        atualizar();
        toast.success(`Certificado de ${it.empresa?.razao_social ?? it.titular ?? "empresa"} adicionado.`);
      }
    } catch (e) {
      mudar(l.id, { enviando: false });
      toast.error((e as Error).message);
    }
  };

  const conta = (s: Situacao) => linhas.filter((l) => l.resultado?.situacao === s).length;
  const aguardando = conta("precisa_senha") + conta("senha_errada");
  const enviando = linhas.some((l) => l.enviando);

  return (
    <div className="max-w-5xl">
      <Cabecalho titulo="Importar certificados"
        descricao="Arraste vários certificados A1 de uma vez. Cada um cadastra a empresa dona do CNPJ e passa para as filiais sem certificado próprio." />

      <input ref={entrada} type="file" multiple accept=".pfx,.p12" className="sr-only" aria-label="Certificados digitais (.pfx ou .p12)"
        onChange={(e) => adicionarArquivos(e.target.files)} />
      <button type="button" onClick={() => entrada.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setArrastando(true); }} onDragLeave={() => setArrastando(false)}
        onDrop={(e) => { e.preventDefault(); setArrastando(false); adicionarArquivos(e.dataTransfer.files); }}
        className={cn("flex min-h-32 w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed bg-superficie px-4 py-6 text-center transition-colors",
          arrastando ? "border-destaque bg-destaque-suave" : "border-borda-forte hover:border-destaque")}>
        {enviando ? <Loader2 className="size-6 animate-spin text-destaque" aria-hidden /> : <Upload className="size-6 text-texto-2" aria-hidden />}
        <span className="text-sm font-medium">{enviando ? "Lendo os certificados…" : "Escolha ou arraste os certificados (.pfx ou .p12)"}</span>
        <span className="text-xs text-texto-2">Até {MAX_POR_ENVIO} por vez. A senha pode estar no nome do arquivo.</span>
      </button>

      <div className="mt-3 rounded-xl border border-borda bg-superficie-2/40 p-3 text-xs text-texto-2">
        <p><strong className="text-texto">Senha no nome do arquivo:</strong> a palavra depois de “senha” ou a última palavra do nome.
          Exemplos: <span className="font-num">EMPRESA LTDA senha 1234.pfx</span>, <span className="font-num">EMPRESA_LTDA_1234.pfx</span>.
          Os que não abrirem pedem a senha aqui mesmo, e a conferência é feita quando você sai do campo.</p>
        <p className="mt-1.5">Certificado e senha ficam cifrados no servidor; a senha não aparece em nenhuma tela depois de gravada.</p>
      </div>

      {erroGeral && <div className="mt-3"><Aviso tom="erro">{erroGeral}</Aviso></div>}

      {linhas.length > 0 && (
        <section className="mt-6" aria-label="Relatório da importação">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-[15px] font-bold">Relatório</h2>
            <p className="text-sm text-texto-2">
              <span className="font-num font-medium text-texto">{conta("adicionado")}</span> adicionado(s) ·{" "}
              <span className="font-num">{conta("existente")}</span> já cadastrado(s) ·{" "}
              <span className={cn("font-num", aguardando && "font-medium text-texto")}>{aguardando}</span> sem senha ·{" "}
              <span className="font-num">{conta("erro")}</span> com erro
            </p>
          </div>
          {aguardando > 0 && (
            <p className="mt-2 text-sm text-texto-2">Digite a senha nos certificados marcados. Ao sair do campo, o sistema confere e já cadastra.</p>
          )}
          <ul className="mt-3 divide-y divide-borda overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
            {linhas.map((l) => <LinhaCertificado key={l.id} linha={l} mudar={(d) => mudar(l.id, d)} validar={() => validarSenha(l)} />)}
          </ul>
          <div className="mt-4 flex flex-wrap justify-between gap-2">
            <Button variante="fantasma" onClick={() => setLinhas([])} disabled={enviando}>Limpar relatório</Button>
            <Button variante="primario" asChild><Link to="/empresas"><Building2 /> Ver empresas</Link></Button>
          </div>
        </section>
      )}
    </div>
  );
}

function SeloSituacao({ linha }: { linha: Linha }) {
  const r = linha.resultado;
  if (linha.enviando) return <Selo tom="neutro" icone={Loader2} className="[&_svg]:animate-spin">Conferindo</Selo>;
  if (!r) return <Selo tom="neutro" icone={CircleDashed}>Aguardando</Selo>;
  switch (r.situacao) {
    case "adicionado": return <Selo tom="ok" icone={CheckCircle2}>{ACAO[r.acao ?? "criada"] ?? "Adicionado"}</Selo>;
    case "existente": return <Selo tom="neutro" icone={CheckCircle2}>Já cadastrado</Selo>;
    case "precisa_senha": return <Selo tom="alerta" icone={KeyRound}>Falta a senha</Selo>;
    case "senha_errada": return <Selo tom="erro" icone={KeyRound}>Senha incorreta</Selo>;
    default: return <Selo tom="erro" icone={ShieldX}>Não adicionado</Selo>;
  }
}

function LinhaCertificado({ linha, mudar, validar }: { linha: Linha; mudar: (d: Partial<Linha>) => void; validar: () => void }) {
  const r = linha.resultado;
  const pedeSenha = r && (r.situacao === "precisa_senha" || r.situacao === "senha_errada");
  return (
    <li className="grid gap-3 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start">
      <div className="min-w-0">
        <div className="flex min-w-0 items-start gap-2">
          <FileKey2 className="mt-0.5 size-4 shrink-0 text-texto-2" aria-hidden />
          <p className="min-w-0 text-sm font-medium [overflow-wrap:anywhere]">{linha.nome}</p>
        </div>
        {r?.empresa && (
          <p className="mt-1 pl-6 text-sm">
            <Link to={`/empresas/${r.empresa.id}?empresa=${r.empresa.id}`} className="text-destaque hover:underline">{r.empresa.razao_social}</Link>
            <span className="ml-1.5 font-num text-xs text-texto-2">{r.empresa.cnpj_formatado}</span>
          </p>
        )}
        {!r?.empresa && r?.titular && (
          <p className="mt-1 pl-6 text-sm text-texto-2">{r.titular}{r.tipo && <span className="ml-1.5 text-xs">({r.tipo})</span>}</p>
        )}
        {r?.validade && (r.situacao === "adicionado" || r.situacao === "existente") && (
          <p className="mt-0.5 pl-6 text-xs text-texto-2">Válido até {formatarData(r.validade)}{r.senha_do_nome && " · senha lida do nome do arquivo"}</p>
        )}
        {r && r.filiais.length > 0 && (
          <div className="mt-1.5 pl-6 text-xs text-texto-2">
            Também usado em:{" "}
            {r.filiais.map((f, i) => (
              <span key={f.id}>{i > 0 && ", "}
                <Link to={`/empresas/${f.id}?empresa=${f.id}`} className="text-destaque hover:underline">{f.razao_social}</Link>{" "}
                <span className="font-num">{f.cnpj_formatado}</span>
              </span>
            ))}
          </div>
        )}
        {r?.mensagem && (
          <p className={cn("mt-1 flex items-start gap-1.5 pl-6 text-xs", r.situacao === "erro" || r.situacao === "senha_errada" ? "text-rejeitada" : "text-texto-2")}>
            {(r.situacao === "erro") && <AlertTriangle className="mt-px size-3.5 shrink-0" aria-hidden />}
            <span>{r.mensagem}</span>
          </p>
        )}
        {pedeSenha && (
          <form className="mt-2 pl-6" onSubmit={(e) => { e.preventDefault(); (e.currentTarget.elements.namedItem("senha") as HTMLInputElement | null)?.blur(); }}>
            <label className="sr-only" htmlFor={`senha-${linha.id}`}>Senha do certificado {linha.nome}</label>
            <Input id={`senha-${linha.id}`} name="senha" type="password" autoComplete="off" placeholder="Senha do certificado"
              value={linha.senha} disabled={linha.enviando} onChange={(e) => mudar({ senha: e.target.value })} onBlur={validar}
              aria-invalid={r?.situacao === "senha_errada"} className="max-w-xs" />
          </form>
        )}
      </div>
      <div className="pl-6 sm:pl-0"><SeloSituacao linha={linha} /></div>
    </li>
  );
}
