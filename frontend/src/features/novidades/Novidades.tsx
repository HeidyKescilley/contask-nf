import * as D from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ArrowUpFromLine, BadgeCheck, Bot, CalendarCheck2, Calculator, Check, ChevronLeft, ChevronRight, FileSpreadsheet, FileText, KeyRound, Landmark, PackageOpen, Palette, MessagesSquare, Plug, Scale, Search, Sparkles, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Dica } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { monitor } from "@/lib/monitoramento";
import { useSessao } from "@/lib/sessao";
import { cn, gravarLocal, lerLocal } from "@/lib/utils";

/**
 * Novidades: janela que apresenta as funções novas (abre sozinha uma vez por versão e pelo botão Novidades).
 * Os exemplos são animações com dados fictícios, nunca dados de cliente.
 */
export const VERSAO_NOVIDADES = "2026-12-visual";
const CHAVE_VISTO = "contask-novidades-visto";
const EVENTO_ABRIR = "contask:novidades";
export const EVENTO_ABRIR_ASSISTENTE = "contask:abrir-assistente";

export const abrirNovidades = () => window.dispatchEvent(new Event(EVENTO_ABRIR));
export const novidadesPendentes = () => lerLocal(CHAVE_VISTO) !== VERSAO_NOVIDADES;

interface PerfilIA { chat: { disponivel: boolean; motivo: string | null }; mcp: { disponivel: boolean; motivo: string | null } }

