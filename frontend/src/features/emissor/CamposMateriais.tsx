import { FileSearch, Loader2, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { apenasDigitos, escreverValor, lerValor, type DocumentoMaterial, type MateriaisNota } from "@/lib/emissor";
import { useEntradas } from "@/lib/entradas";
import { formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";

/**
 * Materiais da obra fora da base do ISS (LC 116, art. 7º, § 2º, I): só nos itens 7.02 e 7.05.
 * A pessoa informa o valor total ou as notas dos materiais (NF-e, NFS-e ou outro documento). O valor da nota e
 * o líquido não mudam: sai só da base do ISS. Cada município decide se aceita e se exige as notas.
 */
const CODIGOS_MATERIAIS = new Set(["070201", "070202", "070501", "070502"]);
export const aceitaMateriais = (ctribnac: string | null | undefined) => CODIGOS_MATERIAIS.has(ctribnac ?? "");

const TIPOS_DOC: Record<DocumentoMaterial["tipo"], string> = {
  nfe: "NF-e", nfse: "NFS-e", outro: "Outro documento",
};

export interface DocMaterialForm {
  tipo: DocumentoMaterial["tipo"]; chave: string; numero: string; descricao: string; data: string;
  total: string; usado: string; fornecedorDoc: string; fornecedorNome: string;
}
export interface MateriaisForm { modo: "valor" | "documentos"; valor: string; docs: DocMaterialForm[] }

const DOC_VAZIO: DocMaterialForm = { tipo: "nfe", chave: "", numero: "", descricao: "", data: "", total: "", usado: "",
  fornecedorDoc: "", fornecedorNome: "" };

export const materiaisVazio = (): MateriaisForm => ({ modo: "valor", valor: "", docs: [] });

const txt = (v: string | number | null | undefined) => {
  if (v === null || v === undefined || v === "") return "";
  const n = typeof v === "number" ? v : Number(String(v).replace(",", "."));
  return isNaN(n) || n === 0 ? "" : escreverValor(n);
};
const num = (s: string) => { const n = lerValor(s); return isNaN(n) ? 0 : n; };

export function materiaisDe(m: MateriaisNota | null | undefined): MateriaisForm {
  if (!m) return materiaisVazio();
  const docs = (m.documentos ?? []).map((d): DocMaterialForm => ({
    tipo: d.tipo, chave: d.chave ?? "", numero: d.numero ?? "", descricao: d.descricao ?? "", data: (d.data ?? "").slice(0, 10),
    total: txt(d.valor_total), usado: txt(d.valor_usado), fornecedorDoc: d.fornecedor_documento ?? "",
    fornecedorNome: d.fornecedor_nome ?? "",
  }));
  return docs.length ? { modo: "documentos", valor: "", docs } : { modo: "valor", valor: txt(m.valor), docs: [] };
}

/** Valor que sai da base do ISS: o total digitado ou a soma do usado em cada documento. */
export function valorMateriais(f: MateriaisForm): number {
  return f.modo === "documentos" ? Math.round(f.docs.reduce((s, d) => s + num(d.usado), 0) * 100) / 100 : num(f.valor);
}

export function materiaisCorpo(f: MateriaisForm, ctribnac: string): MateriaisNota | null {
  if (!aceitaMateriais(ctribnac)) return null;
  if (f.modo === "valor") return num(f.valor) > 0 ? { valor: num(f.valor).toFixed(2), documentos: [] } : null;
  const docs = f.docs.filter((d) => d.chave || d.numero || d.usado).map((d): DocumentoMaterial => ({
    tipo: d.tipo, chave: d.tipo === "outro" ? null : apenasDigitos(d.chave),
    numero: d.tipo === "outro" ? d.numero.trim() : null, descricao: d.tipo === "outro" ? d.descricao.trim() : null,
    data: d.data, valor_total: num(d.total) ? num(d.total).toFixed(2) : null, valor_usado: num(d.usado).toFixed(2),
    fornecedor_documento: apenasDigitos(d.fornecedorDoc) || null, fornecedor_nome: d.fornecedorNome.trim() || null,
  }));
  return docs.length ? { valor: null, documentos: docs } : null;
}

export function problemasMateriais(f: MateriaisForm, ctribnac: string, baseSemMateriais: number, mei: boolean): string[] {
  if (!aceitaMateriais(ctribnac)) return [];
  const total = valorMateriais(f);
  const p: string[] = [];
  if (total > 0 && mei) p.push("O MEI não informa dedução de materiais na NFS-e.");
  if (total > 0 && baseSemMateriais > 0 && total >= baseSemMateriais) p.push("O valor dos materiais deve ser menor que o valor do serviço menos o desconto.");
  if (f.modo === "valor" && f.valor.trim() && isNaN(lerValor(f.valor))) p.push("Valor dos materiais inválido. Use o formato 1.234,56.");
  if (f.modo === "documentos") f.docs.forEach((d, i) => {
    if (!(d.chave || d.numero || d.usado)) return;
    const n = `Material ${i + 1}`;
    const chave = apenasDigitos(d.chave);
    if (d.tipo === "nfe" && chave.length !== 44) p.push(`${n}: a chave da NF-e tem 44 dígitos.`);
    if (d.tipo === "nfse" && chave.length !== 50) p.push(`${n}: a chave da NFS-e tem 50 dígitos.`);
    if (d.tipo === "outro" && (!d.numero.trim() || !d.descricao.trim())) p.push(`${n}: informe o número e a descrição do documento.`);
    if (!d.data) p.push(`${n}: informe a data de emissão.`);
    if (!(num(d.usado) > 0)) p.push(`${n}: informe o valor usado nesta nota.`);
    if (num(d.total) && num(d.usado) > num(d.total)) p.push(`${n}: o valor usado não pode passar do valor do documento.`);
    const forn = apenasDigitos(d.fornecedorDoc);
    if (forn && ![11, 14].includes(forn.length)) p.push(`${n}: o CNPJ ou CPF do fornecedor está incompleto.`);
    if (forn && !d.fornecedorNome.trim()) p.push(`${n}: informe o nome do fornecedor.`);
  });
  return p;
}

export function resumoMateriais(f: MateriaisForm): string {
  const v = valorMateriais(f);
  if (!(v > 0)) return "Itens 7.02 e 7.05: o valor dos materiais que você forneceu pode sair da base do ISS.";
  const docs = f.modo === "documentos" ? f.docs.length : 0;
  return `${moeda(v)} fora da base do ISS${docs ? `, ${docs} documento${docs > 1 ? "s" : ""}` : ""}.`;
}

function Valor({ rotulo, valor, mudar, ajuda, obrigatorio }: {
  rotulo: string; valor: string; mudar: (v: string) => void; ajuda?: string; obrigatorio?: boolean;
}) {
  return (
    <Campo rotulo={rotulo} ajuda={ajuda} obrigatorio={obrigatorio}>
      {(p) => <Input {...p} value={valor} inputMode="decimal" placeholder="0,00" className="text-right font-num"
        onChange={(ev) => mudar(ev.target.value)} onBlur={() => !isNaN(lerValor(valor)) && mudar(escreverValor(lerValor(valor)))} />}
    </Campo>
  );
}

export function CamposMateriais({ f, mudar, empresaId, base, simples }: {
  f: MateriaisForm; mudar: (f: MateriaisForm) => void; empresaId: number;
  /** ME ou EPP do Simples Nacional: muitos municípios recusam a dedução (E0441) */
  simples?: boolean;
  /** valor do serviço menos o desconto: a base do ISS antes dos materiais */
  base: number;
}) {
  const [buscar, setBuscar] = useState(false);
  const total = valorMateriais(f);
  const mudarDoc = (i: number, d: Partial<DocMaterialForm>) => mudar({ ...f, docs: f.docs.map((x, j) => (j === i ? { ...x, ...d } : x)) });
  return (
    <div className="space-y-4">
      <p className="text-sm text-texto-2">
        Na construção civil (itens 7.02 e 7.05), o valor dos materiais que a empresa forneceu sai da base do ISS. O valor
        da nota e o que o tomador paga não mudam. Cada município decide se aceita e se exige as notas dos materiais.
      </p>
      {simples && (
        <Aviso tom="alerta">
          Empresa do Simples Nacional: muitos municípios não aceitam essa dedução para ME e EPP, e a Sefin recusa a nota
          (erro E0441). Confirme com o contador antes de emitir.
        </Aviso>
      )}
      <div role="radiogroup" aria-label="Como informar os materiais" className="flex flex-wrap gap-2">
        {([["valor", "Valor total"], ["documentos", "Notas dos materiais"]] as const).map(([modo, rotulo]) => (
          <button key={modo} type="button" role="radio" aria-checked={f.modo === modo}
            onClick={() => mudar({ ...f, modo, docs: modo === "documentos" && !f.docs.length ? [{ ...DOC_VAZIO }] : f.docs })}
            className={`min-h-11 rounded-xl border-[1.5px] px-4 text-sm font-medium transition-colors duration-150 ${
              f.modo === modo ? "border-destaque bg-destaque-suave text-texto" : "border-borda text-texto-2 hover:border-borda-forte hover:text-texto"}`}>
            {rotulo}
          </button>
        ))}
      </div>

      {f.modo === "valor" ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <Valor rotulo="Valor dos materiais (R$)" valor={f.valor} mudar={(valor) => mudar({ ...f, valor })}
            ajuda="Guarde as notas de compra: a prefeitura pode pedir." />
        </div>
      ) : (
        <div className="space-y-3">
          {f.docs.map((d, i) => (
            <fieldset key={i} className="rounded-xl border border-borda p-4">
              <legend className="px-1 text-[13px] font-medium text-texto-2">Material {i + 1}</legend>
              <div className="grid gap-3 sm:grid-cols-2">
                <Campo rotulo="Documento">
                  {(p) => (
                    <Select {...p} value={d.tipo} onChange={(ev) => mudarDoc(i, { tipo: ev.target.value as DocMaterialForm["tipo"] })}>
                      {Object.entries(TIPOS_DOC).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </Select>
                  )}
                </Campo>
                <Campo rotulo="Data de emissão" obrigatorio>
                  {(p) => <Input {...p} type="date" value={d.data} onChange={(ev) => mudarDoc(i, { data: ev.target.value })} />}
                </Campo>
                {d.tipo === "outro" ? (
                  <>
                    <Campo rotulo="Número" obrigatorio>
                      {(p) => <Input {...p} value={d.numero} maxLength={255} onChange={(ev) => mudarDoc(i, { numero: ev.target.value })} />}
                    </Campo>
                    <Campo rotulo="Que documento é" obrigatorio>
                      {(p) => <Input {...p} value={d.descricao} maxLength={255} placeholder="Ex.: recibo de compra"
                        onChange={(ev) => mudarDoc(i, { descricao: ev.target.value })} />}
                    </Campo>
                  </>
                ) : (
                  <Campo rotulo={`Chave da ${d.tipo === "nfe" ? "NF-e" : "NFS-e"}`} obrigatorio className="sm:col-span-2"
                    ajuda={`${apenasDigitos(d.chave).length} de ${d.tipo === "nfe" ? 44 : 50} dígitos`}>
                    {(p) => <Input {...p} value={d.chave} inputMode="numeric" className="font-num"
                      onChange={(ev) => mudarDoc(i, { chave: ev.target.value })} />}
                  </Campo>
                )}
                <Valor rotulo="Valor do documento (R$)" valor={d.total} mudar={(total) => mudarDoc(i, { total })} />
                <Valor rotulo="Usado nesta nota (R$)" obrigatorio valor={d.usado} mudar={(usado) => mudarDoc(i, { usado })} />
                <Campo rotulo="Fornecedor: CNPJ ou CPF">
                  {(p) => <Input {...p} value={d.fornecedorDoc} inputMode="numeric" className="font-num"
                    onChange={(ev) => mudarDoc(i, { fornecedorDoc: ev.target.value })} />}
                </Campo>
                <Campo rotulo="Fornecedor: nome">
                  {(p) => <Input {...p} value={d.fornecedorNome} maxLength={300} onChange={(ev) => mudarDoc(i, { fornecedorNome: ev.target.value })} />}
                </Campo>
                <div className="flex justify-end sm:col-span-2">
                  <Button variante="fantasma" tamanho="pequeno" aria-label={`Tirar o material ${i + 1}`}
                    onClick={() => mudar({ ...f, docs: f.docs.filter((_, j) => j !== i) })}>
                    <Trash2 /> Tirar
                  </Button>
                </div>
              </div>
            </fieldset>
          ))}
          <div className="flex flex-wrap gap-2">
            <Button tamanho="pequeno" onClick={() => mudar({ ...f, docs: [...f.docs, { ...DOC_VAZIO }] })}><Plus /> Outro documento</Button>
            <Button tamanho="pequeno" onClick={() => setBuscar(true)}><FileSearch /> Buscar nas NF-e de entrada</Button>
          </div>
        </div>
      )}

      {total > 0 && (
        <p className="text-sm">
          Base do ISS: <span className="font-num font-medium">{moeda(Math.max(base - total, 0))}</span>
          <span className="text-texto-2"> ({moeda(base)} − {moeda(total)} de materiais)</span>
        </p>
      )}

      <Dialog open={buscar} onOpenChange={setBuscar}>
        {buscar && (
          <BuscarEntradas empresaId={empresaId} jaUsadas={f.docs.map((d) => apenasDigitos(d.chave))}
            escolher={(docs) => {
              const atuais = f.docs.filter((d) => d.chave || d.numero || d.usado);
              mudar({ ...f, modo: "documentos", docs: [...atuais, ...docs] });
              setBuscar(false);
            }} />
        )}
      </Dialog>
    </div>
  );
}

/** NF-e de entrada da empresa (capturadas ou importadas): cada uma vira um documento, com o valor total como usado. */
function BuscarEntradas({ empresaId, jaUsadas, escolher }: {
  empresaId: number; jaUsadas: string[]; escolher: (docs: DocMaterialForm[]) => void;
}) {
  const [q, setQ] = useState("");
  const [marcadas, setMarcadas] = useState<Record<string, DocMaterialForm>>({});
  const r = useEntradas(empresaId, { q: q.trim() || undefined, situacao: "autorizada" });
  const itens = r.data?.itens ?? [];
  const n = Object.keys(marcadas).length;
  return (
    <DialogContent largo titulo="Notas de compra dos materiais"
      descricao="NF-e de entrada desta empresa. Depois de escolher, ajuste o valor usado em cada uma se só parte foi para esta obra.">
      <Input value={q} onChange={(ev) => setQ(ev.target.value)} placeholder="Fornecedor, número ou chave" aria-label="Buscar NF-e de entrada" />
      <div className="mt-3 min-h-40">
        {r.isLoading ? (
          <p className="flex items-center gap-2 py-6 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" /> Carregando as NF-e…</p>
        ) : r.isError ? (
          <Aviso tom="erro">Não foi possível carregar as NF-e de entrada. Tente de novo ou digite a chave.</Aviso>
        ) : !itens.length ? (
          <p className="py-6 text-sm text-texto-2">
            {q.trim() ? "Nenhuma NF-e encontrada com essa busca." : "Esta empresa ainda não tem NF-e de entrada. Digite a chave da nota no documento."}
          </p>
        ) : (
          <ul className="divide-y divide-borda rounded-xl border border-borda">
            {itens.map((x) => {
              const usada = jaUsadas.includes(x.chave);
              const marcada = !!marcadas[x.chave];
              return (
                <li key={x.id}>
                  <label className={`flex min-h-11 cursor-pointer items-center gap-3 px-3 py-2.5 text-sm ${usada ? "opacity-60" : "hover:bg-superficie-2/60"}`}>
                    <input type="checkbox" className="size-4 shrink-0 accent-[var(--destaque)]" disabled={usada} checked={marcada || usada}
                      onChange={() => setMarcadas((m) => {
                        const novo = { ...m };
                        if (novo[x.chave]) delete novo[x.chave];
                        else novo[x.chave] = { ...DOC_VAZIO, tipo: "nfe", chave: x.chave, data: (x.data_emissao ?? "").slice(0, 10),
                          total: txt(x.valor_total), usado: txt(x.valor_total), fornecedorDoc: x.emitente_doc ?? "",
                          fornecedorNome: x.emitente_nome ?? "" };
                        return novo;
                      })} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{x.emitente_nome ?? "Fornecedor sem nome"}</span>
                      <span className="block text-[13px] text-texto-2">
                        NF-e {x.numero ?? "—"} · {x.data_emissao ? new Date(x.data_emissao).toLocaleDateString("pt-BR") : "sem data"}
                        {x.emitente_doc ? ` · ${formatarDoc(x.emitente_doc)}` : ""}{usada ? " · já está na nota" : ""}
                      </span>
                    </span>
                    <span className="shrink-0 font-num">{moeda(x.valor_total)}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      <div className="mt-4 flex justify-end">
        <Button variante="primario" disabled={!n} onClick={() => escolher(Object.values(marcadas))}>
          {n ? `Usar ${n} nota${n > 1 ? "s" : ""}` : "Escolha as notas"}
        </Button>
      </div>
    </DialogContent>
  );
}
