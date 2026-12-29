# Emissor de NFS-e: notas técnicas (prova de 09/11/2026)

Resultado da Etapa 1, a prova técnica na **produção restrita**: uma NFS-e foi emitida, consultada e cancelada. Os scripts estão em [poc/](poc/). Eles leem o certificado da contabilidade do banco local, só para leitura.

## Endereços e formato

| Ambiente | Sefin Nacional (emissão, consulta, eventos) | Parâmetros municipais |
|---|---|---|
| Produção restrita (`tpAmb=2`) | `https://sefin.producaorestrita.nfse.gov.br/API/SefinNacional` | `https://adn.producaorestrita.nfse.gov.br/parametrizacao` |
| Produção (`tpAmb=1`) | `https://sefin.nfse.gov.br/SefinNacional` | `https://adn.nfse.gov.br/parametrizacao` |

- **Conexão:** todas as rotas exigem mTLS com certificado ICP-Brasil, inclusive o swagger, que fica em `/swagger/docs/v1` (Sefin) e em `/parametrizacao/swagger/v1/swagger.json`.
- **`POST /nfse`:**
  - envio: `{"dpsXmlGZipB64": "<DPS assinada, gzip, base64>"}`;
  - **201**: `chaveAcesso` e `nfseXmlGZipB64`;
  - **400**: `erros[]`, com os campos `Codigo`, `Descricao` e `Complemento`.
- **`HEAD /dps/{idDPS}`:** 200 se a nota existe, 404 se não existe. `GET /dps/{idDPS}` devolve a `chaveAcesso`.
  - **Uso no sistema:** quando a conexão cair no meio do envio, consultar aqui antes de reenviar, para nunca duplicar a nota.
- **`GET /nfse/{chave}`:** devolve o XML da NFS-e.
- **`POST /nfse/{chave}/eventos`:**
  - envio: `{"pedidoRegistroEventoXmlGZipB64": ...}`;
  - **201**: `eventoXmlGZipB64`.

## Regras aprendidas na prática

1. **Assinatura:** XMLDSig envelopada, com a referência `#Id` no `infDPS` (ou no `infPedReg`).
   - A canonicalização tem que ser a **exclusiva** (`http://www.w3.org/2001/10/xml-exc-c14n#`), tanto no método quanto no transform. Com a C14N inclusiva, a Sefin devolve **E0714**, mesmo com a assinatura válida.
   - A Sefin aceita RSA-SHA256 e RSA-SHA1. Vamos usar SHA-256.
2. **A declaração `<?xml ... encoding="UTF-8"?>` é obrigatória.** Sem ela, a Sefin devolve E1229.
3. **Leiautes diferentes por ambiente:**
   - A produção restrita já usa o leiaute da reforma (XSD de 20/10/2026):
     - `finNFSe` vai logo depois de `tpEmit`;
     - em `cServ`, a ordem é `cNBS` e depois `xDescServ`.
   - A produção ainda usa o XSD v1.01 de 09/02/2026, em que `xDescServ` vem antes de `cNBS` e não existe `finNFSe`.
   - O gerador de XML escolhe o leiaute pela função `leiaute_do_ambiente` (veja "Troca do leiaute da produção").
4. **Erro no XSD oficial de produção:** o padrão da série é `^0{0,4}\d{1,5}$`, e em XSD os caracteres `^` e `$` são literais. Na validação local, use o padrão sem eles.
5. **Id da DPS:** `DPS` + código IBGE do município (7) + tipo de inscrição (`2` = CNPJ) + CNPJ (14) + série (5, com zeros à esquerda) + número (15).
   - A série vai de 00001 a 49999 para aplicativo próprio.
   - Série, número, município e CNPJ repetidos geram **E0014**.
