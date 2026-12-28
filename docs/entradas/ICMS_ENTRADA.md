# ICMS na entrada: DIFAL, ST e antecipação (DF)

Tela: NF-e de entrada > DIFAL, ST e antecipação (`/entradas/icms`, `features/entradas/IcmsEntradas.tsx`).
Rotas: `app/api/icms_entradas.py`. Motor: `app/icms/` (tabela em `regras_st_df.json`, cálculo em `calculo.py`,
montagem por nota e guias em `analise.py`). Itens lidos do XML guardado (`app/fiscal/nfe_itens.py`): nada é copiado para o banco.

Origem: o módulo `src/st` do repositório da colega (contask-precificacao), portado para o backend, com os ajustes abaixo.

## Regras

- **Só contribuinte do ICMS.** O escritório confirma por empresa (`icms_config.contribuinte`). O sistema sugere pela
  inscrição estadual da empresa nos XMLs recentes, mas não decide sozinho. Sem a confirmação, ou com "não", nada é calculado (409).
- **Só empresas do DF.** A tabela de ST (511 linhas) é a do RICMS-DF. Outras UFs recebem o aviso "por enquanto só DF".
- **Manifesto antes do cálculo.** É interno (não é a manifestação da SEFAZ): destinação da mercadoria e data de chegada.
  Pode ser feito em lote. A chegada é o fato gerador: decide o mês do resumo e da guia. Sem data, vale a emissão;
  chegada antes da emissão é recusada. Item sem manifesto aparece como "Falta o manifesto".
- **Só compra de outro estado.** ST, antecipação e DIFAL na entrada são só da mercadoria que vem de fora do DF: a nota
  de fornecedor do DF fica fora da lista do cálculo (aparece só a contagem) e `decidir_st` responde "não" para ela.
- **Fluxo em telas** (desde 27/12/2026, plano em `FLUXO_ICMS.md`): Notas, Manifesto e Cálculo do ICMS.
  - Manifesto (`/entradas/manifesto`): UF de origem em destaque, abas Sem destinação e Com destinação, ações ao passar
    o mouse (Manifestar, XML) e seleção para o lote. A janela da nota mostra, por item, a sugestão (com o motivo e o
    botão Usar) e a coluna que a pessoa preenche; o cabeçalho da coluna marca todos. A destinação da nota é a mais comum
    dos itens; o item diferente vira ajuste.
  - Cálculo (`/entradas/icms`): situação da nota (aguardando manifesto, análise, guia; analisada; aguardando XML) e
    a ação Analisar ao passar o mouse. Na análise, cada item recebe a tributação escolhida entre as opções do NCM
    (`analise.opcoes_item`): as indicadas para a destinação primeiro (revenda: ST e antecipação, nunca DIFAL; uso e
    consumo, serviço e ativo: DIFAL, nunca ST; o resto: sem incidência) e "Ver todas". Cada opção mostra a regra, a base
    legal, a MVA (ajustada ou original) e o valor. Há "sem incidência" para a nota inteira e o ajuste à mão.
  - Concluir a análise guarda os valores por item (`icms_analise`) e trava a nota: manifesto e ajustes só voltam a
    mudar cancelando a análise, que é recusada enquanto houver guia emitida com os itens dela. As guias saem só das
    notas analisadas, com os valores guardados; antes disso o valor é "previsto".
- **Destinações** (nomes da tela): Revenda, Uso e consumo, Usado no serviço, Matéria-prima (produção), Ativo
  imobilizado, Remessa, Transferência, Devolução, Outros. Bonificação, brinde e amostra não são destinação (a mercadoria
  ainda é revenda, uso e consumo etc.): os manifestos antigos com "bonificação" viraram "Outros" (migração a3c5e7f9b1d4).
- **Sugestão automática:** primeiro o CFOP do fornecedor (transferência 5/6.15x, 408, 409, 552, 557; devolução
  5/6.20x, 410-413, 503, 553, 555, 556, 660-662; remessa 5/6.90x-948, menos 910, 911 e 949, que não dizem a destinação);
  depois o segmento da mercadoria pelo NCM (`app/icms/segmentos_ncm.json`, vale o prefixo mais longo: alimentos,
  bebidas, cosméticos, hospitalar, limpeza, construção, autopeças, informática, móveis, papelaria, máquinas etc.)
  comparado com os CNAEs da empresa: CNAE que revende o segmento (ou varejo geral, como supermercado) dá revenda; que
  produz com ele, matéria-prima; que usa no serviço, usado no serviço (equipamento usado no serviço, como aparelho de
  clínica, dá ativo). Primeiro o CNAE principal; o secundário também sugere, com "confira" no motivo. Fora do ramo
  da empresa vale a destinação do segmento: equipamento (informática, móveis, eletrodomésticos, máquinas, veículos)
  é ativo e o resto, uso e consumo. NCM sem segmento segue a lista de revenda do Anexo IV pelo item da ST. A tela do
  manifesto mostra o segmento embaixo da sugestão. A destinação padrão da empresa só vale onde não há sugestão.
  - Revenda: ST pela tabela; antecipação parcial só se a empresa estiver marcada (RICMS-DF art. 320) e o item não tiver ST.
  - Uso e consumo, insumo de serviço, ativo: sem ST; DIFAL (base dupla), descontando a ST já paga na nota.
  - Industrialização: sem ST e sem DIFAL (Conv. ICMS 142/2018).
  - Remessa, transferência, bonificação, outros: "conferir".
- **ST destacada.** Item com `vICMSST`/`vFCPST` na nota é "ST destacada": o sistema calcula o que seria devido e compara.
  Igual: não recolhe (mas mostra o valor pago). Menor: recolhe o complemento. Maior: "conferir". CST 60/CSOSN 500 ou
  `vICMSSTRet` é "ST recolhida antes".
- **Ajuste por item.** Destinação própria, tributação forçada (automática, ST, DIFAL, antecipação, nada a recolher),
  regra da tabela, MVA e alíquota interna. "Aplicar aos itens desta nota com o mesmo NCM" replica o ajuste; cada item
  continua podendo ser mudado sozinho depois. "Voltar ao automático" apaga o ajuste.
- **Guias (DAR).** Preparadas com código da receita, valor e observação (limite do portal). ST e FCP: uma por nota
  (credenciada: por quinzena da chegada). DIFAL e antecipação: uma por mês. O DAR é emitido pela pessoa no portal da
  Receita do DF (tem captcha: nunca automatizar). O sistema só registra a guia emitida, e os itens saem das próximas.

## Achados da auditoria do código da colega

1. Dados só no navegador (localStorage), sem login nem separação entre clientes: tudo foi para o backend, por empresa e escritório.
2. A tabela de origem tem correções pendentes que ela mesma anotou (item 41 8.0, MVA 61,05/PR; item 40 grupo II 6.0, 49,20)
   e itens incertos (Decreto 49.767/2026): ficam com aviso, não com valor inventado.
3. A lista de informática a 12% é incompleta; pauta e protocolo só geram aviso de conferência.
4. O código da guia da antecipação parcial não está confirmado: a tela pede para conferir antes de emitir.
5. A conferência de vendas (`analisarVenda`) e as ferramentas MCP não vieram: o Contask não captura NF-e de saída.

## Limites

- Estimativa para conferência do contador; o motivo de cada resposta aparece no item.
- Simples Nacional: DIFAL fica em "conferir" (regra própria, Lei 5.558/2015).
- Até 400 notas por mês na tela.
