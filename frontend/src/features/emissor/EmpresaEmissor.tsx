import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, FileText, FlaskConical, Hash, History, KeyRound, Landmark, Loader2, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Copiar } from "@/components/Copiar";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { api } from "@/lib/api";
import {
  REGIMES, REG_AP_TRIB_SN, REG_ESP_TRIB, apenasDigitos, semHomologacao, useAmbienteEmissor, useAtualizarEmissor, useEmpresaEmissora, useRps, useServicos,
  useUltimaNota, type CanalEmissao, type ConfigPrestador, type EmpresaEmissora, type RegimeTributario, type ResumoRps, type Servico,
  type UltimaNota,
} from "@/lib/emissor";
import { nomeExibicao } from "@/lib/empresas";
import { formatarData, formatarDataHora, formatarDoc } from "@/lib/formato";
import { Painel } from "@/features/empresas/Passos";
import { AbasEmissor } from "./Abas";
import { cn } from "@/lib/utils";
import { SeloCertEmissor, SeloSituacaoEmissor } from "./EmpresasEmissoras";
import { ServicoDialog } from "./ServicoDialog";
import { CamposMunicipio } from "./CamposMunicipio";
import { confirmar } from "@/components/confirmar";

export function EmpresaEmissor() {
  const id = Number(useParams().id);
  const q = useEmpresaEmissora(id);
  return (
    <>
      <Link to="/emissor/empresas" className="mb-3 inline-flex items-center gap-1.5 text-sm text-texto-2 hover:text-texto">
        <ArrowLeft className="size-4" aria-hidden /> Empresas emissoras
      </Link>
      {q.isLoading && <Esqueleto className="h-96 w-full" />}
      {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
      {q.data && <Detalhe key={q.data.id} e={q.data} />}
    </>
  );
}

function Detalhe({ e }: { e: EmpresaEmissora }) {
  const atualizar = useAtualizarEmissor();
  // Última nota da empresa (do ADN): pré-preenche os dados do prestador e o serviço. Se falhar, a tela segue sem ela.
  const ultima = useUltimaNota(e.id);
  const alternar = useMutation({
    mutationFn: () => api("/api/emissor/empresas/emissao", { method: "PUT", body: JSON.stringify({ empresa_ids: [e.id], emite: !e.emite_nfse }) }),
    onSuccess: () => { atualizar(); toast.success(e.emite_nfse ? "A empresa não emite mais pelo Contask." : "A empresa agora emite NFS-e pelo Contask."); },
    onError: (err) => toast.error((err as Error).message),
  });

  return (
    <div className="max-w-4xl space-y-5">
      <div>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-bold tracking-tight">{nomeExibicao(e)}</h1>
          <SeloSituacaoEmissor e={e} />
        </div>
        <div className="mt-1 flex items-center gap-3 text-sm text-texto-2">
          <Copiar texto={e.cnpj} exibir={formatarDoc(e.cnpj)} /><span>·</span><span>{e.razao_social}</span>
        </div>
      </div>
      <AbasEmissor empresaId={e.id} />

      <Painel>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <label className="flex cursor-pointer items-start gap-3">
            <input type="checkbox" className="mt-0.5 size-4 cursor-pointer accent-destaque" checked={e.emite_nfse}
              disabled={alternar.isPending} onChange={() => alternar.mutate()} />
            <span>
              <span className="block text-sm font-medium">Emite NFS-e pelo Contask</span>
              <span className="block text-sm text-texto-2">A empresa aparece no emissor e pode emitir com os serviços abaixo.</span>
            </span>
          </label>
          <div className="flex items-center gap-2 text-sm">
            <span className="text-texto-2">Certificado:</span> <SeloCertEmissor e={e} />
          </div>
        </div>
        {e.emite_nfse && e.pendencias.length > 0 && (
          <div className="mt-4">
            <Aviso tom="alerta">
              <p className="font-medium">Antes de emitir:</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">{e.pendencias.map((p) => <li key={p}>{p}</li>)}</ul>
              {!e.certificado && (
                <Link to={`/empresas/${e.id}?empresa=${e.id}`} className="mt-2 inline-flex items-center gap-1.5 font-medium text-destaque hover:underline">
                  <KeyRound className="size-4" aria-hidden /> Enviar o certificado da empresa
                </Link>
              )}
            </Aviso>
          </div>
        )}
        {e.emite_nfse && e.avisos.length > 0 && (
          <div className="mt-4 space-y-2">{e.avisos.map((a) => <Aviso key={a} tom="info">{a}</Aviso>)}</div>
        )}
        {e.certificado?.filial && (
          <div className="mt-4"><Aviso tom="info">O certificado é de outro estabelecimento da mesma empresa ({formatarDoc(e.certificado.titular_doc)}). A emissão com certificado da matriz ainda não foi testada.</Aviso></div>
        )}
      </Painel>

      {e.emite_nfse && e.config && <PainelAmbiente e={e} />}
      {e.emite_nfse && e.canal === "issnet_df" && <PainelRps e={e} />}
      {e.config && (ultima.isLoading ? <Esqueleto className="h-64 w-full" />
        : <FormPrestador e={e} cfg={e.config} ultima={ultima.data ?? null} />)}
      <ListaServicos empresaId={e.id} canal={e.canal} exigeIbsCbs={!!e.config?.exige_ibscbs} ultima={ultima.data ?? null} />
    </div>
  );
}

function OpcaoAmbiente({ marcada, icone: Icone, titulo, descricao, desabilitada, aoEscolher }: {
  marcada: boolean; icone: typeof Landmark; titulo: string; descricao: string; desabilitada: boolean; aoEscolher: () => void;
}) {
  return (
    <button type="button" role="radio" aria-checked={marcada} disabled={desabilitada} onClick={aoEscolher}
      className={cn("flex items-start gap-3 rounded-xl border p-3.5 text-left transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-60",
        marcada ? "border-destaque bg-destaque-suave" : "border-borda bg-superficie hover:border-borda-forte")}>
      <span className={cn("mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full border",
        marcada ? "border-destaque" : "border-borda-forte")} aria-hidden>
        {marcada && <span className="size-2 rounded-full bg-destaque" />}
      </span>
      <span className="min-w-0">
        <span className="flex items-center gap-1.5 text-sm font-medium"><Icone className="size-4" aria-hidden /> {titulo}</span>
        <span className="mt-0.5 block text-sm text-texto-2">{descricao}</span>
      </span>
    </button>
  );
}

/** Ambiente de emissão por empresa: produção só com a chave geral ligada e a escolha aqui. */
function PainelAmbiente({ e }: { e: EmpresaEmissora }) {
  const atualizar = useAtualizarEmissor();
  const sistema = useAmbienteEmissor();
  const [confirmar, setConfirmar] = useState(false);
  const liberada = !!e.config?.producao_liberada;
  const disponivel = !!sistema.data?.producao_disponivel;
  const mudar = useMutation({
    mutationFn: (liberar: boolean) => api<EmpresaEmissora>(`/api/emissor/empresas/${e.id}/producao`, { method: "PUT", body: JSON.stringify({ liberada: liberar }) }),
    onSuccess: (_, liberar) => {
      atualizar(); setConfirmar(false);
      toast.success(liberar ? "Produção liberada: as próximas notas terão valor fiscal." : "A empresa voltou para a homologação.");
    },
    onError: (err) => toast.error((err as Error).message),
  });

  return (
    <Painel titulo="Ambiente de emissão" descricao={e.canal === "issnet_df"
      ? "Empresa do DF fora do Simples: as notas saem pelo webservice do ISSNet do DF. Toda empresa começa em produção."
      : e.canal === "sao_paulo"
      ? "Empresa da cidade de São Paulo fora do Simples: as notas saem pelo webservice da Prefeitura de São Paulo, com o certificado da própria empresa."
      : "Escolha onde as notas desta empresa são emitidas. Toda empresa começa em produção; use a homologação para testar sem valor fiscal."}>
      {sistema.isLoading && <Esqueleto className="h-10 w-full" />}
      {sistema.isError && <EstadoErro mensagem={(sistema.error as Error).message} tentarDeNovo={() => sistema.refetch()} />}
      {sistema.data && e.canal === "issnet_df" && (
        disponivel
          ? <Aviso tom="info">Produção: ISSNet do DF, com valor fiscal. O ISSNet não tem homologação, então as notas desta empresa saem sempre em produção.</Aviso>
          : <Aviso tom="alerta">O ISSNet do DF só tem produção, e a produção está desligada neste sistema (CONTASK_EMISSOR_PRODUCAO): esta empresa não emite.</Aviso>
      )}
      {sistema.data && e.canal === "sao_paulo" && (
        disponivel
          ? <Aviso tom="info">Produção: Prefeitura de São Paulo, com valor fiscal. A Prefeitura não tem homologação, então as notas desta empresa saem sempre em produção. Ela só aceita o certificado A1 da própria empresa (não aceita procuração).</Aviso>
          : <Aviso tom="alerta">A Prefeitura de São Paulo só tem produção, e a produção está desligada neste sistema (CONTASK_EMISSOR_PRODUCAO): esta empresa não emite.</Aviso>
      )}
      {sistema.data && !semHomologacao(e.canal) && (
        <div role="radiogroup" aria-label="Ambiente de emissão" className="grid gap-3 lg:grid-cols-2">
          <OpcaoAmbiente marcada={!liberada} icone={FlaskConical} titulo="Homologação"
            descricao="Produção restrita da Sefin. As notas não têm valor fiscal: serve para testar."
            desabilitada={mudar.isPending} aoEscolher={() => liberada && mudar.mutate(false)} />
          <OpcaoAmbiente marcada={liberada} icone={Landmark} titulo="Produção"
            descricao={disponivel ? "Sefin de produção. As notas têm valor fiscal." : "Desligada neste sistema (CONTASK_EMISSOR_PRODUCAO)."}
            desabilitada={mudar.isPending || (!disponivel && !liberada)} aoEscolher={() => !liberada && setConfirmar(true)} />
        </div>
      )}
      {sistema.data && !semHomologacao(e.canal) && liberada && !disponivel && (
        <div className="mt-3"><Aviso tom="alerta">A produção está desligada neste sistema: enquanto isso, a empresa emite na homologação.</Aviso></div>
      )}
      {mudar.isPending && <p className="mt-2 flex items-center gap-1.5 text-sm text-texto-2"><Loader2 className="size-4 animate-spin" /> Salvando…</p>}

      <Dialog open={confirmar} onOpenChange={(v) => !mudar.isPending && setConfirmar(v)}>
        <DialogContent titulo="Emitir em produção?"
          descricao={<>As próximas notas de <strong>{nomeExibicao(e)}</strong> irão para {e.canal === "issnet_df" ? "o ISSNet do DF" : e.canal === "sao_paulo" ? "a Prefeitura de São Paulo" : "a Sefin"} de produção e terão valor fiscal.</>}>
          <div className="space-y-4">
            <Aviso tom="alerta">Mude só depois de conferir os dados do prestador e os serviços. {e.canal === "issnet_df" ? "A numeração vem dos RPS liberados no ISSNet." : `A numeração da DPS continua de onde está (próximo nº ${e.config?.proximo_numero}).`}</Aviso>
            {mudar.isError && <Aviso tom="erro">{(mudar.error as Error).message}</Aviso>}
            <div className="flex justify-end gap-2">
              <Button type="button" variante="fantasma" onClick={() => setConfirmar(false)} disabled={mudar.isPending}>Voltar</Button>
              <Button variante="primario" disabled={mudar.isPending} onClick={() => mudar.mutate(true)}>
                {mudar.isPending && <Loader2 className="animate-spin" />} Mudar para produção
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </Painel>
  );
}

type DadosPrestador = Omit<ConfigPrestador, "inscricao_municipal" | "cod_municipio" | "reg_ap_trib_sn" | "proximo_numero" | "regime_tributario" | "texto_fixo"> & {
  inscricao_municipal: string; cod_municipio: string; reg_ap_trib_sn: string; proximo_numero: string; regime_tributario: RegimeTributario | "";
  texto_fixo: string;
};

/** Dados do prestador da última nota por cima do formulário. Série e número não: são de outro sistema. */
function comUltimaNota(d: DadosPrestador, u: UltimaNota, issnet: boolean): DadosPrestador {
  const p = u.prestador;
  const op = p.op_simples ?? d.op_simples;
  const simples = op === "2" || op === "3";
  return {
    ...d, op_simples: op as ConfigPrestador["op_simples"],
    // Fora do Simples a nota não diz se é presumido ou real: a pessoa escolhe
    regime_tributario: simples ? "simples" : d.regime_tributario === "simples" ? "" : d.regime_tributario,
    reg_ap_trib_sn: op === "3" ? p.reg_ap_trib_sn || d.reg_ap_trib_sn || "1" : "",
    reg_esp_trib: p.reg_esp_trib ?? d.reg_esp_trib,
    // Sem IM na nota, o cadastro nacional não tem a inscrição (informar daria E0120). No ISSNet ela é obrigatória.
    inscricao_municipal: p.inscricao_municipal ?? (issnet ? d.inscricao_municipal : ""),
    cod_municipio: p.cod_municipio ?? d.cod_municipio,
  };
}

function FormPrestador({ e, cfg, ultima }: { e: EmpresaEmissora; cfg: ConfigPrestador; ultima: UltimaNota | null }) {
  const atualizar = useAtualizarEmissor();
  const issnet = e.canal === "issnet_df";
  const inicial: DadosPrestador = {
    ...cfg, inscricao_municipal: cfg.inscricao_municipal ?? "", cod_municipio: cfg.cod_municipio ?? "", reg_ap_trib_sn: cfg.reg_ap_trib_sn ?? "", proximo_numero: String(cfg.proximo_numero),
    texto_fixo: cfg.texto_fixo ?? "",
    // Sem regime gravado: Simples se a DPS já dizia MEI/ME-EPP; senão, a pessoa escolhe
    regime_tributario: (cfg.regime_tributario ?? (cfg.op_simples === "1" ? "" : "simples")) as RegimeTributario | "",
  };
  // Emissor ainda não configurado (regime nunca salvo): já abre com os dados da última nota da empresa
  const usarUltima = !!ultima && !ultima.emitida_pelo_contask && cfg.regime_tributario === null;
  const [d, setD] = useState<DadosPrestador>(usarUltima ? comUltimaNota(inicial, ultima!, issnet) : inicial);
  const [daUltima, setDaUltima] = useState(usarUltima);
  const mudou = JSON.stringify(d) !== JSON.stringify(inicial);
  const notaUltima = ultima ? `NFS-e nº ${ultima.numero_nfse ?? "—"}${ultima.data ? `, de ${formatarData(ultima.data)}` : ""}` : "";
  const mesmaSerie = !!ultima && !ultima.emitida_pelo_contask && !issnet && !!ultima.prestador.serie
    && Number(ultima.prestador.serie) === Number(d.serie);
  const salvar = useMutation({
    mutationFn: () => api<EmpresaEmissora>(`/api/emissor/empresas/${e.id}/config`, {
      method: "PUT",
      body: JSON.stringify({ ...d, op_simples: d.regime_tributario === "simples" ? d.op_simples : "1",
        reg_ap_trib_sn: d.regime_tributario === "simples" && d.op_simples === "3" ? d.reg_ap_trib_sn || null : null,
        regime_tributario: d.regime_tributario || null, proximo_numero: Number(d.proximo_numero) || 0,
        cod_municipio: d.cod_municipio || null }),
    }),
    onSuccess: () => { atualizar(); setDaUltima(false); toast.success("Dados do prestador salvos."); },
    onError: (er) => toast.error((er as Error).message),
  });

  return (
    <Painel titulo="Dados do prestador" descricao={ultima && !ultima.emitida_pelo_contask
      ? "Vão em toda nota desta empresa. Dá para trazer o regime, a inscrição municipal e o município da última nota emitida."
      : "Vão em toda nota desta empresa. O regime veio da consulta do CNPJ: confira antes de emitir."}>
      {daUltima && ultima && (
        <div className="mb-4">
          <Aviso tom="info">
            Preenchido com os dados do emissor da última nota da empresa ({notaUltima}). Confira e clique em <strong>Salvar</strong>.
            {d.regime_tributario === "" && " A nota não diz se a empresa é do lucro presumido ou real: escolha o regime."}
          </Aviso>
        </div>
      )}
      {!daUltima && ultima && !ultima.emitida_pelo_contask && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-borda bg-superficie-2 px-3.5 py-2.5 text-sm">
          <span className="text-texto-2">Última nota da empresa: {notaUltima}.</span>
          <Button type="button" tamanho="pequeno" onClick={() => { setD(comUltimaNota(d, ultima, issnet)); setDaUltima(true); }}>
            <History /> Preencher com a última nota
          </Button>
        </div>
      )}
      {mesmaSerie && (
        <div className="mb-4">
          <Aviso tom="alerta">
            A última nota foi emitida por outro sistema na série {ultima!.prestador.serie}
            {ultima!.prestador.numero_dps ? ` (DPS nº ${ultima!.prestador.numero_dps})` : ""}. Use outra série no Contask para não repetir números: a Sefin recusa DPS repetida (E0014).
          </Aviso>
        </div>
      )}
      <form className="grid grid-cols-1 gap-4 sm:grid-cols-2" onSubmit={(ev) => { ev.preventDefault(); salvar.mutate(); }}>
        <Campo rotulo="Regime tributário" obrigatorio
          ajuda={d.regime_tributario === "simples" ? "As notas levam o texto do Simples Nacional nas informações complementares." : undefined}>
          {(p) => (
            <Select {...p} value={d.regime_tributario} onChange={(ev) => {
              const r = ev.target.value as RegimeTributario | "";
              setD({ ...d, regime_tributario: r, op_simples: r === "simples" ? (d.op_simples === "1" ? "3" : d.op_simples) : "1",
                reg_ap_trib_sn: r === "simples" ? d.reg_ap_trib_sn || "1" : "" });
            }}>
              {!d.regime_tributario && <option value="">Escolha o regime…</option>}
              {Object.entries(REGIMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          )}
        </Campo>
        {d.regime_tributario === "simples" ? (
          <Campo rotulo="Enquadramento no Simples" obrigatorio>
            {(p) => (
              <Select {...p} value={d.op_simples} onChange={(ev) => setD({ ...d, op_simples: ev.target.value as ConfigPrestador["op_simples"], reg_ap_trib_sn: ev.target.value === "3" ? d.reg_ap_trib_sn || "1" : "" })}>
                <option value="3">ME/EPP</option>
                <option value="2">MEI</option>
              </Select>
            )}
          </Campo>
        ) : <div className="hidden sm:block" />}
        {d.regime_tributario === "simples" && d.op_simples === "3" && (
          <Campo rotulo="Regime de apuração (Simples)" obrigatorio>
            {(p) => (
              <Select {...p} value={d.reg_ap_trib_sn} onChange={(ev) => setD({ ...d, reg_ap_trib_sn: ev.target.value as typeof d.reg_ap_trib_sn })}>
                {Object.entries(REG_AP_TRIB_SN).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </Select>
            )}
          </Campo>
        )}
        <Campo rotulo="Regime especial de tributação">
          {(p) => (
            <Select {...p} value={d.reg_esp_trib} onChange={(ev) => setD({ ...d, reg_esp_trib: ev.target.value })}>
              {Object.entries(REG_ESP_TRIB).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          )}
        </Campo>
        <Campo rotulo={e.canal === "sao_paulo" ? "Inscrição municipal (CCM)" : "Inscrição municipal"} obrigatorio={semHomologacao(e.canal)}
          ajuda={e.canal === "issnet_df" ? "Obrigatória no ISSNet do DF (a do cadastro da empresa no ISSNet)." : e.canal === "sao_paulo" ? "Obrigatória na Prefeitura de São Paulo (o CCM). Em branco, o sistema tenta descobrir pelo CNPJ na primeira emissão." : "Só preencha se o município tiver a inscrição no cadastro nacional (CNC). Informar sem ter gera recusa (E0120)."}>
          {(p) => <Input {...p} value={d.inscricao_municipal} maxLength={15} onChange={(ev) => setD({ ...d, inscricao_municipal: ev.target.value })} />}
        </Campo>
        <div className="grid grid-cols-6 gap-3">
          <CamposMunicipio codigo={d.cod_municipio} rotulo="Município da empresa" classeUf="col-span-2" classeMunicipio="col-span-4"
            ajuda={cfg.cod_municipio ? "Preenchido sozinho pelo cadastro da empresa. É o local da prestação padrão das notas." : "Não foi possível descobrir pelo cadastro da empresa: escolha a UF e o município."}
            aoMudar={(m) => setD((a) => ({ ...a, cod_municipio: m.codigo }))} />
        </div>
        {e.canal !== "issnet_df" && (
          <>
            <Campo rotulo="Série da DPS" ajuda="De 1 a 49999. Use outra série se a empresa já emite por outro sistema.">
              {(p) => <Input {...p} value={d.serie} inputMode="numeric" maxLength={5} onChange={(ev) => setD({ ...d, serie: apenasDigitos(ev.target.value) })} />}
            </Campo>
            <Campo rotulo="Próximo número da DPS" ajuda="Só mude se souber o último número usado nesta série.">
              {(p) => <Input {...p} value={d.proximo_numero} inputMode="numeric" onChange={(ev) => setD({ ...d, proximo_numero: apenasDigitos(ev.target.value) })} />}
            </Campo>
          </>
        )}
        <Campo rotulo="Texto fixo das informações complementares" className="sm:col-span-2"
          ajuda={`Entra em toda nota desta empresa, inclusive nas duplicadas e recorrentes (dá para desmarcar na nota). Ex.: dados bancários, PIX, observações. ${d.texto_fixo.length}/1000`}>
          {(p) => <textarea {...p} rows={3} maxLength={1000} value={d.texto_fixo} placeholder="Ex.: Dados para pagamento: Banco 001, Ag. 1234, C/C 56789-0. PIX: CNPJ."
            onChange={(ev) => setD({ ...d, texto_fixo: ev.target.value })}
            className={estiloTexto} />}
        </Campo>
        {salvar.isError && <div className="sm:col-span-2"><Aviso tom="erro">{(salvar.error as Error).message}</Aviso></div>}
        <div className="flex justify-end gap-2 sm:col-span-2">
          {mudou && <Button type="button" variante="fantasma" onClick={() => { setD(inicial); setDaUltima(false); }}>Desfazer</Button>}
          <Button type="submit" variante="primario" disabled={!mudou || !d.regime_tributario || salvar.isPending}>
            {salvar.isPending && <Loader2 className="animate-spin" />} Salvar
          </Button>
        </div>
      </form>
    </Painel>
  );
}

function ListaServicos({ empresaId, canal, exigeIbsCbs, ultima }: {
  empresaId: number; canal: CanalEmissao; exigeIbsCbs: boolean; ultima: UltimaNota | null;
}) {
  const [inativos, setInativos] = useState(false);
  const lista = useServicos(empresaId, inativos);
  const atualizar = useAtualizarEmissor();
  const [dialogo, setDialogo] = useState<{ aberto: boolean; servico: Servico | null; daNota?: boolean }>({ aberto: false, servico: null });
  const servicoUltima = ultima && !ultima.servico_cadastrado ? ultima.servico : null;
  const usarUltima = () => setDialogo({ aberto: true, servico: null, daNota: true });
  const excluir = useMutation({
    mutationFn: (s: Servico) => api<void>(`/api/emissor/servicos/${s.id}`, { method: "DELETE" }),
    onSuccess: () => { atualizar(); toast.success("Serviço excluído."); },
    onError: (err) => toast.error((err as Error).message),
  });

  return (
    <Painel>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[15px] font-bold">Serviços</h2>
          <p className="mt-1 text-sm text-texto-2">Descrição e códigos de cada serviço que a empresa presta.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:gap-3">
          <label className="flex items-center gap-2 text-sm text-texto-2">
            <input type="checkbox" className="size-4 accent-destaque" checked={inativos} onChange={(ev) => setInativos(ev.target.checked)} />
            Mostrar inativos
          </label>
          {servicoUltima && !!lista.data?.length && <Button onClick={usarUltima}><History /> Da última nota</Button>}
          <Button variante="primario" onClick={() => setDialogo({ aberto: true, servico: null })}><Plus /> Novo serviço</Button>
        </div>
      </div>

      {lista.isLoading && <Esqueleto className="h-24 w-full" />}
      {lista.isError && <EstadoErro mensagem={(lista.error as Error).message} tentarDeNovo={() => lista.refetch()} />}
      {lista.data?.length === 0 && (
        <EstadoVazio icone={FileText} titulo="Nenhum serviço cadastrado"
          acao={servicoUltima ? (
            <div className="flex flex-wrap justify-center gap-2">
              <Button variante="primario" onClick={usarUltima}><History /> Usar o serviço da última nota</Button>
              <Button onClick={() => setDialogo({ aberto: true, servico: null })}><Plus /> Cadastrar outro</Button>
            </div>
          ) : <Button variante="primario" onClick={() => setDialogo({ aberto: true, servico: null })}><Plus /> Cadastrar o primeiro serviço</Button>}>
          {servicoUltima
            ? <>A última nota da empresa usou o item <span className="font-num">{servicoUltima.ctribnac_formatado ?? servicoUltima.ctribnac}</span>. Dá para cadastrá-lo já preenchido. Também dá para emitir sem cadastrar, duplicando uma nota.</>
            : "Cadastre a descrição e os códigos uma vez. Nas próximas notas, é só escolher o serviço."}
        </EstadoVazio>
      )}
      {lista.data && lista.data.length > 0 && (
        <ul className="divide-y divide-borda rounded-xl border border-borda">
          {lista.data.map((s) => (
            <li key={s.id} className={`flex items-start gap-4 px-4 py-3 ${s.ativo ? "" : "opacity-60"}`}>
              <div className="min-w-0 flex-1">
                <p className="line-clamp-2 text-sm font-medium">{s.nome && <span className="mr-1.5 text-destaque">{s.nome} ·</span>}{s.descricao}{!s.ativo && <span className="ml-2 text-xs font-normal text-texto-2">(inativo)</span>}</p>
                <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-texto-2">
                  <span title={s.ctribnac_descricao ?? undefined}>Item <span className="font-num">{s.ctribnac_formatado}</span> · {s.ctribnac_descricao}</span>
                  <span title={s.cnbs_descricao ?? undefined}>NBS <span className="font-num">{s.cnbs_formatado}</span></span>
                  {s.ctribmun && <span>Municipal <span className="font-num">{s.ctribmun}</span></span>}
                </div>
              </div>
              <div className="flex shrink-0 gap-1">
                <Button tamanho="icone" variante="fantasma" aria-label="Editar serviço" onClick={() => setDialogo({ aberto: true, servico: s })}><Pencil /></Button>
                <Button tamanho="icone" variante="fantasma" aria-label="Excluir serviço" disabled={excluir.isPending}
                  onClick={() => { void confirmar({ titulo: "Excluir este serviço?", mensagem: s.descricao.slice(0, 120), acao: "Excluir", perigo: true }).then((sim) => sim && excluir.mutate(s)); }}><Trash2 /></Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <ServicoDialog empresaId={empresaId} servico={dialogo.servico} aberto={dialogo.aberto} canal={canal} exigeIbsCbs={exigeIbsCbs}
        modelo={dialogo.daNota ? servicoUltima : null} aoFechar={() => setDialogo({ aberto: false, servico: null })} />
    </Painel>
  );
}

const NIVEL_RPS: Record<ResumoRps["nivel"], { tom: "info" | "alerta" | "erro"; texto: string } | null> = {
  ok: null,
  baixo: { tom: "alerta", texto: "Os RPS estão acabando. Peça uma nova faixa no portal do ISSNet (Solicitação de Documentos Fiscais) e depois clique em Atualizar RPS." },
  zerado: { tom: "erro", texto: "Não há RPS disponível: a emissão fica bloqueada até o ISSNet liberar uma nova faixa. Peça no portal do ISSNet (Solicitação de Documentos Fiscais)." },
  sem_dados: { tom: "info", texto: "A lista de RPS ainda não foi lida. Clique em Atualizar RPS (ela também é lida sozinha na primeira emissão)." },
};

/** RPS liberados no ISSNet do DF: o número da nota vem daqui, não da série/número do Contask. */
function PainelRps({ e }: { e: EmpresaEmissora }) {
  const q = useRps(e.id);
  const atualizar = useAtualizarEmissor();
  const ler = useMutation({
    mutationFn: () => api<ResumoRps>(`/api/emissor/empresas/${e.id}/rps/atualizar`, { method: "POST" }),
    onSuccess: (r) => { atualizar(); toast.success(`${r.disponiveis} RPS disponíve${r.disponiveis === 1 ? "l" : "is"} no ISSNet.`); },
    onError: (err) => toast.error((err as Error).message),
  });
  const r = q.data;
  const nivel = r ? NIVEL_RPS[r.nivel] : null;
  return (
    <Painel>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-1.5 text-[15px] font-bold"><Hash className="size-4" aria-hidden /> RPS do ISSNet</h2>
          <p className="mt-1 text-sm text-texto-2">Números liberados pelo ISSNet do DF para esta empresa. Cada nota usa o menor número livre.</p>
        </div>
        <Button variante="secundario" disabled={ler.isPending || e.pendencias.length > 0} onClick={() => ler.mutate()}>
          {ler.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} Atualizar RPS
        </Button>
      </div>
      {q.isLoading && <Esqueleto className="h-20 w-full" />}
      {q.isError && <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => q.refetch()} />}
      {r && (
        <div className="space-y-3">
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {([["Disponíveis", r.disponiveis], ["Em uso agora", r.reservados], ["Usados fora do Contask", r.usados_fora], ["Usados em 30 dias", r.consumo_30_dias]] as const).map(([rot, v]) => (
              <div key={rot} className="rounded-xl border border-borda px-3 py-2">
                <dt className="text-xs text-texto-2">{rot}</dt>
                <dd className={cn("mt-0.5 font-num text-lg tabular-nums", rot === "Disponíveis" && r.nivel === "zerado" && "text-cancelada")}>{v}</dd>
              </div>
            ))}
          </dl>
          {r.faixas.length > 0 && (
            <p className="text-sm text-texto-2">
              Faixas livres: {r.faixas.map((f) => `série ${f.serie}, ${f.de === f.ate ? `nº ${f.de}` : `nº ${f.de} a ${f.ate}`}`).join("; ")}
            </p>
          )}
          {r.usados_fora > 0 && (
            <Aviso tom="info">{r.usados_fora} número{r.usados_fora > 1 ? "s sumiram" : " sumiu"} da lista sem nota do Contask: foram usados no portal do ISSNet ou em outro sistema.</Aviso>
          )}
          {nivel && <Aviso tom={nivel.tom}>{nivel.texto}</Aviso>}
          {r.erro && <Aviso tom="erro">A última leitura falhou: {r.erro}</Aviso>}
          <p className="text-xs text-texto-2">
            {r.sincronizado_em ? `Lido no ISSNet em ${formatarDataHora(r.sincronizado_em)}. ` : ""}
            Alerta quando restarem {r.limite_alerta} ou menos.
          </p>
        </div>
      )}
    </Painel>
  );
}