6. **Prestador emitente:** não informar o `xNome` nem o endereço (**E0121**). Esses dados vêm do cadastro nacional.
7. **Empresa do Simples (ME/EPP):** usar `totTrib/pTotTribSN`, e não `indTotTrib` (**E0712**). Também é obrigatório `regApTribSN`.
8. **Cancelamento (evento 101101):**
   - Id: `PRE` + chave (50) + `101101`;
   - `xDesc` deve ser exatamente "Cancelamento de NFS-e";
   - `cMotivo`: 1 = erro na emissão, 2 = serviço não prestado, 9 = outros;
   - `xMotivo` precisa ter de 15 a 255 caracteres.
9. **Procuração na produção restrita:** assinando com o certificado da contabilidade em nome de uma empresa cliente, a Sefin devolve **E0718**: "A assinatura deve ser feita com o certificado digital do emitente da DPS".
   - **Atualização de 09/11/2026:** em produção, a emissão por procuração funciona. Veja "Procuração em produção", mais abaixo.

## Motor de emissão (Etapa 3, testado na produção restrita em 09/11/2026)

O código fica em `backend/app/emissor/`:
- `dps.py`: montagem com os dois leiautes e as regras;
- `assinatura.py`;
- `sefin.py`: o cliente da Sefin;
- `motor.py`: numeração, envio, recuperação e cancelamento.

O teste foi feito com a CONTELB (ME/EPP do Simples) emitindo para um tomador do DF:

| Caso | Resultado |
|---|---|
| Sem retenção | Autorizada |
| PIS, COFINS, CSLL e IRRF retidos (`piscofins` com CST `00` + `tpRetPisCofins=3`, `vRetCSLL` = soma das três, `vRetIRRF`) | Autorizada, valor líquido de R$ 938,50 sobre R$ 1.000 |
| Tomador com endereço e desconto incondicionado | Autorizada |
| ISS retido sem endereço do tomador | **E0237**: com ISS retido, o endereço nacional do tomador é obrigatório (a validação local já cobra isso) |
| A mesma DPS reenviada com endereço e **mesmo número** | Autorizada, com ISS de 2% (R$ 4,00) |
| DANFSe local da nota emitida | Gerada |
| Cancelamento (evento 101101) | Aceito |

**Numeração:**
- O número da DPS é reservado e gravado antes do envio.
- Uma nota rejeitada ou pendente é reenviada com o **mesmo** número. Não fica buraco na numeração, e a Sefin não aceita duplicidade (E0014).
- **Se a conexão cair:** o sistema consulta `GET /dps/{id}` antes de qualquer reenvio. Se a nota existe, ela é baixada e marcada como autorizada.

**Ambiente:** a produção exige duas chaves: `CONTASK_EMISSOR_PRODUCAO=true` no sistema e a empresa liberada (`emissor_empresa.producao_liberada`, botão "Liberar produção" na página da empresa). Faltando qualquer uma, a empresa emite na produção restrita, com `tpAmb=2`.

**Procuração (reteste em 09/11/2026, depois da representação de terceiros de 01/11/2026):** na produção restrita, a DPS de dois clientes com procuração ativa para a CONTELB (AVIVA e HO Sobradinho), assinada com o certificado da CONTELB, ainda volta com **E0718**. A Sefin só confere a assinatura depois das outras regras (E0015, E0120 e E0237 aparecem antes do E0718). Por isso não existe teste de procuração que garanta que nenhuma nota será gerada.

