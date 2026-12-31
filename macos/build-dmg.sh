#!/bin/zsh
set -euo pipefail
ROOT="/Volumes/LocalMediaAI/local-media-ai"
VERSION="1.6.0"
APP="$ROOT/Local Media AI.app"
DIST="/Volumes/LocalMediaAI/dist"
DMG="$DIST/LocalMediaAI-$VERSION.dmg"
STAGE="$(mktemp -d /tmp/local-media-ai-dmg.XXXXXX)"

cleanup() {
  rm -rf "$STAGE"
}
trap cleanup EXIT

zsh "$ROOT/macos/build-app.sh"
mkdir -p "$DIST" "$STAGE"
cp -R "$APP" "$STAGE/Local Media AI.app"
ln -s /Applications "$STAGE/Applications"
cat > "$STAGE/Как открыть.txt" <<'EOF'
Local Media AI

Перетащите приложение в папку Applications или откройте его отсюда.
Нужен подключённый диск 1_8 T: модели и среда лежат в образе LocalMediaAI.sparsebundle.
Приложение само монтирует образ и открывает одно окно: Студия, Чат, Модели, Навыки.
EOF

hdiutil create -volname "Local Media AI" -srcfolder "$STAGE" -ov -format UDZO "$DMG"
cp "$DMG" "/Volumes/1_8 T/LocalMediaAI-$VERSION.dmg"
echo "DMG $DMG"
ls -lh "$DMG" "/Volumes/1_8 T/LocalMediaAI-$VERSION.dmg"
