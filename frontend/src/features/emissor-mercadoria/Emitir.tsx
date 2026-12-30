import { useMutation } from "@tanstack/react-query";
import { Building2, Loader2, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api, ErroApi } from "@/lib/api";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import {
  nomeModelo, prefixoApi, rotaTela, useAtualizarMercadoria, useEmpresasMercadoria,
  type ItemMercadoria, type ModeloMercadoria, type NotaMercadoria,
} from "@/lib/emissorMercadoria";
import { moeda } from "@/lib/notas";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasMercadoria } from "./Abas";

const ITEM_VAZIO: ItemMercadoria = {
  codigo: "", descricao: "", ncm: "", cfop: "5102", unidade: "UN", quantidade: 1, valor_unitario: 0, csosn: "102", desconto: 0,
};

const PAGAMENTOS = [
  ["01", "Dinheiro"], ["03", "Cartão de crédito"], ["04", "Cartão de débito"], ["17", "PIX"], ["15", "Boleto"], ["99", "Outros"],
] as const;

export function EmitirMercadoria({ modelo }: { modelo: ModeloMercadoria }) {
  const nome = nomeModelo(modelo);
  const base = rotaTela(modelo);
  const { empresa: selecionada, carregando } = useEmpresaSelecionada();
  const empresas = useEmpresasMercadoria(modelo);
  const empresa = (empresas.data ?? []).find((e) => e.id === selecionada?.id) ?? null;
  const [semConsumidor, setSemConsumidor] = useState(modelo === 65);
  const [dest, setDest] = useState({ documento: "", nome: "", inscricao_estadual: "", cep: "", uf: "", municipio: "", codigo_municipio: "", logradouro: "", numero: "", bairro: "" });
  const [itens, setItens] = useState<ItemMercadoria[]>([{ ...ITEM_VAZIO }]);
  const [forma, setForma] = useState("01");
  const [informacoes, setInformacoes] = useState("");
  const [natureza, setNatureza] = useState("VENDA");
  const [revisando, setRevisando] = useState(false);
  const atualizar = useAtualizarMercadoria();

  const total = useMemo(() => itens.reduce((s, i) => s + (Number(i.quantidade) * Number(i.valor_unitario) - Number(i.desconto || 0)), 0), [itens]);

  const corpo = () => ({
    natureza,
    destinatario: modelo === 65 && semConsumidor ? null : {
      documento: dest.documento, nome: dest.nome, inscricao_estadual: dest.inscricao_estadual || null,
      endereco: {
        logradouro: dest.logradouro, numero: dest.numero, bairro: dest.bairro, cep: dest.cep,
        codigo_municipio: dest.codigo_municipio, municipio: dest.municipio, uf: dest.uf,
      },
    },
    itens: itens.map((i) => ({ ...i, quantidade: Number(i.quantidade), valor_unitario: Number(i.valor_unitario), desconto: Number(i.desconto || 0) })),
    pagamento: { forma, valor: total },
    informacoes: informacoes || null,
  });

  const validar = useMutation({
    mutationFn: () => api<{ ok: boolean; chave: string; valor: number }>(`${prefixoApi(modelo)}/empresas/${empresa!.id}/notas/validar`, {
      method: "POST", body: JSON.stringify(corpo()),
    }),
    onSuccess: (r) => toast.success(`Nota válida. Chave ${r.chave}. Nada foi enviado à SEFAZ.`),
    onError: (e) => toast.error((e as Error).message),
  });
  const emitir = useMutation({
    mutationFn: () => api<NotaMercadoria>(`${prefixoApi(modelo)}/empresas/${empresa!.id}/notas`, {
      method: "POST", body: JSON.stringify(corpo()),
    }),
    onSuccess: (n) => {
      atualizar();
      setRevisando(false);
      toast.success(`${nome} nº ${n.numero} ${n.situacao}.`);
    },
    onError: (e) => toast.error(e instanceof ErroApi ? e.message : (e as Error).message),
  });

  const mudarItem = (i: number, campo: keyof ItemMercadoria, valor: string) => {
    setItens((atual) => atual.map((item, idx) => idx === i ? { ...item, [campo]: campo === "quantidade" || campo === "valor_unitario" || campo === "desconto" ? Number(valor) : valor } : item));
  };

  return (
    <>
      <Cabecalho titulo={`Emissor de ${nome}`} descricao={modelo === 65 ? "Emita a venda ao consumidor pela SEFAZ, modelo 65." : "Emita a nota de mercadoria pela SEFAZ, modelo 55."} />
      <AbasMercadoria modelo={modelo} />
      {(carregando || empresas.isLoading) && <Esqueleto className="h-64 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {!carregando && !selecionada && <EstadoSemEmpresa icone={Building2} />}
      {empresa && !empresa.pronta && (
        <EstadoVazio icone={Building2} titulo={`${nomeExibicao(empresa)} ainda não pode emitir ${nome}`}
          acao={<Button variante="primario" asChild><Link to={`${base}/empresas/${empresa.id}?empresa=${empresa.id}`}>Completar cadastro</Link></Button>}>
          {empresa.emite ? empresa.pendencias.join(" ") : `Ligue a emissão de ${nome} desta empresa.`}
        </EstadoVazio>
      )}
      {empresa?.pronta && (
        <div className="grid items-start gap-4 lg:grid-cols-[1fr_280px]">
          <div className="space-y-4">
            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <div className="text-xs text-texto-2">Emitente</div>
              <div className="font-medium">{empresa.razao_social}</div>
              <div className="text-sm text-texto-2">{empresa.cnpj} · IE {empresa.inscricao_estadual} · {empresa.crt === "4" ? "MEI" : "Simples Nacional"}</div>
              <p className="mt-2 text-sm text-texto-2">Certificado próprio da empresa. A SEFAZ não aceita procuração na NF-e e na NFC-e.</p>
            </section>
            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">1 · {modelo === 65 ? "Consumidor" : "Destinatário"}</h2>
              {modelo === 65 && (
                <label className="mb-3 flex items-center gap-2 text-sm font-medium">
                  <input type="checkbox" className="size-4 accent-destaque" checked={semConsumidor} onChange={(e) => setSemConsumidor(e.target.checked)} />
                  Consumidor não identificado
                </label>
              )}
              {(modelo === 55 || !semConsumidor) && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <Campo rotulo="CNPJ ou CPF" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.documento} onChange={(e) => setDest({ ...dest, documento: e.target.value })} />}</Campo>
                  <Campo rotulo="Inscrição estadual">{(p) => <Input {...p} value={dest.inscricao_estadual} onChange={(e) => setDest({ ...dest, inscricao_estadual: e.target.value })} />}</Campo>
                  <Campo rotulo="Nome ou razão social" obrigatorio={modelo === 55} className="sm:col-span-2">{(p) => <Input {...p} value={dest.nome} onChange={(e) => setDest({ ...dest, nome: e.target.value })} />}</Campo>
                  <Campo rotulo="CEP" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.cep} onChange={(e) => setDest({ ...dest, cep: e.target.value })} />}</Campo>
                  <Campo rotulo="UF" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.uf} maxLength={2} onChange={(e) => setDest({ ...dest, uf: e.target.value.toUpperCase() })} />}</Campo>
                  <Campo rotulo="Município" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.municipio} onChange={(e) => setDest({ ...dest, municipio: e.target.value })} />}</Campo>
                  <Campo rotulo="Código IBGE" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.codigo_municipio} onChange={(e) => setDest({ ...dest, codigo_municipio: e.target.value })} />}</Campo>
                  <Campo rotulo="Logradouro" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.logradouro} onChange={(e) => setDest({ ...dest, logradouro: e.target.value })} />}</Campo>
                  <Campo rotulo="Número" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.numero} onChange={(e) => setDest({ ...dest, numero: e.target.value })} />}</Campo>
                  <Campo rotulo="Bairro" obrigatorio={modelo === 55}>{(p) => <Input {...p} value={dest.bairro} onChange={(e) => setDest({ ...dest, bairro: e.target.value })} />}</Campo>
                </div>
              )}
            </section>
            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">2 · Itens</h2>
              <Campo rotulo="Natureza da operação">{(p) => <Input {...p} value={natureza} onChange={(e) => setNatureza(e.target.value)} />}</Campo>
              {itens.map((item, i) => (
                <div key={i} className="mt-3 rounded-xl border border-borda p-3">
                  <div className="grid gap-3 sm:grid-cols-4">
                    <Campo rotulo="Código" obrigatorio>{(p) => <Input {...p} value={item.codigo} onChange={(e) => mudarItem(i, "codigo", e.target.value)} />}</Campo>
                    <Campo rotulo="NCM" obrigatorio>{(p) => <Input {...p} value={item.ncm} onChange={(e) => mudarItem(i, "ncm", e.target.value)} />}</Campo>
                    <Campo rotulo="CFOP" obrigatorio>{(p) => <Input {...p} value={item.cfop} onChange={(e) => mudarItem(i, "cfop", e.target.value)} />}</Campo>
                    <Campo rotulo="CSOSN" obrigatorio>
                      {(p) => (
                        <Select {...p} value={item.csosn} onChange={(e) => mudarItem(i, "csosn", e.target.value)}>
                          <option value="101">101</option><option value="102">102</option><option value="400">400</option><option value="500">500</option>
                        </Select>
                      )}
                    </Campo>
                  </div>
                  <Campo rotulo="Descrição" obrigatorio className="mt-3">{(p) => <Input {...p} value={item.descricao} onChange={(e) => mudarItem(i, "descricao", e.target.value)} />}</Campo>
                  <div className="mt-3 grid gap-3 sm:grid-cols-4">
                    <Campo rotulo="Unidade">{(p) => <Input {...p} value={item.unidade} onChange={(e) => mudarItem(i, "unidade", e.target.value)} />}</Campo>
                    <Campo rotulo="Quantidade" obrigatorio>{(p) => <Input {...p} type="number" min="0" step="0.0001" value={item.quantidade} onChange={(e) => mudarItem(i, "quantidade", e.target.value)} />}</Campo>
                    <Campo rotulo="Valor unitário" obrigatorio>{(p) => <Input {...p} type="number" min="0" step="0.01" value={item.valor_unitario} onChange={(e) => mudarItem(i, "valor_unitario", e.target.value)} />}</Campo>
                    <Campo rotulo="Desconto">{(p) => <Input {...p} type="number" min="0" step="0.01" value={item.desconto} onChange={(e) => mudarItem(i, "desconto", e.target.value)} />}</Campo>
                  </div>
                  {itens.length > 1 && <Button type="button" variante="fantasma" className="mt-2" onClick={() => setItens(itens.filter((_, idx) => idx !== i))}><Trash2 /> Remover item</Button>}
                </div>
              ))}
              <Button type="button" className="mt-3" onClick={() => setItens([...itens, { ...ITEM_VAZIO }])}><Plus /> Adicionar item</Button>
              <p className="mt-2 text-xs text-texto-2">CFOP, NCM e CSOSN vêm da orientação do contador. MEI usa CSOSN 102{modelo === 55 ? " ou 400" : ""}.</p>
            </section>
            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">3 · Pagamento</h2>
              <Campo rotulo="Forma" obrigatorio>
                {(p) => (
                  <Select {...p} value={forma} onChange={(e) => setForma(e.target.value)}>
                    {PAGAMENTOS.map(([id, rotulo]) => <option key={id} value={id}>{id} · {rotulo}</option>)}
                  </Select>
                )}
              </Campo>
            </section>
            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">4 · Informações complementares</h2>
              <Campo rotulo="Texto que vai na nota">{(p) => <textarea {...p} rows={3} value={informacoes} onChange={(e) => setInformacoes(e.target.value)} className="campo min-h-[4.5rem] w-full rounded-xl border border-borda-forte bg-superficie px-3.5 py-2 text-sm" />}</Campo>
            </section>
          </div>
          <aside className="rounded-2xl border border-borda bg-superficie p-4 shadow-1 lg:sticky lg:top-4">
            <h2 className="mb-3 text-base font-bold">Resumo</h2>
            <div className="flex justify-between text-sm"><span>Total da nota</span><strong className="font-num">{moeda(total)}</strong></div>
            <div className="mt-4 flex flex-col gap-2">
              <Button variante="primario" onClick={() => setRevisando(true)}>Revisar e emitir</Button>
              <Button disabled={validar.isPending} onClick={() => validar.mutate()}>{validar.isPending && <Loader2 className="animate-spin" />} Validar sem enviar</Button>
            </div>
            <p className="mt-3 text-xs text-rejeitada">Homologação: a nota não terá valor fiscal.</p>
          </aside>
        </div>
      )}
      <Dialog open={revisando} onOpenChange={(v) => !emitir.isPending && setRevisando(v)}>
        <DialogContent titulo={`Emitir ${nome}`} descricao="Confira o total antes de enviar à SEFAZ de homologação.">
          <p className="text-sm">Total: <strong className="font-num">{moeda(total)}</strong> · {itens.length} item{itens.length === 1 ? "" : "s"}.</p>
          {emitir.isError && <Aviso tom="erro">{(emitir.error as Error).message}</Aviso>}
          <div className="mt-4 flex justify-end gap-2">
            <Button onClick={() => setRevisando(false)}>Voltar</Button>
            <Button variante="primario" disabled={emitir.isPending} onClick={() => emitir.mutate()}>{emitir.isPending && <Loader2 className="animate-spin" />} Emitir nota</Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
