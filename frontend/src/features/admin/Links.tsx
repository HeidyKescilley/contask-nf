import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Link2, Loader2, MousePointerClick, Pencil, Plus, Power, Search, ShieldCheck, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Dica } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { formatarData } from "@/lib/formato";
import { useSessaoAdmin } from "@/lib/sessaoAdmin";

interface Estatisticas {
  cliques: number; pessoas: number; celular: number; visitas: number; visitantes: number; leads: number; contas: number; assinantes: number;
  por_dia: { dia: string; cliques: number }[];
}
interface Link {
  id: number; codigo: string; nome: string; destino: string; origem: string; meio: string; campanha: string;
  observacao: string | null; ativo: boolean; criado_em: string; url_curta: string; url_final: string;
  cliques_total: number; estatisticas: Estatisticas | null;
}
interface Resposta {
  links: Link[]; dias: number; periodo: { inicio: string; fim: string }; base_curta: string;
  origens: Record<string, string>; meios: Record<string, string>; destinos: Record<string, string>; campanhas: string[];
}

const CHAVE = ["admin", "links"];
/** Mesmo padrão do servidor: minúsculas, sem acento, espaços viram hífen. */
const normalizar = (v: string, tam = 60) => v.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().trim()
  .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, tam);
const pct = (a: number, b: number) => (b ? `${Math.round((a / b) * 100)}%` : "—");

function Copiar({ texto, rotulo }: { texto: string; rotulo: string }) {
  const [ok, setOk] = useState(false);
  return (
    <Button tamanho="pequeno" aria-label={rotulo}
      onClick={() => navigator.clipboard?.writeText(texto).then(() => { setOk(true); toast.success("Link copiado."); setTimeout(() => setOk(false), 1500); })}>
      {ok ? <Check /> : <Copy />} Copiar
    </Button>
  );
}

