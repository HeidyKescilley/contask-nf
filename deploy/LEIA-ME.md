# Contask NF na internet (Hostinger KVM 2)

Uma instância só atende todos os escritórios. Cada escritório vê só os próprios dados, e o escritório vem do login.

```
Internet ──443──> borda-caddy (HTTPS automático) ─┬─> site de vendas   https://<dominio>  (o www redireciona)
                                                  └─> contask-app      https://app.<dominio>
```

A VPS também recebe outros projetos (Contouch). Por isso o Caddy é uma **borda** compartilhada em `/opt/borda`, que
não pertence ao Contask: o Contask só publica `deploy/contask.caddy` nela (o `atualizar.sh` faz isso) e fica na própria
rede Docker (`contask`). Regras de isolamento e como outro projeto entra: `deploy/borda/LEIA-ME.md`.

- **Contas e teste grátis:** o teste vem do formulário do site (`/teste-gratis/`; o endereço antigo `/30-dias-gratis/` redireciona). Cada pedido vira um lead (painel **Leads**, só para administradores), a conta de teste é criada na hora com `LEAD_TESTE_DIAS` dias (padrão 14 desde 25/12/2026; os testes já abertos mantêm a data) e tudo liberado (`TESTE_COMPLETO=true`), e o acesso vai por e-mail com senha provisória. No fim do teste o acesso trava até o escritório virar "ativo" no **painel de Administração**. O Caddy repassa só `/api/publico/*` do domínio do site para o sistema; no máximo 3 pedidos por IP por hora. O cadastro pela tela (`/cadastrar`) fica fechado (`CADASTRO=fechado`); com `CADASTRO=aberto` ele também cria contas de teste (`CADASTRO_TESTE_DIAS`). A administração é um ambiente separado do sistema, em `https://app.<dominio>/admin`, com login próprio (sessão de 12 horas, cookie `contask_admin`): a sessão do sistema não abre a administração, e vice-versa. Só entra quem é administrador do sistema. Esse papel vem do servidor (`contask.sh usuario admin <email>`, SSH só com chave: Heidy e Vit) ou de **Administração > Administradores**, que cria usuários só da administração: sem escritório, trocam a senha inicial no primeiro acesso e nunca entram no sistema.
- **E-mail do sistema:** caixa `notas@<domínio>` da Hostinger (`smtp.hostinger.com`, porta 465, SSL; troque em `contask.conf` com `SMTP_HOST`, `SMTP_PORTA` e `EMAIL_REMETENTE`). A senha da caixa fica só em `segredos/email.env` (`CONTASK_SMTP_SENHA=...`, dono root, permissão 600) e entra no sistema na reinicialização. Sem ela, as contas são criadas, mas o acesso não sai: o painel Leads avisa e permite reenviar depois. A mesma caixa envia as NFS-e por e-mail (DANFSe em PDF + XML): pelo botão **Enviar por e-mail** de qualquer nota e, na nota recorrente, assim que ela é autorizada. Limites: 5 destinatários por envio e 200 envios por escritório em 24 horas. A mesma caixa faz o **envio mensal dos XMLs** (Desenvolvedor > Envio mensal): no dia 1º, a partir das 7h, um ZIP com as NFS-e de produção do mês anterior de cada empresa que ligou o envio.
- **API pública:** `https://<SUBDOMINIO>.<DOMINIO_BASE>/api/v1`, com chave de API (`Authorization: Bearer cnf_prod_...` ou `cnf_test_...`), criada pelo cliente em Desenvolvedor > Chaves de API. Só o hash da chave fica no banco. Documentação pública em `/desenvolvedores` (e `/api/v1/openapi.json`). Limite de 120 chamadas por minuto por chave; o registro das chamadas fica 30 dias.
- **Mensalidade pelo Asaas (Plano e pagamento):** a chave da API e o token do webhook ficam só em `segredos/asaas.env` (dono root, permissão 600), com as linhas `CONTASK_ASAAS_CHAVE=...` e `CONTASK_ASAAS_WEBHOOK_TOKEN=...`. O ambiente vem de `ASAAS_AMBIENTE` no `contask.conf`: `sandbox` (padrão, cobranças de teste) ou `producao`. Depois de mudar, `bash contask.sh reiniciar`. No painel do Asaas, crie o webhook para `https://app.<domínio>/api/publico/asaas` com o mesmo token (32 a 255 caracteres, sem espaços), com os eventos de cobrança e de assinatura. Sem a chave, a tela Plano e pagamento mostra o WhatsApp e o fim do teste continua fechando o acesso como antes. Com a chave, quem tem o teste vencido ou a mensalidade em aberto (mais de `CONTASK_PAGAMENTO_TOLERANCIA_DIAS`, padrão 5 dias) entra e vê só a tela de pagamento; contas com mensalidade controlada à mão na administração não travam sozinhas.
- **Emissor de NFS-e:** a produção está ligada no servidor (`EMISSOR_PRODUCAO=true` no `contask.conf`, desde 11/11/2026). Desde 12/11/2026, toda empresa começa em produção (inclusive no teste grátis), e o escritório pode passar uma empresa para a homologação no Ambiente de emissão. Para desligar para todos: `EMISSOR_PRODUCAO=false` e `bash contask.sh reiniciar`.
- **Leiaute da DPS em produção:** NT 004 até a Sefin trocar para a NT 009 (anunciada para depois de 30/11/2026). Quando a produção recusar o XML por esquema (E1235), o sistema troca sozinho e grava o leiaute em `/opt/contask/dados/leiaute_producao.txt`. Para forçar: escreva `nt004` ou `nt009` nesse arquivo (vale na hora) ou use `LEIAUTE_PRODUCAO` no `contask.conf` e `bash contask.sh reiniciar`.

