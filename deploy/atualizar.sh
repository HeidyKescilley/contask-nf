#!/usr/bin/env bash
# Publica uma nova versão: baixa o código, faz backup, gera a imagem e reinicia o sistema.
# As migrações do banco rodam sozinhas na abertura; as buscas continuam do NSU salvo.
set -euo pipefail
source "$(dirname "$0")/comum.sh"
exigir_root

echo "==> Código"
if [ "${1:-}" != "--depois-do-pull" ]; then
  git -C "$CODIGO" pull --ff-only
  # Roda de novo com os scripts recém-baixados (este processo já leu as versões antigas)
  exec bash "$CODIGO/deploy/atualizar.sh" --depois-do-pull
fi

echo "==> Backup antes de atualizar"
agendar_backup
bash "$CODIGO/deploy/backup.sh"

echo "==> Imagem"
# Modelo de transcrição: reaproveita o da imagem em uso (o build não depende do Hugging Face; ver modelos/LEIA-ME.md)
if [ ! -d "$CODIGO/modelos/whisper" ] && docker image inspect "$IMAGEM" >/dev/null 2>&1; then
  tmp_modelo="$(docker create "$IMAGEM")"
  docker cp "$tmp_modelo:/app/modelos/whisper" "$CODIGO/modelos/whisper" || rm -rf "$CODIGO/modelos/whisper"
  docker rm "$tmp_modelo" >/dev/null
fi
docker build -t "$IMAGEM" "$CODIGO"
construir_danfse

echo "==> Reiniciando (alguns segundos fora do ar)"
subir_danfse
subir_app
esperar_saude
docker image prune -f >/dev/null

# O site de vendas é lido direto da pasta site/; só os sites do Contask na borda são republicados
publicar_na_borda
echo "Atualização concluída: $(git -C "$CODIGO" log --oneline -1)"
