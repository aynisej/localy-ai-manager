from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import OUTPUT, VIDEO_FRAMES, apply_env
from .media import media_kind

apply_env()


def _print(data, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif isinstance(data, str):
        print(data)
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def _need_file(path_str: str) -> Path:
    path = Path(path_str).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Файл не найден: {path}")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="media-ai",
        description="Локальный ИИ для фото и видео (офлайн, модели на диске 1_8 T).",
    )
    parser.add_argument("--json", action="store_true", help="Печатать результат в JSON")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add_json(p):
        p.add_argument("--json", action="store_true", help="Печатать результат в JSON")
        return p

    p_desc = add_json(sub.add_parser("describe", help="Описать фото или видео"))
    p_desc.add_argument("path")
    p_desc.add_argument("--prompt", default=None)
    p_desc.add_argument("--frames", type=int, default=VIDEO_FRAMES)

    p_ask = add_json(sub.add_parser("ask", help="Задать вопрос по фото"))
    p_ask.add_argument("path")
    p_ask.add_argument("question")

    p_ocr = add_json(sub.add_parser("ocr", help="Прочитать текст на фото"))
    p_ocr.add_argument("path")

    p_tr = add_json(sub.add_parser("transcribe", help="Расшифровать речь из видео или аудио"))
    p_tr.add_argument("path")
    p_tr.add_argument("--language", default=None, help="Например ru или en")

    p_vid = add_json(sub.add_parser("video", help="Кадры + описание + расшифровка видео"))
    p_vid.add_argument("path")
    p_vid.add_argument("--prompt", default=None)
    p_vid.add_argument("--frames", type=int, default=VIDEO_FRAMES)
    p_vid.add_argument("--no-transcribe", action="store_true")
    p_vid.add_argument("--language", default=None)

    p_gen = add_json(sub.add_parser("generate", help="Сгенерировать фото по тексту"))
    p_gen.add_argument("prompt")
    p_gen.add_argument("--negative", default="")
    p_gen.add_argument("--steps", type=int, default=None)
    p_gen.add_argument("--cfg", type=float, default=None)
    p_gen.add_argument("--seed", type=int, default=None)
    p_gen.add_argument("--width", type=int, default=None)
    p_gen.add_argument("--height", type=int, default=None)
    p_gen.add_argument("--output", default=None)

    p_i2i = add_json(sub.add_parser("img2img", help="Перерисовать фото по тексту"))
    p_i2i.add_argument("path")
    p_i2i.add_argument("prompt")
    p_i2i.add_argument("--negative", default="")
    p_i2i.add_argument("--strength", type=float, default=0.55)
    p_i2i.add_argument("--steps", type=int, default=None)
    p_i2i.add_argument("--seed", type=int, default=None)
    p_i2i.add_argument("--output", default=None)

    p_vg = add_json(sub.add_parser("video-gen", help="Короткий ролик из сгенерированных кадров"))
    p_vg.add_argument("prompt")
    p_vg.add_argument("--negative", default="")
    p_vg.add_argument("--keyframes", type=int, default=2)
    p_vg.add_argument("--seconds", type=float, default=2.5)
    p_vg.add_argument("--steps", type=int, default=None)
    p_vg.add_argument("--seed", type=int, default=None)
    p_vg.add_argument("--output", default=None)

    p_iv = add_json(sub.add_parser("img2vid", help="Оживить фото движением Ken Burns"))
    p_iv.add_argument("path")
    p_iv.add_argument("--seconds", type=float, default=4.0)
    p_iv.add_argument("--output", default=None)

    p_pr = add_json(sub.add_parser("process", help="Обработать фото или видео"))
    p_pr.add_argument("path")
    p_pr.add_argument(
        "--op",
        required=True,
        help="resize, crop, convert, compress, frames, audio, adjust, upscale, bg-remove",
    )
    p_pr.add_argument("--width", type=int, default=None)
    p_pr.add_argument("--height", type=int, default=None)
    p_pr.add_argument("--x", type=int, default=0)
    p_pr.add_argument("--y", type=int, default=0)
    p_pr.add_argument("--format", default=None)
    p_pr.add_argument("--quality", type=int, default=28)
    p_pr.add_argument("--count", type=int, default=4)
    p_pr.add_argument("--brightness", type=float, default=1.0)
    p_pr.add_argument("--contrast", type=float, default=1.0)
    p_pr.add_argument("--color", type=float, default=1.0)
    p_pr.add_argument("--sharpness", type=float, default=1.0)
    p_pr.add_argument("--grayscale", action="store_true")
    p_pr.add_argument("--rotate", type=int, default=0)
    p_pr.add_argument("--scale", type=float, default=2.0)
    p_pr.add_argument("--output", default=None)

    p_mo = add_json(sub.add_parser("montage", help="Склеить клипы, добавить звук и титр"))
    p_mo.add_argument("paths", nargs="+")
    p_mo.add_argument("--audio", default=None)
    p_mo.add_argument("--title", default=None)
    p_mo.add_argument("--transition", type=float, default=0.4)
    p_mo.add_argument("--trim-start", type=float, default=None)
    p_mo.add_argument("--trim-duration", type=float, default=None)
    p_mo.add_argument("--subtitles", default=None)
    p_mo.add_argument("--output", default=None)

    p_chat = add_json(sub.add_parser("chat", help="Спросить локальную текстовую модель"))
    p_chat.add_argument("message")

    p_agent = add_json(sub.add_parser("agent", help="Чат-агент: файлы и локальные действия"))
    p_agent.add_argument("message")
    p_agent.add_argument("--file", action="append", default=[])

    p_prompt = add_json(sub.add_parser("prompt", help="Помочь составить промпт для фото или видео"))
    p_prompt.add_argument("idea")
    p_prompt.add_argument("--kind", default="photo", help="photo, img2img, video, improve")
    p_prompt.add_argument("--current", default="")

    sub.add_parser("ui", help="Запустить локальный веб-интерфейс")
    sub.add_parser("info", help="Показать пути и модели")

    args = parser.parse_args(argv)

    if args.cmd == "info":
        from .config import (
            DISK,
            GEN_FALLBACK,
            GEN_MODEL,
            ROOT,
            TEXT_FALLBACK,
            TEXT_FALLBACK_SMALL,
            TEXT_MODEL,
            VISION_FALLBACK,
            VISION_MODEL,
            WHISPER_MODEL,
        )
        from .engine import _vision
        from .runtime import diffusion_state
        from .text import text_state

        _print(
            {
                "project": str(ROOT),
                "disk": str(DISK),
                "vision_model": VISION_MODEL,
                "vision_fallback": VISION_FALLBACK,
                "whisper_model": WHISPER_MODEL,
                "gen_model": GEN_MODEL,
                "gen_fallback": GEN_FALLBACK,
                "text_model": TEXT_MODEL,
                "text_fallback": TEXT_FALLBACK,
                "text_fallback_small": TEXT_FALLBACK_SMALL,
                "loaded_vision": _vision.get("id"),
                "loaded_diffusion": diffusion_state().get("id"),
                "loaded_text": text_state().get("id"),
                "output": str(OUTPUT),
                "video_generation": "keyframes + ffmpeg Ken Burns (8 GB RAM)",
            },
            True,
        )
        return 0

    if args.cmd == "chat":
        from .text import chat

        try:
            data = chat(args.message)
            _print(data["text"] if not args.json else data, args.json)
            return 0
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1

    if args.cmd == "agent":
        from .agent import run_agent

        try:
            files = [_need_file(p) for p in args.file]
            data = run_agent(args.message, files=files)
            _print(data["text"] if not args.json else data, args.json)
            return 0
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1

    if args.cmd == "prompt":
        from .text import help_prompt

        try:
            data = help_prompt(args.idea, kind=args.kind, current=args.current)
            if args.json:
                _print(data, True)
            else:
                if data.get("note"):
                    print(data["note"])
                    print()
                print("PROMPT:", data["prompt"])
                print("NEGATIVE:", data["negative"])
            return 0
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1

    if args.cmd == "ui":
        from .server import run

        run()
        return 0

    try:
        if args.cmd == "generate":
            from .generate import generate_image

            data = generate_image(
                args.prompt,
                negative=args.negative,
                steps=args.steps,
                cfg=args.cfg,
                seed=args.seed,
                width=args.width,
                height=args.height,
                output=Path(args.output) if args.output else None,
            )
            _print(data["path"] if not args.json else data, args.json)
            return 0

        if args.cmd == "img2img":
            from .generate import img2img

            data = img2img(
                _need_file(args.path),
                args.prompt,
                negative=args.negative,
                strength=args.strength,
                steps=args.steps,
                seed=args.seed,
                output=Path(args.output) if args.output else None,
            )
            _print(data["path"] if not args.json else data, args.json)
            return 0

        if args.cmd == "video-gen":
            from .generate import generate_video

            data = generate_video(
                args.prompt,
                negative=args.negative,
                keyframes=args.keyframes,
                seconds_each=args.seconds,
                steps=args.steps,
                seed=args.seed,
                output=Path(args.output) if args.output else None,
            )
            _print(data["path"] if not args.json else data, args.json)
            return 0

        if args.cmd == "img2vid":
            from .generate import image_to_video

            data = image_to_video(
                _need_file(args.path),
                seconds=args.seconds,
                output=Path(args.output) if args.output else None,
            )
            _print(data["path"] if not args.json else data, args.json)
            return 0

        if args.cmd == "process":
            from .process import process_file

            data = process_file(
                _need_file(args.path),
                args.op,
                width=args.width,
                height=args.height,
                x=args.x,
                y=args.y,
                format=args.format,
                quality=args.quality,
                count=args.count,
                brightness=args.brightness,
                contrast=args.contrast,
                color=args.color,
                sharpness=args.sharpness,
                grayscale=args.grayscale,
                rotate=args.rotate,
                scale=args.scale,
                output=args.output,
            )
            _print(data["path"] if not args.json else data, args.json)
            return 0

        if args.cmd == "montage":
            from .montage import montage

            clips = [_need_file(p) for p in args.paths]
            data = montage(
                clips,
                output=Path(args.output) if args.output else None,
                audio=Path(args.audio).expanduser().resolve() if args.audio else None,
                title=args.title,
                transition=args.transition,
                trim_start=args.trim_start,
                trim_duration=args.trim_duration,
                subtitles=Path(args.subtitles).expanduser().resolve() if args.subtitles else None,
            )
            _print(data["path"] if not args.json else data, args.json)
            return 0

        path = _need_file(args.path)
        from . import engine

        kind = media_kind(path)

        if args.cmd == "describe":
            if kind == "image":
                text = engine.describe_image(path, prompt=args.prompt)
                _print(text if not args.json else {"path": str(path), "description": text}, args.json)
                return 0
            if kind == "video":
                data = engine.analyze_video(
                    path, prompt=args.prompt, frames=args.frames, do_transcribe=False
                )
                _print(data["summary"] if not args.json else data, args.json)
                return 0
            print("describe работает с фото и видео", file=sys.stderr)
            return 1

        if args.cmd == "ask":
            if kind != "image":
                print("ask работает с фото. Для видео используйте: media-ai video FILE", file=sys.stderr)
                return 1
            text = engine.describe_image(path, prompt=args.question)
            _print(text if not args.json else {"path": str(path), "answer": text}, args.json)
            return 0

        if args.cmd == "ocr":
            if kind != "image":
                print("ocr работает с фото", file=sys.stderr)
                return 1
            text = engine.describe_image(
                path,
                prompt="Прочитай весь видимый текст на изображении. Если текста нет, так и напиши. Отвечай на русском.",
            )
            _print(text if not args.json else {"path": str(path), "ocr": text}, args.json)
            return 0

        if args.cmd == "transcribe":
            data = engine.transcribe(path, language=args.language)
            _print(data["text"] if not args.json else data, args.json)
            return 0

        if args.cmd == "video":
            if kind != "video":
                print("video ожидает видеофайл", file=sys.stderr)
                return 1
            data = engine.analyze_video(
                path,
                prompt=args.prompt,
                frames=args.frames,
                do_transcribe=not args.no_transcribe,
                language=args.language,
            )
            if args.json:
                _print(data, True)
            else:
                print("=== Кратко ===")
                print(data["summary"])
                print("\n=== Кадры ===")
                for item in data["frames"]:
                    print(f"[{item['index']}] {item['caption']}")
                tr = data.get("transcript") or {}
                if tr:
                    print("\n=== Речь ===")
                    print(tr.get("text") or tr.get("error") or "(речи не распознано)")
            return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
