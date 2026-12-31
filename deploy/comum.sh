#!/usr/bin/env bash
# Caminhos e funções dos scripts do servidor. Não execute direto.
# Uma instância só atende todos os escritórios (cada um enxerga apenas os próprios dados).
set -euo pipefail

BASE=/opt/contask
CODIGO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DADOS="$BASE/dados"
BACKUPS="$BASE/backups"
SEGREDOS="$BASE/segredos"
CONF="$BASE/contask.conf"
IMAGEM=contask-nf
REDE=contask
CONTEINER=contask-app
MEMORIA=2g  # o modelo de transcrição do assistente usa cerca de 500 MB quando ouve um áudio
# Gerador oficial do DANFSe (Receita Federal), só na rede interna: sem porta aberta para fora
DANFSE_IMAGEM=contask-danfse
DANFSE_CONTEINER=contask-danfse

erro() { echo "ERRO: $*" >&2; exit 1; }

exigir_root() { [ "$(id -u)" -eq 0 ] || erro "rode como root (sudo)."; }

carregar_conf() {
  [ -f "$CONF" ] || erro "$CONF não existe. Rode primeiro o instalar_vps.sh."
  # shellcheck disable=SC1090
  source "$CONF"
}

# Endereço próprio do produto só da reforma: entra no ar sozinho quando o DNS dele aponta para este servidor.
# Antes disso não é publicado, para a borda não pedir certificado de um nome que não existe.
reforma_no_ar() {
  local ip
  ip="$(getent ahostsv4 "reforma.$DOMINIO_BASE" 2>/dev/null | awk 'NR==1 {print $1}')"
  [ -n "$ip" ] && [ "$ip" = "$(getent ahostsv4 "$SUBDOMINIO.$DOMINIO_BASE" 2>/dev/null | awk 'NR==1 {print $1}')" ]
}

# Variáveis do sistema: as de contask.conf (públicas) + a chave-mestra (segredos/chave.env, só root lê)
subir_app() {
  carregar_conf
  [ -f "$SEGREDOS/chave.env" ] || erro "$SEGREDOS/chave.env não existe."
  # Senha da caixa de e-mail do sistema (CONTASK_SMTP_SENHA): segredos/email.env, só root lê
  local segredo_email=()
  [ -f "$SEGREDOS/email.env" ] && segredo_email=(--env-file "$SEGREDOS/email.env")
  # Mensalidade pelo Asaas (CONTASK_ASAAS_CHAVE e CONTASK_ASAAS_WEBHOOK_TOKEN): segredos/asaas.env, só root lê
  [ -f "$SEGREDOS/asaas.env" ] && segredo_email+=(--env-file "$SEGREDOS/asaas.env")
  # Certidão (CND) automática pela FiscalAPI (CONTASK_FISCALAPI_CHAVE): segredos/fiscalapi.env, só root lê
  [ -f "$SEGREDOS/fiscalapi.env" ] && segredo_email+=(--env-file "$SEGREDOS/fiscalapi.env")
  # WhatsApp pela Evolution API (CONTASK_EVOLUTION_*): segredos/evolution.env, criado por deploy/evolution.sh
  [ -f "$SEGREDOS/evolution.env" ] && segredo_email+=(--env-file "$SEGREDOS/evolution.env")
  local hosts="$SUBDOMINIO.$DOMINIO_BASE" reforma_url=""
  if reforma_no_ar; then
    hosts="$hosts,reforma.$DOMINIO_BASE"
    reforma_url="https://reforma.$DOMINIO_BASE"
  fi
  docker rm -f "$CONTEINER" >/dev/null 2>&1 || true
  docker run -d --name "$CONTEINER" --restart unless-stopped --network "$REDE" --memory "$MEMORIA" \
    --env-file "$SEGREDOS/chave.env" "${segredo_email[@]}" \
    -e CONTASK_HOSTS="$hosts" \
    -e CONTASK_REFORMA_URL="$reforma_url" \
    -e CONTASK_SITE_URL="https://$DOMINIO_BASE" \
    -e CONTASK_APP_URL="https://$SUBDOMINIO.$DOMINIO_BASE" \
    -e CONTASK_CADASTRO="${CADASTRO:-fechado}" \
    -e CONTASK_EMISSOR_PRODUCAO="${EMISSOR_PRODUCAO:-false}" \
    -e CONTASK_NFE_PRODUCAO="${NFE_PRODUCAO:-false}" \
    -e CONTASK_LEIAUTE_PRODUCAO="${LEIAUTE_PRODUCAO:-nt004}" \
    -e CONTASK_LIMITE_XMLS_MES="${LIMITE_XMLS_MES:-0}" \
    -e CONTASK_DANFSE_URL="http://$DANFSE_CONTEINER:8080" \
    -e CONTASK_TESTE_COMPLETO="${TESTE_COMPLETO:-true}" \
    -e CONTASK_CADASTRO_TESTE_DIAS="${CADASTRO_TESTE_DIAS:-14}" \
    -e CONTASK_LEAD_TESTE_DIAS="${LEAD_TESTE_DIAS:-14}" \
    -e CONTASK_SMTP_HOST="${SMTP_HOST:-smtp.hostinger.com}" \
    -e CONTASK_SMTP_PORTA="${SMTP_PORTA:-465}" \
    -e CONTASK_EMAIL_REMETENTE="${EMAIL_REMETENTE:-notas@$DOMINIO_BASE}" \
    -e CONTASK_ASAAS_AMBIENTE="${ASAAS_AMBIENTE:-sandbox}" \
    -e CONTASK_BACKUPS_DIR=/backups \
    -v "$DADOS:/app/dados" -v "$BACKUPS:/backups" \
    --log-opt max-size=10m --log-opt max-file=5 \
    "$IMAGEM" >/dev/null
}

