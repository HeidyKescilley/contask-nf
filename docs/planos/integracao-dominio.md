# Integração Domínio (Onvio)

Primary goal: o escritório cola, na empresa, a chave gerada no Onvio e as NFS-e nacionais que o Contask já guardou passam a ficar disponíveis para importação na Escrita Fiscal do Domínio, com um único token do produto para todos os escritórios.

A branch é `feature/integracao-dominio`, criada a partir da `main` (`60842bd`). O plano foi aprovado e implementado nesta branch.

## Phase 0: Documentação

**How this serves the primary goal:** trava o contrato real da API e os pontos do Contask que as fases seguintes copiam, para ninguém inventar endpoint, leiaute ou um token por escritório.

### O que a Domínio publica

Fontes lidas em 02/12/2026:

- Solução 8476, fluxo do ERP: https://suporte.dominioatendimento.com/central/faces/solucao.html?codigo=8476
- Solução 6901, importação no Domínio e janela de 60 dias: https://suporte.dominioatendimento.com/central/faces/solucao.html?codigo=6901
- Solução 7015, o que entra pela API: https://suporte.dominioatendimento.com/central/faces/solucao.html?codigo=7015
- Solução 9176, NFS-e nacional não é convertida: https://suporte.dominioatendimento.com/central/faces/solucao.html?codigo=9176
- Portal do desenvolvedor, atualizado em 06/08/2025: https://developerportal.thomsonreuters.com/onvio-br-accounting-api/documents/documentao-api
- Central do desenvolvedor (ABRASF 1.00 e NFS-e Nacional): https://www.dominiosistemas.com.br/lp-centraldodesenvolvedor-api/

APIs permitidas, só estas:

| Chamada | Uso |
|---|---|
| `POST https://auth.thomsonreuters.com/oauth/token` | Corpo `application/x-www-form-urlencoded`: `grant_type=client_credentials`, `client_id`, `client_secret`, `audience=409f91f6-dc17-44c8-a5d8-e0a1bafd8b67`. Uma vez por dia para o produto inteiro. Vale 24 h. Acima de 40 pedidos de token a Domínio bloqueia. |
| `GET https://api.onvio.com.br/dominio/integration/v1/activation/info` | Headers `Authorization: Bearer` e `x-integration-key` com a chave que o contador colou. Devolve contabilidade, cliente e CNPJ. |
| `POST https://api.onvio.com.br/dominio/integration/v1/activation/enable` | Os mesmos headers. Devolve a `integrationKey`, que é a chave dos envios. |
| `POST https://api.onvio.com.br/dominio/invoice/v3/batches` | `Authorization: Bearer` e `x-integration-key` com a `integrationKey`. Multipart: `file[]` (`application/xml`) e `query` (`application/json`, `{"boxeFile": false}` ou `true`). |
| `GET https://api.onvio.com.br/dominio/invoice/v3/batches/{id}` | Mesmos headers do envio. Sucesso quando a mensagem é "Arquivo armazenado na API". |

Regras que o código tem que cumprir:

- O token identifica o Contask. Todas as empresas e todos os processos reutilizam o mesmo access token do dia.
- A chave do contador só entra em `activation/info` e `activation/enable`. O lote usa a `integrationKey`.
- O XML enviado é o arquivo que já está em `Nota.xml_path` (NFS-e nacional). A Central do Desenvolvedor e a solução 9176 aceitam esse leiaute. O portal de agosto de 2025 ainda anexa um leiaute próprio 1.00: esta branch não converte. Se a homologação recusar o XML nacional, o trabalho para e o plano é revisto.
- Nota anterior à ativação não entra na fila. O ZIP que já existe cobre esse passado. A Domínio só lista documento a partir da parametrização, por 60 dias (soluções 6901 e 7015).
- `boxeFile` começa em `false`. O escritório liga por empresa se o contrato tiver Box-e.

### O que o Contask já tem para copiar

Não existe módulo de Domínio ou Onvio. "Domínio" no código é allowlist de Host.