/** Monta uma vez no layout: abre sozinha na primeira visita depois da versão nova e quando alguém chama abrirNovidades(). */
export function JanelaNovidades() {
  const sessao = useSessao();
  const cliente = !!sessao.data?.usuario && !sessao.data.usuario.admin_sistema;
  const [aberta, setAberta] = useState(false);
  useEffect(() => {
    const abrir = () => setAberta(true);
    window.addEventListener(EVENTO_ABRIR, abrir);
    return () => window.removeEventListener(EVENTO_ABRIR, abrir);
  }, []);
  useEffect(() => {
    if (!cliente || !novidadesPendentes()) return;
    const t = window.setTimeout(() => setAberta(true), 1200);
    return () => clearTimeout(t);
  }, [cliente]);
  const mudar = (v: boolean) => {
    setAberta(v);
    if (!v) { gravarLocal(CHAVE_VISTO, VERSAO_NOVIDADES); window.dispatchEvent(new Event("contask:novidades-vistas")); }
  };
  return (
    <D.Root open={aberta} onOpenChange={mudar}>
      <D.Portal>
        <D.Overlay className="anima-fundo fixed inset-0 z-50 bg-cortina" />
        <D.Content aria-describedby={undefined}
          className={cn("anima-painel folha fixed z-50 flex flex-col overflow-hidden border border-borda bg-superficie text-texto shadow-3 outline-none",
            "inset-x-0 bottom-0 max-h-[94dvh] rounded-t-2xl pb-[env(safe-area-inset-bottom)]",
            "sm:inset-x-auto sm:bottom-auto sm:left-1/2 sm:top-[5vh] sm:max-h-[90vh] sm:w-[min(920px,94vw)] sm:-translate-x-1/2 sm:rounded-2xl sm:pb-0")}>
          {aberta && <Conteudo fechar={() => mudar(false)} />}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

interface Pagina {
  id: string;
  quando: string;
  titulo: string;
  descricao: string;
  conteudo: ReactNode;
  rodape?: string;
}

function Conteudo({ fechar }: { fechar: () => void }) {
  const navegar = useNavigate();
  const perfil = useQuery({ queryKey: ["perfil-assistente"], queryFn: () => api<PerfilIA>("/api/perfil/assistente"), retry: false, staleTime: 60_000 });
  const chat = perfil.data?.chat, mcp = perfil.data?.mcp;
  const ir = (rota: string) => { experimentou(rota); fechar(); navegar(rota); };
  const abrirAssistente = () => { experimentou("assistente"); fechar(); window.setTimeout(() => window.dispatchEvent(new Event(EVENTO_ABRIR_ASSISTENTE)), 50); };
  const [pagina, setPagina] = useState(0);

  // Mais nova primeiro. Os exemplos usam dados fictícios.
  const paginas: Pagina[] = [
    {
      id: "visual", quando: "dezembro de 2026", titulo: "O Contask NF está de visual novo",
      descricao: "Letras maiores, cores mais claras e botões mais fáceis de achar. Todas as telas e campos continuam no mesmo lugar.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<Palette className="size-4" />} selo="Visual" titulo="Mais fácil de ler, de dia e de noite"
            texto="O sistema e o site usam agora a mesma letra e o mesmo desenho, e os relatórios acompanham. A conta de contador é índigo e a de empresa, azul-petróleo. Os temas claro e escuro foram refeitos: troque no botão de tema, no topo."
            exemplo={<ExemploVisual />}
            acao={<Button variante="primario" onClick={() => ir("/dashboard")}>Ver a visão geral <ArrowRight /></Button>} />
          <Bloco icone={<BadgeCheck className="size-4" />} selo="Emissor" titulo="Ligue de volta quem já emitia"
            texto="Empresa que já emitiu e está desligada aparece em destaque, com um botão para ligar de novo. Ao marcar ou desmarcar várias de uma vez, o sistema agora pede confirmação."
            exemplo={<ExemploReligar />}
            acao={<Button onClick={() => ir("/emissor/empresas")}>Ver empresas emissoras</Button>} />
        </div>
      ),
    },
    {
      id: "fechamento", quando: "dezembro de 2026", titulo: "Fechamento do mês numa tela só",
      descricao: "Veja o que está pronto e o que falta em cada empresa antes de gerar as guias.",
      rodape: "Os relatórios em PDF da exportação também ganharam um visual novo.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<CalendarCheck2 className="size-4" />} selo="Fechamento" titulo="O que falta em cada empresa"
            texto="Busca parada, certificado vencido, nota recusada ou número pulado aparecem na lista, com os totais e as retenções. Conclua o mês e o sistema avisa se algo mudar depois."
            exemplo={<ExemploFechamento />}
            acao={<Button variante="primario" onClick={() => ir("/fechamento")}>Abrir o fechamento <ArrowRight /></Button>} />
          <Bloco icone={<PackageOpen className="size-4" />} selo="NF-e de entrada" titulo="Ligue a captura em várias empresas"
            texto="Marque as empresas com certificado próprio e ligue a captura das compras de uma vez, sem abrir uma por uma."
            exemplo={<ExemploCapturaLote />}
            acao={<Button onClick={() => ir("/entradas")}>Ver NF-e de entrada</Button>} />
        </div>
      ),
    },
    {
      id: "issnet", quando: "dezembro de 2026", titulo: "Notas direto do ISSNet (DF), em teste",
      descricao: "Muitas notas emitidas no ISSNet do Distrito Federal não aparecem no Portal Nacional. Agora o Contask NF busca direto no ISSNet.",
      rodape: "Vale para as notas emitidas desde outubro de 2026. Em fase de teste: ainda pode faltar alguma nota.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<Landmark className="size-4" />} selo="ISSNet DF" titulo="As notas que faltavam"
            texto="Além do Portal Nacional, o sistema consulta o ISSNet e traz as notas emitidas e recebidas que o portal não mostrou. Usa o mesmo certificado ou a mesma procuração que você já tem."
            exemplo={<ExemploIssnet />}
            acao={<Button variante="primario" onClick={() => ir("/prestados")}>Ver Serviços Prestados <ArrowRight /></Button>} />
          <Bloco icone={<Search className="size-4" />} selo="Listas de notas" titulo="Retenções mais fáceis de ler"
            texto="A coluna CRF mostra só o total retido e a alíquota. Passe o mouse no valor para ver PIS, COFINS e CSLL separados, também na linha de totais."
            exemplo={<ExemploCrf />}
            acao={<Button onClick={() => ir("/tomados")}>Ver Serviços Tomados</Button>} />
        </div>
      ),
    },
    {
      id: "consulta", quando: "dezembro de 2026", titulo: "Consulta tributária",
      descricao: "Digite o serviço, o item da LC 116 ou a NBS e veja os códigos da reforma e as retenções, com a base legal.",
      rodape: "A consulta é uma orientação e não substitui a análise do seu contador.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<Calculator className="size-4" />} selo="Reforma: IBS e CBS" titulo="Todos os códigos de um serviço"
            texto="Item da LC 116, NBS, indicador da operação (cIndOp), cClassTrib e CST, com a redução e as alíquotas de hoje e do ano que vem. A base vem da calculadora oficial da Receita."
            exemplo={<ExemploReforma />}
            acao={<Button variante="primario" onClick={() => ir("/consulta")}>Abrir a consulta <ArrowRight /></Button>} />
          <Bloco icone={<Scale className="size-4" />} selo="Retenções" titulo="O que reter e quanto"
            texto="IRRF, PIS, COFINS, CSLL, INSS e ISS do serviço, com o motivo e a lei. Informe o valor para ver o total retido e o líquido; marque se o prestador é do Simples."
            exemplo={<ExemploRetencoes />}
            acao={<Button onClick={() => ir("/consulta?aba=retencoes")}>Consultar retenções</Button>} />
        </div>
      ),
    },
    {
      id: "assistente", quando: "dezembro de 2026", titulo: "Emita notas fiscais conversando",
      descricao: "Dois jeitos novos de usar o Contask NF: o assistente aqui dentro e a conexão MCP com o assistente de IA que você já usa.",
      rodape: "Criado para emitir e cancelar notas, configurar empresas e tirar dúvidas básicas. Não substitui a consulta ao seu contador.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<MessagesSquare className="size-4" />} selo="Assistente de IA" titulo="Peça a nota em português"
            texto="Peça do seu jeito, como pediria a uma pessoa. O assistente monta a nota, mostra o resumo e só emite depois que você confirma. Também cancela, consulta, explica rejeições e configura empresas para emitir."
            exemplo={<><ExemploChat /><Pedidos /></>}
            acao={chat?.disponivel
              ? <Button variante="primario" onClick={abrirAssistente}>Abrir o assistente <ArrowRight /></Button>
              : <Indisponivel motivo={chat?.motivo} carregando={perfil.isLoading} />} />
          <Bloco icone={<Plug className="size-4" />} selo="MCP" titulo="Use no Claude, ChatGPT e outros"
            texto="Conecte o Contask NF ao assistente que você já usa. Ele consulta, emite e cancela notas e configura empresas da sua conta, com limite por dia e valor máximo por nota."
            exemplo={<ExemploMcp />}
            acao={mcp?.disponivel
              ? <Button onClick={() => ir("/perfil?aba=assistente")}><KeyRound /> Criar meu token</Button>
              : <Indisponivel motivo={mcp?.motivo} carregando={perfil.isLoading} />} />
        </div>
      ),
    },
    {
      id: "emissor", quando: "novembro e dezembro de 2026", titulo: "Emissor mais rápido",
      descricao: "Emissão em lote por planilha e as notas emitidas aparecendo na hora em Serviços Prestados.",
      conteudo: (
        <div className="grid gap-px bg-borda md:grid-cols-2">
          <Bloco icone={<FileSpreadsheet className="size-4" />} selo="Emissão em lote" titulo="Várias notas de uma vez"
            texto="Baixe o modelo, preencha uma nota por linha e envie. O sistema confere cada linha antes de emitir, completa o tomador pessoa jurídica pelo CNPJ e o endereço pelo CEP."
            exemplo={<ExemploLote />}
            acao={<Button onClick={() => ir("/emissor/lote")}>Emitir em lote</Button>} />
          <Bloco icone={<ArrowUpFromLine className="size-4" />} selo="Serviços Prestados" titulo="Nota emitida já entra nos prestados"
            texto="A nota emitida pelo Contask NF aparece na hora em Serviços Prestados e entra nas exportações. As listas filtram pela data de competência, com a opção de usar a data de emissão."
            exemplo={<ExemploPrestados />}
            acao={<Button onClick={() => ir("/prestados")}>Ver Serviços Prestados</Button>} />
        </div>
      ),
    },
  ];
  const p = paginas[pagina];
  const total = paginas.length;
  // Aceitação das funções novas (Monitoramento > Adoção): página vista e botão usado
  const experimentou = (destino: string) => monitor.acao("novidade_experimentou", { pagina: p.id, destino });
  useEffect(() => { monitor.acao("novidades", { pagina: p.id }); }, [p.id]);

  return (
    <>
      <div className="relative shrink-0 overflow-hidden border-b border-borda bg-superficie-2 px-5 pb-5 pt-5 sm:px-8 sm:pt-7">
        <div className="relative flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <span className="inline-flex items-center gap-1.5 rounded-md bg-primaria px-2.5 py-1 text-xs font-bold text-primaria-texto">
              <Sparkles className="size-3.5" aria-hidden /> {pagina === 0 ? "Novidade" : "Novidades"} · {p.quando}
            </span>
            <D.Title className="mt-3 text-balance text-2xl font-bold tracking-tight sm:text-[28px]">{p.titulo}</D.Title>
            <p className="mt-1.5 max-w-xl text-sm text-texto-2">{p.descricao}</p>
          </div>
          <D.Close className="-mr-2 -mt-1 flex size-9 shrink-0 items-center justify-center rounded-lg text-texto-2 transition-colors duration-150 hover:bg-superficie-2 hover:text-texto" aria-label="Fechar">
            <X className="size-4" />
          </D.Close>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto" key={p.id}>{p.conteudo}</div>

      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-borda px-5 py-3 sm:px-8">
        <nav aria-label="Páginas das novidades" className="flex items-center gap-1">
          <Button variante="fantasma" tamanho="icone" aria-label="Novidade mais nova" disabled={pagina === 0} onClick={() => setPagina(pagina - 1)}><ChevronLeft /></Button>
          <div className="flex items-center gap-1.5 px-1">
            {paginas.map((x, i) => (
              <button key={x.id} type="button" onClick={() => setPagina(i)} aria-label={`${x.titulo} (${i + 1} de ${total})`} aria-current={i === pagina ? "page" : undefined}
                className={cn("h-2 rounded-full transition-all duration-200", i === pagina ? "w-5 bg-destaque" : "w-2 bg-borda-forte hover:bg-texto-2")} />
            ))}
          </div>
          <Button variante="fantasma" tamanho="icone" aria-label="Novidade anterior" disabled={pagina === total - 1} onClick={() => setPagina(pagina + 1)}><ChevronRight /></Button>
          <span className="ml-1 font-num text-xs text-texto-2">{pagina + 1} de {total}</span>
        </nav>
        {p.rodape && <p className="order-last w-full text-xs text-texto-2 sm:order-none sm:w-auto sm:flex-1 sm:px-3">{p.rodape}</p>}
        <Button variante="fantasma" tamanho="pequeno" onClick={fechar}>Agora não</Button>
      </div>
    </>
  );
}

