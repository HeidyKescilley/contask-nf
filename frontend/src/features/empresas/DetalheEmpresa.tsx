import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Loader2, ReceiptText, Trash2 } from "lucide-react";
import { useState } from "react";
import { CamposMunicipio, semAcento } from "@/features/emissor/CamposMunicipio";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Copiar } from "@/components/Copiar";
import { AcoesBuscaEmpresa } from "@/features/buscas/CentralBuscas";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { SeloAcesso, SeloBusca, SeloCertificado } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input } from "@/components/ui/campos";
import { Dialog, DialogClose, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { PainelIssnet } from "@/features/issnet/Issnet";
import { InterruptorCaptura } from "@/features/entradas/InterruptorCaptura";
import { PainelIcmsEmpresa } from "@/features/entradas/AjustesIcms";
import { ImportarXml } from "@/features/notas/ImportarXml";
import { api, apiForm, type Empresa, type EmpresaCriada } from "@/lib/api";
import { nomeExibicao, useAtualizarEmpresas, useContabilidade } from "@/lib/empresas";
import { formatarData, formatarDataHora, formatarDoc, limparCnpj } from "@/lib/formato";
import { useContaEmpresa } from "@/lib/sessao";
import { CertificadoUpload, type CertificadoEscolhido } from "./CertificadoUpload";
import { EscolhaCertificado, type Modo } from "./NovaEmpresa";
import { LinhaResumo, Painel } from "./Passos";
import { confirmar } from "@/components/confirmar";

export function DetalheEmpresa() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["empresa", Number(id)], queryFn: () => api<Empresa>(`/api/empresas/${id}`) });
  if (q.isLoading) return <Esqueleto className="h-96 w-full" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />;
  return <Detalhe key={q.data!.id} e={q.data!} />;
}

