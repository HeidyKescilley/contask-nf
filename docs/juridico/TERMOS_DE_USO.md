# Termos de Uso do Contask NF

> **Rascunho para revisão jurídica.** Os campos entre colchetes precisam ser preenchidos antes de
> publicar. Versão 1, de 06/12/2026.

Estes termos valem para todo uso do Contask NF (site contasknf.com.br e sistema
app.contasknf.com.br). Ao criar uma conta ou usar o sistema, você concorda com eles.

## 1. Quem oferece o serviço

O Contask NF é oferecido por **[RAZÃO SOCIAL]**, CNPJ **[00.000.000/0000-00]**, com sede em
**[ENDEREÇO]**. Contato: **[E-MAIL]**.

## 2. O que o Contask NF faz

- **Notas de serviço (NFS-e):** consulta, guarda e organiza as NFS-e prestadas e tomadas que estão
  no Ambiente de Dados Nacional (ADN), com o certificado digital ou a procuração que você
  configurar. Essas consultas são só de leitura.
- **Emissor de NFS-e:** emite e cancela notas pelo Sistema Nacional da NFS-e, sempre com os dados
  que você preencher e confirmar.
- **Notas de entrada (NF-e):** captura as NF-e de mercadorias destinadas às suas empresas pela
  Distribuição de DF-e da SEFAZ. Veja a seção 5, sobre a Ciência da Operação.
- **Exportação e integração:** arquivos XML e PDF, planilhas e uma API para sistemas do cliente.
- **Assistente de IA (opcional):** emite, consulta e cancela notas conversando, sempre com a
  confirmação do usuário antes de qualquer emissão ou cancelamento. Regras no contrato (cláusula 9).
- **Consulta tributária:** orientação sobre os códigos da reforma tributária (IBS e CBS) e as
  retenções de um serviço. É apoio à decisão e não substitui a análise do contador.

## 3. Conta, acesso e certificados

1. Há dois tipos de conta: **Contador** (escritório com várias empresas) e **Empresa** (um CNPJ).
2. Você só pode cadastrar empresas das quais tenha autorização para cuidar: certificado digital
   da própria empresa ou procuração eletrônica válida. O sistema nunca consulta, emite ou
   manifesta notas de empresas fora do seu cadastro.
3. O certificado digital A1 e a senha dele são guardados cifrados. Nunca aparecem em tela,
   relatório ou registro do sistema. Eles são usados só para as funções descritas nestes termos.
4. Você responde pelo sigilo da sua senha de acesso e pelos usuários que convidar.

## 4. Emissão de notas

O Contask NF transmite as notas exatamente com os dados que você informar. O conteúdo da nota
(tomador, valores, tributos, retenções, descrição) é de responsabilidade de quem emite. O
cancelamento segue as regras e os prazos do município e do Sistema Nacional.

## 5. Notas de entrada e Ciência da Operação

1. **O que é.** Pela regra da SEFAZ, o destinatário de uma NF-e recebe primeiro só um resumo da
   nota. O XML completo só é liberado depois que o destinatário registra um evento de
   manifestação. O evento usado é a **Ciência da Operação** (código 210210), previsto no Ajuste
   SINIEF 07/05.
2. **O que o Contask NF faz.** Nas empresas em que a captura de notas de entrada estiver ligada,
   o sistema **registra a Ciência da Operação automaticamente**, em nome da empresa destinatária
   e com o certificado digital dela, em cada NF-e nova que chegar. Depois disso, baixa o XML
   completo. Essa é a mesma prática dos sistemas de captura de XML do mercado.
3. **O que a ciência significa.** A Ciência da Operação **não é manifestação conclusiva**. Ela
   não confirma nem recusa a compra. Apenas informa à SEFAZ que a empresa tomou conhecimento de
   que a nota foi emitida.
