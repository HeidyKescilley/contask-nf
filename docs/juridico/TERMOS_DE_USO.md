# Termos de Uso do Contask NF

> Versão 3 (rascunho, ainda não publicada): inclui as ferramentas da reforma tributária. A versão em
> vigor é a 2, de 16/12/2026. Texto publicado em Administração > Termos e contrato; este arquivo é a
> fonte da próxima versão. Revisão jurídica recomendada.

Estes Termos de Uso regulam todo acesso e uso do Contask NF, incluindo o site contasknf.com.br e o sistema app.contasknf.com.br. Ao criar uma conta ou usar o sistema, você declara que leu estes termos e o Contrato de Prestação de Serviços (aba Contrato) e concorda com eles. Quem não aceitar a versão em vigor não consegue usar o sistema.

## 1. Quem oferece o serviço

1. O Contask NF é uma marca e um sistema da **VERTICE FOUR LTDA**, sociedade empresária limitada inscrita no CNPJ sob o nº **57.606.932/0001-08**, com sede na Avenida ADE Águas Claras, Conjunto 19, Lote 11, Parte 1A, Arniqueira, Brasília/DF, CEP 71989-000.
2. Nestes termos, "Contask NF" quer dizer a VERTICE FOUR LTDA e o sistema que ela oferece.
3. Contato, suporte e pedidos sobre dados pessoais: **notas@contasknf.com.br**.

## 2. O que o Contask NF faz

- **Notas de serviço (NFS-e):** consulta, guarda e organiza as NFS-e prestadas e tomadas disponíveis no Ambiente de Dados Nacional (ADN), com o certificado digital ou a procuração eletrônica que o usuário configurar. Essas consultas são somente de leitura.
- **Emissor de NFS-e:** emite e cancela notas pelo Sistema Nacional da NFS-e, sempre com os dados preenchidos e confirmados pelo usuário.
- **Notas de entrada (NF-e):** captura as NF-e de mercadorias destinadas às empresas cadastradas, pela Distribuição de DF-e da SEFAZ. Veja a seção 5.
- **Busca no ISSNet do DF (em teste):** consulta, somente para leitura, as NFS-e do ISSNet que não chegam ao ADN, nas empresas com certificado próprio ou procuração confirmada.
- **Exportação e integração:** arquivos XML e PDF, planilhas, fechamento do mês e uma API para os sistemas do cliente.
- **Assistente de IA (opcional):** consulta, emite e cancela notas por conversa, sempre com a confirmação do usuário antes de qualquer emissão ou cancelamento. Regras na cláusula 10 do contrato.
- **Consulta tributária:** orientação sobre os códigos da reforma tributária (IBS e CBS) e as retenções de um serviço. É apoio à decisão e não substitui a análise de um contador.
- **Reforma tributária (em teste):** consulta de produtos pelo NCM, simulador da CBS e do IBS a partir das notas de um ano, check-up de fornecedores e monitor de créditos.
  - O simulador e o monitor são **estimativas**, feitas com as regras conhecidas da LC 214/2025, alíquotas de referência e premissas que o usuário pode mudar. Não são apuração de tributo, não substituem a análise de um contador e podem mudar com a regulamentação.
  - Os XMLs enviados ao simulador ficam guardados só na simulação, no escritório do usuário, e saem quando ela é apagada.
  - O check-up de fornecedor usa dados públicos (cadastro do CNPJ na Receita, cadastros de sanções do Portal da Transparência) e a certidão de débitos federais (CND) emitida a pedido do usuário por um prestador especializado. Cada consulta respondida pela Receita conta no limite mensal do plano, inclusive quando ela informa que não libera a certidão por pendência; a consulta que fica sem resposta não conta, e o saldo não passa para o mês seguinte. A nota é um indicador de risco, não uma afirmação sobre a idoneidade da empresa avaliada, e serve só para a decisão de compra do usuário.

## 3. Conta, acesso e certificados

1. A conta pode ser do tipo **Contador** (escritório com várias empresas) ou **Empresa** (um CNPJ, ou até 3 ou 5 nos planos Empresa Plus e Pro).
2. Só é permitido cadastrar empresas para as quais o usuário tenha autorização, por certificado digital da própria empresa ou procuração eletrônica válida. O sistema não consulta, emite nem manifesta notas de empresas fora do cadastro do usuário.
3. O certificado digital A1 e a senha dele são guardados cifrados. Não aparecem em telas, relatórios ou registros do sistema e são usados somente para as funções descritas nestes termos.
4. O usuário responde pelo sigilo da sua senha, pelos usuários que convidar e pelo que for feito com o acesso dele.

## 4. Emissão de notas

O Contask NF transmite as notas exatamente com os dados informados pelo usuário. O conteúdo da nota (tomador, valores, tributos, retenções e descrição) é de responsabilidade de quem emite. O cancelamento segue as regras e os prazos do município e do Sistema Nacional.

## 5. Notas de entrada e Ciência da Operação

1. **O que é.** Pela regra da SEFAZ, o destinatário de uma NF-e recebe primeiro só um resumo da nota. O XML completo só é liberado depois que o destinatário registra um evento de manifestação. O evento usado é a **Ciência da Operação** (código 210210), previsto no Ajuste SINIEF 07/05.
2. **O que o Contask NF faz.** Nas empresas em que a captura de notas de entrada estiver ligada, o sistema registra a Ciência da Operação automaticamente, em nome da empresa destinatária e com o certificado digital dela, em cada NF-e nova. Em seguida, baixa o XML completo.
3. **O que a ciência significa.** A Ciência da Operação não é manifestação conclusiva. Não confirma nem recusa a operação; só informa à SEFAZ que a empresa tomou conhecimento da emissão da nota.
4. **Manifestações conclusivas.** Confirmação da Operação, Desconhecimento da Operação e Operação não Realizada são de responsabilidade da empresa destinatária. O Contask NF só registra uma delas quando o usuário pede e confirma na tela.
   - Pelo Ajuste SINIEF 14/2026, em vigor desde 01/06/2026, o prazo é de 90 dias contados da autorização da NF-e.
   - Sem manifestação conclusiva nesse prazo, a operação é considerada realizada, com os mesmos efeitos da Confirmação, com ou sem a Ciência registrada.
   - Notas não reconhecidas, como as emitidas indevidamente contra o CNPJ da empresa, devem receber o Desconhecimento dentro do prazo.
