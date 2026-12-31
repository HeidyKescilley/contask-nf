import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Campo, Select } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { UFS } from "@/lib/formato";

export interface Municipio { codigo: string; nome: string }

/** Os dois primeiros dígitos do código IBGE são a UF. */
const PREFIXO_UF: Record<string, string> = {
  "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI", "23": "CE",
  "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP",
  "41": "PR", "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
};

export const ufDoCodigo = (c?: string | null) => (c && c.length === 7 ? PREFIXO_UF[c.slice(0, 2)] ?? "" : "");

export const semAcento = (t: string) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^A-Za-z0-9]+/g, " ").trim().toUpperCase();

/** Municípios da UF (lista do IBGE, servida pelo backend). */
export function useMunicipios(uf: string) {
  return useQuery({
    queryKey: ["emissor", "municipios", uf],
    queryFn: () => api<Municipio[]>(`/api/emissor/codigos/municipios?uf=${encodeURIComponent(uf)}`),
    enabled: uf.length === 2,
    staleTime: Infinity,
  });
}

/** Nome "Município/UF" de um código IBGE (carrega a lista da UF dele). */
export function useNomeMunicipio(codigo?: string | null) {
  const uf = ufDoCodigo(codigo);
  const q = useMunicipios(uf);
  const m = q.data?.find((x) => x.codigo === codigo);
  return m ? `${m.nome}/${uf}` : null;
}

/**
 * UF + município escolhidos numa lista, no lugar de digitar o código IBGE.
 * `nome`/`uf` servem para cadastros antigos sem código: o código é achado pelo nome.
 * `padrao` é o código usado quando o município fica em branco (ex.: o da empresa).
 */
export function CamposMunicipio({ codigo, uf, nome, aoMudar, rotulo = "Município", obrigatorio, ajuda, padrao,
  classeUf = "col-span-2 sm:col-span-1", classeMunicipio = "col-span-4 sm:col-span-3" }: {
  codigo: string;
  uf?: string | null;
  nome?: string | null;
  aoMudar: (m: { codigo: string; nome: string; uf: string }) => void;
  rotulo?: string;
  obrigatorio?: boolean;
  ajuda?: ReactNode;
  padrao?: string | null;
  classeUf?: string;
  classeMunicipio?: string;
}) {
  const [ufSel, setUfSel] = useState(ufDoCodigo(codigo) || (uf ?? "").toUpperCase() || ufDoCodigo(padrao));
  useEffect(() => {
    const u = ufDoCodigo(codigo) || (uf ?? "").toUpperCase();
    if (u && u !== ufSel) setUfSel(u);
  }, [codigo, uf]);
  const q = useMunicipios(ufSel);
  const lista = q.data ?? [];

  // Cadastro antigo com nome e UF, mas sem código: acha o código pelo nome.
  useEffect(() => {
    if (codigo || !nome || !q.data) return;
    const m = q.data.find((x) => semAcento(x.nome) === semAcento(nome));
    if (m) aoMudar({ codigo: m.codigo, nome: m.nome, uf: ufSel });
  }, [q.data, codigo, nome]);

  const nomePadrao = padrao && ufDoCodigo(padrao) === ufSel ? lista.find((x) => x.codigo === padrao)?.nome : undefined;
  const textoVazio = !ufSel ? "Escolha a UF primeiro"
    : q.isLoading ? "Carregando os municípios…"
      : q.isError ? "Não foi possível carregar a lista"
        : nomePadrao ? `${nomePadrao} (padrão)` : "Escolha o município…";
  const foraDaLista = !!codigo && !!q.data && !lista.some((x) => x.codigo === codigo);

  return (
    <>
      <Campo rotulo="UF" obrigatorio={obrigatorio} className={classeUf}>
        {(p) => (
          <Select {...p} className="!pl-2 !pr-5 bg-[length:14px] bg-[position:right_0.25rem_center]" value={ufSel} onChange={(ev) => { const u = ev.target.value; setUfSel(u); aoMudar({ codigo: "", nome: "", uf: u }); }}>
            <option value="">—</option>
            {UFS.map((u) => <option key={u}>{u}</option>)}
          </Select>
        )}
      </Campo>
      <Campo rotulo={rotulo} obrigatorio={obrigatorio} className={classeMunicipio}
        ajuda={q.isError ? "A lista do IBGE não carregou. Tente de novo em instantes." : ajuda}>
        {(p) => (
          <Select {...p} value={codigo} disabled={!ufSel || q.isLoading}
            onChange={(ev) => { const m = lista.find((x) => x.codigo === ev.target.value); aoMudar({ codigo: m?.codigo ?? "", nome: m?.nome ?? "", uf: ufSel }); }}>
            <option value="">{textoVazio}</option>
            {foraDaLista && <option value={codigo}>{nome || "Município fora da lista: escolha de novo"}</option>}
            {lista.map((m) => <option key={m.codigo} value={m.codigo}>{m.nome}</option>)}
          </Select>
        )}
      </Campo>
    </>
  );
}