function Detalhe({ e }: { e: Empresa }) {
  const atualizar = useAtualizarEmpresas();
  const contaEmpresa = useContaEmpresa();
  return (
    <div className="max-w-4xl space-y-5">
      <div>
        {contaEmpresa ? (
          <p className="mb-3 text-sm text-texto-2">Minha empresa</p>
        ) : (
          <Link to="/empresas" className="mb-3 inline-flex items-center gap-1.5 text-sm text-texto-2 hover:text-texto">
            <ArrowLeft className="size-4" aria-hidden /> Empresas
          </Link>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-bold tracking-tight">{nomeExibicao(e)}</h1>
          {e.is_contabilidade && !contaEmpresa && <span className="rounded bg-destaque-suave px-1.5 py-0.5 text-xs font-medium text-destaque">Contabilidade</span>}
          {!e.ativa && <span className="rounded bg-superficie-2 px-1.5 py-0.5 text-xs text-texto-2">Inativa</span>}
        </div>
        <div className="mt-1 flex items-center gap-3 text-sm text-texto-2">
          <Copiar texto={e.cnpj} exibir={formatarDoc(e.cnpj)} />
          <span>·</span>
          <span>{e.razao_social}</span>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <SeloAcesso acesso={e.acesso} />
          <SeloCertificado cert={e.certificado} />
          <SeloBusca situacao={e.busca.situacao} pendente={e.busca.job_pendente} />
        </div>
      </div>

      <Painel titulo="Busca de notas">
        <dl>
          <LinhaResumo rotulo="Situação"><SeloBusca situacao={e.busca.situacao} pendente={e.busca.job_pendente} /></LinhaResumo>
          <LinhaResumo rotulo="Última busca">{formatarDataHora(e.busca.ultima_busca_em)}</LinhaResumo>
          <LinhaResumo rotulo="Último NSU"><span className="font-num">{e.busca.ultimo_nsu}</span></LinhaResumo>
          <LinhaResumo rotulo="Notas no sistema"><span className="font-num">{e.total_notas.toLocaleString("pt-BR")}</span></LinhaResumo>
          {e.busca.ultimo_erro && <LinhaResumo rotulo="Último erro"><span className="text-cancelada">{e.busca.ultimo_erro}</span></LinhaResumo>}
        </dl>
        <div className="mt-4"><AcoesBuscaEmpresa empresaId={e.id} ativa={e.ativa} /></div>
      </Painel>

      {e.ativa && <PainelIssnet empresaId={e.id} />}

      <FormDados e={e} aoSalvar={atualizar} />
      <PainelCapturaNfe e={e} />
      {(!e.is_contabilidade || contaEmpresa) && <PainelIcmsEmpresa empresaId={e.id} />}
      <PainelEmissor e={e} aoSalvar={atualizar} />
      {e.is_contabilidade ? <CertContabilidade e={e} aoSalvar={atualizar} /> : <TrocaCertificado e={e} aoSalvar={atualizar} />}
      {!e.is_contabilidade && <ZonaPerigo e={e} aoSalvar={atualizar} />}
    </div>
  );
}

function FormDados({ e, aoSalvar }: { e: Empresa; aoSalvar: () => void }) {
  const [d, setD] = useState({
    razao_social: e.razao_social, nome_fantasia: e.nome_fantasia ?? "", apelido: e.apelido ?? "",
    uf: e.uf ?? "", municipio: e.municipio ?? "", numero: e.numero ?? "",
  });
  const contaEmpresa = useContaEmpresa();
  const comNumero = !e.is_contabilidade && !contaEmpresa;
  const salvar = useMutation({
    mutationFn: () => api<Empresa>(`/api/empresas/${e.id}`, { method: "PATCH", body: JSON.stringify(d) }),
    onSuccess: () => { aoSalvar(); toast.success("Dados salvos."); },
  });
  const mudou = d.razao_social !== e.razao_social || d.nome_fantasia !== (e.nome_fantasia ?? "") ||
    d.apelido !== (e.apelido ?? "") || d.uf !== (e.uf ?? "") || semAcento(d.municipio) !== semAcento(e.municipio ?? "") ||
    d.numero !== (e.numero ?? "");
  const [codMun, setCodMun] = useState("");
  const set = (k: keyof typeof d) => (ev: { target: { value: string } }) => setD({ ...d, [k]: ev.target.value });

  return (
    <Painel titulo="Dados" descricao={e.situacao_cadastral ? `Situação cadastral: ${e.situacao_cadastral}` : undefined}>
      <form onSubmit={(ev) => { ev.preventDefault(); salvar.mutate(); }} className="grid gap-4 sm:grid-cols-2">
        <Campo rotulo="Razão social" obrigatorio className="sm:col-span-2" erro={!d.razao_social.trim() ? "Informe a razão social." : undefined}>
          {(p) => <Input {...p} value={d.razao_social} onChange={set("razao_social")} />}
        </Campo>
        <Campo rotulo="Nome fantasia">{(p) => <Input {...p} value={d.nome_fantasia} onChange={set("nome_fantasia")} />}</Campo>
        <Campo rotulo="Apelido">{(p) => <Input {...p} value={d.apelido} onChange={set("apelido")} />}</Campo>
        {comNumero && (
          <Campo rotulo="Número" ajuda="Código do cliente no escritório: nomeia a pasta das exportações (1001-Nome) e vale no lugar do CNPJ na API e no MCP.">
            {(p) => <Input {...p} value={d.numero} onChange={set("numero")} placeholder="Ex.: 1001" inputMode="numeric" maxLength={20} />}
          </Campo>
        )}
        <div className="grid grid-cols-[110px_1fr] gap-4">
          <CamposMunicipio codigo={codMun} uf={d.uf} nome={d.municipio} classeUf="" classeMunicipio=""
            aoMudar={(m) => { setCodMun(m.codigo); setD((x) => ({ ...x, uf: m.uf, municipio: m.nome || (m.uf === x.uf ? x.municipio : "") })); }} />
        </div>
        <div className="flex items-end justify-end gap-3">
          {salvar.isError && <span className="text-sm text-cancelada">{(salvar.error as Error).message}</span>}
          <Button type="submit" variante="primario" disabled={!mudou || !d.razao_social.trim() || salvar.isPending}>
            {salvar.isPending && <Loader2 className="animate-spin" />} Salvar dados
          </Button>
        </div>
      </form>
    </Painel>
  );
}

function CertContabilidade({ e, aoSalvar }: { e: Empresa; aoSalvar: () => void }) {
  const c = e.certificado;
  const contaEmpresa = useContaEmpresa();
  return (
    <Painel titulo={contaEmpresa ? "Certificado digital da empresa" : "Certificados da contabilidade"}
      descricao={contaEmpresa ? "Usado para emitir as notas e para buscar as que a empresa emitiu e recebeu."
        : "Usados nas buscas e emissões por procuração. Com dois, cada empresa usa o que tem a procuração dela."}>
      {c && (
        <dl>
          {!contaEmpresa && <LinhaResumo rotulo="Principal">{c.tipo}</LinhaResumo>}
          <LinhaResumo rotulo="Titular">{c.titular_nome} <span className="font-num text-texto-2">· {formatarDoc(c.titular_doc)}</span></LinhaResumo>
          {contaEmpresa && <LinhaResumo rotulo="Tipo">{c.tipo}</LinhaResumo>}
          <LinhaResumo rotulo="Validade"><span className="inline-flex flex-wrap items-center gap-2">{formatarData(c.validade)} <SeloCertificado cert={c} /></span></LinhaResumo>
        </dl>
      )}
      <div className="mt-4"><Button asChild><Link to="/contabilidade">Enviar certificado renovado</Link></Button></div>
      {!contaEmpresa && <SegundoCertificado e={e} aoSalvar={aoSalvar} />}
    </Painel>
  );
}

/** Segundo certificado de procurador: em geral o e-CPF do contador, quando parte dos clientes deu a procuração a ele. */
function SegundoCertificado({ e, aoSalvar }: { e: Empresa; aoSalvar: () => void }) {
  const x = e.certificado_extra ?? null;
  const [aberto, setAberto] = useState(false);
  const [cert, setCert] = useState<CertificadoEscolhido | null>(null);
  const salvar = useMutation({
    mutationFn: () => apiForm<EmpresaCriada>("/api/contabilidade/certificado-extra", { arquivo: cert!.arquivo, senha: cert!.senha }, "PUT"),
    onSuccess: (r) => {
      aoSalvar();
      toast.success("Segundo certificado salvo. Cada busca agora testa os dois.");
      r.avisos.forEach((a) => toast.info(a));
      setAberto(false);
      setCert(null);
    },
  });
  const remover = useMutation({
    mutationFn: () => api<Empresa>("/api/contabilidade/certificado-extra", { method: "DELETE" }),
    onSuccess: () => { aoSalvar(); toast.success("Segundo certificado removido. As empresas voltam a usar o principal."); },
    onError: (err) => toast.error((err as Error).message),
  });
  return (
    <div className="mt-5 border-t border-borda pt-4">
      <h3 className="text-sm font-bold">Segundo certificado</h3>
      <p className="mt-0.5 text-sm text-texto-2">
        Para quando parte dos clientes deu a procuração ao e-CPF do contador e parte ao e-CNPJ do escritório.
        A busca testa os dois e fica com o que tem a procuração de cada empresa.
      </p>
      {x && !aberto && (
        <dl className="mt-3">
          <LinhaResumo rotulo="Titular">{x.titular_nome} <span className="font-num text-texto-2">· {formatarDoc(x.titular_doc)}</span></LinhaResumo>
          <LinhaResumo rotulo="Tipo">{x.tipo}</LinhaResumo>
          <LinhaResumo rotulo="Validade"><span className="inline-flex flex-wrap items-center gap-2">{formatarData(x.validade)} <SeloCertificado cert={x} /></span></LinhaResumo>
        </dl>
      )}
      {!aberto ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => setAberto(true)}>{x ? "Trocar o segundo certificado" : "Adicionar segundo certificado"}</Button>
          {x && (
            <Button variante="fantasma" disabled={remover.isPending}
              onClick={() => { void confirmar({ titulo: `Remover o certificado de ${x.titular_nome}?`, mensagem: "As empresas que usam este certificado voltam para o principal.", acao: "Remover", perigo: true }).then((sim) => sim && remover.mutate()); }}>
              {remover.isPending ? <Loader2 className="animate-spin" /> : <Trash2 />} Remover
            </Button>
          )}
        </div>
      ) : (
        <div className="mt-3 space-y-3">
          <CertificadoUpload valor={cert} onChange={setCert} />
          {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
          <div className="flex justify-end gap-2">
            <Button variante="fantasma" onClick={() => { setAberto(false); setCert(null); salvar.reset(); }}>Cancelar</Button>
            <Button variante="primario" disabled={!cert || cert.info.situacao === "vencido" || salvar.isPending} onClick={() => salvar.mutate()}>
              {salvar.isPending && <Loader2 className="animate-spin" />} Salvar segundo certificado
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function TrocaCertificado({ e, aoSalvar }: { e: Empresa; aoSalvar: () => void }) {
  const { data: contab } = useContabilidade();
  const [aberto, setAberto] = useState(false);
  const [modo, setModo] = useState<Modo>(e.modo_certificado);
  const [cert, setCert] = useState<CertificadoEscolhido | null>(null);
  const salvar = useMutation({
    mutationFn: () => apiForm<EmpresaCriada>(`/api/empresas/${e.id}/certificado`,
      { modo_certificado: modo, ...(modo === "proprio" && cert ? { arquivo: cert.arquivo, senha: cert.senha } : {}) }, "PUT"),
    onSuccess: (r) => {
      aoSalvar();
      toast.success("Certificado atualizado.");
      r.avisos.forEach((a) => toast.warning(a));
      setAberto(false);
      setCert(null);
    },
  });
  const pode = modo === "contabilidade" ? modo !== e.modo_certificado : !!cert && cert.info.situacao !== "vencido";

  return (
    <Painel titulo="Certificado usado na busca">
      <dl>
        <LinhaResumo rotulo="Origem">{e.modo_certificado === "contabilidade" ? "Da contabilidade (procuração)" : "Próprio da empresa"}</LinhaResumo>
        {e.certificado && (
          <LinhaResumo rotulo="Titular">
            <span className="inline-flex flex-wrap items-center gap-2">
              {e.certificado.titular_nome} <span className="font-num text-texto-2">{formatarDoc(e.certificado.titular_doc)}</span>
              <SeloCertificado cert={e.certificado} />
            </span>
          </LinhaResumo>
        )}
        {e.modo_certificado === "contabilidade" && contab?.certificado_extra && (
          <LinhaResumo rotulo="Procuração">
            {e.procuracao_confirmada ? "Confirmada neste certificado na última busca (padrão da empresa)"
              : "A confirmar na próxima busca: a contabilidade tem dois certificados e a busca testa os dois"}
          </LinhaResumo>
        )}
      </dl>
      {!aberto ? (
        <div className="mt-4"><Button onClick={() => setAberto(true)}>Trocar certificado</Button></div>
      ) : (
        <div className="mt-4 space-y-4">
          <EscolhaCertificado contab={contab ?? null} cnpj={e.cnpj} modo={modo} setModo={setModo} cert={cert} setCert={setCert} />
          {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
          <div className="flex justify-end gap-2">
            <Button variante="fantasma" onClick={() => { setAberto(false); setModo(e.modo_certificado); setCert(null); }}>Cancelar</Button>
            <Button variante="primario" disabled={!pode || salvar.isPending} onClick={() => salvar.mutate()}>
              {salvar.isPending && <Loader2 className="animate-spin" />} Salvar certificado
            </Button>
          </div>
        </div>
      )}
    </Painel>
  );
}

function PainelCapturaNfe({ e }: { e: Empresa }) {
  return (
    <Painel titulo="NF-e de entrada">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1 space-y-1">
          <p className="text-sm font-medium">Capturar as NF-e de entrada pela SEFAZ</p>
          <p className="text-sm text-texto-2">
            Só as empresas com a captura ligada são consultadas. Ao ligar, o Contask registra a Ciência da Operação em cada
            NF-e nova para baixar o XML completo. Se outro sistema já captura as NF-e desta empresa, deixe ligado em um só.
          </p>
          {!e.captura_nfe_disponivel && (
            <p className="text-sm text-cancelada">Precisa do certificado e-CNPJ da própria empresa (a SEFAZ não aceita procuração).</p>
          )}
          {e.captura_nfe && (
            <Link to={`/entradas?empresa=${e.id}`} className="inline-block text-sm font-medium text-destaque hover:underline">Ver as NF-e de entrada</Link>
          )}
        </div>
        <InterruptorCaptura e={e} comRotulo />
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-borda pt-4">
        <p className="min-w-0 flex-1 text-sm text-texto-2">
          NF-e anteriores à captura: envie os XMLs (soltos, ZIP ou RAR). Elas ficam marcadas como importadas e entram nas exportações com as demais.
        </p>
        <ImportarXml />
      </div>
    </Painel>
  );
}

function PainelEmissor({ e, aoSalvar }: { e: Empresa; aoSalvar: () => void }) {
  const qc = useQueryClient();
  const alternar = useMutation({
    mutationFn: () => api<Empresa>(`/api/empresas/${e.id}`, { method: "PATCH", body: JSON.stringify({ emite_nfse: !e.emite_nfse }) }),
    onSuccess: (r) => {
      aoSalvar();
      qc.invalidateQueries({ queryKey: ["emissor"] });
      toast.success(r.emite_nfse ? "A empresa agora emite NFS-e pelo Contask." : "A empresa não emite mais pelo Contask.");
    },
    onError: (err) => toast.error((err as Error).message),
  });
  return (
    <Painel titulo="Emissor de NFS-e">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <label className="flex cursor-pointer items-start gap-3">
          <input type="checkbox" className="mt-0.5 size-4 cursor-pointer accent-destaque" checked={e.emite_nfse}
            disabled={alternar.isPending} onChange={() => alternar.mutate()} />
          <span>
            <span className="block text-sm font-medium">Emite NFS-e pelo Contask</span>
            <span className="block text-sm text-texto-2">Emite com o próprio certificado A1 ou, por procuração, com o da contabilidade.</span>
          </span>
        </label>
        {e.emite_nfse && <Button asChild><Link to={`/emissor/empresas/${e.id}`}><ReceiptText /> Serviços e dados do prestador</Link></Button>}
      </div>
    </Painel>
  );
}

function ZonaPerigo({ e, aoSalvar }: { e: Empresa; aoSalvar: () => void }) {
  const [confirmacao, setConfirmacao] = useState("");
  const navegar = useNavigate();
  const alternar = useMutation({
    mutationFn: () => api<Empresa>(`/api/empresas/${e.id}`, { method: "PATCH", body: JSON.stringify({ ativa: !e.ativa }) }),
    onSuccess: (r) => { aoSalvar(); toast.success(r.ativa ? "Empresa reativada." : "Empresa desativada: ela sai das buscas automáticas."); },
  });
  const excluir = useMutation({
    mutationFn: () => api<void>(`/api/empresas/${e.id}?confirmacao=${encodeURIComponent(confirmacao)}`, { method: "DELETE" }),
    onSuccess: () => { aoSalvar(); toast.success("Empresa excluída."); navegar("/empresas", { replace: true }); },
  });
  const confere = limparCnpj(confirmacao) === e.cnpj;

  return (
    <Painel titulo="Ações">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borda pb-4">
        <div className="text-sm">
          <div className="font-medium">{e.ativa ? "Desativar empresa" : "Reativar empresa"}</div>
          <div className="text-texto-2">{e.ativa ? "Para de buscar notas automaticamente. Nada é apagado." : "Volta a entrar nas buscas automáticas."}</div>
        </div>
        <Button onClick={() => alternar.mutate()} disabled={alternar.isPending}>{e.ativa ? "Desativar" : "Reativar"}</Button>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 pt-4">
        <div className="text-sm">
          <div className="font-medium text-cancelada">Excluir empresa</div>
          <div className="text-texto-2">Apaga a empresa, as notas e os arquivos dela neste computador. Os XMLs podem ser baixados de novo do ADN.</div>
        </div>
        <Dialog onOpenChange={() => { setConfirmacao(""); excluir.reset(); }}>
          <DialogTrigger asChild>
            <Button className="border-cancelada/40 text-cancelada hover:bg-cancelada-suave"><Trash2 /> Excluir</Button>
          </DialogTrigger>
          <DialogContent titulo="Excluir empresa" descricao={<>Para confirmar, digite o CNPJ de <strong>{e.razao_social}</strong>: <span className="font-num">{formatarDoc(e.cnpj)}</span></>}>
            <form onSubmit={(ev) => { ev.preventDefault(); if (confere) excluir.mutate(); }} className="space-y-4">
              <Campo rotulo="CNPJ">{(p) => <Input {...p} value={confirmacao} onChange={(ev) => setConfirmacao(ev.target.value)} className="font-num" autoFocus autoComplete="off" />}</Campo>
              {excluir.isError && <Aviso tom="erro">{(excluir.error as Error).message}</Aviso>}
              <div className="flex justify-end gap-2">
                <DialogClose asChild><Button type="button" variante="fantasma">Cancelar</Button></DialogClose>
                <Button type="submit" disabled={!confere || excluir.isPending} className="border-transparent bg-cancelada text-destaque-texto hover:bg-cancelada/90">
                  {excluir.isPending && <Loader2 className="animate-spin" />} Excluir definitivamente
                </Button>
              </div>
            </form>
          </DialogContent>
        </Dialog>
      </div>
    </Painel>
  );
}
