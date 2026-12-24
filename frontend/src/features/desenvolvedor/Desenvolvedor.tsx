import { VoltarConfiguracoes } from "@/features/configuracoes/Configuracoes";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, BookOpen, Check, CircleAlert, CircleCheck, Code2, ExternalLink, FlaskConical, KeyRound, Loader2, Mail,
  Plus, RefreshCw, Rocket, Save, Send, Settings2, ShieldAlert, ShieldCheck, ShieldOff, ShieldX, type LucideIcon,
} from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { Copiar } from "@/components/Copiar";
import { AbasNav } from "@/components/ui/abas";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api, apiForm } from "@/lib/api";
import { CertificadoUpload, type CertificadoEscolhido } from "@/features/empresas/CertificadoUpload";
import {
  type AmbienteChave, type ChaveApi, type EmpresaApi, mesBr, useChaves, useEmpresasApi, useRequisicoes,
} from "@/lib/desenvolvedor";
import { useServicos } from "@/lib/emissor";
import { formatarData, formatarDataHora, formatarDoc } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { AcoesDocumentacao, DocumentacaoApi } from "./Documentacao";
import { URL_BASE } from "./conteudoApi";

const ABAS = [
  { rota: "/desenvolvedor", rotulo: "Início" },
  { rota: "/desenvolvedor/chaves", rotulo: "Chaves de API" },
  { rota: "/desenvolvedor/certificado", rotulo: "Certificado digital" },
  { rota: "/desenvolvedor/padroes", rotulo: "Padrões da API" },
  { rota: "/desenvolvedor/envio-mensal", rotulo: "Envio mensal dos XMLs" },
  { rota: "/desenvolvedor/registro", rotulo: "Registro de chamadas" },
  { rota: "/desenvolvedor/documentacao", rotulo: "Documentação" },
];

function Abas() {
  const { pathname } = useLocation();
  return <AbasNav rotulo="Seções do desenvolvedor" itens={ABAS.map((a) => ({ chave: a.rota, para: a.rota, rotulo: a.rotulo, ativa: pathname === a.rota }))} />;
}

function Pagina({ titulo, descricao, acoes, children }: { titulo: string; descricao: string; acoes?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-6xl">
      <VoltarConfiguracoes />
      <Cabecalho titulo={titulo} descricao={descricao} acoes={acoes} />
      <Abas />
      {children}
    </div>
  );
}

function SeloAmbiente({ ambiente }: { ambiente: AmbienteChave }) {
  return ambiente === "producao"
    ? <Selo tom="ok" icone={Rocket}>Produção</Selo>
    : <Selo tom="alerta" icone={FlaskConical}>Homologação</Selo>;
}

function Cartao({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cn("rounded-2xl border border-borda bg-superficie p-4 sm:p-5", className)}>{children}</section>;
}

function SemEmpresas() {
  return (
    <EstadoVazio icone={Settings2} titulo="Nenhuma empresa emite NFS-e ainda"
      acao={<Button variante="primario" asChild><Link to="/emissor/empresas">Configurar o emissor</Link></Button>}>
      Marque a empresa para emitir NFS-e e cadastre o serviço dela no Emissor. Depois, volte aqui para configurar a API.
    </EstadoVazio>
  );
}

// ---------------------------------------------------------------------------
// Início
// ---------------------------------------------------------------------------

function Passo({ feito, titulo, children, acao }: { feito: boolean; titulo: string; children: ReactNode; acao?: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className={cn("mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full border text-xs",
        feito ? "border-autorizada bg-autorizada-suave text-autorizada" : "border-borda-forte text-texto-2")}>
        {feito ? <Check className="size-3.5" aria-label="Feito" /> : null}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">{titulo}</p>
        <p className="mt-0.5 text-sm text-texto-2">{children}</p>
        {acao && <div className="mt-2">{acao}</div>}
      </div>
    </li>
  );
}

