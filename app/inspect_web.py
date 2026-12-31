from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from .agent_tools import (
    FETCH_MAX_BYTES,
    FETCH_TIMEOUT,
    USER_AGENT,
    _check_url,
    resolve_allowed,
)
from .config import STATIC

COOKIE_FILE_MAX = 400_000
ELEMENT_HTML_MAX = 4_000
NEARBY_MAX = 1_200

BLOCKED_COOKIE_MARKERS = (
    "cookies.binarycookies",
    "/library/cookies",
    "/library/application support/google/chrome",
    "/library/application support/chromium",
    "/library/application support/firefox",
    "/library/application support/bravesoftware",
    "cookies.sqlite",
    "keychain",
    "/library/keychains",
)


def _blocked_cookie_source(path: Path) -> str | None:
    blob = str(path).lower()
    for marker in BLOCKED_COOKIE_MARKERS:
        if marker in blob:
            return (
                "Этот путь похож на хранилище браузера или Keychain. "
                "Читаю только файлы cookies.txt / JSON, которые вы сами приложили или указали."
            )
    name = path.name.lower()
    if name in {"cookies", "cookies.sqlite", "cookies.binarycookies"} and "agent_workspace" not in blob:
        return (
            "Не читаю базы cookies браузера. Приложите отдельный файл Netscape cookies.txt или JSON."
        )
    return None


def _local_ui_response(url: str) -> tuple[int, str, bytes, list[str], dict[str, str]] | None:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if host not in {"127.0.0.1", "localhost"} or port != 7860:
        return None
    path = parsed.path or "/"
    if path in {"/", "/chat"}:
        body = (STATIC / "index.html").read_bytes()
        return 200, "utf-8", body, [], {"Content-Type": "text/html; charset=utf-8"}
    if path.startswith("/static/"):
        rel = path[len("/static/") :]
        target = (STATIC / rel).resolve()
        if STATIC.resolve() not in target.parents and target != STATIC.resolve():
            return None
        if not target.is_file():
            return None
        return 200, "utf-8", target.read_bytes(), [], {"Content-Type": "text/plain; charset=utf-8"}
    return None


def _http_full(url: str) -> tuple[int, str, bytes, list[str], dict[str, str]]:
    local = _local_ui_response(url)
    if local is not None:
        return local
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
        },
    )
    with urlopen(req, timeout=FETCH_TIMEOUT) as resp:
        body = resp.read(FETCH_MAX_BYTES + 1)
        if len(body) > FETCH_MAX_BYTES:
            body = body[:FETCH_MAX_BYTES]
        charset = resp.headers.get_content_charset() or "utf-8"
        set_cookies: list[str] = []
        if hasattr(resp.headers, "get_all"):
            set_cookies = list(resp.headers.get_all("Set-Cookie") or [])
        elif resp.headers.get("Set-Cookie"):
            set_cookies = [resp.headers.get("Set-Cookie")]
        headers = {str(k): str(v) for k, v in resp.headers.items()}
        return resp.status, charset, body, set_cookies, headers


def parse_set_cookie(header: str) -> dict[str, Any]:
    parts = [p.strip() for p in (header or "").split(";") if p.strip()]
    name = ""
    value = ""
    if parts and "=" in parts[0]:
        name, value = parts[0].split("=", 1)
    elif parts:
        name = parts[0]
    attrs: dict[str, Any] = {
        "name": name.strip(),
        "value": value,
        "domain": "",
        "path": "",
        "expires": "",
        "max_age": "",
        "secure": False,
        "httponly": False,
        "samesite": "",
        "raw": header,
    }
    for part in parts[1:]:
        if "=" in part:
            key, val = part.split("=", 1)
            key_l = key.strip().lower()
            val = val.strip()
            if key_l == "domain":
                attrs["domain"] = val
            elif key_l == "path":
                attrs["path"] = val
            elif key_l == "expires":
                attrs["expires"] = val
            elif key_l == "max-age":
                attrs["max_age"] = val
            elif key_l == "samesite":
                attrs["samesite"] = val
        else:
            flag = part.strip().lower()
            if flag == "secure":
                attrs["secure"] = True
            elif flag == "httponly":
                attrs["httponly"] = True
    return attrs


