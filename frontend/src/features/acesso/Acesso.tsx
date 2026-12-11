import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, FileArchive, FileSearch, Loader2, LogIn, ReceiptText, ShieldCheck } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Esqueleto } from "@/components/estados";
import { Button } from "@/components/ui/button";
import { AceiteNoCadastro, useTermosVigentes } from "@/features/termos/Termos";
import { Aviso, Campo, Input } from "@/components/ui/campos";
import { api } from "@/lib/api";
import { type TipoConta, type Usuario, useSessao } from "@/lib/sessao";
import { Marca } from "@/layout/BarraLateral";
import { MenuTema } from "@/layout/MenuTema";
import { useCorDaConta } from "@/lib/tema";

const PONTOS = [
  { icone: FileSearch, texto: "Notas prestadas e tomadas buscadas no ADN, por competência" },
  { icone: ReceiptText, texto: "Emissão de NFS-e pelo Sistema Nacional, com DANFSe" },
  { icone: FileArchive, texto: "Exportação dos XMLs com relatório, mês a mês" },
];

export function Moldura({ titulo, descricao, children, area }: { titulo: string; descricao: string; children: ReactNode; area?: string }) {
  return (
    <div className="flex min-h-dvh bg-fundo">
      {/* Computador: painel da marca, no tom do trilho do sistema */}
      <aside className="relative hidden w-[42%] max-w-xl flex-col justify-between overflow-hidden bg-trilho p-10 text-trilho-texto lg:flex">
        <Marca area={area} />
        {!area && <div className="relative">
          <p className="max-w-sm text-[28px] font-semibold leading-[1.15] tracking-[-0.02em] text-white">
            Notas fiscais de serviço buscadas, emitidas e organizadas num lugar só.
          </p>
          <ul className="mt-8 space-y-4">
            {PONTOS.map(({ icone: Icone, texto }) => (
              <li key={texto} className="flex items-start gap-3 text-sm leading-relaxed">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-white/[0.07] text-trilho-destaque">
                  <Icone className="size-4" aria-hidden />
                </span>
                <span className="pt-1.5">{texto}</span>
              </li>
            ))}
          </ul>
        </div>}
        <p className="relative text-xs">Contask NF · NFS-e Nacional</p>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center justify-between p-4">
          <span className="lg:hidden">
            <span className="text-lg font-semibold tracking-tight">Contask <span className="text-destaque">NF</span></span>
            {area && <span className="ml-2 text-xs font-medium uppercase tracking-wide text-texto-2">{area}</span>}
          </span>
          <span className="ml-auto"><MenuTema /></span>
        </div>
        <main className="mx-auto flex w-full max-w-[400px] flex-1 flex-col justify-center px-4 pb-16 pt-4 sm:pb-24">
          <section className="rounded-2xl border border-borda bg-superficie p-6 shadow-2 sm:p-7">
            <h1 className="text-xl font-semibold tracking-[-0.015em]">{titulo}</h1>
            <p className="mt-1 text-sm text-texto-2">{descricao}</p>
            <div className="mt-6">{children}</div>
          </section>
        </main>
      </div>
    </div>
  );
}

/** Perfil vindo do link da página de vendas: /entrar?perfil=empresa ou /cadastrar?perfil=empresa. */
function usePerfil(): TipoConta {
  const [params] = useSearchParams();
  return params.get("perfil") === "empresa" ? "empresa" : "contador";
}

