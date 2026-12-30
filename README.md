# Contask NF

Aplicação local (Windows) para baixar, consultar e exportar as **NFS-e do Padrão Nacional** de várias empresas, usando o certificado da contabilidade por **procuração eletrônica** ou o certificado da própria empresa.

Tudo roda neste computador: a API escuta só em `127.0.0.1`, e os dados ficam na pasta `dados/`.

## Como usar

1. Copie `.env.example` para `.env` e preencha `CONTASK_CHAVE_MESTRA` (sem ela a API não sobe).
2. Dê **duplo clique em `iniciar.bat`**. Na primeira vez, ele prepara o Python e compila a interface.
3. O navegador abre em `http://127.0.0.1:8765`. Entre ou cadastre o escritório (nome, e-mail e senha).
4. No primeiro uso, cadastre a **contabilidade** e o certificado dela. Depois, cadastre as empresas pelo CNPJ, e a busca de todo o histórico começa sozinha.

Para encerrar, feche a janela minimizada **"Contask NF - servidor"**.

### Telas

| Tela | Para quê |
|---|---|
| Dashboard | Mês por **competência**: total de XMLs e de NFS-e, valor autorizado, prestados e tomados com os últimos 6 meses, canceladas e rejeitadas |
| Serviços Tomados / Prestados | Lista com filtros (chave, número, valor `1.234,56`, nome, período, status), DANFSe, XML e histórico de eventos. **Retenções** em colunas: CRF (só o total; PIS, COFINS e CSLL separados ao passar o mouse), ISS retido e IRRF, cada valor com a alíquota calculada sobre o valor do serviço entre parênteses; alíquota fora do padrão (PIS 0,65%, COFINS 3%, CSLL 1%, IRRF 1% ou 1,5%, ISS de 2% a 5%) fica em destaque. Linha de totais no fim com a soma das notas autorizadas de todo o filtro. As retenções vêm do XML (`backend/app/fiscal/parser.py`, os dois leiautes de `tpRetPisCofins`; notas antigas relidas em segundo plano ao subir o servidor). **Enviar XML**: notas que não estão no ADN (municipais no padrão ABRASF, como ISSNet e GINFES, ou nacionais que faltaram), em XML, ZIP ou RAR; cada nota vai para a empresa da conta que é prestadora ou tomadora, e as repetidas são ignoradas (`backend/app/fiscal/importacao.py`). Nota municipal não tem DANFSe nacional; o envio não conta no limite de XMLs do plano |
| Notas do ISSNet (DF) | Busca, direto no webservice do ISSNet, as NFS-e do DF desde 10/2026 que não chegam ao ADN (`backend/app/jobs/issnet.py`). Agenda, fila e threads próprias (a cada 6 h e no "Buscar agora"): uma busca não espera nem trava a outra, e o erro tenta de novo sozinho. Confere a sequência dos números emitidos e mostra os que o ISSNet não devolver. Avisos da falha do Portal Nacional e da fase de teste: `frontend/src/features/issnet/AvisosCaptura.tsx`. Usa o mesmo certificado ou procuração. As emitidas precisam da inscrição no CF/DF (descoberta nos XMLs ou informada na tela da empresa); as recebidas, não. Entram com a origem "ISSNet DF" e são assumidas pelo ADN quando ele trouxer a mesma chave. Desligar: `CONTASK_ISSNET_BUSCA=false` |
| Fechamento do mês | O que falta em cada empresa, totais e retenções do mês, conclusão em lote e relatório em PDF ou Excel; resumo por e-mail opcional |
| Exportações | ZIP com os XMLs (e, se quiser, os eventos) e relatório em XLSX ou PDF, com prévia ao vivo e histórico. Opção **Todas as empresas**: um único ZIP com uma pasta `<CNPJ> <razão social>` por empresa e `resumo_empresas` na raiz |
| Empresas | Cadastro, certificados, procurações, filtro "Procuração pendente", "Buscar agora" e "Refazer do zero". **Importar planilha** (XLSX/CSV com CNPJ, Razão social e Apelido): todas entram por procuração e com busca agendada |
| NF-e de entrada | Captura das NF-e de mercadorias destinadas à empresa pela Distribuição DF-e da SEFAZ (Ambiente Nacional), ligada empresa por empresa e só com o certificado e-CNPJ da própria empresa (procuração não vale na SEFAZ). Registra sozinho a Ciência da Operação (210210, não conclusiva) para baixar o XML completo, como prevê a seção 5 dos Termos de Uso; respeita 1 hora entre consultas (cStat 137/656) e o NSU devolvido; notas recebidas pelo autXML do escritório só ficam se o destinatário for empresa do escritório. Plano e regras em [docs/entradas/PLANO.md](docs/entradas/PLANO.md) |
| Emissor NF-e / NFC-e | Emissão de NF-e (modelo 55) e NFC-e (modelo 65) para MEI e Simples Nacional, nas telas **Emissor NF-e** e **Emissor NFC-e** e pela API pública (`POST /api/v1/nfe` e `/nfce`). Homologação por padrão; produção só com `CONTASK_NFE_PRODUCAO=true`. Só o certificado A1 da própria empresa. Análise do desenho em [docs/emissor/ANALISE_CORVO_NFE.md](docs/emissor/ANALISE_CORVO_NFE.md) e plano em [docs/emissor/PLANO_NFE_NFCE.md](docs/emissor/PLANO_NFE_NFCE.md) |
| Emissor NFS-e | Emissão pelo Sistema Nacional (homologação; produção só com `CONTASK_EMISSOR_PRODUCAO=true` e a empresa com o ambiente "Produção" escolhido na página dela): tela de emissão com tomador pela BrasilAPI, serviço cadastrado, ISS retido e retenções federais; lista de notas da empresa selecionada, com filtro por mês (setas para trocar), tomador, número e situação, incluindo em produção as prestadas que vieram do ADN; DANFSe, XML, cancelamento, "corrigir e reenviar" com o mesmo número e duplicar qualquer nota. Rascunhos (salvar e emitir depois), textos legais nas informações complementares (PROCON-DF marcado por padrão e o texto do Simples para empresas do Simples) e notas recorrentes: emitidas sozinhas todo mês no dia escolhido, com variáveis de data na descrição ({mes_anterior}, {mes_atual}, primeiro e último dia de cada um). Emissão em lote por planilha .xlsx (aba Emitir em lote): cada linha é uma nota; dois modelos, um que cita o serviço cadastrado e outro com os códigos do serviço em cada linha; competência em branco vale a data de hoje; a importação confere cada linha com as regras da emissão (sem enviar nada à Sefin), mostra o resumo da apuração e emite as notas uma a uma. Empresas emissoras (checkbox em lote), dados do prestador (regime tributário: Simples, Lucro Presumido ou Lucro Real; série e numeração), serviços por empresa (descrição, item da LC 116, NBS e código municipal, com busca nas tabelas oficiais) e tomadores salvos (CNPJ preenchido pela BrasilAPI). Emite com o certificado A1 da empresa ou, por procuração, com o da contabilidade (só em produção; o cancelamento por procuração é feito no Emissor Nacional Web). Detalhes técnicos em [docs/emissor/NOTAS_TECNICAS.md](docs/emissor/NOTAS_TECNICAS.md) |
| Consulta tributária | Pelo texto do serviço, item da LC 116, código de tributação nacional ou NBS: **Reforma** mostra as combinações da correlação oficial da NFS-e (LC 116 x NBS x cIndOp x cClassTrib), o CST do IBS/CBS, a redução, as condições e prazos de cada classificação (`consulta/condicoes.py`) e as alíquotas de hoje e do ano que vem (2027 com a CBS de 10,4%, Resolução do Senado 61/2026); **Retenções** mostra IRRF, PIS/COFINS/CSLL, INSS e ISS (com base legal, Simples Nacional, dispensa de R$ 10 e o fim do PIS/COFINS em 2027). A base vem da calculadora oficial da Receita (`backend/app/consulta/rtc.json`, gerado por `python -m app.consulta.gerar_rtc <repositório da calculadora>`) |
| Assistente | Chat que emite, consulta e cancela notas conversando. A IA prepara a nota, o **sistema** mostra o resumo e a nota só sai depois do "sim" do usuário, conferido pelo servidor. Só aparece quando a administração libera o escritório (aba Assistente IA). Vê só as empresas da conta com certificado próprio ou procuração |
| Meu perfil > Assistente e MCP | Liga ou desliga o assistente, apaga o histórico e cria tokens do **MCP** (`POST /mcp`, `Authorization: Bearer cnf_mcp_...`) para usar o Contask NF no próprio Claude, ChatGPT etc. O token só consulta e prepara, a não ser que "Permitir emitir e cancelar" esteja marcado (com valor máximo e limite por dia). Plano completo em [docs/assistente/PLANO_ASSISTENTE_IA.md](docs/assistente/PLANO_ASSISTENTE_IA.md) |
| Administração > Erros de emissão / Assistente IA | Rejeições agrupadas por código (escritório e empresa prestadora, sem dados do tomador), situação, anotação, diagnóstico com IA e alerta por e-mail; provedores de IA (Anthropic, OpenAI, xAI, DeepSeek, OpenRouter) com chave cifrada, modelo principal e reserva, limites, uso e custo |
| Bolinha "NFS-e Nacional" (topo) | Verde: ADN e Sefin Nacional no ar. Amarela: lentidão, oscilação, erro do servidor ou serviço secundário (portal ou produção restrita) com problema. Vermelha: fora do ar (duas verificações seguidas sem resposta). Passar o mouse mostra cada serviço; ao entrar com amarelo ou vermelho, aparece um aviso (uma vez por ocorrência). O servidor verifica a cada minuto sem certificado (só abre a conexão) e soma as falhas das chamadas reais do sistema (`backend/app/core/status_nfse.py`, rota pública `GET /api/status-nfse`; desligue com `CONTASK_STATUS_NFSE=false`) |
| Central de Buscas | Botão "Buscas" no topo: andamento, contadores, log, pausar e retomar |

