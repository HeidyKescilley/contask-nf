# ICMS na entrada: manifesto, cálculo e DAR (plano de 27/12/2026)

Pedido: reorganizar o ICMS na entrada no passo a passo dos sistemas que o escritório já usa (manifesto,
calculadora e guia), só para empresas do DF e só para compras de outros estados. Regras do cálculo:
`ICMS_ENTRADA.md`. Este arquivo diz como a tela se organiza e o que fica para depois.

## As três etapas

NF-e de entrada passa a ter quatro abas: **Notas**, **Manifesto**, **Cálculo do ICMS** e, depois, **Guias (DAR)**.

### 1. Manifesto (`/entradas/manifesto`)

O manifesto é interno (não é a manifestação na SEFAZ): a destinação de cada item e a data de chegada.
Vale para qualquer empresa, porque a destinação também separa as pastas da exportação.

- Lista com abas **Sem destinação** (com o número) e **Com destinação**, busca por chave, número, fornecedor ou
  valor e período de emissão.
- Colunas: fornecedor (nome, CNPJ e chave), **UF de origem** (destacada: compra de outro estado é a que gera
  ICMS na entrada; a do DF aparece como "DF · compra interna"), número e série, valor, emissão e destinação.
- **Por nota:** passar o mouse (ou focar com o teclado; no celular, sempre visível) mostra as ações da linha:
  Manifestar, DANFE e XML.
- **Em lote:** marcar várias notas e "Manifestar N selecionadas": a mesma destinação e, se quiser, a mesma data
  de chegada para todas (ex.: tudo revenda).
- **Janela da nota:** número, chave, fornecedor, valor, data de chegada e a tabela dos itens com NCM, CFOP,
  descrição, valor, ICMS, IPI e frete, e duas colunas lado a lado:
  - **Sugestão**: a destinação que o sistema indica (CFOP do fornecedor, NCM × CNAE, destinação padrão da empresa),
    com o motivo e um botão "Usar". "Usar todas as sugestões" aplica de uma vez.
  - **Destinação**: o que vale, escolhido pela pessoa. A pessoa pode ignorar a sugestão e preencher direto. O
    seletor do cabeçalho muda todos os itens.
  - A destinação da nota é a mais comum entre os itens; o item diferente fica guardado como ajuste dele.
- Manifestar de novo uma nota já analisada pede para cancelar a análise antes (o valor calculado mudaria).

Fica para depois: os eventos conclusivos na SEFAZ (Confirmação, Desconhecimento, Operação não realizada) na mesma
janela. Exigem assinatura e envio de evento em produção; pelas regras do projeto, só com a pessoa confirmando na
tela, e precisam de liberação própria.

### 2. Cálculo do ICMS (`/entradas/icms`)

Só empresa do DF confirmada como contribuinte do ICMS, e só notas de outros estados. A compra dentro do DF não
gera ST, antecipação nem DIFAL na entrada; ela fica fora da lista, com a contagem e o motivo numa linha.

- Mês da chegada (fato gerador) e abas por situação, com o número em cada uma:
  **Todas**, **Aguardando manifesto**, **Aguardando análise**, **Aguardando guia** e **Analisadas**.
  Busca por chave, número, fornecedor ou produto.
- Colunas: fornecedor (nome, CNPJ e chave), UF, emissão, número e série, valor, imposto calculado e situação.
  Passar o mouse mostra DANFE e Analisar (ou Ver análise, se já analisada).
