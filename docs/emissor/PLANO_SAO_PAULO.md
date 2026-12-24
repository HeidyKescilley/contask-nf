# NFS-e de São Paulo (Nota do Milhão): pesquisa e plano

Pesquisa de 24/12/2026. Fonte principal: manual do web service da Prefeitura, versão 3.3.9
(notadomilhao.sf.prefeitura.sp.gov.br, NFe_Web_Service-v3.3.9.pdf).

## O que vale em São Paulo hoje

- **Simples Nacional (ME e EPP):** desde 01/11/2026 emite só pelo Emissor Nacional (Resolução CGSN 191/2026).
  O Contask já atende esses clientes pelo emissor atual. O sistema da Prefeitura fica só para consulta e para notas
  com fato gerador até 31/10/2026.
- **Demais empresas (Lucro Presumido, Lucro Real):** continuam emitindo no sistema da Prefeitura (Nota do Milhão /
  NFS-e Paulistana), com o leiaute versão 2 (campos de IBS e CBS opcionais durante a transição).
- **Compartilhamento com o ADN:** desde 2026 a Prefeitura manda as notas para o Ambiente de Dados Nacional.

## O que já chega hoje pelo ADN (produção, 24/12/2026)

- 5.602 notas emitidas no sistema da Prefeitura de SP (chave começando com `35503081`), de dez/2025 a dez/2026, cerca
  de 450 por mês, em 186 empresas do sistema. São 5.494 tomadas e 108 prestadas.
- 163 notas de SP vieram do Emissor Nacional (`35503082`).
- Empresas ativas cadastradas na cidade de São Paulo: 8 (6 no Simples, 2 fora). Só 1 emite pelo Contask.

Conclusão: ao contrário do ISSNet do DF, **as notas de SP já chegam pelo ADN**. A busca própria só é necessária se a
conferência mostrar notas faltando.

## Web service da Prefeitura (resumo do manual)

- Endereços: `https://nfews.prefeitura.sp.gov.br/lotenfe.asmx` (síncrono, versões 1 e 2) e
  `.../lotenfeasync.asmx` (assíncrono). O endereço antigo `nfe.prefeitura.sp.gov.br/ws` não aceita a versão 2 e
  será desligado.
- **Não há ambiente de homologação.** O teste é o `TesteEnvioLoteRPS`, na produção: faz todas as validações e não
  gera nota.
- SOAP com TLS 1.2 e certificado nos dois lados; XML assinado (XMLDSig enveloped, RSA com SHA-1), e cada RPS leva
  uma assinatura própria (texto montado com os campos da nota).
- Métodos: EnvioRPS, EnvioLoteRPS, TesteEnvioLoteRPS, ConsultaNFe, ConsultaNFeEmitidas, ConsultaNFeRecebidas,
  ConsultaLote, ConsultaInformacoesLote, CancelamentoNFe, ConsultaCNPJ (CCM vinculado ao CNPJ e se já emite), e as
  versões assíncronas.
- Consultas por período: até 31 dias por pedido, páginas de 50 notas (pedir a página seguinte enquanto vierem 50).
  Mensagem até 500 KB.
- A nota consultada traz a **chave da nota nacional** (`tpChaveNotaNacional`), que permite casar com o que veio do ADN
  sem duplicar.
- **Quem pode assinar:**
  - emissão e cancelamento: só o certificado da própria empresa (com o CNPJ dela);
  - consultas de emitidas, recebidas e lote: também o contador, se estiver cadastrado em "Configurações do Perfil do
    Contribuinte", ou um usuário que a empresa autorizou em "Gerenciamento de Usuários".
  - Ou seja: **puxar pode ser pela contabilidade; emitir e cancelar, só com o certificado próprio da empresa.**

## Plano

### Fase 1: conferência (só leitura, poucos dias)

1. Cliente do web service (`app/emissor/saopaulo/soap.py`): SOAP, TLS com o certificado, assinatura, leitura das
   respostas e dos erros (tabela de erros do manual em `mensagens.py`).
2. ConsultaCNPJ para achar o CCM e saber se a empresa emite NFS-e.
3. Script de conferência: para as 2 empresas fora do Simples (e alguns tomadores), lê um mês pelo
   ConsultaNFeEmitidas e ConsultaNFeRecebidas e compara as chaves nacionais com o que já está no banco.
