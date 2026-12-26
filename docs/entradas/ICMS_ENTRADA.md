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
- **Destinações:** revenda, uso e consumo, insumo na prestação de serviço, matéria-prima/industrialização, ativo
  imobilizado, bonificação/brinde, remessa, transferência, devolução, outros.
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