def _format_cookie_row(item: dict[str, Any], index: int) -> str:
    flags = []
    if item.get("secure"):
        flags.append("Secure")
    if item.get("httponly") or item.get("httpOnly"):
        flags.append("HttpOnly")
    if item.get("samesite") or item.get("sameSite"):
        flags.append("SameSite=" + str(item.get("samesite") or item.get("sameSite")))
    expires = item.get("expires") or item.get("expiration") or item.get("max_age") or ""
    if isinstance(expires, (int, float)) and expires > 0:
        try:
            expires = datetime.fromtimestamp(float(expires), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            expires = str(expires)
    lines = [
        f"{index}. {item.get('name') or '(без имени)'}",
        f"   value: {item.get('value') if item.get('value') is not None else ''}",
        f"   domain: {item.get('domain') or '—'}",
        f"   path: {item.get('path') or '—'}",
        f"   expires: {expires or 'session / не задано'}",
        f"   flags: {', '.join(flags) if flags else 'нет'}",
    ]
    return "\n".join(lines)


def _explain_attrs_help() -> str:
    return (
        "Атрибуты cookie:\n"
        "- HttpOnly: страница не читает cookie через document.cookie, только HTTP.\n"
        "- Secure: cookie уходит только по HTTPS.\n"
        "- SameSite=Lax/Strict/None: когда браузер шлёт cookie на чужой сайт.\n"
        "- Domain и Path: для каких адресов cookie действует.\n"
        "- Expires / Max-Age: срок жизни; без них cookie сессионная."
    )


def explain_cookies(url: str = "", header_text: str = "") -> dict[str, Any]:
    cookies: list[dict[str, Any]] = []
    source = ""
    status = None
    if url:
        url = _check_url(url)
        status, _charset, _body, set_cookies, headers = _http_full(url)
        source = url
        for raw in set_cookies:
            cookies.append(parse_set_cookie(raw))
        cookie_hdr = headers.get("Set-Cookie") or headers.get("set-cookie")
        if cookie_hdr and not set_cookies:
            cookies.append(parse_set_cookie(cookie_hdr))
    elif header_text:
        source = "header"
        chunks = re.split(r"(?i)(?:^|\n)\s*set-cookie:\s*", header_text)
        if len(chunks) == 1:
            chunks = [header_text]
        for chunk in chunks:
            line = chunk.strip()
            if not line or line.lower().startswith("http/"):
                continue
            if line.lower().startswith("cookie:"):
                line = line.split(":", 1)[1].strip()
                for pair in line.split(";"):
                    if "=" in pair:
                        name, value = pair.split("=", 1)
                        cookies.append(
                            {
                                "name": name.strip(),
                                "value": value.strip(),
                                "domain": "",
                                "path": "",
                                "expires": "",
                                "secure": False,
                                "httponly": False,
                                "samesite": "",
                            }
                        )
                continue
            cookies.append(parse_set_cookie(line))
    else:
        raise ValueError("Нужен URL страницы или текст заголовка Set-Cookie / Cookie")

    lines = [f"Источник: {source}"]
    if status is not None:
        lines.append(f"HTTP status: {status}")
    if not cookies:
        lines.append("В этом ответе нет заголовков Set-Cookie.")
    else:
        lines.append(f"Найдено cookie: {len(cookies)}")
        for i, item in enumerate(cookies, 1):
            lines.append(_format_cookie_row(item, i))
    lines.append("")
    lines.append(_explain_attrs_help())
    return {
        "tool": "explain_cookies",
        "text": "\n".join(lines),
        "url": url,
        "cookies": cookies,
        "status": status,
    }


class _ElementFinder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[dict[str, Any]] = []
        self._stack: list[dict[str, Any]] = []
        self.scripts: list[str] = []
        self._in_script = False
        self._script_attrs: dict[str, str] = {}
        self._script_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k: (v or "") for k, v in attrs}
        node = {
            "tag": tag,
            "attrs": attr,
            "text": [],
            "children": [],
        }
        if self._stack:
            self._stack[-1]["children"].append(node)
        self._stack.append(node)
        self.elements.append(node)
        if tag == "script":
            self._in_script = True
            self._script_attrs = attr
            self._script_chunks = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_script:
            src = self._script_attrs.get("src") or ""
            inline = "".join(self._script_chunks).strip()
            if src:
                self.scripts.append(f"script src={src}")
            elif inline:
                self.scripts.append("inline script: " + inline[:400])
            self._in_script = False
        if self._stack:
            self._stack.pop()

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._script_chunks.append(data)
        if self._stack and data:
            self._stack[-1]["text"].append(data)