4. Resultado decide a fase 2: se não faltar nada, a captura de SP fica só com o ADN e a fase 2 não é feita.

Requisito: a empresa com certificado próprio no Contask, ou a contabilidade cadastrada como contador no perfil da
empresa na Prefeitura.

### Fase 2: busca complementar (só se a fase 1 achar falta)

Mesmo desenho do ISSNet (`jobs/issnet.py`): agenda, fila e threads próprias; origem `nfsp`; só grava as chaves que o
ADN não trouxe e cede a nota quando o ADN a trouxer; aviso de fase de teste nas telas e na Central de Buscas.
Conversão do XML da Prefeitura para os campos do Contask (`DadosNfse`), com status cancelada pela data de
cancelamento.

### Fase 3: emissão (empresas de SP fora do Simples)

1. Cadastro: CCM da empresa (achado pelo ConsultaCNPJ), regime e o código de serviço municipal de SP (lista própria,
   como `ctribmun_df`). Sem certificado próprio, a tela explica que a Prefeitura não aceita emissão pela contabilidade.
2. Montagem do RPS na versão 2 (com IBS e CBS quando a empresa informar), assinatura do RPS e envio pelo EnvioLoteRPS
   síncrono (um RPS por lote). Numeração de RPS controlada como no ISSNet (`emissor/issnet/rps.py`).
3. Teste: cada tela e cada caso passam primeiro pelo TesteEnvioLoteRPS (não gera nota). A primeira nota real só com os
   dados confirmados pela pessoa, como em todo o emissor.
4. Cancelamento pelo CancelamentoNFe (assinatura de cancelamento) e PDF: gerado pelo Contask a partir dos dados da
   nota, com o link oficial de conferência da Prefeitura.
5. O emissor decide o caminho pelo município e regime: SP fora do Simples usa a Prefeitura; o resto continua na Sefin.
   Assistente, WhatsApp, recorrência e API pública passam a usar o mesmo caminho.

### Fora do escopo

Emissão pela contabilidade (a Prefeitura não permite), guias de ISS e Simples Nacional (já está no Emissor Nacional).

### Pendências antes de começar

- Liberação de quem é dono do projeto para chamar o web service de SP em produção: na fase 1 e 2 só leitura; na fase 3
  o TesteEnvioLoteRPS e, depois, emissão real só com confirmação.
- Uma empresa piloto fora do Simples, com certificado A1 próprio no Contask.

## Resultado (24/12/2026)

- **Fase 1, conferência:** o ADN está completo para São Paulo. Numeração contígua das prestadas das empresas
  de SP desde janeiro de 2026 e os cancelamentos chegam como eventos. As consultas diretas à Prefeitura
  (emitidas e recebidas) funcionam com o certificado da própria empresa; com o da contabilidade dão 1402 até a
  empresa cadastrar a contabilidade como contador no portal da Prefeitura.
- **Fase 2, busca complementar:** não precisa (nada falta no ADN).
- **Fase 3, emissão:** pronta (`emissor/saopaulo/envio.py`, canal `sao_paulo` em `motor.py`). Empresa da cidade de
  SP fora do Simples emite pela Prefeitura com o certificado A1 dela (procuração dá 1107), sempre em produção.
  Leiaute conferido no `TesteEnvioLoteRPS` (não gera nota) com o certificado da PPN, filial de SP: sucesso, sem
  erro. Achados na produção, diferentes do manual:
  - cabeçalho usa `CPFCNPJRemetente` e `transacao` minúsculo; raiz com prefixo e filhos sem namespace;
  - versão 2 exige o grupo `IBSCBS` (finNFSe, indFinal, cIndOp, indDest, valores/trib/gIBSCBS/cClassTrib);
  - `ValorInicialCobrado` foi desligado (erro 640): usar `ValorFinalCobrado`;
  - alíquota em fração (0.029); a Prefeitura adota a vigente do código se for outra (alerta 208).
- O RPS usa a série e o número do Contask. Falha de rede: consulta pelo RPS antes de qualquer reenvio.
- A nota volta com a chave nacional; o XML nacional vem da Sefin (leitura) ou, depois, da busca do ADN
  (`envio.conciliar`, chamado na busca e no PDF). Até lá a nota fica autorizada sem PDF.
- Conta de demonstração: não emite por São Paulo (nada sai do servidor).
- **Primeira nota real:** só com os dados confirmados pela pessoa (código de serviço, alíquota, tomador e valor).