4. **O que continua com você.** As manifestações conclusivas são Confirmação da Operação,
   Desconhecimento da Operação e Operação não Realizada. Elas são de responsabilidade da empresa
   destinatária. O Contask NF só registra uma delas quando um usuário pede e confirma na tela.
   - Pelo Ajuste SINIEF 14/2026, vigente desde 01/06/2026, o prazo é de 90 dias contados da
     autorização da NF-e.
   - Sem manifestação conclusiva nesse prazo, a operação é considerada realizada, com os mesmos
     efeitos da Confirmação. Isso acontece com ou sem a Ciência registrada.
   - Para notas que não reconhecer (por exemplo, emitidas indevidamente contra o seu CNPJ),
     registre o Desconhecimento dentro do prazo.
5. **Como desligar.** A captura e a ciência automática podem ser desligadas a qualquer momento,
   empresa por empresa. Com elas desligadas, nenhuma ciência é registrada, e as notas novas ficam
   só com o resumo.
6. **Limites da SEFAZ.**
   - A SEFAZ disponibiliza apenas as notas dos últimos 90 dias.
   - Ela exige um certificado da mesma raiz de CNPJ da empresa. Procuração eletrônica não vale
     para esse serviço.
   - A SEFAZ limita a frequência das consultas por CNPJ. Se a empresa usar outro sistema de
     captura ao mesmo tempo, os dois dividem esse limite, e a SEFAZ pode bloquear as consultas por
     1 hora. Nesse caso a captura atrasa, sem perda de notas dentro dos 90 dias.
7. **Autorização.** Ao ligar a captura de uma empresa, você declara ter poderes para autorizar,
   em nome dela, o registro da Ciência da Operação e o download dos XMLs.

## 6. Planos, limites e pagamento

Os planos, preços e limites (como o número de CNPJs de cada plano) estão na página de vendas e no contrato. Não há limite de XMLs.
O teste grátis tem limites próprios, informados no cadastro.

## 7. Dados pessoais (LGPD)

1. Em relação aos dados das notas, o Contask NF atua como **operador**, e o cliente é o
   **controlador** (Lei 13.709/2018).
2. Os dados são usados só para prestar o serviço. Não são vendidos nem cedidos a terceiros, exceto
   quando a lei ou uma autoridade exigir.
3. Os servidores ficam no Brasil.
4. As gravações de uso da tela mascaram os dados dos clientes.
5. As funções de IA usam provedores de inteligência artificial contratados pelo Contask NF, que
   recebem só os dados necessários para responder a cada pedido: **[LISTA DE PROVEDORES DE IA]**.
6. Pedidos sobre dados pessoais vão para **[E-MAIL]**.

## 8. Disponibilidade e responsabilidade

1. O Contask NF depende de serviços do governo (ADN, Sefin Nacional, SEFAZ e prefeituras). Quando
   eles ficam fora do ar ou mudam as regras, o sistema pode atrasar ou parar funções sem aviso
   prévio. Corrigimos o mais rápido possível.
2. O sistema é uma ferramenta de apoio. A escrituração fiscal, a apuração de tributos e as
   obrigações acessórias continuam sendo responsabilidade do contribuinte e do seu contador.
3. A responsabilidade do Contask NF fica limitada ao valor pago nos últimos 12 meses, exceto nos
   casos em que a lei não permite essa limitação.

## 9. Encerramento

Você pode encerrar a conta quando quiser. Os XMLs ficam disponíveis para exportação por
**[30]** dias depois do encerramento. Depois disso, são apagados, junto com os certificados.

## 10. Mudanças nestes termos

Mudanças relevantes são avisadas por e-mail e no sistema com pelo menos 15 dias de antecedência.
Quando a nova versão entra em vigor, o sistema pede o aceite de cada usuário, que só volta a usar
o sistema depois de aceitar. O aceite fica registrado com data, hora, IP e a versão aceita.

## 11. Foro

Fica eleito o foro de **[CIDADE/UF]**.