## Como funciona (o essencial)

- **Busca no ADN** (`GET /contribuintes/DFe/{NSU}`, lote de até 50): o NSU é **exclusivo**, então a próxima chamada usa o maior NSU recebido, nunca `+1` (somar 1 perde uma nota por página).
- **Sempre envia `cnpjConsulta`**, até para a própria empresa. Sem ele, o ADN recusa.
- **Fim da fila**: HTTP 404 com `NENHUM_DOCUMENTO_LOCALIZADO` (E2220) significa que não há mais documentos, não é erro.
- **Gravação de cada página**: primeiro os arquivos, depois banco e NSU numa só transação. Se algo falhar, o NSU não avança e a página é refeita, sem duplicar.
- **Erros do ADN**:
  - E2245 vira "Procuração pendente", sem repetir sozinho.
  - E2210–E2214 e falhas de TLS viram erro de certificado. Com certificado vencido, o ADN derruba a conexão em vez de responder; por isso a validade é conferida antes de chamar.
- **Status da nota vem só dos eventos** (Anexo II), recalculado por chave e em qualquer ordem de chegada. Prioridade: Cancelada > Rejeitada > Autorizada.

  | Código | Efeito |
  |---|---|
  | 101101, 105102 (substituição), 105104 (deferido em análise), 305101 (de ofício) | Cancelada |
  | 101103 / 105105 | Põe / tira o selo "Em análise" (não cancela) |
  | 202205, 203206, 204207 | Rejeitada. Desfeita por 205208 (anulação). Rejeição não é cancelamento |
  | 305102 / 305103 | Põe / tira o selo "Bloqueada" |
  | Confirmações e códigos desconhecidos | Só histórico |