export function Links() {
  const sessao = useSessaoAdmin();
  const admin = !!sessao.data?.usuario;
  const [dias, setDias] = useState(30);
  const [busca, setBusca] = useState("");
  const [campanha, setCampanha] = useState("");
  const [editar, setEditar] = useState<Link | "novo" | null>(null);
  const qc = useQueryClient();
  const lista = useQuery({ queryKey: [...CHAVE, dias], queryFn: () => api<Resposta>(`/api/admin/links?dias=${dias}`), enabled: admin });
  const apagar = useMutation({
    mutationFn: (l: Link) => api(`/api/admin/links/${l.id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: CHAVE }); toast.success("Link apagado."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const alternar = useMutation({
    mutationFn: (l: Link) => api(`/api/admin/links/${l.id}`, {
      method: "PUT", body: JSON.stringify({ nome: l.nome, destino: l.destino, origem: l.origem, meio: l.meio, campanha: l.campanha, observacao: l.observacao ?? "", ativo: !l.ativo }),
    }),
    onSuccess: () => qc.invalidateQueries({ queryKey: CHAVE }),
    onError: (e) => toast.error((e as Error).message),
  });

  const d = lista.data;
  const links = useMemo(() => {
    const t = busca.trim().toLowerCase();
    return (d?.links ?? []).filter((l) => (!campanha || l.campanha === campanha)
      && (!t || [l.nome, l.codigo, l.origem, l.meio, l.campanha].some((x) => x.toLowerCase().includes(t))));
  }, [d, busca, campanha]);
  const soma = (k: keyof Omit<Estatisticas, "por_dia">) => links.reduce((s, l) => s + (l.estatisticas?.[k] ?? 0), 0);

  if (sessao.isLoading) return <Esqueleto className="h-64 w-full" />;
  if (!admin) return <EstadoVazio icone={ShieldCheck} titulo="Área restrita">Só o administrador do sistema acessa esta página.</EstadoVazio>;

  return (
    <>
      <Cabecalho titulo="Links rastreados"
        descricao="Um link curto para cada lugar onde o Contask é divulgado. Cada link conta os cliques e mostra quantas visitas, pedidos de teste e contas vieram dele."
        acoes={<Button variante="primario" onClick={() => setEditar("novo")}><Plus /> Novo link</Button>} />
      {lista.isLoading && <Esqueleto className="h-64 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {d && d.links.length === 0 && (
        <EstadoVazio icone={Link2} titulo="Nenhum link ainda"
          acao={<Button variante="primario" onClick={() => setEditar("novo")}><Plus /> Criar o primeiro link</Button>}>
          Crie um link para a bio do Instagram, um grupo de WhatsApp ou uma palestra e veja de onde vêm os acessos.
        </EstadoVazio>
      )}
      {d && d.links.length > 0 && (
        <>
          <div className="mb-3 flex flex-col gap-2 sm:flex-row">
            <div className="relative sm:w-72">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
              <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Nome, código ou origem" className="pl-9" aria-label="Buscar link" />
            </div>
            <Select value={campanha} onChange={(e) => setCampanha(e.target.value)} aria-label="Campanha" className="sm:w-56">
              <option value="">Todas as campanhas</option>
              {d.campanhas.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
            <Select value={dias} onChange={(e) => setDias(Number(e.target.value))} aria-label="Período" className="sm:w-44">
              <option value={7}>Últimos 7 dias</option>
              <option value={30}>Últimos 30 dias</option>
              <option value={90}>Últimos 90 dias</option>
              <option value={365}>Últimos 12 meses</option>
            </Select>
          </div>
          <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Indicador rotulo="Cliques" valor={soma("cliques")} detalhe={`${soma("pessoas")} pessoas`} />
            <Indicador rotulo="Visitas ao site" valor={soma("visitas")} detalhe={`${soma("visitantes")} visitantes`} />
            <Indicador rotulo="Pedidos de teste" valor={soma("leads")} detalhe={`${pct(soma("leads"), soma("pessoas"))} de quem clicou`} />
            <Indicador rotulo="Assinantes" valor={soma("assinantes")} detalhe={`de ${soma("contas")} contas criadas`} />
          </div>
          <p className="mb-3 text-xs text-texto-2">Período de {formatarData(d.periodo.inicio)} a {formatarData(d.periodo.fim)}. Pessoas são contadas por dia, sem cookie.</p>
          {links.length === 0 ? <EstadoVazio icone={Search} titulo="Nada encontrado">Nenhum link com esse filtro.</EstadoVazio> : (
            <ul className="space-y-3">
              {links.map((l) => <CartaoLink key={l.id} l={l} d={d} aoEditar={() => setEditar(l)}
                aoAlternar={() => alternar.mutate(l)} aoApagar={() => apagar.mutate(l)} />)}
            </ul>
          )}
        </>
      )}
      {d && (
        <Dialog open={!!editar} onOpenChange={(a) => !a && setEditar(null)}>
          {editar && <FormLink d={d} link={editar === "novo" ? null : editar} aoFechar={() => setEditar(null)} />}
        </Dialog>
      )}
    </>
  );
}

function Indicador({ rotulo, valor, detalhe }: { rotulo: string; valor: number; detalhe: string }) {
  return (
    <div className="rounded-2xl border border-borda bg-superficie px-4 py-3 shadow-1">
      <div className="text-xs text-texto-2">{rotulo}</div>
      <div className="font-num text-xl font-bold tabular-nums">{valor.toLocaleString("pt-BR")}</div>
      <div className="text-xs text-texto-2">{detalhe}</div>
    </div>
  );
}

function CartaoLink({ l, d, aoEditar, aoAlternar, aoApagar }: { l: Link; d: Resposta; aoEditar: () => void; aoAlternar: () => void; aoApagar: () => void }) {
  const e = l.estatisticas;
  const maximo = Math.max(1, ...(e?.por_dia ?? []).map((x) => x.cliques));
  return (
    <li className={`rounded-2xl border border-borda bg-superficie p-4 shadow-1 ${l.ativo ? "" : "opacity-70"}`}>
      <div className="flex flex-col gap-3 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{l.nome}</span>
            {!l.ativo && <Selo tom="neutro" icone={Power}>Desativado</Selo>}
            <Selo tom="destaque" icone={Link2}>{d.origens[l.origem] ?? l.origem}</Selo>
            <Selo tom="neutro" icone={MousePointerClick}>{d.meios[l.meio] ?? l.meio}</Selo>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <code className="break-all rounded-md bg-superficie-2 px-2 py-1 font-num text-texto">{l.url_curta.replace(/^https:\/\//, "")}</code>
            <Copiar texto={l.url_curta} rotulo={`Copiar o link ${l.codigo}`} />
          </div>
          <div className="text-xs text-texto-2">
            Campanha <span className="font-medium text-texto">{l.campanha}</span> · leva para {d.destinos[l.destino] ?? l.destino}
            {" · "}criado em {formatarData(l.criado_em)} · {l.cliques_total.toLocaleString("pt-BR")} cliques desde o início
          </div>
          {l.observacao && <p className="text-xs text-texto-2">{l.observacao}</p>}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Button tamanho="pequeno" onClick={aoEditar}><Pencil /> Editar</Button>
          <Button tamanho="pequeno" variante="fantasma" onClick={aoAlternar}><Power /> {l.ativo ? "Desativar" : "Ativar"}</Button>
          {l.cliques_total === 0 && <Button tamanho="pequeno" variante="fantasma" onClick={aoApagar}><Trash2 /> Apagar</Button>}
        </div>
      </div>
      {e && (
        <div className="mt-3 grid gap-3 border-t border-borda pt-3 lg:grid-cols-[1fr_auto] lg:items-end">
          <dl className="grid grid-cols-3 gap-x-4 gap-y-2 text-sm sm:grid-cols-6">
            {[["Cliques", e.cliques], ["Pessoas", e.pessoas], ["Visitas", e.visitas], ["Pedidos", e.leads], ["Contas", e.contas], ["Assinantes", e.assinantes]].map(([r, v]) => (
              <div key={r as string}><dt className="text-xs text-texto-2">{r}</dt><dd className="font-num font-semibold tabular-nums">{(v as number).toLocaleString("pt-BR")}</dd></div>
            ))}
          </dl>
          <div className="flex items-end gap-px" role="img" aria-label={`Cliques por dia: ${e.cliques} no período`} style={{ height: 36 }}>
            {e.por_dia.slice(-30).map((x) => (
              <Dica key={x.dia} texto={`${formatarData(x.dia)}: ${x.cliques} clique${x.cliques === 1 ? "" : "s"}`}>
                <span className="block w-1.5 rounded-t-sm bg-primaria" style={{ height: `${Math.max(2, (x.cliques / maximo) * 36)}px`, opacity: x.cliques ? 1 : 0.18 }} />
              </Dica>
            ))}
          </div>
        </div>
      )}
      {e && e.pessoas > 0 && (
        <p className="mt-2 text-xs text-texto-2">
          {pct(e.leads, e.pessoas)} de quem clicou pediu o teste · {pct(e.celular, e.cliques)} dos cliques pelo celular
        </p>
      )}
    </li>
  );
}

function FormLink({ d, link, aoFechar }: { d: Resposta; link: Link | null; aoFechar: () => void }) {
  const qc = useQueryClient();
  const [nome, setNome] = useState(link?.nome ?? "");
  const destinoConhecido = !link || link.destino in d.destinos;
  const [destino, setDestino] = useState(link ? (destinoConhecido ? link.destino : "outro") : "/30-dias-gratis/");
  const [destinoOutro, setDestinoOutro] = useState(link && !destinoConhecido ? link.destino : "");
  const [origem, setOrigem] = useState(link?.origem ?? "");
  const [meio, setMeio] = useState(link?.meio ?? "");
  const [campanha, setCampanha] = useState(link?.campanha ?? "");
  const [codigo, setCodigo] = useState("");
  const [observacao, setObservacao] = useState(link?.observacao ?? "");
  const destinoFinal = destino === "outro" ? destinoOutro : destino;
  const salvar = useMutation({
    mutationFn: () => api<Link>(link ? `/api/admin/links/${link.id}` : "/api/admin/links", {
      method: link ? "PUT" : "POST",
      body: JSON.stringify({ nome, destino: destinoFinal, origem, meio, campanha, codigo, observacao, ativo: link?.ativo ?? true }),
    }),
    onSuccess: async (l) => {
      await qc.invalidateQueries({ queryKey: CHAVE });
      if (!link) navigator.clipboard?.writeText(l.url_curta).catch(() => {});
      toast.success(link ? "Link atualizado." : `Link criado e copiado: ${l.url_curta.replace(/^https:\/\//, "")}`);
      aoFechar();
    },
  });
  const codigoPrevisto = link?.codigo ?? (normalizar(codigo, 40) || `${normalizar(origem, 40) || "origem"}-${normalizar(meio, 40) || "meio"}`);
  const pronto = nome.trim().length >= 2 && normalizar(origem).length >= 2 && normalizar(meio).length >= 2 && normalizar(campanha).length >= 2 && !!destinoFinal;

  return (
    <DialogContent titulo={link ? "Editar link" : "Novo link rastreado"} descricao="Origem, meio e campanha viram os parâmetros do link (utm). Use sempre os mesmos nomes para comparar os resultados." largo>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (pronto) salvar.mutate(); }}>
        <Campo rotulo="Onde o link vai ser usado" obrigatorio ajuda="Ex.: Bio do Instagram, grupo de contadores do DF, palestra no CRC.">
          {(p) => <Input {...p} value={nome} onChange={(e) => setNome(e.target.value)} maxLength={120} autoFocus />}
        </Campo>
        <div className="grid gap-4 sm:grid-cols-3">
          <Campo rotulo="Origem" obrigatorio ajuda="De onde a pessoa vem.">
            {(p) => <Select {...p} value={origem in d.origens || !origem ? origem : "__"} onChange={(e) => setOrigem(e.target.value === "__" ? "" : e.target.value)}>
              <option value="">Escolha</option>
              {Object.entries(d.origens).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              {origem && !(origem in d.origens) && <option value="__">{origem}</option>}
            </Select>}
          </Campo>
          <Campo rotulo="Meio" obrigatorio ajuda="Como o link aparece.">
            {(p) => <Select {...p} value={meio in d.meios || !meio ? meio : "__"} onChange={(e) => setMeio(e.target.value === "__" ? "" : e.target.value)}>
              <option value="">Escolha</option>
              {Object.entries(d.meios).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              {meio && !(meio in d.meios) && <option value="__">{meio}</option>}
            </Select>}
          </Campo>
          <Campo rotulo="Campanha" obrigatorio ajuda="Agrupa links da mesma ação.">
            {(p) => <>
              <Input {...p} value={campanha} onChange={(e) => setCampanha(e.target.value)} list="campanhas-existentes" maxLength={60} placeholder="ex.: lancamento-dezembro" />
              <datalist id="campanhas-existentes">{d.campanhas.map((c) => <option key={c} value={c} />)}</datalist>
            </>}
          </Campo>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Campo rotulo="Destino">
            {(p) => <Select {...p} value={destino} onChange={(e) => setDestino(e.target.value)}>
              {Object.entries(d.destinos).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              <option value="outro">Outra página do site ou do sistema</option>
            </Select>}
          </Campo>
          {destino === "outro" ? (
            <Campo rotulo="Endereço" obrigatorio ajuda="Começando com / (página do site) ou https://app.contasknf.com.br/...">
              {(p) => <Input {...p} value={destinoOutro} onChange={(e) => setDestinoOutro(e.target.value)} placeholder="/emissor/#preco" maxLength={300} />}
            </Campo>
          ) : !link ? (
            <Campo rotulo="Código do link (opcional)" ajuda="Vazio: origem-meio. Não muda depois de criado.">
              {(p) => <Input {...p} value={codigo} onChange={(e) => setCodigo(e.target.value)} maxLength={40} placeholder={codigoPrevisto} />}
            </Campo>
          ) : <div />}
        </div>
        <Campo rotulo="Observação">
          {(p) => <Input {...p} value={observacao} onChange={(e) => setObservacao(e.target.value)} maxLength={300} placeholder="Ex.: post fixado de 16/12, impresso no folheto" />}
        </Campo>
        <div className="rounded-lg bg-superficie-2 px-3 py-2 text-sm">
          <div className="text-xs text-texto-2">Link para divulgar</div>
          <div className="break-all font-num">{d.base_curta.replace(/^https:\/\//, "")}{codigoPrevisto}</div>
          {!link && normalizar(codigo, 40) === "" && <div className="mt-1 text-xs text-texto-2">Se esse código já existir, o sistema acrescenta um número.</div>}
        </div>
        {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
        <div className="flex justify-end gap-2">
          <Button type="button" variante="fantasma" onClick={aoFechar}>Cancelar</Button>
          <Button type="submit" variante="primario" disabled={!pronto || salvar.isPending}>
            {salvar.isPending && <Loader2 className="animate-spin" />} {link ? "Salvar" : "Criar e copiar link"}
          </Button>
        </div>
      </form>
    </DialogContent>
  );
}
