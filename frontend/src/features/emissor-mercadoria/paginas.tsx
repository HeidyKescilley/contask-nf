import { CadastrosMercadoria } from "./Cadastros";
import { CadastroMercadoria, EmpresasMercadoria } from "./Empresas";
import { EmitirMercadoria } from "./Emitir";
import { NotasMercadoria } from "./Notas";

export function NotasNfe() { return <NotasMercadoria modelo={55} />; }
export function EmitirNfe() { return <EmitirMercadoria modelo={55} />; }
export function EmpresasNfe() { return <EmpresasMercadoria modelo={55} />; }
export function CadastroNfe() { return <CadastroMercadoria modelo={55} />; }
export function NotasNfce() { return <NotasMercadoria modelo={65} />; }
export function EmitirNfce() { return <EmitirMercadoria modelo={65} />; }
export function EmpresasNfce() { return <EmpresasMercadoria modelo={65} />; }
export function CadastroNfce() { return <CadastroMercadoria modelo={65} />; }
export function CadastrosNfe() { return <CadastrosMercadoria modelo={55} />; }
export function CadastrosNfce() { return <CadastrosMercadoria modelo={65} />; }
