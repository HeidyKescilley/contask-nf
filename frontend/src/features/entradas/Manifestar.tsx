import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Campo, Input, Select } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { useManifesto, type ConfigIcms } from "@/lib/icms";
import { ManifestacaoSefaz } from "./ManifestacaoSefaz";

/** Nota com o manifesto interno (destinação e data de chegada): da aba Notas ou da aba DIFAL, ST e antecipação. */
export interface NotaComManifesto {
  id: number;
  manifestacao?: string | null;
  manifesto: { destinacao: string; data_chegada: string } | null;
}

/** Manifesto em lote: a mesma destinação (e, se informada, a mesma data de chegada) para as notas marcadas. */
export function Manifestar({ aberto, fechar, empresaId, c, notas, aoSalvar }: {
  aberto: boolean; fechar: () => void; empresaId: number; c: Pick<ConfigIcms, "destinacoes" | "destinacao_padrao">;
  notas: NotaComManifesto[]; aoSalvar: () => void;
}) {
  const m = useManifesto(empresaId);
  const [destinacao, setDestinacao] = useState("");
  const [chegada, setChegada] = useState("");
  useEffect(() => {
    if (!aberto) return;
    const ja = notas.find((n) => n.manifesto)?.manifesto;
    setDestinacao(ja?.destinacao ?? c.destinacao_padrao ?? "");
    setChegada(notas.length === 1 ? notas[0].manifesto?.data_chegada ?? "" : "");
  }, [aberto]); // eslint-disable-line react-hooks/exhaustive-deps
  const ok = () => { aoSalvar(); fechar(); };
  const ids = notas.map((n) => n.id);
  return (
    <Dialog open={aberto} onOpenChange={(o) => !o && fechar()}>
      <DialogContent titulo={`Destinação e manifestação de ${notas.length} ${notas.length === 1 ? "nota" : "notas"}`}
        descricao="A destinação muda o cálculo de cada item. A data de chegada é o fato gerador e decide o mês da guia.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); m.mutate({ notas: ids, destinacao, data_chegada: chegada || null }, { onSuccess: ok }); }}>
          <Campo rotulo="Destinação da mercadoria" obrigatorio>
            {(p) => <Select {...p} required value={destinacao} onChange={(e) => setDestinacao(e.target.value)}>
              <option value="" disabled>Escolha</option>{c.destinacoes.map((d) => <option key={d.id} value={d.id}>{d.rotulo}</option>)}</Select>}
          </Campo>
          <Campo rotulo="Data de chegada" ajuda={notas.length > 1 ? "Vazio: mantém a chegada já marcada ou usa a emissão de cada nota." : "Vazio: a data de emissão da nota."}>
            {(p) => <Input {...p} type="date" value={chegada} onChange={(e) => setChegada(e.target.value)} />}
          </Campo>
          <p className="text-xs text-texto-2">Um item pode ter destinação própria depois, no detalhe da nota.</p>
          <div className="flex flex-wrap justify-end gap-2 pt-2">
            {notas.some((n) => n.manifesto) && (
              <Button type="button" variante="fantasma" disabled={m.isPending} onClick={() => m.mutate({ notas: ids, destinacao: null, data_chegada: null }, { onSuccess: ok })}>Tirar o manifesto</Button>
            )}
            <Button type="button" onClick={fechar}>Cancelar</Button>
            <Button type="submit" variante="primario" disabled={m.isPending || !destinacao}>{m.isPending && <Loader2 className="animate-spin" aria-hidden />}Salvar manifesto</Button>
          </div>
        </form>
        <ManifestacaoSefaz notas={ids} atual={notas.length === 1 ? notas[0].manifestacao : undefined} />
      </DialogContent>
    </Dialog>
  );
}
