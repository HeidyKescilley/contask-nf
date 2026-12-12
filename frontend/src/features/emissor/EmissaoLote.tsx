import { useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, BadgeCheck, CheckCircle2, CircleSlash, Download, FileSpreadsheet, Layers, ListChecks, Loader2, RotateCcw,
  Square, Upload, XCircle,
} from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso } from "@/components/ui/campos";
import { api, apiForm } from "@/lib/api";
import { useEmpresasEmissoras, type CorpoEmissao, type EmpresaEmissora, type NotaEmitida } from "@/lib/emissor";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import { formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasEmissor } from "./Abas";

interface LinhaLote {
  linha: number;
  situacao: "ok" | "alerta" | "erro";
  problemas: string[];
  alertas: string[];
  corpo: (CorpoEmissao & { empresa_id: number }) | null;
  competencia: string | null;
  tomador: string | null;
  tomador_doc: string | null;
  servico: string | null;
  valor: number;
  desconto: number;
  retencoes: number;
  iss_retido: boolean;
  liquido: number;
}

interface AnaliseLote {
  tipo: "cadastrado" | "codigos";
  ambiente: 1 | 2 | null;
  avisos: string[];
  linhas: LinhaLote[];
  resumo: {
    total: number; validas: number; com_erro: number; com_alerta: number; valor: number; desconto: number;
    retencoes: number; liquido: number; iss_retido: number; tomadores: number; sem_tomador: number; competencias: string[];
  };
}

type Resultado = { estado: "enviando" | "autorizada" | "rejeitada" | "pendente" | "erro"; mensagem?: string; nota?: NotaEmitida };

const dataBR = (iso: string | null) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "—");

export function EmissaoLote() {
  const { empresa: selecionada, carregando } = useEmpresaSelecionada();
  const empresas = useEmpresasEmissoras();
  const empresa = empresas.data?.find((e) => e.id === selecionada?.id) ?? null;
  return (
    <>
      <Cabecalho titulo="Emissor de NFS-e" descricao="Emita várias notas de uma vez a partir de uma planilha: cada linha é uma nota." />
      <AbasEmissor empresaId={selecionada?.id} />
      {(empresas.isLoading || carregando) && <Esqueleto className="h-80 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {empresas.data && !carregando && (
        !selecionada ? <EstadoSemEmpresa icone={Layers} />
          : !empresa || !empresa.emite_nfse ? (
            <EstadoVazio icone={Layers} titulo="A empresa selecionada não emite NFS-e pelo Contask"
              acao={<Button variante="primario" asChild><Link to={`/emissor/empresas/${selecionada.id}?empresa=${selecionada.id}`}>Configurar emissão</Link></Button>}>
              Escolha outra empresa no topo da página ou marque esta como emissora.
            </EstadoVazio>
          ) : <Lote key={empresa.id} empresa={empresa} />
      )}
    </>
  );
}

function Passo({ n, titulo, children, acao }: { n: number; titulo: string; children: ReactNode; acao?: ReactNode }) {
  return (
    <section className="rounded-xl border border-borda bg-superficie p-5 shadow-1">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-2.5 text-[15px] font-semibold">
          <span className="flex size-6 items-center justify-center rounded-full bg-destaque-suave text-xs font-semibold text-destaque">{n}</span>
          {titulo}
        </h2>
        {acao}
      </div>
      {children}
    </section>
  );
}