## 1. Contratar

| Item | Escolha | Custo |
|---|---|---|
| VPS | Hostinger **KVM 2**, plano mensal, datacenter **Brasil (São Paulo)**, sistema **Ubuntu 24.04** | conforme a Hostinger |
| Domínio | o que já foi comprado | — |
| DNS | Cloudflare, plano grátis | grátis |
| Backup externo | Cloudflare R2 (até 10 GB grátis) | grátis no início |

Na compra, a Hostinger pede uma senha de root e, opcionalmente, uma **chave SSH**. Cadastre a chave (passo 2). Se não der na compra, cadastre depois no painel em VPS > Configurações > Chaves SSH.

**Por que no Brasil:** serviços do governo podem bloquear IPs do exterior. O teste do passo 6 confirma se o ADN aceita o IP da VPS.

## 2. Chaves SSH (Heidy e Vit, uma vez cada)

No PowerShell de cada um:

```powershell
ssh-keygen -t ed25519 -C "heidy-contask"
Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub
```

Copie a linha que começa com `ssh-ed25519` e cole no painel da Hostinger (ou em `/root/.ssh/authorized_keys` na VPS, uma linha por pessoa). A chave privada (`id_ed25519`, sem `.pub`) nunca sai do computador de cada um.

Para entrar: `ssh root@<IP da VPS>`.

## 3. DNS (Registro.br)

No Registro.br, em **DNS**, escolha **Utilizar DNS do Registro.br** e, no **Modo avançado** da zona, crie:
- `A      contasknf.com.br       <IP da VPS>` (site de vendas)
- `CNAME  www.contasknf.com.br   contasknf.com.br` (redireciona para o site)
- `A      app.contasknf.com.br   <IP da VPS>` (o sistema)

Se o DNS estiver na Cloudflare, use os mesmos registros com a nuvem **cinza** ("DNS only"), para o próprio Caddy emitir o HTTPS.

## 4. Instalar (uma vez)

O repositório é privado. Na VPS, gere uma chave só de leitura e cadastre no GitHub em *Settings > Deploy keys* do repositório (sem marcar "Allow write access"):

```bash
ssh-keygen -t ed25519 -f /root/.ssh/github_contask -N "" -C "vps-contask"
cat /root/.ssh/github_contask.pub
printf "Host github.com\n  IdentityFile /root/.ssh/github_contask\n" >> /root/.ssh/config
```

Depois:

```bash
apt-get update && apt-get install -y git
git clone git@github.com:HeidyKescilley/contask-nf.git /opt/contask/codigo
bash /opt/contask/codigo/deploy/instalar_vps.sh <seu-dominio> <seu-email>
```

O script:
- instala Docker, firewall (só 22, 80 e 443), fail2ban, swap de 2 GB e atualizações automáticas de segurança;
- desliga o login por senha no SSH, se já houver chave cadastrada;
- gera a chave-mestra em `/opt/contask/segredos/chave.env` (só root lê);
- gera a imagem, sobe o sistema, instala a borda (se ainda não existir) com os sites do Contask e agenda o backup diário.

