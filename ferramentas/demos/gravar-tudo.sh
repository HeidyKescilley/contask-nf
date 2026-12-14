#!/usr/bin/env bash
# Grava todas as demonstrações: uma instância nova por tamanho, porque as cenas mudam os dados (captura ligada, mês concluído).
cd "$(dirname "$0")" || exit 1
export DEMOS_PORTA="${DEMOS_PORTA:-8798}"; export DEMOS_URL="http://127.0.0.1:$DEMOS_PORTA"
for tamanho in ${TAMANHOS:-computador celular}; do
  ../../.venv/Scripts/python instancia.py </dev/null >"${TMPDIR:-/tmp}/demos-$tamanho.log" 2>&1 & instancia=$!
  for _ in $(seq 60); do curl -sf -o /dev/null "$DEMOS_URL/demo/ids" && break; sleep 1; done
  node gravar.mjs "$@" --so=$tamanho </dev/null
  kill $instancia; wait $instancia 2>/dev/null; sleep 2
done
