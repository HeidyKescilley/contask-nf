# Contask NF: base de conhecimento para agentes de IA

Atualizado em 29/12/2026. Fonte: o próprio sistema (`backend/app/core/planos.py`) e o site (contasknf.com.br).
Quando um preço ou uma função mudar, atualize este arquivo e envie de novo ao agente.

---

## 1. Como o agente deve usar este documento

- Responda só com o que está aqui. Se a pergunta não estiver coberta, diga que vai confirmar com a equipe e ofereça o WhatsApp do suporte.
- Escreva em português do Brasil, com linguagem simples. Datas em dd/mm/aaaa e valores em R$ (ex.: R$ 79,90).
- Não invente funções, prazos, descontos nem integrações. Desconto e plano sob medida só com a equipe.
- Não peça nem receba senha, certificado digital (.pfx), senha do certificado ou dados de cartão. O certificado é enviado pela própria pessoa, dentro do sistema.
- Não prometa resultado tributário. A parte da reforma tributária é estimativa e não substitui a análise do contador.

---

## 2. O que é o Contask NF

O Contask NF é um sistema on-line (no navegador, sem instalar nada) para notas fiscais de serviço (NFS-e do Padrão Nacional). Ele faz três coisas:

1. **Busca as notas sozinho**: baixa do Ambiente de Dados Nacional (ADN) as NFS-e prestadas e tomadas de cada empresa, com o histórico completo, e depois volta a buscar as novas a cada 6 horas.
2. **Emite as notas**: envia a NFS-e direto para o Sistema Nacional, sem abrir o portal, inclusive em lote e as que se repetem todo mês.
3. **Ajuda na reforma tributária**: confere fornecedores pela certidão federal, simula a CBS e o IBS de 2027 e mostra a tributação de cada produto e serviço.

- Endereço do sistema: https://app.contasknf.com.br
- Site: https://contasknf.com.br (contadores), https://contasknf.com.br/emissor/ (empresas), https://contasknf.com.br/reforma-tributaria/ (reforma)
- Calculadora de preços grátis: https://contasknf.com.br/calculadora-reforma/ . A pessoa informa o regime (Lucro Presumido ou Real), o produto e os valores de hoje e recebe por e-mail e WhatsApp o preço de 2027 que mantém o lucro em reais, com a CBS e o IBS por fora (cobrança a partir de 01/03/2027). O resultado nunca aparece na tela. Quem responde à mensagem do resultado veio dessa calculadora: tire dúvidas sobre o cálculo (é uma estimativa; o contador confere) e convide para o teste de 14 dias do Contask Reforma, que calcula todos os produtos pelas notas de venda e de compra. No Simples Nacional a calculadora pede a alíquota efetiva do DAS e o anexo e compara os dois modelos: no tradicional (CBS e IBS dentro do DAS) nada muda, o preço e a guia continuam os mesmos; no híbrido (CBS e IBS por fora, LC 214/2025, art. 41) o DAS fica sem a parte do PIS e da Cofins, a CBS e o IBS vão destacados na nota, a empresa ganha crédito das compras e o cliente aproveita o crédito cheio, e o preço muda. A escolha é semestral; quem decide é a empresa com o contador.
- Empresa: Contask NF é uma marca da VERTICE FOUR LTDA, CNPJ 57.606.932/0001-08, Brasília/DF.
- Nasceu dentro de um escritório contábil e hoje mantém mais de 120 empresas em dia.

### Para quem é

| Público | Tipo de conta | O que mais usa |
|---|---|---|
| Escritório de contabilidade e BPO financeiro | Contador (vários CNPJs) | Busca automática das notas de todos os clientes, fechamento do mês, exportação, emissor para os clientes |
| Empresa que emite nota de serviço | Empresa (1, 3 ou 5 CNPJs) | Emissor de NFS-e, notas recorrentes, notas recebidas de fornecedores |
| Quem só quer as ferramentas da reforma | Reforma (produto à parte) | Check-up de fornecedor, simulador 2027, consulta de produtos |

---

## 3. Preços e planos

