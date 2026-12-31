#!/bin/zsh
set -euo pipefail
ROOT="/Volumes/LocalMediaAI/local-media-ai"
source "$ROOT/env.sh"
cd "$ROOT"

mkdir -p "$ROOT/samples" "$ROOT/output"

# Тестовое фото: цветные фигуры и крупный текст.
python - <<'PY'
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
p = Path("/Volumes/LocalMediaAI/local-media-ai/samples/test_photo.jpg")
img = Image.new("RGB", (640, 360), (30, 90, 180))
d = ImageDraw.Draw(img)
d.rectangle((40, 40, 220, 220), fill=(220, 50, 50))
d.ellipse((280, 80, 500, 300), fill=(240, 210, 40))
d.text((50, 250), "HELLO LOCAL AI", fill=(255, 255, 255))
img.save(p, quality=90)
print(p)
PY

# Короткий ролик со звуком: те же цвета + тон 440 Гц.
ffmpeg -y -f lavfi -i "color=c=blue:s=640x360:d=2" \
  -f lavfi -i "sine=frequency=440:duration=2" \
  -f lavfi -i "testsrc=size=640x360:rate=10:duration=2" \
  -filter_complex "[0:v][2:v]overlay=shortest=1" \
  -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest \
  "$ROOT/samples/test_video.mp4" >/dev/null 2>&1

echo "=== PHOTO DESCRIBE ==="
python -m app.cli describe "$ROOT/samples/test_photo.jpg"

echo "=== PHOTO ASK ==="
python -m app.cli ask "$ROOT/samples/test_photo.jpg" "Какие цвета и фигуры есть на картинке?"

echo "=== VIDEO ==="
python -m app.cli video "$ROOT/samples/test_video.mp4" --frames 2 --language en

echo "SMOKE_OK"
