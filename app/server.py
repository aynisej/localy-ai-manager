from __future__ import annotations

import traceback
import uuid
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory

from .config import (
    GEN_FALLBACK,
    GEN_MODEL,
    HOST,
    OUTPUT,
    PORT,
    ROOT,
    STATIC,
    TEXT_MODEL,
    WORKSPACE,
    apply_env,
)
from .media import media_kind

apply_env()

app = Flask(__name__, static_folder=str(STATIC), static_url_path="/static")
UPLOADS = ROOT / "cache" / "uploads"
UPLOADS.mkdir(parents=True, exist_ok=True)
REFERENCE: dict[str, str | None] = {"path": None, "name": None}


@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/chat")
def chat_page():
    return redirect("/?tab=chat")


@app.get("/output/<path:name>")
def output_file(name: str):
    return send_from_directory(OUTPUT, name)


@app.get("/uploads/<path:name>")
def upload_file(name: str):
    return send_from_directory(UPLOADS, name)


@app.get("/workspace/<path:name>")
def workspace_file(name: str):
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    return send_from_directory(WORKSPACE, name, as_attachment=True)


@app.get("/skills/<path:name>")
def skills_file(name: str):
    from .skills import SKILLS_ROOT

    SKILLS_ROOT.mkdir(parents=True, exist_ok=True)
    return send_from_directory(SKILLS_ROOT, name)


@app.get("/api/health")
def health():
    from .config import DISK, VISION_MODEL, WHISPER_MODEL
    from .models import load_selection

    selection = load_selection()
    return jsonify(
        {
            "ok": True,
            "project": str(ROOT),
            "disk": str(DISK),
            "vision_model": selection.get("vision") or VISION_MODEL,
            "whisper_model": selection.get("whisper") or WHISPER_MODEL,
            "gen_model": selection.get("image") or GEN_MODEL,
            "gen_fallback": GEN_FALLBACK,
            "text_model": selection.get("text") or TEXT_MODEL,
            "selection": selection,
        }
    )


@app.get("/api/models")
def api_models():
    from .models import catalog_payload, scan_models

    data = catalog_payload()
    data["scan"] = scan_models(force=True)
    return jsonify(data)


@app.get("/api/loras")
def api_loras():
    from .models import load_selection, scan_loras

    return jsonify({"ok": True, "loras": scan_loras(), "selection": load_selection()})


@app.get("/api/selection")
def api_get_selection():
    from .models import catalog_payload

    return jsonify(catalog_payload())


@app.post("/api/selection")
def api_set_selection():
    from .models import catalog_payload, load_selection, save_selection, unload_for_selection_change

    try:
        payload = _json_payload()
        previous = load_selection()
        selection = save_selection(payload)
        unload_for_selection_change(selection, previous)
        data = catalog_payload()
        data["selection"] = selection
        return jsonify(data)
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


def _remember_reference(path: Path, name: str | None = None) -> None:
    REFERENCE["path"] = str(path)
    REFERENCE["name"] = name or path.name


def _save_upload(field: str = "file") -> Path:
    uploaded = request.files.get(field)
    if uploaded and uploaded.filename:
        suffix = Path(uploaded.filename).suffix.lower() or ".bin"
        dest = UPLOADS / f"{uuid.uuid4().hex}{suffix}"
        uploaded.save(dest)
        _remember_reference(dest, uploaded.filename)
        return dest
    current = REFERENCE.get("path")
    if current and Path(current).exists():
        return Path(current)
    raise ValueError("Добавьте референсный файл в левое окно")


def _save_uploads(field: str = "files") -> list[Path]:
    files = request.files.getlist(field)
    saved = []
    for f in files:
        if not f or not f.filename:
            continue
        suffix = Path(f.filename).suffix.lower() or ".bin"
        dest = UPLOADS / f"{uuid.uuid4().hex}{suffix}"
        f.save(dest)
        saved.append(dest)
    if not saved:
        raise ValueError("Прикрепите хотя бы один файл")
    return saved


def _public_path(path: str | Path) -> str:
    p = Path(path).resolve()
    try:
        rel = p.relative_to(OUTPUT.resolve())
        return f"/output/{rel.as_posix()}"
    except ValueError:
        pass
    try:
        rel = p.relative_to(UPLOADS.resolve())
        return f"/uploads/{rel.as_posix()}"
    except ValueError:
        pass
    try:
        rel = p.relative_to(WORKSPACE.resolve())
        return f"/workspace/{rel.as_posix()}"
    except ValueError:
        pass
    try:
        from .skills import SKILLS_ROOT

        rel = p.relative_to(SKILLS_ROOT.resolve())
        return f"/skills/{rel.as_posix()}"
    except ValueError:
        return str(p)