# Se o gerador da Receita cair, o sistema usa o gerador próprio (mesma NT 008) e segue no ar.
construir_danfse() {
  docker build -q -t "$DANFSE_IMAGEM" "$CODIGO/deploy/danfse" >/dev/null
}

subir_danfse() {
  docker rm -f "$DANFSE_CONTEINER" >/dev/null 2>&1 || true
  docker run -d --name "$DANFSE_CONTEINER" --restart unless-stopped --network "$REDE" --memory 256m     --read-only --cap-drop ALL --security-opt no-new-privileges     -e LOG_LEVEL=warn --log-opt max-size=10m --log-opt max-file=3     "$DANFSE_IMAGEM" >/dev/null
}

esperar_saude() {
  for _ in $(seq 1 90); do
    if docker exec "$CONTEINER" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/ping', timeout=2)" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  docker logs --tail 40 "$CONTEINER" >&2 || true
  erro "o sistema não respondeu depois de 90 segundos."
}

# Chamado com "bash": o git guarda os scripts sem permissão de execução
agendar_backup() {
  cat > /etc/cron.d/contask-backup <<EOF
30 3 * * * root bash $CODIGO/deploy/backup.sh >> /var/log/contask-backup.log 2>&1
EOF
  chmod 644 /etc/cron.d/contask-backup
}

contas() {
  docker exec -w /app/backend "$CONTEINER" python -m app.tools.usuarios "$@"
}

# A borda (Caddy compartilhado da VPS, /opt/borda) não pertence ao Contask: aqui só publicamos o nosso arquivo
# de sites nela. Se a configuração nova não validar, o arquivo anterior volta e nada é recarregado.
BORDA=/opt/borda
publicar_na_borda() {
  carregar_conf
  [ -f "$BORDA/borda.sh" ] || erro "$BORDA/borda.sh não existe. Instale a borda (deploy/borda/LEIA-ME.md)."
  local destino="$BORDA/sites/contask.caddy"
  [ -f "$destino" ] && cp "$destino" "$destino.anterior"
  sed -e "s/__DOMINIO_BASE__/$DOMINIO_BASE/g" -e "s/__SUBDOMINIO__/$SUBDOMINIO/g" "$CODIGO/deploy/contask.caddy" > "$destino.novo"
  if reforma_no_ar; then
    sed -e "s/__DOMINIO_BASE__/$DOMINIO_BASE/g" "$CODIGO/deploy/reforma.caddy" >> "$destino.novo"
  fi
  mv "$destino.novo" "$destino"
  if ! bash "$BORDA/borda.sh" recarregar; then
    [ -f "$destino.anterior" ] && mv "$destino.anterior" "$destino"
    erro "a configuração do Contask na borda não validou; a anterior foi mantida."
  fi
  rm -f "$destino.anterior"
}
