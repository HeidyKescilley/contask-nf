import { useSyncExternalStore } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";

/** Pedido de confirmação com a cara do sistema (no lugar do window.confirm do navegador). */
type Pedido = {
  titulo: string;
  mensagem?: string;
  /** texto do botão que confirma (ex.: "Excluir") */
  acao: string;
  /** ação que apaga ou desliga algo: botão vermelho */
  perigo?: boolean;
  responder: (sim: boolean) => void;
};

let atual: Pedido | null = null;
const ouvintes = new Set<() => void>();
const avisar = () => ouvintes.forEach((o) => o());

export function confirmar(opcoes: Omit<Pedido, "responder">): Promise<boolean> {
  atual?.responder(false);
  return new Promise((resolve) => {
    atual = {
      ...opcoes,
      responder: (sim) => { atual = null; avisar(); resolve(sim); },
    };
    avisar();
  });
}

/** Fica uma vez na raiz do app. */
export function Confirmacoes() {
  const pedido = useSyncExternalStore(
    (o) => { ouvintes.add(o); return () => ouvintes.delete(o); },
    () => atual,
  );
  return (
    <Dialog open={!!pedido} onOpenChange={(aberto) => { if (!aberto) pedido?.responder(false); }}>
      {pedido && (
        <DialogContent titulo={pedido.titulo} descricao={pedido.mensagem}>
          <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
            {/* foco começa no botão seguro quando a ação apaga ou desliga algo */}
            <Button variante="secundario" onClick={() => pedido.responder(false)} autoFocus={pedido.perigo}>Voltar</Button>
            <Button variante={pedido.perigo ? "perigo" : "primario"} onClick={() => pedido.responder(true)} autoFocus={!pedido.perigo}>
              {pedido.acao}
            </Button>
          </div>
        </DialogContent>
      )}
    </Dialog>
  );
}