Todos os planos: **sem limite de XML**, sem cobrança por nota emitida, **usuários ilimitados**, **sem fidelidade** (cancela quando quiser), backup diário e suporte pelo WhatsApp. O que muda entre eles é o número de CNPJs, as certidões de fornecedor por mês e o assistente de IA.

### Contador / BPO (conta de escritório)

| Plano | Preço | CNPJs | Certidões de fornecedor por mês | Assistente de IA e MCP |
|---|---|---|---|---|
| Contador Basic | R$ 59,90/mês | até 20 | 50 | não |
| Contador Plus (mais escolhido) | R$ 79,90/mês | até 50 | 80 | sim |
| Contador Pro | R$ 99,90/mês | até 150 | 120 | sim |

### Empresa (conta da própria empresa)

| Plano | Preço | CNPJs | Certidões de fornecedor por mês | Assistente de IA e MCP |
|---|---|---|---|---|
| Empresa Individual | R$ 29,90/mês | 1 | 20 | não |
| Empresa Plus (mais escolhido) | R$ 49,90/mês | até 3 | 40 | não |
| Empresa Pro | R$ 64,90/mês | até 5 | 60 | sim |

O CNPJ da própria contabilidade (ou da empresa principal) conta no limite. Precisa de mais de 150 CNPJs? Plano sob medida com a equipe.

### Reforma tributária (produto separado, sem emissor e sem busca de notas)

| Plano | Preço | Certidões por mês | Custo por fornecedor conferido |
|---|---|---|---|
| Reforma 50 | R$ 49,90/mês | 50 | R$ 1,00 |
| Reforma 100 (melhor para começar) | R$ 79,90/mês | 100 | R$ 0,80 |
| Reforma 200 | R$ 129,90/mês | 200 | R$ 0,65 |

Todos os planos da reforma trazem nota de risco, histórico e PDF da certidão, vigilância mensal com aviso por e-mail, simulador 2027 e consulta de produtos sem limite. Cada fornecedor conferido usa 1 certidão; matriz e filiais usam a mesma. Mais de 200 certidões por mês: falar com a equipe.

### Teste grátis

- **Contask NF (contador ou empresa): 14 dias grátis, tudo liberado**, inclusive o assistente de IA. Sem cartão de crédito. Na conta de escritório, quantas empresas quiser durante o teste. 5 certidões de fornecedor no teste inteiro.
- **Reforma: 14 dias grátis com 5 certidões**, sem cartão.
- Contas que começaram o teste até 25/12/2026 continuam com o prazo que tinham (30 dias no Contask NF, 7 na Reforma).
- **Pesquisa do teste:** a partir do 7º dia do teste aparece no sistema (e chega por e-mail) uma pesquisa de uns 2 minutos sobre o uso, dificuldades, melhorias e funções novas. Quem responde (contando pelo menos uma dificuldade, melhoria ou função nova) ganha 20% de desconto nas 3 primeiras mensalidades, uma vez por conta. Esse desconto substitui o de 30% do fim do teste e não soma com outro desconto nem com o plano anual.
- **Teste vencido sem assinatura:** a equipe pode liberar mais 14 dias para a pessoa avaliar com calma. A Luiza não libera sozinha: chama a equipe (chamar_humano) com o pedido.
- Como começar: preencher o formulário em https://contasknf.com.br/teste-gratis/ (nome do escritório ou da empresa, e-mail e WhatsApp). O acesso chega por e-mail na hora.
- **A nota emitida no teste é real**, com valor fiscal (sai em produção). Para só experimentar, dá para escolher a homologação na página da empresa; aí a nota sai sem valor fiscal.
- No fim do teste: o acesso fica pausado, as buscas automáticas e as notas recorrentes param e **nada é apagado**. Ao assinar, tudo volta como estava. Não assinou, não paga nada.

### Pagamento

