import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Loader2, Package, Pencil, Plus, Search, Trash2, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { AbasBotoes } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { CamposMunicipio } from "@/features/emissor/CamposMunicipio";
import { api } from "@/lib/api";
import { apenasDigitos, mascararCep, type ConsultaTomador, type Tomador } from "@/lib/emissor";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import {
  CSOSN, ORIGENS, SITUACOES_ICMS, nomeModelo, prefixoApi, type ModeloMercadoria, type ProdutoNfe,
} from "@/lib/emissorMercadoria";
import { documentoValido, formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasMercadoria } from "./Abas";
import { CampoNcm } from "./Emitir";

type Aba = "produtos" | "clientes";

export function CadastrosMercadoria({ modelo }: { modelo: ModeloMercadoria }) {
  const [params, setParams] = useSearchParams();
  const aba: Aba = params.get("aba") === "clientes" ? "clientes" : "produtos";
  return (
    <>
      <Cabecalho titulo={`Emissor de ${nomeModelo(modelo)}`}
        descricao="Produtos e clientes salvos para preencher a nota mais rápido. Também dá para criar os dois durante a emissão." />
      <AbasMercadoria modelo={modelo} />
      <AbasBotoes<Aba> rotulo="Cadastros" className="mb-4" valor={aba}
        aoTrocar={(id) => setParams((p) => { const q = new URLSearchParams(p); q.set("aba", id); return q; }, { replace: true })}
        itens={[{ id: "produtos", rotulo: "Produtos" }, { id: "clientes", rotulo: "Clientes" }]} />
      {aba === "produtos" ? <ListaProdutos modelo={modelo} /> : <ListaClientes />}
    </>
  );
}

// ---------------------------------------------------------------------------
// Produtos (de cada empresa)
// ---------------------------------------------------------------------------

