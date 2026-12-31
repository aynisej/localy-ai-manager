from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from .config import (
    CACHE,
    GEN_FALLBACK,
    GEN_MODEL,
    ROOT,
    TEXT_FALLBACK,
    TEXT_MODEL,
    VISION_FALLBACK,
    VISION_MODEL,
    WHISPER_MODEL,
    apply_env,
)

apply_env()

LORAS = ROOT / "loras"
LORA_MEDIA = LORAS / "media"
LORA_TEXT = LORAS / "text"
SETTINGS_PATH = CACHE / "settings.json"
HUB = CACHE / "huggingface" / "hub"

FAMILIES = ("text", "vision", "image", "whisper")
_LOCK = threading.Lock()
_SCAN_CACHE: dict[str, Any] = {"models": None, "loras": None, "at": 0.0}
_SCAN_TTL = 2.0

_DEFAULTS = {
    "text": TEXT_MODEL,
    "vision": VISION_MODEL,
    "image": GEN_MODEL,
    "whisper": WHISPER_MODEL,
}
_FALLBACKS = {
    "text": TEXT_FALLBACK,
    "vision": VISION_FALLBACK,
    "image": GEN_FALLBACK,
    "whisper": None,
}

_EMPTY_SELECTION = {
    "text": TEXT_MODEL,
    "vision": VISION_MODEL,
    "image": GEN_MODEL,
    "whisper": WHISPER_MODEL,
    "lora_text": "",
    "lora_media": "",
    "lora_text_scale": 1.0,
    "lora_media_scale": 0.8,
}


def ensure_lora_dirs() -> None:
    for path in (LORAS, LORA_MEDIA, LORA_TEXT):
        path.mkdir(parents=True, exist_ok=True)
    readme = LORAS / "README.txt"
    if not readme.exists():
        readme.write_text(
            "Сюда кладите LoRA.\n"
            "Медиа / Stable Diffusion: loras/media/*.safetensors\n"
            "Текст / mlx-lm: loras/text/<имя>/adapter_config.json и adapters.safetensors\n",
            encoding="utf-8",
        )


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _slug_to_repo(slug: str) -> str | None:
    if not slug.startswith("models--"):
        return None
    body = slug[len("models--") :]
    if "--" not in body:
        return None
    org, name = body.split("--", 1)
    if not org or not name:
        return None
    return f"{org}/{name}"


def _latest_snapshot(repo_dir: Path) -> Path | None:
    snaps = repo_dir / "snapshots"
    if not snaps.is_dir():
        return None
    candidates = [p for p in snaps.iterdir() if p.is_dir()]
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def _has_weight_file(folder: Path, names: tuple[str, ...]) -> bool:
    if not folder.is_dir():
        return False
    for name in names:
        if (folder / name).exists():
            return True
    for pattern in ("*.safetensors", "*.npz", "*.bin", "*.gguf"):
        if any(folder.glob(pattern)):
            return True
    return False


def _classify(repo: str, snap: Path | None) -> str:
    low = repo.lower()
    if "whisper" in low:
        return "whisper"
    if snap is not None and (snap / "model_index.json").exists():
        return "image"
    if any(token in low for token in ("stable-diffusion", "sd15", "sd-1", "sdxl", "dalle", "dreamshaper")):
        return "image"
    if any(token in low for token in ("-vl-", "vl-", "/vl", "vision", "llava", "paligemma", "idefics")):
        return "vision"
    if snap is not None and (snap / "preprocessor_config.json").exists() and "whisper" not in low:
        if (snap / "config.json").exists():
            cfg = _read_json(snap / "config.json")
            model_type = str(cfg.get("model_type") or "").lower()
            arches = " ".join(str(x).lower() for x in (cfg.get("architectures") or []))
            if "vl" in model_type or "vision" in model_type or "vl" in arches:
                return "vision"
    return "text"


