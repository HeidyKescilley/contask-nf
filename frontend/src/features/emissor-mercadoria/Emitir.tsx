import { useMutation, useQuery } from "@tanstack/react-query";
import { Building2, Loader2, PackagePlus, Plus, Save, Search, Trash2, UserPlus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Cabecalho, EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { CampoBusca, type OpcaoBusca } from "@/components/ui/busca";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Input, Select, estiloTexto } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { CamposMunicipio } from "@/features/emissor/CamposMunicipio";
import { Recolhivel } from "@/features/emissor/EmitirNota";
import { api, ErroApi } from "@/lib/api";
import { CFOPS, OPERACOES, OPERACOES_NFCE, cfopPara, descricaoCfop, operacaoPorId } from "@/lib/cfop";
import { apenasDigitos, mascararCep, type ConsultaTomador, type Tomador } from "@/lib/emissor";
import { nomeExibicao, useEmpresaSelecionada } from "@/lib/empresas";
import {
  CSOSN, itemDoProduto, nomeModelo, prefixoApi, rotaTela, useAtualizarMercadoria, useEmpresasMercadoria,
  type ItemMercadoria, type ModeloMercadoria, type NotaMercadoria, type ProdutoNfe,
} from "@/lib/emissorMercadoria";
import { documentoValido, formatarDoc, UFS } from "@/lib/formato";
import { moeda } from "@/lib/notas";
import { EstadoSemEmpresa } from "@/pages/paginas";
import { AbasMercadoria } from "./Abas";
import { JanelaProduto } from "./Cadastros";

const ITEM_VAZIO: ItemMercadoria = {
  codigo: "", descricao: "", ncm: "", cfop: "5102", unidade: "UN", quantidade: 1, valor_unitario: 0, csosn: "102", desconto: 0,
};

const PAGAMENTOS = [
  ["01", "Dinheiro"], ["03", "Cartão de crédito"], ["04", "Cartão de débito"], ["17", "PIX"], ["15", "Boleto"],
  ["05", "Crédito loja"], ["90", "Sem pagamento"], ["99", "Outros"],
] as const;

const MODALIDADES = [
  ["9", "Sem frete"], ["0", "Por conta do emitente (CIF)"], ["1", "Por conta do destinatário (FOB)"],
  ["2", "Por conta de terceiros"], ["3", "Transporte próprio do remetente"], ["4", "Transporte próprio do destinatário"],
] as const;

interface Destino {
  documento: string; nome: string; indicador: "1" | "2" | "9"; inscricao_estadual: string; cep: string; uf: string;
  municipio: string; codigo_municipio: string; logradouro: string; numero: string; complemento: string; bairro: string;
}
const DEST_VAZIO: Destino = {
  documento: "", nome: "", indicador: "9", inscricao_estadual: "", cep: "", uf: "", municipio: "", codigo_municipio: "",
  logradouro: "", numero: "", complemento: "", bairro: "",
};

interface Frete {
  modalidade: string; valor_frete: string; valor_seguro: string;
  t_documento: string; t_nome: string; t_ie: string; t_endereco: string; t_municipio: string; t_uf: string; t_cod: string;
  placa: string; placa_uf: string;
  v_quantidade: string; v_especie: string; v_marca: string; v_numeracao: string; v_peso_liquido: string; v_peso_bruto: string;
}
const FRETE_VAZIO: Frete = {
  modalidade: "9", valor_frete: "", valor_seguro: "", t_documento: "", t_nome: "", t_ie: "", t_endereco: "", t_municipio: "",
  t_uf: "", t_cod: "", placa: "", placa_uf: "", v_quantidade: "", v_especie: "", v_marca: "", v_numeracao: "", v_peso_liquido: "", v_peso_bruto: "",
};

const num = (v: string | number | null | undefined) => Number(String(v ?? "").replace(",", ".")) || 0;