export function CampoSenha({ rotulo, valor, mudar, autoComplete, ajuda, autoFocus }: {
  rotulo: string;
  valor: string;
  mudar: (v: string) => void;
  autoComplete: string;
  ajuda?: string;
  autoFocus?: boolean;
}) {
  const [ver, setVer] = useState(false);
  return (
    <Campo rotulo={rotulo} ajuda={ajuda}>
      {(p) => (
        <div className="relative">
          <Input {...p} type={ver ? "text" : "password"} value={valor} onChange={(e) => mudar(e.target.value)}
            autoComplete={autoComplete} autoFocus={autoFocus} required className="pr-10" />
          <button type="button" onClick={() => setVer((v) => !v)}
            className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-xl text-texto-2 hover:text-texto"
            aria-label={ver ? "Ocultar senha" : "Mostrar senha"}>
            {ver ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
          </button>
        </div>
      )}
    </Campo>
  );
}

export function Entrar() {
  const sessao = useSessao();
  const qc = useQueryClient();
  const navegar = useNavigate();
  const local = useLocation();
  // "/" leva cada conta à sua tela inicial (emissor na conta de empresa, dashboard na de contador)
  const voltar = (local.state as { voltar?: string } | null)?.voltar || "/";
  const perfil = usePerfil();
  const [params] = useSearchParams();
  // Com ?perfil= no link, a cor segue o perfil; sem ele, fica a da última conta usada neste navegador
  useCorDaConta(params.get("perfil") ? perfil : null);
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const entrar = useMutation({
    mutationFn: () => api<{ usuario: Usuario }>("/api/auth/entrar", { method: "POST", body: JSON.stringify({ email, senha }) }),
    onSuccess: async (r) => {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "sessao" });
      await qc.invalidateQueries({ queryKey: ["sessao"] });
      navegar(r.usuario.trocar_senha ? "/trocar-senha" : voltar, { replace: true });
    },
    onSettled: () => setSenha(""),
  });

  if (sessao.isLoading) return <Moldura titulo="Entrar" descricao="Carregando..."><Esqueleto className="h-32 w-full" /></Moldura>;
  if (sessao.data?.usuario?.trocar_senha) return <Navigate to="/trocar-senha" replace />;
  if (sessao.data?.usuario) return <Navigate to={voltar} replace />;

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    entrar.mutate();
  };
  return (
    <Moldura titulo="Entrar" descricao={perfil === "empresa"
      ? "Emita as notas fiscais de serviço da sua empresa e acompanhe as que você emitiu e recebeu."
      : "Acesse as notas fiscais das empresas do seu escritório."}>
      <form onSubmit={enviar} className="space-y-4" noValidate={false}>
        {sessao.isError && <Aviso tom="erro">{(sessao.error as Error).message}</Aviso>}
        {entrar.isError && <Aviso tom="erro">{(entrar.error as Error).message}</Aviso>}
        <Campo rotulo="E-mail">
          {(p) => <Input {...p} type="email" value={email} onChange={(e) => setEmail(e.target.value)}
            autoComplete="username" autoFocus required />}
        </Campo>
        <CampoSenha rotulo="Senha" valor={senha} mudar={setSenha} autoComplete="current-password" />
        <Button type="submit" variante="primario" className="w-full" disabled={entrar.isPending || !email || !senha}>
          {entrar.isPending ? <Loader2 className="animate-spin" /> : <LogIn />} Entrar
        </Button>
        <p className="text-center text-xs text-texto-2">Esqueceu a senha? Fale com o suporte do Contask NF.</p>
        {sessao.data?.cadastro === "fechado" ? (
          sessao.data?.teste_url ? (
            <p className="text-center text-sm text-texto-2">
              Não tem conta? <a href={sessao.data.teste_url} className="text-destaque hover:underline">Teste 30 dias grátis</a>
            </p>
          ) : (
            <p className="text-center text-sm text-texto-2">Não tem conta? Peça o acesso ao suporte do Contask NF.</p>
          )
        ) : (
          <p className="text-center text-sm text-texto-2">
            Não tem conta?{" "}
            <Link to={perfil === "empresa" ? "/cadastrar?perfil=empresa" : "/cadastrar"} className="text-destaque hover:underline">
              {perfil === "empresa" ? "Cadastre sua empresa" : "Cadastre o escritório"}
            </Link>
            {(sessao.data?.teste_dias ?? 0) > 0 && <> e use {sessao.data?.teste_dias} dias grátis</>}
          </p>
        )}
      </form>
    </Moldura>
  );
}

