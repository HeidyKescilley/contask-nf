import { type ComponentType, lazy, Suspense } from "react";
import { Esqueleto } from "@/components/estados";

const CHAVE_RECARGA = "contask-recarregou-tela";

/**
 * Tela carregada só quando a pessoa abre a rota (o app abre mais rápido).
 * Depois de uma publicação, os arquivos antigos somem do servidor: se a tela não carregar,
 * a página recarrega uma vez para pegar a versão nova.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Componente = ComponentType<any>;

export function tela<M extends Record<K, Componente>, K extends keyof M & string>(
  carregar: () => Promise<M>,
  nome: K,
): M[K] {
  const Preguicosa = lazy<Componente>(async () => {
    try {
      const modulo = await carregar();
      sessionStorage.removeItem(CHAVE_RECARGA);
      return { default: modulo[nome] as Componente };
    } catch (erro) {
      if (!sessionStorage.getItem(CHAVE_RECARGA)) {
        sessionStorage.setItem(CHAVE_RECARGA, "1");
        window.location.reload();
        return new Promise<never>(() => {});
      }
      throw erro;
    }
  });
  function Tela(props: Record<string, unknown>) {
    return (
      <Suspense fallback={<CarregandoTela />}>
        <Preguicosa {...props} />
      </Suspense>
    );
  }
  Tela.displayName = nome;
  return Tela as unknown as M[K];
}

function CarregandoTela() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Carregando a tela">
      <Esqueleto className="h-8 w-56" />
      <Esqueleto className="h-4 w-80 max-w-full" />
      <Esqueleto className="h-48 w-full rounded-2xl" />
    </div>
  );
}