def _match_selector(node: dict[str, Any], selector: str) -> bool:
    selector = (selector or "").strip()
    if not selector:
        return False
    tag = node["tag"]
    attrs = node["attrs"]
    classes = set((attrs.get("class") or "").split())
    if selector.startswith("#"):
        return attrs.get("id") == selector[1:]
    if selector.startswith("."):
        return selector[1:] in classes
    attr_m = re.fullmatch(r"\[([a-zA-Z0-9_:-]+)(?:=['\"]?([^'\"]+)['\"]?)?\]", selector)
    if attr_m:
        key, val = attr_m.group(1), attr_m.group(2)
        if key not in attrs:
            return False
        return True if val is None else attrs.get(key) == val
    tag_id = re.fullmatch(r"([a-zA-Z0-9]+)#([A-Za-z0-9_\-:.]+)", selector)
    if tag_id:
        return tag == tag_id.group(1).lower() and attrs.get("id") == tag_id.group(2)
    tag_class = re.fullmatch(r"([a-zA-Z0-9]+)\.([A-Za-z0-9_\-]+)", selector)
    if tag_class:
        return tag == tag_class.group(1).lower() and tag_class.group(2) in classes
    if re.fullmatch(r"[a-zA-Z0-9]+", selector):
        return tag == selector.lower()
    needle = selector.lower()
    hay = " ".join(
        [
            tag,
            attrs.get("id") or "",
            attrs.get("class") or "",
            attrs.get("name") or "",
            attrs.get("type") or "",
            " ".join(node.get("text") or []),
        ]
    ).lower()
    return needle in hay


def _node_html(node: dict[str, Any]) -> str:
    attrs = "".join(
        f' {k}="{v}"' if v != "" else f" {k}" for k, v in (node.get("attrs") or {}).items()
    )
    text = " ".join(" ".join(node.get("text") or []).split())
    inner = text
    if not inner and node.get("children"):
        inner = " ".join(_node_html(child) for child in node["children"][:8])
    html = f"<{node['tag']}{attrs}>{inner}</{node['tag']}>"
    return html[:ELEMENT_HTML_MAX]


def inspect_element(url: str = "", selector: str = "", html_text: str = "", path_str: str = "") -> dict[str, Any]:
    source = ""
    raw = html_text or ""
    if path_str:
        path = resolve_allowed(path_str)
        blocked = _blocked_cookie_source(path)
        if blocked and path.suffix.lower() not in {".html", ".htm"}:
            raise ValueError(blocked)
        raw = path.read_text(encoding="utf-8", errors="replace")
        source = str(path)
    elif url:
        url = _check_url(url)
        _status, charset, body, _cookies, _headers = _http_full(url)
        raw = body.decode(charset, "replace")
        source = url
    if not raw:
        raise ValueError("Нужен URL, HTML-файл или разметка страницы")
    if not selector:
        raise ValueError("Нужен селектор элемента: CSS вроде #send, button, .chip или текст кнопки")

    parser = _ElementFinder()
    parser.feed(raw)
    matches = [node for node in parser.elements if _match_selector(node, selector)]
    lines = [f"Источник: {source}", f"Селектор: {selector}", f"Совпадений: {len(matches)}"]
    shown = matches[:8]
    for i, node in enumerate(shown, 1):
        attrs = node.get("attrs") or {}
        lines.append("")
        lines.append(f"{i}. <{node['tag']}>")
        if attrs:
            lines.append("   attrs: " + json.dumps(attrs, ensure_ascii=False))
        handlers = {k: v for k, v in attrs.items() if k.lower().startswith("on")}
        if handlers:
            lines.append("   inline handlers: " + json.dumps(handlers, ensure_ascii=False))
        lines.append("   html: " + _node_html(node))
        nearby = []
        parent_bits = []
        for child in (node.get("children") or [])[:6]:
            nearby.append(_node_html(child)[:200])
        if nearby:
            lines.append("   children: " + " | ".join(nearby)[:NEARBY_MAX])
        if parent_bits:
            lines.append("   nearby: " + " | ".join(parent_bits))
    if parser.scripts:
        lines.append("")
        lines.append("Связанные скрипты:")
        for item in parser.scripts[:12]:
            lines.append("- " + item)
    if not matches:
        lines.append("Элемент не найден. Попробуйте другой селектор или id.")
    return {
        "tool": "inspect_element",
        "text": "\n".join(lines),
        "url": url,
        "path": path_str,
        "selector": selector,
        "count": len(matches),
    }


