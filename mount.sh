#!/bin/zsh
# Монтирует APFS-образ проекта с диска 1_8 T.
# Сам диск 1_8 T отформатирован в FAT32, поэтому рабочая среда лежит
# внутри LocalMediaAI.sparsebundle на этом же диске.
set -euo pipefail

DISK="/Volumes/1_8 T"
BUNDLE="$DISK/LocalMediaAI.sparsebundle"
VOL="/Volumes/LocalMediaAI"

if [ ! -d "$DISK" ]; then
  echo "Подключите диск 1_8 T и повторите запуск." >&2
  exit 1
fi

if [ ! -d "$BUNDLE" ]; then
  echo "Не найден образ проекта: $BUNDLE" >&2
  exit 1
fi

if [ ! -d "$VOL/local-media-ai" ]; then
  hdiutil attach -nobrowse -noverify "$BUNDLE" >/dev/null
fi

if [ ! -d "$VOL/local-media-ai" ]; then
  echo "Не удалось смонтировать $VOL" >&2
  exit 1
fi
