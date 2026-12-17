import { useQuery } from "@tanstack/react-query";
import { Wallet } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { formatarDoc } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { NavReforma, SeloTeste, TOM_FAIXA } from "./comum";
import { cn } from "@/lib/utils";

interface Forn {
  cnpj: string; nome: string | null; notas: number; valor: number; cbs: number; ibs: number; sem_destaque: number;
  faixa: string | null; nota: number | null; checkup_id: number | null;
}
interface Resp {
  periodo: { inicio: string; fim: string }; estado_api: string;
  totais: { notas: number; fornecedores: number; credito_destacado: number; cbs: number; ibs: number; credito_em_risco: number; fornecedores_sem_destaque: number; sem_checkup: number };
  fornecedores: Forn[]; empresas: { id: number; cnpj: string; nome: string }[];
}

const inicioDoAno = () => `${new Date().getFullYear()}-01-01`;
const hoje = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

export function Creditos() {
  const [empresa, setEmpresa] = useState("");
  const [inicio, setInicio] = useState(inicioDoAno());
  const [fim, setFim] = useState(hoje());
  const params = new URLSearchParams({ inicio, fim, ...(empresa ? { empresa_id: empresa } : {}) });
  const r = useQuery({ queryKey: ["reforma", "creditos", params.toString()], queryFn: () => api<Resp>(`/api/reforma/creditos?${params}`),
    enabled: !!inicio && !!fim, placeholderData: (a) => a });
  const d = r.data;
  return (
    <>
      <Cabecalho titulo="Monitor de créditos"
        descricao="CBS e IBS destacados nas compras de cada fornecedor e quanto desse crédito está em fornecedores de risco."
        acoes={<SeloTeste />} />
      <NavReforma />
      <Aviso tom="info">
        <strong>Prévia.</strong> {d?.estado_api ?? "As APIs da apuração assistida da CBS ainda não foram liberadas pela Receita."} Em 2026 o
        destaque é educativo (0,9% de CBS e 0,1% de IBS) e não gera pagamento.
      </Aviso>
      <div className="my-5 grid gap-3 sm:grid-cols-3">
        <Campo rotulo="Empresa">
          {(p) => <Select {...p} value={empresa} onChange={(e) => setEmpresa(e.target.value)}>
            <option value="">Todas</option>
            {d?.empresas.map((e) => <option key={e.id} value={e.id}>{e.nome}</option>)}
          </Select>}
        </Campo>
        <Campo rotulo="De">{(p) => <Input {...p} type="date" value={inicio} onChange={(e) => setInicio(e.target.value)} />}</Campo>
        <Campo rotulo="Até">{(p) => <Input {...p} type="date" value={fim} onChange={(e) => setFim(e.target.value)} />}</Campo>
      </div>
      {r.isLoading ? <div className="space-y-3"><Esqueleto className="h-24" /><Esqueleto className="h-64" /></div>
        : r.isError ? <EstadoErro mensagem={(r.error as Error).message} tentarDeNovo={() => r.refetch()} />
        : !d!.fornecedores.length ? (
          <EstadoVazio icone={Wallet} titulo="Nenhuma compra no período">
            O monitor usa as NF-e de entrada e os serviços tomados das empresas no Contask. Ligue a captura de NF-e de entrada ou escolha outro período.
          </EstadoVazio>
        ) : (
          <div className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {[
                { r: "Crédito destacado", v: moeda(d!.totais.credito_destacado), n: `CBS ${moeda(d!.totais.cbs)} · IBS ${moeda(d!.totais.ibs)}` },
                { r: "Em fornecedores de risco", v: moeda(d!.totais.credito_em_risco), n: "faixas D e E do check-up", tom: d!.totais.credito_em_risco > 0 ? "text-cancelada" : undefined },
                { r: "Fornecedores", v: d!.totais.fornecedores.toLocaleString("pt-BR"), n: `${d!.totais.notas.toLocaleString("pt-BR")} notas` },
                { r: "Sem check-up", v: d!.totais.sem_checkup.toLocaleString("pt-BR"), n: `${d!.totais.fornecedores_sem_destaque} sem destaque de CBS/IBS` },
              ].map((c) => (
                <div key={c.r} className="rounded-2xl border border-borda bg-superficie p-4">
                  <p className="text-xs text-texto-2">{c.r}</p>
                  <p className={cn("mt-1 font-num text-xl font-bold", c.tom)}>{c.v}</p>
                  <p className="mt-0.5 text-xs text-texto-2">{c.n}</p>
                </div>
              ))}
            </div>
            <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie">
              <table className="w-full min-w-[720px] text-sm">
                <thead className="border-b border-borda text-left text-xs text-texto-2">
                  <tr>{["Fornecedor", "Notas", "Valor", "CBS", "IBS", "Check-up"].map((h, i) => <th key={h} className={cn("px-3 py-2.5 font-medium", i && i < 5 && "text-right")}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  {d!.fornecedores.map((f) => (
                    <tr key={f.cnpj} className="border-b border-borda last:border-0">
                      <td className="px-3 py-2.5"><p className="font-medium">{f.nome ?? "—"}</p><p className="text-xs text-texto-2">{formatarDoc(f.cnpj)}</p></td>
                      <td className="px-3 py-2.5 text-right font-num">{f.notas}{f.sem_destaque ? <span className="block text-[11px] text-texto-2">{f.sem_destaque} sem destaque</span> : null}</td>
                      <td className="px-3 py-2.5 text-right font-num">{moeda(f.valor)}</td>
                      <td className="px-3 py-2.5 text-right font-num">{moeda(f.cbs)}</td>
                      <td className="px-3 py-2.5 text-right font-num">{moeda(f.ibs)}</td>
                      <td className="px-3 py-2.5">
                        {f.faixa ? (
                          <span className={cn("rounded-md px-2 py-0.5 text-xs font-bold",
                            TOM_FAIXA[f.faixa] === "ok" ? "bg-autorizada-suave text-autorizada" : TOM_FAIXA[f.faixa] === "alerta" ? "bg-rejeitada-suave text-rejeitada" : "bg-cancelada-suave text-cancelada")}>
                            {f.nota} · faixa {f.faixa}
                          </span>
                        ) : <Link to="/reforma/fornecedores" className="text-xs font-medium text-destaque hover:underline">Fazer check-up</Link>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
    </>
  );
}
