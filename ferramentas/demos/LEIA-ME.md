# Demonstrações da página inicial

Os vídeos de `site/demos` são gravações do próprio sistema, feitas por estes scripts numa instância com empresas fictícias.
Regrave quando as telas mudarem de forma visível.

## Ver como cliente

`ver-como-cliente.bat`, na raiz, sobe esta instância e abre `/demo`, com a escolha da conta: só da reforma (em uso ou nova) ou escritório.
Cada início volta os dados ao começo.

## Regravar

1. Gere o sistema: `cd frontend && npm run build`.
2. No Git Bash, na raiz: `bash ferramentas/demos/gravar-tudo.sh` (todas, uns 10 minutos) ou só algumas: `bash ferramentas/demos/gravar-tudo.sh busca lote`.
3. Confira as folhas de quadros em `%TEMP%\contask-demos\conferir`.
4. Suba `VERSAO` em `site/demos.js` (e o `?v=` dele em `site/index.html`), para o navegador buscar os vídeos novos.

Precisa do Node 22 ou mais novo e do Chrome. Cada função sai em dois tamanhos (`nome.mp4`, computador, e `nome-cel.mp4`, celular), com a capa em `.webp`.

## O que é real e o que é simulado

- Telas, regras, textos, resumos e fluxos: o sistema de verdade.
- ADN, Sefin, SEFAZ e BrasilAPI: respostas simuladas. A rede fica bloqueada, e nada é emitido nem consultado fora deste computador.
- Assistente de IA: a escolha da ferramenta e a fala final são roteirizadas (`Roteiro`); o resumo, a trava do "sim" e a emissão são do sistema.
- CNPJs com dígito verificador errado de propósito, para não serem de ninguém. Nunca use dados de clientes aqui.

## Arquivos

- `instancia.py`: sobe o sistema com os dados fictícios (banco novo a cada início, fora do repositório).
- `gravar.mjs`: o roteiro de cada função (`ROTEIRO`). `gravador.mjs`: Chrome, cursor, captura e vídeo.
- `mapa.mjs`: lista os botões de uma tela, para escrever um roteiro novo.

## Conta da reforma
`fornecedor`, `simulador` e `produto` usam outra conta fictícia ("Padaria Pão Dourado", só reforma), criada por `reforma()` em
`instancia.py`, com 56 notas inventadas e certidões simuladas (nenhuma chamada à FiscalAPI). Entrada: `/demo/entrar?conta=reforma`.
Para o mapa das telas dela: `DEMOS_CONTA=reforma`. Depois de regravar, suba `VERSAO` em `site/demos.js` e o `?v=` nas páginas.

## Assistente com arquivos
A instância gera um contrato fictício (`/demo/contrato.pdf`) e um pedido falado (`pedido.wav`, voz pt-BR do Windows).
O Chrome da gravação usa esse WAV como microfone falso, e a transcrição roda de verdade (faster-whisper, já no cache).
A janela de novidades, quando abre sozinha, é fechada antes de o vídeo começar.


## Conta de demonstração online

`conta_demonstracao.py` cria, no servidor, a conta `demonstracao@contasknf.com.br` com as mesmas empresas fictícias, marcada como demonstração (nada sai para o governo, e-mail ou cobrança). Rode dentro do contêiner:

```
docker cp conta_demonstracao.py contask-app:/tmp/ && docker exec contask-app python /tmp/conta_demonstracao.py
```

A senha aparece só na saída do comando. Se a conta já existir, o script não faz nada.

## WhatsApp
`whatsapp` grava a conexão em Configurações > WhatsApp e o envio da nota ao cliente. Na instância, o número do Contask aparece
conectado e nada é enviado (`ZAP_ENVIADOS`); `/demo/whatsapp-conectar?codigo=` faz o papel do celular mandando o CONECTAR.
As versões das Novidades e dos avisos já vistos vêm do próprio código (`base.mjs`), para nenhuma janela abrir no meio da gravação.
