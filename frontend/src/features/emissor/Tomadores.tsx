import { useMutation, useQuery } from "@tanstack/react-query";
import { Loader2, Pencil, Plus, Search, Trash2, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { apenasDigitos, mascararCep, useAtualizarEmissor, type ConsultaTomador, type Tomador } from "@/lib/emissor";
import { formatarDoc, mascararCnpj } from "@/lib/formato";
import { AbasEmissor } from "./Abas";
import { CamposTomadorExterior, ehExterior, problemasExterior } from "./TomadorExterior";
import { CamposMunicipio } from "./CamposMunicipio";
import { confirmar } from "@/components/confirmar";

const VAZIO: Tomador = { documento: "", nome: "", inscricao_municipal: "", cep: "", cod_municipio: "", municipio: "", uf: "",
  logradouro: "", numero: "", complemento: "", bairro: "", telefone: "", email: "" };

function mascararDocumento(v: string) {
  const d = apenasDigitos(v).slice(0, 14);
  if (d.length <= 11) return d.replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d{1,2})$/, "$1-$2");
  return mascararCnpj(d);
}

/** Cadastro/edição de tomador. Ao digitar um CNPJ novo, busca os dados na BrasilAPI. */
export function TomadorDialog({ tomador, aberto, aoFechar, aoSalvar }: {
  tomador: Tomador | null; aberto: boolean; aoFechar: () => void; aoSalvar?: (t: Tomador) => void;
}) {
  const atualizar = useAtualizarEmissor();
  const [f, setF] = useState<Tomador>(VAZIO);
  const [aviso, setAviso] = useState<string | null>(null);
  useEffect(() => {
    if (aberto) { setF(tomador ? { ...VAZIO, ...Object.fromEntries(Object.entries(tomador).map(([k, v]) => [k, v ?? ""])) } as Tomador : VAZIO); setAviso(null); }
  }, [aberto, tomador]);

  const consultar = useMutation({
    mutationFn: (doc: string) => api<ConsultaTomador>(`/api/emissor/tomadores/consulta/${doc}`),
    onSuccess: (r) => {
      setF((a) => ({ ...a, ...Object.fromEntries(Object.entries(r.tomador).map(([k, v]) => [k, v ?? ""])) }));
      setAviso(r.origem === "salvo" ? "Este tomador já estava salvo: os dados abaixo são os que estão no cadastro." : r.aviso);
    },
  });
  const corpo = () => exterior
    ? { ...f, documento: "", nif: f.nif?.trim() || null, nao_nif: f.nif?.trim() ? null : f.nao_nif || null }
    : { ...f, pais: null, nif: null, nao_nif: null, cod_postal: null, cidade: null, estado_provincia: null };
  const salvar = useMutation({
    mutationFn: () => tomador?.id
      ? api<Tomador>(`/api/emissor/tomadores/${tomador.id}`, { method: "PUT", body: JSON.stringify(corpo()) })
      : api<Tomador>("/api/emissor/tomadores", { method: "POST", body: JSON.stringify(corpo()) }),
    onSuccess: (t) => { atualizar(); toast.success("Tomador salvo."); aoSalvar?.(t); aoFechar(); },
  });

  const doc = apenasDigitos(f.documento);
  const [exterior, setExterior] = useState(false);
  useEffect(() => { if (aberto) setExterior(ehExterior(tomador)); }, [aberto, tomador]);
  const set = (k: keyof Tomador) => (ev: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: ev.target.value });

  return (
    <Dialog open={aberto} onOpenChange={(v) => !v && aoFechar()}>
      <DialogContent largo titulo={tomador?.id ? "Editar tomador" : "Novo tomador"} descricao="Quem contrata o serviço. Fica salvo para as próximas notas.">
        <form className="grid grid-cols-6 gap-3" onSubmit={(ev) => { ev.preventDefault(); salvar.mutate(); }}>
          <div className="col-span-6 inline-flex w-fit gap-0.5 rounded-xl border border-borda bg-superficie p-1" role="radiogroup" aria-label="Onde está o tomador">
            {([[false, "No Brasil"], [true, "No exterior"]] as const).map(([v, rot]) => (
              <button key={rot} type="button" role="radio" aria-checked={exterior === v} disabled={!!tomador?.id && exterior !== v}
                onClick={() => { setExterior(v); setF((a) => ({ ...a, pais: v ? (ehExterior(a) ? a.pais : "") : null })); }}
                className={exterior === v ? "botao h-9 rounded-md px-3 text-[13px] bg-primaria font-medium text-primaria-texto" : "botao h-9 rounded-md px-3 text-[13px] font-medium text-texto-2 hover:text-texto disabled:opacity-50"}>
                {rot}
              </button>
            ))}
          </div>
          {exterior ? (
            <>
              <CamposTomadorExterior t={f} mudar={(c) => setF((a) => ({ ...a, ...c }))} />
              <Campo rotulo="Telefone" className="col-span-6 sm:col-span-2">
                {(p) => <Input {...p} value={f.telefone ?? ""} inputMode="tel" onChange={(ev) => setF({ ...f, telefone: apenasDigitos(ev.target.value) })} />}
              </Campo>
              <Campo rotulo="E-mail" className="col-span-6 sm:col-span-4">
                {(p) => <Input {...p} type="email" value={f.email ?? ""} maxLength={80} onChange={set("email")} />}
              </Campo>
            </>
          ) : (<>
          <Campo rotulo="CNPJ ou CPF" obrigatorio className="col-span-6 sm:col-span-3" ajuda={!tomador?.id ? "Com CNPJ, os dados vêm da Receita (BrasilAPI)." : undefined}>
            {(p) => (
              <div className="flex gap-2">
                <Input {...p} value={mascararDocumento(f.documento)} inputMode="numeric"
                  onChange={(ev) => setF({ ...f, documento: apenasDigitos(ev.target.value) })}
                  onBlur={() => { if (!tomador?.id && doc.length === 14) consultar.mutate(doc); }} />
                {!tomador?.id && (
                  <Button type="button" onClick={() => consultar.mutate(doc)} disabled={![11, 14].includes(doc.length) || consultar.isPending} aria-label="Buscar dados do CNPJ">
                    {consultar.isPending ? <Loader2 className="animate-spin" /> : <Search />}
                  </Button>
                )}
              </div>
            )}
          </Campo>
          <Campo rotulo="Inscrição municipal" className="col-span-6 sm:col-span-3">
            {(p) => <Input {...p} value={f.inscricao_municipal ?? ""} maxLength={15} onChange={set("inscricao_municipal")} placeholder="Opcional" />}
          </Campo>
          {(aviso || consultar.isError) && (
            <div className="col-span-6"><Aviso tom={consultar.isError ? "erro" : "info"}>{consultar.isError ? (consultar.error as Error).message : aviso}</Aviso></div>
          )}
          <Campo rotulo="Nome ou razão social" obrigatorio className="col-span-6">
            {(p) => <Input {...p} value={f.nome} maxLength={300} onChange={set("nome")} />}
          </Campo>
          <Campo rotulo="CEP" className="col-span-3 sm:col-span-2">
            {(p) => <Input {...p} value={mascararCep(f.cep)} inputMode="numeric" onChange={(ev) => setF({ ...f, cep: apenasDigitos(ev.target.value) })} />}
          </Campo>
          <CamposMunicipio codigo={f.cod_municipio ?? ""} uf={f.uf} nome={f.municipio} classeUf="col-span-3 sm:col-span-1" classeMunicipio="col-span-6 sm:col-span-3"
            aoMudar={(m) => setF((a) => ({ ...a, cod_municipio: m.codigo, municipio: m.nome, uf: m.uf }))} />
          <Campo rotulo="Logradouro" className="col-span-6 sm:col-span-4">
            {(p) => <Input {...p} value={f.logradouro ?? ""} maxLength={255} onChange={set("logradouro")} />}
          </Campo>
          <Campo rotulo="Número" className="col-span-6 sm:col-span-2">
            {(p) => <Input {...p} value={f.numero ?? ""} maxLength={60} onChange={set("numero")} />}
          </Campo>
          <Campo rotulo="Complemento" className="col-span-6 sm:col-span-3">
            {(p) => <Input {...p} value={f.complemento ?? ""} maxLength={156} onChange={set("complemento")} />}
          </Campo>
          <Campo rotulo="Bairro" className="col-span-6 sm:col-span-3">
            {(p) => <Input {...p} value={f.bairro ?? ""} maxLength={60} onChange={set("bairro")} />}
          </Campo>
          <Campo rotulo="Telefone" className="col-span-6 sm:col-span-2">
            {(p) => <Input {...p} value={f.telefone ?? ""} inputMode="tel" onChange={(ev) => setF({ ...f, telefone: apenasDigitos(ev.target.value) })} placeholder="DDD + número" />}
          </Campo>
          <Campo rotulo="E-mail" className="col-span-6 sm:col-span-4" ajuda="Para onde a nota vai ser enviada, quando o envio por e-mail existir.">
            {(p) => <Input {...p} type="email" value={f.email ?? ""} maxLength={80} onChange={set("email")} />}
          </Campo>
          </>)}
          {salvar.isError && <div className="col-span-6"><Aviso tom="erro">{(salvar.error as Error).message}</Aviso></div>}
          <div className="col-span-6 flex justify-end gap-2 pt-1">
            <Button type="button" variante="fantasma" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={(exterior ? problemasExterior(f).length > 0 : ![11, 14].includes(doc.length)) || !f.nome.trim() || salvar.isPending}>
              {salvar.isPending && <Loader2 className="animate-spin" />} Salvar tomador
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function Tomadores() {
  const [q, setQ] = useState("");
  const [termo, setTermo] = useState("");
  useEffect(() => { const t = setTimeout(() => setTermo(q.trim()), 250); return () => clearTimeout(t); }, [q]);
  const lista = useQuery({
    queryKey: ["emissor", "tomadores", termo],
    queryFn: () => api<Tomador[]>(`/api/emissor/tomadores?${new URLSearchParams({ q: termo })}`),
    placeholderData: (ant) => ant,
  });
  const atualizar = useAtualizarEmissor();
  const [dialogo, setDialogo] = useState<{ aberto: boolean; tomador: Tomador | null }>({ aberto: false, tomador: null });
  const excluir = useMutation({
    mutationFn: (t: Tomador) => api<void>(`/api/emissor/tomadores/${t.id}`, { method: "DELETE" }),
    onSuccess: () => { atualizar(); toast.success("Tomador excluído."); },
    onError: (err) => toast.error((err as Error).message),
  });

  return (
    <>
      <Cabecalho titulo="Emissor de NFS-e" descricao="Tomadores salvos do escritório, reaproveitados na emissão."
        acoes={<Button variante="primario" onClick={() => setDialogo({ aberto: true, tomador: null })}><Plus /> Novo tomador</Button>} />
      <AbasEmissor />
      <div className="relative mb-4 w-full sm:w-80">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
        <Input value={q} onChange={(ev) => setQ(ev.target.value)} placeholder="Nome, CNPJ ou CPF" className="pl-9" aria-label="Filtrar tomadores" />
      </div>
      {lista.isLoading && <Esqueleto className="h-48 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data?.length === 0 && (
        <EstadoVazio icone={Users} titulo={termo ? "Nenhum tomador encontrado" : "Nenhum tomador salvo"}
          acao={!termo && <Button variante="primario" onClick={() => setDialogo({ aberto: true, tomador: null })}><Plus /> Cadastrar tomador</Button>}>
          {termo ? "Tente outro nome ou documento." : "Os tomadores também são salvos sozinhos quando você emite uma nota."}
        </EstadoVazio>
      )}
      {lista.data && lista.data.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-borda bg-superficie shadow-1">
          <table className="w-full text-sm">
            <thead className="border-b border-borda bg-superficie-2/50 text-left text-xs text-texto-2">
              <tr>
                <th className="px-4 py-2.5 font-medium">Tomador</th>
                <th className="hidden px-3 py-2.5 font-medium md:table-cell">Município</th>
                <th className="hidden px-3 py-2.5 font-medium md:table-cell">E-mail</th>
                <th className="w-24 px-2"><span className="sr-only">Ações</span></th>
              </tr>
            </thead>
            <tbody>
              {lista.data.map((t) => (
                <tr key={t.id} className="border-b border-borda last:border-0 hover:bg-superficie-2/60">
                  <td className="px-4 py-2.5">
                    <div className="font-medium">{t.nome}</div>
                    <div className="font-num text-xs text-texto-2">{ehExterior(t) ? `Exterior · ${t.nif ? `NIF ${t.nif}` : "sem NIF"}` : formatarDoc(t.documento)}</div>
                    {/* No celular, município e e-mail vão embaixo do nome (as colunas somem) */}
                    {(t.email || t.municipio || ehExterior(t)) && (
                      <div className="mt-0.5 break-all text-xs text-texto-2 md:hidden">
                        {[ehExterior(t) ? `${t.cidade ?? ""} / ${t.pais}` : [t.municipio, t.uf].filter(Boolean).join(" / "), t.email].filter(Boolean).join(" · ")}
                      </div>
                    )}
                  </td>
                  <td className="hidden px-3 py-2.5 text-texto-2 md:table-cell">{ehExterior(t) ? `${t.cidade ?? ""} / ${t.pais}` : [t.municipio, t.uf].filter(Boolean).join(" / ") || "—"}</td>
                  <td className="hidden break-all px-3 py-2.5 text-texto-2 md:table-cell">{t.email || "—"}</td>
                  <td className="px-2 py-2.5">
                    <div className="flex justify-end gap-1">
                      <Button tamanho="icone" variante="fantasma" aria-label={`Editar ${t.nome}`} onClick={() => setDialogo({ aberto: true, tomador: t })}><Pencil /></Button>
                      <Button tamanho="icone" variante="fantasma" aria-label={`Excluir ${t.nome}`} disabled={excluir.isPending}
                        onClick={() => { void confirmar({ titulo: "Excluir este tomador?", mensagem: t.nome, acao: "Excluir", perigo: true }).then((sim) => sim && excluir.mutate(t)); }}><Trash2 /></Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <TomadorDialog tomador={dialogo.tomador} aberto={dialogo.aberto} aoFechar={() => setDialogo({ aberto: false, tomador: null })} />
    </>
  );
}