**Procuração em produção (teste liberado em 09/11/2026):**
- **Emissão funciona.** A CONTELB Serviços (20085677000187) emitiu como prestadora, com a DPS assinada e a conexão feita pelo certificado da CONTELB Contabilidade, que tem procuração. Resultado: NFS-e nº 3, R$ 1,00, autorizada. Conclusão: a produção restrita não reconhece as procurações, e a produção reconhece.
- **Cancelamento pela API não funciona por procuração:**
  - com o autor = prestador, a Sefin devolve **E0812**: o CNPJ do autor tem que ter a mesma base do certificado que assina;
  - com o autor = procurador, a Sefin devolve **E0813**: o autor do evento 101101 tem que ser o próprio prestador;
  - com o autor = CPF do responsável que está no e-CNPJ da contabilidade, a Sefin devolve **E0815**: ela não usa esse CPF;
  - sem assinatura, valendo só o certificado da conexão, a Sefin devolve **E0717**: a assinatura é obrigatória;
  - a API da Sefin (`swagger/docs/v1`) não tem parâmetro de representação, e a API do ADN só tem leitura (`GET /DFe/{NSU}` e `GET /NFSe/{chave}/Eventos`);
  - **funciona (09/11/2026):** a nota emitida por procuração foi cancelada pelo motor do sistema depois que a CONTELB Serviços cadastrou o próprio certificado (autor = prestador, assinatura = e-CNPJ dela). Emitir por procuração e cancelar com o certificado próprio é uma combinação válida;
  - a consulta `GET /nfse/{chave}/eventos/101101/1` e o ADN demoram para mostrar o evento recém-registrado: logo depois do 201, a consulta respondeu 404;
  - o Emissor Nacional Web cancela por procuração, porque registra o evento dentro do próprio portal. Pela API, por enquanto, é preciso o certificado da própria empresa.
  - **Mudou em 08/12/2026: a Sefin de produção passou a aceitar o cancelamento por procuração pela API.** Teste real liberado pela pessoa: a CONTELB Serviços emitiu a NFS-e nº 27 (R$ 1,00) por procuração e ela foi cancelada com **autor = prestador** e **assinatura = e-CNPJ da CONTELB Contabilidade** (HTTP 201), a mesma combinação que dava E0812 em 09/11. O sistema passou a cancelar por procuração.
  - Para saber se mudou, não adianta testar numa nota já cancelada nem numa chave inexistente: a Sefin devolve E0840 ou E1831 antes de conferir o autor e a assinatura. Sem assinatura continua E0717.
- **Como ficou no sistema:**
  - Empresa cadastrada por procuração emite com o certificado da contabilidade.
  - Na homologação, a emissão é barrada antes de gastar o número da DPS, porque lá a Sefin recusa com E0718.
  - O cancelamento pela API fica bloqueado para essas empresas, e a tela leva ao Emissor Nacional Web.
- **Erro corrigido no sistema:** a rota de eventos pode devolver `erro` como lista, e o leitor de erros (`sefin._erros`) agora aceita esse formato.

**Alíquota (`pAliq`):** só é informada para ME/EPP do Simples com ISS dentro do Simples e ISS retido.
- Nesse caso, quem emite informa a alíquota efetiva.
- Nos demais casos com convênio ativo, a Sefin usa a parametrização do município, e informar a alíquota gera rejeição (E0617, E0625, E0635).
- MEI e empresa com regime especial nunca informam (E0600, E0604).

**Inscrição municipal do prestador:** só pode ser informada se o município tiver as informações complementares da empresa no CNC. Sem isso, a Sefin devolve E0120. Isso aconteceu com a CONTELB no DF.

**Tela de emissão (Etapa 4, testada na produção restrita em 09/11/2026):**
- emissão completa pela tela: tomador buscado na BrasilAPI, ISS retido com alíquota do Simples e IRRF de 1,5%, NFS-e nº 6;
- cancelamento pela lista de notas emitidas;
- correção de uma nota rejeitada por E0120, reenviada com o mesmo número da DPS e autorizada como NFS-e nº 7.

**Piloto em produção (09/11/2026):** a CONTELB emitiu uma NFS-e real de R$ 20,00 no leiaute v1.01 de produção, que foi autorizada na primeira tentativa (DPS série 1 nº 1, NFS-e nº 2). O número da NFS-e é dado pela Sefin e segue a sequência da empresa, que já incluía notas emitidas fora do Contask. A nota foi cancelada em seguida (evento 101101, motivo 1), e a Sefin de produção aceitou o cancelamento.

