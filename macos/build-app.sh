#!/bin/zsh
set -euo pipefail
ROOT="/Volumes/LocalMediaAI/local-media-ai"
APP="/Volumes/LocalMediaAI/local-media-ai/Local Media AI.app"
SRC="$ROOT/macos/LocalMediaAI.swift"
SHELL_SRC="$ROOT/macos/ShellUI.swift"
PLIST="$ROOT/macos/Info.plist"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$PLIST" "$APP/Contents/Info.plist"
swiftc -O -o "$APP/Contents/MacOS/LocalMediaAI" \
  "$ROOT/macos/main.swift" "$SRC" "$SHELL_SRC" \
  -framework Cocoa -framework WebKit
chmod +x "$APP/Contents/MacOS/LocalMediaAI"
codesign -s - --force --deep "$APP"
echo "Built $APP"
