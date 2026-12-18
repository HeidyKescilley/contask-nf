# Módulo Reforma Tributária: plano

> Rascunho de 16/12/2026. Nada foi construído ainda. Os pontos marcados **Decisão** dependem de quem é dono do projeto.

## 1. O que é

Um módulo de teste, em `contasknf.com.br/reforma-tributaria`, com ferramentas para empresas e escritórios atravessarem a reforma (CBS e IBS). Ele funciona à parte do emissor e da captura de notas, mas usa o mesmo login, o mesmo banco e as notas que o Contask já tem. Se der certo, ganha domínio próprio. Como vai ser só uma troca de endereço na borda (Caddy), nada precisa ser refeito.

**Vantagem que ninguém mais tem:** o Contask já guarda as NFS-e prestadas e tomadas (ADN), as NF-e de entrada (SEFAZ) e a base oficial da calculadora da Receita (`rtc.json`). Para o cliente que já usa o sistema, o simulador e o monitor funcionam sem ele mandar nenhum arquivo.

## 2. As quatro ferramentas e a ordem

| # | Ferramenta | Por que nesta ordem | Depende de |
|---|---|---|---|
| 1 | **Consulta tributária de produtos** (NCM) | É a base do simulador e reaproveita a consulta de serviços que já existe | Base oficial da calculadora (já usada) |
| 2 | **Simulador 2027** com PDF | É a preocupação de agora: a CBS começa em 01/01/2027 | Ferramenta 1 + notas do ano |
| 3 | **Check-up de fornecedor** | Pode sair por partes: os fatores gratuitos primeiro, a CND quando houver contrato | Contrato de consulta de CND |
| 4 | **Monitor de créditos** (apuração assistida) | Só tem dado real depois da primeira apuração de 2027 | APIs da CBS da Receita |

### 2.1. Consulta tributária de produtos

- **Entrada:** NCM, ou a descrição do produto.
- **Saída:** cClassTrib, CST do IBS e da CBS, redução (60%, 30%, alíquota zero da cesta básica e outras), alíquotas de 2026 e a projeção de 2027, e a base legal (anexo da LC 214/2025).
- **Fonte:** a mesma calculadora oficial (`ReceitaFederal/calculadora-rtc-regime-regular`). Ela já valida NCM contra os anexos da LC 214. Estender o `gerar_rtc.py` para exportar também as tabelas de NCM.
  - **Primeiro passo:** conferir no repositório quais tabelas de NCM existem antes de prometer o resultado completo.
- **Descrição → NCM:** a IA sugere de 1 a 3 NCMs prováveis e o sistema mostra o resultado oficial de cada um. A IA nunca dá a alíquota: só sugere o código. A tela avisa que o NCM correto é responsabilidade de quem emite a nota.
- **Tela:** a consulta de serviços que já existe ganha a aba Produtos.

### 2.2. Simulador 2027 (planejamento)

**Pergunta que responde:** quanto a empresa pagou de PIS e COFINS em 2026, quanto pagaria de CBS (e IBS de teste) se a reforma já valesse, e quanto deve pagar em 2027 mantendo o mesmo movimento.

**Entrada:**
- As notas do ano: NF-e de venda e de compra, NFS-e prestadas e tomadas.
  - **Cliente do Contask:** as notas já estão no sistema.
  - **Quem não é cliente:** envia um ZIP de XMLs, usando a importação que já existe.
- O regime de hoje: Simples Nacional, Lucro Presumido (PIS/COFINS cumulativo, 3,65%) ou Lucro Real (não cumulativo, 9,25% com créditos). Vem do cadastro ou é perguntado.
- A atividade (CNAE) e as receitas que não aparecem em nota, se houver.

**Classificação dos itens (o que gera crédito):**
1. **Primeiro sem IA, por regra:** o CFOP separa revenda, insumo, uso e consumo, ativo e devolução, e o NCM e a NBS dão o cClassTrib.
2. **A IA entra só nos itens que sobram ambíguos:** a classificação é feita uma vez por item distinto (descrição + NCM), não por nota. Isso deixa o custo baixo.
3. **Tela de revisão antes do PDF:** a pessoa confirma ou troca a classificação. É isso que torna o resultado defensável.

