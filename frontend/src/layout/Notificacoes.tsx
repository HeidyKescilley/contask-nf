import { Toaster } from "sonner";
import { useTema } from "@/lib/tema";
import { useCelular } from "@/lib/utils";

export function Notificacoes() {
  const { escuro } = useTema();
  // Celular: no alto da tela, longe da barra de atalhos de baixo
  const celular = useCelular();
  return (
    <Toaster
      theme={escuro ? "dark" : "light"}
      position={celular ? "top-center" : "bottom-right"}
      offset={celular ? undefined : { bottom: 88, right: 24 }} // acima do botão do assistente
      richColors
      closeButton
      duration={6000}
      toastOptions={{ style: { fontFamily: "var(--font-sans)", borderRadius: "12px", boxShadow: "var(--sombra-2)" } }}
    />
  );
}
