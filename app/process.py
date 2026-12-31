from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

from .config import CACHE, OUTPUT, apply_env
from .media import extract_audio, extract_frames, media_kind, which_ffmpeg
from .runtime import unload_diffusion, unload_u2net, u2net_state

apply_env()

U2NET_PATH = CACHE / "u2net" / "u2netp.pth"
U2NET_URLS = [
    "https://huggingface.co/netradrishti/u2net-saliency/resolve/main/models/u2netp.pth",
    "https://github.com/xuebinqin/U-2-Net/raw/master/saved_models/u2netp/u2netp.pth",
]


def _stamp(prefix: str, ext: str) -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "ffmpeg error")[-1200:])


def _open_image(path: Path) -> Image.Image:
    return Image.open(path).convert("RGB")


def resize_media(src: Path, width: int | None, height: int | None, output: Path | None = None) -> Path:
    src = Path(src)
    kind = media_kind(src)
    if kind == "image":
        img = _open_image(src)
        w, h = img.size
        if width and height:
            size = (int(width), int(height))
        elif width:
            size = (int(width), max(1, round(h * int(width) / w)))
        elif height:
            size = (max(1, round(w * int(height) / h)), int(height))
        else:
            raise ValueError("Укажите width и/или height")
        out = Path(output) if output else _stamp("resize", src.suffix or ".jpg")
        img.resize(size, Image.Resampling.LANCZOS).save(out)
        return out
    if kind == "video":
        if not width and not height:
            raise ValueError("Укажите width и/или height")
        w = int(width) if width else -2
        h = int(height) if height else -2
        out = Path(output) if output else _stamp("resize", ".mp4")
        _run(
            [
                which_ffmpeg(),
                "-y",
                "-i",
                str(src),
                "-vf",
                f"scale={w}:{h}",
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
    raise ValueError("resize работает с фото и видео")


def crop_media(
    src: Path,
    x: int,
    y: int,
    width: int,
    height: int,
    output: Path | None = None,
) -> Path:
    src = Path(src)
    kind = media_kind(src)
    if kind == "image":
        img = _open_image(src)
        out = Path(output) if output else _stamp("crop", src.suffix or ".jpg")
        img.crop((x, y, x + width, y + height)).save(out)
        return out
    if kind == "video":
        out = Path(output) if output else _stamp("crop", ".mp4")
        _run(
            [
                which_ffmpeg(),
                "-y",
                "-i",
                str(src),
                "-vf",
                f"crop={width}:{height}:{x}:{y}",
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
    raise ValueError("crop работает с фото и видео")


def convert_media(src: Path, fmt: str, output: Path | None = None) -> Path:
    src = Path(src)
    fmt = fmt.lower().lstrip(".")
    kind = media_kind(src)
    if kind == "image":
        if fmt not in {"jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"}:
            raise ValueError("Для фото доступны jpg, png, webp, bmp, tiff")
        ext = ".jpg" if fmt in {"jpg", "jpeg"} else f".{fmt}"
        out = Path(output) if output else _stamp("convert", ext)
        img = Image.open(src)
        if ext == ".jpg":
            img = img.convert("RGB")
            img.save(out, quality=92)
        else:
            img.save(out)
        return out
    if kind in {"video", "audio"}:
        if fmt not in {"mp4", "mov", "webm", "wav", "mp3", "m4a"}:
            raise ValueError("Для видео/аудио доступны mp4, mov, webm, wav, mp3, m4a")
        out = Path(output) if output else _stamp("convert", f".{fmt}")
        cmd = [which_ffmpeg(), "-y", "-i", str(src)]
        if fmt in {"wav", "mp3", "m4a"}:
            cmd += ["-vn"]
        if fmt == "mp4":
            cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"]
        cmd.append(str(out))
        _run(cmd)
        return out
    raise ValueError("Неизвестный тип файла")


def compress_media(src: Path, quality: int = 28, output: Path | None = None) -> Path:
    src = Path(src)
    kind = media_kind(src)
    quality = int(quality)
    if kind == "image":
        out = Path(output) if output else _stamp("compress", ".jpg")
        q = min(95, max(20, 100 - quality if quality > 40 else quality))
        # quality здесь как CRF-подобная шкала: меньше = сильнее сжатие? Нет:
        # принимаем 1..95 как JPEG quality, по умолчанию 28 означает сильное сжатие.
        jpeg_q = quality if quality >= 40 else max(25, quality + 20)
        _open_image(src).save(out, format="JPEG", quality=jpeg_q, optimize=True)
        return out
    if kind == "video":
        crf = min(40, max(18, quality if quality >= 18 else 28))
        out = Path(output) if output else _stamp("compress", ".mp4")
        _run(
            [
                which_ffmpeg(),
                "-y",
                "-i",
                str(src),
                "-c:v",
                "libx264",
                "-crf",
                str(crf),
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                str(out),
            ]
        )
        return out
    raise ValueError("compress работает с фото и видео")


def adjust_photo(
    src: Path,
    brightness: float = 1.0,
    contrast: float = 1.0,
    color: float = 1.0,
    sharpness: float = 1.0,
    grayscale: bool = False,
    rotate: int = 0,
    output: Path | None = None,
) -> Path:
    src = Path(src)
    if media_kind(src) != "image":
        raise ValueError("Яркость/контраст работают с фото")
    img = _open_image(src)
    if grayscale:
        img = ImageOps.grayscale(img).convert("RGB")
    if rotate:
        img = img.rotate(-int(rotate), expand=True)
    if brightness != 1.0:
        img = ImageEnhance.Brightness(img).enhance(float(brightness))
    if contrast != 1.0:
        img = ImageEnhance.Contrast(img).enhance(float(contrast))
    if color != 1.0:
        img = ImageEnhance.Color(img).enhance(float(color))
    if sharpness != 1.0:
        img = ImageEnhance.Sharpness(img).enhance(float(sharpness))
    out = Path(output) if output else _stamp("adjust", ".jpg")
    img.save(out, quality=92)
    return out


def upscale_lanczos(src: Path, scale: float = 2.0, output: Path | None = None) -> Path:
    src = Path(src)
    scale = max(1.1, min(4.0, float(scale)))
    kind = media_kind(src)
    if kind == "image":
        img = _open_image(src)
        w, h = img.size
        out = Path(output) if output else _stamp("upscale", ".png")
        img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS).save(out)
        return out
    if kind == "video":
        out = Path(output) if output else _stamp("upscale", ".mp4")
        _run(
            [
                which_ffmpeg(),
                "-y",
                "-i",
                str(src),
                "-vf",
                f"scale=iw*{scale}:ih*{scale}:flags=lanczos",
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
    raise ValueError("upscale работает с фото и видео")


def _ensure_u2net() -> Path:
    if U2NET_PATH.exists() and U2NET_PATH.stat().st_size > 10000:
        return U2NET_PATH
    U2NET_PATH.parent.mkdir(parents=True, exist_ok=True)
    import urllib.request

    last_error = None
    for url in U2NET_URLS:
        try:
            urllib.request.urlretrieve(url, U2NET_PATH)
            if U2NET_PATH.exists() and U2NET_PATH.stat().st_size > 10000:
                return U2NET_PATH
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"Не удалось скачать U2NETP: {last_error}")


def _load_u2net():
    state = u2net_state()
    if state["model"] is not None:
        return state["model"]
    unload_diffusion()
    try:
        from .engine import unload_vision
        from .text import unload_text

        unload_vision()
        unload_text()
    except Exception:
        pass
    import torch

    from .u2netp import U2NETP

    weights = _ensure_u2net()
    net = U2NETP(3, 1)
    try:
        blob = torch.load(weights, map_location="cpu", weights_only=True)
    except Exception:
        blob = torch.load(weights, map_location="cpu", weights_only=False)
    net.load_state_dict(blob)
    net.eval()
    state["model"] = net
    return net


def remove_background(src: Path, output: Path | None = None) -> Path:
    src = Path(src)
    if media_kind(src) != "image":
        raise ValueError("Удаление фона работает с фото")
    import torch

    net = _load_u2net()
    image = Image.open(src).convert("RGB")
    orig_size = image.size
    resized = image.resize((320, 320), Image.Resampling.BILINEAR)
    arr = np.array(resized).astype(np.float32) / 255.0
    arr = (arr - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array(
        [0.229, 0.224, 0.225], dtype=np.float32
    )
    tensor = torch.from_numpy(arr.transpose(2, 0, 1)[None, ...])
    with torch.no_grad():
        pred = net(tensor)[0][:, 0, :, :]
    mask = pred.squeeze().cpu().numpy()
    mask = (mask - mask.min()) / (mask.max() - mask.min() + 1e-8)
    mask_img = Image.fromarray((mask * 255).astype(np.uint8), mode="L").resize(
        orig_size, Image.Resampling.BILINEAR
    )
    rgba = image.convert("RGBA")
    rgba.putalpha(mask_img)
    out = Path(output) if output else _stamp("nobg", ".png")
    rgba.save(out)
    unload_u2net()
    return out


def process_file(src: Path, op: str, **kwargs) -> dict:
    src = Path(src)
    op = op.strip().lower()
    output = Path(kwargs["output"]) if kwargs.get("output") else None

    if op == "resize":
        path = resize_media(src, kwargs.get("width"), kwargs.get("height"), output)
    elif op == "crop":
        path = crop_media(
            src,
            int(kwargs.get("x") or 0),
            int(kwargs.get("y") or 0),
            int(kwargs["width"]),
            int(kwargs["height"]),
            output,
        )
    elif op == "convert":
        path = convert_media(src, str(kwargs.get("format") or "mp4"), output)
    elif op == "compress":
        path = compress_media(src, int(kwargs.get("quality") or 28), output)
    elif op in {"frames", "extract-frames"}:
        frames = extract_frames(src, count=int(kwargs.get("count") or 4))
        return {"op": op, "frames": [str(p) for p in frames], "path": str(frames[0].parent)}
    elif op in {"audio", "extract-audio"}:
        path = extract_audio(src, output)
    elif op in {"adjust", "brightness"}:
        path = adjust_photo(
            src,
            brightness=float(kwargs.get("brightness") or 1.0),
            contrast=float(kwargs.get("contrast") or 1.0),
            color=float(kwargs.get("color") or 1.0),
            sharpness=float(kwargs.get("sharpness") or 1.0),
            grayscale=bool(kwargs.get("grayscale")),
            rotate=int(kwargs.get("rotate") or 0),
            output=output,
        )
    elif op in {"upscale", "scale"}:
        path = upscale_lanczos(src, float(kwargs.get("scale") or 2.0), output)
    elif op in {"bg-remove", "rembg", "background"}:
        path = remove_background(src, output)
    else:
        raise ValueError(
            "Неизвестная операция. Доступно: resize, crop, convert, compress, "
            "frames, audio, adjust, upscale, bg-remove"
        )
    return {"op": op, "source": str(src), "path": str(path)}
