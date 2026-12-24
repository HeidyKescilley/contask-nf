#!/usr/bin/env bash
# WhatsApp do Contask NF pela Evolution API (avisos das notas recorrentes).
#
#   sudo bash deploy/evolution.sh instalar   # sobe a Evolution API e o banco dela (só na rede interna)
#   sudo bash deploy/evolution.sh conectar   # mostra como ler o QR Code e ligar o envio no sistema
#   sudo bash deploy/evolution.sh situacao   # contêineres e instância
#
# Instância própria do Contask, separada de qualquer outro projeto do servidor: contêineres, banco e chave próprios.
# Nenhuma porta fica aberta para a internet: o painel (manager) só abre em 127.0.0.1:8085, por túnel SSH.
# Segredos só em segredos/ (root): evolution-servico.env (da Evolution) e evolution.env (o que o sistema lê).
source "$(dirname "$0")/comum.sh"

EVO_IMAGEM=evoapicloud/evolution-api:v2.3.7
EVO_CONTEINER=contask-evolution
EVO_DB_IMAGEM=postgres:17-alpine
EVO_DB_CONTEINER=contask-evolution-db
EVO_DIR="$BASE/evolution"
EVO_INSTANCIA=contask
EVO_PORTA_LOCAL=8085

aleatorio() { openssl rand -hex 20; }

segredos() {
  umask 077
  mkdir -p "$SEGREDOS"
  if [ ! -f "$SEGREDOS/evolution-servico.env" ]; then
    local chave senha_db
    chave="$(aleatorio)"; senha_db="$(aleatorio)"
    cat > "$SEGREDOS/evolution-servico.env" <<CONF
AUTHENTICATION_API_KEY=$chave
POSTGRES_PASSWORD=$senha_db
DATABASE_CONNECTION_URI=postgresql://evolution:$senha_db@$EVO_DB_CONTEINER:5432/evolution?schema=public
CONF
    # O sistema só começa a enviar quando CONTASK_EVOLUTION_INSTANCIA for preenchida (depois do QR Code)
    cat > "$SEGREDOS/evolution.env" <<CONF
CONTASK_EVOLUTION_URL=http://$EVO_CONTEINER:8080
CONTASK_EVOLUTION_CHAVE=$chave
CONTASK_EVOLUTION_INSTANCIA=
CONF
  fi
  # Mensagens recebidas (atendimento da Luiza): a Evolution chama o sistema pela rede interna
  grep -q '^CONTASK_EVOLUTION_WEBHOOK_URL=' "$SEGREDOS/evolution.env" \
    || echo "CONTASK_EVOLUTION_WEBHOOK_URL=http://contask-app:8765/api/publico/whatsapp" >> "$SEGREDOS/evolution.env"
  chmod 600 "$SEGREDOS"/evolution*.env
}

