# Módulo Notas de Entrada (NF-e)

Captura das NF-e de mercadorias destinadas às empresas do escritório, pela Distribuição de DF-e da
SEFAZ (Ambiente Nacional, NT 2014.002). As NFS-e tomadas continuam vindo do ADN, como hoje.

Decisão de 06/12/2026: o módulo registra sozinho a **Ciência da Operação** (210210), que não é
conclusiva, para liberar o XML completo, como os sistemas do mercado. Essa prática está nos Termos
de Uso e no contrato (`docs/juridico/`).

## Regras da SEFAZ que o código respeita

| Regra | Como o código trata |
|---|---|
| O NSU é exclusivo: a próxima consulta usa o `ultNSU` devolvido | O NSU fica salvo por CNPJ (cada filial tem o seu) |
| cStat 137 (nada novo) | A próxima consulta daquele CNPJ só sai 1 hora depois |
| cStat 656 (consumo indevido) | Aguarda 1 hora e retoma do `ultNSU` que vem na rejeição |
| Disponibilidade só dos últimos 90 dias | A primeira busca traz até 3 meses; notas mais antigas entram pelo envio de XML |
| Certificado da mesma raiz de CNPJ (procuração não vale) | Usa o A1 da empresa ou outro certificado do escritório com a mesma raiz |
| Resumo (`resNFe`) até haver a ciência | Ciência automática, seguida de consulta pela chave para baixar o `procNFe` |
| Manifestação conclusiva em até 90 dias (Ajuste SINIEF 14/2026) | Fica com a pessoa: botão na tela, com confirmação e alerta de prazo |
| NSU só é gerado para quem usou a distribuição nos últimos 60 dias, sem retroativo (NT 2014.002, 3.4) | A captura consulta de hora em hora e mantém a geração viva; notas anteriores ao 1º uso vêm pela chave (`buscar_por_chave`) ou pelo envio de XML |
| Consulta pela chave: até 20 por hora por CNPJ; a 21ª dá 656 e bloqueia o CNPJ | `buscar_por_chave` usa no máximo 20 e respeita o bloqueio |
| Outro sistema de captura no mesmo CNPJ divide o limite | Mensagem clara na tela; a captura só atrasa, nada se perde |

Segurança (regra do projeto): só são gravadas notas cujo destinatário é uma empresa do
escritório. Tudo o que chegar para outros CNPJs (por exemplo, pelo autXML do escritório) é
descartado.

## Fases

1. **Cliente SEFAZ e leitura do XML.** Feita em 06/12/2026.
   - `app/sefaz/distribuicao.py`: distribuição por NSU e por chave, e evento de ciência assinado
     no padrão da NF-e.
   - `app/sefaz/nfe.py`: leitura de `resNFe`, `procNFe`, `resEvento` e `procEventoNFe`.
   - Testes com respostas simuladas.
2. **Banco.** Feita em 06/12/2026 (migração `d1e3f5a7b9c2`).
   - Tabelas `nfe_entrada`, `nfe_evento` e `nfe_sync` (NSU, próxima consulta permitida, situação),
     criadas por migração.
   - Liga e desliga por empresa (`empresa.captura_nfe`).
   - XMLs em `dados/empresas/<cnpj>/nfe/`.
3. **Captura automática.** Feita em 06/12/2026 (`app/jobs/entradas.py`, agendador ligado no servidor). Só roda
   nas empresas escolhidas (`captura_nfe`, desligada por padrão), por causa do limite de consultas da SEFAZ.
   - Job próprio (`jobs/entradas.py`) na fila, com 1 consulta por CNPJ por vez e o relógio da SEFAZ
     respeitado.
   - Resumo novo: grava e registra a ciência; o XML completo chega como documento novo na consulta seguinte.
   - Eventos de cancelamento recalculam a situação da nota pela chave.
