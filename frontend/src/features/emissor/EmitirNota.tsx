import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle, Building2, CheckCircle2, ChevronDown, Download, FileSearch, FileText, Loader2, Pencil, Plus, ShieldCheck, Repeat, RotateCcw, Save, Search, Send,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Copiar } from "@/components/Copiar";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Painel } from "@/features/empresas/Passos";
import { api } from "@/lib/api";
import {
  TEXTO_PROCON, TEXTO_SIMPLES, VARIAVEIS, abrirPrevia, corpoAviso, aplicarVariaveis, apenasDigitos, arredondar, codigosIguais, escreverValor, lerValor, mascararCep,
  proximaData, useAtualizarEmissor, useEmpresasEmissoras, useServicos, variaveisDesconhecidas,
  MOTIVOS_SUBSTITUICAO, CST_PISCOFINS, TIPOS_IMUNIDADE, TRIBUTACAO_ISS, type PisCofins,
  type CodigosServico, type ConsultaTomador, type CorpoEmissao, type EmpresaEmissora, type ModeloAdn, type NotaEmitida, type Rascunho,
  type Recorrente, type Servico, type Tomador,
} from "@/lib/emissor";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import { CONTRATE, useTesteGratis } from "@/lib/sessao";
import { formatarDoc, mascararCnpj } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { cn } from "@/lib/utils";
import { AbasEmissor } from "./Abas";
import { CamposMunicipio } from "./CamposMunicipio";
import { CamposEspeciais, CamposOperacao, ENTES, TIPOS_OPERACAO, operacaoCorpo, problemasOperacao, especiaisCorpo, especiaisDe, especiaisVazio, gruposPedidos, problemasEspeciais, type EspeciaisForm } from "./CamposEspeciais";
import { CamposIbsCbs } from "./CamposIbsCbs";
import {
  CamposMateriais, aceitaMateriais, materiaisCorpo, materiaisDe, materiaisVazio, problemasMateriais, resumoMateriais, valorMateriais,
  type MateriaisForm,
} from "./CamposMateriais";
import { ValidacaoDialog, validarNota, type ResultadoValidacao } from "./ValidacaoNota";
import {
  CamposComercioExterior, CamposTomadorExterior, comexCorpo, comexDe, comexVazio, ehExterior, problemasComex, problemasExterior,
  type ComexForm,
} from "./TomadorExterior";
import { AvisoRecorrencia, ChipsVariaveis, EnvioWhatsappRecorrencia } from "./AvisoRecorrencia";
import { HabilitarEmissao } from "./HabilitarEmissao";
import { ServicoDialog } from "./ServicoDialog";

const RETENCOES = [
  { id: "ret_pis", rotulo: "PIS", padrao: 0.65 },
  { id: "ret_cofins", rotulo: "COFINS", padrao: 3 },
  { id: "ret_csll", rotulo: "CSLL", padrao: 1 },
  { id: "ret_irrf", rotulo: "IRRF", padrao: 1.5 },
  { id: "ret_cp", rotulo: "INSS", padrao: 11 },
] as const;
type IdRet = (typeof RETENCOES)[number]["id"];

/** Retenção guardada em R$ (nota, rascunho, recorrência) -> alíquota sobre o valor do serviço, para o formulário. */
function aliquotaDe(retido: number | null | undefined, valorServico: number): string {
  if (!retido || !(valorServico > 0)) return "";
  return escreverValor(Math.round((retido / valorServico) * 10000) / 100);
}
const aliquotasDe = (d: Partial<Record<IdRet, number | string | null>>, valorServico: number) =>
  Object.fromEntries(RETENCOES.map((r) => [r.id, aliquotaDe(Number(d[r.id] ?? 0), valorServico)])) as Record<IdRet, string>;

const TOMADOR_VAZIO: Tomador = { documento: "", nome: "", inscricao_municipal: "", cep: "", cod_municipio: "", municipio: "",
  uf: "", logradouro: "", numero: "", complemento: "", bairro: "", telefone: "", email: "" };

export interface DadosRecorrencia {
  nome: string; dia: string; competencia: "atual" | "anterior"; ativa: boolean;
  /** envio por e-mail assim que a nota for autorizada */
  email_enviar: boolean; email_para: string; email_mensagem: string; email_assunto: string;
  /** DANFSe ao tomador pelo WhatsApp do Contask (vazio = telefone do tomador) */
  whatsapp_enviar: boolean; whatsapp_para: string;
  /** aviso de nota emitida, por e-mail e/ou WhatsApp, a quem cuida da recorrência */
  aviso_ativo: boolean; aviso_email: string; aviso_whatsapp: string; aviso_anexo: boolean;
}

export interface Form {
  servicoId: number | null;
  /** códigos da nota duplicada: usados quando não há serviço cadastrado igual */
  servicoNota: CodigosServico | null;
  localPrestacao: string;
  descricao: string;
  competencia: string;
  valor: string;
  desconto: string;
  semTomador: boolean;
  /** tomador no exterior (NIF, país e endereço no exterior; a nota leva o grupo de comércio exterior) */
  exterior: boolean;
  comex: ComexForm;
  tomador: Tomador;
  salvarTomador: boolean;
  issRetido: boolean;
  aliquota: string;
  /** Alíquotas das retenções federais (%, sobre o valor do serviço); o valor em R$ é calculado. */
  ret: Record<IdRet, string>;
  info: string;
  textoSimples: boolean;
  textoProcon: boolean;
  /** texto fixo da empresa (cadastro do emissor) */
  textoFixo: boolean;
  /** IBS/CBS escolhidos nesta nota; em branco, valem os do serviço */
  cindop: string;
  cclasstrib: string;
  /** PIS/COFINS (fora do Simples): CST e alíquotas; CST em branco = 00, como antes */
  pcCst: string;
  pcAliqPis: string;
  pcAliqCofins: string;
  /** obra, evento e imóvel: só os que o código do serviço pede vão na nota */
  especiais: EspeciaisForm;
  /** materiais da obra fora da base do ISS (itens 7.02 e 7.05) */
  materiais: MateriaisForm;
  /** tribISSQN escolhido (vazio: automático pelo código e pela exportação) e o tipo de imunidade */
  tribIss: string;
  tipoImunidade: string;
}

const aliqTxt = (v: number | string | null | undefined) => (v === null || v === undefined || v === "" ? "" : escreverValor(Number(v)));
const pisCofinsDe = (p: PisCofins | null | undefined) =>
  ({ pcCst: p?.cst ?? "", pcAliqPis: aliqTxt(p?.aliq_pis), pcAliqCofins: aliqTxt(p?.aliq_cofins) });

export function hoje() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function vazio(): Form {
  return { servicoId: null, servicoNota: null, localPrestacao: "", descricao: "", competencia: hoje(), valor: "", desconto: "", semTomador: false,
    exterior: false, comex: comexVazio(), tomador: TOMADOR_VAZIO, salvarTomador: true, issRetido: false, aliquota: "",
    ret: { ret_pis: "", ret_cofins: "", ret_csll: "", ret_irrf: "", ret_cp: "" }, info: "", textoSimples: true, textoProcon: true, textoFixo: true,
    cindop: "", cclasstrib: "", pcCst: "", pcAliqPis: "", pcAliqCofins: "", especiais: especiaisVazio(),
    materiais: materiaisVazio(), tribIss: "", tipoImunidade: "" };
}

const doTomador = (t: Partial<Tomador> | null | undefined): Tomador =>
  t ? { ...TOMADOR_VAZIO, ...Object.fromEntries(Object.entries(t).map(([k, v]) => [k, v ?? ""])) } as Tomador : TOMADOR_VAZIO;
const v2 = (x: number | null | undefined) => (x ? escreverValor(x) : "");

type CodigosSoltos = { [K in keyof CodigosServico]?: CodigosServico[K] | null };
function codigosDe(x: CodigosSoltos | null | undefined): CodigosServico | null {
  if (!x?.ctribnac || !x.cnbs) return null;
  return { ctribnac: x.ctribnac, cnbs: x.cnbs, ctribmun: x.ctribmun || null, cindop: x.cindop || null, cclasstrib: x.cclasstrib || null,
    ctribnac_formatado: x.ctribnac_formatado ?? null, ctribnac_descricao: x.ctribnac_descricao ?? null,
    cnbs_formatado: x.cnbs_formatado ?? null, cnbs_descricao: x.cnbs_descricao ?? null };
}

/** Nota já emitida -> formulário. Para duplicar, a competência volta para hoje. */
export function daNota(n: NotaEmitida | ModeloAdn, duplicar = false): Form {
  // Nota sem nenhum texto legal (anterior a eles ou de outro emissor): ao duplicar, vale o padrão (marcados)
  const padrao = duplicar && !n.texto_simples && !n.texto_procon;
  return { servicoId: n.servico_id, servicoNota: codigosDe(n), localPrestacao: n.cod_municipio_prestacao ?? "",
    descricao: n.descricao, competencia: duplicar || !n.competencia ? hoje() : n.competencia,
    valor: escreverValor(n.valor_servico), desconto: v2(n.desconto), semTomador: !n.tomador, tomador: doTomador(n.tomador),
    exterior: ehExterior(n.tomador), comex: comexDe(n.comercio_exterior),
    salvarTomador: true, issRetido: n.iss_retido, aliquota: n.aliquota_iss ? escreverValor(n.aliquota_iss) : "",
    ret: aliquotasDe(n, n.valor_servico),
    info: n.info_usuario ?? "", textoSimples: padrao || n.texto_simples, textoProcon: padrao || n.texto_procon,
    // Duplicar: o texto fixo vale (inclusive de notas anteriores a ele); corrigir ou substituir: como estava
    textoFixo: duplicar || (n.texto_fixo ?? true),
    // os códigos IBS/CBS da nota original (inclusive os escolhidos só nela)
    cindop: n.cindop ?? "", cclasstrib: n.cclasstrib ?? "", ...pisCofinsDe(n.piscofins), especiais: especiaisDe(n, duplicar),
    // Ao duplicar, os materiais ficam de fora: cada nota tem os seus (a mesma nota de compra não se deduz duas vezes)
    materiais: duplicar ? materiaisVazio() : materiaisDe(n.materiais),
    tribIss: n.tributacao_iss ?? "", tipoImunidade: n.tipo_imunidade ?? "" };
}

/** Corpo salvo (rascunho ou recorrência) -> formulário. */
export function doCorpo(d: CorpoEmissao): Form {
  const base = vazio();
  const v = (x: string | null | undefined) => {
    const n = lerValor(x ?? "");
    return isNaN(n) || n === 0 ? "" : escreverValor(n);
  };
  return {
    ...base, servicoId: d.servico_id ?? null, servicoNota: codigosDe(d.servico), localPrestacao: d.cod_municipio_prestacao ?? "",
    descricao: d.descricao ?? "", competencia: d.competencia ?? base.competencia,
    valor: v(d.valor), desconto: v(d.desconto), semTomador: d.tomador === null, tomador: doTomador(d.tomador),
    exterior: ehExterior(d.tomador), comex: comexDe(d.comercio_exterior),
    salvarTomador: d.salvar_tomador ?? true, issRetido: !!d.iss_retido, aliquota: v(d.aliquota_iss),
    ret: aliquotasDe(Object.fromEntries(RETENCOES.map((r) => [r.id, lerValor(d[r.id] ?? "") || 0])), lerValor(d.valor ?? "")),
    info: d.info_complementar ?? "", textoSimples: d.texto_simples ?? true, textoProcon: d.texto_procon ?? true,
    textoFixo: d.texto_fixo ?? true,
    cindop: d.cindop ?? "", cclasstrib: d.cclasstrib ?? "", ...pisCofinsDe(d.piscofins), especiais: especiaisDe(d),
    materiais: materiaisDe(d.materiais), tribIss: d.tributacao_iss ?? "", tipoImunidade: d.tipo_imunidade ?? "",
  };
}

