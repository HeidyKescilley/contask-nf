import { useQuery } from "@tanstack/react-query";
import { Building2, FileKey2, FileSpreadsheet, KeyRound, Plus, Search } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { SeloAcesso, SeloBusca, SeloCertificado } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Segmentado } from "@/components/ui/abas";
import { Aviso, Input } from "@/components/ui/campos";
import { CapturaEmLote } from "@/features/entradas/CapturaEmLote";
import { InterruptorCaptura } from "@/features/entradas/InterruptorCaptura";
import { api, type Empresa } from "@/lib/api";
import { nomeExibicao, useContabilidade } from "@/lib/empresas";
import { formatarDataHora, formatarDoc } from "@/lib/formato";
import { cn } from "@/lib/utils";

const FILTROS = [
  { id: "", rotulo: "Todas" },
  { id: "procuracao_pendente", rotulo: "Procuração pendente" },
  { id: "certificado", rotulo: "Certificado com alerta" },
  { id: "pendencias", rotulo: "Com pendências" },
  { id: "inativas", rotulo: "Inativas" },
];

export function ListaEmpresas() {
  const [params, setParams] = useSearchParams();
  const filtro = params.get("filtro") ?? "";
  const [q, setQ] = useState("");
  const navegar = useNavigate();
  const contab = useContabilidade();

  const lista = useQuery({
    queryKey: ["empresas", { filtro, q }],
    queryFn: () => api<Empresa[]>(`/api/empresas?${new URLSearchParams({ ...(filtro && { filtro }), ...(q.trim() && { q: q.trim() }) })}`),
    placeholderData: (ant) => ant,
  });

  const definirFiltro = (f: string) =>
    setParams((p) => {
      const n = new URLSearchParams(p);
      if (f) n.set("filtro", f);
      else n.delete("filtro");
      return n;
    }, { replace: true });

  if (contab.isSuccess && !contab.data) {
    return (
      <>
        <Cabecalho titulo="Empresas" descricao="Cadastro, certificados, procurações e situação das buscas." />
        <EstadoVazio icone={KeyRound} titulo="Comece pela contabilidade"
          acao={<div className="flex flex-wrap justify-center gap-2">
            <Button variante="primario" asChild><Link to="/contabilidade"><KeyRound /> Cadastrar a contabilidade</Link></Button>
            <Button asChild><Link to="/empresas/certificados"><FileKey2 /> Importar certificados das empresas</Link></Button>
          </div>}>
          A contabilidade é a empresa que recebeu as procurações dos clientes. O certificado dela é usado para buscar as
          notas de todas as empresas. Se você tem os certificados A1 dos clientes, pode importar todos de uma vez.
        </EstadoVazio>
      </>
    );
  }

  const contabCert = contab.data?.certificado;

  return (
    <>
      <Cabecalho
        titulo="Empresas"
        descricao="Cadastro, certificados, procurações e situação das buscas."
        acoes={<><CapturaEmLote /><Button asChild><Link to="/empresas/certificados"><FileKey2 /> Importar certificados</Link></Button><Button asChild><Link to="/empresas/importar"><FileSpreadsheet /> Importar planilha</Link></Button><Button variante="primario" asChild><Link to="/empresas/nova"><Plus /> Nova empresa</Link></Button></>}
      />

      {contabCert && contabCert.situacao !== "ok" && (
        <div className="mb-4">
          <Aviso tom={contabCert.situacao === "vencido" ? "erro" : "alerta"}>
            {contabCert.situacao === "vencido"
              ? "O certificado da contabilidade está vencido. As buscas por procuração estão bloqueadas."
              : `O certificado da contabilidade vence em ${contabCert.dias_restantes} dia(s). Sem renovação, as buscas por procuração param.`}{" "}
            <Link to="/contabilidade" className="font-medium text-destaque underline">Enviar certificado renovado</Link>
          </Aviso>
        </div>
      )}

      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
        <div className="relative w-full sm:w-80">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nome, apelido, número ou CNPJ" className="pl-9" aria-label="Filtrar empresas" />
        </div>
        <Segmentado rotulo="Filtro rápido" valor={filtro} aoTrocar={definirFiltro} itens={FILTROS} className="self-start" />
      </div>

      {lista.isLoading && <Esqueleto className="h-64 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data && lista.data.length === 0 && (
        <EstadoVazio icone={Building2} titulo={filtro || q ? "Nenhuma empresa neste filtro" : "Nenhuma empresa cadastrada"}>
          {filtro === "procuracao_pendente" ? "Nenhuma empresa está sem procuração. As empresas aparecem aqui quando o ADN responde que não há procuração."
            : filtro || q ? "Tente outro filtro ou termo." : "Cadastre a primeira empresa pelo CNPJ."}
        </EstadoVazio>
      )}

      {lista.data && lista.data.length > 0 && (
        <>
        <ul className="space-y-2 md:hidden">
          {lista.data.map((e) => (
            <li key={e.id} className={cn("overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1", !e.ativa && "opacity-60")}>
              <Link to={`/empresas/${e.id}?empresa=${e.id}`} className="block p-4 active:bg-superficie-2">
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="font-medium leading-snug">{nomeExibicao(e)}</div>
                    <div className="font-num text-xs text-texto-2">{e.numero && `Nº ${e.numero} · `}{formatarDoc(e.cnpj)}{!e.ativa && " · inativa"}</div>
                  </div>
                  {e.is_contabilidade && <span className="shrink-0 rounded-md bg-destaque-suave px-1.5 py-0.5 text-[11px] font-medium text-destaque">Contabilidade</span>}
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <SeloAcesso acesso={e.acesso} />
                  <SeloCertificado cert={e.certificado} />
                  <SeloBusca situacao={e.busca.situacao} pendente={e.busca.job_pendente} />
                </div>
                <div className="mt-3 flex items-center justify-between border-t border-borda pt-2.5 text-xs text-texto-2">
                  <span><span className="font-num font-medium text-texto">{e.total_notas.toLocaleString("pt-BR")}</span> nota{e.total_notas === 1 ? "" : "s"}</span>
                  <span className={e.pendencias > 0 ? "font-medium text-rejeitada" : undefined}>
                    {e.pendencias > 0 ? `${e.pendencias} pendência${e.pendencias === 1 ? "" : "s"}` : "Sem pendências"}
                  </span>
                </div>
              </Link>
              <div className="flex items-center justify-between border-t border-borda px-4 py-2 text-xs text-texto-2">
                <span>Captura de NF-e de entrada</span>
                <InterruptorCaptura e={e} comRotulo />
              </div>
            </li>
          ))}
        </ul>
        <div className="relative hidden overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1 md:block">
          <table className="w-full text-sm">
            <thead className="border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
              <tr>
                <th className="px-4 py-2.5 font-medium">Empresa</th>
                <th className="px-3 py-2.5 font-medium">Acesso</th>
                <th className="px-3 py-2.5 font-medium">Certificado</th>
                <th className="px-3 py-2.5 font-medium">Busca</th>
                <th className="px-3 py-2.5 font-medium">Última busca</th>
                <th className="whitespace-nowrap px-3 py-2.5 font-medium">NF-e entrada</th>
                <th className="px-3 py-2.5 text-right font-medium">Notas</th>
                <th className="px-4 py-2.5 text-right font-medium">Pendências</th>
              </tr>
            </thead>
            <tbody>
              {lista.data.map((e) => (
                <tr key={e.id} onClick={() => navegar(`/empresas/${e.id}?empresa=${e.id}`)}
                  className={cn("cursor-pointer border-b border-borda last:border-0 hover:bg-superficie-2/60", !e.ativa && "opacity-60")}>
                  <td className="px-4 py-2.5">
                    <Link to={`/empresas/${e.id}?empresa=${e.id}`} onClick={(ev) => ev.stopPropagation()} className="font-medium hover:text-destaque">
                      {nomeExibicao(e)}
                    </Link>
                    {e.is_contabilidade && <span className="ml-2 rounded bg-destaque-suave px-1.5 py-0.5 text-[11px] font-medium text-destaque">Contabilidade</span>}
                    {!e.ativa && <span className="ml-2 text-xs text-texto-2">(inativa)</span>}
                    <div className="font-num text-xs text-texto-2">{e.numero && `Nº ${e.numero} · `}{formatarDoc(e.cnpj)}</div>
                  </td>
                  <td className="px-3 py-2.5"><SeloAcesso acesso={e.acesso} /></td>
                  <td className="px-3 py-2.5"><SeloCertificado cert={e.certificado} /></td>
                  <td className="px-3 py-2.5"><SeloBusca situacao={e.busca.situacao} pendente={e.busca.job_pendente} /></td>
                  <td className="px-3 py-2.5 text-texto-2">{formatarDataHora(e.busca.ultima_busca_em)}</td>
                  <td className="px-3 py-2.5" onClick={(ev) => ev.stopPropagation()}><InterruptorCaptura e={e} /></td>
                  <td className="px-3 py-2.5 text-right font-num tabular-nums">{e.total_notas.toLocaleString("pt-BR")}</td>
                  <td className={cn("px-4 py-2.5 text-right font-num tabular-nums", e.pendencias > 0 ? "text-rejeitada" : "text-texto-2")}>
                    {e.pendencias}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </>
      )}
    </>
  );
}
