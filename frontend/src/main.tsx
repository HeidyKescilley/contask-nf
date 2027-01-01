import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Confirmacoes } from "@/components/confirmar";
import { Estrutura } from "@/layout/Estrutura";
import { Notificacoes } from "@/layout/Notificacoes";
import { Cadastrar, Entrar, TrocarSenha } from "@/features/acesso/Acesso";
import { Protegido } from "@/lib/sessao";
import { ProtegidoAdmin } from "@/lib/sessaoAdmin";
import { EntrarAdmin, EstruturaAdmin, TrocarSenhaAdmin } from "@/layout/EstruturaAdmin";
import { TemaProvider } from "@/lib/tema";
import { NaoEncontrada } from "@/pages/paginas";
import { tela } from "@/lib/tela";
import "./index.css";

import { Inicio, MinhaEmpresa, SoContador } from "@/features/empresas/ContaEmpresa";
// Cada tela vem num arquivo próprio, baixado só quando a pessoa abre a rota
const AssistenteContabilidade = tela(() => import("@/features/empresas/AssistenteContabilidade"), "AssistenteContabilidade");
const DetalheEmpresa = tela(() => import("@/features/empresas/DetalheEmpresa"), "DetalheEmpresa");
const ListaEmpresas = tela(() => import("@/features/empresas/ListaEmpresas"), "ListaEmpresas");
const NovaEmpresa = tela(() => import("@/features/empresas/NovaEmpresa"), "NovaEmpresa");
const ImportarEmpresas = tela(() => import("@/features/empresas/ImportarEmpresas"), "ImportarEmpresas");
const ImportarCertificados = tela(() => import("@/features/empresas/ImportarCertificados"), "ImportarCertificados");
const PaginaNotas = tela(() => import("@/features/notas/PaginaNotas"), "PaginaNotas");
const Fechamento = tela(() => import("@/features/fechamento/Fechamento"), "Fechamento");
const PaginaEntradas = tela(() => import("@/features/entradas/PaginaEntradas"), "PaginaEntradas");
const PaginaSaidas = tela(() => import("@/features/saidas/PaginaSaidas"), "PaginaSaidas");
const IcmsEntradas = tela(() => import("@/features/entradas/IcmsEntradas"), "IcmsEntradas");
const ManifestoEntradas = tela(() => import("@/features/entradas/ManifestoEntradas"), "ManifestoEntradas");
const Dashboard = tela(() => import("@/features/dashboard/Dashboard"), "Dashboard");
const Exportacoes = tela(() => import("@/features/exportacoes/Exportacoes"), "Exportacoes");
const EmpresaEmissor = tela(() => import("@/features/emissor/EmpresaEmissor"), "EmpresaEmissor");
const EmpresasEmissoras = tela(() => import("@/features/emissor/EmpresasEmissoras"), "EmpresasEmissoras");
const Tomadores = tela(() => import("@/features/emissor/Tomadores"), "Tomadores");
const EmitirNota = tela(() => import("@/features/emissor/EmitirNota"), "EmitirNota");
const EmissaoLote = tela(() => import("@/features/emissor/EmissaoLote"), "EmissaoLote");
const NotasEmitidas = tela(() => import("@/features/emissor/NotasEmitidas"), "NotasEmitidas");
const EditarRecorrente = tela(() => import("@/features/emissor/Recorrentes"), "EditarRecorrente");
const Recorrentes = tela(() => import("@/features/emissor/Recorrentes"), "Recorrentes");
const NotasNfe = tela(() => import("@/features/emissor-mercadoria/paginas"), "NotasNfe");
const EmitirNfe = tela(() => import("@/features/emissor-mercadoria/paginas"), "EmitirNfe");
const EmpresasNfe = tela(() => import("@/features/emissor-mercadoria/paginas"), "EmpresasNfe");
const CadastroNfe = tela(() => import("@/features/emissor-mercadoria/paginas"), "CadastroNfe");
const NotasNfce = tela(() => import("@/features/emissor-mercadoria/paginas"), "NotasNfce");
const EmitirNfce = tela(() => import("@/features/emissor-mercadoria/paginas"), "EmitirNfce");
const EmpresasNfce = tela(() => import("@/features/emissor-mercadoria/paginas"), "EmpresasNfce");
const CadastroNfce = tela(() => import("@/features/emissor-mercadoria/paginas"), "CadastroNfce");
const CadastrosNfe = tela(() => import("@/features/emissor-mercadoria/paginas"), "CadastrosNfe");
const CadastrosNfce = tela(() => import("@/features/emissor-mercadoria/paginas"), "CadastrosNfce");
const Administracao = tela(() => import("@/features/admin/Administracao"), "Administracao");
const Acessos = tela(() => import("@/features/admin/Acessos"), "Acessos");
const Leads = tela(() => import("@/features/admin/Leads"), "Leads");
const LinksRastreados = tela(() => import("@/features/admin/Links"), "Links");
const Cobrancas = tela(() => import("@/features/admin/Cobrancas"), "Cobrancas");
const Monitoramento = tela(() => import("@/features/admin/Monitoramento"), "Monitoramento");
const Resultados = tela(() => import("@/features/admin/Resultados"), "Resultados");
const Volume = tela(() => import("@/features/admin/Volume"), "Volume");
const Administradores = tela(() => import("@/features/admin/Administradores"), "Administradores");
const AssistenteIA = tela(() => import("@/features/admin/AssistenteIA"), "AssistenteIA");
const ErrosEmissao = tela(() => import("@/features/admin/ErrosEmissao"), "ErrosEmissao");
const WhatsAppAdmin = tela(() => import("@/features/admin/WhatsApp"), "WhatsAppAdmin");
const AtendimentoAdmin = tela(() => import("@/features/admin/atendimento/Atendimento"), "Atendimento");
const Assistente = tela(() => import("@/features/assistente/Assistente"), "Assistente");
const ConsultaTributaria = tela(() => import("@/features/consulta/ConsultaTributaria"), "ConsultaTributaria");
const Reforma = tela(() => import("@/features/reforma/Reforma"), "Reforma");
const ReformaProdutos = tela(() => import("@/features/reforma/Produtos"), "Produtos");
const ReformaSimulador = tela(() => import("@/features/reforma/Simulador"), "Simulador");
const ReformaSimulacao = tela(() => import("@/features/reforma/Simulador"), "SimulacaoDetalhe");
const ReformaFornecedores = tela(() => import("@/features/reforma/Fornecedores"), "Fornecedores");
const ReformaCreditos = tela(() => import("@/features/reforma/Creditos"), "Creditos");
const ReformaPrecificacao = tela(() => import("@/features/reforma/Precificacao"), "Precificacao");
const Configuracoes = tela(() => import("@/features/configuracoes/Configuracoes"), "Configuracoes");
const Perfil = tela(() => import("@/features/assistente/Perfil"), "Perfil");
const CertificadoApi = tela(() => import("@/features/desenvolvedor/Desenvolvedor"), "CertificadoApi");
const ChavesApi = tela(() => import("@/features/desenvolvedor/Desenvolvedor"), "ChavesApi");
const DocumentacaoDesenvolvedor = tela(() => import("@/features/desenvolvedor/Desenvolvedor"), "DocumentacaoDesenvolvedor");
const EnvioMensalXmls = tela(() => import("@/features/desenvolvedor/Desenvolvedor"), "EnvioMensalXmls");
const InicioDesenvolvedor = tela(() => import("@/features/desenvolvedor/Desenvolvedor"), "InicioDesenvolvedor");
const PadroesApi = tela(() => import("@/features/desenvolvedor/Desenvolvedor"), "PadroesApi");
const RegistroChamadas = tela(() => import("@/features/desenvolvedor/Desenvolvedor"), "RegistroChamadas");
const Assinatura = tela(() => import("@/features/assinatura/Assinatura"), "Assinatura");
const PaginaTermos = tela(() => import("@/features/termos/Termos"), "PaginaTermos");
const TermosAdmin = tela(() => import("@/features/admin/Termos"), "TermosAdmin");
const PortalDesenvolvedor = tela(() => import("@/features/desenvolvedor/Documentacao"), "PortalDesenvolvedor");

