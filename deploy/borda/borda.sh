#!/usr/bin/env bash
# Borda da VPS (Caddy compartilhado). Fica em /opt/borda e não depende de nenhum projeto.
#   bash /opt/borda/borda.sh subir       # (re)cria o contêiner com as redes e pastas de borda.conf
#   bash /opt/borda/borda.sh recarregar  # valida e recarrega a configuração, sem derrubar nada
#   bash /opt/borda/borda.sh validar     # só confere a configuração
#
# borda.conf:
#   ACME_EMAIL=...                      e-mail do Let's Encrypt
#   REDES="contask contouch"            uma rede Docker por projeto (a borda entra em todas; os projetos, só na sua)
#   ESTATICOS="/opt/contask/codigo/site:/srv/contask/site"   pastas servidas direto pelo Caddy (somente leitura)
set -euo pipefail
BORDA=/opt/borda
CONTEINER=borda-caddy
IMAGEM=caddy:2.10
[ "$(id -u)" -eq 0 ] || { echo "rode como root" >&2; exit 1; }
# shellcheck disable=SC1091
source "$BORDA/borda.conf"

montagens() {
  local m=(-v "$BORDA/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$BORDA/sites:/etc/caddy/sites:ro")
  for e in ${ESTATICOS:-}; do m+=(-v "$e:ro"); done
  printf '%s\n' "${m[@]}"
}

validar() {
  mapfile -t m < <(montagens)
  docker run --rm -e ACME_EMAIL="$ACME_EMAIL" "${m[@]}" "$IMAGEM" \
    caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1 \
    || { docker run --rm -e ACME_EMAIL="$ACME_EMAIL" "${m[@]}" "$IMAGEM" \
           caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile 2>&1 | tail -5; return 1; }
}

case "${1:-}" in
  validar) validar && echo "Configuração válida." ;;
  recarregar)
    validar
    docker exec "$CONTEINER" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile ;;
  subir)
    mkdir -p "$BORDA/sites" "$BORDA/data" "$BORDA/config"
    for r in $REDES; do docker network inspect "$r" >/dev/null 2>&1 || docker network create "$r" >/dev/null; done
    validar
    mapfile -t m < <(montagens)
    docker rm -f "$CONTEINER" >/dev/null 2>&1 || true
    set -- $REDES
    docker run -d --name "$CONTEINER" --restart unless-stopped --network "$1" --memory 256m \
      -p 80:80 -p 443:443 -p 443:443/udp -e ACME_EMAIL="$ACME_EMAIL" \
      "${m[@]}" -v "$BORDA/data:/data" -v "$BORDA/config:/config" \
      --log-opt max-size=10m --log-opt max-file=3 "$IMAGEM" >/dev/null
    shift
    for r in "$@"; do docker network connect "$r" "$CONTEINER"; done
    echo "Borda no ar nas redes: $REDES" ;;
  *) sed -n 2,12p "$0"; exit 1 ;;
esac