| Padrão | Onde copiar |
|---|---|
| Revisão Alembic, head `f6a2b4c8d1e3` | `backend/migrations/versions/f6a2b4c8d1e3_emissor_rascunho_recorrente.py` linhas 1–20. `down_revision` da nova revisão é esse id. `backend/migrations/env.py` já aponta `target_metadata = Base.metadata`. |
| Model | Subclasse de `Base` em `backend/app/models/__init__.py`. |
| Escopo do escritório | `escritorio_atual` em `backend/app/api/escopo.py` linhas 10–14. `_obter` em `backend/app/api/empresas.py` linhas 89–93. |
| Cifrar texto | `cifrar_texto` / `decifrar_texto` em `backend/app/core/cripto.py` linhas 70–75. |
| HTTP sem mTLS, com cliente injetável | `backend/app/core/brasilapi.py` linhas 1–53. Teste com `httpx.MockTransport` em `backend/tests/test_empresas.py` linhas 181–195. |
| Worker que sobe e para com o processo | `Gerenciador.iniciar` / `parar` em `backend/app/jobs/fila.py` linhas 78–94. Registro em `backend/app/jobs/__init__.py`. Ligação no `lifespan` de `backend/app/main.py` linhas 31–41 e 60–70. |
| Status de um item em thread de um worker | `Exportador` em `backend/app/jobs/exportador.py` linhas 457–498. |
| Tela da empresa | `frontend/src/features/empresas/DetalheEmpresa.tsx`. Cliente `api` em `frontend/src/lib/api.ts` linhas 33–43. Tema em `frontend/src/lib/tema.tsx`. |
| Teste isolado | `backend/tests/conftest.py` (`CONTASK_DADOS_DIR` próprio, `CONTASK_FILA_ATIVA=false`). Isolamento entre escritórios: `backend/tests/test_isolamento.py`. |
| Login obrigatório | `ROTAS_PUBLICAS` em `backend/app/core/seguranca.py` linhas 17–19. Rota nova sem login só entra aí de propósito. |

Dois jeitos de hospedar, os dois têm que compartilhar o token:

- README linhas 61–63: vários escritórios no mesmo SQLite e no mesmo processo.
- `deploy/LEIA-ME.md` linhas 3–10 (guia antigo, ainda no repositório): um processo por escritório. O `iniciar.bat` também é um processo próprio.

### Anti-padrões desta branch

- Enviar o cookie `did` do exemplo Postman da solução 8476.
- Pedir token por nota, por empresa ou por escritório.
- Gravar `client_secret`, access token ou chave de integração em log, em resposta de API ou em texto puro no banco.
- Colocar `GET /api/dominio/token` em `ROTAS_PUBLICAS` sem a chave interna.
- Converter o XML para ABRASF ou para o leiaute próprio 1.00.
- Mandar a chave do contador no `POST /batches`.
- Mexer em NSU, `cStat` ou na regra de status por evento.

Confiança alta no contrato e nos caminhos citados. Não foi executado `alembic heads`; a head foi lida pelo grafo `down_revision`. Os PDFs de leiaute do portal não foram baixados: a decisão de enviar o XML nacional está nas páginas HTML, e a conversão fica de fora até uma recusa real.

## Phase 1: Dados da ligação e do envio

**How this serves the primary goal:** a chave de cada empresa e o resultado de cada nota passam a ter lugar no banco do escritório, cifrados, sem ainda falar com a Domínio.

### O que implementar

Copiar o estilo de `Empresa` e de `Exportacao` em `backend/app/models/__init__.py`.

`DominioEmpresa` (uma linha por empresa):

- `empresa_id` chave primária e FK de `empresa.id` com `ondelete=CASCADE`
- `chave_contador_cifrada` e `integration_key_cifrada`, texto, sempre via `cifrar_texto`
- `boxe` booleano, padrão falso
- `ativada_em` com fuso, nulo até o `enable` concluir
- `nome_contabilidade`, `nome_cliente`, `cnpj_confirmado` (o que a Domínio devolveu na conferência)

`DominioEnvio` (uma linha por nota):

- `empresa_id`, `nota_id` único
- `batch_id` nulo até o POST do lote
- `status`: `pendente`, `enviado`, `armazenado`, `erro`
- `status_nota` (autorizada ou cancelada) gravado no último envio bem armazenado
- `mensagem`, `tentativas`, `atualizado_em`