def inspect_url(url: str) -> dict[str, Any]:
    url = _check_url(url)
    status, charset, body, set_cookies, headers = _http_full(url)
    raw = body.decode(charset, "replace")
    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
    title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""
    cookies = [parse_set_cookie(item) for item in set_cookies]
    parser = _ElementFinder()
    try:
        parser.feed(raw)
    except Exception:
        pass
    tags: dict[str, int] = {}
    ids = []
    for node in parser.elements:
        tags[node["tag"]] = tags.get(node["tag"], 0) + 1
        eid = (node.get("attrs") or {}).get("id")
        if eid and eid not in ids:
            ids.append(eid)
    lines = [
        f"URL: {url}",
        f"Status: {status}",
        f"Title: {title or '—'}",
        f"Content-Type: {headers.get('Content-Type') or headers.get('content-type') or '—'}",
        f"Set-Cookie count: {len(cookies)}",
    ]
    if cookies:
        lines.append("Cookies from this response:")
        for i, item in enumerate(cookies, 1):
            lines.append(_format_cookie_row(item, i))
    else:
        lines.append("Этот ответ не выставил Set-Cookie.")
    lines.append("")
    lines.append("Разметка:")
    lines.append("tags: " + ", ".join(f"{k}:{v}" for k, v in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))[:20]))
    if ids:
        lines.append("ids: " + ", ".join(ids[:30]))
    if parser.scripts:
        lines.append("scripts:")
        for item in parser.scripts[:10]:
            lines.append("- " + item)
    snippet = re.sub(r"\s+", " ", raw)[:1500]
    lines.append("")
    lines.append("HTML snippet:")
    lines.append(snippet)
    lines.append("")
    lines.append(_explain_attrs_help())
    return {
        "tool": "inspect_url",
        "text": "\n".join(lines),
        "url": url,
        "status": status,
        "title": title,
        "cookies": cookies,
    }


def parse_netscape_cookies(text: str) -> list[dict[str, Any]]:
    cookies: list[dict[str, Any]] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip("\n")
        if not line.strip():
            continue
        httponly = False
        if line.startswith("#HttpOnly_"):
            httponly = True
            line = line[len("#HttpOnly_") :]
        elif line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            parts = re.split(r"\s+", line.strip())
        if len(parts) < 7:
            continue
        domain, flag, path, secure, expiration, name, value = parts[:7]
        cookies.append(
            {
                "domain": domain,
                "include_subdomains": str(flag).upper() == "TRUE",
                "path": path,
                "secure": str(secure).upper() == "TRUE",
                "expires": expiration,
                "name": name,
                "value": value,
                "httponly": httponly,
                "format": "netscape",
            }
        )
    return cookies


