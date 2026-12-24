# Resultados: custo, retorno e metas

Tela: Administração > Resultados (`/admin/resultados`). Código: `backend/app/resultados.py`, `backend/app/custos_ia.py`,
`backend/app/api/admin_resultados.py`, `frontend/src/features/admin/Resultados.tsx`. Só a sessão da administração.

## Contas
- Fica de fora: conta de demonstração.
- Pagante: a conta passa a contar como pagante a partir da primeira mensalidade paga no Asaas (RECEIVED ou CONFIRMED).
- Em teste: a situação é "teste". O uso de uma conta que pagou depois também é custo do teste até a data do pagamento.
- Cortesia: conta ativa que nunca pagou (contas antigas e internas). O custo dela aparece separado.

## Funil do mês
1. Visitantes únicos do site (`Visita`).
2. Leads, sem contar e-mail já cadastrado.
3. Contas criadas no mês.
4. Ativadas: emitiram nota, criaram recorrência, terminaram uma busca ou tiraram certidão.
5. Pagaram: a safra do mês que pagou depois de criar a conta.

"Novos pagantes" conta a primeira mensalidade paga no mês, de qualquer safra.

## Receita
- MRR: soma das assinaturas ativas ou atrasadas das contas pagantes, com o valor do Asaas (já com desconto).
- ARR: MRR × 12.
- ARPA: MRR ÷ pagantes.
- Recebido: tudo o que foi pago no mês, pela data do pagamento.
- Mês passado: o MRR é aproximado pelas mensalidades pagas que venciam naquele mês.

## Custos
- **IA, separada por uso** (`custos_ia.USOS`):
  - Assistente de emissão: o chat do sistema (`IaUso` chat) e a emissão pelo WhatsApp (`AtUso` agente `notas`, marcado quando a Luiza usa uma ferramenta de nota).
  - Atendimento e comunicação: a Luiza, o gestor e os textos escritos com IA. Entra na aquisição, no CAC.
  - Reforma: `IaUso` reforma.
- **Fonte da IA**, nesta ordem:
  1. Gasto real lançado pela equipe no mês: categorias `ia_assistente` e `ia_atendimento`, sempre de um mês só.
  2. Planilha da DeepSeek: no painel, Usage > Export, enviar o `.zip` em Custos e preços. Cada dia coberto vale o custo exato de cada chave (preço × quantidade da planilha).
     - A chave do atendimento também paga as notas pelo WhatsApp. Esse valor é dividido pela proporção dos tokens do dia.
     - A chave do sistema paga o assistente e a reforma.
     - O nome da chave define o uso. "atend" ou "whats" no nome vai para o atendimento. A equipe pode trocar o uso na tela.
  3. Saldo da conta: o job (`VigiaSaldo`) lê `GET /user/balance` a cada 6 horas. O gasto é a soma das quedas do saldo; quando o saldo sobe é recarga e não conta. Só vale quando as leituras cobrem o mês e não há planilha.
  4. Estimativa pelos tokens, com a tabela oficial (`custos_ia.TABELA`, em US$ por milhão de tokens):
     - Entrada lida do cache: bem mais barata, registrada em `tokens_cache`.
     - Fora do pico: metade do preço. O pico vai de 01h às 04h e de 06h às 10h UTC, de segunda a sexta (22h à 1h e 3h às 7h em Brasília). Quase todo o uso do Contask cai fora do pico.
     - Chamada antiga, sem a contagem do cache, usa a proporção medida nas novas.
     - Modelo fora da tabela usa o preço informado na tela do Assistente IA ou do Atendimento.
  - A conversão para reais usa o dólar da configuração. A chave nunca é gravada, só uma impressão (hash). Da planilha, guardamos só o nome da chave, o modelo, os tokens e o custo do dia.
- **Certidões da FiscalAPI:** preço por certidão. Vazio, não conta.
- **Taxa do Asaas:** valor por pagamento recebido.
- **Lançados:** aquisição (anúncios, comissões), operação (servidor, e-mail, FiscalAPI, ferramentas), equipe e implantação (gastos únicos já feitos: desenvolvimento, marca, domínio). Podem repetir todo mês. Operação, equipe e a IA sem conta ligada são rateadas pelas contas do mês; implantação entra só no total do mês em que aconteceu.
  - Atalhos na tela preenchem os mais comuns (servidor, e-mail, FiscalAPI, domínio, anúncios, gasto já feito).
  - "Mudar valor" num custo recorrente grava o novo valor a partir de um mês e deixa os anteriores como estavam (troca do plano da FiscalAPI, reajuste do servidor). "Encerrar" grava o último mês.
  - O topo mostra o custo fixo que está valendo no mês atual e o total lançado desde o início.
  - O plano da FiscalAPI lançado como custo mensal (descrição com "FiscalAPI") dispensa o preço por certidão.

## Indicadores
- **Custo do teste grátis:** custo medido nas contas em teste mais o rateio da operação.
- **CAC:** (aquisição + IA do atendimento + custo do teste grátis) ÷ novos pagantes, na janela dos últimos 3 meses.
- **Margem bruta:** (MRR − custo de servir os pagantes) ÷ MRR.
- **Churn:** cancelamentos ÷ pagantes nos últimos 6 meses. Até haver 3 meses com pagantes e algum cancelamento, vale o churn estimado da configuração (5% ao mês).
- **LTV:** ARPA × margem ÷ churn. Também aparecem LTV ÷ CAC (saudável a partir de 3×) e o payback em meses.
- **Avisos:** com menos de 10 pagantes, a tela avisa que a amostra é pequena. Também avisa quando falta preço ou quando a IA está estimada.

## Metas
- Indicadores (`INDICADORES_META`): novos testes, ativação (%), conversão do teste em pagante (%), novos pagantes, MRR e recebido.
- Cada meta mostra o progresso e a situação: batida, no ritmo, abaixo do ritmo ou não batida. Nas metas de quantidade, mostra também quanto falta e em quantos dias.
- A sugestão parte dos testes do mês atual (no mínimo 10):
  - testes crescendo 20% ao mês;
  - 60% de ativação;
  - 15% de conversão;
  - MRR igual ao anterior menos o churn, mais os novos pagantes × ARPA (sem pagantes, o preço do Contador Plus).
- A equipe ajusta e salva. Campo vazio significa sem meta.
