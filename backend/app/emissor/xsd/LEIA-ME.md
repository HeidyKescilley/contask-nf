# Esquemas XSD oficiais da NFS-e

- `producao/`: NFSe-ESQUEMAS_XSD v1.01 de 09/02/2026 (documentação atual, produção, leiaute da NT 004).
- `restrita/`: pacote oficial esquemas-xsd-producao-restrita-20261208 (versão 1.02, leiaute da NT 009: indDest e
  dest no infDPS, comExt com DUIMP/DU-E e modos de prestação renumerados). Os arquivos foram renomeados de
  `_v1.02` para `_v1.01` (e os includes junto) para o código continuar apontando para os mesmos nomes.

Fonte: https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica

Alterações locais:
- `producao/tiposSimples_v1.01.xsd`: o padrão da série estava `^0{0,4}\d{1,5}$`. Em XSD, `^` e `$` são literais,
  então o padrão foi trocado por `0{0,4}\d{1,5}`.
- A produção já publica o pacote 1.02 (esquemas-xsd-v1.02-20261208): quando a produção passar para a NT 009,
  o motor troca de leiaute sozinho no E1235 e valida com os esquemas de `restrita/`.
- 24/12/2026: o pacote de produção `esquemas-xsd-v1.02-20261208.zip` é igual ao de `restrita/`. A checagem diária
  (`app/jobs/leiaute_nfse.py`) avisa quando sair um pacote novo ou quando um pacote mudar com o mesmo nome.