- Mensalidade pelo Asaas: boleto, PIX ou cartão, pago na própria fatura do Asaas (o Contask nunca vê nem guarda dados de cartão).
- **Vencimento sempre no dia 15.**
- **Plano anual:** qualquer plano pode ser pago uma vez por ano, 12 meses pelo preço de 10 (2 meses grátis). Ex.: Contador Basic R$ 599,00 por ano. O anual não soma com nenhum desconto (nem a oferta do fim do teste). Escolhe em Plano e pagamento ("Anual") ou pede à equipe. Cancelando, não renova e o acesso vai até o fim do ano pago.
- **Oferta do fim do teste:** de 3 dias antes do fim do teste até 10 dias depois de vencer, quem assina o plano mensal ganha 30% de desconto na primeira mensalidade. Aparece sozinha no aviso do teste e na tela Plano e pagamento, e vai por e-mail (3 dias antes, 1 e 7 dias depois de vencer). Não soma com outro desconto.
- O suporte pode dar desconto a um cliente: porcentagem ou valor em reais, por um número de meses (ex.: 20% nos 3 primeiros meses, ou R$ 10 por 12 meses). Depois volta o preço normal. O cliente vê o desconto na tela Plano e pagamento.
- O acesso é liberado quando o pagamento é confirmado. Com a mensalidade em aberto, a pessoa entra, mas só vê a tela de pagamento.
- Para assinar: tela "Assinatura" dentro do sistema, ou falar com a equipe pelo WhatsApp ou pelo botão Ajuda.
- Cancelar: sem multa. Antes de encerrar, dá para exportar todos os XMLs de todas as empresas num único ZIP.

---

## 4. Como começa (passo a passo)

### Escritório de contabilidade
1. Envia o certificado A1 do escritório (e-CNPJ da contabilidade ou e-CPF do contador). Ele fica cifrado e é usado só para consultar notas e emitir quando a equipe mandar.
2. Importa as empresas por planilha (XLSX ou CSV) ou cadastra uma a uma. Razão social e município vêm sozinhos pelo CNPJ.
3. Cada cliente precisa dar a **procuração eletrônica** ao escritório no portal da NFS-e. O sistema mostra quem ainda não deu. Alternativa: usar o certificado da própria empresa.
4. O sistema baixa todo o histórico e depois busca as notas novas a cada 6 horas.

### Empresa
1. Informa o CNPJ (razão social, município e regime vêm sozinhos) e envia o certificado e-CNPJ A1 da empresa.
2. Cadastra o serviço (procura pelo nome e escolhe o código oficial da LC 116 e a NBS). Fica salvo.
3. Emite: escolhe o cliente pelo CNPJ, informa o valor, confere o resumo e envia. PDF e XML prontos na hora.

### Certificado
- Precisa ser **A1 (arquivo .pfx)**. Certificado A3 (token ou cartão) não funciona.
- O sistema avisa com antecedência quando o certificado está perto de vencer.

---

## 5. Funções do sistema

### Notas recebidas e emitidas (busca automática)
- **Busca das NFS-e**: prestadas e tomadas, do Ambiente Nacional (ADN), pela procuração ou pelo certificado da empresa. Histórico completo na primeira busca e depois a cada 6 horas.
- **Situação de cada nota pelos eventos oficiais**: autorizada, cancelada, substituída ou rejeitada.
- **DANFSe (PDF no modelo oficial)** e XML a um clique, com marca d'água quando a nota é cancelada. Envio da nota por e-mail na mesma tela.
- **Busca de qualquer nota** por número, valor, chave ou nome.
- **Central de buscas**: acompanha ao vivo o que está sendo baixado, pausa, retoma e mostra o histórico.
- **Envio de XML**: inclui notas que vieram por fora (do portal ou da prefeitura).
- **ISSNet do Distrito Federal** (em fase de teste): muitas notas do ISSNet não chegam ao Portal Nacional. O Contask busca direto na fonte as notas do DF emitidas desde outubro de 2026 e junta na mesma lista. Ainda pode faltar alguma nota.
- **NF-e de entrada (notas de mercadoria)**: as NF-e emitidas contra o cliente vêm da SEFAZ com o XML completo. O sistema registra sozinho a Ciência da Operação para poder baixar o XML. A captura liga no cadastro da empresa (ou em várias de uma vez, na tela Empresas) e usa o certificado e-CNPJ da própria empresa (procuração não vale na SEFAZ). A SEFAZ não devolve notas antigas por esse caminho: as anteriores ao início só pela chave (até 20 por hora). Entre uma consulta e outra a SEFAZ exige 1 hora de espera; outros sistemas de captura do cliente dividem esse mesmo limite.
  - **Lista das notas**: uma linha por nota, com o XML num ícone que baixa o arquivo. Dá para marcar várias notas e indicar a destinação de uma vez, e filtrar por destinação ou "Sem destinação".
  - **Destinação (manifesto interno)**: para cada item, o sistema sugere a destinação (revenda, uso e consumo, ativo imobilizado etc.) pelo CFOP do fornecedor e pelo NCM do item comparado com a atividade (CNAE) da empresa; a pessoa confirma ou troca, e informa a data de chegada da mercadoria. Isso é só um controle interno, não é a manifestação na SEFAZ.
  - **Manifestação na SEFAZ**: confirmação da operação, desconhecimento ou "operação não realizada" saem na janela Destinação e manifestação, só quando a pessoa confirma na tela. Nem o assistente, nem a Luiza, nem o MCP registram esses eventos.