5. **Desligamento.** A captura e a ciência automática podem ser desligadas a qualquer momento, empresa por empresa. Desligadas, nenhuma ciência é registrada e as notas novas ficam só com o resumo.
6. **Limites da SEFAZ.**
   - A SEFAZ disponibiliza apenas as notas dos últimos 90 dias.
   - Ela exige certificado da mesma raiz de CNPJ da empresa. Procuração eletrônica não vale para esse serviço.
   - A SEFAZ limita a frequência de consultas por CNPJ. Se a empresa usar outro sistema de captura ao mesmo tempo, os dois dividem esse limite, e a SEFAZ pode bloquear as consultas por 1 hora. A captura atrasa, sem perda de notas dentro dos 90 dias.
7. **Autorização.** Ao ligar a captura de uma empresa, o usuário declara ter poderes para autorizar, em nome dela, o registro da Ciência da Operação e o download dos XMLs.

## 6. Planos, teste grátis e pagamento

1. Os planos, preços e limites estão no contrato (cláusula 6) e na página de vendas. Os planos limitam o número de CNPJs ativos e de certidões de fornecedor por mês; não há limite de XMLs. A conta **só da Reforma tributária** usa apenas as ferramentas da reforma, sem empresas, notas nem emissor.
2. O teste grátis dura 30 dias (7 dias na conta só da Reforma tributária), sem cobrança, com os limites informados no cadastro. Terminado o teste, o acesso fica restrito à tela de pagamento até a escolha de um plano.
3. A mensalidade é paga pelo Asaas (boleto, Pix ou cartão de crédito), com vencimento todo dia 15. O Contask NF não vê nem guarda dados de cartão.
4. Mensalidade em aberto por mais de 5 dias depois do vencimento restringe o acesso à tela de pagamento. Os dados continuam guardados, e o acesso volta assim que o pagamento é confirmado.

## 7. Dados pessoais (LGPD)

1. Em relação aos dados das notas e das empresas cadastradas, o Contask NF atua como **operador**, e o cliente como **controlador**, nos termos da Lei 13.709/2018 (LGPD). Em relação aos dados de cadastro e de cobrança dos próprios usuários, o Contask NF é controlador.
2. Os dados são usados somente para prestar o serviço, cobrar a mensalidade, dar suporte e cumprir obrigações legais. Não são vendidos nem cedidos a terceiros, salvo quando a lei ou uma autoridade exigir.
3. O sistema, o banco de dados e os backups ficam em servidores no Brasil.
4. Para prestar o serviço, o Contask NF usa estes fornecedores, que recebem só os dados necessários:
   - **Hostinger:** servidor do sistema e envio de e-mails.
   - **Asaas Gestão Financeira:** cobrança da mensalidade (nome, CPF ou CNPJ e e-mail do pagador).
   - **FiscalAPI:** emissão da certidão de débitos federais (recebe só o CNPJ consultado).
   - **Provedores de inteligência artificial**, só para quem usa o assistente de IA: hoje a DeepSeek. Podem ser usados também Anthropic, OpenAI, xAI ou OpenRouter, com aviso prévio. Esses provedores processam os pedidos fora do Brasil (transferência internacional, art. 33 da LGPD) e não podem usar os dados para treinar modelos.
5. As gravações de uso da tela, usadas para suporte e melhoria do sistema, mascaram os dados dos clientes.
6. Pedidos sobre dados pessoais (acesso, correção, exclusão e outros direitos do art. 18 da LGPD) vão para **notas@contasknf.com.br**.

## 8. Disponibilidade e responsabilidade

1. O Contask NF depende de serviços do governo (ADN, Sefin Nacional, SEFAZ e prefeituras). Quando eles ficam fora do ar ou mudam as regras, o sistema pode atrasar ou interromper funções sem aviso prévio. As correções são feitas o mais rápido possível.
2. O sistema é uma ferramenta de apoio. A escrituração fiscal, a apuração de tributos e as obrigações acessórias continuam sendo responsabilidade do contribuinte e do seu contador.
3. A responsabilidade do Contask NF fica limitada ao valor pago pelo cliente nos últimos 12 meses, exceto nos casos em que a lei não permite essa limitação.

## 9. Encerramento

O cliente pode cancelar a assinatura e encerrar a conta quando quiser, sem multa. O acesso continua até o fim do período já pago. Os XMLs ficam disponíveis para exportação por 30 dias depois do encerramento; depois desse prazo, são apagados, junto com os certificados.

## 10. Alterações nestes termos

Alterações relevantes são comunicadas por e-mail e no sistema. Quando uma nova versão entra em vigor, o sistema pede o aceite de cada usuário, que só volta a usar a plataforma depois de aceitar. Quem não concordar pode encerrar a conta, nas condições da seção 9. O aceite fica registrado com data, hora, IP, navegador e a versão aceita.

## 11. Foro

Estes termos seguem a lei brasileira. Fica eleito o foro de Brasília/DF, ressalvado o foro do domicílio do cliente quando a lei garantir esse direito.
