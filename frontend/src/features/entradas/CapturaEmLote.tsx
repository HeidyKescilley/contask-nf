import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, CircleDashed, ListChecks, Loader2, Power, Search, ShieldX } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { confirmar } from "@/components/confirmar";
import { EstadoErro, EstadoVazio, Esqueleto } from "@/components/estados";
import { Selo } from "@/components/selos";
import { Segmentado } from "@/components/ui/abas";
import { Button } from "@/components/ui/button";
import { Aviso, Input } from "@/components/ui/campos";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { AVISO_CIENCIA, type SituacaoCaptura } from "@/lib/entradas";
import { formatarDoc } from "@/lib/formato";
import { cn } from "@/lib/utils";

interface Item { empresa_id: number; nome: string; cnpj: string; ligada: boolean; situacao: SituacaoCaptura; certificado: boolean }
type Filtro = "desligadas" | "ligadas" | "sem";
const normalizar = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const empresasTexto = (n: number) => `${n} empresa${n === 1 ? "" : "s"}`;

/** Liga ou desliga a captura de NF-e de entrada em várias empresas de uma vez. */
export function CapturaEmLote() {
  const [aberto, setAberto] = useState(false);
  return (
    <>
      <Button onClick={() => setAberto(true)}><ListChecks /> Ligar em várias empresas</Button>
      <Dialog open={aberto} onOpenChange={setAberto}>
        <DialogContent largo titulo="Captura de NF-e em várias empresas"
          descricao="Só entram as empresas com certificado e-CNPJ próprio (ou da mesma raiz). Procuração não vale na SEFAZ.">
          {aberto && <Conteudo fechar={() => setAberto(false)} />}
        </DialogContent>
      </Dialog>
    </>
  );
}

