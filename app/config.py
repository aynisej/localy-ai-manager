from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("LOCAL_MEDIA_AI_ROOT", "/Volumes/LocalMediaAI/local-media-ai")).resolve()
DISK = Path(os.environ.get("LOCAL_MEDIA_AI_DISK", "/Volumes/1_8 T"))

CACHE = ROOT / "cache"
OUTPUT = ROOT / "output"
SAMPLES = ROOT / "samples"
STATIC = ROOT / "static"
WORKSPACE = ROOT / "agent_workspace"

# Uncensored 4-bit Qwen2.5-VL 3B: около 2.3 ГБ весов, та же архитектура, что уже
# тянет этот Mac с 8 ГБ памяти. Прежняя Instruct-модель остаётся запасной.
VISION_MODEL = os.environ.get(
    "VISION_MODEL", "mlx-community/Qwen2.5-VL-3B-Instruct-abliterated-4bit"
)
VISION_FALLBACK = os.environ.get(
    "VISION_FALLBACK", "mlx-community/Qwen2.5-VL-3B-Instruct-4bit"
)
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "mlx-community/whisper-base-mlx")

# Uncensored текстовая модель для чата и помощи с промптами.
# 8B 4-bit ~4.3 ГБ — самый большой размер, который этот Mac с 8 ГБ реально тянет.
# Грузится отдельно от зрения и Stable Diffusion. 14B/32B сюда не ставим.
TEXT_MODEL = os.environ.get(
    "TEXT_MODEL", "mlx-community/Josiefied-Qwen3-8B-abliterated-v1-4bit"
)
TEXT_FALLBACK = os.environ.get(
    "TEXT_FALLBACK", "mlx-community/Josiefied-Qwen2.5-3B-Instruct-abliterated-v1-4-bit"
)
TEXT_FALLBACK_SMALL = os.environ.get(
    "TEXT_FALLBACK_SMALL",
    "mlx-community/Josiefied-Qwen2.5-1.5B-Instruct-abliterated-v1-4bit",
)
TEXT_MAX_TOKENS = int(os.environ.get("TEXT_MAX_TOKENS", "420"))

# SD 1.5 без safety checker: ~0.9B параметров, float16 на MPS через Diffusers.
# На 8 ГБ это реалистичный локальный генератор. SDXL/Flux целиком не ставим.
GEN_MODEL = os.environ.get(
    "GEN_MODEL", "stable-diffusion-v1-5/stable-diffusion-v1-5"
)
GEN_FALLBACK = os.environ.get("GEN_FALLBACK", "snwy/SD1.5-DALLE-2")
GEN_STEPS = int(os.environ.get("GEN_STEPS", "20"))
GEN_CFG = float(os.environ.get("GEN_CFG", "7.5"))
GEN_WIDTH = int(os.environ.get("GEN_WIDTH", "512"))
GEN_HEIGHT = int(os.environ.get("GEN_HEIGHT", "512"))
GEN_QUANTIZE = os.environ.get("GEN_QUANTIZE", "1") != "0"

MAX_TOKENS = int(os.environ.get("MAX_TOKENS", "256"))
VIDEO_FRAMES = int(os.environ.get("VIDEO_FRAMES", "4"))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "7860"))

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpeg", ".mpg"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}


def apply_env() -> None:
    """Гарантирует, что Hugging Face и временные файлы пишутся на диск проекта."""
    os.environ.setdefault("LOCAL_MEDIA_AI_ROOT", str(ROOT))
    os.environ.setdefault("HF_HOME", str(CACHE / "huggingface"))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(CACHE / "huggingface" / "hub"))
    os.environ.setdefault("HF_HUB_CACHE", str(CACHE / "huggingface" / "hub"))
    os.environ.setdefault("TRANSFORMERS_CACHE", str(CACHE / "huggingface" / "transformers"))
    os.environ.setdefault("TORCH_HOME", str(CACHE / "torch"))
    os.environ.setdefault("PIP_CACHE_DIR", str(CACHE / "pip"))
    os.environ.setdefault("XDG_CACHE_HOME", str(CACHE / "xdg"))
    os.environ.setdefault("TMPDIR", str(CACHE / "tmp"))
    os.environ.setdefault("TMP", str(CACHE / "tmp"))
    os.environ.setdefault("TEMP", str(CACHE / "tmp"))
    os.environ.setdefault("WHISPER_CACHE", str(CACHE / "whisper"))
    os.environ.setdefault("NUMBA_CACHE_DIR", str(CACHE / "xdg" / "numba"))
    os.environ.setdefault("DIFFUSERS_CACHE", str(CACHE / "huggingface" / "diffusers"))
    os.environ.setdefault("U2NET_HOME", str(CACHE / "u2net"))
    # Если веса уже лежат на диске проекта, не ходим в сеть при каждом запуске.
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    for path in (
        CACHE / "huggingface" / "hub",
        CACHE / "huggingface" / "transformers",
        CACHE / "huggingface" / "diffusers",
        CACHE / "torch",
        CACHE / "pip",
        CACHE / "xdg" / "numba",
        CACHE / "tmp",
        CACHE / "whisper",
        CACHE / "u2net",
        OUTPUT,
        SAMPLES,
        WORKSPACE,
    ):
        path.mkdir(parents=True, exist_ok=True)
