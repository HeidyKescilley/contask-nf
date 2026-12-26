import { useLocation } from "react-router-dom";
import { AbasNav } from "@/components/ui/abas";

/** Abas da NF-e de entrada: as notas e o cálculo do ICMS. */
export function AbasEntradas() {
  const { pathname } = useLocation();
  return (
    <AbasNav rotulo="NF-e de entrada" itens={[
      { chave: "notas", para: "/entradas", rotulo: "Notas", ativa: pathname === "/entradas" },
      { chave: "icms", para: "/entradas/icms", rotulo: "DIFAL, ST e antecipação", ativa: pathname.startsWith("/entradas/icms") },
    ]} />
  );
}
