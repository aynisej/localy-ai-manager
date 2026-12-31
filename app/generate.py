from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PIL import Image

from .config import (
    CACHE,
    GEN_CFG,
    GEN_FALLBACK,
    GEN_HEIGHT,
    GEN_MODEL,
    GEN_STEPS,
    GEN_WIDTH,
    OUTPUT,
    apply_env,
)
from .runtime import diffusion_state, unload_diffusion, unload_heavy, unload_u2net

apply_env()


def _stamp(prefix: str, ext: str) -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"


def _align64(value: int) -> int:
    value = max(256, min(768, int(value)))
    return value - (value % 64)


def _snapshot_dir(repo: str) -> Path | None:
    slug = "models--" + repo.replace("/", "--")
    snaps = CACHE / "huggingface" / "hub" / slug / "snapshots"
    if not snaps.exists():
        return None
    for snap in snaps.iterdir():
        unet = snap / "unet" / "diffusion_pytorch_model.safetensors"
        index = snap / "model_index.json"
        feat = snap / "feature_extractor" / "preprocessor_config.json"
        if unet.exists() and index.exists() and feat.exists():
            return snap
    return None


def _ensure_repo(repo: str) -> Path:
    local = _snapshot_dir(repo)
    if local is not None:
        return local
    from huggingface_hub import snapshot_download

    snapshot_download(
        repo,
        allow_patterns=[
            "model_index.json",
            "scheduler/*",
            "tokenizer/*",
            "text_encoder/*",
            "unet/*",
            "vae/*",
            "feature_extractor/*",
        ],
        ignore_patterns=["*.bin", "*.ckpt", "*.onnx*", "*fp16*", "*safety*"],
    )
    local = _snapshot_dir(repo)
    if local is None:
        raise RuntimeError(f"Не удалось скачать генератор {repo}")
    return local


def load_diffusion(model_id: str | None = None):
    from .models import apply_media_lora, media_lora_key, selected_image_model

    wanted = model_id or selected_image_model() or GEN_MODEL
    lora_key = media_lora_key()
    state = diffusion_state()
    if state["sd"] is not None and state["id"] == wanted and state.get("lora") == lora_key:
        return state["sd"]

    unload_heavy()

    import torch
    from diffusers import StableDiffusionPipeline

    last_error = None
    candidates = [wanted]
    if GEN_FALLBACK not in candidates and _snapshot_dir(GEN_FALLBACK) is not None:
        candidates.append(GEN_FALLBACK)

    pipe = None
    used = wanted
    device = "cpu"
    for repo in candidates:
        try:
            snap = _ensure_repo(repo)
            dtype = torch.float16 if torch.backends.mps.is_available() else torch.float32
            pipe = StableDiffusionPipeline.from_pretrained(
                str(snap),
                torch_dtype=dtype,
                safety_checker=None,
                requires_safety_checker=False,
                local_files_only=True,
            )
            pipe.enable_attention_slicing()
            if hasattr(pipe, "enable_vae_slicing"):
                pipe.enable_vae_slicing()
            if torch.backends.mps.is_available():
                try:
                    pipe = pipe.to("mps")
                    device = "mps"
                except Exception:
                    pipe = pipe.to("cpu")
                    device = "cpu"
            else:
                pipe = pipe.to("cpu")
            used = repo
            break
        except Exception as exc:
            last_error = exc
            print(f"Не удалось загрузить генератор {repo}: {exc}")
            pipe = None
    if pipe is None:
        raise RuntimeError(f"Не удалось загрузить модель генерации: {last_error}")

    apply_media_lora(pipe)
    state.update({"sd": pipe, "id": used, "kind": device, "lora": lora_key})
    return pipe


def _run_txt2img(pipe, prompt, negative, steps, cfg, seed, width, height):
    import torch

    generator = torch.Generator(device="cpu").manual_seed(int(seed))
    result = pipe(
        prompt=prompt,
        negative_prompt=negative or None,
        num_inference_steps=steps,
        guidance_scale=cfg,
        width=width,
        height=height,
        generator=generator,
    )
    return result.images[0]


