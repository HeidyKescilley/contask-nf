import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { EstadoErro, Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { Aviso, Campo, Select } from "@/components/ui/campos";
import { useConfigIcms, useSalvarConfigIcms, type ConfigIcms } from "@/lib/icms";
import { Painel } from "@/features/empresas/Passos";

const sim = (v: boolean | null) => (v === null ? "" : v ? "sim" : "nao");
const valor = (v: string) => (v === "" ? null : v === "sim");

/** Ajustes do ICMS na entrada: no cadastro da empresa e na tela de DIFAL, ST e antecipação. */
export function FormAjustesIcms({ empresaId, c, aoSalvar, aoCancelar }: {
  empresaId: number; c: ConfigIcms; aoSalvar?: () => void; aoCancelar?: () => void;
}) {
  const salvar = useSalvarConfigIcms(empresaId);
  const [f, setF] = useState(c);
  useEffect(() => setF(c), [c]);
  const mudou = JSON.stringify(f) !== JSON.stringify(c);
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); salvar.mutate(f, { onSuccess: () => aoSalvar?.() }); }}>
      <Campo rotulo="Contribuinte do ICMS" ajuda={c.sugestao_contribuinte.texto}>
        {(p) => <Select {...p} value={sim(f.contribuinte)} onChange={(e) => setF({ ...f, contribuinte: valor(e.target.value) })}>
          {f.contribuinte === null && <option value="">Ainda não confirmado</option>}
          <option value="sim">Sim, tem inscrição estadual</option><option value="nao">Não</option></Select>}
      </Campo>
      <Campo rotulo="Simples Nacional" ajuda={c.simples_cadastro === null ? "O cadastro não diz." : `Pelo cadastro: ${c.simples_cadastro ? "optante" : "não optante"}.`}>
        {(p) => <Select {...p} value={sim(f.simples)} onChange={(e) => setF({ ...f, simples: valor(e.target.value) })}>
          <option value="">Usar o cadastro</option><option value="sim">Optante</option><option value="nao">Não optante</option></Select>}
      </Campo>
      <Campo rotulo="Destinação padrão das notas"
        ajuda="Já vem marcada no manifesto em lote. Na sugestão automática, cada item é sugerido pelo CFOP do fornecedor (transferência, devolução, remessa) e, nas compras, pelo NCM do item comparado com a atividade da empresa.">
        {(p) => <Select {...p} value={f.destinacao_padrao ?? ""} onChange={(e) => setF({ ...f, destinacao_padrao: e.target.value || null })}>
          <option value="">Sugestão automática</option>{c.destinacoes.map((d) => <option key={d.id} value={d.id}>{d.rotulo}</option>)}</Select>}
      </Campo>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-destaque" checked={f.antecipacao} onChange={(e) => setF({ ...f, antecipacao: e.target.checked })} />
        <span><strong>Paga antecipação parcial do ICMS</strong>
          <span className="block text-texto-2">Marque se a Receita do DF cobra da empresa o ICMS antecipado nas compras de outros estados para revenda, de mercadorias sem ST (RICMS-DF, art. 320). Com a marca, o sistema calcula essa antecipação nas notas de revenda.</span></span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-destaque" checked={f.credenciada} onChange={(e) => setF({ ...f, credenciada: e.target.checked })} />
        <span><strong>Credenciada para pagar a ST por quinzena</strong>
          <span className="block text-texto-2">Marque se a empresa tem o credenciamento da Receita do DF para pagar a ST das compras de fora depois da entrada. Sem ele, a guia é uma por nota, na chegada; com ele, uma guia junta as notas de cada quinzena.</span></span>
      </label>
      <div className="flex justify-end gap-2 pt-2">
        {aoCancelar && <Button type="button" onClick={aoCancelar}>Cancelar</Button>}
        <Button type="submit" variante="primario" disabled={salvar.isPending || (!aoCancelar && !mudou)}>
          {salvar.isPending && <Loader2 className="animate-spin" aria-hidden />}Salvar
        </Button>
      </div>
    </form>
  );
}

/** Painel no cadastro da empresa. */
export function PainelIcmsEmpresa({ empresaId }: { empresaId: number }) {
  const config = useConfigIcms(empresaId);
  return (
    <Painel titulo="ICMS na entrada" descricao="Valem para o cálculo de DIFAL, ST e antecipação de todas as NF-e de entrada desta empresa.">
      {config.isLoading && <Esqueleto className="h-48 w-full" />}
      {config.isError && <EstadoErro mensagem={(config.error as Error).message} tentarDeNovo={() => config.refetch()} />}
      {config.data && (
        <>
          {config.data.contribuinte !== null && !config.data.liberado && <div className="mb-4"><Aviso tom="info">{config.data.motivo}</Aviso></div>}
          <FormAjustesIcms empresaId={empresaId} c={config.data} />
          {config.data.liberado && (
            <Link to={`/entradas/icms?empresa=${empresaId}`} className="mt-2 inline-block text-sm font-medium text-destaque hover:underline">Ver DIFAL, ST e antecipação</Link>
          )}
        </>
      )}
    </Painel>
  );
}