/** Folhas empilhadas da marca, com uma nota de exemplo. */
function ExemploVisual() {
  const p = usePasso(2);
  return (
    <div className="flex h-[250px] items-center justify-center overflow-hidden rounded-2xl bg-[var(--brand-900)] p-6" role="img"
      aria-label="Exemplo: três folhas empilhadas; a da frente é uma nota já baixada.">
      <div className="relative mr-8 mt-6 w-56">
        <div className="absolute inset-0 -translate-y-6 translate-x-8"><div className={cn("size-full rounded-2xl bg-[var(--brand-700)]", aparece(p >= 2))} /></div>
        <div className="absolute inset-0 -translate-y-3 translate-x-4"><div className={cn("size-full rounded-2xl bg-[var(--brand-400)]", aparece(p >= 1))} /></div>
        <div className="relative rounded-2xl bg-white p-4 text-[var(--brand-900)]">
          <div className="flex items-center justify-between text-xs font-bold">
            <span className="rounded-md bg-[var(--brand-50)] px-2 py-1 text-[var(--brand-700)]">NFS-e</span>
            <span className="flex items-center gap-1 text-[#147a39]"><Check className="size-3.5" /> Baixada</span>
          </div>
          <div className="mt-4 space-y-2">
            <span className="block h-2 rounded-full bg-[var(--brand-200)]" />
            <span className="block h-2 w-5/6 rounded-full bg-[var(--brand-200)]" />
            <span className="block h-2 w-1/2 rounded-full bg-[var(--brand-200)]" />
          </div>
        </div>
      </div>
    </div>
  );
}