const consultas = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false } },
});

const rotas = createBrowserRouter([
  { path: "entrar", element: <Entrar /> },
  { path: "desenvolvedores", element: <PortalDesenvolvedor /> },
  { path: "cadastrar", element: <Cadastrar /> },
  { path: "termos", element: <PaginaTermos /> },
  { path: "trocar-senha", element: <TrocarSenha /> },
  // Administração: ambiente separado do sistema, com login, sessão e menu próprios
  { path: "admin/entrar", element: <EntrarAdmin /> },
  { path: "admin/senha", element: <ProtegidoAdmin><TrocarSenhaAdmin /></ProtegidoAdmin> },
  {
    path: "admin",
    element: <ProtegidoAdmin><EstruturaAdmin /></ProtegidoAdmin>,
    children: [
      { index: true, element: <Administracao /> },
      { path: "volume", element: <Volume /> },
      { path: "leads", element: <Leads /> },
      { path: "cobrancas", element: <Cobrancas /> },
      { path: "resultados", element: <Resultados /> },
      { path: "links", element: <LinksRastreados /> },
      { path: "acessos", element: <Acessos /> },
      { path: "erros", element: <ErrosEmissao /> },
      { path: "whatsapp", element: <WhatsAppAdmin /> },
      { path: "atendimento", element: <AtendimentoAdmin /> },
      { path: "assistente", element: <AssistenteIA /> },
      { path: "monitoramento", element: <Monitoramento /> },
      { path: "administradores", element: <Administradores /> },
      { path: "termos", element: <TermosAdmin /> },
      { path: "*", element: <NaoEncontrada /> },
    ],
  },
  {
    element: <Protegido><Estrutura /></Protegido>,
    children: [
      { index: true, element: <Inicio /> },
      { path: "dashboard", element: <Dashboard /> },
      { path: "tomados", element: <PaginaNotas key="tomada" papel="tomada" /> },
      { path: "prestados", element: <PaginaNotas key="prestada" papel="prestada" /> },
      { path: "entradas", element: <PaginaEntradas /> },
      { path: "saidas", element: <PaginaSaidas /> },
      { path: "entradas/icms", element: <IcmsEntradas /> },
      { path: "entradas/manifesto", element: <ManifestoEntradas /> },
      { path: "fechamento", element: <Fechamento /> },
      { path: "exportacoes", element: <Exportacoes /> },
      { path: "emissor", element: <NotasEmitidas /> },
      { path: "emissor/emitir", element: <EmitirNota /> },
      { path: "emissor/lote", element: <EmissaoLote /> },
      { path: "emissor/recorrentes", element: <Recorrentes /> },
      { path: "emissor/recorrentes/nova", element: <EditarRecorrente /> },
      { path: "emissor/recorrentes/:id", element: <EditarRecorrente /> },
      { path: "emissor/empresas", element: <EmpresasEmissoras /> },
      { path: "emissor/empresas/:id", element: <EmpresaEmissor /> },
      { path: "emissor/tomadores", element: <Tomadores /> },
      { path: "emissor-nfe", element: <NotasNfe /> },
      { path: "emissor-nfe/emitir", element: <EmitirNfe /> },
      { path: "emissor-nfe/empresas", element: <EmpresasNfe /> },
      { path: "emissor-nfe/cadastros", element: <CadastrosNfe /> },
      { path: "emissor-nfe/empresas/:id", element: <CadastroNfe /> },
      { path: "emissor-nfce", element: <NotasNfce /> },
      { path: "emissor-nfce/emitir", element: <EmitirNfce /> },
      { path: "emissor-nfce/empresas", element: <EmpresasNfce /> },
      { path: "emissor-nfce/cadastros", element: <CadastrosNfce /> },
      { path: "emissor-nfce/empresas/:id", element: <CadastroNfce /> },
      { path: "empresas", element: <SoContador><ListaEmpresas /></SoContador> },
      { path: "empresas/nova", element: <SoContador><NovaEmpresa /></SoContador> },
      { path: "empresas/importar", element: <SoContador><ImportarEmpresas /></SoContador> },
      { path: "empresas/certificados", element: <SoContador><ImportarCertificados /></SoContador> },
      { path: "empresas/:id", element: <DetalheEmpresa /> },
      { path: "contabilidade", element: <AssistenteContabilidade /> },
      { path: "minha-empresa", element: <MinhaEmpresa /> },
      { path: "configuracoes", element: <Configuracoes /> },
      { path: "assistente", element: <Assistente /> },
      { path: "perfil", element: <Perfil /> },
      { path: "assinatura", element: <Assinatura /> },
      { path: "consulta", element: <ConsultaTributaria /> },
      { path: "reforma", element: <Reforma /> },
      { path: "reforma/produtos", element: <ReformaProdutos /> },
      { path: "reforma/simulador", element: <ReformaSimulador /> },
      { path: "reforma/simulador/:id", element: <ReformaSimulacao /> },
      { path: "reforma/fornecedores", element: <ReformaFornecedores /> },
      { path: "reforma/creditos", element: <ReformaCreditos /> },
      { path: "reforma/precificacao", element: <ReformaPrecificacao /> },
      { path: "desenvolvedor", element: <InicioDesenvolvedor /> },
      { path: "desenvolvedor/chaves", element: <ChavesApi /> },
      { path: "desenvolvedor/certificado", element: <CertificadoApi /> },
      { path: "desenvolvedor/padroes", element: <PadroesApi /> },
      { path: "desenvolvedor/envio-mensal", element: <EnvioMensalXmls /> },
      { path: "desenvolvedor/registro", element: <RegistroChamadas /> },
      { path: "desenvolvedor/documentacao", element: <DocumentacaoDesenvolvedor /> },
      { path: "*", element: <NaoEncontrada /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <TemaProvider>
      <QueryClientProvider client={consultas}>
        <TooltipProvider delayDuration={300}>
          <RouterProvider router={rotas} />
          <Notificacoes />
          <Confirmacoes />
        </TooltipProvider>
      </QueryClientProvider>
    </TemaProvider>
  </StrictMode>,
);