export function InicioDesenvolvedor() {
  const chaves = useChaves();
  const empresas = useEmpresasApi();
  const reqs = useRequisicoes();
  const carregando = chaves.isLoading || empresas.isLoading || reqs.isLoading;
  const erro = chaves.error || empresas.error || reqs.error;
  const temChave = !!chaves.data?.some((c) => !c.revogada_em);
  const temPadrao = !!empresas.data?.some((e) => e.padroes.servico_id);
  const temCert = !!empresas.data?.length && empresas.data.every((e) => e.certificado && e.certificado.situacao !== "vencido");
  const temChamada = !!reqs.data?.some((r) => r.status < 400);
  const temEnvio = !!empresas.data?.some((e) => e.envio_mensal.ativo);
  return (
    <Pagina titulo="Desenvolvedor" descricao="Integre o seu sistema ao Contask NF: emissão de NFS-e, PDF e XML pela API.">
      {carregando && <Esqueleto className="h-72 w-full" />}
      {erro && <EstadoErro mensagem={(erro as Error).message} tentarDeNovo={() => { chaves.refetch(); empresas.refetch(); reqs.refetch(); }} />}
      {!carregando && !erro && (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <Cartao>
            <h2 className="text-[15px] font-bold">Primeiros passos</h2>
            <ol className="mt-4 space-y-4">
              <Passo feito={temChave} titulo="Crie uma chave de API"
                acao={!temChave && <Button tamanho="pequeno" variante="primario" asChild><Link to="/desenvolvedor/chaves"><KeyRound /> Criar chave</Link></Button>}>
                Comece por uma chave de homologação: as notas de teste não têm valor fiscal.
              </Passo>
              <Passo feito={temCert} titulo="Envie o certificado da empresa"
                acao={!temCert && <Button tamanho="pequeno" asChild><Link to="/desenvolvedor/certificado">Enviar certificado</Link></Button>}>
                A API assina as notas com o e-CNPJ A1 da própria empresa ou, se ela deu procuração, com o certificado da contabilidade.
              </Passo>
              <Passo feito={temPadrao} titulo="Escolha o serviço padrão"
                acao={!temPadrao && <Button tamanho="pequeno" asChild><Link to="/desenvolvedor/padroes">Configurar padrões</Link></Button>}>
                Com ele, o seu sistema manda só o tomador e o valor. Os códigos e a descrição vêm da plataforma.
              </Passo>
              <Passo feito={temChamada} titulo="Faça a primeira chamada"
                acao={!temChamada && <Button tamanho="pequeno" asChild><Link to="/desenvolvedor/documentacao#inicio-rapido">Ver o início rápido</Link></Button>}>
                Teste com GET /conta e emita com POST /nfse. As chamadas aparecem no Registro de chamadas.
              </Passo>
              <Passo feito={temEnvio} titulo="Mande os XMLs para o contador (opcional)"
                acao={!temEnvio && <Button tamanho="pequeno" asChild><Link to="/desenvolvedor/envio-mensal"><Mail /> Configurar o envio</Link></Button>}>
                No dia 1º de cada mês, os XMLs do mês anterior vão por e-mail, sozinhos.
              </Passo>
            </ol>
          </Cartao>
          <div className="space-y-4">
            <Cartao>
              <h2 className="text-[15px] font-bold">Endereço da API</h2>
              <Copiar texto={URL_BASE} className="mt-2 break-all text-left" />
              <p className="mt-3 text-sm text-texto-2">Autenticação pelo cabeçalho <code className="font-mono text-[12.5px]">Authorization: Bearer &lt;chave&gt;</code>.</p>
            </Cartao>
            <Cartao>
              <h2 className="text-[15px] font-bold">Documentação</h2>
              <p className="mt-1 text-sm text-texto-2">Completa, com exemplos em JavaScript, Python e PHP. O endereço público pode ser enviado ao time do seu sistema.</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button tamanho="pequeno" asChild><Link to="/desenvolvedor/documentacao"><BookOpen /> Abrir</Link></Button>
                <Button tamanho="pequeno" variante="fantasma" asChild>
                  <a href="/desenvolvedores" target="_blank" rel="noreferrer"><ExternalLink /> Página pública</a>
                </Button>
              </div>
            </Cartao>
          </div>
        </div>
      )}
    </Pagina>
  );
}

// ---------------------------------------------------------------------------
// Chaves
// ---------------------------------------------------------------------------