/** Exemplo de religar a emissão (empresas fictícias). */
function ExemploReligar() {
  const p = usePasso(2);
  return (
    <div className="flex h-[250px] flex-col justify-center gap-2 overflow-hidden rounded-2xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: duas empresas que já emitiam são ligadas de novo no emissor.">
      {["Clínica Modelo", "Padaria Aurora"].map((n) => (
        <div key={n} className="flex items-center gap-3 rounded-lg bg-superficie px-3 py-2.5 text-[13px] ring-1 ring-borda">
          <span className={cn("flex size-4 items-center justify-center rounded border", p >= 1 ? "border-primaria bg-primaria text-primaria-texto" : "border-borda-forte")}>{p >= 1 && <Check className="size-3" />}</span>
          <span className="flex-1 font-medium">{n}</span>
          <span className={cn("flex items-center gap-1 text-xs font-bold text-autorizada", aparece(p >= 2))}><BadgeCheck className="size-3.5" /> Emite</span>
        </div>
      ))}
    </div>
  );
}

/** Exemplo da busca no ISSNet (dados fictícios). */
function ExemploIssnet() {
  const p = usePasso(3);
  const linhas = [["128", "Padaria Exemplo Ltda", false], ["129", "Clínica Modelo Ltda", true], ["130", "Escola Exemplo Ltda", true], ["131", "Padaria Exemplo Ltda", false]] as const;
  return (
    <div className="flex h-[250px] flex-col gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: as notas 129 e 130, que faltavam no Portal Nacional, entram na lista vindas do ISSNet.">
      {linhas.map(([n, nome, issnet]) => (
        <div key={n} className={cn("flex items-center gap-3 rounded-lg bg-superficie px-3 py-2 text-xs ring-1 ring-borda", aparece(!issnet || p >= 2))}>
          <span className="w-8 shrink-0 font-num font-bold">{n}</span>
          <span className="min-w-0 flex-1 truncate">{nome}</span>
          <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[11px]", issnet ? "bg-destaque-suave font-medium text-destaque" : "text-texto-2")}>{issnet ? "ISSNet DF" : "Portal Nacional"}</span>
        </div>
      ))}
      <p className={cn("mt-auto flex items-center gap-1.5 text-xs text-texto-2", aparece(p >= 3))}><Check className="size-3.5 text-[var(--autorizada)]" aria-hidden /> Numeração completa</p>
    </div>
  );
}