def generate_image(
    prompt: str,
    negative: str = "",
    steps: int | None = None,
    cfg: float | None = None,
    seed: int | None = None,
    width: int | None = None,
    height: int | None = None,
    output: Path | None = None,
    model_id: str | None = None,
) -> dict:
    if not (prompt or "").strip():
        raise ValueError("Нужен текстовый запрос для генерации")

    unload_u2net()
    steps = int(steps or GEN_STEPS)
    cfg = float(GEN_CFG if cfg is None else cfg)
    seed = int(time.time()) if seed is None else int(seed)
    width = _align64(width or GEN_WIDTH)
    height = _align64(height or GEN_HEIGHT)
    out = Path(output) if output else _stamp("gen", ".png")
    out.parent.mkdir(parents=True, exist_ok=True)

    pipe = load_diffusion(model_id)
    device = diffusion_state().get("kind") or "cpu"
    try:
        image = _run_txt2img(pipe, prompt.strip(), negative, steps, cfg, seed, width, height)
    except Exception as exc:
        if device != "mps":
            raise
        print(f"MPS не справился ({exc}), повторяю генерацию на CPU.")
        unload_diffusion()
        import torch
        from diffusers import StableDiffusionPipeline

        from .models import apply_media_lora, media_lora_key, selected_image_model

        used_id = model_id or selected_image_model() or GEN_MODEL
        snap = _ensure_repo(used_id)
        pipe = StableDiffusionPipeline.from_pretrained(
            str(snap),
            torch_dtype=torch.float32,
            safety_checker=None,
            requires_safety_checker=False,
            local_files_only=True,
        )
        pipe.enable_attention_slicing()
        pipe = pipe.to("cpu")
        apply_media_lora(pipe)
        diffusion_state().update(
            {"sd": pipe, "id": used_id, "kind": "cpu", "lora": media_lora_key()}
        )
        image = _run_txt2img(pipe, prompt.strip(), negative, steps, cfg, seed, width, height)
        device = "cpu"

    image.save(out)
    return {
        "path": str(out),
        "prompt": prompt,
        "negative": negative,
        "steps": steps,
        "cfg": cfg,
        "seed": seed,
        "width": image.width,
        "height": image.height,
        "model": diffusion_state()["id"],
        "device": device,
        "safety_checker": False,
    }