def _ready(family: str, snap: Path | None) -> bool:
    if snap is None or not snap.is_dir():
        return False
    if family == "image":
        unet = snap / "unet"
        return (snap / "model_index.json").exists() and _has_weight_file(
            unet, ("diffusion_pytorch_model.safetensors", "diffusion_pytorch_model.bin")
        )
    if family == "whisper":
        return _has_weight_file(snap, ("weights.npz", "weights.safetensors", "model.safetensors"))
    if not (snap / "config.json").exists():
        return False
    return _has_weight_file(snap, ("model.safetensors", "weights.npz", "model.npz"))


def _label(repo: str) -> str:
    name = repo.split("/")[-1]
    return name.replace("-", " ")


def _model_entry(repo: str, family: str, snap: Path | None, source: str) -> dict[str, Any]:
    ready = _ready(family, snap)
    return {
        "id": repo,
        "label": _label(repo),
        "family": family,
        "ready": ready,
        "path": str(snap) if snap else None,
        "source": source,
        "status": "готова" if ready else "неполная или ещё скачивается",
    }


def _scan_hub() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if not HUB.is_dir():
        return found
    for repo_dir in sorted(HUB.glob("models--*")):
        repo = _slug_to_repo(repo_dir.name)
        if not repo:
            continue
        snap = _latest_snapshot(repo_dir)
        family = _classify(repo, snap)
        found.append(_model_entry(repo, family, snap, "huggingface"))
    return found


def _scan_local_dirs() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    roots = [ROOT / "models", CACHE / "models", CACHE / "mlx"]
    for root in roots:
        if not root.is_dir():
            continue
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            snap = folder
            repo = folder.name
            family = _classify(repo, snap)
            found.append(_model_entry(repo, family, snap, str(root)))
    return found


def _cache_get(key: str):
    import time

    now = time.time()
    if _SCAN_CACHE[key] is not None and (now - float(_SCAN_CACHE["at"])) < _SCAN_TTL:
        return _SCAN_CACHE[key]
    return None


def _cache_put(key: str, value: Any) -> Any:
    import time

    _SCAN_CACHE[key] = value
    _SCAN_CACHE["at"] = time.time()
    return value


def scan_models(force: bool = False) -> dict[str, Any]:
    if not force:
        cached = _cache_get("models")
        if cached is not None:
            return cached
    ensure_lora_dirs()
    by_id: dict[str, dict[str, Any]] = {}
    for item in _scan_hub() + _scan_local_dirs():
        prev = by_id.get(item["id"])
        if prev is None or (item["ready"] and not prev["ready"]):
            by_id[item["id"]] = item

    for family, repo in list(_DEFAULTS.items()) + [
        (fam, fb) for fam, fb in _FALLBACKS.items() if fb
    ]:
        if repo not in by_id:
            slug = "models--" + repo.replace("/", "--")
            snap = _latest_snapshot(HUB / slug) if (HUB / slug).exists() else None
            by_id[repo] = _model_entry(repo, family, snap, "config")
        else:
            by_id[repo]["family"] = family

    families: dict[str, list[dict[str, Any]]] = {name: [] for name in FAMILIES}
    for item in by_id.values():
        families.setdefault(item["family"], []).append(item)
    for name in families:
        families[name].sort(key=lambda row: (not row["ready"], row["label"].lower()))
    return _cache_put("models", {"families": families, "models": list(by_id.values())})


def _lora_kind_from_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in {".safetensors", ".ckpt", ".pt", ".bin"}:
        return "unknown"
    if suffix != ".safetensors":
        return "media"
    try:
        from safetensors import safe_open

        with safe_open(str(path), framework="np") as handle:
            keys = list(handle.keys())
    except Exception:
        return "media"
    joined = " ".join(keys).lower()
    if "lora_a" in joined or "lora_b" in joined:
        return "text"
    return "media"


def _text_adapter_dir(path: Path) -> Path | None:
    if path.is_dir() and (path / "adapter_config.json").exists():
        weights = path / "adapters.safetensors"
        if weights.exists() or any(path.glob("*.safetensors")):
            return path
    return None