**Diferenciais (09/11/2026):**
- **Textos legais:** vão no `xInfComp`, depois do texto livre, separados por espaço. O padrão `TSString` da Sefin não aceita quebra de linha. O texto do Simples só vai para empresa do Simples (`emissor_empresa.regime_tributario`); o do PROCON-DF vem marcado por padrão. Código em `app/emissor/textos.py`.
- **Rascunhos:** tabela `nota_rascunho`, com o mesmo corpo da emissão. O rascunho é apagado quando vira nota; se a emissão falhar na validação, ele continua.
- **Recorrentes:** tabela `nota_recorrente` e `app/emissor/recorrencia.py`. Uma thread confere a cada 10 minutos, a partir das 7h de Brasília. A próxima data é gravada antes do envio, então nunca sai nota em dobro no mês. Erro antes de reservar o número tenta de novo no mesmo mês. Mês perdido (sistema desligado) não é emitido em atraso.
- **Lista da empresa:** `GET /api/emissor/empresas/{id}/notas`, no ambiente em que a empresa emite. Em produção, junta as notas prestadas do ADN que não foram emitidas pelo Contask. Para duplicar uma nota do ADN, o XML é lido de volta para os campos do formulário; quando só existe a soma em `vRetCSLL`, ela é repartida pelas alíquotas padrão (0,65 / 3 / 1).
- **Duplicar sem serviço cadastrado:** a emissão aceita `servico` (cTribNac, cNBS, cTribMun, cIndOp, cClassTrib) no lugar de `servico_id`. O serviço cadastrado só é usado quando tem exatamente os mesmos códigos da nota original.
- **Última nota:** `GET /api/emissor/empresas/{id}/ultima-nota` lê a última NFS-e prestada do ADN e devolve regime, IM, município e serviço. A tela de configuração já abre com esses dados enquanto o regime nunca foi salvo. Série e número não são copiados: são do outro sistema, e repetir dá E0014.
- **Datas no SQLite:** as notas do Contask ficam em UTC sem fuso, e as do ADN no horário de Brasília do XML. A API devolve as duas com fuso.

**Grupo IBS/CBS (16/11/2026):**
- **Quem leva:** só a empresa fora do Simples (`opSimpNac = 1`). O regime regular tem destaque desde 01/10/2026. Até 31/12/2026 a falta do grupo não rejeita, mas é desconformidade sujeita a sanção (Ato Conjunto RFB/CGIBS nº 4/2026). MEI e ME/EPP do Simples ficam para 2027 (NT 009).
- **O que vai na DPS:** só a classificação: `cIndOp`, `indDest = 0` (o destinatário é o tomador), CST (3 primeiros dígitos do `cClassTrib`) e `cClassTrib`. A base e os valores de IBS e CBS (CBS 0,9% e IBS 0,1% em 2026) são calculados pela Sefin com a calculadora oficial.
- **Leiautes:**
  - produção (NT 004): `IBSCBS/finNFSe`, `cIndOp` obrigatório, `valores/trib/gIBSCBS/{CST, cClassTrib}`;
  - produção restrita (NT 009): `finNFSe` no `infDPS`, `valores/trib/{CST, cClassTrib}`. Com CST 400, 410 ou 820 (sem tributação a detalhar), o `cIndOp` não vai.
- **E0239 (produção restrita, 16/11/2026):** com cIndOp de incidência no endereço do tomador ou do destinatário (Anexo VII, coluna NFSeLocIncidIBS; ex.: 100301), o tomador precisa de CNPJ/CPF e endereço nacional. O sistema confere antes do envio.
- **Teste real:** a DPS da CONTELB declarada fora do Simples passou pelas validações do grupo (E0239 resolvido com o endereço) e parou no E0160, porque a CONTELB é do Simples. A autorização com o grupo ainda não foi vista: nenhuma empresa fora do Simples tem certificado próprio, e a homologação não aceita procuração (E0718).
- **Cadastro:** para empresa fora do Simples, o serviço só é salvo com `cIndOp` e `cClassTrib`, sugeridos pela NBS (Anexo VIII). A empresa mostra um aviso quando tem serviço ativo sem os códigos.

