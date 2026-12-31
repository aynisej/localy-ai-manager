from __future__ import annotations

import gc
from typing import Any

_diffusion: dict[str, Any] = {"sd": None, "id": None, "kind": None, "lora": None}
_u2net: dict[str, Any] = {"model": None}


def _free() -> None:
    gc.collect()
    try:
        import mlx.core as mx

        mx.clear_cache()
    except Exception:
        pass
    try:
        import torch

        if hasattr(torch, "mps") and torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass


def unload_diffusion() -> None:
    _diffusion.update({"sd": None, "id": None, "kind": None, "lora": None})
    _free()


def unload_u2net() -> None:
    _u2net["model"] = None
    _free()


def unload_heavy() -> None:
    """Выгружает зрение, текст, диффузию и U2Net: на 8 ГБ они не должны жить вместе."""
    try:
        from .engine import unload_vision

        unload_vision()
    except Exception:
        pass
    try:
        from .text import unload_text

        unload_text()
    except Exception:
        pass
    unload_diffusion()
    unload_u2net()


def diffusion_state() -> dict[str, Any]:
    return _diffusion


def u2net_state() -> dict[str, Any]:
    return _u2net
