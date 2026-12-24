export const BASE = process.env.DEMOS_URL || "http://127.0.0.1:8799";
import { readFileSync } from "node:fs";
// As versões vêm do próprio código: mudou a novidade ou o aviso, a gravação continua sem a janela por cima
const ler = (arq, re) => readFileSync(new URL(`../../frontend/src/features/${arq}`, import.meta.url), "utf8").match(re)[1];
const NOVIDADES = ler("novidades/Novidades.tsx", /VERSAO_NOVIDADES = "([^"]+)"/);
const AVISOS = ler("issnet/AvisosCaptura.tsx", /portal: "([^"]+)"/), ISSNET = ler("issnet/AvisosCaptura.tsx", /issnet: "([^"]+)"/);
/** Preferências do navegador: tema claro, menu recolhido, avisos e novidades já vistos. */
export const GUARDADOS = { "contask-tema": "claro", "contask-menu-recolhido": "1", "contask-novidades-visto": NOVIDADES, "contask-aviso-portal": AVISOS, "contask-aviso-issnet": ISSNET };