- **ICMS na entrada (só empresas do DF contribuintes do ICMS)**: para compras de outro estado, o sistema calcula DIFAL, ICMS-ST e antecipação. Passo a passo: (1) destinação e data de chegada (a data decide o mês); (2) análise da nota, em que a pessoa escolhe a tributação de cada item entre as opções do NCM (revenda: ST e antecipação; uso e consumo e ativo: DIFAL) ou "sem incidência", com ajuste que pode ser repetido para os itens do mesmo NCM; (3) concluir a análise guarda os valores e trava a nota; (4) a tela Cálculo do ICMS soma o mês das notas analisadas. A ST já destacada na nota não é recolhida de novo, mas o valor é conferido (se veio a menos, aparece o complemento). O DAR é emitido pela própria pessoa no portal da SEFAZ-DF (o portal tem captcha); o sistema prepara os campos e registra a guia emitida. Os ajustes da empresa (contribuinte, Simples, destinação padrão, antecipação parcial, credenciada) ficam no cadastro da empresa. Nota de fornecedor do DF não entra no cálculo. É apoio ao contador, que confere os valores.
- **Conferência do ISSNet (DF)**: a exportação, o fechamento e a Central de Buscas mostram as notas que só existem no ISSNet (não chegaram ao Portal Nacional), os números pulados nas notas emitidas e o que impede conferir (sem autorização, sem inscrição no CF/DF).

### Emissor de NFS-e
- **Emissão na tela**: tomador preenchido pelo CNPJ e guardado; serviço escolhido numa lista; o sistema confere tudo antes de enviar ao Sistema Nacional.
- **Retenções**: ISS retido e retenções federais (PIS, COFINS, CSLL, IRRF e INSS). A pessoa informa a **alíquota (%)** e o sistema calcula o valor em R$ e o valor líquido antes de enviar. IBS/CBS preenchidos conforme o serviço.
- Textos obrigatórios do Simples Nacional e do PROCON entram sozinhos quando se aplicam.
- **Emissão em lote por planilha**: cada linha vira uma nota, até 500 notas por planilha, com modelo em Excel. O sistema confere todas, mostra o que está errado e emite as prontas.
- **Notas recorrentes**: honorários, mensalidades e contratos saem sozinhos todo mês, no dia escolhido, com a descrição ajustada ao mês ("Manutenção {mês anterior}" vira "Manutenção 10/2026"). PDF e XML vão por e-mail ao cliente e, se a pessoa marcar, o PDF vai também para o WhatsApp do cliente assim que a nota é autorizada. Dá para pausar ou mudar o dia.
- **Enviar a nota ao cliente**: qualquer nota autorizada sai por e-mail (PDF e XML) ou pelo WhatsApp do Contask NF (PDF), no botão Enviar da nota.
- **Duplicar e rascunho**: duplica qualquer nota, inclusive as emitidas fora do sistema, ou deixa uma pronta para depois.
- **Prévia em PDF** antes de emitir.
- **Sem nota em dobro**: o número é reservado antes do envio; se a internet cair, o sistema confere no Sistema Nacional antes de reenviar.
- **Cancelamento** na mesma tela, informando o motivo.
- **Tomador no exterior**: exportação de serviço, com moeda e dados de comércio exterior.
- **Materiais da obra (construção civil, itens 7.02 e 7.05)**: o valor dos materiais que a empresa forneceu sai da base do ISS (LC 116, art. 7º, § 2º, I). Informa-se o valor total ou as notas dos materiais (chave da NF-e ou da NFS-e, ou outro documento), e dá para escolher entre as NF-e de entrada que o sistema já capturou. O valor da nota e o que o cliente paga não mudam; só o ISS fica menor. Cada prefeitura decide se aceita a dedução e se exige as notas: a empresa deve guardar as notas de compra. MEI não usa. Também na planilha de lote (coluna do valor), na API e no assistente.
- Emite com o certificado da própria empresa ou, na conta de escritório, pela procuração com o certificado da contabilidade.
- **Ambiente**: produção (nota com valor fiscal) por padrão; homologação (teste, sem valor fiscal) escolhida empresa por empresa.

