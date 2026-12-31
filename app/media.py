from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .config import AUDIO_EXTS, IMAGE_EXTS, OUTPUT, VIDEO_EXTS, VIDEO_FRAMES


def which_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg не найден. Установите его: brew install ffmpeg")
    return path


def which_ffprobe() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise RuntimeError("ffprobe не найден. Обычно он ставится вместе с ffmpeg.")
    return path


def media_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    raise ValueError(f"Неподдерживаемый тип файла: {path.suffix or path.name}")


def probe(path: Path) -> dict:
    cmd = [
        which_ffprobe(),
        "-v",
        "error",
        "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height",
        "-of",
        "json",
        str(path),
    ]
    raw = subprocess.check_output(cmd, text=True)
    return json.loads(raw)


def extract_frames(video: Path, count: int = VIDEO_FRAMES, dest_dir: Path | None = None) -> list[Path]:
    dest = dest_dir or (OUTPUT / f"{video.stem}_frames")
    dest.mkdir(parents=True, exist_ok=True)
    info = probe(video)
    duration = float(info.get("format", {}).get("duration") or 0) or 1.0
    count = max(1, count)
    frames: list[Path] = []
    for i in range(count):
        # Берём кадры равномерно, чуть отступив от самого начала и конца.
        t = duration * (i + 0.5) / count
        out = dest / f"frame_{i:02d}.jpg"
        cmd = [
            which_ffmpeg(),
            "-y",
            "-ss",
            f"{t:.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(out),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if out.exists() and out.stat().st_size > 0:
            frames.append(out)
    if not frames:
        raise RuntimeError(f"Не удалось извлечь кадры из {video}")
    return frames


def extract_audio(src: Path, dest: Path | None = None) -> Path:
    out = dest or (OUTPUT / f"{src.stem}.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        which_ffmpeg(),
        "-y",
        "-i",
        str(src),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "wav",
        str(out),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0 or not out.exists() or out.stat().st_size < 100:
        raise RuntimeError(
            "Не удалось извлечь звук. Возможно, в файле нет аудиодорожки.\n"
            + (proc.stderr[-500:] if proc.stderr else "")
        )
    return out


def has_audio(path: Path) -> bool:
    try:
        info = probe(path)
    except Exception:
        return False
    return any(s.get("codec_type") == "audio" for s in info.get("streams", []))