Nova revisão em `backend/migrations/versions/`, com `down_revision = "f6a2b4c8d1e3"`, no formato do arquivo `f6a2b4c8d1e3_emissor_rascunho_recorrente.py`. `migrar()` no boot já aplica.

### Verificação

- `alembic upgrade head` num `CONTASK_DADOS_DIR` vazio cria as duas tabelas.
- Teste grava a chave com `cifrar_texto` e lê com `decifrar_texto`. O SQLite não contém a chave em claro.
- Apagar a empresa remove as duas linhas.

### Anti-padrões

- Coluna de chave em texto puro.
- Reusar `EmpresaPatch` para receber a chave do Onvio. A chave tem rotas próprias na fase 4.
- Devolver a chave cifrada ou decifrada em `EmpresaOut`.

## Phase 2: Cliente HTTP da Onvio

**How this serves the primary goal:** o Contask passa a saber pedir token, conferir a empresa, ativar a chave e enviar o XML, com teste que não sai da máquina.

### O que implementar

Criar `backend/app/dominio/cliente.py` copiando `backend/app/core/brasilapi.py`: timeout explícito, `httpx.Client` injetável, erros num tipo próprio com a mensagem da Domínio, sem vazar corpo de credencial.

Funções, uma por linha da tabela da fase 0:

- `pedir_token(client_id, client_secret, cliente) -> (access_token, expires_in)`
- `consultar_ativacao(token, chave_contador, cliente) -> (nome_contabilidade, nome_cliente, cnpj)`
- `ativar(token, chave_contador, cliente) -> integration_key`
- `enviar_xml(token, integration_key, xml, boxe, nome_arquivo, cliente) -> (batch_id, mensagem)`
- `consultar_lote(token, integration_key, batch_id, cliente) -> (armazenado, mensagem)`

`consultar_lote` trata como armazenado só a mensagem "Arquivo armazenado na API". "Aguardando processamento" não é erro e não é sucesso.

### Verificação

Teste com `httpx.MockTransport`, no estilo de `test_empresas.py` linhas 181–195:

- o POST do token manda os quatro campos do formulário e não manda header `Cookie`;
- `activation/info` e `enable` usam a chave do contador;
- `batches` usa a `integrationKey` e `{"boxeFile": false}` quando `boxe` é falso;
- HTTP 401 e corpo de erro viram o tipo próprio, e a exceção não inclui `client_secret`.

### Anti-padrões

- Chamar a Thomson Reuters neste teste.
- Aceitar qualquer 2xx do lote como "armazenado".
- Montar o multipart com a chave do contador no header.

## Phase 3: Um token para todos os processos

**How this serves the primary goal:** quarenta escritórios enviando notas no mesmo dia geram um único pedido de token à Domínio.

### O que implementar

`backend/app/dominio/token.py`, cache no processo: access token e instante de expiração. Renova quando falta menos de 5 minutos para vencer, ou se ainda não há token. O pedido a `pedir_token` acontece dentro de um lock, uma vez por validade.

Config em `backend/app/core/config.py`, no estilo das outras `CONTASK_*`:

- `dominio_client_id` e `dominio_client_secret` (`SecretStr`). Presentes só no processo que emite o token.
- `dominio_token_chave` (`SecretStr`). Segredo interno da Contask, comparado com `secrets.compare_digest`.
- `dominio_token_url`. Presente nos processos que não têm o `client_secret`.

`obter()`:

- com `client_id` e `client_secret`: renova no cache local se precisar;
- sem o segredo e com `dominio_token_url`: `GET` nessa URL com `Authorization: Bearer` igual a `dominio_token_chave`, e usa o `access_token` devolvido. Esse GET não é pedido de token da Domínio;
- sem nenhum dos dois: levanta "integração não configurada" e a fila não envia nada.

`GET /api/dominio/token` só existe no processo que tem o `client_secret`. Resposta: `access_token` e `expires_in`. Sem `client_id`.

Autenticação dessa rota, em `backend/app/core/seguranca.py`: não basta acrescentá-la a `ROTAS_PUBLICAS`. O middleware exige o header interno, recusa com 401 se não bater, e só então segue sem sessão de escritório. Escritório logado no navegador não chama essa rota.