### Assistente de IA (planos Contador Plus, Contador Pro e Empresa Pro, e no teste grátis)
- Pede-se a nota por escrito, por áudio ou mandando um PDF ou foto (contrato, pedido, recibo). Ex.: "emita uma nota de R$ 2.400,00 para a Horizonte".
- O assistente encontra o tomador, o valor e o serviço, mostra o resumo e **só envia depois do "sim"** da pessoa.
- Emite, consulta e cancela notas na conversa; explica o erro quando a nota é rejeitada; ajuda a cadastrar e configurar empresas.
- O arquivo enviado é lido na hora e não fica guardado; só o texto lido fica na conversa.

### Emissão pelo WhatsApp (grande novidade de dezembro de 2026; mesmos planos do assistente)
- A pessoa conecta o número dela uma vez: entra no sistema, abre **Configurações > WhatsApp** e toca em **Conectar meu WhatsApp**. O celular abre a conversa com o Contask NF com a mensagem "CONECTAR" e um código; é só enviar. Chega a confirmação e um e-mail de aviso.
- Depois, é pedir a nota por texto ou áudio, como numa conversa: a Luiza monta o resumo, espera o **"sim"** e devolve a nota em PDF ali mesmo. Também consulta e cancela notas e ajuda a configurar a empresa.
- Valem as mesmas regras do assistente do sistema. Só as empresas que a pessoa já usa no sistema; certificado e senha nunca passam pelo WhatsApp; um número por usuário (conectar outro desliga o anterior); dá para desconectar em Configurações > WhatsApp.
- Quem não consegue entrar no sistema na hora pode receber um código no e-mail cadastrado, pela própria Luiza.

### Conexão MCP (mesmos planos do assistente)
- Liga o Contask NF ao Claude, ao ChatGPT ou a outro agente de IA: a pessoa cria um token em Configurações > Assistente e MCP, cola o endereço no assistente e pede em português.
- O objetivo é o MCP fazer o que a pessoa faz na tela: empresas (ver, editar, número), notas capturadas e NF-e de entrada, Dashboard, resumo e fechamento do mês, buscas (pausar, retomar, cancelar), exportações e importação de XML, captura de NF-e, destinação, Cálculo do ICMS e guias, emissor (emitir, cancelar, conferir, reenviar, enviar a nota por e-mail ou WhatsApp, tomadores, recorrentes, ambiente), ISSNet, reforma (produtos, check-up de fornecedor, créditos), uso da conta e primeiros passos.
- Permissões do token: só consulta por padrão; "configurar" libera mudanças de cadastro e da captura; "emitir" libera emitir, cancelar, reenviar e criar recorrente, com valor máximo e limite por dia. Ações que enviam, apagam, gastam certidão ou concluem algo pedem a confirmação da pessoa.
- Ficam só na tela, de propósito: cadastrar empresa, certificado e senha, chaves e tokens, assinatura e pagamento, login e termos, e a manifestação conclusiva na SEFAZ.
- Na conta de escritório o token vê todos os clientes; token preso a uma empresa só vê ela. Arquivos saem por link válido por 24 horas.

### API para sistemas (área Desenvolvedor)
- Para o sistema de vendas ou o ERP do cliente: emitir, consultar, cancelar e baixar PDF e XML.
- Chaves de teste e de produção; envio mensal dos XMLs para o contador; documentação aberta em português em https://app.contasknf.com.br/desenvolvedores (as chaves ficam na área Desenvolvedor, dentro do sistema).
- Também tem as funções do escritório: empresas, notas capturadas, NF-e de entrada, resumo e fechamento do mês, buscas, exportação em lote e importação de XML.
- Na API, as retenções federais ainda são informadas em R$.

