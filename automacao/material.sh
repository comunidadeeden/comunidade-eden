#!/usr/bin/env bash
# O repositório é público: guia, exemplos, histórico e textos ficam criptografados em material.enc.
#   automacao/material.sh abrir    descriptografa
#   automacao/material.sh fechar   criptografa
set -euo pipefail
cd "$(dirname "$0")/.."
: "${AUDIO_MATERIAL_KEY:?falta AUDIO_MATERIAL_KEY}"
export AUDIO_MATERIAL_KEY
ssl() { openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -pass env:AUDIO_MATERIAL_KEY "$@"; }
case "${1:-}" in
  abrir) ssl -d -in material.enc | tar xzf - ;;
  fechar)
    mkdir -p saidas
    tar czf - --exclude='*.mp3' --exclude='.DS_Store' --exclude='._*' GUIA_DE_ESTILO.md historico.md temas.md exemplos saidas | ssl -salt -out material.enc.tmp
    mv material.enc.tmp material.enc ;;
  *) echo "use: abrir | fechar"; exit 1 ;;
esac
