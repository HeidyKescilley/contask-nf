#!/usr/bin/env bash
# Liga a publicação automática: a cada 2 minutos a VPS confere a main do GitHub e publica o commit novo.
# Desligar: systemctl disable --now contask-auto.timer
set -euo pipefail
source "$(dirname "$0")/comum.sh"
exigir_root

cat > /etc/systemd/system/contask-auto.service <<UNIT
[Unit]
Description=Contask NF: publica o commit novo da main
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash $CODIGO/deploy/auto_atualizar.sh
StandardOutput=append:/var/log/contask-auto.log
StandardError=append:/var/log/contask-auto.log
TimeoutStartSec=45min
UNIT

cat > /etc/systemd/system/contask-auto.timer <<UNIT
[Unit]
Description=Contask NF: confere a main do GitHub a cada 2 minutos

[Timer]
OnCalendar=*:0/2
RandomizedDelaySec=20

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable --now contask-auto.timer
echo "Publicação automática ligada. Registro: /var/log/contask-auto.log"