export function Cadastrar() {
  const sessao = useSessao();
  const qc = useQueryClient();
  const navegar = useNavigate();
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [confirma, setConfirma] = useState("");
  const [convite, setConvite] = useState("");
  const [tipo, setTipo] = useState<TipoConta>(usePerfil());
  const termos = useTermosVigentes();
  const [aceite, setAceite] = useState(false);
  useCorDaConta(tipo);
  const pedeConvite = sessao.data?.cadastro === "convite";
  const diasTeste = sessao.data?.teste_dias ?? 0;
  const diferentes = confirma.length > 0 && confirma !== senha;
  const cadastrar = useMutation({
    mutationFn: () => api<{ usuario: Usuario }>("/api/auth/cadastrar", {
      method: "POST", body: JSON.stringify({
        nome, email, senha, convite: pedeConvite ? convite : null, tipo,
        aceite_termos: termos.data && aceite ? termos.data.numero : null,
      }),
    }),
    onSuccess: async () => {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "sessao" });
      await qc.invalidateQueries({ queryKey: ["sessao"] });
      navegar("/", { replace: true });
    },
    onSettled: () => setSenha(""),
  });

  if (sessao.isLoading) return <Moldura titulo="Cadastrar" descricao="Carregando..."><Esqueleto className="h-40 w-full" /></Moldura>;
  if (sessao.data?.usuario) return <Navigate to="/" replace />;
  if (sessao.data?.cadastro === "fechado") {
    return (
      <Moldura titulo="Cadastrar" descricao="O cadastro de novas contas é feito pelo suporte do Contask NF.">
        {sessao.data?.teste_url ? (
          <p className="text-sm text-texto-2">
            Para testar 30 dias grátis, preencha o <a href={sessao.data.teste_url} className="text-destaque hover:underline">formulário do site</a>:
            o acesso chega por e-mail na hora.
          </p>
        ) : (
          <p className="text-sm text-texto-2">Peça o acesso ao suporte: você recebe o e-mail de entrada e uma senha inicial, que é trocada no primeiro acesso.</p>
        )}
        <p className="mt-4 text-center text-sm"><Link to="/entrar" className="text-destaque hover:underline">Voltar para entrar</Link></p>
      </Moldura>
    );
  }

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (!diferentes) cadastrar.mutate();
  };
  return (
    <Moldura titulo={diasTeste > 0 ? `${diasTeste} dias grátis` : "Cadastrar"} descricao={tipo === "empresa"
      ? "Crie o acesso da sua empresa para emitir as notas fiscais de serviço. A conta tem um CNPJ: o da sua empresa."
      : "Crie o escritório e o primeiro acesso. Você vê todas as empresas dele."}>
      <form onSubmit={enviar} className="space-y-4">
        {diasTeste > 0 && (
          <Aviso tom="info">
            Tudo liberado por {diasTeste} dias, sem cartão de crédito. Ao fim do teste, o acesso fica pausado até você
            assinar, e nada do que foi cadastrado se perde.
          </Aviso>
        )}
        <div role="radiogroup" aria-label="Tipo de conta" className="grid grid-cols-2 gap-1 rounded-xl border border-borda bg-fundo p-1">
          {([["contador", "Sou contador"], ["empresa", "Sou empresa"]] as const).map(([v, r]) => (
            <button key={v} type="button" role="radio" aria-checked={tipo === v} onClick={() => setTipo(v)}
              className={tipo === v ? "rounded-lg bg-superficie px-3 py-1.5 text-sm font-medium text-destaque shadow-sm"
                : "rounded-lg px-3 py-1.5 text-sm text-texto-2 hover:text-texto"}>
              {r}
            </button>
          ))}
        </div>
        {sessao.isError && <Aviso tom="erro">{(sessao.error as Error).message}</Aviso>}
        {cadastrar.isError && <Aviso tom="erro">{(cadastrar.error as Error).message}</Aviso>}
        {pedeConvite && (
          <Campo rotulo="Código de convite" ajuda="Enviado pelo suporte do Contask NF. Vale uma vez.">
            {(p) => <Input {...p} value={convite} onChange={(e) => setConvite(e.target.value.toUpperCase())} autoComplete="off" required />}
          </Campo>
        )}
        <Campo rotulo="Nome">
          {(p) => <Input {...p} value={nome} onChange={(e) => setNome(e.target.value)} autoComplete="name" autoFocus required />}
        </Campo>
        <Campo rotulo="E-mail">
          {(p) => <Input {...p} type="email" value={email} onChange={(e) => setEmail(e.target.value)}
            autoComplete="username" required />}
        </Campo>
        <CampoSenha rotulo="Senha" valor={senha} mudar={setSenha} autoComplete="new-password"
          ajuda="Pelo menos 10 caracteres, com maiúsculas, minúsculas e número." />
        <Campo rotulo="Repita a senha" erro={diferentes ? "As senhas não são iguais." : undefined}>
          {(p) => <Input {...p} type="password" value={confirma} onChange={(e) => setConfirma(e.target.value)}
            autoComplete="new-password" required />}
        </Campo>
        {termos.data && <AceiteNoCadastro versao={termos.data} aceito={aceite} mudar={setAceite} />}
        <Button type="submit" variante="primario" className="w-full"
          disabled={cadastrar.isPending || !nome.trim() || !email || !senha || !confirma || diferentes
            || (pedeConvite && !convite.trim()) || termos.isLoading || (!!termos.data && !aceite)}>
          {cadastrar.isPending ? <Loader2 className="animate-spin" /> : <ShieldCheck />} {tipo === "empresa" ? "Criar conta da empresa" : "Criar escritório"}
        </Button>
        <p className="text-center text-sm text-texto-2">
          Já tem conta? <Link to="/entrar" className="text-destaque hover:underline">Entrar</Link>
        </p>
      </form>
    </Moldura>
  );
}