def _with_urls(data):
    if isinstance(data, dict):
        out = dict(data)
        if "path" in out:
            out["url"] = _public_path(out["path"])
        if "frames" in out and isinstance(out["frames"], list):
            frames = []
            for item in out["frames"]:
                if isinstance(item, str):
                    frames.append({"path": item, "url": _public_path(item)})
                elif isinstance(item, dict):
                    row = dict(item)
                    if "frame" in row:
                        row["url"] = _public_path(row["frame"])
                    elif "path" in row:
                        row["url"] = _public_path(row["path"])
                    frames.append(row)
                else:
                    frames.append(item)
            out["frames"] = frames
        return out
    return data


@app.get("/api/reference")
def get_reference():
    path = REFERENCE.get("path")
    if not path or not Path(path).exists():
        return jsonify({"ok": True, "result": None})
    data = {
        "path": path,
        "name": REFERENCE.get("name") or Path(path).name,
        "url": _public_path(path),
        "kind": media_kind(path),
    }
    return jsonify({"ok": True, "result": data})


@app.post("/api/reference")
def set_reference():
    try:
        path = _save_upload()
        data = {
            "path": str(path),
            "name": REFERENCE.get("name") or path.name,
            "url": _public_path(path),
            "kind": media_kind(path),
        }
        return jsonify({"ok": True, "result": data})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/analyze")
def analyze():
    from . import engine

    try:
        path = _save_upload()
        kind = media_kind(path)
        mode = (request.form.get("mode") or "describe").strip()
        prompt = (request.form.get("prompt") or "").strip() or None
        language = (request.form.get("language") or "").strip() or None
        frames = int(request.form.get("frames") or 4)

        if kind == "image":
            if mode == "ocr":
                prompt = prompt or (
                    "Прочитай весь видимый текст на изображении. "
                    "Если текста нет, так и напиши. Отвечай на русском."
                )
            elif mode == "ask":
                if not prompt:
                    raise ValueError("Для вопроса заполните поле prompt")
            else:
                prompt = prompt or "Опиши это изображение подробно на русском языке."
            text = engine.describe_image(path, prompt=prompt)
            return jsonify({"ok": True, "kind": "image", "mode": mode, "result": text})

        if kind == "video":
            data = engine.analyze_video(
                path,
                prompt=prompt,
                frames=frames,
                do_transcribe=(mode != "describe-only"),
                language=language,
            )
            return jsonify({"ok": True, "kind": "video", "result": data})

        if kind == "audio":
            data = engine.transcribe(path, language=language)
            return jsonify({"ok": True, "kind": "audio", "result": data})

        raise ValueError("Неизвестный тип файла")
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


def _json_payload() -> dict:
    if request.is_json:
        data = request.get_json(silent=True) or {}
        return data if isinstance(data, dict) else {}
    return {key: request.form.get(key) for key in request.form}


@app.post("/api/chat")
def api_chat():
    from .text import chat

    try:
        payload = _json_payload()
        history = payload.get("history") or []
        if isinstance(history, str):
            import json

            history = json.loads(history)
        data = chat(str(payload.get("message") or payload.get("prompt") or ""), history=history)
        return jsonify({"ok": True, "result": data})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/agent")
def api_agent():
    from .agent import run_agent

    try:
        if request.is_json:
            payload = _json_payload()
            message = str(payload.get("message") or "")
            history = payload.get("history") or []
            files = []
            raw_files = payload.get("files") or payload.get("paths") or []
            if isinstance(raw_files, str):
                raw_files = [raw_files]
            for item in raw_files:
                path = Path(str(item)).expanduser()
                if not path.is_absolute():
                    path = (ROOT / path).resolve()
                else:
                    path = path.resolve()
                if path.exists() and path.is_file() and (
                    ROOT.resolve() in path.parents or path == ROOT.resolve()
                ):
                    files.append(path)
        else:
            message = str(request.form.get("message") or "")
            history = request.form.get("history") or "[]"
            files = []
            for uploaded in request.files.getlist("files"):
                if not uploaded or not uploaded.filename:
                    continue
                suffix = Path(uploaded.filename).suffix.lower() or ".bin"
                dest = UPLOADS / f"{uuid.uuid4().hex}{suffix}"
                uploaded.save(dest)
                files.append(dest)
        if isinstance(history, str):
            import json

            history = json.loads(history or "[]")
        data = run_agent(message, files=files, history=history)
        for item in data.get("files") or []:
            if item.get("path"):
                item["url"] = _public_path(item["path"])
        for step in data.get("steps") or []:
            result = step.get("result") or {}
            if result.get("path"):
                result["url"] = _public_path(result["path"])
            file_info = result.get("file")
            if isinstance(file_info, dict) and file_info.get("path"):
                file_info["url"] = _public_path(file_info["path"])
        return jsonify({"ok": True, "result": data})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/inspect")