- **DANFSe gerado localmente** a partir do XML, conforme a NT SE/CGNFS-e 008/2026 (v1.02). A API de DANFSe do ADN foi suspensa em 03/08/2026.
  - No servidor, quem gera é o **gerador oficial da Receita** ([calculadora-rtc-gerador-danfse](https://github.com/ReceitaFederal/calculadora-rtc-gerador-danfse), MIT), num contêiner interno (`deploy/danfse`, versão fixa, sem porta aberta para fora; o XML não sai do servidor). Endereço em `CONTASK_DANFSE_URL`.
  - `deploy/danfse/correcoes.patch` acerta duas descrições que divergem do leiaute: situação (cStat 101 é "NFS-e de Substituição Gerada", não cancelada) e ambiente gerador (2 é "Sefin Nacional NFS-e", não homologação).
  - Se o gerador oficial falhar ou estiver fora do ar, entra o gerador próprio (`backend/app/fiscal/danfse.py`). Sem `CONTASK_DANFSE_URL` (instalação local), só o próprio.
  - Quando o prestador é o emitente, os dados que faltam na DPS vêm do grupo `emit` do mesmo XML.
  - A marca d'água CANCELADA/SUBSTITUÍDA vem do status.
- **Valores**: os totais em R$ somam só notas autorizadas.
- **Datas**: o dashboard e a exportação usam a **competência** por padrão; a lista de notas usa a emissão, com opção de competência.
- **Limites da busca**: no máximo 2 buscas por escritório e 1 por certificado, com pausa de 1,5 s entre páginas. Respeita o 429 e tenta de novo até 6 vezes em erros 5xx ou de rede. A fila periódica varre todos os escritórios no mesmo processo.
- **Quando busca**: ao cadastrar, ao abrir o sistema e a cada 6 horas, para todas as empresas ativas.

## Segurança

- O `.pfx` e a senha ficam **cifrados** (Fernet). A chave-mestra é `CONTASK_CHAVE_MESTRA` no ambiente ou no `.env`, nunca no disco do banco e nunca em log. Sem ela a API não sobe. Certificado cifrado com outra chave não abre: as notas e os XMLs ficam, e o `.pfx` é enviado de novo.
- A senha de acesso nunca aparece em log nem em resposta da API.
- O servidor recusa `Host` e `Origin` que não sejam o próprio computador ou um domínio listado em `CONTASK_HOSTS`.
- No ADN, só são feitas chamadas de **leitura**: o sistema não emite, não cancela e não manifesta notas.

## Servidor na internet

Vários escritórios usam o mesmo banco. O cadastro público cria o escritório e o primeiro usuário. A hospedagem (VPS, HTTPS, contrato) fica fora deste recorte; o guia antigo de uma instância por cliente está em [deploy/LEIA-ME.md](deploy/LEIA-ME.md).

- **Login** é obrigatório também em `127.0.0.1`. A sessão fica num cookie `HttpOnly` e na tabela `sessao_usuario`.
- **Chave-mestra** em `CONTASK_CHAVE_MESTRA`. Sem ela a API não sobe.
- **Domínio público** em `CONTASK_HOSTS` (separado por vírgula): libera Host e Origin `https://<domínio>`. `CONTASK_COOKIE_SECURE=true` marca o cookie como `Secure` (HTTPS).
- **Limite do plano** em `CONTASK_LIMITE_XMLS_MES`:
  - conta os XMLs das buscas incrementais do mês;
  - a carga inicial do histórico não conta;
  - avisa a partir de 80%;
  - ao atingir, as buscas param até o mês seguinte.

- **Teste grátis** (`CONTASK_TESTE=true`, padrão de todo escritório novo na VPS):
  - aceita 1 empresa, além da contabilidade; as duas têm a busca completa das notas;
  - o XML de cada nota fica fechado (o PDF abre para ver);
  - permite 1 exportação, de um período de até 30 dias, e 1 emissão de NFS-e.

- **Tipo de conta** (`escritorio.tipo`), escolhido ao criar a conta (Administração > Nova conta, `contask.sh empresa nova` ou `/cadastrar?perfil=empresa`):
  - `contador`: escritório de contabilidade, com a contabilidade e as empresas clientes;
  - `empresa`: a própria empresa que emite as notas. Tem um CNPJ só, cadastrado como empresa principal da conta, que já nasce emissora. Cadastrar ou importar outro CNPJ devolve 403. O menu abre no emissor e troca "Empresas" por "Minha empresa".
  - Página de venda: `site/index.html` (contadores) e `site/emissor/index.html` (empresas, em `/emissor/`).
    - Demonstrações da página inicial: `site/demos` e `site/demos.js`. Para regravar: `ferramentas/demos/LEIA-ME.md`.

No uso local (`iniciar.bat`) o login e a chave-mestra valem do mesmo jeito. Limite mensal e teste grátis só entram se as variáveis correspondentes estiverem ligadas; a contagem é por escritório.

## Backup

```bat
backup.bat
```

Gera `backups\contask_backup_<data>.zip` com o banco (copiado de forma consistente, mesmo com o sistema aberto), os XMLs, os eventos e os certificados cifrados. PDFs e exportações ficam de fora, porque podem ser gerados de novo.

**Para restaurar:** feche o sistema, extraia a pasta `dados` do ZIP sobre a atual e abra o `iniciar.bat`.

**Limitação:** os certificados do backup só abrem com a mesma `CONTASK_CHAVE_MESTRA`. Sem ela, envie os certificados de novo pela tela. As notas continuam disponíveis, e os XMLs também podem ser baixados de novo do ADN.

## Site público

A landing page fica em `site/` e é HTML estático. A Cloudflare Pages publica só essa pasta. A API e a interface do aplicativo não entram nesse deploy.

No painel da Cloudflare Pages, crie um projeto a partir deste repositório:

- Diretório de saída: `site`
- Comando de build: vazio
- Framework: nenhum

O endereço inicial é `https://contask-nf.pages.dev`. Ele está no `canonical`, no Open Graph de `site/index.html` e em `site/sitemap.xml`. Com um domínio próprio, troque esse endereço nesses três pontos e ligue o domínio no painel.

O WhatsApp e o e-mail ficam em `CONTATO`, no final de `site/index.html`. O número é só dígitos, com 55 e DDD. Sem o número, o botão de WhatsApp não abre conversa. Sem o e-mail, o botão some.

Cada push na branch ligada ao projeto republica a pasta.

## Desenvolvimento

| | Comando |
|---|---|
| Testes do backend | `.venv\Scripts\python -m pytest` |
| Backend em modo dev | `.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8765 --reload` |
| Frontend em modo dev | `cd frontend && npm run dev` (http://127.0.0.1:5173, com proxy para o backend) |
| Compilar o frontend | `cd frontend && npm run build` |
| Nova migração do banco | `cd backend && ..\.venv\Scripts\alembic revision --autogenerate -m "..."` |

**Stack:**
- Backend: Python 3.14, FastAPI, SQLAlchemy 2 + Alembic e SQLite em modo WAL.
- Bibliotecas: httpx (mTLS), lxml, reportlab, openpyxl.
- Frontend: React 19, Vite, Tailwind 4, TanStack Query e Radix.

**Nunca vão para o git:** `dados/`, `backups/`, `*.pfx`, `.env` e os XMLs de clientes (veja o `.gitignore`).
