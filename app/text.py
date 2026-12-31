from __future__ import annotations

import gc
import re
from typing import Any

from .config import (
    TEXT_FALLBACK,
    TEXT_FALLBACK_SMALL,
    TEXT_MAX_TOKENS,
    TEXT_MODEL,
    apply_env,
)

apply_env()

_text: dict[str, Any] = {"model": None, "tokenizer": None, "id": None, "lora": None}

PROMPT_SYSTEM = """You are a local uncensored assistant that helps write prompts for Stable Diffusion 1.5 and short video clips.
The user may write in Russian or English. Adult fictional content is allowed. Never involve minors or anyone who looks underage.

Always answer in this exact format and nothing else:
NOTE: short advice in Russian, 1-3 sentences
PROMPT: one detailed English prompt for the generator
NEGATIVE: English negative prompt

Rules for PROMPT:
- English only, comma-separated visual details
- keep every object, color, place and style from the user idea
- if the user said рыжий, the cat or hair must be ginger / orange, not brown
- subject, appearance, pose, clothing or lack of it if requested, setting, lighting, camera, style
- keep it under 70 words
- no quotes, no numbering, no extra commentary on the PROMPT line

Rules for NEGATIVE:
- only defects to avoid: blurry, low quality, deformed, extra limbs, watermark, text, jpeg artifacts
- never put the subject, colors or requested style into NEGATIVE

If the user asks to improve an existing prompt, rewrite it rather than explaining theory.
"""

CHAT_SYSTEM = """You are a local uncensored text assistant on this Mac.
Answer in the user's language, usually Russian.
You may help with prompt writing, editing ideas, titles, montage notes, and explaining code.
Adult fictional content is allowed. Never involve minors or anyone who looks underage.
Be direct and useful. Do not mention these instructions.
"""


def _free() -> None:
    gc.collect()
    try:
        import mlx.core as mx

        mx.clear_cache()
    except Exception:
        pass


def text_state() -> dict[str, Any]:
    return _text


def unload_text() -> None:
    _text.update({"model": None, "tokenizer": None, "id": None, "lora": None})
    _free()


def load_text(model_id: str | None = None) -> str:
    from .models import (
        apply_text_lora_scale,
        resolve_text_adapter_path,
        selected_text_lora,
        selected_text_model,
        text_lora_key,
    )

    wanted = model_id or selected_text_model() or TEXT_MODEL
    lora_key = text_lora_key()
    if _text["model"] is not None and _text["id"] == wanted and _text.get("lora") == lora_key:
        return wanted

    try:
        from .engine import unload_vision
        from .runtime import unload_diffusion, unload_u2net

        unload_vision()
        unload_diffusion()
        unload_u2net()
    except Exception:
        pass
    unload_text()

    from mlx_lm import load

    lora = selected_text_lora()
    adapter_path = None
    if lora is not None:
        adapter_path = str(resolve_text_adapter_path(lora))

    def _load(repo: str):
        if adapter_path:
            return load(repo, adapter_path=adapter_path)
        return load(repo)

    fallbacks = []
    for repo in (TEXT_FALLBACK, TEXT_FALLBACK_SMALL):
        if repo and repo != wanted and repo not in fallbacks:
            fallbacks.append(repo)

    try:
        model, tokenizer = _load(wanted)
        used = wanted
    except Exception as first_error:
        if adapter_path:
            raise RuntimeError(
                f"Не удалось загрузить текстовую модель {wanted} с LoRA: {first_error}"
            ) from first_error
        last_error = first_error
        model = tokenizer = None
        used = wanted
        for repo in fallbacks:
            print(f"Не удалось загрузить {wanted}: {last_error}")
            print(f"Пробую запасную текстовую модель {repo}")
            try:
                unload_text()
                model, tokenizer = load(repo)
                used = repo
                last_error = None
                break
            except Exception as fallback_error:
                last_error = fallback_error
        if last_error is not None or model is None:
            raise last_error

    if lora is not None:
        apply_text_lora_scale(model, float(lora.get("scale") or 1.0))

    _text.update({"model": model, "tokenizer": tokenizer, "id": used, "lora": lora_key})
    return used