/** Exemplo da coluna CRF com o detalhe por imposto (dados fictícios). */
function ExemploFechamento() {
  const p = usePasso(2);
  return (
    <div className="flex h-[250px] flex-col justify-center gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: duas empresas concluídas e uma com certificado vencido.">
      {[["Padaria Aurora", "R$ 18.400,00", true], ["Clínica Vida", "R$ 52.150,00", p >= 1], ["Oficina Central", "Certificado vencido", false]].map(([n, v, ok]) => (
        <div key={String(n)} className="flex items-center justify-between gap-3 rounded-lg bg-superficie px-3 py-2.5 text-[13px] ring-1 ring-borda">
          <span className="min-w-0"><span className="block truncate font-medium">{n}</span><span className="block text-xs text-texto-2">{v}</span></span>
          <span className={cn("shrink-0 rounded-md px-2 py-1 text-xs font-medium", ok ? "bg-autorizada-suave text-autorizada" : n === "Oficina Central" ? "bg-cancelada-suave text-cancelada" : "bg-destaque-suave text-destaque")}>
            {ok ? "Concluída" : n === "Oficina Central" ? "Com pendência" : "Pronta"}
          </span>
        </div>
      ))}
    </div>
  );
}

function ExemploCapturaLote() {
  const p = usePasso(3, 900);
  return (
    <div className="flex h-[250px] flex-col justify-center gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: três empresas marcadas e a captura ligada em todas.">
      {["Mercado São João", "Padaria Aurora", "Oficina Central"].map((n, i) => (
        <div key={n} className="flex items-center gap-3 rounded-lg bg-superficie px-3 py-2.5 text-[13px] ring-1 ring-borda">
          <span className={cn("flex size-4 items-center justify-center rounded border", p > i ? "border-destaque bg-primaria text-primaria-texto" : "border-borda-forte")}>{p > i && <Check className="size-3" />}</span>
          <span className="flex-1 font-medium">{n}</span>
          <span className={cn("flex items-center gap-1 text-xs text-autorizada", aparece(p >= 3))}><BadgeCheck className="size-3.5" /> Ligada</span>
        </div>
      ))}
    </div>
  );
}

function ExemploCrf() {
  const p = usePasso(2);
  return (
    <div className="flex h-[250px] flex-col items-center justify-center gap-3 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: CRF de 465,00 reais, 4,65%, com PIS 65,00, COFINS 300,00 e CSLL 100,00 no detalhe.">
      <dl className={cn("grid grid-cols-[auto_auto_auto] gap-x-4 gap-y-0.5 rounded-lg bg-[var(--brand-900)] px-3 py-2 text-xs text-white dark:bg-[var(--brand-50)] dark:text-[var(--brand-900)]", aparece(p >= 2))}>
        {[["PIS", "65,00", "0,65%"], ["COFINS", "300,00", "3,00%"], ["CSLL", "100,00", "1,00%"]].map(([t, v, a]) => (
          <div key={t} className="contents"><dt>{t}</dt><dd className="text-right font-num">{v}</dd><dd className="text-right font-num opacity-75">{a}</dd></div>
        ))}
      </dl>
      <div className="rounded-lg bg-superficie px-4 py-2.5 text-sm ring-1 ring-borda">
        <span className="mr-4 text-xs text-texto-2">CRF</span><span className="font-num font-medium">465,00</span> <span className="font-num text-texto-2">(4,65%)</span>
      </div>
    </div>
  );
}