4. **Telas.** Parte feita em 06/12/2026: tela `/entradas` (lista, filtros, situação, XML, prazo da manifestação e
   o botão de ligar com o aviso da ciência). Liga/desliga da captura também na listagem de empresas (direto na linha) e no cadastro da empresa. Falta: DANFE e exportação.
   - "Notas de entrada" com filtros por período, fornecedor, valor e situação.
   - DANFE gerado do XML, exportação ZIP e Excel, selo "Ciência registrada pelo Contask".
   - Na empresa: ligar ou desligar a captura, com aviso quando faltar certificado próprio.
   - Estados de carregando, vazio e erro; os dois temas.
5. **Manifestação conclusiva.** Confirmar, desconhecer ou "operação não realizada", com
   `confirmar()`, e alerta das notas perto dos 90 dias.
6. **Complementos.**
   - Envio de XML único para NFS-e e NF-e: feito em 06/12/2026. O mesmo "Enviar XML" reconhece cada documento; a NF-e
     autorizada vai para a empresa destinatária (sem ciência). É o caminho das notas anteriores à captura.
   - Regra no limite do plano.
   - Termos publicados no site e aceite no cadastro.
   - API pública, se entrar, com o `conteudoApi.ts` atualizado.
7. **CT-e** (`CTeDistribuicaoDFe`), pelo mesmo modelo e sem ciência.

## Validação real (fase 0)

06/12/2026: a primeira consulta de leitura com o certificado da CONTELB Serviços voltou 656. O
CNPJ já é consultado por outro sistema de captura, o que confirma o ponto de convivência entre
sistemas. A nova tentativa, 1h04 depois, também voltou 656, e a rejeição informou o NSU 956 como o
último consultado. O outro sistema consulta a CONTELB Serviços pelo menos de hora em hora, e cada
consulta reabre a espera para todos.

Consequências:
- Com outro sistema de captura ativo na mesma empresa, a captura do Contask não consegue rodar.
  Também não deve insistir, porque cada tentativa zera a hora de espera do outro sistema.
- Depois de cada 656, inclusive seguidos, o Contask espera só a 1 hora pedida pela SEFAZ e tenta de
  novo (decisão de 27/12/2026). No segundo seguido, pede na tela para desligar a captura no outro sistema.
- A ciência e o XML completo ainda não foram testados de ponta a ponta em produção. Isso precisa
  de uma empresa sem outro sistema de captura.

06/12/2026, segunda e terceira empresas (consultas reais, sem 656):
- Violeta (no servidor, captura ligada): a SEFAZ respondeu 137 a partir do NSU 0. Não há NF-e destinada ao CNPJ nos
  últimos 90 dias.
- NAX (instância isolada, fora do servidor): leu até o NSU 1939 e só trouxe 1 evento, uma Confirmação da Operação
  numa nota emitida pela própria NAX. Nenhuma NF-e de entrada nos últimos 90 dias.
- Conclusão: a consulta, a paginação e o NSU funcionam em produção. A ciência e o XML completo continuam sem teste
  real, porque falta uma empresa que tenha recebido NF-e nos últimos 90 dias.

06/12/2026, NAX, de ponta a ponta em produção (instância isolada):
- A fila da NAX parava no NSU 1939 (07/11) porque nenhum sistema usava a distribuição havia mais de 60 dias. As
  71 notas de novembro existiam, mas não tinham NSU. Pela chave, elas vieram.
- Três correções para a ciência funcionar de verdade:
  1. A consulta pela chave devolve o documento sem NSU (o leitor quebrava).
  2. O servidor de eventos (www.nfe.fazenda.gov.br) usa Let's Encrypt e não manda os intermediários:
     `app/sefaz/cadeia_letsencrypt.pem` completa a cadeia até a ISRG Root X1, com a verificação ligada.
  3. O lxml 6.1 errava a C14N inclusiva de subelementos (`xmlns=""` em `descEvento`) e a SEFAZ devolvia 297. A
     assinatura agora canoniza uma cópia isolada; o verificador do .NET confere.
- Resultado: duas notas de novembro com ciência registrada (protocolos 591268934080476 e 591268934080662) e o XML
  completo baixado, idêntico ao do ZIP do cliente (número, valor, destinatário, protocolo e itens).