def img2img(
    image: Path,
    prompt: str,
    negative: str = "",
    strength: float = 0.55,
    steps: int | None = None,
    cfg: float | None = None,
    seed: int | None = None,
    output: Path | None = None,
) -> dict:
    if not (prompt or "").strip():
        raise ValueError("Нужен текстовый запрос для img2img")
    src = Path(image)
    if not src.exists():
        raise FileNotFoundError(src)

    import torch
    from diffusers import StableDiffusionImg2ImgPipeline

    pipe = load_diffusion()
    steps = int(steps or GEN_STEPS)
    cfg = float(GEN_CFG if cfg is None else cfg)
    seed = int(time.time()) if seed is None else int(seed)
    strength = min(0.95, max(0.05, float(strength)))

    img = Image.open(src).convert("RGB")
    w, h = img.size
    scale = min(GEN_WIDTH / w, GEN_HEIGHT / h, 1.0)
    nw, nh = _align64(int(w * scale) or 64), _align64(int(h * scale) or 64)
    if (nw, nh) != img.size:
        img = img.resize((nw, nh), Image.Resampling.LANCZOS)

    img_pipe = StableDiffusionImg2ImgPipeline(**pipe.components)
    generator = torch.Generator(device="cpu").manual_seed(seed)
    result = img_pipe(
        prompt=prompt.strip(),
        negative_prompt=negative or None,
        image=img,
        strength=strength,
        num_inference_steps=steps,
        guidance_scale=cfg,
        generator=generator,
    )
    out_img = result.images[0]
    out = Path(output) if output else _stamp("img2img", ".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(out)
    return {
        "path": str(out),
        "source": str(src),
        "prompt": prompt,
        "strength": strength,
        "seed": seed,
        "model": diffusion_state()["id"],
        "device": diffusion_state().get("kind"),
    }


def _kenburns_clip(image: Path, dest: Path, seconds: float, fps: int, size: tuple[int, int]) -> Path:
    from .media import which_ffmpeg
    import subprocess

    w, h = size
    frames = max(1, int(round(seconds * fps)))
    vf = (
        f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,"
        f"crop={w * 2}:{h * 2},"
        f"zoompan=z='min(zoom+0.0012,1.18)':d={frames}:"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps},"
        f"trim=duration={seconds:.3f},setpts=PTS-STARTPTS,format=yuv420p"
    )
    cmd = [
        which_ffmpeg(),
        "-y",
        "-loop",
        "1",
        "-i",
        str(image),
        "-vf",
        vf,
        "-t",
        f"{seconds:.3f}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(dest),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0 or not dest.exists():
        raise RuntimeError("Не удалось собрать клип Ken Burns:\n" + (proc.stderr[-800:] if proc.stderr else ""))
    return dest


def images_to_video(
    images: list[Path],
    output: Path | None = None,
    seconds_each: float = 2.5,
    fps: int = 12,
    width: int = 512,
    height: int = 512,
) -> dict:
    from .montage import concat_videos

    if not images:
        raise ValueError("Нужен хотя бы один кадр")
    width = max(64, int(width) - int(width) % 2)
    height = max(64, int(height) - int(height) % 2)
    tmp_dir = OUTPUT / f"_clips_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    clips = []
    for i, image in enumerate(images):
        clip = tmp_dir / f"clip_{i:02d}.mp4"
        _kenburns_clip(Path(image), clip, seconds_each, fps, (width, height))
        clips.append(clip)
    out = Path(output) if output else _stamp("video", ".mp4")
    if len(clips) == 1:
        clips[0].replace(out)
    else:
        concat_videos(clips, out, transition=0.4)
    return {
        "path": str(out),
        "frames": [str(p) for p in images],
        "clips": [str(p) for p in clips],
        "seconds_each": seconds_each,
        "fps": fps,
        "method": "keyframes+kenburns",
    }


def generate_video(
    prompt: str,
    negative: str = "",
    keyframes: int = 2,
    seconds_each: float = 2.5,
    steps: int | None = None,
    seed: int | None = None,
    output: Path | None = None,
) -> dict:
    keyframes = max(1, min(4, int(keyframes)))
    seed0 = int(time.time()) if seed is None else int(seed)
    images = []
    metas = []
    for i in range(keyframes):
        meta = generate_image(
            prompt,
            negative=negative,
            steps=steps,
            seed=seed0 + i,
        )
        images.append(Path(meta["path"]))
        metas.append(meta)
    unload_diffusion()
    video = images_to_video(
        images,
        output=output or _stamp("videogen", ".mp4"),
        seconds_each=seconds_each,
    )
    video.update(
        {
            "prompt": prompt,
            "keyframes": metas,
            "limitation": (
                "На 8 ГБ нейросетевая генерация видео не запускается. "
                "Ролик собран из локально сгенерированных кадров и движения Ken Burns в ffmpeg."
            ),
        }
    )
    return video


def image_to_video(
    image: Path,
    output: Path | None = None,
    seconds: float = 4.0,
    fps: int = 12,
) -> dict:
    src = Path(image)
    if not src.exists():
        raise FileNotFoundError(src)
    img = Image.open(src)
    w, h = img.size
    return images_to_video(
        [src],
        output=output or _stamp("img2vid", ".mp4"),
        seconds_each=seconds,
        fps=fps,
        width=w,
        height=h,
    )
