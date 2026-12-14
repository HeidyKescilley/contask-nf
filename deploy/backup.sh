#!/usr/bin/env bash
# Backup diário (cron às 03:30, instalado pelo instalar_vps.sh) e antes de cada atualização.
# - Cópia consistente do banco + XMLs + certificados cifrados de todos os escritórios.
# - Na VPS: todos os dos 2 últimos dias e 1 por dia até 14 dias; e, se RCLONE_DESTINO estiver definido, copia para fora dela.
# - A chave-mestra (segredos/chave.env) NÃO entra: um backup vazado não abre os certificados.
set -euo pipefail
source "$(dirname "$0")/comum.sh"
exigir_root
carregar_conf

if [ "$(docker inspect -f '{{.State.Running}}' "$CONTEINER" 2>/dev/null || echo false)" != "true" ]; then
  erro "$(date '+%F %T') o sistema está parado: sem backup."
fi
# Na atualização, o contêiner ainda roda a versão anterior, que pode não conhecer a limpeza (--podar)
opcoes=(--destino /backups)
ajuda="$(docker exec -w /app/backend "$CONTEINER" python -m app.tools.backup --help)"
if [[ "$ajuda" == *--podar* ]]; then opcoes+=(--podar); fi
docker exec -w /app/backend "$CONTEINER" python -m app.tools.backup "${opcoes[@]}"
echo "$(date '+%F %T') backup: ok"

# O sistema avisa os administradores por e-mail se faltar backup ou se a cópia externa falhar (app/jobs/alertas.py)
if [ -n "${RCLONE_DESTINO:-}" ]; then
  if rclone copy "$BACKUPS" "$RCLONE_DESTINO" --include 'contask_backup_*.zip' --max-age 26h --transfers 2; then
    rm -f "$BACKUPS/copia_externa.erro"
    echo "$(date '+%F %T') cópia externa: ok"
    rclone delete "$RCLONE_DESTINO" --include 'contask_backup_*.zip' --min-age 15d || true
  else
    date '+%F %T' > "$BACKUPS/copia_externa.erro"
    erro "$(date '+%F %T') a cópia externa falhou."
  fi
fi