- **Janela "Analisar NF-e nº X":**
  - Aviso: ao concluir a análise, quem analisa declara estar apto e responde pela incidência e pelo cálculo.
  - Chave, emissão, regime tributário do fornecedor (Simples ou regime normal, do CRT da nota), data de chegada
    (editável) e "Não há incidência de ICMS ST, antecipação, DIFAL nem FCP nesta nota".
  - Tabela dos itens: NCM, CFOP, CEST, descrição, valor, alíquota do ICMS, IPI, frete, destinação, **Sugestão**
    (o que o sistema indica, com o valor e "Usar"), **Análise** (botão: pendente ou escolhida), imposto e
    detalhes (a memória do cálculo: base, MVA, alíquotas, ICMS próprio, ST destacada).
  - Botão da Análise abre **"Análise do item: NCM – descrição"**: as tributações que podem valer para o item,
    filtradas pelo NCM e pela destinação, cada uma com o valor que daria e "Selecionar":
    - Revenda: as linhas da tabela de ST do DF que batem com o NCM (com a descrição, a observação, a base legal, a
      alíquota interna e a MVA ajustada e a original como opções separadas), a antecipação parcial (só empresa
      marcada e item sem ST) e "Sem incidência". Não há DIFAL na revenda.
    - Uso e consumo, usado no serviço e ativo imobilizado: o DIFAL (base dupla) e "Sem incidência". Não há ST: a
      empresa é a consumidora final.
    - Matéria-prima: "Sem incidência" (Conv. ICMS 142/2018).
    - Remessa, transferência, devolução e outros: "Sem incidência", com as demais opções em "Ver todas".
  - Observações e o registro de quem fez o manifesto e quem analisou, com data e hora.
  - **Analisar** só com todos os itens escolhidos (ou a nota marcada sem incidência). A análise guarda o valor de
    cada item e trava a nota; **Cancelar análise** destrava.
- Escolher para um item vale também, se a pessoa quiser, para os itens da nota com o mesmo NCM.

### 3. Guias (DAR), a desenhar (não implementado)

Enquanto a tela não existe, as guias continuam preparadas embaixo do cálculo, agora só com notas analisadas.

Desenho proposto para a próxima etapa:

- Entrada: os itens das notas **analisadas** com imposto, ainda sem guia. A guia usa o valor guardado na análise,
  nunca um recálculo.
- Agrupamento: ST e FCP-ST por nota (credenciada: por quinzena da chegada); DIFAL, FCP do DIFAL e antecipação por
  mês da chegada. A pessoa pode separar ou juntar notas antes de emitir.
- Cada guia mostra o código da receita, o período de referência, o vencimento, o valor (principal e FCP
  separados), o CNPJ ou CF/DF e a observação com os números das notas (no limite do portal), todos com botão de
  copiar, e o link do portal do DAR avulso da Receita do DF.
- A pessoa emite no portal (tem captcha: o sistema nunca preenche nem envia por ela), anexa o PDF do DAR ou
  digita o número e o vencimento, e marca como emitida. Depois, "paga" com a data do pagamento.
- Situações: a emitir, emitida, paga e vencida. A nota passa de "Aguardando guia" para "Analisada" quando todos
  os itens com imposto estão em guia emitida.
- Relatório do mês (PDF e planilha): notas, itens, tributação escolhida, valores e guias, para o fechamento.

Pontos a decidir antes de implementar:

1. Códigos da receita e prazos de cada tipo no DF (antecipação parcial ainda sem código confirmado).
2. ST de mercadoria com credenciamento: a guia da quinzena e o vencimento exatos.
3. Multa e juros quando a guia sai depois do vencimento (calcular ou só avisar).
4. Se o PDF do DAR fica guardado no servidor (e por quanto tempo).
5. Se a guia pode juntar empresas (não: um DAR por inscrição).

## O que muda no código

- Banco: `icms_analise` (nota analisada, quem, quando, observação, sem incidência e os valores guardados por item).
- API: janela do manifesto por item (`GET/PUT /api/icms/notas/{id}/manifesto`), situação e opções por item no
  cálculo, `POST/DELETE /api/icms/notas/{id}/analise`. Ajuste, manifesto e data de chegada recusam mudança em
  nota analisada (409).
- Motor: compra dentro do DF fica fora do cálculo; as opções do item saem do mesmo motor (`calculo.analisar_item`)
  com o ajuste de cada opção, para o valor mostrado ser o mesmo que vai para a guia.