**Guarde a chave-mestra** no gerenciador de senhas: `cat /opt/contask/segredos/chave.env`. Sem ela, os certificados salvos não abrem.

## 5. Primeiro escritório (o seu) e o painel de administração

```bash
cd /opt/contask/codigo/deploy
bash contask.sh escritorio novo "CONTELB" seu@email.com "Seu Nome"
bash contask.sh usuario admin seu@email.com
```

A senha inicial aparece **uma única vez**. Entre em `https://app.<dominio>` e troque a senha. A administração fica em `https://app.<dominio>/admin` (login separado, com o mesmo e-mail e senha): é lá que você cria os escritórios e usuários do teste. No sistema, o seu escritório aparece como o de qualquer cliente. Para quem só administra (ex.: o Vit), use **Administração > Administradores > Novo administrador**.

## 6. Teste do ADN e da Sefin a partir da VPS (antes de chamar os escritórios)

1. Cadastre a contabilidade com o certificado e uma empresa.
2. Confira na Central de Buscas que as notas chegam do ADN.
3. No emissor, emita uma nota na homologação.

Se o ADN ou a Sefin recusarem a conexão vinda da VPS, pare aqui.

## 7. Escritórios do teste

Para cada escritório: **Administração > Nova conta**, tipo Contador (ou `bash contask.sh escritorio novo "Contábil Silva" ana@silva.com "Ana Silva"`).

Para uma empresa que só quer emitir as próprias notas: **Administração > Nova conta**, tipo Empresa (ou `bash contask.sh empresa nova "Clínica X" bia@clinicax.com "Bia"`). A conta tem um CNPJ só.

Envie o endereço `https://app.<dominio>`, o e-mail e a senha inicial por um canal privado (WhatsApp direto, nunca em grupo). Antes, combine com o escritório um termo simples de teste: os certificados A1 dos clientes dele ficam guardados (cifrados) no servidor.

## 8. Dia a dia

**Pela Administração** (`/admin`, login separado do sistema):

| Tarefa | Onde |
|---|---|
| Novo escritório e primeiro usuário | **Novo escritório**: situação (Ativo ou Em teste até uma data), mensalidade e dia do vencimento |
| Mais usuários, nova senha, desativar uma pessoa | No cartão do escritório |
| Registrar pagamento | **Pagamento**: o próximo vencimento passa para o mês seguinte |
| Suspender por falta de pagamento | **Suspender**: ninguém do escritório entra e as buscas e notas recorrentes param. **Reativar** devolve tudo como estava |
| Mudar limite de XMLs, mensalidade ou teste | **Plano** |
| Ver o que mudou e os pagamentos | **Histórico** |

O painel destaca quem está em atraso, mas a suspensão é sempre manual. Um teste com data vencida bloqueia o acesso sozinho. O escritório de um administrador do sistema não pode ser suspenso.

**Pelo servidor**, sempre em `cd /opt/contask/codigo/deploy`:

| Tarefa | Comando |
|---|---|
| Novo escritório | `bash contask.sh escritorio novo "<nome>" <email> "<pessoa>"` |
| Nova conta de empresa | `bash contask.sh empresa nova "<nome>" <email> "<pessoa>"` |
| Listar escritórios (com id) | `bash contask.sh escritorio lista` |
| Mais um usuário num escritório | `bash contask.sh usuario novo <email> "<nome>" <id do escritório>` |
| Listar usuários | `bash contask.sh usuario lista` |
| Esqueceu a senha | `bash contask.sh usuario senha <email>` |
| Bloquear / desbloquear acesso | `bash contask.sh usuario desativar <email>` / `reativar <email>` |
| Estado, memória e disco | `bash contask.sh estado` |
| Log | `bash contask.sh logs 200` |
| Publicar nova versão | `bash atualizar.sh` (faz backup antes) |
| Publicação automática | ligada desde 31/12/2026: a cada 2 minutos `auto_atualizar.sh` (timer `contask-auto`) publica o commit novo da main. Registro em `/var/log/contask-auto.log`; commit que falhou não é tentado de novo até vir outro. Instalar: `bash instalar_auto.sh`; desligar: `systemctl disable --now contask-auto.timer` |
| Backup agora | `bash backup.sh` |

Configurações em `/opt/contask/contask.conf` (cadastro, emissão em produção, limite de XMLs, destino do backup). Depois de mudar, rode `bash contask.sh reiniciar`.

## 9. Backup