def scan_loras(force: bool = False) -> dict[str, Any]:
    if not force:
        cached = _cache_get("loras")
        if cached is not None:
            return cached
    ensure_lora_dirs()
    media: list[dict[str, Any]] = []
    text: list[dict[str, Any]] = []

    def add_media(path: Path) -> None:
        media.append(
            {
                "id": path.name if path.parent == LORA_MEDIA else str(path.relative_to(LORAS)),
                "label": path.stem if path.is_file() else path.name,
                "path": str(path),
                "kind": "file" if path.is_file() else "dir",
                "ready": True,
            }
        )

    def add_text(path: Path, ready: bool, note: str) -> None:
        text.append(
            {
                "id": path.name if path.parent == LORA_TEXT else str(path.relative_to(LORAS)),
                "label": path.stem if path.is_file() else path.name,
                "path": str(path),
                "kind": "file" if path.is_file() else "dir",
                "ready": ready,
                "note": note,
            }
        )

    if LORA_MEDIA.is_dir():
        for item in sorted(LORA_MEDIA.iterdir()):
            if item.name.startswith("."):
                continue
            if item.is_file() and item.suffix.lower() in {".safetensors", ".ckpt", ".pt", ".bin"}:
                add_media(item)
            elif item.is_dir() and (
                any(item.glob("*.safetensors")) or (item / "adapter_config.json").exists()
            ):
                add_media(item)

    if LORA_TEXT.is_dir():
        for item in sorted(LORA_TEXT.iterdir()):
            if item.name.startswith("."):
                continue
            adapter = _text_adapter_dir(item)
            if adapter is not None:
                add_text(adapter, True, "адаптер mlx-lm")
            elif item.is_file() and item.suffix.lower() == ".safetensors":
                add_text(
                    item,
                    False,
                    "Нужна папка с adapter_config.json и adapters.safetensors",
                )
            elif item.is_dir():
                add_text(item, False, "В папке нет adapter_config.json")

    if LORAS.is_dir():
        for item in sorted(LORAS.iterdir()):
            if not item.is_file() or item.suffix.lower() != ".safetensors":
                continue
            kind = _lora_kind_from_file(item)
            if kind == "text":
                add_text(item, False, "Нужна папка с adapter_config.json и adapters.safetensors")
            else:
                add_media(item)

    return _cache_put(
        "loras",
        {
            "media": media,
            "text": text,
            "folders": {
                "root": str(LORAS),
                "media": str(LORA_MEDIA),
                "text": str(LORA_TEXT),
            },
            "empty": {
                "media": (
                    f"Пока нет LoRA для генератора. Положите .safetensors в {LORA_MEDIA}"
                ),
                "text": (
                    f"Пока нет текстовой LoRA. Положите папку адаптера mlx-lm "
                    f"(adapter_config.json + adapters.safetensors) в {LORA_TEXT}"
                ),
            },
        },
    )


def _normalize_selection(raw: dict[str, Any] | None) -> dict[str, Any]:
    data = dict(_EMPTY_SELECTION)
    if raw:
        data.update({k: raw[k] for k in _EMPTY_SELECTION if k in raw})
    for family in FAMILIES:
        value = str(data.get(family) or _DEFAULTS[family]).strip()
        data[family] = value or _DEFAULTS[family]
    data["lora_text"] = str(data.get("lora_text") or "").strip()
    data["lora_media"] = str(data.get("lora_media") or "").strip()
    try:
        data["lora_text_scale"] = min(2.0, max(0.0, float(data.get("lora_text_scale", 1.0))))
    except (TypeError, ValueError):
        data["lora_text_scale"] = 1.0
    try:
        data["lora_media_scale"] = min(2.0, max(0.0, float(data.get("lora_media_scale", 0.8))))
    except (TypeError, ValueError):
        data["lora_media_scale"] = 0.8
    return data