**Tipo da operação (tpOper, tpEnteGov e gRefNFSe, 13/12/2026):**
- **Quando:** compra de governo (administração direta, autarquias e fundações públicas) e subitens 10.05, 15.09, 17.12 e 25.05 (E0903); proibido nos demais (E0904). Vai no grupo IBSCBS, logo depois do `cIndOp`, só quando o grupo vai na DPS.
- **Referência:** com `tpOper` 2 ou 3, `gRefNFSe` leva de 1 a 99 chaves (E0905); com 1, 4, 5 ou sem tipo, é proibido (E0906). O dígito da chave é módulo 11 com pesos 2 a 9 (E0907), conferido em 20 mil chaves reais.
- **NT 009 (item 2.20):** 15.09 e 25.05 deixam de usar o campo. No leiaute novo o Contask não o envia nesses dois, salvo em compra de governo. O Anexo VI v1.04.01 ainda traz a regra antiga: se a homologação devolver E0903 nesses serviços, rever `SUBITENS_OPERACAO_NT009`.
- **Compra de governo:** o redutor e o grupo `gTribCompraGov` são calculados pela Sefin.
- **Origem:** duas recusas reais no ISSNet do DF (10.05.01). A autorização com o campo ainda não foi vista.

**Substituição de NFS-e (17/11/2026):**
- **Como é:** uma DPS nova com o grupo `subst` (`chSubstda`, `cMotivo`, `xMotivo` de 15 a 255 caracteres), logo depois de `cLocEmi`. Posição igual nos leiautes da NT 004, da NT 009 e do ISSNet do DF. Motivos (`TSCodJustSubst`): 01 a 05 e 99 (Outros).
- **Teste real (produção restrita, CONTELB, 17/11/2026):** a substituta foi autorizada com cStat 101 ("NFS-e de Substituição Gerada"), e a Sefin registrou sozinha o evento 105102 na original, com `chSubstituta`. Nenhum pedido de evento é enviado pelo Contask.
- **No Contask:** a tela de emissão abre com todos os dados da original, inclusive a competência. Dá para substituir nota do Contask e nota prestada que veio do ADN (só em produção). Autorizada a substituta, a original do Contask fica cancelada, com `substituida_por_id` e a marca d'água SUBSTITUÍDA no DANFSe. A do ADN muda pelo evento 105102 na próxima busca.
- **Carta de correção:** não existe na NFS-e nacional nem no ISSNet do DF (só cancelamento e substituição). Decisão de 17/11/2026: corrigir é substituir.
- **Em aberto:** substituição por procuração em produção e pelo ISSNet do DF ainda não foram vistas.

**Troca do leiaute da produção (16/11/2026):**
- **Prazo:** o portal anuncia o leiaute da NT 004 em produção até 30/11/2026 e a NT 009 em seguida, sem data exata de virada.
- **Escolha:** a produção restrita usa sempre a NT 009. A produção usa o leiaute gravado em `dados/leiaute_producao.txt` e, sem ele, `CONTASK_LEIAUTE_PRODUCAO` (`nt004` por padrão; no servidor, `LEIAUTE_PRODUCAO` no `contask.conf`).
- **Troca automática:** a recusa por esquema vem como **E1235** ("Falha no esquema XML do DF-e"), visto na produção restrita em 16/11/2026 com uma DPS no leiaute da NT 004. Ela não gera nota. Quando a produção devolve E1235, o motor monta a DPS no outro leiaute, com o mesmo número, e envia uma vez. Se a Sefin aceitar o XML (autorizada ou com rejeição de negócio), grava o leiaute novo no arquivo e as próximas notas já saem nele.
- **Para forçar:** apague `dados/leiaute_producao.txt` ou escreva `nt004`/`nt009` nele. O arquivo vale mais que a opção.
- **O que muda na NT 009:** `finNFSe` sai do IBSCBS e vai para depois de `tpEmit`; em `cServ`, `cNBS` antes de `xDescServ`; no IBS/CBS, `CST` e `cClassTrib` direto em `trib`, e sem `cIndOp` com CST 400, 410 ou 820. O pedido de cancelamento é igual nos dois.

