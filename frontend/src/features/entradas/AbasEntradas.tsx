import { useLocation } from "react-router-dom";
import { AbasNav } from "@/components/ui/abas";

/** Abas da NF-e de entrada: as notas, o manifesto e o cálculo do ICMS. */
export function AbasEntradas() {
  const { pathname } = useLocation();
  return (
    <AbasNav rotulo="NF-e de entrada" itens={[
      { chave: "notas", para: "/entradas", rotulo: "Notas", ativa: pathname === "/entradas" },
      { chave: "manifesto", para: "/entradas/manifesto", rotulo: "Manifesto", ativa: pathname.startsWith("/entradas/manifesto") },
      { chave: "icms", para: "/entradas/icms", rotulo: "Cálculo do ICMS", ativa: pathname.startsWith("/entradas/icms") },
    ]} />
  );
}