instalar() {
  exigir_root
  segredos
  mkdir -p "$EVO_DIR/db" "$EVO_DIR/instancias"
  docker network inspect "$REDE" >/dev/null 2>&1 || docker network create "$REDE" >/dev/null
  docker pull -q "$EVO_DB_IMAGEM" >/dev/null
  docker pull -q "$EVO_IMAGEM" >/dev/null
  docker rm -f "$EVO_DB_CONTEINER" >/dev/null 2>&1 || true
  docker run -d --name "$EVO_DB_CONTEINER" --restart unless-stopped --network "$REDE" --memory 256m \
    -e POSTGRES_USER=evolution -e POSTGRES_DB=evolution --env-file "$SEGREDOS/evolution-servico.env" \
    -v "$EVO_DIR/db:/var/lib/postgresql/data" --log-opt max-size=10m --log-opt max-file=3 \
    "$EVO_DB_IMAGEM" >/dev/null
  for _ in $(seq 1 30); do
    docker exec "$EVO_DB_CONTEINER" pg_isready -U evolution >/dev/null 2>&1 && break
    sleep 2
  done
  docker rm -f "$EVO_CONTEINER" >/dev/null 2>&1 || true
  docker run -d --name "$EVO_CONTEINER" --restart unless-stopped --network "$REDE" --memory 768m \
    -p "127.0.0.1:$EVO_PORTA_LOCAL:8080" \
    --env-file "$SEGREDOS/evolution-servico.env" \
    -e SERVER_TYPE=http -e SERVER_PORT=8080 -e SERVER_URL="http://127.0.0.1:$EVO_PORTA_LOCAL" \
    -e DATABASE_PROVIDER=postgresql -e DATABASE_CONNECTION_CLIENT_NAME=contask \
    -e DATABASE_SAVE_DATA_INSTANCE=true -e DATABASE_SAVE_DATA_NEW_MESSAGE=true -e DATABASE_SAVE_MESSAGE_UPDATE=false \
    -e DATABASE_SAVE_DATA_CONTACTS=true -e DATABASE_SAVE_DATA_CHATS=true -e DATABASE_SAVE_DATA_LABELS=false \
    -e DATABASE_SAVE_DATA_HISTORIC=true \
    -e CACHE_REDIS_ENABLED=false -e CACHE_LOCAL_ENABLED=true \
    -e CONFIG_SESSION_PHONE_CLIENT="Contask NF" -e CONFIG_SESSION_PHONE_NAME=Chrome \
    -e DEL_INSTANCE=false -e TELEMETRY_ENABLED=false -e LANGUAGE=pt-BR -e TZ=America/Sao_Paulo \
    -v "$EVO_DIR/instancias:/evolution/instances" --log-opt max-size=10m --log-opt max-file=3 \
    "$EVO_IMAGEM" >/dev/null
  echo "Evolution API no ar (rede interna $REDE; painel só em 127.0.0.1:$EVO_PORTA_LOCAL)."
  echo "Próximo passo: sudo bash deploy/evolution.sh conectar"
}

conectar() {
  exigir_root
  # shellcheck disable=SC1091
  source "$SEGREDOS/evolution-servico.env"
  local url="http://127.0.0.1:$EVO_PORTA_LOCAL"
  # Cria a instância (se ainda não existe); a chave não vai para a linha de comando de ninguém além do root
  curl -s -o /dev/null -X POST "$url/instance/create" -H "apikey: $AUTHENTICATION_API_KEY" -H "Content-Type: application/json" \
    -d "{\"instanceName\":\"$EVO_INSTANCIA\",\"integration\":\"WHATSAPP-BAILEYS\",\"qrcode\":true}" || true
  cat <<TXT
1) No seu computador, abra o túnel:   ssh -L $EVO_PORTA_LOCAL:127.0.0.1:$EVO_PORTA_LOCAL root@<servidor>
2) Abra http://127.0.0.1:$EVO_PORTA_LOCAL/manager , entre com a chave de segredos/evolution-servico.env
   (AUTHENTICATION_API_KEY), abra a instância "$EVO_INSTANCIA" e leia o QR Code com o WhatsApp do número que vai enviar.
3) Conectado, ligue o envio no sistema:
     sed -i 's/^CONTASK_EVOLUTION_INSTANCIA=.*/CONTASK_EVOLUTION_INSTANCIA=$EVO_INSTANCIA/' $SEGREDOS/evolution.env
     bash $CODIGO/deploy/atualizar.sh
TXT
}

situacao() {
  docker ps -a --filter "name=contask-evolution" --format '{{.Names}}  {{.Status}}'
  # shellcheck disable=SC1091
  source "$SEGREDOS/evolution-servico.env" 2>/dev/null || exit 0
  curl -s "http://127.0.0.1:$EVO_PORTA_LOCAL/instance/connectionState/$EVO_INSTANCIA" -H "apikey: $AUTHENTICATION_API_KEY"; echo
}

case "${1:-}" in
  instalar) instalar ;;
  conectar) conectar ;;
  situacao) situacao ;;
  *) echo "Uso: $0 instalar|conectar|situacao"; exit 1 ;;
esac
