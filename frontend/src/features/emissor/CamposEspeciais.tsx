import { ArrowLeftRight, Building, CalendarDays, Home } from "lucide-react";
import { Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { apenasDigitos, mascararCep, type EnderecoLocal, type GruposEspeciais, type OperacaoNota } from "@/lib/emissor";

import { CamposMunicipio } from "./CamposMunicipio";

/**
 * Grupos que o código do serviço exige na nota (Anexo I da NFS-e v1.02):
 * - obra: subitens de construção civil (E0370);
 * - evento: item 12 e subitem 17.10 (E0390);
 * - imóvel: cIndOp de operação com bem imóvel (02xxxx), fora dos códigos de obra (E0932). Só quando a nota leva
 *   o grupo IBS/CBS (empresa fora do Simples, ou ISSNet do DF).
 */
const CODIGOS_OBRA = new Set(["070201", "070202", "070401", "070501", "070502", "070601", "070602", "070701", "070801",
  "071701", "071901", "141403", "141404"]);
/** Serviços que exigem o tipo da operação mesmo sem compra de governo (E0903; LC 214/2025, art. 254). */
const SUBITENS_OPERACAO = ["1005", "1509", "1712", "2505"];
export const TIPOS_OPERACAO: Record<string, string> = {
  "5": "Serviço e pagamento no mesmo momento",
  "1": "Serviço prestado agora, pagamento depois",
  "4": "Pagamento recebido agora, serviço será prestado depois",
  "2": "Pagamento recebido agora, serviço já prestado antes",
  "3": "Serviço prestado agora, pagamento já recebido antes",
};
/** O select corta o texto no celular: a escolha aparece explicada logo abaixo. */
const AJUDA_OPERACAO: Record<string, string> = {
  "1": "Esta nota é do serviço; o pagamento vem depois.",
  "2": "Esta nota é do pagamento; o serviço já foi prestado e tem nota própria.",
  "3": "Esta nota é do serviço; o pagamento já foi recebido e tem nota própria.",
  "4": "Esta nota é do pagamento; o serviço será prestado depois.",
  "5": "Uma nota só, para o serviço e o pagamento.",
};
export const ENTES: Record<string, string> = { "1": "União", "2": "Estado", "3": "Distrito Federal", "4": "Município" };
const CINDOP_IMOVEL = new Set(["020101", "020201", "020202", "020301", "020401"]);

export type Grupo = "obra" | "evento" | "imovel";

export function gruposPedidos(ctribnac: string | null | undefined, cindop: string | null | undefined, levaIbs: boolean): Grupo[] {
  const c = ctribnac ?? "";
  const g: Grupo[] = [];
  if (CODIGOS_OBRA.has(c)) g.push("obra");
  if (c.startsWith("12") || c.startsWith("1710")) g.push("evento");
  if (levaIbs && CINDOP_IMOVEL.has(cindop ?? "") && !CODIGOS_OBRA.has(c)) g.push("imovel");
  return g;
}

interface EnderecoForm { cep: string; cod_municipio: string; logradouro: string; numero: string; complemento: string; bairro: string }
type Ident = "cno" | "cib" | "endereco" | "identificacao";
export interface EspeciaisForm {
  obra: { ident: Ident; cno: string; cib: string; inscricao: string; end: EnderecoForm };
  evento: { ident: Ident; nome: string; inicio: string; fim: string; identificacao: string; end: EnderecoForm };
  imovel: { ident: Ident; cib: string; inscricao: string; cod_municipio: string; end: EnderecoForm };
  operacao: OperacaoForm;
}
/** notas: chaves como a pessoa digitou, uma por linha */
interface OperacaoForm { governo: boolean; tipo: string; ente: string; notas: string }

const END_VAZIO: EnderecoForm = { cep: "", cod_municipio: "", logradouro: "", numero: "", complemento: "", bairro: "" };
const endDe = (e: EnderecoLocal | null | undefined): EnderecoForm =>
  e ? { cep: e.cep ?? "", cod_municipio: e.cod_municipio ?? "", logradouro: e.logradouro ?? "", numero: e.numero ?? "",
    complemento: e.complemento ?? "", bairro: e.bairro ?? "" } : END_VAZIO;

export function especiaisVazio(): EspeciaisForm {
  return {
    obra: { ident: "endereco", cno: "", cib: "", inscricao: "", end: END_VAZIO },
    evento: { ident: "endereco", nome: "", inicio: "", fim: "", identificacao: "", end: END_VAZIO },
    imovel: { ident: "endereco", cib: "", inscricao: "", cod_municipio: "", end: END_VAZIO },
    operacao: { governo: false, tipo: "", ente: "", notas: "" },
  };
}

const operacaoPedida = (op: OperacaoForm, ctribnac: string) => op.governo || SUBITENS_OPERACAO.includes(ctribnac.slice(0, 4));
const pedeReferencia = (tipo: string) => tipo === "2" || tipo === "3";
const chavesDe = (v: string) => [...new Set(v.split(/[\n;,]+/).map(apenasDigitos).filter(Boolean))];

/** Mesma conta do backend: módulo 11, pesos 2 a 9 a partir da direita. */
function chaveValida(c: string): boolean {
  if (!/^\d{50}$/.test(c)) return false;
  const soma = [...c.slice(0, 49)].reverse().reduce((s, d, i) => s + Number(d) * (2 + (i % 8)), 0);
  const resto = soma % 11;
  return Number(c[49]) === (resto < 2 ? 0 : 11 - resto);
}

export function operacaoCorpo(op: OperacaoForm, ctribnac: string, levaIbs: boolean): OperacaoNota | null {
  if (!levaIbs || !operacaoPedida(op, ctribnac)) return null;
  return { tipo: op.tipo || null, ente_governamental: op.governo ? op.ente || null : null,
    notas_referenciadas: pedeReferencia(op.tipo) ? chavesDe(op.notas) : [] };
}

export function problemasOperacao(op: OperacaoForm, ctribnac: string, levaIbs: boolean, recorrente: boolean, tomadorCnpj: boolean): string[] {
  if (!levaIbs || !operacaoPedida(op, ctribnac)) return [];
  const p: string[] = [];
  if (op.governo && !op.ente) p.push("Compra de governo: escolha o ente (União, Estado, Distrito Federal ou Município).");
  if (op.governo && !tomadorCnpj) p.push("Compra de governo: o tomador é o órgão público, com CNPJ.");
  if (!op.tipo) p.push("Escolha o tipo da operação: se o serviço e o pagamento acontecem juntos ou não.");
  if (pedeReferencia(op.tipo)) {
    const chaves = chavesDe(op.notas);
    if (recorrente) p.push("Este tipo de operação cita uma nota anterior, que muda a cada mês: emita uma a uma ou escolha outro tipo.");
    else if (!chaves.length) p.push(`Informe a chave da NFS-e ${op.tipo === "2" ? "do serviço já prestado" : "do pagamento já recebido"}.`);
    else if (chaves.some((c) => !chaveValida(c))) p.push("Confira a chave da nota de referência: são 50 dígitos.");
  }
  return p;
}

/** Nota, rascunho ou recorrência -> formulário. Ao duplicar, a nota de referência fica de fora: cada nota cita a sua. */
export function especiaisDe(g: GruposEspeciais | null | undefined, duplicar = false): EspeciaisForm {
  const v = especiaisVazio();
  const o = g?.obra, e = g?.evento, i = g?.imovel, op = g?.operacao;
  return {
    obra: o ? { ident: o.cno ? "cno" : o.cib ? "cib" : "endereco", cno: o.cno ?? "", cib: o.cib ?? "",
      inscricao: o.inscricao_imobiliaria ?? "", end: endDe(o.endereco) } : v.obra,
    evento: e ? { ident: e.endereco || !e.identificacao ? "endereco" : "identificacao", nome: e.nome ?? "", inicio: e.inicio ?? "",
      fim: e.fim ?? "", identificacao: e.identificacao ?? "", end: endDe(e.endereco) } : v.evento,
    imovel: i ? { ident: i.cib && !i.endereco ? "cib" : "endereco", cib: i.cib ?? "", inscricao: i.inscricao_imobiliaria ?? "",
      cod_municipio: i.cod_municipio ?? "", end: endDe(i.endereco) } : v.imovel,
    operacao: op ? { governo: !!op.ente_governamental, tipo: op.tipo ?? "", ente: op.ente_governamental ?? "",
      notas: duplicar ? "" : (op.notas_referenciadas ?? []).join("\n") } : v.operacao,
  };
}

const endCorpo = (e: EnderecoForm): EnderecoLocal => ({
  cep: apenasDigitos(e.cep), cod_municipio: apenasDigitos(e.cod_municipio) || null, logradouro: e.logradouro.trim(),
  numero: e.numero.trim(), complemento: e.complemento.trim() || null, bairro: e.bairro.trim(),
});

/** Formulário -> corpo da emissão (só os grupos que o código pede; no ISSNet, sempre o endereço). */
export function especiaisCorpo(f: EspeciaisForm, grupos: Grupo[], issnet: boolean): GruposEspeciais {
  const usa = (ident: Ident, alvo: Ident) => (issnet ? alvo === "endereco" : ident === alvo);
  const { obra: o, evento: e, imovel: i } = f;
  return {
    obra: grupos.includes("obra") ? {
      cno: usa(o.ident, "cno") ? o.cno.trim() || null : null, cib: usa(o.ident, "cib") ? o.cib.trim() || null : null,
      inscricao_imobiliaria: o.inscricao.trim() || null, endereco: usa(o.ident, "endereco") ? endCorpo(o.end) : null,
    } : null,
    evento: grupos.includes("evento") ? {
      nome: e.nome.trim(), inicio: e.inicio, fim: e.fim,
      identificacao: usa(e.ident, "identificacao") ? e.identificacao.trim() || null : null,
      endereco: usa(e.ident, "endereco") ? endCorpo(e.end) : null,
    } : null,
    imovel: grupos.includes("imovel") ? {
      cib: usa(i.ident, "cib") ? i.cib.trim() || null : null, inscricao_imobiliaria: i.inscricao.trim() || null,
      cod_municipio: apenasDigitos(i.cod_municipio) || null, endereco: usa(i.ident, "endereco") ? endCorpo(i.end) : null,
    } : null,
  };
}

function problemasEndereco(e: EnderecoForm, onde: string): string[] {
  const p: string[] = [];
  if (apenasDigitos(e.cep).length !== 8) p.push(`Informe o CEP ${onde}.`);
  if (e.cod_municipio && apenasDigitos(e.cod_municipio).length !== 7) p.push(`O código IBGE ${onde} deve ter 7 dígitos.`);
  if (!e.logradouro.trim() || !e.numero.trim() || !e.bairro.trim()) p.push(`Complete o endereço ${onde}: logradouro, número e bairro.`);
  return p;
}

const cibOk = (v: string) => v.replace(/[^0-9A-Za-z]/g, "").length === 8;

export function problemasEspeciais(f: EspeciaisForm, grupos: Grupo[], issnet: boolean, localPrestacao: string): string[] {
  const p: string[] = [];
  const ident = (x: Ident, padrao: Ident = "endereco") => (issnet ? padrao : x);
  const local = apenasDigitos(localPrestacao);
  const mesmoLocal = (e: EnderecoForm, onde: string) => {
    const m = apenasDigitos(e.cod_municipio);
    if (m && local && m !== local) p.push(`O município ${onde} (${m}) deve ser o mesmo do local da prestação (${local}).`);
  };
  if (grupos.includes("obra")) {
    const o = f.obra, id = ident(o.ident);
    if (id === "cno" && !o.cno.trim()) p.push("Informe o CNO da obra.");
    if (id === "cib" && !cibOk(o.cib)) p.push("O CIB da obra tem 8 caracteres (7 mais o dígito).");
    if (id === "endereco") { p.push(...problemasEndereco(o.end, "da obra")); mesmoLocal(o.end, "da obra"); }
  }
  if (grupos.includes("evento")) {
    const e = f.evento, id = ident(e.ident);
    if (!e.nome.trim()) p.push("Informe o nome do evento.");
    if (!e.inicio || !e.fim) p.push("Informe as datas de início e fim do evento.");
    else if (e.fim < e.inicio) p.push("A data de fim do evento não pode ser anterior à de início.");
    if (id === "identificacao" && !e.identificacao.trim()) p.push("Informe a identificação do evento dada pelo município.");
    if (id === "endereco") { p.push(...problemasEndereco(e.end, "do evento")); mesmoLocal(e.end, "do evento"); }
  }
  if (grupos.includes("imovel")) {
    const i = f.imovel, id = ident(i.ident);
    if (id === "cib" && !cibOk(i.cib)) p.push("O CIB do imóvel tem 8 caracteres (7 mais o dígito).");
    if (id === "endereco") p.push(...problemasEndereco(i.end, "do imóvel"));
    if (i.cod_municipio && apenasDigitos(i.cod_municipio).length !== 7) p.push("O código IBGE do município do imóvel deve ter 7 dígitos.");
  }
  return p;
}

function CamposEndereco({ e, mudar, ajudaMunicipio, localPrestacao }: {
  e: EnderecoForm; mudar: (c: Partial<EnderecoForm>) => void; ajudaMunicipio: string; localPrestacao?: string | null;
}) {
  const txt = (k: keyof EnderecoForm) => (ev: React.ChangeEvent<HTMLInputElement>) => mudar({ [k]: ev.target.value });
  return (
    <>
      <CamposMunicipio codigo={e.cod_municipio} padrao={localPrestacao} ajuda={ajudaMunicipio}
        classeUf="col-span-2 sm:col-span-1" classeMunicipio="col-span-4 sm:col-span-3" aoMudar={(m) => mudar({ cod_municipio: m.codigo })} />
      <Campo rotulo="CEP" obrigatorio className="col-span-6 sm:col-span-2">
        {(p) => <Input {...p} value={mascararCep(e.cep)} inputMode="numeric" onChange={(ev) => mudar({ cep: apenasDigitos(ev.target.value) })} />}
      </Campo>
      <Campo rotulo="Logradouro" obrigatorio className="col-span-6 sm:col-span-4">
        {(p) => <Input {...p} value={e.logradouro} maxLength={255} onChange={txt("logradouro")} />}
      </Campo>
      <Campo rotulo="Número" obrigatorio className="col-span-6 sm:col-span-2">
        {(p) => <Input {...p} value={e.numero} maxLength={60} onChange={txt("numero")} placeholder="S/N se não houver" />}
      </Campo>
      <Campo rotulo="Bairro" obrigatorio className="col-span-6 sm:col-span-3">
        {(p) => <Input {...p} value={e.bairro} maxLength={60} onChange={txt("bairro")} />}
      </Campo>
      <Campo rotulo="Complemento" className="col-span-6 sm:col-span-3">
        {(p) => <Input {...p} value={e.complemento} maxLength={156} onChange={txt("complemento")} placeholder="Opcional" />}
      </Campo>
    </>
  );
}

function Bloco({ icone: Icone, titulo, motivo, children }: { icone: typeof Home; titulo: string; motivo: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-borda p-4">
      <p className="flex items-center gap-2 text-sm font-semibold"><Icone className="size-4 text-destaque" /> {titulo}</p>
      <p className="mb-3 mt-0.5 text-xs text-texto-2">{motivo}</p>
      <div className="grid grid-cols-6 gap-3">{children}</div>
    </div>
  );
}

const MUN_LOCAL = "Em branco: o do local da prestação.";

/** Campos da obra, do evento e do imóvel, conforme o código do serviço e o cIndOp da nota. */
export function CamposEspeciais({ grupos, f, mudar, issnet, codigo, localPrestacao }: {
  grupos: Grupo[]; f: EspeciaisForm; mudar: (f: EspeciaisForm) => void; issnet: boolean; codigo: string;
  /** Código IBGE do local da prestação (ou o da empresa), usado quando o município fica em branco. */
  localPrestacao?: string | null;
}) {
  if (!grupos.length) return null;
  const set = <K extends keyof EspeciaisForm>(k: K, c: Partial<EspeciaisForm[K]>) => mudar({ ...f, [k]: { ...f[k], ...c } });
  const setEnd = <K extends "obra" | "evento" | "imovel">(k: K) => (c: Partial<EnderecoForm>) => set(k, { end: { ...f[k].end, ...c } } as Partial<EspeciaisForm[K]>);
  const { obra: o, evento: e, imovel: i } = f;
  return (
    <div className="space-y-3">
      {grupos.includes("obra") && (
        <Bloco icone={Building} titulo="Obra" motivo={`O serviço ${codigo} é de construção civil: a nota identifica a obra (exigência da NFS-e desde a reforma). O CEP da obra tem de ser do município do local da prestação.`}>
          {!issnet && (
            <Campo rotulo="Identificar a obra por" className="col-span-6 sm:col-span-3">
              {(p) => (
                <Select {...p} value={o.ident} onChange={(ev) => set("obra", { ident: ev.target.value as Ident })}>
                  <option value="endereco">Endereço da obra</option>
                  <option value="cno">CNO (Cadastro Nacional de Obras)</option>
                  <option value="cib">CIB (Cadastro Imobiliário Brasileiro)</option>
                </Select>
              )}
            </Campo>
          )}
          <Campo rotulo="Inscrição imobiliária" className="col-span-6 sm:col-span-3" ajuda="Inscrição do imóvel na prefeitura (IPTU), se houver.">
            {(p) => <Input {...p} value={o.inscricao} maxLength={30} placeholder="Opcional" onChange={(ev) => set("obra", { inscricao: ev.target.value })} />}
          </Campo>
          {!issnet && o.ident === "cno" && (
            <Campo rotulo="CNO" obrigatorio className="col-span-6 sm:col-span-3" ajuda="Número da obra no CNO da Receita Federal.">
              {(p) => <Input {...p} value={o.cno} maxLength={30} inputMode="numeric" onChange={(ev) => set("obra", { cno: ev.target.value })} />}
            </Campo>
          )}
          {!issnet && o.ident === "cib" && (
            <Campo rotulo="CIB" obrigatorio className="col-span-6 sm:col-span-3" ajuda="8 caracteres: 7 mais o dígito verificador.">
              {(p) => <Input {...p} value={o.cib} maxLength={9} onChange={(ev) => set("obra", { cib: ev.target.value.toUpperCase() })} />}
            </Campo>
          )}
          {(issnet || o.ident === "endereco") && <CamposEndereco e={o.end} mudar={setEnd("obra")} ajudaMunicipio={MUN_LOCAL} localPrestacao={localPrestacao} />}
        </Bloco>
      )}
      {grupos.includes("evento") && (
        <Bloco icone={CalendarDays} titulo="Evento" motivo={`O serviço ${codigo} é de evento: a nota leva o nome, as datas e o local do evento. O CEP tem de ser do município do local da prestação.`}>
          <Campo rotulo="Nome do evento" obrigatorio className="col-span-6">
            {(p) => <Input {...p} value={e.nome} maxLength={255} onChange={(ev) => set("evento", { nome: ev.target.value })} />}
          </Campo>
          <Campo rotulo="Início" obrigatorio className="col-span-3">
            {(p) => <Input {...p} type="date" value={e.inicio} onChange={(ev) => set("evento", { inicio: ev.target.value })} />}
          </Campo>
          <Campo rotulo="Fim" obrigatorio className="col-span-3">
            {(p) => <Input {...p} type="date" value={e.fim} min={e.inicio || undefined} onChange={(ev) => set("evento", { fim: ev.target.value })} />}
          </Campo>
          {!issnet && (
            <Campo rotulo="Local do evento por" className="col-span-6 sm:col-span-3">
              {(p) => (
                <Select {...p} value={e.ident} onChange={(ev) => set("evento", { ident: ev.target.value as Ident })}>
                  <option value="endereco">Endereço</option>
                  <option value="identificacao">Código do município</option>
                </Select>
              )}
            </Campo>
          )}
          {!issnet && e.ident === "identificacao" && (
            <Campo rotulo="Identificação do evento" obrigatorio className="col-span-6 sm:col-span-3" ajuda="Código que a prefeitura deu ao evento.">
              {(p) => <Input {...p} value={e.identificacao} maxLength={30} onChange={(ev) => set("evento", { identificacao: ev.target.value })} />}
            </Campo>
          )}
          {(issnet || e.ident === "endereco") && <CamposEndereco e={e.end} mudar={setEnd("evento")} ajudaMunicipio={MUN_LOCAL} localPrestacao={localPrestacao} />}
        </Bloco>
      )}
      {grupos.includes("imovel") && (
        <Bloco icone={Home} titulo="Imóvel" motivo="O indicador da operação (cIndOp) é de operação com imóvel: o IBS/CBS é do município do imóvel, então a nota identifica o imóvel.">
          {!issnet && (
            <Campo rotulo="Identificar o imóvel por" className="col-span-6 sm:col-span-3">
              {(p) => (
                <Select {...p} value={i.ident} onChange={(ev) => set("imovel", { ident: ev.target.value as Ident })}>
                  <option value="endereco">Endereço do imóvel</option>
                  <option value="cib">CIB (Cadastro Imobiliário Brasileiro)</option>
                </Select>
              )}
            </Campo>
          )}
          <Campo rotulo="Inscrição imobiliária" className="col-span-6 sm:col-span-3" ajuda="Inscrição do imóvel na prefeitura (IPTU), se houver.">
            {(p) => <Input {...p} value={i.inscricao} maxLength={30} placeholder="Opcional" onChange={(ev) => set("imovel", { inscricao: ev.target.value })} />}
          </Campo>
          {!issnet && i.ident === "cib" && (
            <>
              <Campo rotulo="CIB" obrigatorio className="col-span-6 sm:col-span-3" ajuda="8 caracteres: 7 mais o dígito verificador.">
                {(p) => <Input {...p} value={i.cib} maxLength={9} onChange={(ev) => set("imovel", { cib: ev.target.value.toUpperCase() })} />}
              </Campo>
              <CamposMunicipio codigo={i.cod_municipio} padrao={localPrestacao} rotulo="Município do imóvel"
                ajuda={MUN_LOCAL} classeUf="col-span-2 sm:col-span-1" classeMunicipio="col-span-4 sm:col-span-2"
                aoMudar={(m) => set("imovel", { cod_municipio: m.codigo })} />
            </>
          )}
          {(issnet || i.ident === "endereco") && (
            <CamposEndereco e={i.end} mudar={setEnd("imovel")} ajudaMunicipio={MUN_LOCAL} localPrestacao={localPrestacao} />
          )}
        </Bloco>
      )}
    </div>
  );
}

/**
 * Tipo da operação do IBS/CBS. A compra de governo pode valer para qualquer serviço, então a opção fica sempre à
 * vista quando a nota leva o grupo IBS/CBS; o tipo aparece quando ela é marcada ou quando o serviço exige.
 */
export function CamposOperacao({ f, mudar, ctribnac, codigo }: {
  f: OperacaoForm; mudar: (f: OperacaoForm) => void; ctribnac: string; codigo: string;
}) {
  const pelaLista = SUBITENS_OPERACAO.includes(ctribnac.slice(0, 4));
  const set = (c: Partial<OperacaoForm>) => mudar({ ...f, ...c });
  return (
    <div className="rounded-xl border border-borda p-4">
      <label className="flex cursor-pointer items-start gap-2.5 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={f.governo}
          onChange={(ev) => set({ governo: ev.target.checked, ente: ev.target.checked ? f.ente : "" })} />
        <span>
          <span className="font-medium">Compra de governo</span>
          <span className="block text-xs text-texto-2">Marque se o tomador é órgão público, autarquia ou fundação pública.</span>
        </span>
      </label>
      {operacaoPedida(f, ctribnac) && (
        <div className="mt-4 border-t border-borda pt-4">
          <p className="flex items-center gap-2 text-sm font-semibold"><ArrowLeftRight className="size-4 text-destaque" /> Tipo da operação</p>
          <p className="mb-3 mt-0.5 text-xs text-texto-2">
            {pelaLista ? `O serviço ${codigo} exige` : "A compra de governo exige"} dizer quando o serviço é prestado e quando é pago: disso depende o momento do IBS e da CBS. Na dúvida, confirme com o contador responsável.
          </p>
          <div className="grid grid-cols-6 gap-3">
            {f.governo && (
              <Campo rotulo="Ente do governo" obrigatorio className="col-span-6 sm:col-span-2">
                {(p) => (
                  <Select {...p} value={f.ente} onChange={(ev) => set({ ente: ev.target.value })}>
                    <option value="">Escolha</option>
                    {Object.entries(ENTES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </Select>
                )}
              </Campo>
            )}
            <Campo rotulo="Serviço e pagamento" obrigatorio ajuda={AJUDA_OPERACAO[f.tipo]} className={f.governo ? "col-span-6 sm:col-span-4" : "col-span-6"}>
              {(p) => (
                <Select {...p} value={f.tipo} onChange={(ev) => set({ tipo: ev.target.value })}>
                  <option value="">Escolha</option>
                  {["5", "1", "4", "2", "3"].map((k) => <option key={k} value={k}>{TIPOS_OPERACAO[k]}</option>)}
                </Select>
              )}
            </Campo>
            {pedeReferencia(f.tipo) && (
              <Campo rotulo={f.tipo === "2" ? "Chave da nota do serviço já prestado" : "Chave da nota do pagamento já recebido"} obrigatorio
                className="col-span-6" ajuda="50 dígitos. Se for mais de uma nota, coloque uma chave por linha.">
                {(p) => <textarea {...p} rows={2} value={f.notas} inputMode="numeric" onChange={(ev) => set({ notas: ev.target.value })} className={`${estiloTexto} font-num`} />}
              </Campo>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