### Conferência e fechamento
- **Dashboard por competência**: prestados, tomados, valor autorizado, canceladas e rejeitadas de cada empresa, com os últimos 6 meses.
- **Fechamento do mês**: lista do que está pronto e do que falta em cada cliente, com totais e retenções. Concluir marca o mês como conferido; se uma nota chega depois, aparece como "mudou depois". Relatório em PDF e resumo por e-mail (opcional, vem desligado).
- **Exportação e relatórios** (tela Exportações): dois pedidos separados, NF-e ou NFS-e. ZIP com XMLs, PDFs e eventos de um cliente, de vários ou de todos, uma pasta por empresa (`prestados/NFS-e/1001-Nome/`, `tomados/NF-e/...`), com relatório em Excel ou PDF que também baixa sozinho. A NF-e de entrada sai separada em pastas por destinação. Histórico em duas abas: as exportações da empresa e as gerais (várias ou todas). Nenhum XML fica de fora: até os eventos que não vieram pelo Portal Nacional entram.
- **Importação de XML** (na mesma tela): XML, ZIP ou RAR, com NF-e e NFS-e misturadas; o sistema reconhece cada nota, junta com as capturadas (marcada como importada) e ela sai nas exportações normalmente.
- **Número da empresa** (conta de escritório): o código do cliente no escritório, no cadastro, na planilha de importação (coluna Número ou Código), na busca e no nome das pastas da exportação.
- **Importação de certificados em lote** (Empresas > Certificados, conta de escritório): vários .pfx de uma vez. A senha pode ir no nome do arquivo (a palavra depois de "senha", ou a última palavra); o que não abrir pede a senha na tela. Cada e-CNPJ cadastra a empresa dona (ou vira o certificado dela) e vale também para as filiais da mesma raiz sem certificado próprio. e-CPF e certificado vencido não entram. Respeita o limite do plano.

### Consulta tributária
- Descreve o serviço e vê os códigos, as alíquotas de IBS e CBS e o que reter.
- Alíquota que só vale com prazo ou requisito aparece com o aviso ao lado (ex.: locação a 3,65% só para contrato antigo, assinado até 16/01/2025 e registrado no prazo).
- Base: tabela oficial da Receita. É orientação e não substitui a análise do contador.

### Reforma tributária (em todos os planos do Contask NF e no produto Reforma)
- **Check-up de fornecedor**: digita o CNPJ ou importa os XMLs de compra e confere vários fornecedores de uma vez (lote). A certidão federal (Receita e PGFN) sai em até 1 minuto, com PDF, e o fornecedor ganha uma nota de 0 a 100. A lista mostra se a certidão é negativa, positiva ou positiva com efeitos de negativa. Vigilância mensal com aviso se a nota cair.
- **Como a nota é feita**: certidão federal até 50 pontos, tempo de CNPJ até 25, cadastro sem mudança recente até 15, capital social até 10. 85 ou mais é faixa A (baixo risco); abaixo de 30 é faixa E (evitar).
- **O que trava a nota**: sem certidão válida, não há nota; certidão com débitos, no máximo 25; certidão não liberada pela Receita, no máximo 40; empresa com menos de 6 meses, no máximo 45; débitos parcelados ou suspensos, no máximo 75; CNPJ baixado, inapto ou suspenso, zero. O regime do fornecedor aparece à parte (muda o tamanho do crédito, não a confiança).
- **Simulador 2027**: envia os XMLs de um ano e compara o PIS e a COFINS de hoje com a CBS e o IBS, mês a mês, com os créditos das compras. Mostra quais fornecedores geram pouco crédito. Sai em PDF.
- **Consulta de produtos**: pelo NCM ou nome, mostra a classificação (cClassTrib), o CST, a redução e o Imposto Seletivo, com a condição de cada redução. Tabela oficial da Receita.
- **Monitor de créditos**: prévia, até a Receita liberar a apuração assistida.
- **Precificação 2027** (nos planos do Contask NF; fora da conta só da reforma): calcula o preço de 2027 de cada produto que mantém o lucro em reais, com as vendas pelos XMLs que a pessoa envia e o custo pelas NF-e de entrada. Simples Nacional não calcula; Lucro Real exige o custo. Cobrança da CBS e do IBS a partir de 01/03/2027.
- **Alíquotas usadas**: CBS de 2027 de 10,4% (Resolução do Senado 61/2026) mais 0,1% de IBS. De 2028 em diante é projeção.
- **Argumento principal**: em 2027 o crédito de CBS e IBS de quem compra depende, em regra, de o imposto da nota ter sido pago pelo fornecedor (art. 47 da LC 214/2025). Fornecedor que não paga = compra mais cara. Exemplo: compra de R$ 100.000,00 com fornecedor que não paga custa R$ 10.500,00 a mais.
- Tudo é estimativa, com o aviso na tela e no PDF.

