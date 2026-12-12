import { BookOpen, Check, Copy, Download, FileJson, LogIn } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { MenuTema } from "@/layout/MenuTema";
import { cn } from "@/lib/utils";
import {
  ATUALIZADA_EM, BOAS_PRATICAS, CAMPOS_NOTA, COMPLEMENTOS, ENDPOINTS, EXEMPLO_NOTA, EXEMPLOS_CODIGO, HISTORICO, INTRODUCAO,
  URL_BASE, VERSAO, type CampoDoc, type EndpointDoc, type Exemplo, type SecaoDoc,
} from "./conteudoApi";

const COR_METODO: Record<string, string> = {
  GET: "bg-autorizada-suave text-autorizada",
  POST: "bg-destaque-suave text-destaque",
  PUT: "bg-rejeitada-suave text-rejeitada",
  DELETE: "bg-cancelada-suave text-cancelada",
};

function Metodo({ metodo }: { metodo: string }) {
  return (
    <span className={cn("inline-flex h-6 shrink-0 items-center rounded-md px-2 font-mono text-xs font-semibold", COR_METODO[metodo] ?? "bg-superficie-2")}>
      {metodo}
    </span>
  );
}

export function BlocoCodigo({ exemplo }: { exemplo: Exemplo }) {
  const [ok, setOk] = useState(false);
  return (
    <figure className="doc-codigo overflow-hidden rounded-xl border border-borda bg-superficie-2">
      <figcaption className="flex items-center justify-between gap-2 border-b border-borda px-3 py-1.5 text-xs text-texto-2">
        <span>{exemplo.titulo}</span>
        <button type="button" className="doc-sem-impressao inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 hover:bg-superficie hover:text-texto"
          onClick={() => navigator.clipboard?.writeText(exemplo.codigo).then(() => { setOk(true); setTimeout(() => setOk(false), 1200); })}
          aria-label={`Copiar: ${exemplo.titulo}`}>
          {ok ? <Check className="size-3.5 text-autorizada" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
          {ok ? "Copiado" : "Copiar"}
        </button>
      </figcaption>
      <pre className="overflow-x-auto p-3 font-mono text-[12.5px] leading-relaxed"><code>{exemplo.codigo}</code></pre>
    </figure>
  );
}

function Tabela({ colunas, linhas }: { colunas: string[]; linhas: ReactNode[][] }) {
  return (
    <div className="doc-tabela overflow-x-auto rounded-xl border border-borda">
      <table className="w-full text-left text-sm">
        <thead className="bg-superficie-2 text-xs text-texto-2">
          <tr>{colunas.map((c) => <th key={c} scope="col" className="px-3 py-2 font-medium">{c}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-borda">
          {linhas.map((l, i) => (
            <tr key={i} className="align-top">{l.map((v, j) => <td key={j} className={cn("px-3 py-2", j === 0 && "whitespace-nowrap font-medium")}>{v}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const ROTULO_OBRIGATORIO = { sim: "Sim", "não": "Não", condicional: "Depende" } as const;

function TabelaCampos({ itens }: { itens: CampoDoc[] }) {
  const comObrigatorio = itens.some((c) => c.obrigatorio);
  return (
    <Tabela
      colunas={comObrigatorio ? ["Campo", "Tipo", "Obrigatório", "Descrição"] : ["Campo", "Tipo", "Descrição"]}
      linhas={itens.map((c) => [
        <code key="n" className="font-mono text-[12.5px]">{c.nome}</code>,
        <span key="t" className="whitespace-nowrap text-texto-2">{c.tipo}</span>,
        ...(comObrigatorio ? [<span key="o" className={cn("whitespace-nowrap", c.obrigatorio === "sim" && "font-medium")}>{ROTULO_OBRIGATORIO[c.obrigatorio ?? "não"]}</span>] : []),
        c.descricao,
      ])}
    />
  );
}

function Secao({ s }: { s: SecaoDoc }) {
  return (
    <section id={s.id} className="doc-secao scroll-mt-20 space-y-3">
      <h2 className="text-lg font-semibold tracking-tight">{s.titulo}</h2>
      {s.paragrafos?.map((p, i) => <p key={i} className="text-sm leading-relaxed text-texto-2">{p}</p>)}
      {s.lista && (
        <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-texto-2">
          {s.lista.map((x, i) => <li key={i}>{x}</li>)}
        </ul>
      )}
      {s.tabela && <Tabela colunas={s.tabela.colunas} linhas={s.tabela.linhas} />}
      {s.campos?.map((c) => <div key={c.titulo} className="space-y-2"><h3 className="text-sm font-semibold">{c.titulo}</h3><TabelaCampos itens={c.itens} /></div>)}
      {s.exemplos?.map((e) => <BlocoCodigo key={e.titulo} exemplo={e} />)}
    </section>
  );
}

function Endpoint({ ep }: { ep: EndpointDoc }) {
  const [metodo, caminho] = ep.rota.split(" ");
  return (
    <section id={ep.id} className="doc-secao scroll-mt-20 space-y-3 rounded-2xl border border-borda bg-superficie p-4 sm:p-5">
      <div className="space-y-2">
        <h3 className="text-base font-semibold">{ep.titulo}</h3>
        <div className="flex min-w-0 items-center gap-2">
          <Metodo metodo={metodo} />
          <code className="break-all font-mono text-[13px]">{caminho.replace("/api/v1", "")}</code>
        </div>
      </div>
      <p className="text-sm leading-relaxed text-texto-2">{ep.resumo}</p>
      {ep.detalhes && (
        <ul className="list-disc space-y-1 pl-5 text-sm leading-relaxed text-texto-2">
          {ep.detalhes.map((d, i) => <li key={i}>{d}</li>)}
        </ul>
      )}
      {ep.campos?.map((c) => (
        <div key={c.titulo} className="space-y-2">
          <h4 className="text-sm font-semibold">{c.titulo}</h4>
          <TabelaCampos itens={c.itens} />
        </div>
      ))}
      {ep.exemplos?.map((e) => <BlocoCodigo key={e.titulo} exemplo={e} />)}
      {ep.respostas && (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold">Respostas</h4>
          <Tabela colunas={["HTTP", "Quando"]} linhas={ep.respostas.map((r) => [r.status, r.quando])} />
        </div>
      )}
    </section>
  );
}

const INDICE = [
  ...INTRODUCAO.map((s) => ({ id: s.id, titulo: s.titulo })),
  { id: "rotas", titulo: "Rotas" },
  ...ENDPOINTS.map((e) => ({ id: e.id, titulo: e.titulo, rota: e.rota })),
  { id: "objeto-nota", titulo: "Objeto nota" },
  ...COMPLEMENTOS.map((s) => ({ id: s.id, titulo: s.titulo })),
  { id: "exemplos", titulo: "Exemplos de código" },
  { id: "boas-praticas", titulo: "Boas práticas" },
  { id: "historico", titulo: "Histórico de mudanças" },
];

function Indice() {
  return (
    <nav aria-label="Índice da documentação" className="doc-sem-impressao sticky top-20 hidden max-h-[calc(100vh-6rem)] w-56 shrink-0 overflow-y-auto pr-2 text-sm lg:block">
      <ul className="space-y-0.5">
        {INDICE.map((i) => (
          <li key={i.id}>
            <a href={`#${i.id}`} className={cn("block rounded-lg px-2 py-1 text-texto-2 hover:bg-superficie-2 hover:text-texto",
              "rota" in i && "pl-4 text-[13px]", i.id === "rotas" && "mt-2 font-medium text-texto")}>
              {i.titulo}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** Documentação completa da API pública (fonte: conteudoApi.ts). */
export function DocumentacaoApi() {
  return (
    <div className="flex gap-8">
      <Indice />
      <article className="min-w-0 flex-1 space-y-10">
        <header className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-xs text-texto-2">
            <span className="rounded-md bg-destaque-suave px-2 py-0.5 font-medium text-destaque">Versão {VERSAO}</span>
            <span>Atualizada em {ATUALIZADA_EM}</span>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">API de emissão de NFS-e</h1>
          <p className="max-w-2xl text-sm leading-relaxed text-texto-2">
            Emita notas fiscais de serviço a partir do seu sistema, com o PDF e o XML prontos, e mande os XMLs do mês
            para o contador sem esforço.
          </p>
          <code className="inline-block break-all rounded-lg bg-superficie-2 px-2.5 py-1 font-mono text-[13px]">{URL_BASE}</code>
        </header>

        {INTRODUCAO.map((s) => <Secao key={s.id} s={s} />)}

        <section id="rotas" className="scroll-mt-20 space-y-4">
          <h2 className="text-lg font-semibold tracking-tight">Rotas</h2>
          <Tabela colunas={["Método", "Rota", "Para que serve"]}
            linhas={ENDPOINTS.map((e) => {
              const [m, c] = e.rota.split(" ");
              return [<Metodo key="m" metodo={m} />, <a key="c" href={`#${e.id}`} className="font-num text-[12.5px] text-destaque hover:underline">{c.replace("/api/v1", "")}</a>, e.titulo];
            })} />
          {ENDPOINTS.map((e) => <Endpoint key={e.id} ep={e} />)}
        </section>

        <section id="objeto-nota" className="doc-secao scroll-mt-20 space-y-3">
          <h2 className="text-lg font-semibold tracking-tight">Objeto nota</h2>
          <p className="text-sm leading-relaxed text-texto-2">É o que a emissão, a consulta, a lista e o cancelamento devolvem.</p>
          <TabelaCampos itens={CAMPOS_NOTA} />
          <BlocoCodigo exemplo={{ titulo: "Exemplo", linguagem: "json", codigo: EXEMPLO_NOTA }} />
        </section>

        {COMPLEMENTOS.map((s) => <Secao key={s.id} s={s} />)}

        <section id="exemplos" className="doc-secao scroll-mt-20 space-y-3">
          <h2 className="text-lg font-semibold tracking-tight">Exemplos de código</h2>
          {EXEMPLOS_CODIGO.map((e) => <BlocoCodigo key={e.titulo} exemplo={e} />)}
        </section>

        <section id="boas-praticas" className="doc-secao scroll-mt-20 space-y-3">
          <h2 className="text-lg font-semibold tracking-tight">Boas práticas</h2>
          <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-texto-2">
            {BOAS_PRATICAS.map((b, i) => <li key={i}>{b}</li>)}
          </ul>
        </section>

        <section id="historico" className="doc-secao scroll-mt-20 space-y-3">
          <h2 className="text-lg font-semibold tracking-tight">Histórico de mudanças</h2>
          {HISTORICO.map((h) => (
            <div key={h.versao} className="text-sm">
              <p className="font-medium">Versão {h.versao} · {h.data}</p>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-texto-2">{h.mudancas.map((m, i) => <li key={i}>{m}</li>)}</ul>
            </div>
          ))}
        </section>
      </article>
    </div>
  );
}

/** Ações da documentação: baixar em PDF (impressão do navegador, na página pública) e a especificação OpenAPI. */
export function AcoesDocumentacao({ publico, className }: { publico?: boolean; className?: string }) {
  return (
    <div className={cn("doc-sem-impressao flex flex-wrap gap-2", className)}>
      {publico ? (
        <Button variante="secundario" tamanho="pequeno" onClick={() => window.print()}><Download /> Baixar em PDF</Button>
      ) : (
        <Button variante="secundario" tamanho="pequeno" asChild>
          <a href="/desenvolvedores?imprimir=1" target="_blank" rel="noreferrer"><Download /> Baixar em PDF</a>
        </Button>
      )}
      <Button variante="secundario" tamanho="pequeno" asChild>
        <a href="/api/v1/openapi.json" target="_blank" rel="noreferrer"><FileJson /> OpenAPI</a>
      </Button>
    </div>
  );
}

/** Portal público do desenvolvedor (/desenvolvedores): a documentação, sem login. */
export function PortalDesenvolvedor() {
  // /desenvolvedores?imprimir=1 (botão da área logada): abre já na impressão, para salvar em PDF
  useEffect(() => {
    // Página pública: conta a visita como as do site (sem cookie e sem dado pessoal), em Acessos do site
    void fetch("/api/publico/visita", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pagina: (location.pathname + location.search).slice(0, 300), referencia: document.referrer.slice(0, 500) || null, largura: innerWidth }),
    }).catch(() => undefined);
  }, []);
  useEffect(() => {
    // Link direto para uma seção (/desenvolvedores#emitir)
    if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
    if (new URLSearchParams(window.location.search).get("imprimir") !== "1") return;
    const t = setTimeout(() => window.print(), 600);
    return () => clearTimeout(t);
  }, []);
  return (
    <div className="min-h-screen bg-fundo">
      <header className="doc-sem-impressao sticky top-0 z-10 border-b border-borda bg-fundo/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4">
          <Link to="/desenvolvedores" className="flex min-w-0 items-center gap-2">
            <span className="text-base font-semibold tracking-tight">Contask <span className="text-destaque">NF</span></span>
            <span className="hidden items-center gap-1 text-sm text-texto-2 sm:flex"><BookOpen className="size-4" aria-hidden /> Desenvolvedores</span>
          </Link>
          <div className="flex items-center gap-2">
            <AcoesDocumentacao publico className="hidden md:flex" />
            <Button variante="primario" tamanho="pequeno" asChild>
              <Link to="/desenvolvedor"><LogIn /> <span className="hidden sm:inline">Entrar e criar chave</span><span className="sm:hidden">Entrar</span></Link>
            </Button>
            <MenuTema />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8">
        <AcoesDocumentacao publico className="mb-6 md:hidden" />
        {/* Só na impressão (PDF entregue aos clientes): a marca e onde fica a versão sempre atualizada */}
        <div className="mb-8 hidden border-b border-borda pb-4 print:block">
          <div className="text-xl font-semibold tracking-tight">Contask <span className="text-destaque">NF</span></div>
          <p className="mt-1 text-sm text-texto-2">Documentação da API para desenvolvedores. Versão sempre atualizada em app.contasknf.com.br/desenvolvedores</p>
        </div>
        <DocumentacaoApi />
      </main>
    </div>
  );
}