export function EmitirMercadoria({ modelo }: { modelo: ModeloMercadoria }) {
  const nome = nomeModelo(modelo);
  const base = rotaTela(modelo);
  const apiBase = prefixoApi(modelo);
  const navegar = useNavigate();
  const [params, setParams] = useSearchParams();
  const notaId = Number(params.get("nota")) || null;
  // Duplicar: nota emitida pelo Contask (copiar) ou NF-e de saída importada (copiar_saida); sai nova, com novo número
  const copiarId = Number(params.get("copiar")) || null;
  const copiarSaidaId = Number(params.get("copiar_saida")) || null;
  const { empresa: selecionada, carregando } = useEmpresaSelecionada();
  const empresas = useEmpresasMercadoria(modelo);
  const empresa = (empresas.data ?? []).find((e) => e.id === selecionada?.id) ?? null;
  const atualizar = useAtualizarMercadoria();

  const [operacao, setOperacao] = useState("venda");
  const [natureza, setNatureza] = useState(operacaoPorId("venda").natureza);
  const [semConsumidor, setSemConsumidor] = useState(modelo === 65);
  const [dest, setDest] = useState<Destino>(DEST_VAZIO);
  const [itens, setItens] = useState<ItemMercadoria[]>([{ ...ITEM_VAZIO }]);
  const [frete, setFrete] = useState<Frete>(FRETE_VAZIO);
  const [referenciada, setReferenciada] = useState("");
  const [forma, setForma] = useState("01");
  const [informacoes, setInformacoes] = useState("");
  const [revisando, setRevisando] = useState(false);
  const [clienteSalvo, setClienteSalvo] = useState<Tomador | null>(null);
  const [produtoDoItem, setProdutoDoItem] = useState<number | null>(null);
  const [erroEnvio, setErroEnvio] = useState<string | null>(null);

  const op = operacaoPorId(operacao);
  const ufEmitente = (empresa?.endereco.uf ?? "").toUpperCase();
  const outroEstado = modelo === 55 && !!dest.uf && !!ufEmitente && dest.uf !== ufEmitente;

  // Nota salva (rascunho ou rejeitada): carrega uma vez no formulário
  const salva = useQuery({
    queryKey: ["emissor-mercadoria", modelo, "nota", notaId],
    queryFn: () => api<NotaMercadoria>(`${apiBase}/notas/${notaId}`),
    enabled: !!notaId,
  });
  const copia = useQuery({
    queryKey: ["emissor-mercadoria", modelo, "copia", copiarId, copiarSaidaId],
    queryFn: (): Promise<Partial<NotaMercadoria>> => copiarSaidaId
      ? api<Partial<NotaMercadoria>>(`/api/saidas/${copiarSaidaId}/copia`)
      : api<NotaMercadoria>(`${apiBase}/notas/${copiarId}`),
    enabled: !notaId && (!!copiarId || !!copiarSaidaId),
    staleTime: Infinity,
  });
  const carregada = useRef<string | null>(null);
  useEffect(() => {
    const n = (salva.data ?? copia.data) as Partial<NotaMercadoria> | undefined;
    const marca = salva.data ? `nota-${salva.data.id}` : copia.data ? `copia-${copiarId ?? ""}-${copiarSaidaId ?? ""}` : null;
    if (!n || !marca || carregada.current === marca) return;
    carregada.current = marca;
    if (n.operacao) setOperacao(n.operacao);
    setNatureza(n.natureza || operacaoPorId(n.operacao ?? "venda").natureza);
    const d = n.destinatario;
    setSemConsumidor(modelo === 65 && !d?.documento);
    if (d) {
      const e = d.endereco ?? {};
      setDest({
        documento: d.documento ?? "", nome: d.nome ?? "", inscricao_estadual: d.inscricao_estadual ?? "",
        indicador: (d.indicador_ie as Destino["indicador"]) || (d.inscricao_estadual ? "1" : "9"),
        cep: e.cep ?? "", uf: e.uf ?? "", municipio: e.municipio ?? "", codigo_municipio: e.cod_municipio ?? e.codigo_municipio ?? "",
        logradouro: e.logradouro ?? "", numero: e.numero ?? "", complemento: e.complemento ?? "", bairro: e.bairro ?? "",
      });
    }
    setItens((n.itens ?? []).map((i) => ({ ...ITEM_VAZIO, ...i, quantidade: Number(i.quantidade), valor_unitario: Number(i.valor_unitario), desconto: Number(i.desconto || 0) })));
    const t = n.transporte;
    if (t) {
      const v = t.volumes?.[0] ?? {};
      setFrete({
        modalidade: t.modalidade ?? "9", valor_frete: t.valor_frete ? String(t.valor_frete) : "", valor_seguro: t.valor_seguro ? String(t.valor_seguro) : "",
        t_documento: t.transportadora?.documento ?? "", t_nome: t.transportadora?.nome ?? "", t_ie: t.transportadora?.inscricao_estadual ?? "",
        t_endereco: t.transportadora?.endereco ?? "", t_municipio: t.transportadora?.municipio ?? "", t_uf: t.transportadora?.uf ?? "", t_cod: "",
        placa: t.veiculo?.placa ?? "", placa_uf: t.veiculo?.uf ?? "",
        v_quantidade: v.quantidade ? String(v.quantidade) : "", v_especie: v.especie ?? "", v_marca: v.marca ?? "", v_numeracao: v.numeracao ?? "",
        v_peso_liquido: v.peso_liquido ? String(v.peso_liquido) : "", v_peso_bruto: v.peso_bruto ? String(v.peso_bruto) : "",
      });
    }
    setReferenciada(n.nfe_referenciada ?? "");
    setForma(n.pagamento?.forma ?? "01");
    setInformacoes(n.informacoes ?? "");
    if (!salva.data) toast.success("Dados da nota copiados. Confira e emita: sai uma nota nova, com novo número.");
  }, [salva.data, copia.data, modelo]); // eslint-disable-line react-hooks/exhaustive-deps

  // Destino fora da UF da empresa: CFOP de operação interestadual (5102 -> 6102), e volta ao mudar
  useEffect(() => {
    setItens((atual) => atual.map((i) => ({ ...i, cfop: cfopPara(i.cfop, outroEstado) })));
  }, [outroEstado]);

  const escolherOperacao = (id: string) => {
    const o = operacaoPorId(id);
    setOperacao(id);
    setNatureza(o.natureza);
    setItens((atual) => atual.map((i) => ({ ...i, cfop: cfopPara(o.cfop, outroEstado), ...(o.csosn ? { csosn: o.csosn } : {}) })));
  };

  const produtos = useMemo(() => itens.reduce((s, i) => s + num(i.quantidade) * num(i.valor_unitario), 0), [itens]);
  const descontos = useMemo(() => itens.reduce((s, i) => s + num(i.desconto), 0), [itens]);
  const temFrete = modelo === 55 && frete.modalidade !== "9";
  const vFrete = temFrete ? num(frete.valor_frete) : 0;
  const vSeguro = temFrete ? num(frete.valor_seguro) : 0;
  const total = Math.round((produtos - descontos + vFrete + vSeguro) * 100) / 100;

  const docDest = apenasDigitos(dest.documento);
  const erroDoc = docDest.length >= 11 && !documentoValido(docDest) ? "CPF ou CNPJ inválido: confira os números." : undefined;
  const ehCpf = docDest.length === 11;

  const corpo = () => ({
    operacao, natureza, tipo_operacao: op.tipo, finalidade: op.finalidade,
    nfe_referenciada: op.referencia !== "nao" && apenasDigitos(referenciada) ? apenasDigitos(referenciada) : null,
    destinatario: modelo === 65 && semConsumidor ? null : {
      documento: docDest, nome: dest.nome, indicador_ie: dest.indicador,
      inscricao_estadual: dest.indicador === "1" ? dest.inscricao_estadual || null : null,
      endereco: modelo === 65 && !dest.logradouro ? null : {
        logradouro: dest.logradouro, numero: dest.numero, complemento: dest.complemento || null, bairro: dest.bairro,
        cep: apenasDigitos(dest.cep), codigo_municipio: dest.codigo_municipio, municipio: dest.municipio, uf: dest.uf,
      },
    },
    itens: itens.map((i) => ({
      ...i, ncm: apenasDigitos(i.ncm), cfop: apenasDigitos(i.cfop),
      quantidade: num(i.quantidade), valor_unitario: num(i.valor_unitario), desconto: num(i.desconto),
    })),
    transporte: modelo === 65 ? null : {
      modalidade: frete.modalidade,
      valor_frete: temFrete && vFrete ? vFrete : null, valor_seguro: temFrete && vSeguro ? vSeguro : null,
      transportadora: temFrete && (frete.t_documento || frete.t_nome) ? {
        documento: apenasDigitos(frete.t_documento) || null, nome: frete.t_nome || null, inscricao_estadual: frete.t_ie || null,
        endereco: frete.t_endereco || null, municipio: frete.t_municipio || null, uf: frete.t_uf || null,
      } : null,
      veiculo: temFrete && frete.placa ? { placa: frete.placa, uf: frete.placa_uf || null } : null,
      volumes: temFrete && (frete.v_quantidade || frete.v_especie || frete.v_peso_bruto || frete.v_peso_liquido) ? [{
        quantidade: frete.v_quantidade ? num(frete.v_quantidade) : null, especie: frete.v_especie || null, marca: frete.v_marca || null,
        numeracao: frete.v_numeracao || null, peso_liquido: frete.v_peso_liquido ? num(frete.v_peso_liquido) : null,
        peso_bruto: frete.v_peso_bruto ? num(frete.v_peso_bruto) : null,
      }] : null,
    },
    pagamento: { forma, valor: forma === "90" ? 0 : total },
    informacoes: informacoes || null,
  });

  /** Grava (rascunho novo, rascunho existente ou rejeitada corrigida) e devolve o id. */
  const gravar = async () => {
    const n = notaId
      ? await api<NotaMercadoria>(`${apiBase}/notas/${notaId}`, { method: "PUT", body: JSON.stringify(corpo()) })
      : await api<NotaMercadoria>(`${apiBase}/empresas/${empresa!.id}/rascunhos`, { method: "POST", body: JSON.stringify(corpo()) });
    if (!notaId) {
      carregada.current = `nota-${n.id}`;
      setParams((p) => { const q = new URLSearchParams(p); q.set("nota", String(n.id)); q.delete("copiar"); q.delete("copiar_saida"); return q; }, { replace: true });
    }
    return n;
  };

  const salvar = useMutation({
    mutationFn: gravar,
    onSuccess: (n) => { atualizar(); toast.success(n.situacao === "rejeitada" ? "Correções salvas. Emita de novo quando quiser." : "Rascunho salvo. Dá para continuar depois em Notas."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const validar = useMutation({
    mutationFn: () => api<{ ok: boolean; chave: string; valor: number }>(`${apiBase}/empresas/${empresa!.id}/notas/validar`, {
      method: "POST", body: JSON.stringify(corpo()),
    }),
    onSuccess: () => toast.success("Nota válida. Nada foi enviado à SEFAZ."),
    onError: (e) => toast.error((e as Error).message),
  });
  const emitir = useMutation({
    mutationFn: async () => {
      setErroEnvio(null);
      const n = await gravar();
      return api<NotaMercadoria>(`${apiBase}/notas/${n.id}/emitir`, { method: "POST" });
    },
    onSuccess: (n) => {
      atualizar();
      setRevisando(false);
      if (n.situacao === "autorizada") {
        toast.success(`${nome} nº ${n.numero} autorizada.`);
        navegar(`${base}?empresa=${empresa?.id ?? ""}`);
      } else toast.message(`${nome} nº ${n.numero}: ${n.situacao}. Confira em Notas.`);
    },
    onError: (e) => {
      atualizar();
      salva.refetch();
      setErroEnvio(e instanceof ErroApi ? e.message : (e as Error).message);
    },
  });

  const consultarDoc = useMutation({
    mutationFn: () => api<ConsultaTomador>(`/api/emissor/tomadores/consulta/${docDest}`),
    onSuccess: (r) => {
      const t = r.tomador;
      setDest((d) => ({
        ...d, nome: t.nome || d.nome, cep: t.cep || d.cep, uf: t.uf || d.uf, municipio: t.municipio || d.municipio,
        codigo_municipio: t.cod_municipio || d.codigo_municipio, logradouro: t.logradouro || d.logradouro,
        numero: t.numero || d.numero, complemento: t.complemento || d.complemento, bairro: t.bairro || d.bairro,
      }));
      if (r.aviso) toast.message(r.aviso); else toast.success("Dados preenchidos. Confira antes de emitir.");
    },
    onError: (e) => toast.error((e as Error).message),
  });

  const usarCliente = (t: Tomador) => {
    setClienteSalvo(t);
    setDest({
      documento: t.documento, nome: t.nome, indicador: t.indicador_ie ?? (t.inscricao_estadual ? "1" : "9"),
      inscricao_estadual: t.inscricao_estadual ?? "", cep: t.cep ?? "", uf: t.uf ?? "", municipio: t.municipio ?? "",
      codigo_municipio: t.cod_municipio ?? "", logradouro: t.logradouro ?? "", numero: t.numero ?? "",
      complemento: t.complemento ?? "", bairro: t.bairro ?? "",
    });
    if (!t.indicador_ie && modelo === 55) toast.message("Confira a situação no ICMS deste cliente: ela ainda não estava salva.");
  };
  const salvarCliente = useMutation({
    mutationFn: () => api<Tomador>("/api/emissor/tomadores", {
      method: "POST",
      body: JSON.stringify({
        ...(clienteSalvo && clienteSalvo.documento === docDest ? clienteSalvo : {}),
        documento: docDest, nome: dest.nome, indicador_ie: dest.indicador,
        inscricao_estadual: dest.indicador === "1" ? dest.inscricao_estadual : null,
        cep: apenasDigitos(dest.cep) || null, cod_municipio: dest.codigo_municipio || null, municipio: dest.municipio || null,
        uf: dest.uf || null, logradouro: dest.logradouro || null, numero: dest.numero || null,
        complemento: dest.complemento || null, bairro: dest.bairro || null,
      }),
    }),
    onSuccess: (t) => { setClienteSalvo(t); toast.success("Cliente salvo para as próximas notas."); },
    onError: (e) => toast.error((e as Error).message),
  });
  const usarProduto = (i: number, p: ProdutoNfe) => {
    const cfop = cfopPara(op.cfop, outroEstado);
    setItens((atual) => atual.map((item, idx) => idx === i
      ? { ...item, ...itemDoProduto(p, cfop), ...(op.csosn ? { csosn: op.csosn } : {}), quantidade: item.quantidade || 1 }
      : item));
  };

  const mudarItem = (i: number, campo: keyof ItemMercadoria, valor: string) => {
    setItens((atual) => atual.map((item, idx) => idx === i ? { ...item, [campo]: valor } : item));
  };
  const setF = (campo: keyof Frete, v: string) => setFrete((f) => ({ ...f, [campo]: v }));

  const operacoes = modelo === 65 ? OPERACOES_NFCE : OPERACOES;
  const grupos = [...new Set(operacoes.map((o) => o.grupo))];
  const situacaoSalva = salva.data?.situacao;
  const travada = !!situacaoSalva && !["rascunho", "rejeitada"].includes(situacaoSalva);
  const ocupado = salvar.isPending || emitir.isPending;

  return (
    <>
      <Cabecalho titulo={`Emissor de ${nome}`} descricao={modelo === 65 ? "Emita a venda ao consumidor pela SEFAZ, modelo 65." : "Emita a nota de mercadoria pela SEFAZ, modelo 55."} />
      <AbasMercadoria modelo={modelo} />
      {(carregando || empresas.isLoading || (notaId && salva.isLoading)) && <Esqueleto className="h-64 w-full" />}
      {empresas.isError && <EstadoErro mensagem={(empresas.error as Error).message} tentarDeNovo={() => empresas.refetch()} />}
      {salva.isError && <EstadoErro mensagem={(salva.error as Error).message} tentarDeNovo={() => salva.refetch()} />}
      {!carregando && !selecionada && <EstadoSemEmpresa icone={Building2} />}
      {empresa && !empresa.pronta && (
        <EstadoVazio icone={Building2} titulo={`${nomeExibicao(empresa)} ainda não pode emitir ${nome}`}
          acao={<Button variante="primario" asChild><Link to={`${base}/empresas/${empresa.id}?empresa=${empresa.id}`}>Completar cadastro</Link></Button>}>
          {empresa.emite ? empresa.pendencias.join(" ") : `Ligue a emissão de ${nome} desta empresa.`}
        </EstadoVazio>
      )}
      {travada && (
        <EstadoVazio icone={Building2} titulo={`Esta ${nome} já foi enviada à SEFAZ`}
          acao={<Button asChild><Link to={`${base}?empresa=${empresa?.id ?? ""}`}>Ver as notas</Link></Button>}>
          Só o rascunho e a nota rejeitada podem ser editados.
        </EstadoVazio>
      )}
      {empresa?.pronta && !travada && !(notaId && salva.isLoading) && (
        <div className="grid items-start gap-4 lg:grid-cols-[1fr_280px]">
          <div className="min-w-0 space-y-4">
            {situacaoSalva === "rejeitada" && (
              <Aviso tom="erro">
                <strong>A SEFAZ rejeitou a nota nº {salva.data?.numero}:</strong> {salva.data?.c_stat} {salva.data?.mensagem}
                {" "}Corrija abaixo e emita de novo: o número continua o mesmo.
              </Aviso>
            )}
            {situacaoSalva === "rascunho" && <Aviso tom="info">Rascunho salvo: ainda não foi enviado à SEFAZ e não gastou número.</Aviso>}

            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <div className="text-xs text-texto-2">Emitente</div>
              <div className="font-medium">{empresa.razao_social}</div>
              <div className="text-sm text-texto-2">{formatarDoc(empresa.cnpj)} · IE {empresa.inscricao_estadual} · {empresa.crt === "4" ? "MEI" : "Simples Nacional"} · {ufEmitente}</div>
            </section>

            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">1 · Operação</h2>
              <div className="grid gap-3 sm:grid-cols-2">
                <Campo rotulo="Tipo de operação" obrigatorio ajuda={op.tipo === 0 ? "Nota de entrada emitida pela própria empresa." : undefined}>
                  {(p) => (
                    <Select {...p} value={operacao} onChange={(e) => escolherOperacao(e.target.value)}>
                      {grupos.map((g) => (
                        <optgroup key={g} label={g}>
                          {operacoes.filter((o) => o.grupo === g).map((o) => <option key={o.id} value={o.id}>{o.rotulo}</option>)}
                        </optgroup>
                      ))}
                    </Select>
                  )}
                </Campo>
                <Campo rotulo="Natureza da operação" obrigatorio ajuda="O texto que sai na nota. Muda sozinho com o tipo; dá para ajustar.">
                  {(p) => <Input {...p} value={natureza} maxLength={60} onChange={(e) => setNatureza(e.target.value)} />}
                </Campo>
                {op.referencia !== "nao" && (
                  <Campo rotulo="Chave da nota de origem" obrigatorio={op.referencia === "obrigatoria"} className="sm:col-span-2"
                    ajuda={op.referencia === "obrigatoria" ? "A devolução precisa citar a nota que está sendo devolvida (44 dígitos)." : "Opcional: a nota que deu origem a esta."}
                    erro={referenciada && apenasDigitos(referenciada).length !== 44 ? "A chave tem 44 dígitos." : undefined}>
                    {(p) => <Input {...p} inputMode="numeric" value={referenciada} onChange={(e) => setReferenciada(apenasDigitos(e.target.value).slice(0, 44))} className="font-num" />}
                  </Campo>
                )}
              </div>
            </section>

            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">2 · {modelo === 65 ? "Consumidor" : op.tipo === 0 ? "Remetente" : "Destinatário"}</h2>
              {modelo === 65 && (
                <label className="mb-3 flex items-center gap-2 text-sm font-medium">
                  <input type="checkbox" className="size-4 accent-destaque" checked={semConsumidor} onChange={(e) => setSemConsumidor(e.target.checked)} />
                  Consumidor não identificado
                </label>
              )}
              {(modelo === 55 || !semConsumidor) && (
                <BuscaCliente aoEscolher={usarCliente} />
              )}
              {(modelo === 55 || !semConsumidor) && (
                <div className="grid grid-cols-6 gap-3">
                  <Campo rotulo="CNPJ ou CPF" obrigatorio={modelo === 55} erro={erroDoc} className="col-span-6 sm:col-span-3">
                    {(p) => (
                      <div className="flex gap-2">
                        <Input {...p} inputMode="numeric" value={dest.documento} className="font-num"
                          onChange={(e) => {
                            const d = apenasDigitos(e.target.value).slice(0, 14);
                            setDest((x) => ({ ...x, documento: d, indicador: d.length === 11 && x.indicador !== "1" ? "9" : x.indicador }));
                          }} />
                        {docDest.length === 14 && (
                          <Button type="button" disabled={consultarDoc.isPending || !!erroDoc} onClick={() => consultarDoc.mutate()} aria-label="Buscar os dados do CNPJ">
                            {consultarDoc.isPending ? <Loader2 className="animate-spin" /> : <Search />} Buscar
                          </Button>
                        )}
                      </div>
                    )}
                  </Campo>
                  <Campo rotulo="Situação no ICMS" className="col-span-6 sm:col-span-3"
                    ajuda={ehCpf ? "Pessoa física: não contribuinte, salvo produtor rural com inscrição estadual." : undefined}>
                    {(p) => (
                      <Select {...p} value={dest.indicador} onChange={(e) => setDest({ ...dest, indicador: e.target.value as Destino["indicador"] })}>
                        <option value="9">Não contribuinte (sem inscrição estadual)</option>
                        <option value="1">{ehCpf ? "Produtor rural com inscrição estadual" : "Contribuinte do ICMS (com inscrição estadual)"}</option>
                        {!ehCpf && <option value="2">Isento de inscrição estadual</option>}
                      </Select>
                    )}
                  </Campo>
                  {dest.indicador === "1" && (
                    <Campo rotulo="Inscrição estadual" obrigatorio className="col-span-6 sm:col-span-3">
                      {(p) => <Input {...p} value={dest.inscricao_estadual} onChange={(e) => setDest({ ...dest, inscricao_estadual: e.target.value })} />}
                    </Campo>
                  )}
                  <Campo rotulo="Nome ou razão social" obrigatorio={modelo === 55} className="col-span-6">
                    {(p) => <Input {...p} value={dest.nome} maxLength={60} onChange={(e) => setDest({ ...dest, nome: e.target.value })} />}
                  </Campo>
                  <Campo rotulo="CEP" obrigatorio={modelo === 55} className="col-span-6 sm:col-span-2">
                    {(p) => <Input {...p} inputMode="numeric" value={mascararCep(dest.cep)} onChange={(e) => setDest({ ...dest, cep: apenasDigitos(e.target.value) })} />}
                  </Campo>
                  <CamposMunicipio codigo={dest.codigo_municipio} uf={dest.uf} nome={dest.municipio} obrigatorio={modelo === 55}
                    classeUf="col-span-2 sm:col-span-1" classeMunicipio="col-span-4 sm:col-span-3"
                    aoMudar={(m) => setDest((d) => ({ ...d, codigo_municipio: m.codigo, municipio: m.nome, uf: m.uf }))} />
                  <Campo rotulo="Logradouro" obrigatorio={modelo === 55} className="col-span-6 sm:col-span-4">
                    {(p) => <Input {...p} value={dest.logradouro} onChange={(e) => setDest({ ...dest, logradouro: e.target.value })} />}
                  </Campo>
                  <Campo rotulo="Número" obrigatorio={modelo === 55} className="col-span-2">
                    {(p) => <Input {...p} value={dest.numero} onChange={(e) => setDest({ ...dest, numero: e.target.value })} />}
                  </Campo>
                  <Campo rotulo="Bairro" obrigatorio={modelo === 55} className="col-span-4 sm:col-span-3">
                    {(p) => <Input {...p} value={dest.bairro} onChange={(e) => setDest({ ...dest, bairro: e.target.value })} />}
                  </Campo>
                  <Campo rotulo="Complemento" className="col-span-6 sm:col-span-3">
                    {(p) => <Input {...p} value={dest.complemento} onChange={(e) => setDest({ ...dest, complemento: e.target.value })} />}
                  </Campo>
                </div>
              )}
              {outroEstado && <p className="mt-3 text-xs text-texto-2">Destino em outro estado ({dest.uf}): os CFOPs passaram para a versão interestadual.</p>}
              {(modelo === 55 || !semConsumidor) && docDest.length >= 11 && !erroDoc && dest.nome.trim() && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button type="button" disabled={salvarCliente.isPending} onClick={() => salvarCliente.mutate()}>
                    {salvarCliente.isPending ? <Loader2 className="animate-spin" /> : <UserPlus />}
                    {clienteSalvo && clienteSalvo.documento === docDest ? "Atualizar cliente salvo" : "Salvar cliente"}
                  </Button>
                  <span className="text-xs text-texto-2">Fica em Produtos e clientes para as próximas notas.</span>
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-1 text-base font-bold">3 · Itens</h2>
              <p className="mb-2 text-xs text-texto-2">NCM: digite o código ou o nome do produto. CFOP e CSOSN vêm da operação; confirme com o contador. MEI usa CSOSN 102{modelo === 55 ? " ou 400" : ""}.</p>
              {itens.map((item, i) => (
                <div key={i} className="mt-3 rounded-xl border border-borda p-3">
                  <BuscaProduto apiBase={apiBase} empresaId={empresa.id} aoEscolher={(p) => usarProduto(i, p)} />
                  <div className="grid gap-3 sm:grid-cols-4">
                    <Campo rotulo="Código" obrigatorio>{(p) => <Input {...p} value={item.codigo} onChange={(e) => mudarItem(i, "codigo", e.target.value)} />}</Campo>
                    <Campo rotulo="Descrição" obrigatorio className="sm:col-span-3">{(p) => <Input {...p} value={item.descricao} maxLength={120} onChange={(e) => mudarItem(i, "descricao", e.target.value)} />}</Campo>
                    <CampoNcm apiBase={apiBase} valor={item.ncm} aoMudar={(v) => mudarItem(i, "ncm", v)} className="sm:col-span-2" />
                    <CampoCfop valor={item.cfop} entrada={op.tipo === 0} aoMudar={(v) => mudarItem(i, "cfop", v)} />
                    <Campo rotulo="CSOSN" obrigatorio>
                      {(p) => (
                        <Select {...p} value={item.csosn} onChange={(e) => mudarItem(i, "csosn", e.target.value)}>
                          {CSOSN.map(([v, r]) => <option key={v} value={v}>{r}</option>)}
                        </Select>
                      )}
                    </Campo>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <Campo rotulo="Unidade">{(p) => <Input {...p} value={item.unidade} maxLength={6} onChange={(e) => mudarItem(i, "unidade", e.target.value.toUpperCase())} />}</Campo>
                    <Campo rotulo="Quantidade" obrigatorio>{(p) => <Input {...p} type="number" min="0" step="0.0001" value={item.quantidade} onChange={(e) => mudarItem(i, "quantidade", e.target.value)} />}</Campo>
                    <Campo rotulo="Valor unitário" obrigatorio>{(p) => <Input {...p} type="number" min="0" step="0.01" value={item.valor_unitario} onChange={(e) => mudarItem(i, "valor_unitario", e.target.value)} />}</Campo>
                    <Campo rotulo="Desconto">{(p) => <Input {...p} type="number" min="0" step="0.01" value={item.desconto} onChange={(e) => mudarItem(i, "desconto", e.target.value)} />}</Campo>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button type="button" variante="fantasma" disabled={!item.descricao.trim()} onClick={() => setProdutoDoItem(i)}><PackagePlus /> Salvar como produto</Button>
                    {itens.length > 1 && <Button type="button" variante="fantasma" onClick={() => setItens(itens.filter((_, idx) => idx !== i))}><Trash2 /> Remover item</Button>}
                  </div>
                </div>
              ))}
              <Button type="button" className="mt-3" onClick={() => setItens([...itens, { ...ITEM_VAZIO, cfop: cfopPara(op.cfop, outroEstado), csosn: op.csosn ?? "102" }])}><Plus /> Adicionar item</Button>
            </section>

            {modelo === 55 && (
              <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
                <h2 className="mb-3 text-base font-bold">4 · Frete e transporte</h2>
                <div className="grid gap-3 sm:grid-cols-3">
                  <Campo rotulo="Modalidade do frete" obrigatorio className="sm:col-span-3">
                    {(p) => (
                      <Select {...p} value={frete.modalidade} onChange={(e) => setF("modalidade", e.target.value)}>
                        {MODALIDADES.map(([v, r]) => <option key={v} value={v}>{v} · {r}</option>)}
                      </Select>
                    )}
                  </Campo>
                  {temFrete && (
                    <>
                      <Campo rotulo="Valor do frete" ajuda="Entra no total da nota, dividido entre os itens.">
                        {(p) => <Input {...p} type="number" min="0" step="0.01" value={frete.valor_frete} onChange={(e) => setF("valor_frete", e.target.value)} />}
                      </Campo>
                      <Campo rotulo="Valor do seguro">{(p) => <Input {...p} type="number" min="0" step="0.01" value={frete.valor_seguro} onChange={(e) => setF("valor_seguro", e.target.value)} />}</Campo>
                    </>
                  )}
                </div>
                {temFrete && (
                  <div className="mt-3 space-y-3">
                    <Recolhivel titulo="Transportadora e veículo" forcar={!!(frete.t_documento || frete.t_nome || frete.placa)}
                      resumo={frete.t_nome || frete.t_documento ? `${frete.t_nome || formatarDoc(frete.t_documento)}${frete.placa ? ` · placa ${frete.placa}` : ""}` : "Opcional: quem leva a mercadoria."}>
                      <div className="grid grid-cols-6 gap-3">
                        <Campo rotulo="CNPJ ou CPF" className="col-span-6 sm:col-span-2"
                          erro={apenasDigitos(frete.t_documento).length >= 11 && !documentoValido(frete.t_documento) ? "CPF ou CNPJ inválido." : undefined}>
                          {(p) => <Input {...p} inputMode="numeric" value={frete.t_documento} className="font-num" onChange={(e) => setF("t_documento", apenasDigitos(e.target.value).slice(0, 14))} />}
                        </Campo>
                        <Campo rotulo="Nome ou razão social" className="col-span-6 sm:col-span-4">{(p) => <Input {...p} value={frete.t_nome} maxLength={60} onChange={(e) => setF("t_nome", e.target.value)} />}</Campo>
                        <Campo rotulo="Inscrição estadual" className="col-span-6 sm:col-span-2">{(p) => <Input {...p} value={frete.t_ie} onChange={(e) => setF("t_ie", e.target.value)} />}</Campo>
                        <Campo rotulo="Endereço" className="col-span-6 sm:col-span-4">{(p) => <Input {...p} value={frete.t_endereco} maxLength={60} onChange={(e) => setF("t_endereco", e.target.value)} />}</Campo>
                        <CamposMunicipio codigo={frete.t_cod} uf={frete.t_uf} nome={frete.t_municipio}
                          classeUf="col-span-2" classeMunicipio="col-span-4"
                          aoMudar={(m) => setFrete((f) => ({ ...f, t_cod: m.codigo, t_municipio: m.nome, t_uf: m.uf }))} />
                        <Campo rotulo="Placa do veículo" className="col-span-4" ajuda={outroEstado ? "Em operação interestadual a placa não vai na nota (regra da SEFAZ)." : undefined}>
                          {(p) => <Input {...p} value={frete.placa} maxLength={8} onChange={(e) => setF("placa", e.target.value.toUpperCase())} />}
                        </Campo>
                        <Campo rotulo="UF da placa" className="col-span-2">
                          {(p) => <Select {...p} value={frete.placa_uf} onChange={(e) => setF("placa_uf", e.target.value)}><option value="">—</option>{UFS.map((u) => <option key={u}>{u}</option>)}</Select>}
                        </Campo>
                      </div>
                    </Recolhivel>
                    <Recolhivel titulo="Volumes" forcar={!!(frete.v_quantidade || frete.v_peso_bruto)}
                      resumo={frete.v_quantidade ? `${frete.v_quantidade} ${frete.v_especie || "volume(s)"}${frete.v_peso_bruto ? ` · ${frete.v_peso_bruto} kg` : ""}` : "Opcional: quantidade, espécie e peso."}>
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                        <Campo rotulo="Quantidade">{(p) => <Input {...p} type="number" min="0" step="1" value={frete.v_quantidade} onChange={(e) => setF("v_quantidade", e.target.value)} />}</Campo>
                        <Campo rotulo="Espécie" ajuda="Ex.: caixa, fardo, palete.">{(p) => <Input {...p} value={frete.v_especie} onChange={(e) => setF("v_especie", e.target.value)} />}</Campo>
                        <Campo rotulo="Marca">{(p) => <Input {...p} value={frete.v_marca} onChange={(e) => setF("v_marca", e.target.value)} />}</Campo>
                        <Campo rotulo="Numeração">{(p) => <Input {...p} value={frete.v_numeracao} onChange={(e) => setF("v_numeracao", e.target.value)} />}</Campo>
                        <Campo rotulo="Peso líquido (kg)">{(p) => <Input {...p} type="number" min="0" step="0.001" value={frete.v_peso_liquido} onChange={(e) => setF("v_peso_liquido", e.target.value)} />}</Campo>
                        <Campo rotulo="Peso bruto (kg)">{(p) => <Input {...p} type="number" min="0" step="0.001" value={frete.v_peso_bruto} onChange={(e) => setF("v_peso_bruto", e.target.value)} />}</Campo>
                      </div>
                    </Recolhivel>
                  </div>
                )}
              </section>
            )}

            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">{modelo === 55 ? 5 : 4} · Pagamento</h2>
              <Campo rotulo="Forma" obrigatorio>
                {(p) => (
                  <Select {...p} value={forma} onChange={(e) => setForma(e.target.value)}>
                    {PAGAMENTOS.map(([id, rotulo]) => <option key={id} value={id}>{id} · {rotulo}</option>)}
                  </Select>
                )}
              </Campo>
            </section>
            <section className="rounded-2xl border border-borda bg-superficie p-4 shadow-1">
              <h2 className="mb-3 text-base font-bold">{modelo === 55 ? 6 : 5} · Informações complementares</h2>
              <Campo rotulo="Texto que vai na nota">{(p) => <textarea {...p} rows={3} value={informacoes} onChange={(e) => setInformacoes(e.target.value)} className={estiloTexto} />}</Campo>
            </section>
          </div>

          <aside className="rounded-2xl border border-borda bg-superficie p-4 shadow-1 lg:sticky lg:top-4">
            <h2 className="mb-3 text-base font-bold">Resumo</h2>
            <dl className="space-y-1.5 text-sm">
              <div className="flex justify-between"><dt className="text-texto-2">Produtos</dt><dd className="font-num">{moeda(produtos)}</dd></div>
              {descontos > 0 && <div className="flex justify-between"><dt className="text-texto-2">Descontos</dt><dd className="font-num">− {moeda(descontos)}</dd></div>}
              {vFrete > 0 && <div className="flex justify-between"><dt className="text-texto-2">Frete</dt><dd className="font-num">{moeda(vFrete)}</dd></div>}
              {vSeguro > 0 && <div className="flex justify-between"><dt className="text-texto-2">Seguro</dt><dd className="font-num">{moeda(vSeguro)}</dd></div>}
              <div className="flex justify-between border-t border-borda pt-1.5"><dt className="font-medium">Total da nota</dt><dd className="font-num font-bold">{moeda(total)}</dd></div>
            </dl>
            <div className="mt-4 flex flex-col gap-2">
              <Button variante="primario" disabled={ocupado} onClick={() => { setErroEnvio(null); setRevisando(true); }}>
                {situacaoSalva === "rejeitada" ? "Revisar e emitir de novo" : "Revisar e emitir"}
              </Button>
              <Button disabled={ocupado} onClick={() => salvar.mutate()}>
                {salvar.isPending ? <Loader2 className="animate-spin" /> : <Save />} {situacaoSalva === "rejeitada" ? "Salvar correções" : "Salvar rascunho"}
              </Button>
              <Button variante="fantasma" disabled={validar.isPending} onClick={() => validar.mutate()}>{validar.isPending && <Loader2 className="animate-spin" />} Validar sem enviar</Button>
            </div>
            {empresa.ambiente === "producao"
              ? <p className="mt-3 text-xs font-medium text-texto">Produção: a nota tem valor fiscal.</p>
              : <p className="mt-3 text-xs text-rejeitada">Homologação: a nota não terá valor fiscal.</p>}
          </aside>
        </div>
      )}
      <Dialog open={revisando} onOpenChange={(v) => !emitir.isPending && setRevisando(v)}>
        <DialogContent titulo={`Emitir ${nome}`} descricao={empresa?.ambiente === "producao"
          ? "Confira antes de enviar à SEFAZ. Em produção a nota tem valor fiscal. Se der erro, ela fica salva para corrigir e emitir de novo."
          : "Confira antes de enviar à SEFAZ de homologação (sem valor fiscal). A nota fica salva: se der erro, dá para corrigir e emitir de novo."}>
          <dl className="space-y-1 text-sm">
            <div className="flex justify-between gap-3"><dt className="text-texto-2">Operação</dt><dd className="text-right">{op.rotulo}</dd></div>
            {!(modelo === 65 && semConsumidor) && <div className="flex justify-between gap-3"><dt className="text-texto-2">{op.tipo === 0 ? "Remetente" : "Destinatário"}</dt><dd className="text-right">{dest.nome || "—"}{docDest && ` · ${formatarDoc(docDest)}`}</dd></div>}
            <div className="flex justify-between gap-3"><dt className="text-texto-2">Itens</dt><dd>{itens.length}</dd></div>
            {temFrete && <div className="flex justify-between gap-3"><dt className="text-texto-2">Frete</dt><dd className="text-right">{MODALIDADES.find(([v]) => v === frete.modalidade)?.[1]}{vFrete > 0 && ` · ${moeda(vFrete)}`}</dd></div>}
            <div className="flex justify-between gap-3 border-t border-borda pt-1"><dt className="font-medium">Total</dt><dd className="font-num font-bold">{moeda(total)}</dd></div>
            <div className="flex justify-between gap-3"><dt className="text-texto-2">Ambiente</dt>
              <dd className={empresa?.ambiente === "producao" ? "font-medium" : "text-rejeitada"}>{empresa?.ambiente === "producao" ? "Produção (com valor fiscal)" : "Homologação (sem valor fiscal)"}</dd></div>
          </dl>
          {erroEnvio && <div className="mt-3"><Aviso tom="erro">{erroEnvio} A nota continua salva: feche, corrija e emita de novo.</Aviso></div>}
          <div className="mt-4 flex justify-end gap-2">
            <Button onClick={() => setRevisando(false)} disabled={emitir.isPending}>Voltar e editar</Button>
            <Button variante="primario" disabled={emitir.isPending} onClick={() => emitir.mutate()}>{emitir.isPending && <Loader2 className="animate-spin" />} Emitir nota</Button>
          </div>
        </DialogContent>
      </Dialog>
      {empresa && (
        <JanelaProduto modelo={modelo} empresaId={empresa.id} produto={null} aberta={produtoDoItem !== null}
          aoFechar={() => setProdutoDoItem(null)}
          inicial={produtoDoItem !== null && itens[produtoDoItem] ? (() => {
            const it = itens[produtoDoItem];
            return { codigo: it.codigo, descricao: it.descricao, ncm: it.ncm, unidade: it.unidade || "UN", valor_unitario: String(it.valor_unitario || ""),
              csosn: it.csosn, origem: it.origem || "0", cest: it.cest ?? "", gtin: it.ean ?? "" };
          })() : undefined}
          aoSalvar={(p) => { if (produtoDoItem !== null) setItens((atual) => atual.map((x, idx) => idx === produtoDoItem ? { ...x, codigo: p.codigo } : x)); }} />
      )}
    </>
  );
}

/** Cliente salvo (o mesmo cadastro dos tomadores), pelo nome ou pelo documento. */
function BuscaCliente({ aoEscolher }: { aoEscolher: (t: Tomador) => void }) {
  const [texto, setTexto] = useState("");
  const busca = useAtraso(texto.trim());
  const q = useQuery({
    queryKey: ["emissor", "tomadores", busca],
    queryFn: () => api<Tomador[]>(`/api/emissor/tomadores?q=${encodeURIComponent(busca)}`),
    enabled: busca.length >= 2,
  });
  const lista = (q.data ?? []).slice(0, 20);
  const opcoes: OpcaoBusca[] = lista.map((t) => ({
    valor: String(t.id), rotulo: t.nome,
    detalhe: [t.documento.startsWith("EX") ? "Exterior" : formatarDoc(t.documento), t.municipio && `${t.municipio}/${t.uf ?? ""}`].filter(Boolean).join(" · "),
  }));
  return (
    <Campo rotulo="Buscar cliente salvo" className="mb-3" ajuda="Ou preencha abaixo e salve o cliente novo.">
      {(p) => (
        <CampoBusca {...p} texto={texto} placeholder="Nome, CNPJ ou CPF" carregando={q.isFetching} opcoes={opcoes}
          vazio="Nenhum cliente salvo com isso."
          aoDigitar={setTexto}
          aoEscolher={(o) => { const t = lista.find((x) => String(x.id) === o.valor); if (t) { aoEscolher(t); setTexto(""); } }} />
      )}
    </Campo>
  );
}

/** Produto cadastrado da empresa: preenche o item. */
function BuscaProduto({ apiBase, empresaId, aoEscolher }: { apiBase: string; empresaId: number; aoEscolher: (p: ProdutoNfe) => void }) {
  const [texto, setTexto] = useState("");
  const busca = useAtraso(texto.trim());
  const q = useQuery({
    queryKey: ["emissor-mercadoria", "produtos", empresaId, busca, "ativos"],
    queryFn: () => api<ProdutoNfe[]>(`${apiBase}/empresas/${empresaId}/produtos?ativos=true&q=${encodeURIComponent(busca)}`),
    enabled: busca.length >= 1,
  });
  const lista = (q.data ?? []).slice(0, 20);
  const opcoes: OpcaoBusca[] = lista.map((p) => ({
    valor: String(p.id), rotulo: `${p.codigo} · ${p.descricao}`,
    detalhe: [`NCM ${p.ncm}`, p.unidade, p.valor_unitario != null ? moeda(p.valor_unitario) : null].filter(Boolean).join(" · "),
  }));
  return (
    <Campo rotulo="Buscar produto cadastrado" className="mb-3">
      {(p) => (
        <CampoBusca {...p} texto={texto} placeholder="Nome, código ou código de barras" carregando={q.isFetching} opcoes={opcoes}
          vazio="Nenhum produto com isso. Preencha o item e salve como produto."
          aoDigitar={setTexto}
          aoEscolher={(o) => { const x = lista.find((y) => String(y.id) === o.valor); if (x) { aoEscolher(x); setTexto(""); } }} />
      )}
    </Campo>
  );
}

interface SugestaoNcm { ncm: string; ncm_formatado: string; descricao: string | null; contexto: string | null }

function useAtraso<T>(valor: T, ms = 300) {
  const [v, setV] = useState(valor);
  useEffect(() => { const t = setTimeout(() => setV(valor), ms); return () => clearTimeout(t); }, [valor, ms]);
  return v;
}

/** NCM pelo código ou pelo nome do produto (tabela oficial), com a descrição embaixo. */
export function CampoNcm({ apiBase, valor, aoMudar, className }: { apiBase: string; valor: string; aoMudar: (v: string) => void; className?: string }) {
  const [texto, setTexto] = useState(valor);
  const [descricao, setDescricao] = useState<string | null>(null);
  useEffect(() => { if (apenasDigitos(texto) !== valor && valor) setTexto(valor); }, [valor]);
  const busca = useAtraso(texto.trim());
  const q = useQuery({
    queryKey: ["emissor-mercadoria", "ncm", busca],
    queryFn: () => api<SugestaoNcm[]>(`${apiBase}/ncm?q=${encodeURIComponent(busca)}`),
    enabled: busca.length >= 2,
    staleTime: Infinity,
  });
  // descrição do NCM já preenchido (rascunho, item copiado)
  const atual = useQuery({
    queryKey: ["emissor-mercadoria", "ncm", valor],
    queryFn: () => api<SugestaoNcm[]>(`${apiBase}/ncm?q=${valor}`),
    enabled: valor.length === 8 && !descricao,
    staleTime: Infinity,
  });
  const desc = descricao ?? atual.data?.find((s) => s.ncm === valor)?.descricao ?? null;
  const opcoes: OpcaoBusca[] = (q.data ?? []).map((s) => ({
    valor: s.ncm, rotulo: s.ncm_formatado,
    detalhe: [s.contexto, s.descricao].filter(Boolean).join(" › ").replace(/^-+\s*/, ""),
  }));
  const invalido = valor.length > 0 && valor.length !== 8;
  return (
    <Campo rotulo="NCM" obrigatorio className={className} erro={invalido ? "O NCM tem 8 dígitos: escolha na lista." : undefined}
      ajuda={desc ? desc.replace(/^-+\s*/, "") : "Digite o código ou o nome do produto."}>
      {(p) => (
        <CampoBusca {...p} texto={texto} placeholder="Ex.: 19020000 ou macarrão" carregando={q.isFetching}
          opcoes={opcoes} vazio="Nenhum NCM com isso. Tente outra palavra."
          aoDigitar={(t) => { setTexto(t); setDescricao(null); const d = apenasDigitos(t); if (/^[\d.\s-]+$/.test(t) && d.length === 8) aoMudar(d); else if (!d.length) aoMudar(""); }}
          aoEscolher={(o) => { setTexto(o.valor); setDescricao(o.detalhe ?? null); aoMudar(o.valor); }} />
      )}
    </Campo>
  );
}

/** CFOP escolhido na lista (código ou palavras), filtrado pelo sentido da operação. */
function CampoCfop({ valor, entrada, aoMudar }: { valor: string; entrada: boolean; aoMudar: (v: string) => void }) {
  const [texto, setTexto] = useState(valor);
  useEffect(() => { setTexto(valor); }, [valor]);
  const t = texto.trim().toLowerCase();
  const opcoes: OpcaoBusca[] = CFOPS
    .filter((c) => (entrada ? /^[12]/ : /^[567]/).test(c.codigo))
    .filter((c) => !t || c.codigo.startsWith(apenasDigitos(t) || "§") || t.split(/\s+/).every((p) => c.descricao.toLowerCase().includes(p)))
    .slice(0, 40)
    .map((c) => ({ valor: c.codigo, rotulo: c.codigo, detalhe: c.descricao }));
  const desc = descricaoCfop(valor);
  return (
    <Campo rotulo="CFOP" obrigatorio ajuda={desc ?? (valor.length === 4 ? "CFOP fora da lista: confira com o contador." : "Código ou palavras, ex.: venda.")}>
      {(p) => (
        <CampoBusca {...p} texto={texto} opcoes={opcoes} className="font-num"
          aoDigitar={(x) => { setTexto(x); const d = apenasDigitos(x); if (d.length === 4 && /^\d+$/.test(x.trim())) aoMudar(d); }}
          aoEscolher={(o) => { setTexto(o.valor); aoMudar(o.valor); }}
          aoSair={() => { if (apenasDigitos(texto).length !== 4) setTexto(valor); }} />
      )}
    </Campo>
  );
}