def api_inspect():
    from .inspect_web import explain_cookies, inspect_element, inspect_url, read_cookie_file

    try:
        payload = _json_payload()
        action = str(payload.get("action") or payload.get("tool") or "inspect_url").strip()
        if action in {"read_cookies", "cookies_file"}:
            data = read_cookie_file(str(payload.get("path") or ""))
        elif action in {"explain_cookies", "cookies"}:
            data = explain_cookies(
                url=str(payload.get("url") or ""),
                header_text=str(payload.get("header") or payload.get("text") or ""),
            )
        elif action in {"inspect_element", "element"}:
            data = inspect_element(
                url=str(payload.get("url") or ""),
                selector=str(payload.get("selector") or payload.get("query") or ""),
                path_str=str(payload.get("path") or ""),
            )
        else:
            data = inspect_url(str(payload.get("url") or ""))
        return jsonify({"ok": True, "result": data})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.get("/api/skills")
def api_skills():
    from .skills import list_skills

    try:
        return jsonify({"ok": True, "skills": list_skills()})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.get("/api/skills/<skill_id>")
def api_skill_show(skill_id: str):
    from .skills import load_skill

    try:
        skill = load_skill(skill_id)
        if not skill:
            return jsonify({"ok": False, "error": "Навык не найден"}), 404
        return jsonify({"ok": True, "skill": skill})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.delete("/api/skills/<skill_id>")
def api_skill_forget(skill_id: str):
    from .skills import forget_skill

    try:
        removed = forget_skill(skill_id)
        return jsonify({"ok": True, "removed": removed})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/prompt-help")
def api_prompt_help():
    from .text import help_prompt

    try:
        payload = _json_payload()
        history = payload.get("history") or []
        if isinstance(history, str):
            import json

            history = json.loads(history)
        data = help_prompt(
            str(payload.get("idea") or payload.get("message") or ""),
            kind=str(payload.get("kind") or "photo"),
            current=str(payload.get("current") or ""),
            history=history,
        )
        return jsonify({"ok": True, "result": data})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/generate")
def api_generate():
    from .generate import generate_image

    try:
        prompt = (request.form.get("prompt") or "").strip()
        data = generate_image(
            prompt,
            negative=(request.form.get("negative") or "").strip(),
            steps=int(request.form.get("steps") or 20),
            seed=int(request.form["seed"]) if request.form.get("seed") else None,
        )
        return jsonify({"ok": True, "result": _with_urls(data)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/img2img")
def api_img2img():
    from .generate import img2img

    try:
        path = _save_upload()
        data = img2img(
            path,
            (request.form.get("prompt") or "").strip(),
            negative=(request.form.get("negative") or "").strip(),
            strength=float(request.form.get("strength") or 0.55),
        )
        return jsonify({"ok": True, "result": _with_urls(data)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/video-gen")
def api_video_gen():
    from .generate import generate_video

    try:
        data = generate_video(
            (request.form.get("prompt") or "").strip(),
            negative=(request.form.get("negative") or "").strip(),
            keyframes=int(request.form.get("keyframes") or 2),
            seconds_each=float(request.form.get("seconds") or 2.5),
            steps=int(request.form.get("steps") or 16),
        )
        return jsonify({"ok": True, "result": _with_urls(data)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/img2vid")
def api_img2vid():
    from .generate import image_to_video

    try:
        path = _save_upload()
        data = image_to_video(path, seconds=float(request.form.get("seconds") or 4))
        return jsonify({"ok": True, "result": _with_urls(data)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/process")
def api_process():
    from .process import process_file

    try:
        path = _save_upload()
        op = (request.form.get("op") or "").strip()
        kwargs = {
            "width": int(request.form["width"]) if request.form.get("width") else None,
            "height": int(request.form["height"]) if request.form.get("height") else None,
            "x": int(request.form.get("x") or 0),
            "y": int(request.form.get("y") or 0),
            "format": request.form.get("format") or None,
            "quality": int(request.form.get("quality") or 28),
            "count": int(request.form.get("count") or 4),
            "brightness": float(request.form.get("brightness") or 1.0),
            "contrast": float(request.form.get("contrast") or 1.0),
            "color": float(request.form.get("color") or 1.0),
            "sharpness": float(request.form.get("sharpness") or 1.0),
            "grayscale": request.form.get("grayscale") in {"1", "true", "on"},
            "rotate": int(request.form.get("rotate") or 0),
            "scale": float(request.form.get("scale") or 2.0),
        }
        data = process_file(path, op, **kwargs)
        return jsonify({"ok": True, "result": _with_urls(data)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/montage")
def api_montage():
    from .montage import montage

    try:
        clips = _save_uploads("files")
        audio = None
        if request.files.get("audio") and request.files["audio"].filename:
            audio = _save_upload("audio")
        data = montage(
            clips,
            audio=audio,
            title=(request.form.get("title") or "").strip() or None,
            transition=float(request.form.get("transition") or 0.4),
        )
        return jsonify({"ok": True, "result": _with_urls(data)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 400


def run() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    print(f"Локальный интерфейс: http://{HOST}:{PORT}")
    print(f"Проект: {ROOT}")
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