/** Exemplo da consulta da reforma (dados ilustrativos do item 17.19). */
function ExemploReforma() {
  const p = usePasso(3);
  return (
    <div className="flex h-[330px] flex-col gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: a busca por contabilidade mostra o item 17.19, a NBS, o cClassTrib 200052 com redução de 30% e as alíquotas.">
      <div className="flex items-center gap-2 rounded-lg bg-superficie px-3 py-2 text-[13px] ring-1 ring-borda">
        <Search className="size-3.5 text-texto-2" aria-hidden /> contabilidade
      </div>
      <div className={cn("rounded-lg bg-superficie p-3 text-xs ring-1 ring-borda", aparece(p >= 1))}>
        <p className="text-[13px] font-bold">17.19 · Contabilidade</p>
        <p className="mt-0.5 text-texto-2">Código nacional 17.19.01 · NBS 1.1302.21.00 · cIndOp 100301</p>
      </div>
      <div className={cn("rounded-lg bg-superficie p-3 text-xs ring-1 ring-borda", aparece(p >= 2))}>
        <div className="flex items-baseline justify-between"><b className="font-num text-[13px]">200052</b><span className="text-texto-2">CST 200 · redução de 30%</span></div>
        <p className="mt-0.5 text-texto-2">Profissões intelectuais</p>
        <dl className={cn("mt-2 grid grid-cols-2 gap-2 font-num", aparece(p >= 3))}>
          <div className="rounded-md bg-superficie-2 px-2 py-1.5"><dt className="text-texto-2">2026</dt><dd className="font-bold">0,7%</dd></div>
          <div className="rounded-md bg-superficie-2 px-2 py-1.5"><dt className="text-texto-2">2027 (projeção)</dt><dd className="font-bold">7,91%</dd></div>
        </dl>
      </div>
    </div>
  );
}

/** Exemplo da consulta de retenções (serviço de limpeza, R$ 10.000,00). */
function ExemploRetencoes() {
  const p = usePasso(4, 900);
  const linhas: [string, string, string, boolean][] = [
    ["IRRF", "1%", "R$ 100,00", true], ["PIS/COFINS/CSLL", "4,65%", "R$ 465,00", true],
    ["INSS", "11%", "depende", false], ["ISS", "tomador retém", "", true],
  ];
  return (
    <div className="flex h-[330px] flex-col gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: limpeza de R$ 10.000,00 retém IRRF de 1%, PIS, COFINS e CSLL de 4,65%, INSS depende da cessão de mão de obra e o ISS fica com o tomador.">
      <div className="flex items-center justify-between rounded-lg bg-superficie px-3 py-2 text-[13px] ring-1 ring-borda">
        <span>Limpeza e conservação</span><span className="font-num text-texto-2">R$ 10.000,00</span>
      </div>
      <ul className="space-y-1.5">
        {linhas.map(([t, a, v, sim], i) => (
          <li key={t} className={cn("flex items-center gap-2 rounded-lg bg-superficie px-3 py-2 text-xs ring-1 ring-borda", aparece(p >= Math.min(i + 1, 4)))}>
            <span className={cn("inline-flex h-5 items-center rounded px-1.5 text-[11px] font-medium", sim ? "bg-autorizada-suave text-autorizada" : "bg-rejeitada-suave text-rejeitada")}>{sim ? "Retém" : "Depende"}</span>
            <span className="font-medium">{t}</span>
            <span className="ml-auto font-num text-texto-2">{a}</span>
            {v && <span className="w-20 text-right font-num">{v}</span>}
          </li>
        ))}
      </ul>
      <p className={cn("mt-auto rounded-lg bg-superficie px-3 py-2 text-xs ring-1 ring-borda", aparece(p >= 4))}>
        Líquido a receber: <b className="font-num">R$ 9.435,00</b>
      </p>
    </div>
  );
}

/** Exemplo da emissão em lote. */
function ExemploLote() {
  const p = usePasso(3);
  const linhas = [["Padaria Exemplo", "R$ 2.500,00"], ["Mercado Modelo", "R$ 1.200,00"], ["Oficina Teste", "R$ 890,00"]];
  return (
    <div className="flex h-[260px] flex-col gap-1.5 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: planilha com três notas conferidas e emitidas.">
      {linhas.map(([t, v], i) => (
        <div key={t} className="flex items-center gap-2 rounded-lg bg-superficie px-3 py-2 text-xs ring-1 ring-borda">
          <span className="font-num text-texto-2">{i + 2}</span><span className="font-medium">{t}</span>
          <span className="ml-auto font-num">{v}</span>
          <span className={cn("transition-opacity duration-300", p > i ? "opacity-100" : "opacity-0")}><Check className="size-3.5 text-[var(--autorizada)]" aria-hidden /></span>
        </div>
      ))}
      <p className={cn("mt-auto text-xs text-texto-2", aparece(p >= 3))}>3 notas conferidas e emitidas.</p>
    </div>
  );
}