Log de falha diz "token do Domínio indisponível". Não escreve o token nem o segredo.

### Verificação

- Duas empresas, dois escritórios, no mesmo processo: o mock de `/oauth/token` recebe 1 POST enquanto os dois envios acontecem.
- Processo sem `client_secret` e com `dominio_token_url`: zero POST em `auth.thomsonreuters.com`; um GET na URL interna.
- Header interno errado: 401, e o mock da Domínio não é chamado.
- Segredo ausente: a fila deixa a nota pendente.

### Anti-padrões

- Cada `iniciar.bat` chamar `oauth/token` com o `client_secret` copiado no `.env` do escritório.
- Cachear o token em disco ou no SQLite.
- Renovar dentro do laço de cada nota.

## Phase 4: Rotas que o escritório usa

**How this serves the primary goal:** o contador cola a chave na empresa certa, vê o CNPJ que a Domínio confirmou e liga o envio.

### O que implementar

Rotas novas em um router `backend/app/api/dominio.py`, incluído em `criar_app` como os outros. Todas passam por `escritorio_atual` e por `_obter` (404 se a empresa for de outro escritório). Copiar o isolamento de `backend/tests/test_isolamento.py`.

- `POST /api/empresas/{id}/dominio/conferir` com `{ "chave": "..." }`. Obtém o token, chama `consultar_ativacao`, compara o CNPJ só com dígitos contra `Empresa.cnpj`. CNPJ diferente: 422, nada gravado. Resposta: nome da contabilidade, nome do cliente, CNPJ. A chave não volta.
- `POST /api/empresas/{id}/dominio/ativar` com `{ "chave": "...", "boxe": false }`. Confere de novo, chama `ativar`, grava as duas chaves com `cifrar_texto`, preenche os nomes e `ativada_em`.
- `GET /api/empresas/{id}/dominio`. Ligada ou não, nomes, CNPJ, `boxe`, `ativada_em`, contagem por status e a última mensagem de erro. Sem chaves.
- `POST /api/empresas/{id}/dominio/desligar`. Apaga as chaves e `ativada_em`. As linhas de `DominioEnvio` ficam, para o histórico. Novas notas não entram na fila.

### Verificação

- Escritório B recebe 404 na empresa do A, na conferência, na ativação e no GET.
- CNPJ divergente não grava linha.
- A resposta JSON de qualquer uma dessas rotas não contém `chave`, `integrationKey`, `access_token` nem `client_secret`.
- `CONTASK_FILA_ATIVA=false` no teste, como o `conftest.py` já faz. O cliente HTTP é o mock da fase 2.

### Anti-padrões

- Ativar sem a conferência do CNPJ ter passado na mesma chamada.
- Listar a chave "para o usuário conferir". A conferência mostra nome e CNPJ.

## Phase 5: Fila de envio

**How this serves the primary goal:** a nota que a busca gravou, a partir da ativação, chega na API do Domínio sem o escritório exportar ZIP.

### O que implementar

`backend/app/jobs/dominio.py`, copiando o ciclo de `Exportador` (`backend/app/jobs/exportador.py` linhas 457–498): um worker, retoma o que ficou em `enviado` ou `pendente`, `parar` no `finally` do `lifespan`. Registrar o singleton em `backend/app/jobs/__init__.py` e subir só se `fila_ativa`, como o exportador.

Entrada na fila, no ponto em que o sincronizador grava a nota (o mesmo fluxo que já persiste `Nota` e `xml_path`):

- existe `DominioEmpresa.ativada_em`;
- a nota é `autorizada` ou `cancelada`;
- a competência é igual ou posterior à data de `ativada_em` (competência, como o dashboard);
- ainda não há `DominioEnvio`, ou a linha está `armazenado` com `status_nota` diferente do status atual da nota.

Nesse último caso a mesma linha volta para `pendente`. É o cancelamento: manda de novo o XML nacional que já está no disco e grava o status novo em `status_nota` quando a Domínio responder "Arquivo armazenado na API". Não há leiaute próprio de cancelamento nesta branch.

Laço, com um único `obter()` por passagem:

- `pendente`: lê o XML do disco, `enviar_xml`, grava `batch_id`, status `enviado`. XML ausente: `erro` com mensagem clara, sem exceção genérica.
- `enviado`: `consultar_lote`. Aguardando: permanece. Armazenado: `armazenado` e copia `Nota.status` para `status_nota`. Mensagem de recusa: `erro`.
- Falha ao obter token: a nota continua `pendente` e a passagem termina. Não chama `pedir_token` de outro jeito.
- Uma nota por vez neste worker. Pausa curta entre itens, no espírito de `pausa_paginas`, para não empilhar conexão.

`boxe` sai de `DominioEmpresa.boxe`.

### Verificação

- Nota com competência anterior a `ativada_em` não ganha linha de envio.
- Duas notas de escritórios diferentes: um POST em `/oauth/token` e dois POST em `/batches`, cada um com a sua `integrationKey`.
- Consulta "Aguardando processamento" não marca `armazenado`. A seguinte, com a mensagem de sucesso, marca.
- Nota que passa de autorizada para cancelada depois de `armazenado` volta a `pendente` e é enviada uma segunda vez. Uma terceira passagem não envia de novo se o status não mudou.
- Token indisponível: zero POST em `/batches`, status segue `pendente`.

### Anti-padrões

- Reenviar o que já está `armazenado` com o mesmo status.
- Enfileirar rejeitada, evento solto ou nota sem XML.
- Gerar XML no formato do PDF "NFS-e-Cancelamento" do portal.

## Phase 6: Tela na empresa

**How this serves the primary goal:** o escritório liga e acompanha a integração no detalhe da empresa, nos dois temas, com carregamento, vazio e erro.

### O que implementar

Um painel "Domínio" em `frontend/src/features/empresas/DetalheEmpresa.tsx`, no mesmo `Painel` das outras seções. Dados por `useQuery` em `GET /api/empresas/{id}/dominio` e mutações com `api` (`frontend/src/lib/api.ts`).

Estados:

- carregando: `Esqueleto`, como o restante da página;
- vazio (não ligada): texto curto do que a chave faz e um campo para colar a chave. Conferir mostra contabilidade, cliente e CNPJ antes de ativar. Caixa do Box-e desligada por padrão;
- erro de rede ou 422 de CNPJ: `Aviso` no tom de erro, a chave some do campo depois do uso e não fica em estado global;
- ligada: nomes, CNPJ, data de ativação, contagens (pendentes, enviadas, armazenadas, erros) e a última mensagem. Ação de desligar pede confirmação, no padrão da zona de perigo que já existe na página.

Datas em dd/mm/aaaa. Sem valor em R$ neste painel.

### Verificação

Com o backend de desenvolvimento e um escritório de teste (banco isolado, sem o banco real):

- abrir o detalhe de uma empresa e ver o painel vazio;
- conferir com a integração desligada no servidor mostra o erro "integração não configurada", sem tela quebrada;
- repetir nos dois temas (`contask-tema`);
- a resposta de rede do navegador não contém chave nem token.

Não depende de credencial real da Thomson Reuters. O caminho feliz da ativação fica coberto pelo teste da fase 4 com mock.

### Anti-padrões

- Tela nova fora do detalhe da empresa.
- Mostrar a chave de volta "mascarada" com um pedaço do segredo.
- Tratar só o tema claro.

## Phase 7: Verificação

**How this serves the primary goal:** prova que o escritório consegue ligar a empresa e que as notas saem com um token só, sem vazar segredo e sem inventar leiaute.

### O que conferir

- `.venv\Scripts\python -m pytest` a partir da raiz.
- Busca no diff por `did=`, `Cookie` no cliente do Domínio, `client_secret` em f-string de log, e header `x-integration-key` montado com a chave do contador no envio do lote.
- O teste de isolamento entre escritórios passa nas rotas novas.
- O teste do token único (fase 3) passa.
- A tela da fase 6 foi aberta no navegador nos dois temas, no estado vazio e no estado de erro.

A homologação com a Thomson Reuters (pedido de `client_id`, chave de teste e um XML real) é passo manual de quem tem a parceria. Não é tarefa desta branch. Se o XML nacional for recusado, não se improvisa conversor aqui.

### Anti-padrões

- Apontar teste para `dados/contask.db` real.
- Dar a fase por pronta com pytest verde e a tela sem abrir.
