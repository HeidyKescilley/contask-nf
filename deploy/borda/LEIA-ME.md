# Borda da VPS (Caddy compartilhado)

A VPS roda mais de um projeto (Contask NF e Contouch). Só a **borda** fica nas portas 80/443 e cuida do HTTPS.
Ela não pertence a nenhum projeto e mora em `/opt/borda`. Os arquivos de referência ficam aqui, em `deploy/borda/`.

```
Internet ─443─> borda-caddy (/opt/borda) ─┬─ rede contask  ─> contask-app, contask-danfse
                                          └─ rede contouch ─> contêineres do Contouch
```

## Regras de isolamento

| O quê | Contask NF | Contouch |
|---|---|---|
| Pasta | `/opt/contask` | `/opt/contouch` |
| Rede Docker | `contask` | `contouch` |
| Nomes de contêiner | `contask-*` | `contouch-*` |
| Arquivo na borda | `/opt/borda/sites/contask.caddy` | `/opt/borda/sites/contouch.caddy` |
| Snippets do Caddy | prefixo `contask_` | prefixo `contouch_` |
| Dados e segredos | `dados/`, `segredos/` (700) | `dados/`, `segredos/` (700) |
| Usuário dos contêineres | uid 1000 | uid 1001 |
| Backup | `/etc/cron.d/contask-backup` | `/etc/cron.d/contouch-backup` |

- Cada contêiner entra **só** na rede do próprio projeto. Só a borda entra nas duas redes.
- Nenhum projeto publica porta no host (`-p`). Quem fala com a internet é a borda.
- Cada contêiner tem limite de memória (`--memory`). A VPS tem 2 vCPUs e 8 GB.
- Um projeto nunca monta pastas do outro nem lê `/opt/<outro>`.
- Um projeto mexe apenas no próprio arquivo em `/opt/borda/sites/`. `borda.conf` e o `Caddyfile` da borda são comuns:
  mude só para acrescentar rede ou pasta estática de um projeto novo.

## Comandos

```bash
bash /opt/borda/borda.sh validar      # confere a configuração inteira
bash /opt/borda/borda.sh recarregar   # valida e recarrega sem derrubar nada
bash /opt/borda/borda.sh subir        # recria o contêiner (só para mudar redes ou pastas em borda.conf)
```

`borda.conf` tem `ACME_EMAIL`, `REDES` (uma por projeto) e `ESTATICOS` (pastas servidas direto pelo Caddy, somente
leitura, no formato `origem:destino`).

## Como o Contouch entra

1. O código vai para `/opt/contouch/codigo`, e os dados e segredos para `/opt/contouch/dados` e `/opt/contouch/segredos`.
2. Os contêineres sobem com `--network contouch`, sem `-p`, com `--memory` e com usuário 1001.
3. O deploy do Contouch grava `/opt/borda/sites/contouch.caddy`, por exemplo:
   ```
   contouch.com.br {
   	encode zstd gzip
   	reverse_proxy contouch-app:8000
   }
   ```
   Depois roda `bash /opt/borda/borda.sh recarregar`. Se a validação falhar, nada muda no ar.
4. Para servir uma pasta estática pela borda, acrescente `origem:/srv/contouch/...` em `ESTATICOS` e rode `subir`.
5. O DNS do domínio do Contouch aponta para o IP da VPS. A borda emite o HTTPS sozinha.

## Limite do isolamento

Os dois projetos dividem o mesmo kernel e o mesmo root. O isolamento separa rede, arquivos, memória e configuração,
mas quem tem root (ou acesso ao Docker) vê tudo. Para separar também os administradores, cada projeto precisaria de
uma VPS própria.