function Lote({ empresa }: { empresa: EmpresaEmissora }) {
  const qc = useQueryClient();
  const entrada = useRef<HTMLInputElement>(null);
  const [arquivo, setArquivo] = useState<string | null>(null);
  const [analisando, setAnalisando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [analise, setAnalise] = useState<AnaliseLote | null>(null);
  const [comAlerta, setComAlerta] = useState(false);
  const [soProblemas, setSoProblemas] = useState(false);
  const [resultados, setResultados] = useState<Record<number, Resultado>>({});
  const [emitindo, setEmitindo] = useState(false);
  const parar = useRef(false);
  const [arrastando, setArrastando] = useState(false);

  const base = `/api/emissor/empresas/${empresa.id}/lote`;

  async function enviar(f: File) {
    setArquivo(f.name); setErro(null); setAnalise(null); setResultados({}); setComAlerta(false); setSoProblemas(false);
    setAnalisando(true);
    try {
      setAnalise(await apiForm<AnaliseLote>(`${base}/analisar`, { arquivo: f }));
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setAnalisando(false);
      if (entrada.current) entrada.current.value = "";
    }
  }

  // Entram no lote as prontas e, se marcado, as com alerta; o resumo mostra exatamente essas
  const doLote = (analise?.linhas ?? []).filter((l) => l.corpo && (l.situacao === "ok" || (comAlerta && l.situacao === "alerta")));
  const somar = (k: "valor" | "desconto" | "retencoes" | "liquido") => doLote.reduce((s, l) => s + l[k], 0);
  const competencias = [...new Set(doLote.map((l) => l.competencia ?? ""))].filter(Boolean).sort();
  const docs = new Set(doLote.filter((l) => l.tomador_doc).map((l) => l.tomador_doc));
  const semTomador = doLote.filter((l) => !l.tomador_doc).length;
  const comIssRetido = doLote.filter((l) => l.iss_retido).length;
  const aEmitir = doLote.filter((l) => resultados[l.linha]?.estado !== "autorizada" && resultados[l.linha]?.estado !== "pendente");
  const valorAEmitir = aEmitir.reduce((s, l) => s + l.valor, 0);
  const producao = analise?.ambiente === 1;
  const terminou = Object.keys(resultados).length > 0 && !emitindo;

  async function emitir() {
    if (!aEmitir.length) return;
    const ok = await confirmar({
      titulo: `Emitir ${aEmitir.length} ${aEmitir.length === 1 ? "nota" : "notas"}?`,
      mensagem: `${nomeExibicao(empresa)} · total de ${moeda(valorAEmitir)}. `
        + (producao ? "Produção: as notas têm valor fiscal e só podem ser desfeitas por cancelamento." : "Homologação: as notas não têm valor fiscal."),
      acao: producao ? "Emitir com valor fiscal" : "Emitir em homologação",
    });
    if (!ok) return;
    parar.current = false;
    setEmitindo(true);
    let autorizadas = 0, falhas = 0;
    for (const l of aEmitir) {
      if (parar.current) break;
      setResultados((r) => ({ ...r, [l.linha]: { estado: "enviando" } }));
      let res: Resultado;
      try {
        const n = await api<NotaEmitida>("/api/emissor/notas", { method: "POST", body: JSON.stringify(l.corpo), headers: { "X-Contask-Origem": "lote" } });
        const estado = n.situacao === "autorizada" ? "autorizada" : n.situacao === "rejeitada" ? "rejeitada" : "pendente";
        res = { estado, nota: n, mensagem: estado === "rejeitada" ? n.mensagem ?? "A Sefin recusou a nota." : undefined };
      } catch (e) {
        res = { estado: "erro", mensagem: (e as Error).message };
      }
      if (res.estado === "autorizada") autorizadas++;
      else if (res.estado !== "pendente") falhas++;
      setResultados((r) => ({ ...r, [l.linha]: res }));
    }
    setEmitindo(false);
    qc.invalidateQueries({ queryKey: ["emissor"] });
    qc.invalidateQueries({ queryKey: ["notas"] });
    if (parar.current) toast.info("Emissão interrompida. As notas que faltam podem ser emitidas depois.");
    else if (falhas) toast.warning(`${autorizadas} autorizada(s) e ${falhas} com problema. Veja a coluna Resultado.`);
    else toast.success(`${autorizadas} ${autorizadas === 1 ? "nota autorizada" : "notas autorizadas"}.`);
  }

  const feitas = Object.values(resultados).filter((r) => r.estado !== "enviando").length;
  const total = Object.keys(resultados).length;
  const linhasVisiveis = (analise?.linhas ?? []).filter((l) => !soProblemas || l.situacao !== "ok"
    || ["rejeitada", "erro"].includes(resultados[l.linha]?.estado ?? ""));

  return (
    <div className="space-y-4">
      <Passo n={1} titulo="Baixe a planilha modelo">
        <p className="mb-3 text-sm text-texto-2">Escolha o modelo. Os dois já vêm com duas linhas de exemplo (em amarelo), que devem ser apagadas antes de importar.</p>
        <div className="grid gap-3 md:grid-cols-2">
          <Modelo href={`${base}/modelo?tipo=cadastrado`} titulo="Com serviço cadastrado"
            texto={empresa.servicos ? `Cada linha escolhe um dos ${empresa.servicos} serviço(s) cadastrado(s) da empresa. Os códigos vêm do cadastro e não aparecem na planilha; as colunas de obra, evento ou imóvel só aparecem se algum serviço exigir.`
              : "A empresa ainda não tem serviço cadastrado: cadastre em Empresas emissoras ou use o modelo com códigos."} />
          <Modelo href={`${base}/modelo?tipo=codigos`} titulo="Com os códigos do serviço"
            texto="Cada linha traz os códigos (tributação nacional, NBS e, quando a empresa exige, código municipal e IBS/CBS), com colunas opcionais de obra, evento e imóvel. Útil para serviços variados." />
        </div>
        <p className="mt-3 text-xs text-texto-2">Competência em branco = data de hoje. Tomador PJ: basta o CNPJ (nome, endereço e e-mail vêm da Receita). Com o CEP, rua, bairro e município são completados sozinhos.
          {" "}Quando um serviço exige obra, evento ou imóvel (ex.: locação), a planilha traz essas colunas. Tomador no exterior: use Emitir nota.</p>
      </Passo>

      <Passo n={2} titulo="Importe a planilha preenchida">
        <input ref={entrada} type="file" accept=".xlsx,.xlsm" className="sr-only" aria-label="Planilha de notas"
          onChange={(ev) => ev.target.files?.[0] && enviar(ev.target.files[0])} />
        <button type="button" disabled={analisando || emitindo} onClick={() => entrada.current?.click()}
          onDragOver={(ev) => { ev.preventDefault(); setArrastando(true); }} onDragLeave={() => setArrastando(false)}
          onDrop={(ev) => { ev.preventDefault(); setArrastando(false); const f = ev.dataTransfer.files?.[0]; if (f) enviar(f); }}
          className={cn("flex w-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-borda px-4 py-8 text-center transition-colors hover:border-destaque/50 hover:bg-destaque-suave/40 disabled:opacity-60",
            arrastando && "border-destaque bg-destaque-suave/60")}>
          {analisando ? <Loader2 className="size-6 animate-spin text-destaque" aria-hidden /> : <Upload className="size-6 text-texto-2" aria-hidden />}
          <span className="text-sm font-medium">{analisando ? `Conferindo ${arquivo}…` : arquivo ? "Importar outra planilha" : "Clique ou arraste a planilha .xlsx aqui"}</span>
          <span className="text-xs text-texto-2">{analisando ? "Cada linha passa pelas mesmas regras da tela de emissão. Nada é enviado à Sefin." : "Até 500 notas, 5 MB."}</span>
        </button>
        {erro && <div className="mt-3"><Aviso tom="erro">{erro}</Aviso></div>}
      </Passo>

      {analise && (
        <Passo n={3} titulo="Resumo da apuração" acao={<span className="text-sm text-texto-2">{arquivo}</span>}>
          <div className="space-y-3">
            {analise.ambiente === 1 && <Aviso tom="info"><strong>Produção.</strong> As notas deste lote terão valor fiscal.</Aviso>}
            {analise.avisos.map((a) => <Aviso key={a}>{a}</Aviso>)}
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Numero rotulo="Notas no lote" valor={`${doLote.length} de ${analise.resumo.total}`}
                detalhe={[analise.resumo.com_erro && `${analise.resumo.com_erro} com erro`,
                  analise.resumo.com_alerta && !comAlerta && `${analise.resumo.com_alerta} com alerta`].filter(Boolean).join(" e ")
                  + (analise.resumo.com_erro || (analise.resumo.com_alerta && !comAlerta) ? " (fora do lote)" : "todas as linhas")} />
              <Numero rotulo="Valor dos serviços" valor={moeda(somar("valor"))}
                detalhe={somar("desconto") ? `desconto de ${moeda(somar("desconto"))}` : "sem desconto"} />
              <Numero rotulo="Retenções federais" valor={moeda(somar("retencoes"))}
                detalhe={comIssRetido ? `${comIssRetido} com ISS retido (calculado pela Sefin)` : "sem ISS retido"} />
              <Numero rotulo="Valor líquido" valor={moeda(somar("liquido"))} detalhe={comIssRetido ? "antes do ISS retido" : "valor a receber"} />
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-texto-2">
              <span>Competência: <strong className="text-texto">{competencias.map(dataBR).join(", ") || "—"}</strong></span>
              <span>Tomadores: <strong className="text-texto">{docs.size}</strong>{semTomador ? ` + ${semTomador} nota(s) sem tomador` : ""}</span>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <label className="flex cursor-pointer items-center gap-2 text-sm">
                <input type="checkbox" className="size-4 accent-destaque" checked={soProblemas} onChange={(ev) => setSoProblemas(ev.target.checked)} />
                Mostrar só as linhas com erro ou alerta
              </label>
              {analise.resumo.com_alerta > 0 && (
                <label className="flex cursor-pointer items-center gap-2 text-sm">
                  <input type="checkbox" className="size-4 accent-destaque" checked={comAlerta} disabled={emitindo}
                    onChange={(ev) => setComAlerta(ev.target.checked)} />
                  Emitir também as {analise.resumo.com_alerta} linha(s) com alerta
                </label>
              )}
            </div>

            <div className="overflow-x-auto rounded-xl border border-borda">
              <table className="w-full min-w-[860px] text-sm">
                <thead className="bg-superficie-2/60 text-left text-xs text-texto-2">
                  <tr>
                    <th className="px-3 py-2 font-medium">Linha</th>
                    <th className="px-3 py-2 font-medium">Conferência</th>
                    <th className="px-3 py-2 font-medium">Competência</th>
                    <th className="px-3 py-2 font-medium">Tomador</th>
                    <th className="px-3 py-2 font-medium">Serviço</th>
                    <th className="px-3 py-2 text-right font-medium">Valor</th>
                    <th className="px-3 py-2 text-right font-medium">Líquido</th>
                    {total > 0 && <th className="px-3 py-2 font-medium">Resultado</th>}
                  </tr>
                </thead>
                <tbody>
                  {linhasVisiveis.map((l) => (
                    <tr key={l.linha} className="border-t border-borda align-top">
                      <td className="px-3 py-2 font-num text-texto-2">{l.linha}</td>
                      <td className="px-3 py-2">
                        {l.situacao === "ok" ? <Selo tom="ok" icone={CheckCircle2}>Pronta</Selo>
                          : l.situacao === "alerta" ? <Selo tom="alerta" icone={AlertTriangle}>Alerta</Selo>
                            : <Selo tom="erro" icone={XCircle}>Erro</Selo>}
                        {[...l.problemas, ...l.alertas].map((p) => <p key={p} className="mt-1 max-w-xs text-xs text-texto-2">{p}</p>)}
                      </td>
                      <td className="px-3 py-2 font-num">{dataBR(l.competencia)}</td>
                      <td className="px-3 py-2">
                        {l.tomador ? <><span className="block">{l.tomador}</span><span className="font-num text-xs text-texto-2">{formatarDoc(l.tomador_doc ?? "")}</span></>
                          : l.corpo ? <span className="text-texto-2">Sem tomador</span> : "—"}
                      </td>
                      <td className="px-3 py-2 text-texto-2">{l.servico ?? "—"}</td>
                      <td className="px-3 py-2 text-right font-num">{l.corpo ? moeda(l.valor) : "—"}</td>
                      <td className="px-3 py-2 text-right font-num">{l.corpo ? moeda(l.liquido) : "—"}</td>
                      {total > 0 && <td className="px-3 py-2"><SeloResultado r={resultados[l.linha]} /></td>}
                    </tr>
                  ))}
                  {!linhasVisiveis.length && (
                    <tr><td colSpan={8} className="px-3 py-6 text-center text-sm text-texto-2">Nenhuma linha com erro ou alerta.</td></tr>
                  )}
                </tbody>
              </table>
            </div>

            {total > 0 && (
              <div role="status" className="space-y-1.5">
                <div className="flex justify-between text-sm">
                  <span>{emitindo ? `Emitindo ${Math.min(feitas + 1, total)} de ${total}…` : `${feitas} de ${total} enviada(s).`}</span>
                  <span className="text-texto-2">
                    {Object.values(resultados).filter((r) => r.estado === "autorizada").length} autorizada(s)
                  </span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-superficie-2">
                  <div className="h-full rounded-full bg-destaque transition-all" style={{ width: `${(feitas / total) * 100}%` }} />
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              {terminou && <Button asChild><Link to={`/emissor?empresa=${empresa.id}`}><ListChecks />Ver as notas emitidas</Link></Button>}
              {emitindo ? (
                <Button onClick={() => { parar.current = true; }}><Square />Parar depois desta nota</Button>
              ) : (
                <Button variante="primario" tamanho="grande" disabled={!aEmitir.length} onClick={emitir}>
                  {terminou && aEmitir.length ? <RotateCcw /> : <BadgeCheck />}
                  {aEmitir.length
                    ? `${terminou ? "Emitir as que faltam" : "Emitir"} ${aEmitir.length} ${aEmitir.length === 1 ? "nota" : "notas"} (${moeda(valorAEmitir)})`
                    : terminou ? "Lote concluído" : "Nenhuma nota pronta para emitir"}
                </Button>
              )}
            </div>
          </div>
        </Passo>
      )}
    </div>
  );
}

function Modelo({ href, titulo, texto }: { href: string; titulo: string; texto: string }) {
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-borda p-4">
      <div className="flex items-start gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-autorizada-suave text-autorizada"><FileSpreadsheet className="size-5" aria-hidden /></span>
        <div className="min-w-0">
          <p className="text-sm font-medium">{titulo}</p>
          <p className="mt-0.5 text-sm text-texto-2">{texto}</p>
        </div>
      </div>
      <Button asChild className="self-start"><a href={href} download><Download />Baixar planilha .xlsx</a></Button>
    </div>
  );
}

function Numero({ rotulo, valor, detalhe }: { rotulo: string; valor: string; detalhe: string }) {
  return (
    <div className="rounded-xl border border-borda p-3.5">
      <p className="text-xs text-texto-2">{rotulo}</p>
      <p className="mt-1 font-num text-lg font-semibold">{valor}</p>
      <p className="mt-0.5 text-xs text-texto-2">{detalhe}</p>
    </div>
  );
}

function SeloResultado({ r }: { r?: Resultado }) {
  if (!r) return <span className="text-xs text-texto-2">—</span>;
  if (r.estado === "enviando") return <Selo tom="destaque" icone={Loader2} className="[&_svg]:animate-spin">Enviando</Selo>;
  if (r.estado === "autorizada") {
    return (
      <div>
        <Selo tom="ok" icone={BadgeCheck}>Autorizada</Selo>
        {r.nota?.numero_nfse && <p className="mt-1 font-num text-xs text-texto-2">NFS-e nº {r.nota.numero_nfse}</p>}
      </div>
    );
  }
  if (r.estado === "pendente") return <Selo tom="neutro" icone={Loader2}>Em processamento</Selo>;
  return (
    <div>
      <Selo tom="erro" icone={CircleSlash}>{r.estado === "rejeitada" ? "Recusada" : "Não enviada"}</Selo>
      {r.mensagem && <p className="mt-1 max-w-xs text-xs text-texto-2">{r.mensagem}</p>}
      {r.nota && <Link className="mt-1 block text-xs font-medium text-destaque hover:underline" to={`/emissor/emitir?nota=${r.nota.id}&empresa=${r.nota.empresa_id}`}>Corrigir e reenviar</Link>}
    </div>
  );
}