function ListaProdutos({ modelo }: { modelo: ModeloMercadoria }) {
  const { empresa, carregando } = useEmpresaSelecionada();
  const [busca, setBusca] = useState("");
  const [editando, setEditando] = useState<ProdutoNfe | "novo" | null>(null);
  const qc = useQueryClient();
  const apiBase = prefixoApi(modelo);
  const lista = useQuery({
    queryKey: ["emissor-mercadoria", "produtos", empresa?.id, busca],
    queryFn: () => api<ProdutoNfe[]>(`${apiBase}/empresas/${empresa!.id}/produtos?q=${encodeURIComponent(busca.trim())}`),
    enabled: !!empresa,
  });
  const apagar = useMutation({
    mutationFn: (p: ProdutoNfe) => api(`${apiBase}/produtos/${p.id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["emissor-mercadoria", "produtos"] }); toast.success("Produto apagado."); },
    onError: (e) => toast.error((e as Error).message),
  });

  if (carregando) return <Esqueleto className="h-64 w-full" />;
  if (!empresa) return <EstadoSemEmpresa icone={Building2} />;
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
          <Input className="pl-9" placeholder="Nome, código, NCM ou código de barras" value={busca}
            onChange={(e) => setBusca(e.target.value)} aria-label="Buscar produto" />
        </div>
        <Button variante="primario" className="ml-auto" onClick={() => setEditando("novo")}><Plus /> Novo produto</Button>
      </div>
      <p className="mb-3 text-xs text-texto-2">Produtos de {nomeExibicao(empresa)}. Cada empresa tem os seus.</p>
      {lista.isLoading && <Esqueleto className="h-48 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data && lista.data.length === 0 && (
        <EstadoVazio icone={Package} titulo={busca ? "Nenhum produto com essa busca" : "Nenhum produto cadastrado"}
          acao={!busca ? <Button variante="primario" onClick={() => setEditando("novo")}><Plus /> Cadastrar o primeiro</Button> : undefined}>
          {busca ? "Tente outra palavra." : "Cadastre os produtos que a empresa vende, ou salve um item na hora de emitir a nota."}
        </EstadoVazio>
      )}
      {lista.data && lista.data.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1">
          <table className="w-full text-sm">
            <thead className="bg-superficie-2 text-left text-xs text-texto-2">
              <tr>
                <th className="px-3 py-2.5 font-medium">Código</th>
                <th className="px-3 py-2.5 font-medium">Descrição</th>
                <th className="px-3 py-2.5 font-medium">NCM</th>
                <th className="px-3 py-2.5 font-medium">Unidade</th>
                <th className="px-3 py-2.5 text-right font-medium">Preço</th>
                <th className="px-3 py-2.5 font-medium">CSOSN</th>
                <th className="px-3 py-2.5"><span className="sr-only">Ações</span></th>
              </tr>
            </thead>
            <tbody>
              {lista.data.map((p) => (
                <tr key={p.id} className="border-t border-borda">
                  <td className="px-3 py-2.5 font-num">{p.codigo}</td>
                  <td className="px-3 py-2.5">
                    <div className="font-medium">{p.descricao}</div>
                    {!p.ativo && <Selo tom="neutro" icone={Package} className="mt-1">Inativo</Selo>}
                  </td>
                  <td className="px-3 py-2.5 font-num">{p.ncm}</td>
                  <td className="px-3 py-2.5">{p.unidade}</td>
                  <td className="px-3 py-2.5 text-right font-num">{p.valor_unitario != null ? moeda(p.valor_unitario) : "—"}</td>
                  <td className="px-3 py-2.5 font-num">{p.csosn}</td>
                  <td className="px-3 py-2.5">
                    <div className="flex justify-end gap-1">
                      <Button variante="fantasma" aria-label={`Editar ${p.descricao}`} onClick={() => setEditando(p)}><Pencil /></Button>
                      <Button variante="fantasma" aria-label={`Apagar ${p.descricao}`} disabled={apagar.isPending}
                        onClick={() => { if (confirm(`Apagar o produto ${p.descricao}? As notas já emitidas não mudam.`)) apagar.mutate(p); }}><Trash2 /></Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <JanelaProduto modelo={modelo} empresaId={empresa.id} produto={editando === "novo" ? null : editando}
        aberta={editando !== null} aoFechar={() => setEditando(null)} />
    </>
  );
}

const PRODUTO_VAZIO = { codigo: "", descricao: "", ncm: "", cest: "", gtin: "", unidade: "UN", valor_unitario: "", csosn: "102", origem: "0", ativo: true };

/** Criar ou editar um produto (também usada na emissão, com os dados do item já preenchidos). */
export function JanelaProduto({ modelo, empresaId, produto, inicial, aberta, aoFechar, aoSalvar }: {
  modelo: ModeloMercadoria; empresaId: number; produto: ProdutoNfe | null; aberta: boolean; aoFechar: () => void;
  inicial?: Partial<typeof PRODUTO_VAZIO>; aoSalvar?: (p: ProdutoNfe) => void;
}) {
  const qc = useQueryClient();
  const apiBase = prefixoApi(modelo);
  const [f, setF] = useState(PRODUTO_VAZIO);
  useEffect(() => {
    if (!aberta) return;
    setF(produto ? {
      codigo: produto.codigo, descricao: produto.descricao, ncm: produto.ncm, cest: produto.cest ?? "", gtin: produto.gtin ?? "",
      unidade: produto.unidade, valor_unitario: produto.valor_unitario != null ? String(produto.valor_unitario) : "",
      csosn: produto.csosn, origem: produto.origem, ativo: produto.ativo,
    } : { ...PRODUTO_VAZIO, ...inicial });
  }, [aberta, produto]); // eslint-disable-line react-hooks/exhaustive-deps
  const salvar = useMutation({
    mutationFn: () => {
      const corpo = JSON.stringify({
        codigo: f.codigo.trim(), descricao: f.descricao.trim(), ncm: apenasDigitos(f.ncm), cest: apenasDigitos(f.cest) || null,
        gtin: apenasDigitos(f.gtin) || null, unidade: f.unidade.trim().toUpperCase() || "UN",
        valor_unitario: f.valor_unitario === "" ? null : Number(String(f.valor_unitario).replace(",", ".")),
        csosn: f.csosn, origem: f.origem, ativo: f.ativo,
      });
      return produto
        ? api<ProdutoNfe>(`${apiBase}/produtos/${produto.id}`, { method: "PUT", body: corpo })
        : api<ProdutoNfe>(`${apiBase}/empresas/${empresaId}/produtos`, { method: "POST", body: corpo });
    },
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["emissor-mercadoria", "produtos"] });
      toast.success(produto ? "Produto atualizado." : "Produto cadastrado.");
      aoSalvar?.(p);
      aoFechar();
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const set = (k: keyof typeof f, v: string | boolean) => setF((x) => ({ ...x, [k]: v }));
  const gtin = apenasDigitos(f.gtin);
  return (
    <Dialog open={aberta} onOpenChange={(v) => !v && !salvar.isPending && aoFechar()}>
      <DialogContent largo titulo={produto ? "Editar produto" : "Novo produto"} descricao="Os dados vão para o item da nota. O CFOP vem do tipo de operação escolhido na emissão.">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
          <div className="grid gap-3 sm:grid-cols-4">
            <Campo rotulo="Código" obrigatorio ajuda="O código interno do produto (SKU).">{(p) => <Input {...p} value={f.codigo} maxLength={60} onChange={(e) => set("codigo", e.target.value)} />}</Campo>
            <Campo rotulo="Descrição" obrigatorio className="sm:col-span-3">{(p) => <Input {...p} value={f.descricao} maxLength={120} onChange={(e) => set("descricao", e.target.value)} />}</Campo>
            <CampoNcm apiBase={apiBase} valor={apenasDigitos(f.ncm)} aoMudar={(v) => set("ncm", v)} className="sm:col-span-2" />
            <Campo rotulo="CEST" ajuda="Só se o produto tiver ST.">{(p) => <Input {...p} inputMode="numeric" value={f.cest} onChange={(e) => set("cest", apenasDigitos(e.target.value).slice(0, 7))} />}</Campo>
            <Campo rotulo="Código de barras" ajuda="GTIN ou EAN, se tiver." erro={gtin && ![8, 12, 13, 14].includes(gtin.length) ? "O GTIN tem 8, 12, 13 ou 14 dígitos." : undefined}>
              {(p) => <Input {...p} inputMode="numeric" value={f.gtin} onChange={(e) => set("gtin", apenasDigitos(e.target.value).slice(0, 14))} />}
            </Campo>
            <Campo rotulo="Unidade">{(p) => <Input {...p} value={f.unidade} maxLength={6} onChange={(e) => set("unidade", e.target.value.toUpperCase())} />}</Campo>
            <Campo rotulo="Preço unitário">{(p) => <Input {...p} type="number" min="0" step="0.01" value={f.valor_unitario} onChange={(e) => set("valor_unitario", e.target.value)} />}</Campo>
            <Campo rotulo="CSOSN" className="sm:col-span-2">
              {(p) => <Select {...p} value={f.csosn} onChange={(e) => set("csosn", e.target.value)}>{CSOSN.map(([v, r]) => <option key={v} value={v}>{r}</option>)}</Select>}
            </Campo>
            <Campo rotulo="Origem da mercadoria" className="sm:col-span-4">
              {(p) => <Select {...p} value={f.origem} onChange={(e) => set("origem", e.target.value)}>{ORIGENS.map(([v, r]) => <option key={v} value={v}>{r}</option>)}</Select>}
            </Campo>
          </div>
          {produto && (
            <label className="flex min-h-11 items-center gap-2 text-sm font-medium">
              <input type="checkbox" className="size-4 accent-destaque" checked={f.ativo} onChange={(e) => set("ativo", e.target.checked)} />
              Ativo (aparece na busca da emissão)
            </label>
          )}
          <div className="flex justify-end gap-2 pt-1">
            <Button type="button" onClick={aoFechar} disabled={salvar.isPending}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={salvar.isPending}>{salvar.isPending && <Loader2 className="animate-spin" />} Salvar produto</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// Clientes (da conta: os mesmos tomadores da NFS-e, com a situação no ICMS)
// ---------------------------------------------------------------------------

const ROTULO_ICMS: Record<string, string> = { "1": "Contribuinte", "2": "Isento", "9": "Não contribuinte" };

function ListaClientes() {
  const [busca, setBusca] = useState("");
  const [editando, setEditando] = useState<Tomador | "novo" | null>(null);
  const qc = useQueryClient();
  const lista = useQuery({
    queryKey: ["emissor", "tomadores", busca],
    queryFn: () => api<Tomador[]>(`/api/emissor/tomadores?q=${encodeURIComponent(busca.trim())}`),
  });
  const apagar = useMutation({
    mutationFn: (t: Tomador) => api(`/api/emissor/tomadores/${t.id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["emissor", "tomadores"] }); toast.success("Cliente apagado."); },
    onError: (e) => toast.error((e as Error).message),
  });
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
          <Input className="pl-9" placeholder="Nome, CNPJ ou CPF" value={busca} onChange={(e) => setBusca(e.target.value)} aria-label="Buscar cliente" />
        </div>
        <Button variante="primario" className="ml-auto" onClick={() => setEditando("novo")}><Plus /> Novo cliente</Button>
      </div>
      <p className="mb-3 text-xs text-texto-2">Os clientes valem para todas as empresas da conta e são os mesmos tomadores do emissor de NFS-e.</p>
      {lista.isLoading && <Esqueleto className="h-48 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data && lista.data.length === 0 && (
        <EstadoVazio icone={Users} titulo={busca ? "Nenhum cliente com essa busca" : "Nenhum cliente salvo"}
          acao={!busca ? <Button variante="primario" onClick={() => setEditando("novo")}><Plus /> Cadastrar o primeiro</Button> : undefined}>
          {busca ? "Tente outra palavra." : "Cadastre os clientes com a inscrição estadual, ou salve o destinatário na hora de emitir."}
        </EstadoVazio>
      )}
      {lista.data && lista.data.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1">
          <table className="w-full text-sm">
            <thead className="bg-superficie-2 text-left text-xs text-texto-2">
              <tr>
                <th className="px-3 py-2.5 font-medium">Cliente</th>
                <th className="px-3 py-2.5 font-medium">Situação no ICMS</th>
                <th className="px-3 py-2.5 font-medium">Inscrição estadual</th>
                <th className="px-3 py-2.5 font-medium">Município</th>
                <th className="px-3 py-2.5"><span className="sr-only">Ações</span></th>
              </tr>
            </thead>
            <tbody>
              {lista.data.map((t) => {
                const completo = !!(t.cep && t.cod_municipio && t.logradouro && t.bairro);
                return (
                  <tr key={t.id} className="border-t border-borda">
                    <td className="px-3 py-2.5">
                      <div className="font-medium">{t.nome}</div>
                      <div className="text-xs text-texto-2 font-num">{t.documento.startsWith("EX") ? "Exterior" : formatarDoc(t.documento)}</div>
                    </td>
                    <td className="px-3 py-2.5">{t.indicador_ie ? ROTULO_ICMS[t.indicador_ie] : <span className="text-texto-2">Não informada</span>}</td>
                    <td className="px-3 py-2.5 font-num">{t.inscricao_estadual || "—"}</td>
                    <td className="px-3 py-2.5">
                      {t.municipio ? `${t.municipio}/${t.uf ?? ""}` : "—"}
                      {!completo && <div className="text-xs text-rejeitada">Endereço incompleto para a NF-e</div>}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex justify-end gap-1">
                        <Button variante="fantasma" aria-label={`Editar ${t.nome}`} onClick={() => setEditando(t)}><Pencil /></Button>
                        <Button variante="fantasma" aria-label={`Apagar ${t.nome}`} disabled={apagar.isPending}
                          onClick={() => { if (confirm(`Apagar o cliente ${t.nome}? As notas já emitidas não mudam.`)) apagar.mutate(t); }}><Trash2 /></Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <JanelaCliente cliente={editando === "novo" ? null : editando} aberta={editando !== null} aoFechar={() => setEditando(null)} />
    </>
  );
}

const CLIENTE_VAZIO = {
  documento: "", nome: "", indicador_ie: "9" as "1" | "2" | "9", inscricao_estadual: "", email: "", telefone: "",
  cep: "", uf: "", municipio: "", cod_municipio: "", logradouro: "", numero: "", complemento: "", bairro: "",
};

function JanelaCliente({ cliente, aberta, aoFechar }: { cliente: Tomador | null; aberta: boolean; aoFechar: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState(CLIENTE_VAZIO);
  useEffect(() => {
    if (!aberta) return;
    setF(cliente ? {
      documento: cliente.documento, nome: cliente.nome, indicador_ie: cliente.indicador_ie ?? (cliente.inscricao_estadual ? "1" : "9"),
      inscricao_estadual: cliente.inscricao_estadual ?? "", email: cliente.email ?? "", telefone: cliente.telefone ?? "",
      cep: cliente.cep ?? "", uf: cliente.uf ?? "", municipio: cliente.municipio ?? "", cod_municipio: cliente.cod_municipio ?? "",
      logradouro: cliente.logradouro ?? "", numero: cliente.numero ?? "", complemento: cliente.complemento ?? "", bairro: cliente.bairro ?? "",
    } : CLIENTE_VAZIO);
  }, [aberta, cliente]);
  const doc = apenasDigitos(f.documento);
  const ehCpf = doc.length === 11;
  const erroDoc = doc.length >= 11 && !documentoValido(doc) ? "CPF ou CNPJ inválido: confira os números." : undefined;
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const consultar = useMutation({
    mutationFn: () => api<ConsultaTomador>(`/api/emissor/tomadores/consulta/${doc}`),
    onSuccess: (r) => {
      const t = r.tomador;
      setF((x) => ({
        ...x, nome: t.nome || x.nome, cep: t.cep || x.cep, uf: t.uf || x.uf, municipio: t.municipio || x.municipio,
        cod_municipio: t.cod_municipio || x.cod_municipio, logradouro: t.logradouro || x.logradouro, numero: t.numero || x.numero,
        complemento: t.complemento || x.complemento, bairro: t.bairro || x.bairro, email: t.email || x.email,
      }));
      if (r.aviso) toast.message(r.aviso); else toast.success("Dados preenchidos. Confira e informe a situação no ICMS.");
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const salvar = useMutation({
    mutationFn: () => {
      const corpo = JSON.stringify({
        ...(cliente ?? {}), ...f, documento: doc, cep: apenasDigitos(f.cep) || null,
        inscricao_estadual: f.indicador_ie === "1" ? f.inscricao_estadual : null,
        email: f.email || null, telefone: f.telefone || null, complemento: f.complemento || null,
      });
      return cliente?.id
        ? api<Tomador>(`/api/emissor/tomadores/${cliente.id}`, { method: "PUT", body: corpo })
        : api<Tomador>("/api/emissor/tomadores", { method: "POST", body: corpo });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["emissor", "tomadores"] });
      toast.success(cliente ? "Cliente atualizado." : "Cliente cadastrado.");
      aoFechar();
    },
    onError: (e) => toast.error((e as Error).message),
  });
  return (
    <Dialog open={aberta} onOpenChange={(v) => !v && !salvar.isPending && aoFechar()}>
      <DialogContent largo titulo={cliente ? "Editar cliente" : "Novo cliente"} descricao="Para a NF-e, o endereço completo e a situação no ICMS são obrigatórios.">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
          <div className="grid grid-cols-6 gap-3">
            <Campo rotulo="CNPJ ou CPF" obrigatorio erro={erroDoc} className="col-span-6 sm:col-span-3">
              {(p) => (
                <div className="flex gap-2">
                  <Input {...p} inputMode="numeric" value={f.documento} className="font-num" disabled={!!cliente}
                    onChange={(e) => { const d = apenasDigitos(e.target.value).slice(0, 14); setF((x) => ({ ...x, documento: d, indicador_ie: d.length === 11 && x.indicador_ie === "2" ? "9" : x.indicador_ie })); }} />
                  {!cliente && doc.length === 14 && (
                    <Button type="button" disabled={consultar.isPending || !!erroDoc} onClick={() => consultar.mutate()} aria-label="Buscar os dados do CNPJ">
                      {consultar.isPending ? <Loader2 className="animate-spin" /> : <Search />} Buscar
                    </Button>
                  )}
                </div>
              )}
            </Campo>
            <Campo rotulo="Situação no ICMS" obrigatorio className="col-span-6 sm:col-span-3"
              ajuda={ehCpf ? "Pessoa física: não contribuinte, salvo produtor rural com inscrição estadual." : undefined}>
              {(p) => (
                <Select {...p} value={f.indicador_ie} onChange={(e) => set("indicador_ie", e.target.value)}>
                  {SITUACOES_ICMS.filter(([v]) => !(ehCpf && v === "2")).map(([v, r]) => (
                    <option key={v} value={v}>{ehCpf && v === "1" ? "Produtor rural com inscrição estadual" : r}</option>
                  ))}
                </Select>
              )}
            </Campo>
            {f.indicador_ie === "1" && (
              <Campo rotulo="Inscrição estadual" obrigatorio className="col-span-6 sm:col-span-3">
                {(p) => <Input {...p} value={f.inscricao_estadual} maxLength={20} onChange={(e) => set("inscricao_estadual", e.target.value)} />}
              </Campo>
            )}
            <Campo rotulo="Nome ou razão social" obrigatorio className="col-span-6">{(p) => <Input {...p} value={f.nome} maxLength={115} onChange={(e) => set("nome", e.target.value)} />}</Campo>
            <Campo rotulo="CEP" obrigatorio className="col-span-6 sm:col-span-2">
              {(p) => <Input {...p} inputMode="numeric" value={mascararCep(f.cep)} onChange={(e) => set("cep", apenasDigitos(e.target.value))} />}
            </Campo>
            <CamposMunicipio codigo={f.cod_municipio} uf={f.uf} nome={f.municipio} obrigatorio
              classeUf="col-span-2 sm:col-span-1" classeMunicipio="col-span-4 sm:col-span-3"
              aoMudar={(m) => setF((x) => ({ ...x, cod_municipio: m.codigo, municipio: m.nome, uf: m.uf }))} />
            <Campo rotulo="Logradouro" obrigatorio className="col-span-6 sm:col-span-4">{(p) => <Input {...p} value={f.logradouro} onChange={(e) => set("logradouro", e.target.value)} />}</Campo>
            <Campo rotulo="Número" obrigatorio className="col-span-2">{(p) => <Input {...p} value={f.numero} onChange={(e) => set("numero", e.target.value)} />}</Campo>
            <Campo rotulo="Bairro" obrigatorio className="col-span-4 sm:col-span-3">{(p) => <Input {...p} value={f.bairro} onChange={(e) => set("bairro", e.target.value)} />}</Campo>
            <Campo rotulo="Complemento" className="col-span-6 sm:col-span-3">{(p) => <Input {...p} value={f.complemento} onChange={(e) => set("complemento", e.target.value)} />}</Campo>
            <Campo rotulo="E-mail" className="col-span-6 sm:col-span-3" ajuda="Para mandar a nota ao cliente.">{(p) => <Input {...p} type="email" value={f.email} onChange={(e) => set("email", e.target.value)} />}</Campo>
            <Campo rotulo="Telefone" className="col-span-6 sm:col-span-3">{(p) => <Input {...p} inputMode="tel" value={f.telefone} onChange={(e) => set("telefone", e.target.value)} />}</Campo>
          </div>
          {f.indicador_ie === "1" && !f.inscricao_estadual && <Aviso tom="info">Contribuinte do ICMS precisa da inscrição estadual.</Aviso>}
          <div className="flex justify-end gap-2 pt-1">
            <Button type="button" onClick={aoFechar} disabled={salvar.isPending}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={salvar.isPending || !!erroDoc}>{salvar.isPending && <Loader2 className="animate-spin" />} Salvar cliente</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