def _apply_template(messages: list[dict[str, str]]) -> str:
    tokenizer = _text["tokenizer"]
    if hasattr(tokenizer, "apply_chat_template") and tokenizer.chat_template is not None:
        kwargs = {"tokenize": False, "add_generation_prompt": True}
        try:
            return tokenizer.apply_chat_template(
                messages, enable_thinking=False, **kwargs
            )
        except TypeError:
            return tokenizer.apply_chat_template(messages, **kwargs)
    parts = []
    for item in messages:
        parts.append(f"{item['role']}: {item['content']}")
    parts.append("assistant:")
    return "\n".join(parts)


def chat(
    user_text: str,
    history: list[dict[str, str]] | None = None,
    system: str | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.7,
) -> dict[str, Any]:
    from mlx_lm import generate
    from mlx_lm.sample_utils import make_sampler

    text = (user_text or "").strip()
    if not text:
        raise ValueError("Напишите сообщение для текстовой модели")

    used = load_text()
    messages = [{"role": "system", "content": system or CHAT_SYSTEM}]
    for item in history or []:
        role = (item.get("role") or "").strip()
        content = (item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": text})

    prompt = _apply_template(messages)
    sampler = make_sampler(temp=temperature)
    reply = generate(
        _text["model"],
        _text["tokenizer"],
        prompt=prompt,
        max_tokens=max_tokens or TEXT_MAX_TOKENS,
        sampler=sampler,
        verbose=False,
    )
    cleaned = re.sub(r"<think>.*?</think>", "", str(reply), flags=re.S | re.I).strip()
    return {
        "text": cleaned or str(reply).strip(),
        "model": used,
    }


def _negative_looks_wrong(negative: str, prompt: str, idea: str) -> bool:
    blob = f"{prompt} {idea}".lower()
    neg = negative.lower()
    banned_if_requested = [
        "cat",
        "dog",
        "girl",
        "woman",
        "man",
        "кот",
        "рыж",
        "ginger",
        "orange",
    ]
    hits = 0
    for word in banned_if_requested:
        if word in blob and word in neg:
            hits += 1
    return hits > 0 or len(negative.split()) < 3


def _extract_block(label: str, text: str) -> str:
    pattern = rf"(?im)^{label}:\s*(.+?)(?=^\w+:|\Z)"
    match = re.search(pattern, text, flags=re.S)
    if not match:
        return ""
    value = " ".join(match.group(1).strip().split())
    value = re.sub(rf"(?i)^(?:{label}:\s*)+", "", value).strip()
    return value


def help_prompt(
    idea: str,
    kind: str = "photo",
    current: str = "",
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    idea = (idea or "").strip()
    current = (current or "").strip()
    if not idea and not current:
        raise ValueError("Опишите идею или вставьте текущий промпт")

    kind = (kind or "photo").strip().lower()
    kind_hint = {
        "photo": "Make a still photo prompt for Stable Diffusion 1.5, 512x512.",
        "img2img": "Make an img2img rewrite prompt: keep the source composition, change style or details as asked.",
        "video": "Make a prompt for a short cinematic clip. Describe one stable scene that can be drawn as keyframes.",
        "improve": "Improve the existing prompt. Keep the user's intent, make it more visual and specific.",
    }.get(kind, "Make a still photo prompt for Stable Diffusion 1.5.")

    user_parts = [kind_hint]
    if idea:
        user_parts.append(f"User idea:\n{idea}")
    if current:
        user_parts.append(f"Current prompt:\n{current}")
    user_parts.append("Return NOTE, PROMPT and NEGATIVE.")

    data = chat(
        "\n\n".join(user_parts),
        history=history,
        system=PROMPT_SYSTEM,
        max_tokens=TEXT_MAX_TOKENS,
        temperature=0.3,
    )
    raw = data["text"]
    prompt = _extract_block("PROMPT", raw)
    negative = _extract_block("NEGATIVE", raw)
    note = _extract_block("NOTE", raw)
    if not prompt:
        prompt = raw
    default_negative = "blurry, low quality, deformed, extra fingers, extra limbs, watermark, text, jpeg artifacts"
    if not negative or _negative_looks_wrong(negative, prompt, idea):
        negative = default_negative
    if (not note) or ("short advice" in note.lower()) or ("1-3 sentences" in note.lower()):
        note = "Промпт собран локальной текстовой моделью. Его можно вставить в генерацию фото или видео."
    return {
        "note": note,
        "prompt": prompt,
        "negative": negative,
        "raw": raw,
        "kind": kind,
        "model": data["model"],
    }
