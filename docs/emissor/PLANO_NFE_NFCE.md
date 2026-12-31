# Plano: API de NF-e (modelo 55) e NFC-e (modelo 65)

Data: 30/12/2026. Recorte: empresas **MEI** e **Simples Nacional**. Telas em `/emissor-nfe` e `/emissor-nfce`, sempre em homologação.

## Objetivo

O sistema do cliente emite NF-e e NFC-e pela API pública, no mesmo estilo da NFS-e: chave Bearer, `referencia` para não emitir em dobro, XML assinado com o A1 da empresa, homologação por padrão.

## Rotas

| Método | Caminho | Função |
|---|---|---|
| GET/PUT | `/api/v1/empresas/{cnpj}/nfe` | IE, endereço, CRT, séries, próximo número, `pCredSN` |
| POST | `/api/v1/nfe/validar` | Monta, valida e assina; não envia e não gasta número |
| POST | `/api/v1/nfe` | Emite NF-e (55) |
| GET | `/api/v1/nfe` | Lista |
| GET | `/api/v1/nfe/{id}` | Detalhe |
| GET | `/api/v1/nfe/{id}/xml` | XML autorizado (`procNFe`) |
| POST | `/api/v1/nfe/{id}/cancelamento` | Evento 110111 |
| POST | `/api/v1/nfe/{id}/consulta` | Consulta a SEFAZ pela chave |
| POST | `/api/v1/nfce/validar` | Igual, modelo 65 |
| POST | `/api/v1/nfce` | Emite NFC-e |
| GET | `/api/v1/nfce` … | Mesmas rotas da NF-e |

## Regras

- Certificado: só o e-CNPJ da própria empresa (a SEFAZ não aceita procuração na emissão de NF-e).
- Ambiente: homologação (`tpAmb=2`), salvo `CONTASK_NFE_PRODUCAO=true` **e** chave de produção **e** empresa com produção da NF-e liberada.
- CRT 1 (Simples) ou 4 (MEI). Outro regime: 422.
- CSOSN: 101, 102, 400, 500. MEI na NF-e: 102 ou 400. MEI na NFC-e: 102.
- CFOP, NCM e CSOSN vêm na requisição (orientação do contador). Sem cálculo de ICMS próprio.
- PIS/COFINS: CST 49, valores zerados.
- NFC-e: `indFinal=1`, `indPres=1` (padrão), `idDest=1`, QR Code v3 online, destinatário opcional.
- Número reservado antes do envio. Nota rejeitada reenviada com a mesma `referencia` mantém o número e troca o `cNF`.
- Sem resposta da SEFAZ: situação `pendente`; a consulta pela chave adota o protocolo se a nota existir.
- Conta de demonstração: SEFAZ simulada, nada sai do servidor.
- Produção real: só leitura até a liberação. Esta entrega **não** liga `CONTASK_NFE_PRODUCAO`.

## Fora deste recorte

MCP, DANFE/DANFCE, carta de correção, inutilização, contingência, Lucro Presumido/Real, IBPT/`vTotTrib`, grupo IBS/CBS da NT 2025.002 (rejeição 1115 suspensa), CSC antigo. As telas ligam a emissão empresa por empresa e usam as rotas de sessão `/api/emissor-nfe` e `/api/emissor-nfce`.

## Homologação (quando houver A1 e IE)

1. Status do serviço (`cStat=107`) em SP e numa UF da SVRS.
2. Validar e emitir NF-e com CSOSN 102 e 400.
3. NFC-e sem destinatário e com CPF, QR Code v3.
4. Rejeição proposital (NCM inválido) e reenvio com o mesmo número.
5. Cancelamento.
6. Produção continua fechada.

## Ajustes de 31/12/2026

- **TLS com a SEFAZ**: os servidores da SEFAZ (SVRS, SP e outros) usam certificado ICP-Brasil (AC SERPRO, AC SOLUTI), cuja raiz não está no `certifi`. Sem ela a conexão falhava com "A SEFAZ recusou a conexão com o certificado (TLS)". As raízes oficiais v5, v10, v11 e v12 (acraiz.icpbrasil.gov.br) ficam em `app/nfe/cadeia_icp_brasil.crt` e são carregadas no `ClienteNfe`.
- **Frete** (`transporte`): modalidade (0, 1, 2, 3, 4, 9), valor do frete e do seguro (rateados por item em `vFrete`/`vSeg`, somados no `vNF`), transportadora, veículo (só em operação no estado, idDest 1) e volumes. NFC-e sempre `modFrete` 9.
- **Destinatário**: CPF/CNPJ com dígito conferido; `indIEDest` 1, 2 ou 9 (produtor rural com CPF pode ser 1); `indFinal` 1 para não contribuinte e NFC-e.
- **Operação**: `tipo_operacao` (tpNF), `finalidade` 4 (devolução) com `NFref`. A tela tem o seletor de operação (venda, compra, remessa, retorno, devolução) que preenche natureza e CFOP e troca 5↔6 e 1↔2 pelo destino.
- **Rascunho e reenvio**: a tela salva a nota sem enviar (`situacao` rascunho, sem número) e a nota rejeitada pode ser corrigida e emitida de novo com o mesmo número (`PUT /notas/{id}`, `POST /notas/{id}/emitir`). Os campos extras ficam em `nota_mercadoria.extras`.
- NCM pela busca da base oficial (`/ncm?q=`, a mesma da reforma) e CFOP por lista com descrição (`frontend/src/lib/cfop.ts`); município pela lista do IBGE.

## Produção, cadastros, DANFE e assistente (31/12/2026)

- **Produção:** ligada no servidor por `NFE_PRODUCAO=true` (`CONTASK_NFE_PRODUCAO`). Ao ligar a emissão, a empresa começa em produção (mesma regra da NFS-e); o cadastro tem o seletor Ambiente de emissão (Produção ou Homologação). A troca para produção pede confirmação na tela. Sem a chave do servidor, tudo fica em homologação e a tela não deixa escolher produção (422).
- **Produtos e clientes** (aba nova, `/emissor-nfe/cadastros`): produtos por empresa (`produto_nfe`: código único na empresa, descrição, NCM, CEST, GTIN, unidade, preço, CSOSN, origem, ativo; rotas `GET/POST /empresas/{id}/produtos`, `PUT/DELETE /produtos/{id}`). Clientes são os tomadores da conta, agora com `indicador_ie` (1, 2, 9) e `inscricao_estadual` (contribuinte exige IE; nos outros a IE não fica). Na emissão: busca de cliente salvo, "Salvar cliente", busca de produto por item e "Salvar como produto".
- **DANFE:** gerado localmente a partir do XML autorizado (`nfe/danfe.py`, A4 retrato, várias folhas, "SEM VALOR FISCAL" na homologação e "CANCELADA"). Rota `GET /notas/{id}/danfe` (link `links.danfe`). Logo opcional no quadro do emitente (o MOC permite): `POST/GET/DELETE /empresas/{id}/logo`, PNG/JPG/WebP até 2 MB, reduzida para 600 x 300 e guardada como PNG.
- **Assistente, WhatsApp e MCP:** `listar_produtos_nfe`, `preparar_nfe`, `emitir_nfe`, `consultar_nfe`, `preparar_cancelamento_nfe`, `cancelar_nfe` (`assistente/nfe.py`). O resumo é do servidor e a emissão só sai com o "sim" numa mensagem nova (no MCP, com o escopo emitir e os limites do token). O DANFE volta no chat e pelo WhatsApp. Cliente novo informado na conversa fica salvo.