const num = (s: string) => { const n = lerValor(s); return isNaN(n) ? 0 : n; };

/** Nota que a emissão vai substituir (grupo subst da DPS). */
export interface AlvoSubstituicao {
  nota_id?: number;
  nota_adn_id?: number;
  numero_nfse: string | null;
  chave: string | null;
  situacao: string | null;
}

export function EmitirNota() {
  const [params] = useSearchParams();
  const id = (k: string) => Number(params.get(k)) || null;
  const notaId = id("nota");          // rejeitada/pendente: corrigir e reenviar com o mesmo número
  const duplicarId = id("duplicar");  // nota do Contask
  const duplicarAdn = id("duplicar_adn");
  const rascunhoId = id("rascunho");
  const substituirId = id("substituir");          // substituir nota do Contask
  const substituirAdn = id("substituir_adn");     // substituir nota emitida fora do Contask (ADN)
  const { empresa: selecionada, carregando } = useEmpresaSelecionada();
  const empresas = useEmpresasEmissoras();

  const fonteId = notaId ?? duplicarId ?? substituirId;
  const adnId = duplicarAdn ?? substituirAdn;
  const original = useQuery({
    queryKey: ["emissor", "nota", fonteId],
    queryFn: () => api<NotaEmitida>(`/api/emissor/notas/${fonteId}`),
    enabled: fonteId !== null,
  });
  const modelo = useQuery({
    queryKey: ["emissor", "modelo-adn", selecionada?.id, adnId],
    queryFn: () => api<ModeloAdn>(`/api/emissor/empresas/${selecionada!.id}/notas/adn/${adnId}/modelo`),
    enabled: adnId !== null && !!selecionada,
  });
  const rascunho = useQuery({
    queryKey: ["emissor", "rascunho", rascunhoId],
    queryFn: () => api<Rascunho>(`/api/emissor/rascunhos/${rascunhoId}`),
    enabled: rascunhoId !== null,
  });

  // O prestador é a empresa da nota/rascunho de origem ou, numa nota nova, a selecionada no topo
  const empresaId = original.data?.empresa_id ?? rascunho.data?.empresa_id ?? modelo.data?.empresa_id ?? selecionada?.id ?? null;
  const empresa = empresas.data?.find((e) => e.id === empresaId) ?? null;
  const fontes = [original, modelo, rascunho];
  const carregandoFonte = fontes.some((q) => q.isLoading);
  const erroFonte = fontes.find((q) => q.isError);

  const inicial = useMemo(() => {
    if (original.data) return daNota(original.data, !!duplicarId);
    // Na substituição vem tudo da original, inclusive a competência
    if (modelo.data) return daNota(modelo.data, !substituirAdn);
    if (rascunho.data) return doCorpo(rascunho.data.dados);
    return vazio();
  }, [original.data, modelo.data, rascunho.data, duplicarId, substituirAdn]);

  const substituir: AlvoSubstituicao | null =
    substituirId && original.data ? { nota_id: original.data.id, numero_nfse: original.data.numero_nfse, chave: original.data.chave, situacao: original.data.situacao }
    : substituirAdn && modelo.data ? { nota_adn_id: substituirAdn, numero_nfse: modelo.data.numero_nfse, chave: modelo.data.chave ?? null, situacao: modelo.data.situacao ?? null }
    : null;

  const chave = `${notaId}-${duplicarId}-${duplicarAdn}-${substituirId}-${substituirAdn}-${rascunhoId}-${empresaId}`;
  const titulo = notaId ? "Corrigir e reenviar" : rascunhoId ? "Continuar rascunho" : duplicarId || duplicarAdn ? "Duplicar nota"
    : substituir ? `Substituir a NFS-e nº ${substituir.numero_nfse ?? "-"}: confira os dados, corrija o que precisar e emita a substituta.` : undefined;

  return (
    <>
      <Cabecalho titulo="Emissor de NFS-e" descricao={titulo ?? "Emita a nota pelo Sistema Nacional da NFS-e em poucos passos."} />
      <AbasEmissor empresaId={empresaId} />
      {(empresas.isLoading || carregando || carregandoFonte) && <Esqueleto className="h-96 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {erroFonte && <EstadoErro mensagem={(erroFonte.error as Error).message} />}
      {empresas.data && !carregando && !carregandoFonte && !erroFonte && (
        !empresa || !empresa.emite_nfse ? <HabilitarEmissao empresa={empresa} /> : (
          <Formulario key={chave} empresa={empresa} inicial={inicial} notaInicial={notaId ? original.data ?? null : null}
            rascunhoId={rascunhoId} substituir={substituir} />
        )
      )}
    </>
  );
}

type SecaoId = "substituicao" | "prestador" | "recorrencia" | "tomador" | "servico" | "valores";
interface Problema { secao: SecaoId | null; texto: string }

/** Rola até a seção e põe o foco no primeiro campo dela (o obrigatório vazio, se houver). */
function irParaSecao(id: SecaoId) {
  const el = document.getElementById(`emissao-${id}`);
  if (!el) return;
  el.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  const campos = [...el.querySelectorAll<HTMLInputElement>("input:not([type=checkbox]):not(:disabled), select:not(:disabled), textarea")].filter((c) => c.offsetParent);
  (campos.find((c) => !c.value) ?? campos[0])?.focus({ preventScroll: true });
}

/** Lista do que falta, com atalho para a seção onde se resolve. */
function ListaProblemas({ itens, aoIr }: { itens: Problema[]; aoIr?: () => void }) {
  return (
    <ul className="space-y-1">
      {itens.map((x) => (
        <li key={x.texto} className="flex gap-1.5">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-rejeitada" aria-hidden />
          {x.secao
            ? <button type="button" className="text-left max-sm:py-1.5 hover:text-destaque hover:underline" onClick={() => { aoIr?.(); window.setTimeout(() => irParaSecao(x.secao!), aoIr ? 80 : 0); }}>{x.texto}</button>
            : <span>{x.texto}</span>}
        </li>
      ))}
    </ul>
  );
}

/**
 * Parte opcional do formulário: fechada, mostra em uma linha o que há dentro. `forcar` abre sozinho (falta algo,
 * é obrigatório nesta nota ou já tem valor), e nunca fecha sozinho: nenhum campo some enquanto a pessoa preenche.
 */
export function Recolhivel({ titulo, resumo, forcar, children, className }: {
  titulo: string; resumo: ReactNode; forcar: boolean; children: ReactNode; className?: string;
}) {
  const [aberto, setAberto] = useState(forcar);
  useEffect(() => { if (forcar) setAberto(true); }, [forcar]);
  return (
    <div className={cn("rounded-xl border border-borda", className)}>
      <button type="button" aria-expanded={aberto} onClick={() => setAberto(!aberto)}
        className="flex w-full items-center gap-3 rounded-xl px-4 py-3 text-left transition-colors duration-150 hover:bg-superficie-2/60">
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-medium">{titulo}</span>
          {!aberto && <span className="block text-[13px] text-texto-2">{resumo}</span>}
        </span>
        <span className="hidden shrink-0 text-[13px] font-medium text-destaque sm:inline">{aberto ? "Fechar" : "Preencher ou ver"}</span>
        <ChevronDown className={cn("size-4 shrink-0 text-texto-2 transition-transform", aberto && "rotate-180")} aria-hidden />
      </button>
      {aberto && <div className="px-4 pb-4 pt-1">{children}</div>}
    </div>
  );
}

function Secao({ n, titulo, children, acao, id }: { n: number; titulo: string; children: ReactNode; acao?: ReactNode; id?: SecaoId }) {
  return (
    <section id={id ? `emissao-${id}` : undefined} className="scroll-mt-20 rounded-2xl border border-borda bg-superficie shadow-1 p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <h2 className="flex items-center gap-2.5 whitespace-nowrap text-[15px] font-bold">
          <span className="flex size-6 items-center justify-center rounded-full bg-destaque-suave text-xs font-bold text-destaque">{n}</span>
          {titulo}
        </h2>
        {acao}
      </div>
      {children}
    </section>
  );
}

const CLASSE_TEXTO = estiloTexto;
const dataBR = (d: Date) => d.toLocaleDateString("pt-BR");

export function Formulario({ empresa, inicial, notaInicial = null, rascunhoId = null, recorrencia, substituir = null }: {
  empresa: EmpresaEmissora;
  inicial: Form;
  notaInicial?: NotaEmitida | null;
  rascunhoId?: number | null;
  /** a nota sai como substituta desta */
  substituir?: AlvoSubstituicao | null;
  /** modo recorrência: dados da agenda e a recorrência em edição (se houver) */
  recorrencia?: { dados: DadosRecorrencia; existente: Recorrente | null };
}) {
  const [f, setF] = useState<Form>(inicial);
  const [rec, setRec] = useState<DadosRecorrencia | null>(recorrencia?.dados ?? null);
  const [nota, setNota] = useState<NotaEmitida | null>(notaInicial);  // rejeitada/pendente: reenvio com o mesmo número
  const [rascunho, setRascunho] = useState<number | null>(rascunhoId);
  const [resultado, setResultado] = useState<NotaEmitida | null>(null);
  const [revisar, setRevisar] = useState(false);
  const [novoServico, setNovoServico] = useState(false);
  const [editarServico, setEditarServico] = useState(false);
  const atualizar = useAtualizarEmissor();
  const navegar = useNavigate();
  const modoRec = !!recorrencia;
  const teste = useTesteGratis();
  const [sub, setSub] = useState({ motivo: "99", justificativa: "" });
  // No teste grátis só uma nota pode ser emitida; corrigir e reenviar ou substituir a mesma continua valendo
  const semEmissao = !modoRec && !nota && !substituir?.nota_id && teste.emTeste && teste.emissoesRestantes === 0;

  const producao = empresa.ambiente === 1;
  const servicos = useServicos(empresa.id);
  const cfg = empresa.config;
  const mei = cfg?.op_simples === "2";
  const simples = !!cfg?.simples;
  const precisaAliquota = !!cfg && cfg.op_simples === "3" && cfg.reg_ap_trib_sn === "1" && cfg.reg_esp_trib === "0" && f.issRetido;

  // Serviço único já vem escolhido. Na nota duplicada, o serviço cadastrado só vale se tiver os mesmos códigos dela;
  // senão a nota sai com os códigos da original, sem precisar cadastrar
  useEffect(() => {
    if (!servicos.data) return;
    const nota = f.servicoNota;
    if (nota) {
      const atual = servicos.data.find((s) => s.id === f.servicoId);
      if (!atual || !codigosIguais(atual, nota)) {
        const igual = servicos.data.find((s) => codigosIguais(s, nota));
        setF((a) => ({ ...a, servicoId: igual?.id ?? null }));
      }
      return;
    }
    if (f.servicoId) return;
    if (servicos.data.length === 1 && !f.descricao) escolherServico(servicos.data[0]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [servicos.data]);

  function escolherServico(s: Servico | undefined) {
    setF((a) => ({ ...a, servicoId: s?.id ?? null, descricao: s?.descricao ?? "", cindop: "", cclasstrib: "" }));
  }
  const DA_NOTA = "nota";
  const usaNota = !f.servicoId && !!f.servicoNota;
  const servicoAtual = f.servicoId ? servicos.data?.find((x) => x.id === f.servicoId) ?? null : null;
  const codigosAtuais: Partial<CodigosServico> | null = f.servicoId ? servicoAtual : f.servicoNota;
  // Grupo IBS/CBS na nota: empresa fora do Simples (Sefin) ou ISSNet do DF
  const issnet = empresa.canal === "issnet_df";
  const saoPaulo = empresa.canal === "sao_paulo";
  const mostraIbs = !!cfg?.exige_ibscbs || issnet || saoPaulo;
  const cindopFinal = f.cindop || codigosAtuais?.cindop || "";
  const cclasstribFinal = f.cclasstrib || codigosAtuais?.cclasstrib || "";
  // Obra, evento e imóvel exigidos pelo código do serviço e pelo cIndOp (o imóvel só com o grupo IBS/CBS)
  const grupos = gruposPedidos(codigosAtuais?.ctribnac, cindopFinal, mostraIbs);
  const ctribnacAtual = codigosAtuais?.ctribnac ?? "";
  const operacao = operacaoCorpo(f.especiais.operacao, ctribnacAtual, mostraIbs);
  const codigoServico = (codigosAtuais?.ctribnac ?? "").replace(/^(\d{2})(\d{2})(\d{2})$/, "$1.$2.$3");
  // Tributação do ISSQN: 99.xx.xx é sempre não incidência; exportação vem do comércio exterior; o resto, a escolhida
  const servico99 = (codigosAtuais?.ctribnac ?? "").startsWith("99");
  const exportacaoMarcada = !f.semTomador && f.exterior && f.comex.exportacao;
  const tribEfetiva = servico99 ? "4" : exportacaoMarcada ? "3" : (f.tribIss && f.tribIss !== "3" ? f.tribIss : "1");
  const issRetidoFinal = f.issRetido && tribEfetiva === "1";

  const valor = num(f.valor);
  const desconto = num(f.desconto);
  // Retenções: a pessoa informa a alíquota; o valor em R$ sai dela, sobre o valor do serviço
  const retido = Object.fromEntries(RETENCOES.map((r) => [r.id, mei ? 0 : arredondar(valor * num(f.ret[r.id]) / 100)])) as Record<IdRet, number>;
  const federais = arredondar(RETENCOES.reduce((s, r) => s + retido[r.id], 0));
  // Materiais da obra (7.02 e 7.05): saem só da base do ISS; o valor da nota e o líquido não mudam
  const temMateriais = aceitaMateriais(ctribnacAtual);
  const materiais = temMateriais ? valorMateriais(f.materiais) : 0;
  const baseIss = arredondar(valor - desconto - materiais);
  const issEstimado = issRetidoFinal && precisaAliquota && num(f.aliquota) ? arredondar(baseIss * num(f.aliquota) / 100) : null;
  const liquido = arredondar(valor - desconto - federais - (issEstimado ?? 0));

  const t = f.tomador;
  const doc = apenasDigitos(t.documento);
  const enderecoCompleto = !!(apenasDigitos(t.cep).length === 8 && apenasDigitos(t.cod_municipio ?? "").length === 7 && t.logradouro && t.numero && t.bairro);
  const enderecoParcial = !!(t.cep || t.cod_municipio || t.logradouro || t.numero || t.bairro) && !enderecoCompleto;

  const diaRec = Number(rec?.dia) || 0;
  const proxima = modoRec && diaRec >= 1 && diaRec <= 31 ? proximaData(diaRec) : null;
  const desconhecidas = modoRec ? variaveisDesconhecidas(`${f.descricao} ${f.info}`) : [];
  const desconhecidasEmail = modoRec && rec?.email_enviar ? variaveisDesconhecidas(`${rec.email_assunto} ${rec.email_mensagem}`) : [];

  const problemas: Problema[] = [];
  const falta = (secao: SecaoId | null, ...textos: string[]) => { for (const texto of textos) problemas.push({ secao, texto }); };
  if (empresa.pendencias.length) falta("prestador", ...empresa.pendencias);
  if (semEmissao) falta(null, `A emissão do teste grátis já foi usada. ${CONTRATE}`);
  if (modoRec && teste.emTeste) falta(null, `As notas recorrentes não fazem parte do teste grátis. ${CONTRATE}`);
  if (modoRec) {
    if (!rec?.nome.trim()) falta("recorrencia", "Dê um nome à recorrência.");
    if (!proxima) falta("recorrencia", "Informe o dia da emissão (1 a 31).");
    if (desconhecidas.length) falta("servico", `Variável desconhecida: ${desconhecidas.map((x) => `{${x}}`).join(", ")}.`);
    if (desconhecidasEmail.length) falta("recorrencia", `Variável desconhecida no e-mail: ${desconhecidasEmail.map((x) => `{${x}}`).join(", ")}.`);
    if (rec?.aviso_ativo && !rec.aviso_email.trim() && !rec.aviso_whatsapp.trim()) falta("recorrencia", "Para avisar quando a nota sair, informe um e-mail ou um WhatsApp.");
  }
  if (!f.servicoId && !f.servicoNota) falta("servico", "Escolha o serviço.");
  else if (mostraIbs && (!cindopFinal || !cclasstribFinal)) falta("servico", "Escolha o cIndOp e o cClassTrib (IBS/CBS) da nota.");
  if (issnet && usaNota && !f.servicoNota?.ctribmun) falta("servico", "Informe o código municipal do DF (cTribMun) do serviço.");
  if (saoPaulo && usaNota && (f.servicoNota?.ctribmun ?? "").length !== 5) falta("servico", "Informe o código do serviço na Prefeitura de São Paulo (5 dígitos).");
  if (f.localPrestacao && apenasDigitos(f.localPrestacao).length !== 7) falta("servico", "O local da prestação deve ter o código IBGE de 7 dígitos.");
  falta("servico", ...problemasEspeciais(f.especiais, grupos, issnet, f.localPrestacao));
  falta("servico", ...problemasOperacao(f.especiais.operacao, ctribnacAtual, mostraIbs, modoRec, !f.semTomador && !f.exterior && doc.length === 14));
  if (!f.descricao.trim()) falta("servico", "Informe a descrição do serviço.");
  if (!(valor > 0)) falta("valores", "Informe o valor do serviço.");
  if (f.valor && isNaN(lerValor(f.valor))) falta("valores", "Valor do serviço inválido. Use o formato 1.234,56.");
  if (desconto >= valor && desconto > 0) falta("valores", "O desconto deve ser menor que o valor.");
  falta("valores", ...problemasMateriais(f.materiais, ctribnacAtual, valor - desconto, mei));
  const exterior = !f.semTomador && f.exterior;
  if (exterior) {
    falta("tomador", ...problemasExterior(t), ...problemasComex(f.comex));
    if (f.issRetido) falta("valores", "Tomador no exterior não retém ISS: desmarque o ISS retido.");
  } else if (!f.semTomador) {
    if (![11, 14].includes(doc.length)) falta("tomador", "Informe o CNPJ ou CPF do tomador.");
    if (!t.nome.trim()) falta("tomador", "Informe o nome do tomador.");
    if (enderecoParcial) falta("tomador", "Complete o endereço do tomador (CEP, município, logradouro, número e bairro) ou deixe em branco.");
  }
  if (issRetidoFinal && !exterior && (f.semTomador || !enderecoCompleto)) falta("tomador", "Com ISS retido, o endereço do tomador é obrigatório.");
  if (tribEfetiva === "2" && !f.tipoImunidade) falta("valores", "Escolha o tipo de imunidade do ISSQN.");
  if (precisaAliquota && tribEfetiva === "1" && !(num(f.aliquota) > 0 && num(f.aliquota) <= 5)) falta("valores", "Informe a alíquota efetiva de ISS do Simples (até 5%).");
  if (!mei) for (const r of RETENCOES) {
    const a = f.ret[r.id].trim();
    if (a && (isNaN(lerValor(a)) || lerValor(a) > 100)) falta("valores", `Alíquota de ${r.rotulo} inválida: use um percentual entre 0 e 100, como ${String(r.padrao).replace(".", ",")}.`);
  }
  if (federais + desconto >= valor && valor > 0) falta("valores", "As retenções não podem chegar ao valor do serviço.");
  if (!modoRec && f.competencia > hoje()) falta("valores", "A competência não pode ser futura.");
  const chaveOriginal = substituir?.chave ?? nota?.subst_chave ?? null;
  const justificativa = sub.justificativa.trim().replace(/\s+/g, " ");
  if (substituir && !nota) {
    if (substituir.situacao && substituir.situacao !== "autorizada") falta("substituicao", "A nota a substituir não está autorizada.");
    if (justificativa.length < 15) falta("substituicao", "Explique o motivo da substituição (mínimo de 15 caracteres).");
  }

  const fixo = (s: string) => { const n = lerValor(s); return isNaN(n) ? "" : n.toFixed(2); };
  const corpo = (): CorpoEmissao & { empresa_id: number } => ({
    empresa_id: empresa.id, servico_id: f.servicoId, competencia: f.competencia, descricao: f.descricao,
    servico: f.servicoId || !f.servicoNota ? null : { ctribnac: f.servicoNota.ctribnac, cnbs: f.servicoNota.cnbs,
      ctribmun: f.servicoNota.ctribmun, cindop: f.servicoNota.cindop, cclasstrib: f.servicoNota.cclasstrib },
    cod_municipio_prestacao: apenasDigitos(f.localPrestacao) || null,
    cindop: mostraIbs ? f.cindop || null : null, cclasstrib: mostraIbs ? f.cclasstrib || null : null,
    valor: fixo(f.valor), desconto: desconto.toFixed(2),
    tomador: f.semTomador ? null : exterior
      ? { ...t, documento: "", nif: t.nif?.trim() || null, nao_nif: t.nif?.trim() ? null : t.nao_nif || null }
      : { ...t, documento: doc, pais: null, nif: null, nao_nif: null, cod_postal: null, cidade: null, estado_provincia: null },
    comercio_exterior: exterior ? comexCorpo(f.comex) : null,
    ...especiaisCorpo(f.especiais, grupos, issnet), operacao, materiais: materiaisCorpo(f.materiais, ctribnacAtual),
    salvar_tomador: f.salvarTomador, iss_retido: issRetidoFinal,
    aliquota_iss: precisaAliquota && tribEfetiva === "1" && num(f.aliquota) ? num(f.aliquota).toFixed(2) : null,
    tributacao_iss: tribEfetiva, tipo_imunidade: tribEfetiva === "2" ? f.tipoImunidade || null : null,
    ...Object.fromEntries(RETENCOES.map((r) => [r.id, retido[r.id].toFixed(2)])),
    piscofins: simples || !f.pcCst ? null : {
      cst: f.pcCst,
      aliq_pis: f.pcAliqPis || f.pcAliqCofins ? num(f.pcAliqPis).toFixed(2) : null,
      aliq_cofins: f.pcAliqPis || f.pcAliqCofins ? num(f.pcAliqCofins).toFixed(2) : null,
    },
    info_complementar: f.info.trim() || null,
    texto_simples: simples && f.textoSimples, texto_procon: f.textoProcon, texto_fixo: f.textoFixo,
  });

  const emitir = useMutation({
    mutationFn: () => nota
      ? api<NotaEmitida>(`/api/emissor/notas/${nota.id}/reenviar`, { method: "POST", body: JSON.stringify(corpo()) })
      : api<NotaEmitida>("/api/emissor/notas", { method: "POST", body: JSON.stringify({ ...corpo(), rascunho_id: rascunho,
          substituicao: substituir ? { nota_id: substituir.nota_id ?? null, nota_adn_id: substituir.nota_adn_id ?? null,
            motivo: sub.motivo, justificativa } : null }) }),
    onSuccess: (n) => {
      atualizar();
      setRevisar(false);
      setRascunho(null);  // o rascunho virou nota
      if (n.situacao === "autorizada") { setResultado(n); setNota(null); window.scrollTo({ top: 0 }); }
      else setNota(n);
    },
    onError: () => setRevisar(false),
  });

  const salvarRascunho = useMutation({
    mutationFn: () => {
      const { empresa_id, ...dados } = corpo();
      const body = JSON.stringify({ empresa_id, dados });
      return rascunho
        ? api<Rascunho>(`/api/emissor/rascunhos/${rascunho}`, { method: "PUT", body })
        : api<Rascunho>("/api/emissor/rascunhos", { method: "POST", body });
    },
    onSuccess: (r) => { atualizar(); setRascunho(r.id); toast.success("Rascunho salvo. Ele fica na página de notas para emitir depois."); },
    onError: (err) => toast.error((err as Error).message),
  });

  // Validar: confere sem transmitir; numa nota nova, salva antes como rascunho e guarda nele o resultado
  const [validacaoAberta, setValidacaoAberta] = useState(false);
  const guardaRascunho = !nota && !substituir;
  const validar = useMutation({
    mutationFn: async (): Promise<ResultadoValidacao> => {
      const c = corpo();
      if (!guardaRascunho) return validarNota(c);
      const { empresa_id, ...dados } = c;
      const body = JSON.stringify({ empresa_id, dados });
      const r = rascunho
        ? await api<Rascunho>(`/api/emissor/rascunhos/${rascunho}`, { method: "PUT", body })
        : await api<Rascunho>("/api/emissor/rascunhos", { method: "POST", body });
      setRascunho(r.id);
      return validarNota({ ...c, rascunho_id: r.id });
    },
    onMutate: () => setValidacaoAberta(true),
    onSettled: () => atualizar(),
  });

  const previa = useMutation({
    mutationFn: () => abrirPrevia(corpo()),
    onError: (err) => toast.error((err as Error).message),
  });

  const salvarRecorrencia = useMutation({
    mutationFn: () => {
      const { empresa_id, competencia: _c, ...dados } = corpo();
      const body = JSON.stringify({ empresa_id, nome: rec!.nome.trim(), dia: diaRec, competencia: rec!.competencia, ativa: rec!.ativa, dados,
        email_enviar: rec!.email_enviar, email_para: rec!.email_para.trim() || null, email_mensagem: rec!.email_mensagem.trim() || null,
        email_assunto: rec!.email_assunto.trim() || null, whatsapp_enviar: rec!.whatsapp_enviar,
        whatsapp_para: rec!.whatsapp_para.trim() || null, aviso: corpoAviso(rec!) });
      const id = recorrencia?.existente?.id;
      return id ? api<Recorrente>(`/api/emissor/recorrentes/${id}`, { method: "PUT", body })
        : api<Recorrente>("/api/emissor/recorrentes", { method: "POST", body });
    },
    onSuccess: (r) => {
      atualizar(); setRevisar(false);
      toast.success(r.proxima_em ? `Recorrência salva. Próxima emissão em ${r.proxima_em.split("-").reverse().join("/")}.` : "Recorrência salva (pausada).");
      navegar(`/emissor/recorrentes?empresa=${empresa.id}`);
    },
    onError: () => setRevisar(false),
  });

  const consultar = useMutation({
    mutationFn: (d: string) => api<ConsultaTomador>(`/api/emissor/tomadores/consulta/${d}`),
    onSuccess: (r) => setF((a) => ({ ...a, tomador: doTomador(r.tomador) })),
  });

  const setT = (k: keyof Tomador) => (ev: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF({ ...f, tomador: { ...t, [k]: ev.target.value } });

  const inserirVariavel = (nome: string) => setF((a) => ({ ...a, descricao: `${a.descricao}${a.descricao && !a.descricao.endsWith(" ") ? " " : ""}{${nome}}` }));

  if (resultado) {
    return (
      <Painel>
        <div className="flex flex-col items-center py-6 text-center">
          <div className="mb-4 flex size-12 items-center justify-center rounded-full bg-autorizada-suave text-autorizada">
            <CheckCircle2 className="size-6" aria-hidden />
          </div>
          <h2 className="text-lg font-bold">NFS-e nº {resultado.numero_nfse} autorizada{resultado.homologacao && " (homologação)"}</h2>
          {resultado.subst_chave && (
            <p className="mt-1 text-sm text-texto-2">
              Substitui a NFS-e{resultado.substitui?.numero_nfse ? ` nº ${resultado.substitui.numero_nfse}` : ""}, que a Sefin cancelou por substituição.
            </p>
          )}
          <p className="mt-1 text-sm text-texto-2">{resultado.empresa_nome} · {resultado.tomador?.nome ?? "sem tomador"} · {moeda(resultado.valor_servico)}</p>
          {resultado.chave && <div className="mt-3 text-sm"><Copiar texto={resultado.chave} exibir={resultado.chave} className="font-num text-xs" /></div>}
          <div className="mt-6 flex flex-wrap justify-center gap-2">
            <Button asChild variante="primario"><a href={`/api/emissor/notas/${resultado.id}/danfse`} target="_blank" rel="noreferrer"><FileText /> Abrir DANFSe</a></Button>
            {!teste.emTeste && <Button asChild><a href={`/api/emissor/notas/${resultado.id}/xml`}><Download /> Baixar XML</a></Button>}
            <Button onClick={() => { setResultado(null); setF({ ...vazio(), servicoId: f.servicoId, servicoNota: f.servicoNota, localPrestacao: f.localPrestacao, descricao: f.descricao, cindop: f.cindop, cclasstrib: f.cclasstrib }); }}><Plus /> Emitir outra nota</Button>
            <Button variante="fantasma" onClick={() => navegar(`/emissor?empresa=${empresa.id}`)}>Ver notas</Button>
          </div>
        </div>
      </Painel>
    );
  }

  let n = 0;
  const explicados = new Set(nota?.ajuda?.map((a) => a.codigo));
  const semExplicacao = nota?.erros.filter((e) => !explicados.has((e.codigo ?? "").toUpperCase())) ?? [];
  const recusa = (...codigos: string[]) => !!nota?.erros.some((e) => codigos.includes((e.codigo ?? "").toUpperCase()));
  const enderecoTxt = [[t.logradouro, t.numero].filter(Boolean).join(", "), t.bairro, t.municipio && `${t.municipio}${t.uf ? `/${t.uf}` : ""}`].filter(Boolean).join(" · ");
  const textosDaNota = [cfg?.texto_fixo && f.textoFixo && "texto fixo da empresa", simples && f.textoSimples && "texto do Simples Nacional",
    f.textoProcon && "informações do PROCON-DF"].filter(Boolean).join(", ");
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="space-y-5">
        {nota && (
          <Aviso tom={nota.situacao === "pendente" ? "alerta" : "erro"}>
            <p className="font-medium">
              {nota.situacao === "pendente" ? "Resultado pendente" : issnet ? "O ISSNet recusou a nota" : saoPaulo ? "A Prefeitura de São Paulo recusou a nota" : "A Sefin recusou a nota"} (DPS nº {nota.numero})
            </p>
            {nota.ajuda?.map((a) => (
              <div key={a.codigo} className="mt-2 rounded-lg bg-superficie/70 px-3 py-2">
                <p className="font-medium">{a.titulo}</p>
                <p className="mt-0.5">{a.solucao}</p>
                <p className="mt-0.5 text-texto-2">Por que aconteceu: {a.causa}</p>
              </div>
            ))}
            {semExplicacao.length > 0 && <ListaErros erros={semExplicacao} />}
            {nota.erros.length === 0 && !nota.ajuda?.length && <p className="mt-1">{nota.mensagem}</p>}
            {(nota.ajuda?.length ?? 0) > 0 && (nota.erros.length > 0 || nota.mensagem) && (
              <details className="mt-2 text-[13px]">
                <summary className="cursor-pointer text-texto-2">Mensagem original do fisco</summary>
                {nota.erros.length > 0 ? <ListaErros erros={nota.erros} /> : <p className="mt-1">{nota.mensagem}</p>}
              </details>
            )}
            <p className="mt-2 text-texto-2">Corrija abaixo e envie de novo: a nota usa o mesmo número da DPS.</p>
          </Aviso>
        )}

        {(substituir || nota?.subst_chave) && (
          <Secao n={++n} id="substituicao" titulo="Substituição">
            <p className="text-sm text-texto-2">
              Esta nota substitui a NFS-e{" "}
              <strong className="text-texto">nº {(substituir?.numero_nfse ?? nota?.substitui?.numero_nfse) || "-"}</strong>.
              Quando a substituta for autorizada, a Sefin cancela a original sozinha (cancelamento por substituição).
              Os dados abaixo vieram da nota original: corrija só o que precisar.
            </p>
            {chaveOriginal && (
              <p className="mt-2 text-xs text-texto-2">Chave da original: <Copiar texto={chaveOriginal} exibir={chaveOriginal} className="font-num" /></p>
            )}
            {substituir && !nota ? (
              <div className="mt-4 grid gap-4">
                {substituir.situacao && substituir.situacao !== "autorizada" && (
                  <Aviso tom="erro">A nota original está {substituir.situacao}: só dá para substituir uma nota autorizada.</Aviso>
                )}
                <Campo rotulo="Motivo">
                  {(p) => (
                    <Select {...p} value={sub.motivo} onChange={(ev) => setSub({ ...sub, motivo: ev.target.value })}>
                      {MOTIVOS_SUBSTITUICAO.map((m) => <option key={m.codigo} value={m.codigo}>{m.codigo} – {m.rotulo}</option>)}
                    </Select>
                  )}
                </Campo>
                <Campo rotulo="Justificativa" ajuda={`Vai na nota substituta e no evento de cancelamento da original. ${justificativa.length}/255 caracteres (mínimo 15).`}>
                  {(p) => <textarea {...p} rows={2} maxLength={255} value={sub.justificativa} placeholder="Ex.: CNPJ do tomador informado errado na nota original."
                    onChange={(ev) => setSub({ ...sub, justificativa: ev.target.value })} className={CLASSE_TEXTO} />}
                </Campo>
              </div>
            ) : nota?.subst_justificativa && (
              <p className="mt-2 text-sm">Justificativa: {nota.subst_justificativa}</p>
            )}
          </Secao>
        )}

        {teste.emTeste && !modoRec && (
          <Aviso tom={semEmissao ? "alerta" : "info"}>
            <strong>Teste grátis:</strong>{" "}
            {semEmissao
              ? <>a nota de demonstração já foi emitida. Dá para salvar rascunhos. <strong>{CONTRATE}</strong></>
              : `você pode emitir ${teste.emissoesRestantes} nota para conhecer o emissor. ${CONTRATE}`}
          </Aviso>
        )}

        <section id="emissao-prestador" aria-label="Prestador" className="scroll-mt-20 rounded-2xl border border-borda bg-superficie px-5 py-3.5 shadow-1">
          <div className="flex items-center gap-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-superficie-2 text-texto-2"><Building2 className="size-4" aria-hidden /></span>
            <div className="min-w-0 flex-1">
              <p className="text-xs text-texto-2">Prestador</p>
              <p className="truncate text-sm font-medium" title={empresa.razao_social}>{empresa.razao_social}</p>
              <p className="text-[13px] text-texto-2"><span className="font-num">{formatarDoc(empresa.cnpj)}</span>
                {nomeExibicao(empresa) !== empresa.razao_social && <> · {nomeExibicao(empresa)}</>}</p>
            </div>
            <p className="hidden max-w-[11rem] text-right text-xs text-texto-2 sm:block">Para emitir por outra empresa, troque no topo da página.</p>
          </div>
          {empresa.pendencias.length > 0 && (
            <div className="mt-3">
              <Aviso tom="alerta">
                <ul className="list-disc space-y-0.5 pl-5">{empresa.pendencias.map((x) => <li key={x}>{x}</li>)}</ul>
                <Link to={`/emissor/empresas/${empresa.id}?empresa=${empresa.id}`} className="mt-1.5 inline-block font-medium text-destaque hover:underline">Resolver na configuração da empresa</Link>
              </Aviso>
            </div>
          )}
        </section>

        {modoRec && rec && (
          <Secao n={++n} id="recorrencia" titulo="Recorrência">
            <div className="grid grid-cols-6 gap-3">
              <Campo rotulo="Nome" obrigatorio className="col-span-6 sm:col-span-3" ajuda="Para você reconhecer na lista. Não vai na nota.">
                {(p) => <Input {...p} value={rec.nome} maxLength={120} placeholder="Ex.: Honorários mensais" onChange={(ev) => setRec({ ...rec, nome: ev.target.value })} />}
              </Campo>
              <Campo rotulo="Dia da emissão" obrigatorio className="col-span-3 sm:col-span-1" ajuda="1 a 31.">
                {(p) => <Input {...p} value={rec.dia} inputMode="numeric" maxLength={2} onChange={(ev) => setRec({ ...rec, dia: apenasDigitos(ev.target.value) })} />}
              </Campo>
              <Campo rotulo="Competência" className="col-span-3 sm:col-span-2">
                {(p) => (
                  <Select {...p} value={rec.competencia} onChange={(ev) => setRec({ ...rec, competencia: ev.target.value as DadosRecorrencia["competencia"] })}>
                    <option value="atual">Dia da emissão</option>
                    <option value="anterior">Último dia do mês anterior</option>
                  </Select>
                )}
              </Campo>
              <div className="col-span-6 flex flex-wrap items-center justify-between gap-3 text-sm">
                <label className="flex items-center gap-2 text-texto-2">
                  <input type="checkbox" className="size-4 accent-destaque" checked={rec.ativa} onChange={(ev) => setRec({ ...rec, ativa: ev.target.checked })} />
                  Ativa (desmarque para pausar sem apagar)
                </label>
                {proxima && rec.ativa && (
                  <span className="text-texto-2">Próxima emissão: <strong className="text-texto">{dataBR(proxima)}</strong>{diaRec > 28 && " (em meses mais curtos, no último dia)"}</span>
                )}
              </div>
              <div className="col-span-6 border-t border-borda pt-3">
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" className="size-4 accent-destaque" checked={rec.email_enviar} onChange={(ev) => setRec({ ...rec, email_enviar: ev.target.checked })} />
                  Enviar a nota por e-mail assim que for autorizada
                </label>
                {rec.email_enviar && (
                  <div className="mt-3 grid grid-cols-6 gap-3">
                    <Campo rotulo="Para" className="col-span-6"
                      ajuda={t.email ? `Vazio: vai para o e-mail do tomador (${t.email}). Até 5 e-mails, separados por vírgula.`
                        : "Até 5 e-mails, separados por vírgula. Vazio: vai para o e-mail do tomador (preencha no tomador abaixo)."}>
                      {(p) => <Input {...p} value={rec.email_para} maxLength={1200} placeholder={t.email || "financeiro@cliente.com.br"}
                        onChange={(ev) => setRec({ ...rec, email_para: ev.target.value })} />}
                    </Campo>
                    <Campo rotulo="Assunto (opcional)" className="col-span-6" ajuda="Vazio: o assunto padrão, com o número da nota e a empresa.">
                      {(p) => <Input {...p} value={rec.email_assunto} maxLength={200} placeholder="Ex.: Nota fiscal de {mes_anterior}"
                        onChange={(ev) => setRec({ ...rec, email_assunto: ev.target.value })} />}
                    </Campo>
                    <Campo rotulo="Mensagem (opcional)" className="col-span-6" ajuda="Vai no corpo do e-mail, junto com os dados da nota. O DANFSe (PDF) e o XML seguem em anexo.">
                      {(p) => <textarea {...p} rows={2} maxLength={2000} value={rec.email_mensagem} className={CLASSE_TEXTO}
                        onChange={(ev) => setRec({ ...rec, email_mensagem: ev.target.value })} />}
                    </Campo>
                    <ChipsVariaveis className="col-span-6" titulo="Variáveis para o assunto e a mensagem"
                      inserir={(v) => setRec({ ...rec, email_mensagem: `${rec.email_mensagem}${rec.email_mensagem && !rec.email_mensagem.endsWith(" ") ? " " : ""}{${v}}` })}
                      inserirAssunto={(v) => setRec({ ...rec, email_assunto: `${rec.email_assunto}${rec.email_assunto && !rec.email_assunto.endsWith(" ") ? " " : ""}{${v}}` })} />
                    {proxima && (rec.email_assunto || rec.email_mensagem) && (
                      <p className="col-span-6 rounded-lg bg-superficie-2 px-3 py-2 text-sm">
                        <span className="text-texto-2">Na emissão de {dataBR(proxima)}: </span>
                        {rec.email_assunto && <><strong className="font-medium">{aplicarVariaveis(rec.email_assunto, proxima)}</strong>{rec.email_mensagem && " · "}</>}
                        {rec.email_mensagem && aplicarVariaveis(rec.email_mensagem, proxima)}
                      </p>
                    )}
                  </div>
                )}
              </div>
              <EnvioWhatsappRecorrencia className="col-span-6" rec={rec} telefoneTomador={t.telefone ?? ""}
                mudar={(c) => setRec({ ...rec, ...c })} />
              <AvisoRecorrencia className="col-span-6" rec={rec} mudar={(c) => setRec({ ...rec, ...c })} />
            </div>
          </Secao>
        )}

        <Secao n={++n} id="tomador" titulo="Tomador do serviço"
          acao={<label className="flex items-center gap-2 text-sm text-texto-2">
            <input type="checkbox" className="size-4 accent-destaque" checked={f.semTomador} onChange={(ev) => setF({ ...f, semTomador: ev.target.checked })} />
            Nota sem tomador
          </label>}>
          {!f.semTomador && (
            <div className="mb-3 inline-flex gap-0.5 rounded-xl border border-borda bg-superficie p-1" role="radiogroup" aria-label="Onde está o tomador">
              {([[false, "No Brasil"], [true, "No exterior"]] as const).map(([v, rot]) => (
                <button key={rot} type="button" role="radio" aria-checked={f.exterior === v}
                  onClick={() => setF((a) => ({ ...a, exterior: v, issRetido: v ? false : a.issRetido,
                    comex: v && !a.comex.valorMoeda ? comexVazio(empresa.canal === "issnet_df") : a.comex,
                    tomador: v ? { ...a.tomador, pais: a.tomador.pais && a.tomador.pais !== "BR" ? a.tomador.pais : "" } : { ...a.tomador, pais: null } }))}
                  className={f.exterior === v ? "botao h-9 rounded-md px-3 text-[13px] bg-primaria font-medium text-primaria-texto" : "botao h-9 rounded-md px-3 text-[13px] font-medium text-texto-2 hover:text-texto disabled:opacity-50"}>
                  {rot}
                </button>
              ))}
            </div>
          )}
          {f.semTomador ? <p className="text-sm text-texto-2">A nota sai sem identificar quem contratou o serviço.</p> : f.exterior ? (
            <div className="grid grid-cols-6 gap-3">
              <TomadoresExterior escolher={(x) => setF((a) => ({ ...a, tomador: doTomador(x) }))} />
              <CamposTomadorExterior t={t} mudar={(c) => setF((a) => ({ ...a, tomador: { ...a.tomador, ...c } }))} />
              <Campo rotulo="E-mail" className="col-span-6 sm:col-span-4">
                {(p) => <Input {...p} type="email" value={t.email ?? ""} maxLength={80} onChange={setT("email")} />}
              </Campo>
              <Campo rotulo="Telefone" className="col-span-6 sm:col-span-2">
                {(p) => <Input {...p} value={t.telefone ?? ""} inputMode="tel" onChange={(ev) => setF({ ...f, tomador: { ...t, telefone: apenasDigitos(ev.target.value) } })} />}
              </Campo>
              <CamposComercioExterior c={f.comex} issnet={empresa.canal === "issnet_df"} mudar={(x) => setF((a) => ({ ...a, comex: { ...a.comex, ...x } }))} />
              {!modoRec && (
                <label className="col-span-6 flex items-center gap-2 text-sm text-texto-2">
                  <input type="checkbox" className="size-4 accent-destaque" checked={f.salvarTomador} onChange={(ev) => setF({ ...f, salvarTomador: ev.target.checked })} />
                  Salvar ou atualizar este tomador para as próximas notas
                </label>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-6 gap-3">
              <Campo rotulo="CNPJ ou CPF" obrigatorio className="col-span-6 sm:col-span-3" ajuda="Com CNPJ, os dados vêm do cadastro salvo ou da Receita (BrasilAPI).">
                {(p) => (
                  <div className="flex gap-2">
                    <Input {...p} value={doc.length <= 11 ? doc.replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d{1,2})$/, "$1-$2") : mascararCnpj(doc)}
                      inputMode="numeric" onChange={(ev) => setF({ ...f, tomador: { ...t, documento: apenasDigitos(ev.target.value).slice(0, 14) } })}
                      onBlur={() => { if ([11, 14].includes(doc.length) && !t.nome) consultar.mutate(doc); }} />
                    <Button type="button" onClick={() => consultar.mutate(doc)} disabled={![11, 14].includes(doc.length) || consultar.isPending} aria-label="Buscar dados do tomador">
                      {consultar.isPending ? <Loader2 className="animate-spin" /> : <Search />}
                    </Button>
                  </div>
                )}
              </Campo>
              <Campo rotulo="Inscrição municipal" className="col-span-6 sm:col-span-3">
                {(p) => <Input {...p} value={t.inscricao_municipal ?? ""} maxLength={15} onChange={setT("inscricao_municipal")} placeholder="Opcional" />}
              </Campo>
              {(consultar.data?.aviso || consultar.isError || consultar.data?.origem === "salvo") && (
                <div className="col-span-6">
                  <Aviso tom={consultar.isError ? "erro" : "info"}>
                    {consultar.isError ? (consultar.error as Error).message
                      : consultar.data?.origem === "salvo" ? "Tomador já salvo: os dados abaixo vêm do cadastro." : consultar.data?.aviso}
                  </Aviso>
                </div>
              )}
              <Campo rotulo="Nome ou razão social" obrigatorio className="col-span-6">
                {(p) => <Input {...p} value={t.nome} maxLength={300} onChange={setT("nome")} />}
              </Campo>
              <Recolhivel titulo={f.issRetido ? "Endereço (obrigatório) e contato" : "Endereço e contato"} className="col-span-6"
                forcar={enderecoParcial || (issRetidoFinal && !enderecoCompleto) || recusa("E0235")}
                resumo={enderecoCompleto || t.email || t.telefone
                  ? [enderecoTxt, t.email, t.telefone].filter(Boolean).join(" · ") : "Opcional. Nada informado."}>
                <div className="grid grid-cols-6 gap-3">
                  <Campo rotulo="CEP" className="col-span-3 sm:col-span-2" ajuda={f.issRetido ? "Endereço obrigatório com ISS retido." : "Endereço opcional."}>
                    {(p) => <Input {...p} value={mascararCep(t.cep)} inputMode="numeric" onChange={(ev) => setF({ ...f, tomador: { ...t, cep: apenasDigitos(ev.target.value) } })} />}
                  </Campo>
                  <CamposMunicipio codigo={t.cod_municipio ?? ""} uf={t.uf} nome={t.municipio} classeUf="col-span-3 sm:col-span-1" classeMunicipio="col-span-6 sm:col-span-3"
                    aoMudar={(m) => setF((a) => ({ ...a, tomador: { ...a.tomador, cod_municipio: m.codigo, municipio: m.nome, uf: m.uf } }))} />
                  <Campo rotulo="Logradouro" className="col-span-6 sm:col-span-4">
                    {(p) => <Input {...p} value={t.logradouro ?? ""} maxLength={255} onChange={setT("logradouro")} />}
                  </Campo>
                  <Campo rotulo="Número" className="col-span-6 sm:col-span-2">
                    {(p) => <Input {...p} value={t.numero ?? ""} maxLength={60} onChange={setT("numero")} />}
                  </Campo>
                  <Campo rotulo="Complemento" className="col-span-6 sm:col-span-3">
                    {(p) => <Input {...p} value={t.complemento ?? ""} maxLength={156} onChange={setT("complemento")} />}
                  </Campo>
                  <Campo rotulo="Bairro" className="col-span-6 sm:col-span-3">
                    {(p) => <Input {...p} value={t.bairro ?? ""} maxLength={60} onChange={setT("bairro")} />}
                  </Campo>
                  <Campo rotulo="E-mail" className="col-span-6 sm:col-span-4">
                    {(p) => <Input {...p} type="email" value={t.email ?? ""} maxLength={80} onChange={setT("email")} />}
                  </Campo>
                  <Campo rotulo="Telefone" className="col-span-6 sm:col-span-2">
                    {(p) => <Input {...p} value={t.telefone ?? ""} inputMode="tel" onChange={(ev) => setF({ ...f, tomador: { ...t, telefone: apenasDigitos(ev.target.value) } })} />}
                  </Campo>
                </div>
              </Recolhivel>
              {!modoRec && (
                <label className="col-span-6 flex items-center gap-2 text-sm text-texto-2">
                  <input type="checkbox" className="size-4 accent-destaque" checked={f.salvarTomador} onChange={(ev) => setF({ ...f, salvarTomador: ev.target.checked })} />
                  Salvar ou atualizar este tomador para as próximas notas
                </label>
              )}
            </div>
          )}
        </Secao>

        <Secao n={++n} id="servico" titulo="Serviço"
          acao={<Button tamanho="pequeno" variante="fantasma" onClick={() => setNovoServico(true)}><Plus /> Novo serviço</Button>}>
          {servicos.isLoading ? <Esqueleto className="h-9 w-full" />
            : servicos.isError ? <EstadoErro mensagem={(servicos.error as Error).message} tentarDeNovo={() => servicos.refetch()} />
            : servicos.data?.length === 0 && !f.servicoNota ? (
              <EstadoVazio icone={FileText} titulo="Esta empresa ainda não tem serviços"
                acao={<Button variante="primario" onClick={() => setNovoServico(true)}><Plus /> Cadastrar serviço</Button>}>
                Cadastre a descrição e os códigos uma vez e reaproveite nas próximas notas.
              </EstadoVazio>
            ) : (
              <div className="space-y-3">
                <Campo rotulo="Serviço" obrigatorio
                  ajuda={usaNota ? "Códigos da nota original. Não precisa cadastrar o serviço para emitir." : undefined}>
                  {(p) => (
                    <Select {...p} value={f.servicoId ?? (usaNota ? DA_NOTA : "")} onChange={(ev) => ev.target.value === DA_NOTA
                      ? setF((a) => ({ ...a, servicoId: null }))
                      : escolherServico(servicos.data?.find((s) => s.id === Number(ev.target.value)))}>
                      {!f.servicoId && !usaNota && <option value="">Escolha o serviço…</option>}
                      {f.servicoNota && (
                        <option value={DA_NOTA}>Da nota original · {f.servicoNota.ctribnac_formatado ?? f.servicoNota.ctribnac}</option>
                      )}
                      {servicos.data?.map((s) => <option key={s.id} value={s.id}>{s.nome ? `${s.nome} · ${s.ctribnac_formatado}` : `${s.ctribnac_formatado} · ${s.descricao.slice(0, 90)}`}</option>)}
                    </Select>
                  )}
                </Campo>
                {codigosAtuais && (
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs text-texto-2">
                      Item <span className="font-num">{codigosAtuais.ctribnac_formatado ?? codigosAtuais.ctribnac}</span>
                      {codigosAtuais.ctribnac_descricao && <> · {codigosAtuais.ctribnac_descricao}</>}
                      {" "}· NBS <span className="font-num">{codigosAtuais.cnbs_formatado ?? codigosAtuais.cnbs}</span>
                      {codigosAtuais.ctribmun && <> · Municipal <span className="font-num">{codigosAtuais.ctribmun}</span></>}
                      {codigosAtuais.cclasstrib && <> · cClassTrib <span className="font-num">{codigosAtuais.cclasstrib}</span></>}
                    </p>
                    {usaNota && !modoRec && (
                      <Button type="button" tamanho="pequeno" variante="fantasma" onClick={() => setNovoServico(true)}>
                        <Save /> Salvar como serviço
                      </Button>
                    )}
                    {servicoAtual && (
                      <Button type="button" tamanho="pequeno" variante="fantasma" onClick={() => setEditarServico(true)}>
                        <Pencil /> Editar serviço
                      </Button>
                    )}
                  </div>
                )}
                {saoPaulo && usaNota && f.servicoNota && (
                  <Campo rotulo="Código do serviço na Prefeitura de São Paulo" obrigatorio className="max-w-xs"
                    ajuda="Os 5 dígitos da tabela da Prefeitura, cadastrados para a empresa. A nota nacional não traz este código: confira.">
                    {(p) => <Input {...p} value={f.servicoNota?.ctribmun ?? ""} inputMode="numeric" maxLength={5} placeholder="Ex.: 02919"
                      onChange={(ev) => { const v = apenasDigitos(ev.target.value); setF((a) => a.servicoNota ? { ...a, servicoNota: { ...a.servicoNota, ctribmun: v || null } } : a); }} />}
                  </Campo>
                )}
                {issnet && usaNota && f.servicoNota && (
                  <Campo rotulo="Código municipal do DF (cTribMun)" obrigatorio className="max-w-xs"
                    ajuda="O ISSNet não leva este código ao XML nacional: veio do serviço cadastrado ou da tabela do DF. Confira.">
                    {(p) => <Input {...p} value={f.servicoNota?.ctribmun ?? ""} inputMode="numeric" maxLength={10} placeholder="Ex.: 401"
                      onChange={(ev) => { const v = apenasDigitos(ev.target.value); setF((a) => a.servicoNota ? { ...a, servicoNota: { ...a.servicoNota, ctribmun: v || null } } : a); }} />}
                  </Campo>
                )}
                {mostraIbs && codigosAtuais && (
                  <div className="rounded-xl border border-borda p-3">
                    <p className="mb-2 text-xs text-texto-2">
                      IBS/CBS desta nota. {f.servicoId ? "Mude aqui só para esta nota; para todas, edite o serviço." : "Vieram da nota original."}
                    </p>
                    <CamposIbsCbs ctribnac={codigosAtuais.ctribnac} cnbs={codigosAtuais.cnbs} obrigatorio
                      cindop={f.cindop} cclasstrib={f.cclasstrib}
                      padraoCindop={f.servicoId ? codigosAtuais.cindop : null} padraoCclasstrib={f.servicoId ? codigosAtuais.cclasstrib : null}
                      aoMudar={(c) => setF((a) => ({ ...a, ...c }))} />
                  </div>
                )}
                <Campo rotulo="Descrição nesta nota" obrigatorio
                  ajuda={modoRec ? "Use as variáveis abaixo para o texto mudar a cada mês." : "Pode ajustar só para esta nota (mês de referência, contrato…). O cadastro do serviço não muda."}>
                  {(p) => <textarea {...p} rows={3} maxLength={2000} value={f.descricao} onChange={(ev) => setF({ ...f, descricao: ev.target.value })} className={CLASSE_TEXTO} />}
                </Campo>
                <div className="grid max-w-xl grid-cols-6 gap-3">
                  <CamposMunicipio codigo={f.localPrestacao} rotulo="Local da prestação" padrao={empresa.config?.cod_municipio}
                    classeUf="col-span-2" classeMunicipio="col-span-4"
                    ajuda="Onde o serviço foi prestado. Em branco, vale o município da empresa."
                    aoMudar={(m) => setF((a) => ({ ...a, localPrestacao: m.codigo }))} />
                </div>
                <CamposEspeciais grupos={grupos} f={f.especiais} issnet={issnet} codigo={codigoServico}
                  localPrestacao={f.localPrestacao || empresa.config?.cod_municipio}
                  mudar={(especiais) => setF((a) => ({ ...a, especiais }))} />
                {mostraIbs && codigosAtuais && (
                  <CamposOperacao f={f.especiais.operacao} ctribnac={ctribnacAtual} codigo={codigoServico}
                    mudar={(op) => setF((a) => ({ ...a, especiais: { ...a.especiais, operacao: op } }))} />
                )}
                {modoRec && (
                  <div>
                    <p className="mb-1.5 text-xs font-medium text-texto-2">Variáveis (clique para inserir na descrição)</p>
                    <div className="flex flex-wrap gap-1.5">
                      {VARIAVEIS.map((v) => (
                        <button key={v.nome} type="button" onClick={() => inserirVariavel(v.nome)} title={v.descricao}
                          className="rounded-md border border-borda bg-superficie-2 px-2 py-1 font-num text-xs text-texto hover:border-destaque hover:text-destaque">
                          {`{${v.nome}}`}
                        </button>
                      ))}
                    </div>
                    {proxima && f.descricao && (
                      <p className="mt-2 rounded-lg bg-superficie-2 px-3 py-2 text-sm">
                        <span className="text-texto-2">Na emissão de {dataBR(proxima)}: </span>{aplicarVariaveis(f.descricao, proxima)}
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}
        </Secao>

        <Secao n={++n} id="valores" titulo="Valores e retenções">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {!modoRec && (
              <Campo rotulo="Competência" obrigatorio ajuda="Data em que o serviço foi prestado.">
                {(p) => <Input {...p} type="date" value={f.competencia} max={hoje()} onChange={(ev) => setF({ ...f, competencia: ev.target.value })} />}
              </Campo>
            )}
            <Campo rotulo="Valor do serviço (R$)" obrigatorio>
              {(p) => <Input {...p} value={f.valor} inputMode="decimal" placeholder="0,00" className="text-right font-num"
                onChange={(ev) => setF({ ...f, valor: ev.target.value })} onBlur={() => !isNaN(lerValor(f.valor)) && setF({ ...f, valor: escreverValor(lerValor(f.valor)) })} />}
            </Campo>
            <Campo rotulo="Desconto incondicionado (R$)">
              {(p) => <Input {...p} value={f.desconto} inputMode="decimal" placeholder="0,00" className="text-right font-num"
                onChange={(ev) => setF({ ...f, desconto: ev.target.value })} onBlur={() => !isNaN(lerValor(f.desconto)) && setF({ ...f, desconto: escreverValor(lerValor(f.desconto)) })} />}
            </Campo>
          </div>

          {temMateriais && (
            <Recolhivel titulo="Materiais da obra (fora da base do ISS)" className="mt-4" resumo={resumoMateriais(f.materiais)}
              forcar={materiais > 0 || f.materiais.docs.length > 0}>
              <CamposMateriais f={f.materiais} empresaId={empresa.id} base={arredondar(valor - desconto)} simples={cfg?.op_simples === "3"}
                mudar={(m) => setF((a) => ({ ...a, materiais: m }))} />
            </Recolhivel>
          )}

          <div className="mt-5 rounded-xl border border-borda p-4">
            <div className="mb-4 grid gap-3 sm:grid-cols-2">
              <Campo rotulo="Tributação do ISSQN"
                ajuda={servico99 ? "Serviços 99 não têm ISSQN: sempre 4 - Não incidência."
                  : exportacaoMarcada ? "Exportação marcada no comércio exterior (tomador no exterior)."
                    : "Preenchida sozinha. Mude se a Sefin pedir (ex.: E0540, o município não cobra ISS deste serviço) ou se houver imunidade."}>
                {(p) => (
                  <Select {...p} value={tribEfetiva} disabled={servico99 || exportacaoMarcada}
                    onChange={(ev) => setF({ ...f, tribIss: ev.target.value, issRetido: ev.target.value === "1" ? f.issRetido : false })}>
                    {Object.entries(TRIBUTACAO_ISS).filter(([k]) => k !== "3" || exportacaoMarcada).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </Select>
                )}
              </Campo>
              {tribEfetiva === "2" && (
                <Campo rotulo="Tipo de imunidade" obrigatorio>
                  {(p) => (
                    <Select {...p} value={f.tipoImunidade} onChange={(ev) => setF({ ...f, tipoImunidade: ev.target.value })}>
                      <option value="">Escolha o tipo…</option>
                      {Object.entries(TIPOS_IMUNIDADE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </Select>
                  )}
                </Campo>
              )}
            </div>
            {tribEfetiva === "1" ? (
            <label className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.issRetido} onChange={(ev) => setF({ ...f, issRetido: ev.target.checked })} />
              <span>
                <span className="block text-sm font-medium">ISS retido pelo tomador</span>
                <span className="block text-sm text-texto-2">O tomador recolhe o ISS. Exige o endereço do tomador.</span>
              </span>
            </label>
            ) : <p className="text-sm text-texto-2">Sem ISS nesta nota: não há retenção nem alíquota.</p>}
            {precisaAliquota && tribEfetiva === "1" && (
              <div className="mt-3 max-w-xs">
                <Campo rotulo="Alíquota efetiva do ISS no Simples (%)" obrigatorio ajuda="Empresa do Simples com ISS retido informa a alíquota efetiva da faixa.">
                  {(p) => <Input {...p} value={f.aliquota} inputMode="decimal" placeholder="2,00" className="text-right font-num" onChange={(ev) => setF({ ...f, aliquota: ev.target.value })} />}
                </Campo>
              </div>
            )}
            {issRetidoFinal && !precisaAliquota && <p className="mt-2 text-xs text-texto-2">A alíquota do ISS vem da parametrização do município na Sefin.</p>}
          </div>

          {!mei && (
            <div className="mt-4">
              <p className="mb-2 text-sm font-medium">Retenções federais <span className="font-normal text-texto-2">(informe a alíquota sobre o valor do serviço; o valor em R$ é calculado. Em branco se não houver)</span>{" "}
                <Link to="/consulta?aba=retencoes" target="_blank" className="text-[13px] font-normal text-destaque hover:underline">Consultar o que reter</Link></p>
              <div className="grid grid-cols-[repeat(auto-fill,minmax(6.75rem,1fr))] gap-3">
                {RETENCOES.map((r) => (
                  <Campo key={r.id} rotulo={`${r.rotulo} (%)`}>
                    {(p) => (
                      <div>
                        <Input {...p} value={f.ret[r.id]} inputMode="decimal" placeholder="0,00" className="text-right font-num"
                          onChange={(ev) => setF({ ...f, ret: { ...f.ret, [r.id]: ev.target.value } })} />
                        {/* Uma linha só embaixo do campo: o valor calculado ou o atalho da alíquota usual */}
                        {f.ret[r.id] ? (
                          <p className="mt-1 py-1 text-right text-xs text-texto-2 font-num" aria-live="polite">
                            {retido[r.id] > 0 ? `= ${moeda(retido[r.id])}` : valor > 0 ? "= R$ 0,00" : "Falta o valor"}
                          </p>
                        ) : (
                          <button type="button" onClick={() => setF({ ...f, ret: { ...f.ret, [r.id]: escreverValor(r.padrao) } })}
                            className="toque -mb-1 mt-1 py-1 text-xs text-destaque hover:underline">
                            Usar {String(r.padrao).replace(".", ",")}%
                          </button>
                        )}
                      </div>
                    )}
                  </Campo>
                ))}
              </div>
            </div>
          )}

          {!simples && !mei && (
            <Recolhivel titulo="PIS/COFINS da empresa (apuração própria)" className="mt-4" forcar={!!f.pcCst}
              resumo={f.pcCst ? `CST ${f.pcCst}${f.pcAliqPis || f.pcAliqCofins ? ` · ${f.pcAliqPis || "0"}% e ${f.pcAliqCofins || "0"}%` : ""}` : "Não informado: a nota sai com o CST 00."}>
              <div className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_1fr_1fr]">
                <Campo rotulo="Situação tributária (CST)" ajuda={f.pcCst ? undefined : "Em branco, a nota sai com o CST 00 (nenhum)."}>
                  {(p) => (
                    <Select {...p} value={f.pcCst} onChange={(ev) => setF({ ...f, pcCst: ev.target.value })}>
                      <option value="">Não informar (00)</option>
                      {f.pcCst && !CST_PISCOFINS.some(([c]) => c === f.pcCst) && <option value={f.pcCst}>{f.pcCst} · da nota original</option>}
                      {CST_PISCOFINS.map(([c, nome]) => <option key={c} value={c}>{c} · {nome}</option>)}
                    </Select>
                  )}
                </Campo>
                <Campo rotulo="Alíquota PIS (%)">
                  {(p) => <Input {...p} value={f.pcAliqPis} inputMode="decimal" placeholder="0,65" disabled={!f.pcCst} className="text-right font-num"
                    onChange={(ev) => setF({ ...f, pcAliqPis: ev.target.value })} />}
                </Campo>
                <Campo rotulo="Alíquota COFINS (%)">
                  {(p) => <Input {...p} value={f.pcAliqCofins} inputMode="decimal" placeholder="3,00" disabled={!f.pcCst} className="text-right font-num"
                    onChange={(ev) => setF({ ...f, pcAliqCofins: ev.target.value })} />}
                </Campo>
              </div>
              <p className="mt-2 text-xs text-texto-2">Com as alíquotas, a nota informa a base (valor do serviço) e os valores de PIS e COFINS apurados. Não muda as retenções acima.</p>
            </Recolhivel>
          )}
        </Secao>

        <Secao n={++n} titulo="Informações complementares">
          <Recolhivel titulo="Textos que vão na nota" forcar={!!f.info.trim()}
            resumo={textosDaNota ? `${textosDaNota.charAt(0).toUpperCase()}${textosDaNota.slice(1)}.` : "Nenhum texto marcado."}>
            <Campo rotulo="Texto livre" ajuda="Opcional. Aparece no DANFSe, antes dos textos marcados abaixo.">
              {(p) => <textarea {...p} rows={2} maxLength={1700} value={f.info} onChange={(ev) => setF({ ...f, info: ev.target.value })} className={CLASSE_TEXTO} />}
            </Campo>
            <div className="mt-4 space-y-3">
              {cfg?.texto_fixo ? (
                <TextoLegal marcado={f.textoFixo} aoMudar={(v) => setF({ ...f, textoFixo: v })} titulo="Texto fixo da empresa" texto={cfg.texto_fixo} />
              ) : (
                <p className="text-xs text-texto-2">
                  Dados bancários ou observações que vão em toda nota? Cadastre o texto fixo em{" "}
                  <Link to={`/emissor/empresas/${empresa.id}?empresa=${empresa.id}`} className="text-destaque hover:underline">Dados do prestador</Link>.
                </p>
              )}
              {simples && (
                <TextoLegal marcado={f.textoSimples} aoMudar={(v) => setF({ ...f, textoSimples: v })} titulo="Texto do Simples Nacional" texto={TEXTO_SIMPLES} />
              )}
              <TextoLegal marcado={f.textoProcon} aoMudar={(v) => setF({ ...f, textoProcon: v })} titulo="Informações do PROCON-DF" texto={TEXTO_PROCON} />
            </div>
          </Recolhivel>
        </Secao>
      </div>

      <aside className="lg:sticky lg:top-20 lg:self-start">
        <Painel titulo="Resumo">
          <dl className="space-y-1.5 text-sm">
            <Linha rotulo="Valor do serviço" valor={moeda(valor || 0)} />
            {desconto > 0 && <Linha rotulo="(−) Desconto" valor={moeda(desconto)} />}
            {federais > 0 && <Linha rotulo="(−) Retenções federais" valor={moeda(federais)} />}
            {issRetidoFinal && <Linha rotulo="(−) ISS retido" valor={issEstimado !== null ? moeda(issEstimado) : "pela Sefin"} />}
            <div className="border-t border-borda pt-2"><Linha rotulo="Valor líquido estimado" valor={moeda(liquido > 0 ? liquido : 0)} forte /></div>
            {materiais > 0 && <Linha rotulo="Base do ISS, sem os materiais" valor={moeda(baseIss > 0 ? baseIss : 0)} />}
          </dl>
          {problemas.length > 0 && (
            <div className="mt-4 text-xs text-texto-2">
              <p className="mb-1.5 font-medium text-texto">Falta conferir ({problemas.length})</p>
              <ListaProblemas itens={problemas} />
            </div>
          )}
          {emitir.isError && <div className="mt-3"><Aviso tom="erro">{(emitir.error as Error).message}</Aviso></div>}
          {salvarRecorrencia.isError && <div className="mt-3"><Aviso tom="erro">{(salvarRecorrencia.error as Error).message}</Aviso></div>}
          {modoRec ? (
            <Button variante="primario" className="mt-4 w-full" disabled={salvarRecorrencia.isPending} onClick={() => setRevisar(true)}>
              <Repeat /> Salvar recorrência
            </Button>
          ) : (
            <>
              <Button variante="primario" className="mt-4 w-full" disabled={emitir.isPending} onClick={() => setRevisar(true)}>
                {nota ? <><RotateCcw /> Revisar e reenviar</> : substituir ? <><Send /> Revisar e substituir</> : <><Send /> Revisar e emitir</>}
              </Button>
              <Button className="mt-2 w-full" disabled={validar.isPending} onClick={() => validar.mutate()}>
                {validar.isPending ? <Loader2 className="animate-spin" /> : <ShieldCheck />} {guardaRascunho ? "Validar e salvar rascunho" : "Validar nota"}
              </Button>
              {!nota && !substituir && (
                <Button className="mt-2 w-full" disabled={salvarRascunho.isPending} onClick={() => salvarRascunho.mutate()}>
                  {salvarRascunho.isPending ? <Loader2 className="animate-spin" /> : <Save />} {rascunho ? "Atualizar rascunho" : "Salvar rascunho"}
                </Button>
              )}
              <Button className="mt-2 w-full" variante="fantasma" disabled={previa.isPending} onClick={() => previa.mutate()}>
                {previa.isPending ? <><Loader2 className="animate-spin" /> Gerando a prévia…</> : <><FileSearch /> Ver prévia em PDF</>}
              </Button>
            </>
          )}
          {producao
            ? <p className="mt-2 text-center text-xs font-medium text-rejeitada">Produção: {modoRec ? "as notas terão" : "a nota terá"} valor fiscal.</p>
            : <p className="mt-2 text-center text-xs text-texto-2">Homologação: sem valor fiscal.</p>}
        </Painel>
      </aside>

      <Dialog open={revisar} onOpenChange={(v) => !emitir.isPending && !salvarRecorrencia.isPending && setRevisar(v)}>
        <DialogContent titulo={modoRec ? "Salvar a recorrência?" : nota ? "Reenviar a nota?" : substituir ? "Emitir a nota substituta?" : "Emitir a nota?"}
          descricao={modoRec
            ? (producao ? `Produção: todo mês, no dia ${diaRec}, uma nota com valor fiscal será emitida sem nova confirmação.` : `Homologação: todo mês, no dia ${diaRec}, uma nota de teste será emitida.`)
            : producao ? "Produção: a nota terá valor fiscal. Confira antes de emitir." : "Ambiente de homologação: a nota não tem valor fiscal."}>
          <dl className="space-y-1.5 text-sm">
            {substituir && !nota && <Linha rotulo="Substitui" valor={`NFS-e nº ${substituir.numero_nfse ?? "-"} (será cancelada)`} />}
            <Linha rotulo="Prestador" valor={`${empresa.razao_social} (${formatarDoc(empresa.cnpj)})`} />
            <Linha rotulo="Tomador" valor={f.semTomador ? "Sem tomador" : exterior
              ? `${t.nome} (${t.pais}${t.nif ? ` · NIF ${t.nif}` : " · sem NIF"})` : `${t.nome} (${formatarDoc(doc)})`} />
            {exterior && <Linha rotulo="Comércio exterior" valor={`${f.comex.valorMoeda || "-"} (moeda ${comexCorpo(f.comex).moeda})${f.comex.exportacao ? " · exportação" : ""}`} />}
            {modoRec
              ? <Linha rotulo="Próxima emissão" valor={proxima && rec?.ativa ? dataBR(proxima) : "Pausada"} />
              : <Linha rotulo="Competência" valor={f.competencia.split("-").reverse().join("/")} />}
            <Linha rotulo="Valor" valor={moeda(valor)} />
            <Linha rotulo="ISS" valor={tribEfetiva !== "1" ? TRIBUTACAO_ISS[tribEfetiva] : issRetidoFinal ? "Retido pelo tomador" : "Não retido"} />
            {mostraIbs && <Linha rotulo="IBS/CBS" valor={`cIndOp ${cindopFinal || "-"} · cClassTrib ${cclasstribFinal || "-"}`} />}
            {operacao?.ente_governamental && <Linha rotulo="Compra de governo" valor={ENTES[operacao.ente_governamental]} />}
            {operacao?.tipo && <Linha rotulo="Tipo da operação" valor={TIPOS_OPERACAO[operacao.tipo]} />}
            {!simples && f.pcCst && <Linha rotulo="PIS/COFINS" valor={`CST ${f.pcCst}${f.pcAliqPis || f.pcAliqCofins ? ` · ${f.pcAliqPis || "0"}% e ${f.pcAliqCofins || "0"}%` : ""}`} />}
            {federais > 0 && <Linha rotulo="Retenções federais" valor={moeda(federais)} />}
          </dl>
          {problemas.length > 0 && (
            <div className="mt-3">
              <Aviso tom="alerta">
                <strong>Confira antes de enviar:</strong>
                <div className="my-1.5"><ListaProblemas itens={problemas} aoIr={() => setRevisar(false)} /></div>
                Você pode enviar mesmo assim: a Sefin valida a nota e o resultado aparece aqui.
              </Aviso>
            </div>
          )}
          {emitir.isError && <div className="mt-3"><Aviso tom="erro">{(emitir.error as Error).message}</Aviso></div>}
          {salvarRecorrencia.isError && <div className="mt-3"><Aviso tom="erro">{(salvarRecorrencia.error as Error).message}</Aviso></div>}
          {modoRec && proxima && (
            <p className="mt-3 rounded-lg bg-superficie-2 px-3 py-2 text-sm">{aplicarVariaveis(f.descricao, proxima)}</p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <Button variante="fantasma" onClick={() => setRevisar(false)} disabled={emitir.isPending || salvarRecorrencia.isPending}>Voltar</Button>
            {modoRec ? (
              <Button variante="primario" onClick={() => salvarRecorrencia.mutate()} disabled={salvarRecorrencia.isPending}>
                {salvarRecorrencia.isPending && <Loader2 className="animate-spin" />} Salvar recorrência
              </Button>
            ) : (
              <Button variante="primario" onClick={() => emitir.mutate()} disabled={emitir.isPending}>
                {emitir.isPending ? <><Loader2 className="animate-spin" /> Enviando à Sefin…</> : nota ? "Reenviar agora" : "Emitir agora"}
              </Button>
            )}
          </div>
        </DialogContent>
      </Dialog>

      <ValidacaoDialog aberto={validacaoAberta} aoFechar={() => setValidacaoAberta(false)} carregando={validar.isPending}
        erro={validar.isError ? (validar.error as Error).message : null} resultado={validar.data ?? null} salvaEmRascunho={guardaRascunho}
        acoes={<>
          <Button variante="fantasma" onClick={() => setValidacaoAberta(false)} disabled={validar.isPending}>Fechar</Button>
          {validar.data?.pronta && !modoRec && (
            <Button variante="primario" onClick={() => { setValidacaoAberta(false); setRevisar(true); }}><Send /> Revisar e emitir</Button>
          )}
        </>} />
      <ServicoDialog empresaId={empresa.id} servico={null} aberto={novoServico} canal={empresa.canal}
        exigeIbsCbs={!!empresa.config?.exige_ibscbs} aoFechar={() => setNovoServico(false)}
        modelo={usaNota && f.servicoNota ? { ...f.servicoNota, descricao: f.descricao } : null}
        aoSalvar={(s) => setF((a) => ({ ...a, servicoId: s.id, descricao: usaNota ? a.descricao : s.descricao }))} />
      <ServicoDialog empresaId={empresa.id} servico={servicoAtual} aberto={editarServico && !!servicoAtual} canal={empresa.canal}
        exigeIbsCbs={!!empresa.config?.exige_ibscbs} aoFechar={() => setEditarServico(false)} />
    </div>
  );
}

function ListaErros({ erros }: { erros: NotaEmitida["erros"] }) {
  return (
    <ul className="mt-1 list-disc space-y-0.5 pl-5">
      {erros.map((e, i) => <li key={i}><span className="font-num">{e.codigo}</span>: {e.descricao}{e.complemento && ` (${e.complemento})`}</li>)}
    </ul>
  );
}

function TextoLegal({ marcado, aoMudar, titulo, texto }: { marcado: boolean; aoMudar: (v: boolean) => void; titulo: string; texto: string }) {
  return (
    <label className={cn("flex cursor-pointer items-start gap-3 rounded-xl border p-3.5 transition-colors duration-150",
      marcado ? "border-destaque/40 bg-destaque-suave/40" : "border-borda")}>
      <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={marcado} onChange={(ev) => aoMudar(ev.target.checked)} />
      <span>
        <span className="block text-sm font-medium">{titulo}</span>
        <span className="mt-0.5 block text-xs text-texto-2">{texto}</span>
      </span>
    </label>
  );
}

function Linha({ rotulo, valor, forte }: { rotulo: string; valor: ReactNode; forte?: boolean }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-texto-2">{rotulo}</dt>
      <dd className={cn("text-right font-num tabular-nums", forte && "font-bold text-texto")}>{valor}</dd>
    </div>
  );
}

/** Tomadores do exterior já salvos: escolher preenche os campos. */
function TomadoresExterior({ escolher }: { escolher: (t: Tomador) => void }) {
  const q = useQuery({
    queryKey: ["emissor", "tomadores", "exterior"],
    queryFn: () => api<Tomador[]>("/api/emissor/tomadores?q="),
    select: (lista) => lista.filter((x) => ehExterior(x)),
  });
  if (!q.data?.length) return null;
  return (
    <Campo rotulo="Tomador do exterior já salvo" className="col-span-6">
      {(p) => (
        <Select {...p} value="" onChange={(ev) => { const x = q.data!.find((t) => String(t.id) === ev.target.value); if (x) escolher(x); }}>
          <option value="">Escolha para preencher, ou digite abaixo…</option>
          {q.data.map((t) => <option key={t.id} value={t.id}>{t.nome} · {t.pais}{t.nif ? ` · ${t.nif}` : ""}</option>)}
        </Select>
      )}
    </Campo>
  );
}
