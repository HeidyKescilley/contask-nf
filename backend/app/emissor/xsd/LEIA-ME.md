# Esquemas XSD oficiais da NFS-e

- `producao/`: NFSe-ESQUEMAS_XSD v1.01 de 09/02/2026 (documentação atual, produção, leiaute da NT 004).
- `restrita/`: Esquemas XSD Produção Restrita de 24/11/2026 (leiaute da NT 009: indDest e dest no infDPS,
  comExt com DUIMP/DU-E e modos de prestação renumerados).

Fonte: https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica

Alterações locais:
- `producao/tiposSimples_v1.01.xsd`: o padrão da série estava `^0{0,4}\d{1,5}$`. Em XSD, `^` e `$` são literais,
  então o padrão foi trocado por `0{0,4}\d{1,5}`.
- `restrita/tiposSimples_v1.01.xsd`: `TVerNFSe` aceita também `1.02`. Em 07/12/2026 a produção restrita
  (SefinNacional 1.8.0) passou a recusar `versao="1.01"` com E1235, mas o pacote publicado ainda diz `1.00|1.01`.
  Trocar pelo pacote oficial quando a Receita publicar o da versão 1.02.
