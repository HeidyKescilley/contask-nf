import { useMutation } from "@tanstack/react-query";
import { Building2, CheckCircle2, FlaskConical, ImageUp, Loader2, ShieldAlert, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { api, apiFormData } from "@/lib/api";
import { nomeExibicao } from "@/lib/empresas";
import {
  nomeModelo, prefixoApi, rotaTela, useAtualizarMercadoria, useEmpresasMercadoria,
  type EmpresaMercadoria, type ModeloMercadoria,
} from "@/lib/emissorMercadoria";
import { formatarData, mascararCnpj } from "@/lib/formato";
import { useContaEmpresa } from "@/lib/sessao";
import { CamposMunicipio } from "@/features/emissor/CamposMunicipio";
import { apenasDigitos, mascararCep } from "@/lib/emissor";
import { AbasMercadoria } from "./Abas";

export function EmpresasMercadoria({ modelo }: { modelo: ModeloMercadoria }) {
  const nome = nomeModelo(modelo);
  const base = rotaTela(modelo);
  const lista = useEmpresasMercadoria(modelo);
  const contaEmpresa = useContaEmpresa();
  const atualizar = useAtualizarMercadoria();
  const [busca, setBusca] = useState("");
  const ligar = useMutation({
    mutationFn: ({ id, emite }: { id: number; emite: boolean }) =>
      api(`${prefixoApi(modelo)}/empresas/emissao`, { method: "PUT", body: JSON.stringify({ empresa_ids: [id], emite }) }),
    onSuccess: () => atualizar(),
    onError: (e) => toast.error((e as Error).message),
  });

  if (contaEmpresa && lista.data?.length === 1) {
    const id = lista.data[0].id;
    return <Navigate to={`${base}/empresas/${id}?empresa=${id}`} replace />;
  }

  const visiveis = (lista.data ?? []).filter((e) => {
    const t = busca.trim().toLowerCase();
    if (!t) return true;
    return `${e.razao_social} ${e.apelido ?? ""} ${e.cnpj}`.toLowerCase().includes(t);
  });
  const emitindo = (lista.data ?? []).filter((e) => e.emite).length;

  return (
    <>
      <Cabecalho titulo={`Emissor de ${nome}`} descricao="Escolha quais empresas emitem e configure a inscrição estadual, o endereço e a série." />
      <AbasMercadoria modelo={modelo} />
      {lista.isLoading && <Esqueleto className="h-64 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data && lista.data.length === 0 && <EstadoVazio icone={Building2} titulo="Nenhuma empresa cadastrada">Cadastre a empresa e o certificado próprio para emitir.</EstadoVazio>}
      {lista.data && lista.data.length > 0 && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <Input className="max-w-xs" placeholder="Nome, apelido ou CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} aria-label="Buscar empresa" />
            <span className="ml-auto text-sm text-texto-2">{emitindo} de {lista.data.length} emitem {nome}</span>
          </div>
          <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie shadow-1">
            <table className="w-full text-sm">
              <thead className="bg-superficie-2 text-left text-xs text-texto-2">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Emite</th>
                  <th className="px-3 py-2.5 font-medium">Empresa</th>
                  <th className="px-3 py-2.5 font-medium">Certificado para emitir</th>
                  <th className="px-3 py-2.5 font-medium">Inscrição estadual</th>
                  <th className="px-3 py-2.5 font-medium">Ambiente</th>
                  <th className="px-3 py-2.5 font-medium">Situação</th>
                  <th className="px-3 py-2.5"><span className="sr-only">Abrir</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((e) => (
                  <tr key={e.id} className="border-t border-borda">
                    <td className="px-3 py-2.5">
                      <input type="checkbox" className="size-4 accent-destaque" checked={e.emite} aria-label={`Emitir ${nome} por ${nomeExibicao(e)}`}
                        onChange={(ev) => ligar.mutate({ id: e.id, emite: ev.target.checked })} />
                    </td>
                    <td className="px-3 py-2.5"><div className="font-medium">{nomeExibicao(e)}</div><div className="text-xs text-texto-2">{mascararCnpj(e.cnpj)}</div></td>
                    <td className="px-3 py-2.5">
                      {e.certificado
                        ? <Selo tom="ok" icone={CheckCircle2}>Válido até {formatarData(e.certificado.validade)}</Selo>
                        : <Selo tom="alerta" icone={ShieldAlert}>Sem certificado próprio</Selo>}
                    </td>
                    <td className="px-3 py-2.5">{e.inscricao_estadual || "—"}</td>
                    <td className="px-3 py-2.5">
                      {!e.emite ? <span className="text-texto-2">—</span>
                        : e.ambiente === "producao" ? <Selo tom="ok" icone={CheckCircle2}>Produção</Selo>
                        : <Selo tom="neutro" icone={FlaskConical}>Homologação</Selo>}
                    </td>
                    <td className="px-3 py-2.5">
                      {!e.emite ? <span className="text-texto-2">—</span>
                        : e.pronta ? <Selo tom="ok" icone={CheckCircle2}>Pronta para emitir</Selo>
                        : <Selo tom="alerta" icone={ShieldAlert}>{e.pendencias[0] || "Com pendência"}</Selo>}
                    </td>
                    <td className="px-3 py-2.5 text-right"><Link className="font-medium text-destaque" to={`${base}/empresas/${e.id}?empresa=${e.id}`}>Abrir</Link></td>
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

export function CadastroMercadoria({ modelo }: { modelo: ModeloMercadoria }) {
  const { id } = useParams();
  const empresaId = Number(id);
  const nome = nomeModelo(modelo);
  const lista = useEmpresasMercadoria(modelo);
  const empresa = lista.data?.find((e) => e.id === empresaId) ?? null;
  return (
    <>
      <Cabecalho titulo={`Emissor de ${nome}`} descricao={empresa ? `Cadastro de ${nomeExibicao(empresa)}.` : "Cadastro da empresa para emitir."} />
      <AbasMercadoria modelo={modelo} />
      {lista.isLoading && <Esqueleto className="h-64 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data && !empresa && <EstadoVazio icone={Building2} titulo="Empresa não encontrada">Escolha a empresa na lista.</EstadoVazio>}
      {empresa && <FormularioCadastro modelo={modelo} empresa={empresa} />}
    </>
  );
}

function FormularioCadastro({ modelo, empresa }: { modelo: ModeloMercadoria; empresa: EmpresaMercadoria }) {
  const atualizar = useAtualizarMercadoria();
  const [form, setForm] = useState({
    inscricao_estadual: empresa.inscricao_estadual ?? "",
    serie: String(empresa.serie),
    p_cred_sn: empresa.p_cred_sn == null ? "" : String(empresa.p_cred_sn),
    cep: empresa.endereco.cep ?? "",
    uf: empresa.endereco.uf ?? "",
    municipio: empresa.endereco.municipio ?? "",
    codigo_municipio: empresa.endereco.codigo_municipio ?? "",
    logradouro: empresa.endereco.logradouro ?? "",
    numero: empresa.endereco.numero ?? "",
    bairro: empresa.endereco.bairro ?? "",
    complemento: empresa.endereco.complemento ?? "",
    ambiente: empresa.ambiente,
  });
  useEffect(() => {
    setForm({
      inscricao_estadual: empresa.inscricao_estadual ?? "",
      serie: String(empresa.serie),
      p_cred_sn: empresa.p_cred_sn == null ? "" : String(empresa.p_cred_sn),
      cep: empresa.endereco.cep ?? "",
      uf: empresa.endereco.uf ?? "",
      municipio: empresa.endereco.municipio ?? "",
      codigo_municipio: empresa.endereco.codigo_municipio ?? "",
      logradouro: empresa.endereco.logradouro ?? "",
      numero: empresa.endereco.numero ?? "",
      bairro: empresa.endereco.bairro ?? "",
      complemento: empresa.endereco.complemento ?? "",
      ambiente: empresa.ambiente,
    });
  }, [empresa]);
  const salvar = useMutation({
    mutationFn: () => api(`${prefixoApi(modelo)}/empresas/${empresa.id}`, {
      method: "PUT",
      body: JSON.stringify({
        inscricao_estadual: form.inscricao_estadual,
        logradouro: form.logradouro, numero: form.numero, complemento: form.complemento || null,
        bairro: form.bairro, cep: form.cep, codigo_municipio: form.codigo_municipio,
        municipio: form.municipio, uf: form.uf,
        ...(modelo === 65 ? { serie_nfce: Number(form.serie) } : { serie_nfe: Number(form.serie) }),
        p_cred_sn: form.p_cred_sn ? Number(form.p_cred_sn) : null,
        emite: true,
        ...(empresa.producao_disponivel ? { ambiente: form.ambiente } : {}),
      }),
    }),
    onSuccess: () => { atualizar(); toast.success("Cadastro salvo."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const set = (campo: keyof typeof form, valor: string) => setForm({ ...form, [campo]: valor });
  const enviar = () => {
    if (form.ambiente === "producao" && empresa.ambiente !== "producao"
      && !confirm(`Em produção as ${nomeModelo(modelo)} desta empresa vão para a SEFAZ com valor fiscal. Confirma?`)) return;
    salvar.mutate();
  };
  return (
    <div className="space-y-4">
    <form className="space-y-4 rounded-2xl border border-borda bg-superficie p-4 shadow-1" onSubmit={(ev) => { ev.preventDefault(); enviar(); }}>
      {empresa.pendencias.length > 0 && <Aviso tom="alerta">{empresa.pendencias.join(" ")}</Aviso>}
      <div className="grid gap-3 sm:grid-cols-3">
        <Campo rotulo="Inscrição estadual" obrigatorio>{(p) => <Input {...p} value={form.inscricao_estadual} onChange={(e) => set("inscricao_estadual", e.target.value)} />}</Campo>
        <Campo rotulo={`Série da ${nomeModelo(modelo)}`}>{(p) => <Input {...p} value={form.serie} onChange={(e) => set("serie", e.target.value)} />}</Campo>
        <Campo rotulo="Próximo número" ajuda="O número anda sozinho a cada emissão.">{(p) => <Input {...p} value={empresa.proximo_numero} readOnly />}</Campo>
        <Campo rotulo="Alíquota de crédito do Simples" ajuda="Obrigatória no CSOSN 101.">{(p) => <Input {...p} value={form.p_cred_sn} onChange={(e) => set("p_cred_sn", e.target.value)} />}</Campo>
        <Campo rotulo="CEP" obrigatorio>{(p) => <Input {...p} inputMode="numeric" value={mascararCep(form.cep)} onChange={(e) => set("cep", apenasDigitos(e.target.value))} />}</Campo>
        <div className="grid grid-cols-4 gap-3 sm:col-span-2">
          <CamposMunicipio codigo={form.codigo_municipio} uf={form.uf} nome={form.municipio} obrigatorio
            classeUf="col-span-1" classeMunicipio="col-span-3"
            aoMudar={(m) => setForm((f) => ({ ...f, codigo_municipio: m.codigo, municipio: m.nome, uf: m.uf }))} />
        </div>
        <Campo rotulo="Bairro" obrigatorio>{(p) => <Input {...p} value={form.bairro} onChange={(e) => set("bairro", e.target.value)} />}</Campo>
        <Campo rotulo="Logradouro" obrigatorio className="sm:col-span-2">{(p) => <Input {...p} value={form.logradouro} onChange={(e) => set("logradouro", e.target.value)} />}</Campo>
        <Campo rotulo="Número" obrigatorio>{(p) => <Input {...p} value={form.numero} onChange={(e) => set("numero", e.target.value)} />}</Campo>
        <Campo rotulo="Complemento">{(p) => <Input {...p} value={form.complemento} onChange={(e) => set("complemento", e.target.value)} />}</Campo>
        <Campo rotulo="Ambiente de emissão" className="sm:col-span-3"
          ajuda={empresa.producao_disponivel
            ? (form.ambiente === "producao" ? "Produção: as notas têm valor fiscal." : "Homologação: notas de teste, sem valor fiscal.")
            : "A produção ainda não está liberada neste servidor."}>
          {(p) => (
            <Select {...p} value={form.ambiente} disabled={!empresa.producao_disponivel} onChange={(e) => set("ambiente", e.target.value)} className="sm:max-w-sm">
              <option value="producao">Produção (com valor fiscal)</option>
              <option value="homologacao">Homologação (teste, sem valor fiscal)</option>
            </Select>
          )}
        </Campo>
      </div>
      <p className="text-sm text-texto-2">O certificado precisa ser o e-CNPJ da própria empresa. Envie-o no cadastro da empresa.</p>
      <Button type="submit" variante="primario" disabled={salvar.isPending}>Salvar cadastro</Button>
    </form>
    {modelo === 55 && <LogoDanfe modelo={modelo} empresa={empresa} />}
    </div>
  );
}

/** Logo opcional no quadro do emitente do DANFE (o manual da NF-e permite). */
function LogoDanfe({ modelo, empresa }: { modelo: ModeloMercadoria; empresa: EmpresaMercadoria }) {
  const atualizar = useAtualizarMercadoria();
  const [versao, setVersao] = useState(0);
  const url = `${prefixoApi(modelo)}/empresas/${empresa.id}/logo`;
  const enviar = useMutation({
    mutationFn: (arquivo: File) => {
      const dados = new FormData();
      dados.append("arquivo", arquivo);
      return apiFormData(url, dados);
    },
    onSuccess: () => { atualizar(); setVersao((v) => v + 1); toast.success("Logo salva. Ela sai nos próximos DANFEs."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const tirar = useMutation({
    mutationFn: () => api(url, { method: "DELETE" }),
    onSuccess: () => { atualizar(); toast.success("Logo retirada."); },
    onError: (e) => toast.error((e as Error).message),
  });
  return (
    <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
      <h2 className="text-base font-bold">Logo no DANFE</h2>
      <p className="mt-1 text-sm text-texto-2">Opcional. Sai no quadro do emitente do DANFE, ao lado do nome. PNG, JPG ou WebP até 2 MB; fundo transparente fica melhor.</p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <div className="flex h-20 w-44 items-center justify-center rounded-xl border border-dashed border-borda-forte bg-superficie-2 p-2">
          {empresa.logo
            ? <img src={`${url}?v=${versao}`} alt={`Logo de ${nomeExibicao(empresa)}`} className="max-h-full max-w-full object-contain" />
            : <span className="text-xs text-texto-2">Sem logo</span>}
        </div>
        <label className="botao inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl border border-borda bg-superficie px-3.5 text-sm font-medium hover:bg-superficie-2 focus-within:ring-2 focus-within:ring-destaque">
          {enviar.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <ImageUp className="size-4" aria-hidden />}
          {empresa.logo ? "Trocar logo" : "Enviar logo"}
          <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" disabled={enviar.isPending}
            onChange={(e) => { const f = e.target.files?.[0]; if (f) enviar.mutate(f); e.target.value = ""; }} />
        </label>
        {empresa.logo && (
          <Button variante="fantasma" disabled={tirar.isPending} onClick={() => tirar.mutate()}><Trash2 /> Tirar logo</Button>
        )}
      </div>
    </section>
  );
}