**Cálculo:**
- **Hoje:** PIS e COFINS de 2026 conforme o regime.
- **Reforma:** débito de CBS nas vendas (com redução por item) menos crédito nas compras.
  - Compra de fornecedor do regime regular dá crédito cheio.
  - Compra de fornecedor do Simples dá crédito só do que ele recolhe no DAS, salvo se ele optar pelo IBS/CBS por fora.
- **Por mês:** 2026 "como se a reforma valesse" e a projeção de 2027.
- **Alíquotas:** as mesmas já usadas na consulta (CBS de 10,4% em 2027, pela Resolução do Senado 61/2026, IBS de 0,05% + 0,05%), projeção só a partir de 2028.
- **Empresa do Simples:** em vez de comparar regimes, o simulador mostra a decisão que importa: continuar com tudo no DAS ou recolher IBS/CBS por fora para dar crédito cheio aos clientes. Isso pesa muito em quem vende para outras empresas.

**Pontos de atenção (insights), por regra e conferidos pela IA:**
- Itens com redução ou alíquota zero que estão sendo vendidos sem ela.
- Atividade que pode caber num regime específico. Exemplo: bares e restaurantes têm redução de 40%. Padaria, lanchonete e confeitaria precisam ser analisadas, porque a venda de produto e o serviço de alimentação são tratados de forma diferente.
- Profissão regulamentada (redução de 30%).
- Fornecedores do Simples que pesam no crédito, com o valor que deixa de ser creditado.
- Peso das compras sem crédito (uso e consumo).

**PDF:** no visual dos relatórios (`relatorios/estilo.py`), com:
- resumo de uma página, quadro mês a mês e premissas;
- lista do que a IA classificou;
- aviso fixo de que é uma simulação e não substitui o contador.

### 2.3. Check-up de fornecedor

**Nome:** "Check-up de fornecedor", com nota de 0 a 100 e faixa de A a E. O nome fala do que a pessoa faz e a nota é fácil de comparar. Alternativa: "Raio-X do fornecedor".

**Entrada:** o CNPJ. **Saída:** a nota, a faixa e, para cada fator, o que foi encontrado e por que pesa.

**Antes da nota, dois fatores eliminatórios:**
- Situação cadastral baixada, inapta, suspensa ou nula → nota 0, "não comprar".
- Empresa no CEIS ou no CNEP (inidônea ou punida) → nota 0.

**Fatores e pesos propostos** (a CND e o tempo de empresa são os maiores, como pedido):

| Fator | Peso | Como pontua | Fonte |
|---|---|---|---|
| CND federal (Receita e PGFN) | 35 | Negativa: 35. Positiva com efeito de negativa: 20. Não sai: 0 | Serpro Consulta CND (pago) |
| Tempo de CNPJ | 25 | Menos de 6 meses: 0. 6 a 12 meses: 8. 1 a 2 anos: 15. 2 a 5 anos: 22. Mais de 5 anos: 25 | Dados públicos do CNPJ (gratuito) |
| Regime tributário | 15 | Regime regular: 15. Simples que recolhe IBS/CBS por fora: 15. Simples no DAS: 6. MEI: 3 | Dados públicos do CNPJ e do Simples (gratuito) |
| Histórico de pagamento no Contask | 15 | A partir de 2027: parte dos débitos de CBS desse fornecedor já quitados, vinda do monitor. Antes disso, o peso vai para a CND e o tempo | Ferramenta 4 |
| Outras certidões e coerência | 10 | CNDT trabalhista e CRF do FGTS. Endereço e capital compatíveis com o porte. Atividade (CNAE) compatível com o que vende | CNDT e CRF por API paga; CNAE gratuito |

**Mais coisas que o check-up faz:**
- **Consulta de crédito (Serasa ou Boa Vista):** fica para depois, porque é paga e exige contrato. Entra como fator extra, sem tirar peso da CND.
- **Vigilância:** fornecedor salvo é checado de novo a cada 30 dias, ou quando a CND vence (validade de 180 dias). Se a nota cair, a pessoa recebe um aviso.
- **Lote:** o check-up aceita uma lista de CNPJs ou os fornecedores tirados das notas de entrada. Isso responde "quais dos meus fornecedores me põem em risco".

**Importante:**
- A CND não pode ser tirada do site da Receita por automação, porque ele tem captcha, e o Contask não contorna captcha. O caminho é um contrato: o Serpro Consulta CND, que é oficial, ou uma empresa intermediária.
- **Primeiro passo:** antes do contrato, confirmar o que o Serpro devolve quando a empresa tem débito. As fontes divergem: algumas dizem que ele não emite nada nesse caso.

