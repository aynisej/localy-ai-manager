from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import OUTPUT, apply_env
from .media import has_audio, probe, which_ffmpeg

apply_env()

FONT_CANDIDATES = [
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/Library/Fonts/Arial.ttf"),
    Path("/System/Library/Fonts/Helvetica.ttc"),
]


def _stamp(prefix: str, ext: str) -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "ffmpeg error")[-1200:])


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _video_size(path: Path) -> tuple[int, int, float]:
    info = probe(path)
    width = height = None
    duration = float(info.get("format", {}).get("duration") or 0) or 1.0
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "video":
            width = int(stream.get("width") or 0) or None
            height = int(stream.get("height") or 0) or None
            break
    return width or 640, height or 360, duration


def trim_media(src: Path, start: float = 0.0, duration: float | None = None, output: Path | None = None) -> Path:
    src = Path(src)
    out = Path(output) if output else _stamp("trim", src.suffix or ".mp4")
    cmd = [which_ffmpeg(), "-y", "-ss", f"{max(0.0, start):.3f}", "-i", str(src)]
    if duration is not None:
        cmd += ["-t", f"{max(0.1, duration):.3f}"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)]
    if src.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
        raise ValueError("trim работает с видео и аудио")
    _run(cmd)
    return out


def _normalize_clip(src: Path, dest: Path, width: int, height: int, fps: int = 24) -> Path:
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p"
    )
    cmd = [which_ffmpeg(), "-y", "-i", str(src)]
    if has_audio(src):
        cmd += [
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
        ]
    else:
        cmd += [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-shortest",
        ]
    cmd.append(str(dest))
    _run(cmd)
    return dest