### Outras
- **Dashboard**: os três totais do mês (XMLs, NFS-e e valor autorizado) e atalhos para as funções que a pessoa mais usa e as que combinam com elas.
- **Primeiros passos** (no teste): cartão no Dashboard com certificado ou procuração, empresas, primeira busca, primeira nota ou recorrência e WhatsApp.
- **Configurações**: abas Conta, WhatsApp, Assistente e MCP e Uso (XMLs, CNPJs, notas e certidões dos últimos 6 meses), com links para Plano e pagamento e Desenvolvedor.
- Claro e escuro, no computador e no celular.
- Janela de novidades com as funções mais recentes.

---

## 6. Segurança (primeira dúvida de quase todo cliente)

- O arquivo e a senha do certificado ficam **cifrados**, com uma chave exclusiva de cada escritório. A senha nunca aparece na tela nem em registros.
- **Nada é emitido sem a pessoa**: a busca só lê as notas. Uma nota só sai quando alguém da equipe confirma ou por uma recorrência que a própria pessoa programou. Nada é cancelado ou manifestado sem pedido.
- **Dados separados por escritório**: cada conta só enxerga as próprias empresas, notas e certificados.
- Conexão sempre criptografada (HTTPS), senha individual para cada pessoa da equipe e bloqueio após tentativas erradas. Backup diário.

---

## 7. Limites e cuidados (para não prometer o que não existe)

- Serve para quem emite e recebe NFS-e pelo **Padrão Nacional** (Emissor Nacional, nfse.gov.br). Alguns municípios ainda usam emissor próprio para parte das empresas. No Distrito Federal, só as empresas do Simples Nacional e os MEI emitem pelo Nacional; as demais emitem no ISSNet, e o Contask só **busca** essas notas (em teste), não emite por lá.
- **Cidade de São Paulo:** empresa fora do Simples Nacional emite e cancela pelo Contask direto na Prefeitura de São Paulo, com o certificado A1 da própria empresa (procuração não serve lá) e o CCM, que o sistema acha sozinho. Lá não há ambiente de teste: a nota já é de verdade.
- Páginas por capital, com a situação de cada uma no Emissor Nacional: https://contasknf.com.br/nfse/ (as 27 capitais, conferidas na consulta oficial de parâmetros municipais).
- Na dúvida sobre a cidade, oferecer conferir o caso antes do teste.
- Pessoa física sem CNPJ: a emissão é sempre por um CNPJ. Quem pretende abrir empresa fica como contato futuro.
- A busca precisa da procuração eletrônica do cliente ou do certificado da empresa.
- Certificado precisa ser A1 (.pfx).
- O Portal Nacional às vezes fica fora do ar ou atrasa notas; nesses casos as notas chegam quando o portal volta.
- O DANFSe é gerado pelo próprio sistema a partir do XML, no modelo oficial.
- Não há aplicativo para instalar: tudo pelo navegador, também no celular.

---

## 8. Perguntas frequentes (respostas prontas)

**Preciso instalar alguma coisa?** Não. Funciona no navegador, em app.contasknf.com.br, com e-mail e senha.

**Tem limite de XML?** Não. Os planos mudam pelo número de CNPJs; todas as notas e eventos são baixados, com histórico completo, sem cobrança por XML.