- **Diário às 03:30** e antes de cada atualização, em `/opt/contask/backups/`: todos os dos 2 últimos dias e 1 por dia até 14 dias. Cada arquivo é conferido antes de valer, e os administradores recebem um e-mail se passar mais de 27 horas sem backup novo ou se a cópia externa falhar. Inclui banco, XMLs e certificados **cifrados**.
- **Cópia fora da VPS (recomendado):** crie um bucket no Cloudflare R2, rode `rclone config` (tipo S3, provedor Cloudflare) e preencha `RCLONE_DESTINO=r2:<bucket>` no `contask.conf`.
- **A chave-mestra não vai no backup**, de propósito: um backup vazado não abre os certificados.

**Restaurar:**
1. `bash contask.sh parar`
2. Extraia a pasta `dados` do ZIP sobre `/opt/contask/dados` e rode `chown -R 1000:1000 /opt/contask/dados`.
3. `bash contask.sh iniciar`

## 10. Desenvolver e publicar

1. Desenvolva e teste no PC, como hoje (`iniciar.bat` ou `npm run dev` + uvicorn). O banco do PC e o do servidor são separados.
2. `git push` para a `main` no GitHub.
3. No servidor: `cd /opt/contask/codigo/deploy && bash atualizar.sh`. Ele faz backup, gera a imagem nova, aplica as migrações e reinicia, com alguns segundos fora do ar. Publique fora do horário de pico.

## 11. Monitoramento

No UptimeRobot (grátis), crie um monitor HTTP para `https://app.<dominio>/api/ping`. Ele avisa por e-mail se o sistema sair do ar.

## 12. Acessos do site e Google Analytics

- **Contagem própria (sempre ligada):** `site/medicao.js` registra cada página vista em `/api/publico/visita`, sem cookie e sem guardar IP (o visitante vira um resumo de IP + navegador + dia). O painel fica em Administração > **Acessos do site**: pessoas por dia, canais, páginas e quantas viraram lead.
- **Canal** = `utm_source` do link. Use um link por canal, por exemplo `https://contasknf.com.br/black-friday/?utm_source=linkedin&utm_campaign=bf26`. Sem UTM, vale o site de onde a pessoa veio (google, instagram...) ou "direto".
- **Google Analytics 4:** crie a propriedade em analytics.google.com (fluxo da Web para `https://contasknf.com.br`), copie o ID `G-XXXXXXXXXX` para `GA_ID` em `site/medicao.js` e publique. O GA só carrega depois que a pessoa aceita o aviso de cookies (LGPD). Eventos enviados: `generate_lead` (formulários), `ver_planos` (aba Contador/Empresa), `clique_plano`, `clique_cta` e `contato_whatsapp`. Os cliques também têm contagem própria, sem cookie (`/api/publico/evento`), em **Acessos do site > Cliques no site**. No GA, marque `generate_lead` como evento-chave para ver a conversão por canal.

## Segurança: o que já está ligado

- Login obrigatório:
  - senha com scrypt;
  - cookie HttpOnly, Secure e SameSite=Strict;
  - bloqueio temporário após tentativas erradas;
  - troca de senha obrigatória no primeiro acesso.
- Sem cadastro pela tela; contas só pelo `contask.sh`.
- SSH só com chave, fail2ban e firewall.
- Somente HTTPS (HSTS). O sistema recusa endereços (Host) e origens que não sejam o próprio domínio.
- O contêiner roda sem root, com limite de memória, e a porta do sistema não fica exposta: só o Caddy acessa.
- Certificados cifrados com a chave-mestra, que fica fora da imagem e fora do backup.
- No ADN, o sistema só faz chamadas de leitura. No emissor, toda empresa começa em produção, e a homologação é escolhida empresa por empresa.

## WhatsApp (Evolution API)

Os avisos das notas recorrentes podem sair pelo WhatsApp. A Evolution API do Contask roda em contêineres próprios
(`contask-evolution` e `contask-evolution-db`), só na rede interna, separada de qualquer outro projeto do servidor.

```
sudo bash /opt/contask/codigo/deploy/evolution.sh instalar   # uma vez
sudo bash /opt/contask/codigo/deploy/evolution.sh conectar   # QR Code e como ligar o envio
sudo bash /opt/contask/codigo/deploy/evolution.sh situacao
```

Enquanto `CONTASK_EVOLUTION_INSTANCIA` estiver vazio em `segredos/evolution.env`, o campo WhatsApp aparece como
"em breve" e nada é enviado.
