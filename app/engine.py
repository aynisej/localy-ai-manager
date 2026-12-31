from __future__ import annotations

import gc
from pathlib import Path
from typing import Any

from .config import MAX_TOKENS, VISION_FALLBACK, VISION_MODEL, WHISPER_MODEL, apply_env

apply_env()

_vision: dict[str, Any] = {"model": None, "processor": None, "config": None, "id": None}
_whisper_loaded = False


def _free() -> None:
    gc.collect()
    try:
        import mlx.core as mx

        mx.clear_cache()
    except Exception:
        pass


def load_vision(model_id: str | None = None) -> str:
    from .models import selected_vision_model

    wanted = model_id or selected_vision_model() or VISION_MODEL
    if _vision["model"] is not None and _vision["id"] == wanted:
        return wanted
    try:
        from .runtime import unload_diffusion, unload_u2net
        from .text import unload_text

        unload_diffusion()
        unload_u2net()
        unload_text()
    except Exception:
        pass
    unload_vision()
    from mlx_vlm import load
    from mlx_vlm.utils import load_config

    try:
        model, processor = load(wanted)
        used = wanted
    except Exception as first_error:
        if wanted == VISION_FALLBACK:
            raise
        print(f"Не удалось загрузить {wanted}: {first_error}")
        print(f"Пробую запасную модель {VISION_FALLBACK}")
        model, processor = load(VISION_FALLBACK)
        used = VISION_FALLBACK
    _vision.update(
        {
            "model": model,
            "processor": processor,
            "config": load_config(used),
            "id": used,
        }
    )
    return used


def unload_vision() -> None:
    _vision.update({"model": None, "processor": None, "config": None, "id": None})
    _free()


def describe_image(image: Path, prompt: str | None = None, max_tokens: int = MAX_TOKENS) -> str:
    from mlx_vlm import generate
    from mlx_vlm.prompt_utils import apply_chat_template

    load_vision()
    text = prompt or "Опиши это изображение подробно на русском языке."
    formatted = apply_chat_template(
        _vision["processor"], _vision["config"], text, num_images=1
    )
    result = generate(
        _vision["model"],
        _vision["processor"],
        formatted,
        image=[str(image)],
        max_tokens=max_tokens,
        temperature=0.0,
        verbose=False,
    )
    if hasattr(result, "text"):
        return str(result.text).strip()
    return str(result).strip()


def transcribe(audio_or_video: Path, language: str | None = None) -> dict:
    try:
        from .runtime import unload_diffusion, unload_u2net
        from .text import unload_text

        unload_diffusion()
        unload_u2net()
        unload_text()
    except Exception:
        pass
    import mlx_whisper

    from .media import extract_audio, media_kind

    path = Path(audio_or_video)
    wav = path
    tmp_wav = None
    if media_kind(path) != "audio" or path.suffix.lower() != ".wav":
        tmp_wav = extract_audio(path)
        wav = tmp_wav
    from .models import selected_whisper_model

    kwargs: dict[str, Any] = {"path_or_hf_repo": selected_whisper_model() or WHISPER_MODEL}
    if language:
        kwargs["language"] = language
    result = mlx_whisper.transcribe(str(wav), **kwargs)
    text = (result.get("text") or "").strip()
    return {
        "text": text,
        "language": result.get("language"),
        "segments": [
            {
                "start": s.get("start"),
                "end": s.get("end"),
                "text": (s.get("text") or "").strip(),
            }
            for s in result.get("segments") or []
        ],
    }


def analyze_video(
    video: Path,
    prompt: str | None = None,
    frames: int = 4,
    do_transcribe: bool = True,
    language: str | None = None,
) -> dict:
    from .media import extract_frames, has_audio

    frame_paths = extract_frames(video, count=frames)
    captions = []
    ask = prompt or "Кратко опиши, что видно на этом кадре. Отвечай на русском."
    for i, frame in enumerate(frame_paths, start=1):
        caption = describe_image(frame, prompt=ask)
        captions.append({"index": i, "frame": str(frame), "caption": caption})

    transcript = None
    if do_transcribe and has_audio(video):
        unload_vision()
        try:
            transcript = transcribe(video, language=language)
        except Exception as exc:
            transcript = {"text": "", "error": str(exc)}

    summary_prompt = (
        "Ниже описания кадров одного видео по порядку. "
        "Собери краткое содержание ролика на русском языке в 4–8 предложениях.\n\n"
        + "\n".join(f"Кадр {c['index']}: {c['caption']}" for c in captions)
    )
    # Текстовое резюме без картинки: если модель не умеет text-only, склеим captions.
    summary = " ".join(c["caption"] for c in captions)
    try:
        from mlx_vlm import generate
        from mlx_vlm.prompt_utils import apply_chat_template

        load_vision()
        formatted = apply_chat_template(
            _vision["processor"], _vision["config"], summary_prompt, num_images=0
        )
        result = generate(
            _vision["model"],
            _vision["processor"],
            formatted,
            max_tokens=MAX_TOKENS,
            temperature=0.0,
            verbose=False,
        )
        summary = str(getattr(result, "text", result)).strip() or summary
    except Exception:
        pass

    return {
        "video": str(video),
        "frames": captions,
        "summary": summary,
        "transcript": transcript,
        "model": _vision["id"],
    }