## Parâmetros municipais (somente leitura, também em produção)

- `GET /parametrizacao/{ibge}/convenio`: o DF (5300108) tem `aderenteEmissorNacional=1`.
- `GET /parametrizacao/{ibge}/{item}/{AAAA-MM-DD}/aliquota`: o item vai no formato **`17.19.01.000`**. Exemplo: 17.19.01 no DF tem alíquota de 5,00%.
  - **Uso no sistema:** preencher a alíquota de ISS automaticamente.
- `GET /parametrizacao/{ibge}/{AAAA-MM-DD}/retencoes`: retenções obrigatórias do município. No DF, devolve 404, porque não há nenhuma cadastrada.

## Tabelas oficiais para o cadastro de serviços

- **Anexo B:** lista dos códigos de tributação nacional (6 dígitos) e das NBS.
- **Anexo VIII** (tabela de correlação, v1.02.00 de 26/10/2026): relaciona item da LC 116, NBS, cIndOp e cClassTrib.
  - **Uso no sistema:** sugerir os códigos de um serviço automaticamente.

## Nota cancelada fora do Contask (16/11/2026)

- **Problema visto em produção:** a NFS-e foi cancelada no Emissor Nacional Web, o ADN trouxe o evento 101101 e a `Nota` ficou cancelada, mas a `NotaEmitida` continuava autorizada, porque só o cancelamento feito pelo próprio Contask mudava a situação dela.
- **Como ficou:**
  - a busca do ADN, ao recalcular o status por chave, também passa a nota emitida para cancelada (data, motivo `xMotivo` e XML do evento);
  - as listas do emissor fazem a mesma conciliação antes de mostrar, o que corrige notas antigas;
  - o menu da nota tem **Verificar situação**: confere os eventos já baixados e consulta a Sefin (`GET /nfse/{chave}/eventos/{tipo}/1`, só leitura) para 101101, 105102 e 305101;
  - resposta real da Sefin: 200 com `{"eventos": [{"tipoEvento", "dataHoraRecebimento", "arquivoXml"}]}` (XML em base64 de base64 de gzip) e 404 quando não há o evento. `GET /nfse/{chave}/eventos`, sem tipo, devolve 405.


## Conferência da documentação de 24/12/2026 e checagem diária

Fonte: a API de leitura do portal (`https://www.gov.br/nfse/++api++/pt-br/biblioteca/documentacao-tecnica/...`), que
traz a lista de arquivos e a data de alteração de cada página. O HTML das páginas não traz a lista.

- **Produção continua aceitando o leiaute 1.01 (NT 004):** 249 notas autorizadas, a última em 23/12/2026, sem E1235.
  O cronograma (atualizado em 23/12) diz que as Releases 1, 2 e 3 da NT 009 entraram em produção em 08/12/2026.
  Quando a Sefin recusar a 1.01, o motor troca para a 1.02 sozinho no E1235 (`ERROS_ESQUEMA` em `motor.py`).
- **XSD 1.02 da produção** (`esquemas-xsd-v1.02-20261208.zip`): igual, arquivo por arquivo, ao `xsd/restrita/`. O
  pacote da produção restrita de 08/12 tem o mesmo SHA-256.
- **Anexo I v1.02 de 10/12/2026:** em relação ao de 08/12, só corrige "destdor" para "tomador" em 11 descrições.
  Nenhuma regra muda.
- **NT 011 v1.0 (11/12/2026) e Anexo X:** NFS-e Digi, para plataformas de streaming (subitens 1.03, 1.05 e 1.09), com
  envio em Protobuf. Ainda sem data de vigência. Não muda a DPS do Contask.