def concat_videos(
    clips: list[Path],
    output: Path | None = None,
    transition: float = 0.0,
) -> Path:
    if len(clips) < 1:
        raise ValueError("Нужен хотя бы один клип")
    clips = [Path(c) for c in clips]
    out = Path(output) if output else _stamp("montage", ".mp4")
    width, height, _ = _video_size(clips[0])
    width -= width % 2
    height -= height % 2
    tmp = OUTPUT / f"_norm_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    tmp.mkdir(parents=True, exist_ok=True)
    normalized = []
    for i, clip in enumerate(clips):
        dest = tmp / f"n_{i:02d}.mp4"
        _normalize_clip(clip, dest, width, height)
        normalized.append(dest)

    if len(normalized) == 1:
        normalized[0].replace(out)
        return out

    if transition and transition > 0 and len(normalized) >= 2:
        return _concat_xfade(normalized, out, transition)

    listing = tmp / "concat.txt"
    listing.write_text("".join(f"file '{p}'\n" for p in normalized), encoding="utf-8")
    _run(
        [
            which_ffmpeg(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(out),
        ]
    )
    return out


def _concat_xfade(clips: list[Path], output: Path, transition: float) -> Path:
    durations = [_video_size(p)[2] for p in clips]
    transition = min(transition, min(durations) / 3 if durations else transition)
    inputs: list[str] = []
    for clip in clips:
        inputs += ["-i", str(clip)]
    filters = []
    last_v = "[0:v]"
    last_a = "[0:a]"
    offset = 0.0
    for i in range(1, len(clips)):
        offset += max(0.1, durations[i - 1] - transition)
        v = f"[v{i}]"
        a = f"[a{i}]"
        filters.append(
            f"{last_v}[{i}:v]xfade=transition=fade:duration={transition:.3f}:offset={offset:.3f}{v}"
        )
        filters.append(
            f"{last_a}[{i}:a]acrossfade=d={transition:.3f}{a}"
        )
        last_v, last_a = v, a
    filter_complex = ";".join(filters)
    cmd = [
        which_ffmpeg(),
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        last_v,
        "-map",
        last_a,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(output),
    ]
    try:
        _run(cmd)
    except RuntimeError:
        listing = output.parent / f"_concat_{datetime.now().strftime('%H%M%S')}.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in clips), encoding="utf-8")
        _run(
            [
                which_ffmpeg(),
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(output),
            ]
        )
    return output


def add_audio(video: Path, audio: Path, output: Path | None = None, replace: bool = True) -> Path:
    video, audio = Path(video), Path(audio)
    out = Path(output) if output else _stamp("scored", ".mp4")
    cmd = [which_ffmpeg(), "-y", "-i", str(video), "-i", str(audio)]
    if replace or not has_audio(video):
        cmd += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest"]
    else:
        cmd += [
            "-filter_complex",
            "[0:a][1:a]amix=inputs=2:duration=first[a]",
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
        ]
    cmd.append(str(out))
    _run(cmd)
    return out


def add_title(video: Path, text: str, output: Path | None = None, seconds: float = 2.5) -> Path:
    video = Path(video)
    width, height, _ = _video_size(video)
    overlay = OUTPUT / f"_title_{datetime.now().strftime('%H%M%S')}.png"
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _font(max(22, width // 18))
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = max(12, (width - tw) // 2)
    y = max(12, height - th - 36)
    draw.rectangle((x - 12, y - 8, x + tw + 12, y + th + 10), fill=(0, 0, 0, 150))
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))
    img.save(overlay)
    out = Path(output) if output else _stamp("titled", ".mp4")
    _run(
        [
            which_ffmpeg(),
            "-y",
            "-i",
            str(video),
            "-i",
            str(overlay),
            "-filter_complex",
            f"[0:v][1:v]overlay=0:0:enable='lt(t,{seconds:.2f})'",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(out),
        ]
    )
    return out


def burn_subtitles(video: Path, srt: Path, output: Path | None = None) -> Path:
    """Прожигает простые субтитры через Pillow+overlay, без фильтра subtitles."""
    video, srt = Path(video), Path(srt)
    if not srt.exists():
        raise FileNotFoundError(srt)
    width, height, duration = _video_size(video)
    cues = _parse_srt(srt.read_text(encoding="utf-8", errors="replace"))
    if not cues:
        raise ValueError("В файле субтитров нет реплик")
    tmp = OUTPUT / f"_subs_{datetime.now().strftime('%H%M%S')}"
    tmp.mkdir(parents=True, exist_ok=True)
    # Один прозрачный ролик с кадрами субтитров слишком тяжёлый; накладываем по очереди.
    current = video
    out = Path(output) if output else _stamp("subtitled", ".mp4")
    for i, cue in enumerate(cues):
        png = tmp / f"cue_{i:03d}.png"
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        font = _font(max(18, width // 24))
        text = cue["text"]
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = max(10, (width - tw) // 2)
        y = max(10, height - th - 28)
        draw.rectangle((x - 10, y - 6, x + tw + 10, y + th + 8), fill=(0, 0, 0, 160))
        draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))
        img.save(png)
        step_out = tmp / f"step_{i:03d}.mp4" if i < len(cues) - 1 else out
        _run(
            [
                which_ffmpeg(),
                "-y",
                "-i",
                str(current),
                "-i",
                str(png),
                "-filter_complex",
                f"[0:v][1:v]overlay=0:0:enable='between(t,{cue['start']:.3f},{cue['end']:.3f})'",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(step_out),
            ]
        )
        current = step_out
    return out


def _parse_srt(raw: str) -> list[dict]:
    cues = []
    blocks = raw.replace("\r\n", "\n").split("\n\n")
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if len(lines) < 2:
            continue
        stamp = lines[1] if "-->" in lines[1] else lines[0]
        if "-->" not in stamp:
            continue
        left, right = [p.strip() for p in stamp.split("-->")]
        text_lines = lines[2:] if "-->" in lines[1] else lines[1:]
        cues.append(
            {
                "start": _srt_time(left),
                "end": _srt_time(right.split()[0]),
                "text": " ".join(text_lines).strip(),
            }
        )
    return cues


def _srt_time(value: str) -> float:
    value = value.replace(",", ".")
    parts = value.split(":")
    if len(parts) != 3:
        return 0.0
    h, m, s = parts
    return int(h) * 3600 + int(m) * 60 + float(s)


def montage(
    clips: list[Path],
    output: Path | None = None,
    audio: Path | None = None,
    title: str | None = None,
    transition: float = 0.4,
    trim_start: float | None = None,
    trim_duration: float | None = None,
    subtitles: Path | None = None,
) -> dict:
    paths = [Path(c) for c in clips]
    if trim_start is not None or trim_duration is not None:
        paths = [
            trim_media(p, start=trim_start or 0.0, duration=trim_duration)
            if p.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}
            else p
            for p in paths
        ]
    out = concat_videos(paths, output=output, transition=transition)
    if audio:
        out = add_audio(out, Path(audio), output=_stamp("scored", ".mp4"))
    if title:
        out = add_title(out, title, output=_stamp("titled", ".mp4"))
    if subtitles:
        out = burn_subtitles(out, Path(subtitles), output=_stamp("subtitled", ".mp4"))
    final = Path(output) if output else out
    if final != out:
        Path(out).replace(final)
        out = final
    return {"path": str(out), "clips": [str(c) for c in clips], "title": title}
