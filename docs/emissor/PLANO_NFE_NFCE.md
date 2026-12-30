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