function NovaChave({ aberto, fechar, empresas }: { aberto: boolean; fechar: () => void; empresas: EmpresaApi[] }) {
  const qc = useQueryClient();
  const [nome, setNome] = useState("");
  const [ambiente, setAmbiente] = useState<AmbienteChave>("homologacao");
  const [empresa, setEmpresa] = useState("");
  const [criada, setCriada] = useState<ChaveApi | null>(null);
  const criar = useMutation({
    mutationFn: () => api<ChaveApi>("/api/desenvolvedor/chaves", {
      method: "POST", body: JSON.stringify({ nome, ambiente, empresa_id: empresa ? Number(empresa) : null }),
    }),
    onSuccess: (c) => { setCriada(c); qc.invalidateQueries({ queryKey: ["dev", "chaves"] }); },
  });
  const sair = () => { setNome(""); setAmbiente("homologacao"); setEmpresa(""); setCriada(null); criar.reset(); fechar(); };
  const enviar = (ev: FormEvent) => { ev.preventDefault(); criar.mutate(); };
  return (
    <Dialog open={aberto} onOpenChange={(v) => !v && !criar.isPending && sair()}>
      <DialogContent titulo={criada ? "Chave criada" : "Nova chave de API"}
        descricao={criada ? "Copie e guarde agora: por segurança, a chave não aparece de novo." : "A chave dá acesso à emissão de notas. Guarde no servidor do seu sistema, nunca no navegador."}>
        {criada ? (
          <div className="space-y-4">
            <div className="rounded-xl border border-borda bg-superficie-2 p-3">
              <code className="block break-all font-mono text-[13px]">{criada.chave}</code>
            </div>
            <Aviso tom="alerta">Quem tiver esta chave consegue emitir notas em nome da empresa. Se ela vazar, revogue na lista.</Aviso>
            <div className="flex justify-end gap-2">
              <Button variante="secundario" onClick={() => navigator.clipboard?.writeText(criada.chave ?? "").then(() => toast.success("Chave copiada."))}>Copiar</Button>
              <Button variante="primario" onClick={sair}>Já guardei</Button>
            </div>
          </div>
        ) : (
          <form className="space-y-4" onSubmit={enviar}>
            <Campo rotulo="Nome" obrigatorio ajuda="Para reconhecer a chave na lista (ex.: Sistema de vendas).">
              {(p) => <Input {...p} value={nome} onChange={(e) => setNome(e.target.value)} maxLength={80} autoFocus required />}
            </Campo>
            <Campo rotulo="Ambiente" ajuda={ambiente === "homologacao"
              ? "Notas na produção restrita da Sefin, sem valor fiscal. Para testar a integração."
              : "Notas no ambiente escolhido para a empresa (em geral, produção, com valor fiscal)."}>
              {(p) => (
                <Select {...p} value={ambiente} onChange={(e) => setAmbiente(e.target.value as AmbienteChave)}>
                  <option value="homologacao">Homologação (testes)</option>
                  <option value="producao">Produção</option>
                </Select>
              )}
            </Campo>
            <Campo rotulo="Empresa" ajuda="Presa a uma empresa, a chave só emite por ela e as chamadas não precisam informar o CNPJ.">
              {(p) => (
                <Select {...p} value={empresa} onChange={(e) => setEmpresa(e.target.value)}>
                  <option value="">Todas as empresas emissoras</option>
                  {empresas.map((e) => <option key={e.id} value={e.id}>{e.nome} ({formatarDoc(e.cnpj)})</option>)}
                </Select>
              )}
            </Campo>
            {criar.isError && <Aviso tom="erro">{(criar.error as Error).message}</Aviso>}
            <div className="flex justify-end gap-2">
              <Button type="button" variante="fantasma" onClick={sair} disabled={criar.isPending}>Cancelar</Button>
              <Button type="submit" variante="primario" disabled={criar.isPending || !nome.trim()}>
                {criar.isPending ? <Loader2 className="animate-spin" /> : <KeyRound />} Criar chave
              </Button>
            </div>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Revogar({ chave, fechar }: { chave: ChaveApi | null; fechar: () => void }) {
  const qc = useQueryClient();
  const revogar = useMutation({
    mutationFn: () => api<ChaveApi>(`/api/desenvolvedor/chaves/${chave!.id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["dev", "chaves"] }); toast.success("Chave revogada."); fechar(); },
  });
  return (
    <Dialog open={!!chave} onOpenChange={(v) => !v && !revogar.isPending && (revogar.reset(), fechar())}>
      <DialogContent titulo="Revogar a chave?" descricao={<>A chave <strong>{chave?.nome}</strong> ({chave?.prefixo}…) para de funcionar na hora. O sistema que usa esta chave não vai conseguir emitir até receber uma chave nova.</>}>
        {revogar.isError && <div className="mb-4"><Aviso tom="erro">{(revogar.error as Error).message}</Aviso></div>}
        <div className="flex justify-end gap-2">
          <Button variante="fantasma" onClick={fechar} disabled={revogar.isPending}>Cancelar</Button>
          <Button variante="primario" className="bg-cancelada hover:bg-cancelada/90" onClick={() => revogar.mutate()} disabled={revogar.isPending}>
            {revogar.isPending ? <Loader2 className="animate-spin" /> : <ShieldOff />} Revogar
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function ChavesApi() {
  const chaves = useChaves();
  const empresas = useEmpresasApi();
  const [nova, setNova] = useState(false);
  const [revogar, setRevogar] = useState<ChaveApi | null>(null);
  const ativas = chaves.data?.filter((c) => !c.revogada_em) ?? [];
  const revogadas = chaves.data?.filter((c) => c.revogada_em) ?? [];
  return (
    <Pagina titulo="Desenvolvedor" descricao="Chaves que o seu sistema usa para chamar a API."
      acoes={<Button variante="primario" onClick={() => setNova(true)} disabled={!empresas.data}><Plus /> Nova chave</Button>}>
      {(chaves.isLoading || empresas.isLoading) && <Esqueleto className="h-48 w-full" />}
      {chaves.isError && <EstadoErro mensagem={(chaves.error as Error).message} tentarDeNovo={() => chaves.refetch()} />}
      {chaves.data && chaves.data.length === 0 && (
        <EstadoVazio icone={KeyRound} titulo="Nenhuma chave ainda" acao={<Button variante="primario" onClick={() => setNova(true)}><Plus /> Criar a primeira chave</Button>}>
          Crie uma chave de homologação para testar a integração sem valor fiscal. Depois, uma de produção.
        </EstadoVazio>
      )}
      {chaves.data && chaves.data.length > 0 && (
        <div className="space-y-3">
          {[...ativas, ...revogadas].map((c) => (
            <Cartao key={c.id} className={cn("flex flex-col gap-3 sm:flex-row sm:items-center", c.revogada_em && "opacity-60")}>
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{c.nome}</span>
                  <SeloAmbiente ambiente={c.ambiente} />
                  {c.revogada_em && <Selo tom="erro" icone={ShieldOff}>Revogada em {formatarData(c.revogada_em)}</Selo>}
                </div>
                <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-texto-2">
                  <code className="font-mono">{c.prefixo}…</code>
                  <span>{c.empresa ? `Só ${c.empresa.nome}` : "Todas as empresas"}</span>
                  <span>Criada em {formatarData(c.criado_em)}{c.criado_por ? ` por ${c.criado_por}` : ""}</span>
                  <span>{c.ultimo_uso_em ? `Último uso ${formatarDataHora(c.ultimo_uso_em)}` : "Nunca usada"}</span>
                </div>
              </div>
              {!c.revogada_em && (
                <Button variante="fantasma" tamanho="pequeno" className="self-start sm:self-center" onClick={() => setRevogar(c)}><ShieldOff /> Revogar</Button>
              )}
            </Cartao>
          ))}
        </div>
      )}
      <NovaChave aberto={nova} fechar={() => setNova(false)} empresas={empresas.data ?? []} />
      <Revogar chave={revogar} fechar={() => setRevogar(null)} />
    </Pagina>
  );
}

// ---------------------------------------------------------------------------
// Certificado digital (o da própria empresa ou, por procuração, o da contabilidade)
// ---------------------------------------------------------------------------

function CertificadoEmpresa({ e }: { e: EmpresaApi }) {
  const qc = useQueryClient();
  const [trocar, setTrocar] = useState(false);
  const [cert, setCert] = useState<CertificadoEscolhido | null>(null);
  const salvar = useMutation({
    mutationFn: () => apiForm(`/api/desenvolvedor/empresas/${e.id}/certificado`, { arquivo: cert!.arquivo, senha: cert!.senha }, "PUT"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["dev", "empresas"] });
      qc.invalidateQueries({ queryKey: ["emissor"] });
      toast.success("Certificado salvo. A API já emite com ele.");
      setCert(null);
      setTrocar(false);
    },
  });
  const c = e.certificado;
  const outraRaiz = !!cert && (cert.info.tipo !== "e-CNPJ" || cert.info.titular_doc.replace(/\D/g, "").slice(0, 8) !== e.cnpj.slice(0, 8));
  return (
    <Cartao>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[15px] font-bold">{e.nome}</h2>
          <p className="text-xs text-texto-2">{formatarDoc(e.cnpj)}</p>
        </div>
        {!c ? <Selo tom="erro" icone={ShieldX}>Sem certificado</Selo>
          : c.situacao === "vencido" ? <Selo tom="erro" icone={ShieldX}>Vencido em {formatarData(c.validade)}</Selo>
          : c.situacao === "ok" ? <Selo tom="ok" icone={ShieldCheck}>Válido até {formatarData(c.validade)}</Selo>
          : <Selo tom="alerta" icone={ShieldAlert}>Vence em {formatarData(c.validade)}</Selo>}
      </div>
      {c?.procuracao ? (
        <p className="text-sm text-texto-2">Por procuração: as notas da API são assinadas com o certificado da contabilidade, <span className="text-texto">{c.titular_nome}</span> ({formatarDoc(c.titular_doc)}). Na homologação a Sefin não aceita procuração; para testar lá, envie o e-CNPJ da própria empresa.</p>
      ) : c ? (
        <p className="text-sm text-texto-2">e-CNPJ de <span className="text-texto">{c.titular_nome}</span> ({formatarDoc(c.titular_doc)}). As notas da API são assinadas com ele.</p>
      ) : (
        <Aviso tom="alerta">Envie o e-CNPJ A1 da empresa (arquivo .pfx ou .p12 e a senha) ou cadastre o certificado da contabilidade, se a empresa deu procuração a ela.</Aviso>
      )}
      {(!c || c.procuracao || trocar) ? (
        <div className="mt-4 space-y-3">
          <CertificadoUpload cnpjEmpresa={e.cnpj} valor={cert} onChange={setCert} />
          {outraRaiz && <Aviso tom="erro">Este certificado não é o e-CNPJ desta empresa. O da contabilidade vale por procuração e fica no cadastro da contabilidade, em Empresas.</Aviso>}
          {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
          <div className="flex justify-end gap-2">
            {c && !c.procuracao && <Button variante="fantasma" onClick={() => { setTrocar(false); setCert(null); salvar.reset(); }} disabled={salvar.isPending}>Cancelar</Button>}
            <Button variante="primario" onClick={() => salvar.mutate()}
              disabled={!cert || outraRaiz || cert.info.situacao === "vencido" || salvar.isPending}>
              {salvar.isPending ? <Loader2 className="animate-spin" /> : <Save />} Salvar certificado
            </Button>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex justify-end">
          <Button tamanho="pequeno" onClick={() => setTrocar(true)}><RefreshCw /> Trocar certificado</Button>
        </div>
      )}
    </Cartao>
  );
}

export function CertificadoApi() {
  const empresas = useEmpresasApi();
  return (
    <Pagina titulo="Desenvolvedor" descricao="A API assina as notas com o certificado A1 da própria empresa ou, por procuração, com o da contabilidade.">
      <div className="mb-4"><Aviso tom="info">O certificado fica cifrado no Contask e só é usado para assinar as notas e consultar as notas da empresa. A senha não aparece em lugar nenhum.</Aviso></div>
      {empresas.isLoading && <Esqueleto className="h-56 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {empresas.data && empresas.data.length === 0 && <SemEmpresas />}
      {empresas.data && empresas.data.length > 0 && (
        <div className="grid gap-4 xl:grid-cols-2">{empresas.data.map((e) => <CertificadoEmpresa key={e.id} e={e} />)}</div>
      )}
    </Pagina>
  );
}

// ---------------------------------------------------------------------------
// Padrões
// ---------------------------------------------------------------------------

function PadroesEmpresa({ e }: { e: EmpresaApi }) {
  const qc = useQueryClient();
  const servicos = useServicos(e.id);
  const [usar, setUsar] = useState(!!e.padroes.servico_id);
  const [servico, setServico] = useState(e.padroes.servico_id ? String(e.padroes.servico_id) : "");
  const [email, setEmail] = useState(e.padroes.enviar_email);
  useEffect(() => {
    setUsar(!!e.padroes.servico_id);
    setServico(e.padroes.servico_id ? String(e.padroes.servico_id) : "");
    setEmail(e.padroes.enviar_email);
  }, [e.padroes.servico_id, e.padroes.enviar_email]);
  const ativos = servicos.data?.filter((s) => s.ativo) ?? [];
  useEffect(() => { if (usar && !servico && ativos.length === 1) setServico(String(ativos[0].id)); }, [usar, servico, ativos]);
  const salvar = useMutation({
    mutationFn: () => api(`/api/desenvolvedor/empresas/${e.id}/padroes`, {
      method: "PUT", body: JSON.stringify({ servico_id: usar && servico ? Number(servico) : null, enviar_email: email }),
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["dev", "empresas"] }); toast.success("Padrões salvos."); },
  });
  const mudou = (usar && servico ? Number(servico) : null) !== e.padroes.servico_id || email !== e.padroes.enviar_email;
  const escolhido = ativos.find((s) => String(s.id) === servico);
  return (
    <Cartao>
      <div className="mb-4">
        <h2 className="text-[15px] font-bold">{e.nome}</h2>
        <p className="text-xs text-texto-2">{formatarDoc(e.cnpj)}</p>
      </div>
      {servicos.isLoading && <Esqueleto className="h-24 w-full" />}
      {servicos.isError && <EstadoErro mensagem={(servicos.error as Error).message} tentarDeNovo={() => servicos.refetch()} />}
      {servicos.data && (
        <form className="space-y-4" onSubmit={(ev) => { ev.preventDefault(); salvar.mutate(); }}>
          {ativos.length === 0 ? (
            <Aviso tom="info">
              Esta empresa ainda não tem serviço cadastrado. <Link to={`/emissor/empresas/${e.id}?empresa=${e.id}`} className="font-medium text-destaque hover:underline">Cadastre o serviço</Link> para usar como padrão.
            </Aviso>
          ) : (
            <div className="space-y-3">
              <label className="flex cursor-pointer items-start gap-2.5 text-sm">
                <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={usar} onChange={(ev) => setUsar(ev.target.checked)} />
                <span>
                  <span className="font-medium">Sempre usar este serviço nas chamadas da API</span>
                  <span className="block text-texto-2">Quando a requisição não informar o serviço, a nota sai com a descrição e os códigos dele.</span>
                </span>
              </label>
              {usar && (
                <Campo rotulo="Serviço padrão" obrigatorio>
                  {(p) => (
                    <Select {...p} value={servico} onChange={(ev) => setServico(ev.target.value)} required>
                      <option value="">Escolha o serviço</option>
                      {ativos.map((s) => <option key={s.id} value={s.id}>{s.descricao.slice(0, 90)} ({s.ctribnac_formatado})</option>)}
                    </Select>
                  )}
                </Campo>
              )}
              {usar && escolhido && (
                <dl className="grid gap-x-4 gap-y-1 rounded-xl bg-superficie-2 p-3 text-xs sm:grid-cols-[auto_1fr]">
                  <dt className="text-texto-2">Tributação nacional</dt><dd>{escolhido.ctribnac_formatado} · {escolhido.ctribnac_descricao ?? ""}</dd>
                  <dt className="text-texto-2">NBS</dt><dd>{escolhido.cnbs_formatado}</dd>
                  {escolhido.ctribmun && <><dt className="text-texto-2">Código municipal</dt><dd>{escolhido.ctribmun}</dd></>}
                  <dt className="text-texto-2">id para a API</dt><dd><code className="font-mono">servico_id: {escolhido.id}</code></dd>
                </dl>
              )}
            </div>
          )}
          <label className="flex cursor-pointer items-start gap-2.5 text-sm">
            <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={email} onChange={(ev) => setEmail(ev.target.checked)} />
            <span>
              <span className="font-medium">Enviar a nota ao e-mail do tomador assim que for autorizada</span>
              <span className="block text-texto-2">Vai o PDF e o XML. A requisição pode ligar ou desligar nota a nota (enviar_email).</span>
            </span>
          </label>
          {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
          <div className="flex justify-end">
            <Button type="submit" variante="primario" disabled={!mudou || salvar.isPending || (usar && !servico)}>
              {salvar.isPending ? <Loader2 className="animate-spin" /> : <Save />} Salvar
            </Button>
          </div>
        </form>
      )}
    </Cartao>
  );
}

export function PadroesApi() {
  const empresas = useEmpresasApi();
  return (
    <Pagina titulo="Desenvolvedor" descricao="O que não vier na requisição sai daqui: o seu sistema manda só o tomador e o valor.">
      <div className="mb-4"><Aviso tom="info">A requisição sempre pode mudar o padrão: mande <code className="font-mono text-[12.5px]">servico_id</code> ou os códigos em <code className="font-mono text-[12.5px]">servico</code> para usar outro serviço numa nota.</Aviso></div>
      {empresas.isLoading && <Esqueleto className="h-56 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {empresas.data && empresas.data.length === 0 && <SemEmpresas />}
      {empresas.data && empresas.data.length > 0 && (
        <div className="grid gap-4 xl:grid-cols-2">{empresas.data.map((e) => <PadroesEmpresa key={e.id} e={e} />)}</div>
      )}
    </Pagina>
  );
}

// ---------------------------------------------------------------------------
// Envio mensal
// ---------------------------------------------------------------------------

function mesAnterior(): string {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function EnvioEmpresa({ e }: { e: EmpresaApi }) {
  const qc = useQueryClient();
  const em = e.envio_mensal;
  const [ativo, setAtivo] = useState(em.ativo);
  const [para, setPara] = useState(em.para);
  const [mes, setMes] = useState(mesAnterior());
  useEffect(() => { setAtivo(em.ativo); setPara(em.para); }, [em.ativo, em.para]);
  const atualizar = () => qc.invalidateQueries({ queryKey: ["dev", "empresas"] });
  const salvar = useMutation({
    mutationFn: () => api(`/api/desenvolvedor/empresas/${e.id}/envio-mensal`, { method: "PUT", body: JSON.stringify({ ativo, para }) }),
    onSuccess: () => { atualizar(); toast.success(ativo ? "Envio mensal ligado." : "Envio mensal desligado."); },
  });
  const agora = useMutation({
    mutationFn: () => api<{ mes: string; para: string; notas: number }>(`/api/desenvolvedor/empresas/${e.id}/envio-mensal/enviar`, {
      method: "POST", body: JSON.stringify({ mes, para: para || null }),
    }),
    onSuccess: (r) => toast.success(`XMLs de ${mesBr(r.mes)} enviados para ${r.para} (${r.notas} nota${r.notas === 1 ? "" : "s"}).`),
    onSettled: atualizar,
  });
  const mudou = ativo !== em.ativo || para.trim() !== em.para;
  return (
    <Cartao>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[15px] font-bold">{e.nome}</h2>
          <p className="text-xs text-texto-2">{formatarDoc(e.cnpj)}</p>
        </div>
        {em.ativo ? <Selo tom="ok" icone={CircleCheck}>Ligado</Selo> : <Selo tom="neutro" icone={Mail}>Desligado</Selo>}
      </div>
      <form className="space-y-4" onSubmit={(ev) => { ev.preventDefault(); salvar.mutate(); }}>
        <label className="flex cursor-pointer items-start gap-2.5 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 accent-destaque" checked={ativo} onChange={(ev) => setAtivo(ev.target.checked)} />
          <span>
            <span className="font-medium">Enviar os XMLs do mês no dia 1º</span>
            <span className="block text-texto-2">Um ZIP com as notas autorizadas e canceladas do mês anterior e o resumo em planilha.</span>
          </span>
        </label>
        <Campo rotulo="Para" obrigatorio={ativo} ajuda="Até 5 e-mails, separados por vírgula (em geral, o do contador).">
          {(p) => <Input {...p} value={para} onChange={(ev) => setPara(ev.target.value)} maxLength={1200} placeholder="contador@escritorio.com.br" required={ativo} />}
        </Campo>
        {em.ativo && em.proximo && (
          <p className="text-sm text-texto-2">
            Próximo envio: <strong className="text-texto">{em.mes_pendente ? "hoje, a partir das 7h" : formatarData(`${em.proximo.data}T12:00:00`)}</strong>, com as notas de {mesBr(em.proximo.mes)}.
          </p>
        )}
        {em.ativo && em.ultimo_erro && <Aviso tom="erro">Último envio falhou: {em.ultimo_erro}</Aviso>}
        {salvar.isError && <Aviso tom="erro">{(salvar.error as Error).message}</Aviso>}
        <div className="flex justify-end">
          <Button type="submit" variante="primario" disabled={!mudou || salvar.isPending}>
            {salvar.isPending ? <Loader2 className="animate-spin" /> : <Save />} Salvar
          </Button>
        </div>
      </form>
      <div className="mt-5 border-t border-borda pt-4">
        <h3 className="text-sm font-medium">Enviar agora</h3>
        <p className="mt-0.5 text-xs text-texto-2">Para mandar um mês passado (ou o mês atual até hoje) para o e-mail acima.</p>
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <Campo rotulo="Mês" className="w-44">
            {(p) => <Input {...p} type="month" value={mes} onChange={(ev) => setMes(ev.target.value)} />}
          </Campo>
          <Button onClick={() => agora.mutate()} disabled={agora.isPending || !mes || !para.trim()}>
            {agora.isPending ? <Loader2 className="animate-spin" /> : <Send />} Enviar agora
          </Button>
        </div>
        {agora.isError && <div className="mt-2"><Aviso tom="erro">{(agora.error as Error).message}</Aviso></div>}
      </div>
      <div className="mt-5 border-t border-borda pt-4">
        <h3 className="text-sm font-medium">Últimos envios</h3>
        {em.historico.length === 0 ? (
          <p className="mt-1 text-sm text-texto-2">Nenhum envio ainda.</p>
        ) : (
          <ul className="mt-2 space-y-2">
            {em.historico.map((h) => (
              <li key={h.id} className="flex gap-2 text-sm">
                {h.situacao === "enviado"
                  ? <CircleCheck className="mt-0.5 size-4 shrink-0 text-autorizada" aria-label="Enviado" />
                  : <CircleAlert className="mt-0.5 size-4 shrink-0 text-cancelada" aria-label="Não enviado" />}
                <div className="min-w-0">
                  <div>{mesBr(h.mes)} · {h.notas} nota{h.notas === 1 ? "" : "s"} · <span className="break-all">{h.para}</span></div>
                  <div className={cn("text-xs", h.situacao === "erro" ? "text-cancelada" : "text-texto-2")}>
                    {formatarDataHora(h.criado_em)} · {h.automatico ? "automático" : "manual"}{h.erro ? ` · ${h.erro}` : ""}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Cartao>
  );
}

export function EnvioMensalXmls() {
  const empresas = useEmpresasApi();
  return (
    <Pagina titulo="Desenvolvedor" descricao="No dia 1º, os XMLs das NFS-e do mês anterior vão por e-mail, em geral para o contador.">
      {empresas.isLoading && <Esqueleto className="h-72 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {empresas.data && empresas.data.length === 0 && <SemEmpresas />}
      {empresas.data && empresas.data.length > 0 && (
        <div className="grid gap-4 xl:grid-cols-2">{empresas.data.map((e) => <EnvioEmpresa key={e.id} e={e} />)}</div>
      )}
    </Pagina>
  );
}

// ---------------------------------------------------------------------------
// Registro de chamadas
// ---------------------------------------------------------------------------

function StatusHttp({ status }: { status: number }) {
  const tom = status < 300 ? "ok" : status < 500 && status !== 429 ? "erro" : "alerta";
  const icone: LucideIcon = status < 300 ? CircleCheck : AlertTriangle;
  return <Selo tom={tom} icone={icone}>{status}</Selo>;
}

export function RegistroChamadas() {
  const [erros, setErros] = useState(false);
  const reqs = useRequisicoes(erros);
  return (
    <Pagina titulo="Desenvolvedor" descricao="Chamadas à API nos últimos 30 dias (sem o conteúdo das requisições)."
      acoes={<Button onClick={() => reqs.refetch()} disabled={reqs.isFetching}><RefreshCw className={cn(reqs.isFetching && "animate-spin")} /> Atualizar</Button>}>
      <label className="mb-4 flex w-fit cursor-pointer items-center gap-2 text-sm">
        <input type="checkbox" className="size-4 accent-destaque" checked={erros} onChange={(ev) => setErros(ev.target.checked)} />
        Só as chamadas com erro
      </label>
      {reqs.isLoading && <Esqueleto className="h-64 w-full" />}
      {reqs.isError && <EstadoErro mensagem={(reqs.error as Error).message} tentarDeNovo={() => reqs.refetch()} />}
      {reqs.data && reqs.data.length === 0 && (
        <EstadoVazio icone={Code2} titulo={erros ? "Nenhuma chamada com erro" : "Nenhuma chamada ainda"}>
          {erros ? "Tudo certo nos últimos 30 dias." : "Quando o seu sistema chamar a API, cada chamada aparece aqui, com o resultado e o tempo."}
        </EstadoVazio>
      )}
      {reqs.data && reqs.data.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-borda bg-superficie">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="border-b border-borda text-xs text-texto-2">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">Quando</th>
                <th scope="col" className="px-3 py-2 font-medium">Chamada</th>
                <th scope="col" className="px-3 py-2 font-medium">Resultado</th>
                <th scope="col" className="px-3 py-2 font-medium">Chave</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Tempo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borda">
              {reqs.data.map((r) => (
                <tr key={r.id} className="align-top">
                  <td className="whitespace-nowrap px-3 py-2 text-texto-2">{formatarDataHora(r.criado_em)}</td>
                  <td className="px-3 py-2">
                    <code className="font-mono text-[12.5px]"><span className="font-bold">{r.metodo}</span> {r.caminho.replace("/api/v1", "")}</code>
                    {r.erro && <p className="mt-0.5 text-xs text-cancelada">{r.erro}</p>}
                  </td>
                  <td className="px-3 py-2"><StatusHttp status={r.status} /></td>
                  <td className="px-3 py-2 text-texto-2">{r.chave ?? "—"}</td>
                  <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-texto-2">{r.duracao_ms.toLocaleString("pt-BR")} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Pagina>
  );
}

// ---------------------------------------------------------------------------
// Documentação (dentro do sistema)
// ---------------------------------------------------------------------------

export function DocumentacaoDesenvolvedor() {
  const { hash } = useLocation();
  useEffect(() => { if (hash) document.getElementById(hash.slice(1))?.scrollIntoView(); }, [hash]);
  return (
    <Pagina titulo="Desenvolvedor" descricao="Tudo o que o seu sistema precisa para emitir pela API." acoes={<AcoesDocumentacao />}>
      <DocumentacaoApi />
    </Pagina>
  );
}