**Meus clientes precisam me dar procuração?** Sim, a procuração eletrônica no portal da NFS-e. O sistema mostra quem ainda não deu. Também dá para usar o certificado da própria empresa.

**Que certificado eu preciso?** A1 (.pfx). Escritório: e-CNPJ da contabilidade ou e-CPF do contador. Empresa: e-CNPJ da própria empresa.

**A nota do teste vale?** Vale, sai em produção com valor fiscal. Para só experimentar, escolha a homologação na página da empresa.

**Precisa de cartão no teste?** Não. Só nome, e-mail e WhatsApp.

**O que acontece no fim do teste?** O acesso trava, as buscas e as recorrentes param e nada é apagado. Ao assinar, tudo volta.

**Se eu cancelar, perco as notas?** Não. Antes de encerrar, exporte todos os XMLs num ZIP.

**Quantas pessoas podem usar?** Usuários ilimitados em todos os planos.

**Tem fidelidade?** Não. Quem prefere pagar uma vez por ano tem o plano anual: 12 meses pelo preço de 10.

**Qual a diferença entre os planos?** Número de CNPJs, certidões de fornecedor por mês e o assistente de IA/MCP (só Contador Plus, Contador Pro e Empresa Pro).

**Sou empresa e tenho mais de um CNPJ.** Empresa Plus (até 3) ou Empresa Pro (até 5). Mais que isso: plano de contador ou conversa com a equipe.

**Serve para a minha cidade?** Se a cidade usa o Padrão Nacional (Emissor Nacional), sim; a lista das capitais está em https://contasknf.com.br/nfse/. Brasília: Simples e MEI emitem pelo Nacional, as demais têm só a busca no ISSNet. São Paulo: empresa fora do Simples emite pela Prefeitura. Outra cidade ou dúvida: confirmar com a equipe.

**Dá para tirar o valor dos materiais da nota de obra?** Sim, nos serviços de construção dos itens 7.02 e 7.05: na emissão, abra "Materiais da obra (fora da base do ISS)" e informe o valor total ou as notas de compra dos materiais. O valor da nota continua o mesmo; o ISS é calculado sobre o restante. A prefeitura decide se aceita e pode pedir as notas: confirmar com o contador.

**Sou pessoa física, dá para usar?** A nota sai sempre por um CNPJ. Se você pretende abrir empresa (MEI, por exemplo), a gente conversa quando ela estiver aberta.

**Ganho desconto se responder a pesquisa?** Sim: a pesquisa do teste aparece no sistema no 7º dia e dá 20% nas 3 primeiras mensalidades, uma vez por conta.

**Posso ganhar mais dias de teste?** Quem não conseguiu usar pode pedir; a equipe avalia e libera mais 14 dias.

**Vocês emitem NF-e (mercadoria)?** Não. O Contask emite NFS-e (serviço). Para NF-e ele **baixa** as notas de entrada, organiza a destinação e, no DF, calcula o ICMS da entrada (DIFAL, ST e antecipação).

**Calcula o ICMS das compras?** Sim, para empresa do DF contribuinte do ICMS, nas compras de outro estado. A pessoa analisa cada nota e o sistema soma o mês; o DAR é emitido por ela no portal da SEFAZ-DF.

**Consigo mandar vários certificados de uma vez?** Sim, na conta de escritório: Empresas > Certificados, com a senha no nome do arquivo ou digitada na tela.

**Dá para usar o Contask pelo meu agente de IA?** Sim, pelo MCP (planos com IA): quase tudo que se faz na tela, com permissões escolhidas no token.

**Como pago?** Pelo Asaas: boleto, PIX ou cartão, com vencimento no dia 15.

---

## 9. Contato e suporte

- Suporte e vendas: WhatsApp (link no site e no botão Ajuda dentro do sistema). Plano sob medida, desconto ou caso fora deste documento: passar para a equipe.
- WhatsApp: (61) 99654-3664 (https://wa.me/5561996543664).
- A equipe responde em horário comercial, nos dias úteis; o que chegar fora disso é respondido no próximo dia útil. A Luiza atende 24 horas.
- Termos de Uso: https://app.contasknf.com.br/termos