/** Exemplo da nota emitida já nos prestados. */
function ExemploPrestados() {
  return (
    <div className="flex h-[260px] flex-col gap-1.5 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: a nota 128, emitida no Contask, aparece na lista de Serviços Prestados filtrada por competência.">
      <div className="rounded-lg bg-superficie px-3 py-2 text-xs text-texto-2 ring-1 ring-borda">Competência: dezembro de 2026</div>
      <div className="flex items-center gap-2 rounded-lg bg-superficie px-3 py-2 text-xs ring-1 ring-borda">
        <span className="font-num font-medium">Nº 128</span><span>Padaria Exemplo</span>
        <span className="ml-auto inline-flex h-5 items-center rounded bg-destaque-suave px-1.5 text-[11px] font-medium text-destaque">Emitida no Contask</span>
      </div>
      <div className="flex items-center gap-2 rounded-lg bg-superficie px-3 py-2 text-xs ring-1 ring-borda">
        <span className="font-num font-medium">Nº 127</span><span>Mercado Modelo</span>
        <span className="ml-auto font-num">R$ 1.200,00</span>
      </div>
    </div>
  );
}

function Bloco({ icone, selo, titulo, texto, exemplo, acao }: { icone: ReactNode; selo: string; titulo: string; texto: string; exemplo: ReactNode; acao: ReactNode }) {
  return (
    <section className="flex flex-col gap-4 bg-superficie p-5 sm:p-7">
      <div>
        <span className="inline-flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-destaque">{icone}{selo}</span>
        <h3 className="mt-1.5 text-xl font-bold leading-7">{titulo}</h3>
        <p className="mt-1 text-sm text-texto-2">{texto}</p>
      </div>
      <div className="flex-1">{exemplo}</div>
      <div>{acao}</div>
    </section>
  );
}

function Indisponivel({ motivo, carregando }: { motivo?: string | null; carregando: boolean }) {
  if (carregando) return <div className="h-9" />;
  return <p className="rounded-lg bg-superficie-2 px-3 py-2 text-xs text-texto-2">{motivo ?? "Indisponível no momento."} Fale com o suporte para liberar.</p>;
}

/** Passo da animação (0..total), em laço; com movimento reduzido, mostra o fim direto. */
function usePasso(total: number, intervalo = 1500, pausa = 3500) {
  const reduzido = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [passo, setPasso] = useState(reduzido ? total : 0);
  useEffect(() => {
    if (reduzido) return;
    const t = window.setTimeout(() => setPasso((p) => (p >= total ? 0 : p + 1)), passo >= total ? pausa : passo === 0 ? 600 : intervalo);
    return () => clearTimeout(t);
  }, [passo, total, intervalo, pausa, reduzido]);
  return passo;
}

const aparece = (visivel: boolean) => cn("transition-all duration-500 ease-out", visivel ? "translate-y-0 opacity-100" : "pointer-events-none h-0 translate-y-2 overflow-hidden opacity-0");

function Balao({ eu, children, visivel }: { eu?: boolean; children: ReactNode; visivel: boolean }) {
  return (
    <div className={cn("flex", eu ? "justify-end" : "justify-start", aparece(visivel))}>
      <div className={cn("max-w-[88%] rounded-2xl px-3 py-2 text-[13px] leading-snug",
        eu ? "rounded-br-md bg-primaria text-primaria-texto" : "rounded-bl-md bg-superficie text-texto shadow-1 ring-1 ring-borda")}>
        {children}
      </div>
    </div>
  );
}

function Digitando({ visivel }: { visivel: boolean }) {
  return (
    <div className={cn("flex gap-1 px-1", aparece(visivel))} aria-hidden>
      {[0, 150, 300].map((d) => <span key={d} className="size-1.5 animate-pulse rounded-full bg-texto-2" style={{ animationDelay: `${d}ms` }} />)}
    </div>
  );
}

/** Exemplo do chat (dados fictícios). */
function ExemploChat() {
  const p = usePasso(5);
  return (
    <div className="flex h-[330px] flex-col justify-end gap-2 overflow-hidden rounded-xl bg-superficie-2 p-3" role="img"
      aria-label="Exemplo: a pessoa pede uma nota igual à última, com outro valor; o assistente mostra o resumo e emite depois da confirmação.">
      <Balao eu visivel={p >= 1}>Emite uma nota igual à última da Padaria Exemplo, só muda o valor para R$ 2.500,00.</Balao>
      <Digitando visivel={p === 1} />
      <Balao visivel={p >= 2}>
        <p className="font-medium">Confira antes de emitir:</p>
        <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          <dt className="text-texto-2">Tomador</dt><dd>Padaria Exemplo Ltda</dd>
          <dt className="text-texto-2">Serviço</dt><dd>17.19 · Contabilidade</dd>
          <dt className="text-texto-2">Valor</dt><dd className="font-num font-medium">R$ 2.500,00</dd>
          <dt className="text-texto-2">ISS (2%)</dt><dd className="font-num">R$ 50,00</dd>
        </dl>
      </Balao>
      <Balao eu visivel={p >= 3}>Pode emitir.</Balao>
      <Digitando visivel={p === 3} />
      <Balao visivel={p >= 4}>
        <p className="flex items-center gap-1.5 font-medium"><Check className="size-4 text-[var(--autorizada)]" aria-hidden /> NFS-e nº 128 autorizada</p>
        <span className={cn("mt-1.5 inline-flex items-center gap-1.5 rounded-md bg-superficie-2 px-2 py-1 text-xs", aparece(p >= 5))}>
          <FileText className="size-3.5" aria-hidden /> DANFSe-128.pdf
        </span>
      </Balao>
    </div>
  );
}