export function TrocarSenha() {
  const sessao = useSessao();
  const qc = useQueryClient();
  const navegar = useNavigate();
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [confirma, setConfirma] = useState("");
  const trocar = useMutation({
    mutationFn: () => api<{ usuario: Usuario }>("/api/auth/senha", {
      method: "POST", body: JSON.stringify({ senha_atual: atual, senha_nova: nova }),
    }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["sessao"] });
      navegar("/", { replace: true });
    },
  });

  if (sessao.isLoading) return <Moldura titulo="Trocar senha" descricao="Carregando..."><Esqueleto className="h-48 w-full" /></Moldura>;
  if (sessao.isError) return <Moldura titulo="Trocar senha" descricao="Não foi possível carregar."><Aviso tom="erro">{(sessao.error as Error).message}</Aviso></Moldura>;
  if (!sessao.data?.usuario) return <Navigate to="/entrar" replace />;

  const obrigatoria = sessao.data.usuario.trocar_senha;
  const diferentes = confirma.length > 0 && confirma !== nova;
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (!diferentes) trocar.mutate();
  };
  return (
    <Moldura titulo={obrigatoria ? "Crie sua senha" : "Trocar senha"}
      descricao={obrigatoria ? "Primeiro acesso: troque a senha inicial por uma que só você conheça." : "As outras sessões abertas com a senha antiga serão encerradas."}>
      <form onSubmit={enviar} className="space-y-4">
        {trocar.isError && <Aviso tom="erro">{(trocar.error as Error).message}</Aviso>}
        <CampoSenha rotulo={obrigatoria ? "Senha inicial" : "Senha atual"} valor={atual} mudar={setAtual} autoComplete="current-password" autoFocus />
        <CampoSenha rotulo="Nova senha" valor={nova} mudar={setNova} autoComplete="new-password"
          ajuda="Pelo menos 10 caracteres, com maiúsculas, minúsculas e número." />
        <Campo rotulo="Repita a nova senha" erro={diferentes ? "As senhas não são iguais." : undefined}>
          {(p) => <Input {...p} type="password" value={confirma} onChange={(e) => setConfirma(e.target.value)} autoComplete="new-password" required />}
        </Campo>
        <Button type="submit" variante="primario" className="w-full" disabled={trocar.isPending || !atual || !nova || !confirma || diferentes}>
          {trocar.isPending ? <Loader2 className="animate-spin" /> : <ShieldCheck />} Salvar nova senha
        </Button>
        {!obrigatoria && (
          <Button type="button" variante="fantasma" className="w-full" onClick={() => navegar(-1)}>Cancelar</Button>
        )}
      </form>
    </Moldura>
  );
}
