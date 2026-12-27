# Precificação para a reforma

Tela: Reforma tributária > Precificação (`/reforma/precificacao`, `features/reforma/Precificacao.tsx`).
Rotas: `app/api/precificacao.py`. Motor: `app/reforma/precificacao.py`, parâmetros em `precificacao.json`.
Não entra na conta só da reforma (precisa das NF-e de entrada do sistema).

Origem: o módulo `src/motor` do repositório da colega (contask-precificacao), portado para o backend.

## Como funciona

- Pergunta: quanto cobrar em 2027, com CBS e IBS por fora, para manter o mesmo lucro em reais de hoje.
- Produto vendido: das NF-e de venda que a pessoa envia (XML ou ZIP). Só ficam os números do item (`preco_item`),
  nunca o arquivo. Só entram notas de saída, finalidade normal, emitidas pela própria empresa.
- Custo: das NF-e de entrada já capturadas (até 300 notas dos últimos 13 meses), ligado pelo código de barras, pela
  escolha salva (`preco_vinculo`, com o fator de unidade) ou escolhido entre até 5 parecidas.
- Dois cenários: o fornecedor mantém o preço; o fornecedor baixa o PIS/COFINS que sai da compra (padrão 3,65%).
  Fornecedor do Simples fica dentro do DAS até as notas de 2027 mostrarem o contrário.
- Produto novo: pela margem (sobre o preço ou sobre o custo) e despesas.
- Cálculo salvo guarda a entrada, os ajustes da empresa do dia e a versão dos parâmetros.

## Regras e ajustes em relação ao original

- Alíquotas de 2027 vêm de `consulta/tributaria.FIXADAS` (CBS 10,4%, IBS 0,1%), as mesmas do resto do sistema.
- Início da cobrança: 01/03/2027 (decisão do ministro Dias Toffoli, ADIs 8.053 e 8.071, de 21/12/2026, referendo do
  plenário pendente). Até 28/02/2027 valem as regras de 2026.
- Reduções por cClassTrib pela base oficial da Receita (`consulta/rtc.json`), não pela cópia do Econet do original.
  Classificação com regra especial (isenção, suspensão, monofásico...) é recusada com "fale com o seu contador".
- Lucro Real sem custo é recusado (o original calculava com custo zero sem avisar). `exigir_custo=False` só nos testes
  que conferem a planilha antiga.
- Simples Nacional não calcula.
- Isolamento: tudo por empresa do escritório da sessão (`obter_empresa`).

## Base do ICMS e do ISS (decisão de 27/12/2026)

- O ICMS (ou o ISS) é calculado **sem** a CBS e o IBS na base: fica dentro do preço do produto (`ps·t`), como hoje,
  e a base da CBS e do IBS é `ps·(1 − t)`.
- Fundamentação: a CBS e o IBS são "por fora" (destacados na nota, não fazem parte do preço) e a LC 214/2025 tira o
  ICMS e o ISS da base deles de 2026 a 2032 (art. 12, § 2º, V). A lei não tem regra expressa no sentido contrário
  (a PEC 45 tinha; o texto caiu na tramitação). A doutrina defende a exclusão pelo mesmo motivo do Tema 69 do STF.
- Ressalva, dita em todo resultado (`precificacao.nota_base`, na tela, no e-mail e no WhatsApp da calculadora): se o
  estado (ou o município) passar a incluir a CBS e o IBS na base, o preço muda.

## Por que o preço sem os tributos muda

- `variacao_credito` (nome antigo, guardado nos cálculos salvos) é a variação inteira de `ps` sobre o preço de hoje.
  Ela tem duas causas, separadas em `variacao_pis_cofins` (o PIS e a Cofins saem do preço, com o custo de hoje) e
  `variacao_compra` (o crédito da CBS e do IBS da compra; positiva quando o custo sobe). A tela diz as duas:
  "fica 3,8% menor que hoje: 3,6% porque o PIS e a Cofins saem do preço e 0,2% pelo crédito da compra".

## Limites

- Estimativa com as regras conhecidas (LC 214/2025); o aviso aparece na tela.
- ICMS e ISS seguem como hoje em 2027; a transição de 2029 em diante não entra.

## Calculadora grátis do site (desde 26/12/2026)

- Página `site/calculadora-reforma/` (contasknf.com.br/calculadora-reforma/) e rota pública `POST /api/publico/precificacao` (`app/api/calculadora.py`), com a mesma conta (`reforma/precificacao.calcular`).
- Quatro passos: empresa (perfil, regime, mercadoria ou serviço), produto (busca pelo NCM em `/api/publico/produtos` e a classificação; serviço usa a tributação cheia), valores de hoje (preço, ICMS ou ISS, custo e impostos da compra) e, só no fim, nome, e-mail, WhatsApp e o aceite.
- O resultado **nunca vai para a tela**: sai por e-mail e pelo WhatsApp do Contask, para o contato ser verdadeiro. As recusas do cálculo (custo maior que o preço, regra especial, Lucro Real sem custo) aparecem na tela e não viram lead.
- O pedido vira lead (campanha `precificacao`, resultado `calculadora`, cálculo em `lead.calculo`) e contato do atendimento (origem `calculadora`, com a mensagem enviada), para a Luiza saber do que se trata. Painel: Administração > Leads, filtro "Calculadora de preços".
- Limites: 5 cálculos por IP por hora e 5 por e-mail ou WhatsApp por dia; campo escondido contra robô.
- Redução do fornecedor no cenário "baixa": o padrão do Presumido (3,65%), como no sistema.
- Simples Nacional (desde 26/12/2026, `precificacao.calcular_simples`): pede a alíquota efetiva do DAS e o anexo e compara o **tradicional** (CBS e IBS dentro do DAS: nada muda, mesmo preço e mesma guia; o cliente só aproveita a parte da CBS paga no DAS) com o **híbrido** (LC 214/2025, art. 41: o DAS perde a parte do PIS e da Cofins, que é a média das faixas do anexo de `simulador.PARTE_PIS_COFINS_DAS`; CBS e IBS por fora, com crédito das compras). Preço do híbrido que mantém o lucro: ps = (P·(1 − a) − economia) ÷ (1 − a·(1 − parte)). No Simples não há crédito de ICMS nem de PIS e Cofins na compra de hoje: a compra inteira é custo.