const PEDIDOS = [
  "Emita igual à última nota",
  "Igual à nota nº 2",
  "Igual à penúltima, para outro tomador",
  "Repete a de outubro com valor de R$ 3.000,00",
  "Cancela a nota 127, saiu com valor errado",
  "Por que a minha nota foi rejeitada?",
  "Configura a Padaria Exemplo para emitir notas",
];

/** Exemplos de pedidos livres (mostra que dá para pedir coisas específicas). */
function Pedidos() {
  return (
    <div className="mt-3">
      <p className="text-xs font-medium text-texto-2">Você pode pedir, por exemplo:</p>
      <ul className="mt-1.5 flex flex-wrap gap-1.5">
        {PEDIDOS.map((t) => (
          <li key={t} className="rounded-full border border-borda bg-superficie px-2.5 py-1 text-xs text-texto">“{t}”</li>
        ))}
      </ul>
    </div>
  );
}

/** Exemplo do MCP: o assistente da pessoa chamando as ferramentas do Contask NF (dados fictícios). */
function ExemploMcp() {
  const p = usePasso(4);
  const Ferramenta = ({ nome, visivel }: { nome: string; visivel: boolean }) => (
    <div className={cn("flex items-center gap-2 font-mono text-[11px] text-texto-2", aparece(visivel))}>
      <span className="flex size-5 items-center justify-center rounded-md bg-destaque-suave text-destaque"><Plug className="size-3" aria-hidden /></span>
      contask-nf · <span className="text-texto">{nome}</span>
      <Check className="size-3.5 text-[var(--autorizada)]" aria-hidden />
    </div>
  );
  return (
    <div className="flex h-[330px] flex-col overflow-hidden rounded-xl bg-superficie-2" role="img"
      aria-label="Exemplo: no assistente da pessoa, ela pede as notas de novembro e o assistente consulta o Contask NF pelo MCP.">
      <div className="flex items-center gap-2 border-b border-borda px-3 py-2 text-xs text-texto-2">
        <Bot className="size-4" aria-hidden /> Seu assistente de IA
        <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-superficie px-2 py-0.5 ring-1 ring-borda"><span className="size-1.5 rounded-full bg-[var(--autorizada)]" /> Contask NF conectado</span>
      </div>
      <div className="flex flex-1 flex-col justify-end gap-2 p-3">
        <Balao eu visivel={p >= 1}>Quanto a Exemplo Serviços emitiu em novembro? Cancela a nota 127, saiu com valor errado.</Balao>
        <Ferramenta nome="consultar_notas" visivel={p >= 2} />
        <Ferramenta nome="preparar_cancelamento" visivel={p >= 2} />
        <Balao visivel={p >= 3}>
          Em novembro foram <b>14 notas</b>, total de <span className="font-num font-medium">R$ 31.420,00</span>.
          <span className="mt-1.5 block">A nota 127 (R$ 1.800,00, Padaria Exemplo) está pronta para cancelar. Confirma?</span>
        </Balao>
        <Balao eu visivel={p >= 4}>Confirmo.</Balao>
      </div>
    </div>
  );
}

/** Botão do topo: reabre as novidades; mostra um ponto enquanto a versão atual não foi vista. */
export function BotaoNovidades() {
  const [pendente, setPendente] = useState(novidadesPendentes);
  useEffect(() => {
    const atualizar = () => setPendente(novidadesPendentes());
    window.addEventListener("contask:novidades-vistas", atualizar);
    return () => window.removeEventListener("contask:novidades-vistas", atualizar);
  }, []);
  return (
    <Dica texto="Novidades" lado="bottom">
      <Button variante="fantasma" tamanho="icone" aria-label={pendente ? "Novidades (nova)" : "Novidades"} onClick={abrirNovidades} className="relative">
        <Sparkles />
        {pendente && <span className="absolute right-1.5 top-1.5 size-2 rounded-full bg-destaque ring-2 ring-superficie" aria-hidden />}
      </Button>
    </Dica>
  );
}