def load_selection() -> dict[str, Any]:
    ensure_lora_dirs()
    with _LOCK:
        stored = _read_json(SETTINGS_PATH) if SETTINGS_PATH.exists() else {}
    selection = _normalize_selection(stored)
    catalog = scan_models()["families"]
    for family in FAMILIES:
        ready_ids = {row["id"] for row in catalog.get(family, []) if row.get("ready")}
        if selection[family] not in ready_ids:
            default = _DEFAULTS[family]
            fallback = _FALLBACKS.get(family)
            if default in ready_ids:
                selection[family] = default
            elif fallback and fallback in ready_ids:
                selection[family] = fallback
            elif ready_ids:
                selection[family] = sorted(ready_ids)[0]
    loras = scan_loras()
    media_ids = {row["id"] for row in loras["media"]}
    text_ids = {row["id"] for row in loras["text"]}
    if selection["lora_media"] and selection["lora_media"] not in media_ids:
        selection["lora_media"] = ""
    if selection["lora_text"] and selection["lora_text"] not in text_ids:
        selection["lora_text"] = ""
    return selection


def save_selection(update: dict[str, Any]) -> dict[str, Any]:
    current = load_selection()
    incoming = dict(update or {})
    catalog = scan_models()["families"]
    for family in FAMILIES:
        if family not in incoming or incoming[family] in (None, ""):
            continue
        wanted = str(incoming[family]).strip()
        rows = catalog.get(family, [])
        match = next((row for row in rows if row["id"] == wanted), None)
        if match is None:
            raise ValueError(f"Модель {wanted} не найдена среди локальных ({family})")
        if not match.get("ready"):
            raise ValueError(
                f"Модель {wanted} ещё не готова: веса неполные или скачивание не закончено"
            )
        current[family] = wanted
    loras = scan_loras()
    if "lora_media" in incoming:
        value = str(incoming.get("lora_media") or "").strip()
        if value and value not in {row["id"] for row in loras["media"]}:
            raise ValueError(f"LoRA генератора не найдена: {value}")
        current["lora_media"] = value
    if "lora_text" in incoming:
        value = str(incoming.get("lora_text") or "").strip()
        if value and value not in {row["id"] for row in loras["text"]}:
            raise ValueError(f"Текстовая LoRA не найдена: {value}")
        current["lora_text"] = value
    if "lora_media_scale" in incoming and incoming["lora_media_scale"] is not None:
        current["lora_media_scale"] = incoming["lora_media_scale"]
    if "lora_text_scale" in incoming and incoming["lora_text_scale"] is not None:
        current["lora_text_scale"] = incoming["lora_text_scale"]
    current = _normalize_selection(current)
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        SETTINGS_PATH.write_text(
            json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return current


def selected_model(family: str) -> str:
    return load_selection()[family]


def selected_text_model() -> str:
    return selected_model("text")


def selected_vision_model() -> str:
    return selected_model("vision")


def selected_image_model() -> str:
    return selected_model("image")


def selected_whisper_model() -> str:
    return selected_model("whisper")


def _find_lora(kind: str, lora_id: str) -> dict[str, Any] | None:
    if not lora_id:
        return None
    rows = scan_loras()[kind]
    return next((row for row in rows if row["id"] == lora_id), None)


def selected_text_lora() -> dict[str, Any] | None:
    selection = load_selection()
    row = _find_lora("text", selection["lora_text"])
    if row is None:
        return None
    row = dict(row)
    row["scale"] = selection["lora_text_scale"]
    return row


def selected_media_lora() -> dict[str, Any] | None:
    selection = load_selection()
    row = _find_lora("media", selection["lora_media"])
    if row is None:
        return None
    row = dict(row)
    row["scale"] = selection["lora_media_scale"]
    return row


def text_lora_key() -> str:
    row = selected_text_lora()
    if not row:
        return ""
    return f"{row['id']}@{row['scale']}"


def media_lora_key() -> str:
    row = selected_media_lora()
    if not row:
        return ""
    return f"{row['id']}@{row['scale']}"


def resolve_text_adapter_path(row: dict[str, Any]) -> Path:
    path = Path(row["path"])
    adapter = _text_adapter_dir(path)
    if adapter is not None:
        if not (adapter / "adapters.safetensors").exists():
            weights = next(adapter.glob("*.safetensors"), None)
            if weights is None:
                raise RuntimeError(
                    f"В папке текстовой LoRA нет adapters.safetensors: {adapter}"
                )
        return adapter
    raise RuntimeError(
        "Текстовая LoRA должна быть папкой mlx-lm: adapter_config.json и adapters.safetensors. "
        f"Сейчас выбрано: {path}. Положите такую папку в {LORA_TEXT}."
    )


def apply_text_lora_scale(model: Any, scale: float) -> None:
    factor = float(scale)
    if abs(factor - 1.0) < 1e-6:
        return
    named = getattr(model, "named_modules", None)
    modules = named() if callable(named) else []
    for _, module in modules:
        if hasattr(module, "lora_a") and hasattr(module, "scale"):
            module.scale = float(module.scale) * factor


def apply_media_lora(pipe: Any) -> dict[str, Any] | None:
    row = selected_media_lora()
    if row is None:
        return None
    try:
        import peft  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Для LoRA генератора нужен пакет peft. Установите его в окружение проекта."
        ) from exc
    path = Path(row["path"])
    if not path.exists():
        raise RuntimeError(f"Файл LoRA не найден: {path}")
    scale = float(row["scale"])
    try:
        if path.is_file():
            pipe.load_lora_weights(str(path.parent), weight_name=path.name)
        else:
            weight = next(path.glob("*.safetensors"), None)
            if weight is not None:
                pipe.load_lora_weights(str(path), weight_name=weight.name)
            else:
                pipe.load_lora_weights(str(path))
        if hasattr(pipe, "set_adapters"):
            try:
                names = []
                if hasattr(pipe, "get_list_adapters"):
                    listed = pipe.get_list_adapters()
                    if isinstance(listed, dict):
                        for values in listed.values():
                            names.extend(values)
                    elif isinstance(listed, (list, tuple)):
                        names.extend(listed)
                adapter_name = names[0] if names else "default_0"
                pipe.set_adapters([adapter_name], adapter_weights=[scale])
            except Exception:
                if hasattr(pipe, "fuse_lora"):
                    pipe.fuse_lora(lora_scale=scale)
        elif hasattr(pipe, "fuse_lora"):
            pipe.fuse_lora(lora_scale=scale)
    except Exception as exc:
        raise RuntimeError(f"Не удалось применить LoRA генератора {path.name}: {exc}") from exc
    return row


def unload_for_selection_change(changed: dict[str, Any], previous: dict[str, Any]) -> None:
    families_changed = [name for name in FAMILIES if changed.get(name) != previous.get(name)]
    lora_text_changed = (
        changed.get("lora_text") != previous.get("lora_text")
        or changed.get("lora_text_scale") != previous.get("lora_text_scale")
    )
    lora_media_changed = (
        changed.get("lora_media") != previous.get("lora_media")
        or changed.get("lora_media_scale") != previous.get("lora_media_scale")
    )
    if not families_changed and not lora_text_changed and not lora_media_changed:
        return
    try:
        from .runtime import unload_heavy

        unload_heavy()
    except Exception:
        try:
            from .text import unload_text

            unload_text()
        except Exception:
            pass
        try:
            from .engine import unload_vision

            unload_vision()
        except Exception:
            pass
        try:
            from .runtime import unload_diffusion

            unload_diffusion()
        except Exception:
            pass


def catalog_payload() -> dict[str, Any]:
    models = scan_models()
    loras = scan_loras()
    selection = load_selection()
    return {
        "ok": True,
        "selection": selection,
        "models": models["families"],
        "loras": loras,
        "defaults": dict(_DEFAULTS),
    }