- **NT 008 v1.03 (02/12) e v1.03.01 (15/12):** só o DANFSe. A v1.03.01 corrige o Total de Ajustes do ISSQN para
  `vAjusteBC/vAjusteBCISSQN + vCalcAjusteBCISSQN`, os nomes do leiaute 1.02. O gerador próprio
  (`fiscal/danfse.py::total_ajustes`) lê os dois leiautes. O bloco do Simples Nacional da v1.03 depende da Release 4.
- **Release 4 da NT 009 (Simples Nacional, item 2.4):** prevista para 24/12/2026 nos dois ambientes. Ela traz
  `opSimpNac = 4` (optante pendente), `regApIBSCBSSN`, `cAtvSN` e, na NFS-e, `vReceitaBrutaSN` e `gTribSN`.
  Esses campos ainda não estão em nenhum XSD nem no Anexo I publicados. Quando sair o novo pacote, rever
  `dps.py` (o `cAtvSN` é bicondicional para optante do Simples) e o DANFSe.

**Checagem diária** (`jobs/leiaute_nfse.py`, rodada dos alertas): a partir das 7h de Brasília, compara a lista
de arquivos das páginas, a data de alteração de cada arquivo, o SHA-256 dos pacotes de XSD em uso, o texto do
cronograma da NT 009 e as notícias. Quando algo muda, avisa por e-mail os administradores e pelo WhatsApp os
números de `equipe_whatsapp`. O histórico fica em Administração > Erros de emissão (`/api/admin/erros/leiaute`).
Só lê páginas públicas.


## Materiais da obra fora da base do ISS (desde 29/12/2026)
- **Base legal:** LC 116, art. 7º, § 2º, I: nos itens 7.02 e 7.05 o valor dos materiais fornecidos pelo prestador não entra na base do ISS. Cada município regulamenta (aceita ou não, exige documentos, limita aos materiais com ICMS, como São Paulo).
- **Onde vai:** tipo de dedução 2 - Materiais. NT 004 e ISSNet do DF: `valores/vDedRed` com `vDR` (valor total) ou `documentos/docDedRed` (`chNFe`, `chNFSe` ou `nDoc`, `tpDedRed`, `dtEmiDoc`, `vDedutivelRedutivel`, `vDeducaoReducao`, `fornec`). NT 009: `valores/vAjusteBC` com `vAjusteBCISSQN` ou `documentos/docAjusteBC` (`tpAjusteBC`, `vTotDoc`, `vAjusteAplic`, `dtEmiDoc`, `dFeNacional` ou `docOutro`, `fornec`). Sempre logo depois de `vDescCondIncond`.
- **No Contask:** `especiais.materiais` da nota (`emissor/especiais.py`), só nos códigos 07.02.01, 07.02.02, 07.05.01 e 07.05.02; o valor é o total ou a soma do usado nos documentos. Só a base do ISS muda: valor da nota, líquido e retenções federais seguem sobre o valor do serviço. MEI não informa. Ao duplicar uma nota, os materiais ficam de fora.
- **E0441 (29/12/2026, Homefix, Brasília, 07.05.01, produção):** "Não é permitido o preenchimento de informações relativas à Dedução/Redução para o prestador ME/EPP apurando pelo SN conforme parametrização do código de serviço". A API de parâmetros municipais não publica essa regra (alíquota e regimes especiais não dizem nada). O Contask aprende com a recusa: depois de um E0441 registrado (`falha_emissao`) para o município de incidência e o código, nota de ME/EPP do Simples com materiais é barrada antes de enviar (`motor.materiais_recusados`, na validação, na emissão e no reenvio), e a tela avisa a empresa do Simples. A nota saiu em seguida sem os materiais.
- **A conferir:** se a NT 009 aplica o tipo 2 também à base do IBS/CBS.
