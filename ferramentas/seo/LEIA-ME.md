# Páginas "Como emitir NFS-e em [cidade]" (site/nfse)

Páginas estáticas para a busca do Google, uma por cidade, mais o índice `/nfse/`. Começou pelas 27 capitais
(24/12/2026); as outras cidades entram depois, acrescentando linhas em `capitais.py` (ou numa lista nova).

## Regras
- Só informação oficial e conferida: a situação de cada cidade vem da API **Parâmetros Municipais do ADN**
  (`/{cMun}/convenio`: aderente ao Emissor Nacional e ao Ambiente Nacional), mais os casos que o Contask conhece
  (DF com o ISSNet, São Paulo com a Prefeitura). Nada de alíquota, prazo ou regra local de ISS.
- Cidade sem o Emissor Nacional: a página diz que a emissão pelo Contask ainda não está disponível e oferece a busca.
- Todo botão de teste leva `utm_source=pagina-cidade&utm_campaign=nfse-<cidade>` (a origem do lead).
- As páginas dizem a data da conferência. Confira de novo de tempos em tempos (a adesão muda).

## Como atualizar
1. Conferir a adesão em produção (só leitura, precisa de um certificado A1 para o TLS do ADN):
   ```
   scp ferramentas/seo/capitais.py ferramentas/seo/conferir_convenios.py root@<vps>:/tmp/seo/
   docker cp /tmp/seo contask-app:/tmp/seo
   docker exec -w /app/backend contask-app python /tmp/seo/conferir_convenios.py > convenios.json
   docker exec -u root contask-app rm -rf /tmp/seo
   ```
   e trazer o `convenios.json` para esta pasta.
2. `python ferramentas/seo/gerar_paginas.py` gera `site/nfse/` e atualiza o `site/sitemap.xml`.
3. Conferir no navegador (claro e celular) e publicar junto com o site.