### 2.4. Monitor de créditos (apuração assistida)

- **Pergunta que responde:** das compras com CBS destacada, quanto já virou crédito (o fornecedor pagou) e quanto está parado (o fornecedor não pagou).
- **Dados:** as APIs da CBS que a Receita começou a liberar em produção restrita e beta (débitos, créditos, pagamentos e recolhimento pelo adquirente). Acesso com o certificado da empresa ou por procuração, como no ADN. Só consultas de leitura, como manda a regra do projeto.
- **Tela:**
  - Crédito apropriado, a apropriar e parado por fornecedor, com quanto tempo está parado.
  - Fornecedores que mais travam crédito.
  - Atalho para cobrar o fornecedor ou considerar o recolhimento pelo próprio comprador.
- **Antes da API, uma prévia com o que já temos:** a CBS destacada nas notas de entrada, por fornecedor. A tela fica pronta e o dado oficial entra depois.
- **Primeiro passo:** ler a documentação oficial das APIs (autenticação, limites, layout) antes de fixar prazo. As informações públicas por enquanto são de blogs e fornecedores de ERP.

## 3. Como entra no sistema

- **Site:**
  - página `site/reforma-tributaria/` explicando as ferramentas, com a mesma identidade V2;
  - a consulta de produtos aberta ao público, em versão limitada, para atrair visitas;
  - links rastreados para divulgar.
- **Sistema:**
  - seção "Reforma tributária" no menu, com as quatro ferramentas;
  - a API em `/api/reforma/*`, toda com login;
  - cada ferramenta registrada em `FUNCOES`, `LANCADAS_EM` e `ACOES`.
- **Contas:** escritório e empresa usam igual. Quem não é cliente pode entrar só para o módulo (**Decisão**: grátis no teste, ou incluído só em alguns planos).
- **Custos por uso:** CND paga por consulta e IA por item classificado. Cada uso é registrado por escritório, com limite mensal por plano.
- **Termos e contrato:** acrescentar o módulo, a natureza de simulação, as fontes pagas (Serpro e outras) e o tratamento dos dados de terceiros (fornecedores). Isso gera uma nova versão a aceitar.

## 4. Fases e prazo estimado

| Fase | Entrega | Estimativa |
|---|---|---|
| 1 | Consulta de produtos (NCM) + página do site | 1 a 2 semanas |
| 2 | Simulador 2027 com revisão e PDF (clientes do Contask primeiro, ZIP depois) | 2 a 3 semanas |
| 3a | Check-up de fornecedor com os fatores gratuitos + lote + vigilância | 1 semana |
| 3b | CND e outras certidões no check-up | depois do contrato |
| 4 | Monitor de créditos: prévia com as notas, depois a API oficial | prévia em 1 semana; API conforme a Receita |

## 5. Decisões pendentes

1. **Fonte da CND:** Serpro (oficial, contrato com o e-CNPJ da VERTICE FOUR) ou empresa intermediária (mais rápida de contratar). Sugestão: Serpro.
2. **Quem acessa no teste e quanto custa:** só clientes, ou aberto com cadastro próprio; grátis ou por plano.
3. **Consulta de crédito (Serasa ou Boa Vista):** agora ou depois. Sugestão: depois.
4. **Nome das ferramentas** e do módulo.
5. **Ordem:** começar pela fase 1 (consulta de produtos), que destrava o simulador.

## 6. Fontes consultadas

- Calculadora oficial: https://github.com/ReceitaFederal/calculadora-rtc-regime-regular
- Serpro Consulta CND: https://loja.serpro.gov.br/product/consultacnd
- Catálogo gov.br, API de CND: https://www.gov.br/conecta/catalogo/apis/consultar-certidao-negativa-de-debito
- Receita, apresentação da apuração assistida da CBS: https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/apresentacoes/reforma-tributaria-do-consumo/live-piloto-dia-03_apuracao-assistida.pdf
- Senior, apuração assistida e APIs da CBS: https://documentacao.senior.com.br/exigenciaslegais/em-alta/apuracao-assistida/
- Jota, crédito quando o fornecedor não paga: https://www.jota.info/coberturas-especiais/pulso-da-reforma/credito-da-cbs-quem-paga-a-conta-quando-o-fornecedor-nao-paga
