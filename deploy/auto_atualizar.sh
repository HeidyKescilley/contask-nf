#!/usr/bin/env bash
# Publica sozinho quando a main do GitHub tem commit novo. Roda pelo timer do systemd (instalar_auto.sh).
# Um commit que falhou não é tentado de novo em laço: espera o próximo commit (ou rode atualizar.sh à mão).
set -euo pipefail
source "$(dirname "$0")/comum.sh"
exigir_root

ESTADO=/var/lib/contask-auto
mkdir -p "$ESTADO"
exec 9>"$ESTADO/trava"
flock -n 9 || exit 0   # já tem uma publicação rodando

git -C "$CODIGO" fetch -q origin main
atual="$(git -C "$CODIGO" rev-parse HEAD)"
novo="$(git -C "$CODIGO" rev-parse origin/main)"
[ "$atual" = "$novo" ] && exit 0
[ "$(cat "$ESTADO/falhou" 2>/dev/null)" = "$novo" ] && exit 0

echo "$(date -Is) publicando ${novo:0:7} (antes ${atual:0:7})"
if bash "$CODIGO/deploy/atualizar.sh"; then
  rm -f "$ESTADO/falhou"
  echo "$(date -Is) concluída ${novo:0:7}"
else
  echo "$novo" > "$ESTADO/falhou"
  echo "$(date -Is) FALHOU ${novo:0:7}: o sistema continua na versão anterior"
  exit 1
fi
