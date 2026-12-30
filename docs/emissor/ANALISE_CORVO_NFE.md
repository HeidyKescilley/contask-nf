# Análise do Corvo NFS-e e o que o Contask vai aproveitar

Repositório lido: [corvo-technology/corvo-nfse](https://github.com/corvo-technology/corvo-nfse) (lido em 30/12/2026, `main`).
Licença: **AGPL-3.0-only**. O código deles **não entra** no Contask. O que segue é o desenho do produto, as regras fiscais públicas e o que já temos.

## O que o Corvo é

API REST + MCP para emitir NFS-e, NF-e (modelo 55) e NFC-e (modelo 65), com foco em MEI e Simples Nacional.
A NFS-e é o centro; NF-e e NFC-e usam as mesmas rotas `/v1/invoices` com `type: "nfe"` ou `type: "nfce"`.

Fluxo: o cliente manda o pedido, a API responde `202`, um worker calcula, monta, assina, envia, guarda XML/PDF e avisa por webhook.

Peças que importam para nós:

| Ideia | Como o Corvo faz | O que o Contask já tem |
|---|---|---|
| Uma API para os três documentos | `POST /v1/invoices` | API pública `/api/v1/nfse` |
| Cálculo antes de emitir | `POST /v1/invoices/calculate` | Consulta tributária da NFS-e; na NF-e o ICMS do Simples não se calcula item a item |
| Validar sem enviar | `POST /v1/invoices/validate` | Validação local da DPS |
| Idempotência | `Idempotency-Key` | `referencia` em `POST /nfse` |
| Homologação vs produção | chave `corvo_test_` / `corvo_live_`; produção da NF-e com `NFE_PRODUCTION_ENABLED` | chave `cnf_test_` / `cnf_prod_`; `CONTASK_EMISSOR_PRODUCAO` |
| Certificado A1 | próprio da empresa; NF-e/NFC-e **não** aceitam procuração | NFS-e aceita procuração em produção; captura de NF-e de entrada já exige o e-CNPJ da empresa |
| MEI / Simples na NF-e | CRT 1 ou 4; CSOSN 102, 101, 400 ou 500; MEI só 102/400 (NF-e) e 102 (NFC-e) | regime no cadastro do emissor (`op_simples`) |
| NFC-e | QR Code v3 online, sem CSC | nada ainda |
| Fila, créditos, webhooks, painel | NestJS, Redis, S3 | SQLite, emissão síncrona da NFS-e, sem créditos por nota |

## Regras fiscais públicas que o Corvo documenta (e que valem para nós)

Fonte: `docs/fiscal/limitations.md` e os runbooks de homologação. São regras da SEFAZ, não código deles.

- Só MEI e Simples neste recorte. Lucro Presumido e Real ficam para depois.
- Quem emite informa CFOP, NCM e CSOSN. O sistema **não** inventa tributação.
- MEI: CSOSN 102 ou 400 na NF-e; 102 na NFC-e (rejeição 782 nos outros).
- CSOSN 101 pede `pCredSN`.
- PIS e COFINS no Simples: CST 49 zerado (o DAS já cobre).
- NFC-e: QR Code versão 3 online (`chave|3|tpAmb`), sem CSC (NT 2025.001). Contingência off-line fica para depois.
- NFC-e: operação interna (`idDest=1`); destinatário opcional; sem carta de correção.
- Homologação: o nome do destinatário da NF-e e a descrição do primeiro item da NFC-e levam o texto fixo de homologação.
- Assinatura da NF-e: XMLDSig com C14N **inclusiva**, RSA-SHA1 e digest SHA-1 (o XSD oficial fixa isso). A NFS-e nacional usa C14N exclusiva e SHA-256; o ISSNet já usa o perfil SHA-1, que reaproveitamos.
- Número reservado antes do envio; se a rede cair, consultar pela chave antes de reenviar.
- Produção da NF-e/NFC-e desligada até homologar com certificado real.

## O que o Contask já tem e reaproveita

- Certificado A1 cifrado, chave-mestra, empresas, escritórios, chaves de API.
- Cliente SOAP da SEFAZ (Distribuição DF-e e Ciência da Operação), com mTLS.
- Leitura de XML de NF-e de entrada (`app/sefaz/nfe.py`, `app/fiscal/nfe_itens.py`).
- Assinatura XMLDSig (`app/emissor/assinatura.py`), inclusive o perfil SHA-1.
- API pública no padrão do Contask (português, `referencia`, chave Bearer).

## O que **não** copiamos do Corvo

- Código TypeScript, schemas OpenAPI, textos e nomes de campo em inglês.
- Fila Redis, créditos por nota, workspaces, conectores de pagamento.
- Unificar NFS-e, NF-e e NFC-e numa rota só: a nossa API já tem `POST /nfse`; NF-e e NFC-e entram em rotas próprias, no mesmo estilo.

## Recorte desta entrega

API para emitir, validar, consultar, baixar o XML e cancelar NF-e e NFC-e de empresas MEI e do Simples.
Homologação ligada; produção fechada (`CONTASK_NFE_PRODUCAO`). Telas, MCP, DANFE/DANFCE, carta de correção, inutilização e contingência ficam para a próxima etapa.
