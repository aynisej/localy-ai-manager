#!/bin/zsh
set -euo pipefail
DISK="/Volumes/1_8 T"
BUNDLE="$DISK/LocalMediaAI.sparsebundle"
if [ ! -d "$DISK" ]; then
  echo "Подключите диск 1_8 T." >&2
  exit 1
fi
if [ ! -d "/Volumes/LocalMediaAI/local-media-ai" ]; then
  hdiutil attach -nobrowse -noverify "$BUNDLE"
fi
echo "Проект: /Volumes/LocalMediaAI/local-media-ai"
echo "Образ лежит на диске: $BUNDLE"