function Conteudo({ fechar }: { fechar: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["entradas-captura-geral"], queryFn: () => api<{ empresas: Item[] }>("/api/entradas/captura") });
  const [filtro, setFiltro] = useState<Filtro>("desligadas");
  const [busca, setBusca] = useState("");
  const [marcadas, setMarcadas] = useState<Set<number>>(new Set());
  const grupos = useMemo(() => {
    const t = q.data?.empresas ?? [];
    return {
      desligadas: t.filter((i) => !i.ligada && i.certificado), ligadas: t.filter((i) => i.ligada),
      sem: t.filter((i) => !i.ligada && !i.certificado),
    };
  }, [q.data]);
  const visiveis = grupos[filtro].filter((i) => {
    const t = normalizar(busca.trim()), doc = busca.replace(/[^0-9A-Za-z]/g, "").toUpperCase();
    return !t || normalizar(i.nome).includes(t) || (doc.length > 2 && i.cnpj.includes(doc));
  });
  const escolhidas = visiveis.filter((i) => marcadas.has(i.empresa_id));
  const ligar = filtro === "desligadas";

  const mudar = useMutation({
    mutationFn: (empresas: number[]) =>
      api<{ mudadas: number; sem_certificado: { nome: string }[] }>("/api/entradas/captura", { method: "PUT", body: JSON.stringify({ ligar, empresas }) }),
    onSuccess: (r) => {
      toast.success(ligar ? `Captura ligada em ${empresasTexto(r.mudadas)}. A primeira consulta sai em alguns minutos.` : `Captura desligada em ${empresasTexto(r.mudadas)}.`);
      if (r.sem_certificado.length) toast.warning(`Sem certificado válido: ${r.sem_certificado.map((e) => e.nome).join(", ")}.`);
      for (const k of ["entradas-captura", "entradas-captura-geral", "empresas", "empresa", "fechamento"]) void qc.invalidateQueries({ queryKey: [k] });
      fechar();
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const aplicar = async () => {
    const sim = await confirmar(ligar
      ? { titulo: `Ligar a captura em ${empresasTexto(escolhidas.length)}?`, mensagem: AVISO_CIENCIA, acao: "Ligar e registrar a ciência" }
      : { titulo: `Desligar a captura em ${empresasTexto(escolhidas.length)}?`, acao: "Desligar", perigo: true,
          mensagem: "Nenhuma consulta nem ciência nova será feita para estas empresas. As notas já capturadas continuam no Contask." });
    if (sim) mudar.mutate(escolhidas.map((i) => i.empresa_id));
  };

  if (q.isLoading) return <Esqueleto className="h-72 w-full" />;
  if (q.isError) return <EstadoErro mensagem={(q.error as Error).message} tentarDeNovo={() => void q.refetch()} />;
  const todas = visiveis.length > 0 && escolhidas.length === visiveis.length;
  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <Segmentado rotulo="Empresas" valor={filtro} aoTrocar={(f) => { setFiltro(f); setMarcadas(new Set()); }} itens={[
          { id: "desligadas", rotulo: "Desligadas", contagem: grupos.desligadas.length },
          { id: "ligadas", rotulo: "Ligadas", contagem: grupos.ligadas.length },
          { id: "sem", rotulo: "Sem certificado", contagem: grupos.sem.length },
        ]} />
        <div className="relative sm:w-56">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-texto-2" aria-hidden />
          <Input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Nome ou CNPJ" className="pl-9" aria-label="Buscar empresa" />
        </div>
      </div>
      {filtro === "sem" && grupos.sem.length > 0 && <Aviso tom="info">Envie o certificado e-CNPJ da empresa no cadastro para poder ligar a captura.</Aviso>}
      {visiveis.length === 0 ? (
        <EstadoVazio icone={ListChecks} titulo="Nenhuma empresa aqui">{busca ? "Tente outro nome ou CNPJ." : undefined}</EstadoVazio>
      ) : (
        <div className="overflow-hidden rounded-xl border border-borda">
          {filtro !== "sem" && (
            <label className="flex min-h-11 items-center gap-3 border-b border-borda bg-superficie-2/60 px-3 text-[13px] font-medium">
              <input type="checkbox" className="size-4 accent-destaque" checked={todas} onChange={() => setMarcadas(todas ? new Set() : new Set(visiveis.map((i) => i.empresa_id)))} />
              Marcar todas ({visiveis.length})
            </label>
          )}
          <ul className="max-h-[42dvh] divide-y divide-borda overflow-y-auto">
            {visiveis.map((i) => {
              const nome = <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{i.nome}</span><span className="block font-num text-xs text-texto-2">{formatarDoc(i.cnpj)}</span></span>;
              return (
                <li key={i.empresa_id}>
                  {filtro === "sem" ? (
                    <div className="flex min-h-12 items-center gap-3 px-3 py-2">
                      <ShieldX className="size-4 shrink-0 text-texto-2" aria-hidden />{nome}
                      <Link to={`/empresas/${i.empresa_id}`} onClick={fechar} className="shrink-0 text-sm font-medium text-destaque hover:underline">Enviar certificado</Link>
                    </div>
                  ) : (
                    <label className={cn("flex min-h-12 cursor-pointer items-center gap-3 px-3 py-2 hover:bg-superficie-2/50", marcadas.has(i.empresa_id) && "bg-destaque-suave/50")}>
                      <input type="checkbox" className="size-4 shrink-0 accent-destaque" checked={marcadas.has(i.empresa_id)}
                        onChange={() => setMarcadas((m) => { const n = new Set(m); n.has(i.empresa_id) ? n.delete(i.empresa_id) : n.add(i.empresa_id); return n; })} />
                      {nome}
                      {i.ligada ? <Selo tom="ok" icone={BadgeCheck}>Ligada</Selo> : <Selo tom="neutro" icone={CircleDashed}>Desligada</Selo>}
                    </label>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {filtro !== "sem" && (
        <div className="flex flex-col-reverse gap-2 pt-1 sm:flex-row sm:items-center sm:justify-end">
          <Button onClick={fechar}>Fechar</Button>
          <Button variante={ligar ? "primario" : "perigo"} disabled={escolhidas.length === 0 || mudar.isPending} onClick={() => void aplicar()}>
            {mudar.isPending ? <Loader2 className="animate-spin" /> : <Power />}
            {ligar ? "Ligar" : "Desligar"}{escolhidas.length > 0 && ` em ${empresasTexto(escolhidas.length)}`}
          </Button>
        </div>
      )}
    </div>
  );
}
