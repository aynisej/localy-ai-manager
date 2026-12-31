#!/bin/zsh
set -euo pipefail
ROOT="/Volumes/LocalMediaAI/local-media-ai"
# Образ должен быть смонтирован. Если запускают уже изнутри тома, mount.sh всё равно безопасен.
if [ -x "/Volumes/1_8 T/LocalMediaAI.sparsebundle" ] || [ -d "/Volumes/1_8 T/LocalMediaAI.sparsebundle" ]; then
  :
fi
if [ ! -d "$ROOT" ]; then
  echo "Сначала смонтируйте образ: см. README.md" >&2
  exit 1
fi
# shellcheck disable=SC1091
source "$ROOT/env.sh"
cd "$ROOT"
echo "Откройте в браузере: http://127.0.0.1:7860"
exec python -m app.cli ui