def _cookie_from_json_obj(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    name = item.get("name") or item.get("Name") or item.get("key")
    if name is None and "value" not in item and "Value" not in item:
        return None
    expires = (
        item.get("expires")
        or item.get("expiration")
        or item.get("expirationDate")
        or item.get("expiry")
        or item.get("Expires")
        or ""
    )
    return {
        "name": str(name or ""),
        "value": "" if item.get("value") is None and item.get("Value") is None else str(item.get("value", item.get("Value", ""))),
        "domain": str(item.get("domain") or item.get("Domain") or item.get("host") or ""),
        "path": str(item.get("path") or item.get("Path") or ""),
        "expires": expires,
        "secure": bool(item.get("secure") or item.get("Secure") or item.get("isSecure")),
        "httponly": bool(item.get("httpOnly") or item.get("httponly") or item.get("HttpOnly") or item.get("isHttpOnly")),
        "samesite": str(item.get("sameSite") or item.get("samesite") or item.get("SameSite") or ""),
        "format": "json",
    }


def parse_json_cookies(text: str) -> list[dict[str, Any]]:
    data = json.loads(text)
    rows: list[Any]
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        if isinstance(data.get("cookies"), list):
            rows = data["cookies"]
        elif isinstance(data.get("Cookies"), list):
            rows = data["Cookies"]
        else:
            rows = [data]
    else:
        raise ValueError("JSON cookies должен быть массивом или объектом с полем cookies")
    cookies = []
    for item in rows:
        parsed = _cookie_from_json_obj(item)
        if parsed:
            cookies.append(parsed)
    return cookies


def _looks_like_netscape(text: str) -> bool:
    head = (text or "")[:200].lower()
    if "netscape http cookie file" in head:
        return True
    for line in (text or "").splitlines():
        if line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            return True
    return False


def read_cookie_file(path_str: str) -> dict[str, Any]:
    path = resolve_allowed(path_str)
    blocked = _blocked_cookie_source(path)
    if blocked:
        raise ValueError(blocked)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Файл cookie не найден: {path}")
    raw = path.read_bytes()
    if len(raw) > COOKIE_FILE_MAX:
        raise ValueError("Файл cookie слишком большой")
    if b"\x00" in raw[:4096]:
        raise ValueError("Это бинарный файл. Нужен текстовый Netscape cookies.txt или JSON.")
    text = raw.decode("utf-8", "replace")
    cookies: list[dict[str, Any]] = []
    fmt = ""
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        cookies = parse_json_cookies(text)
        fmt = "json"
    elif _looks_like_netscape(text):
        cookies = parse_netscape_cookies(text)
        fmt = "netscape"
    else:
        try:
            cookies = parse_json_cookies(text)
            fmt = "json"
        except Exception as exc:
            raise ValueError(
                "Не распознал формат. Нужен Netscape HTTP Cookie File или JSON со списком cookie."
            ) from exc
    lines = [
        f"Файл: {path}",
        f"Формат: {fmt}",
        f"Cookie: {len(cookies)}",
        "Значения показаны полностью, потому что это файл, который вы сами дали.",
    ]
    for i, item in enumerate(cookies, 1):
        lines.append(_format_cookie_row(item, i))
        if item.get("include_subdomains") is not None:
            lines.append(f"   include_subdomains: {item.get('include_subdomains')}")
    if not cookies:
        lines.append("В файле не нашлось ни одной cookie.")
    lines.append("")
    lines.append(_explain_attrs_help())
    return {
        "tool": "read_cookies",
        "text": "\n".join(lines),
        "path": str(path),
        "format": fmt,
        "cookies": cookies,
        "file": {"path": str(path), "name": path.name},
    }


def looks_like_cookie_file(path: Path) -> bool:
    name = path.name.lower()
    if name in {"cookies.txt", "cookie.txt"} or name.endswith(".cookies.txt"):
        return True
    if path.suffix.lower() in {".txt", ".json", ".cookies"}:
        try:
            sample = path.read_text(encoding="utf-8", errors="replace")[:400]
        except Exception:
            return False
        low = sample.lower()
        if "netscape http cookie file" in low:
            return True
        if path.suffix.lower() == ".json" and ("cookie" in low or '"name"' in low):
            return True
        if _looks_like_netscape(sample):
            return True
    return False
