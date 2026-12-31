from __future__ import annotations

import html
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .config import ROOT, WORKSPACE, apply_env

apply_env()

WORKSPACE.mkdir(parents=True, exist_ok=True)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
)
SEARCH_TIMEOUT = 12
FETCH_TIMEOUT = 12
FETCH_MAX_BYTES = 400_000
FETCH_MAX_CHARS = 8_000
READ_MAX_CHARS = 60_000
WRITE_MAX_CHARS = 80_000
RUN_TIMEOUT = 12
RUN_MAX_OUTPUT = 12_000
LIST_MAX_ENTRIES = 200

SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    "__pycache__",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
}
SKIP_PREFIXES = (
    "cache/huggingface",
    "cache/torch",
    "cache/pip",
    "cache/chrome-app",
)

BLOCKED_CMD = re.compile(
    r"""(?ix)
    (?:^|[;&|\n])\s*(?:sudo|diskutil|mkfs|shutdown|reboot|halt|killall|launchctl)\b
    | \brm\s+(-[a-zA-Z]*f[a-zA-Z]*\s+)?(/|/\*|~|/Volumes|/System|/usr|/bin|/sbin|/etc|/var)\b
    | \bdd\s+if=
    | :\(\)\s*\{
    | \bchmod\s+-R\b
    | \bchown\s+-R\b
    | (?:curl|wget)\b[^\n]*\|\s*(?:sh|bash|zsh)
    | >\s*/dev/
    | \bmkfs\.
    | \bnewfs_
    """
)

WRITE_BLOCK_PREFIXES = (".venv", "cache", ".git")


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip += 1
        elif tag in {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._skip:
            self._skip -= 1
        elif tag in {"p", "div", "li", "tr", "h1", "h2", "h3"}:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip and data:
            self._chunks.append(data)

    def text(self) -> str:
        raw = html.unescape("".join(self._chunks))
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r" *\n *", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    data = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
        "Referer": "https://duckduckgo.com/",
    }
    if extra:
        data.update(extra)
    return data


def _http(
    url: str,
    data: bytes | None = None,
    timeout: int = SEARCH_TIMEOUT,
    max_bytes: int = FETCH_MAX_BYTES,
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, data=data, headers=_headers(extra_headers))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read(max_bytes + 1)
        if len(body) > max_bytes:
            body = body[:max_bytes]
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.status, charset, body


def _decode_ddg_url(href: str) -> str:
    href = html.unescape(href or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    parsed = urllib.parse.urlparse(href)
    qs = urllib.parse.parse_qs(parsed.query)
    if "uddg" in qs and qs["uddg"]:
        return qs["uddg"][0]
    return href


def _clean_text(value: str) -> str:
    value = html.unescape(re.sub(r"<[^>]+>", " ", value or ""))
    return " ".join(value.split())


def _parse_ddg_html(page: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    blocks = re.split(r'class="result(?:\s|")', page)
    for block in blocks[1:]:
        link = re.search(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not link:
            continue
        snippet_m = re.search(r'class="result__snippet"[^>]*>(.*?)</(?:a|td|div)', block, re.S)
        url = _decode_ddg_url(link.group(1))
        title = _clean_text(link.group(2))
        snippet = _clean_text(snippet_m.group(1) if snippet_m else "")
        if title and url.startswith("http"):
            results.append({"title": title, "url": url, "snippet": snippet})
    if results:
        return results
    for link in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        url = _decode_ddg_url(link.group(1))
        title = _clean_text(link.group(2))
        if title and url.startswith("http"):
            results.append({"title": title, "url": url, "snippet": ""})
    return results


def _parse_ddg_lite(page: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    links = list(
        re.finditer(
            r'<a[^>]+rel="nofollow"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            page,
            re.S,
        )
    )
    snippets = re.findall(r'class="result-snippet"[^>]*>(.*?)</(?:td|div|span)', page, re.S)
    for i, link in enumerate(links):
        url = _decode_ddg_url(link.group(1))
        title = _clean_text(link.group(2))
        snippet = _clean_text(snippets[i]) if i < len(snippets) else ""
        if title and url.startswith("http") and "duckduckgo.com" not in url:
            results.append({"title": title, "url": url, "snippet": snippet})
    return results


def _search_ddg_html(query: str) -> list[dict[str, str]]:
    payload = urllib.parse.urlencode({"q": query, "b": ""}).encode()
    _status, charset, body = _http(
        "https://html.duckduckgo.com/html/",
        data=payload,
        extra_headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    page = body.decode(charset, "replace")
    if "anomaly" in page.lower() and "result__a" not in page:
        raise RuntimeError("DuckDuckGo HTML отклонил запрос")
    return _parse_ddg_html(page)


def _search_ddg_lite(query: str) -> list[dict[str, str]]:
    payload = urllib.parse.urlencode({"q": query}).encode()
    _status, charset, body = _http(
        "https://lite.duckduckgo.com/lite/",
        data=payload,
        extra_headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    page = body.decode(charset, "replace")
    if "anomaly" in page.lower() and "result-link" not in page and "nofollow" not in page:
        raise RuntimeError("DuckDuckGo Lite отклонил запрос")
    return _parse_ddg_lite(page)


def _search_ddg_get(query: str) -> list[dict[str, str]]:
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
    _status, charset, body = _http(url)
    page = body.decode(charset, "replace")
    return _parse_ddg_html(page)


def _search_bing(query: str) -> list[dict[str, str]]:
    url = "https://www.bing.com/search?q=" + urllib.parse.quote(query)
    _status, charset, body = _http(url, extra_headers={"Referer": "https://www.bing.com/"})
    page = body.decode(charset, "replace")
    results: list[dict[str, str]] = []
    for block in re.finditer(r'<li class="b_algo".*?</li>', page, re.S):
        chunk = block.group(0)
        link = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', chunk, re.S)
        if not link:
            continue
        href = html.unescape(link.group(1))
        title = _clean_text(link.group(2))
        snippet_m = re.search(r"<p[^>]*>(.*?)</p>", chunk, re.S)
        snippet = _clean_text(snippet_m.group(1) if snippet_m else "")
        if title and href.startswith("http") and "bing.com/ck/" not in href:
            results.append({"title": title, "url": href, "snippet": snippet})
    return results


def web_search(query: str, limit: int = 6) -> dict[str, Any]:
    query = (query or "").strip()
    if not query:
        raise ValueError("Для поиска нужен текст запроса")
    errors: list[str] = []
    results: list[dict[str, str]] = []
    source = ""
    for name, fn in (
        ("duckduckgo-html", _search_ddg_html),
        ("duckduckgo-lite", _search_ddg_lite),
        ("duckduckgo-get", _search_ddg_get),
        ("bing", _search_bing),
    ):
        try:
            found = fn(query)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            continue
        if found:
            results = found[: max(1, min(limit, 8))]
            source = name
            break
        errors.append(f"{name}: пусто")
    if not results:
        raise RuntimeError("Поиск не удался: " + "; ".join(errors[:4]))
    lines = [f"Search query: {query}", f"Source: {source}", "Results:"]
    for i, item in enumerate(results, 1):
        lines.append(f"{i}. {item['title']}")
        lines.append(f"   URL: {item['url']}")
        if item.get("snippet"):
            lines.append(f"   {item['snippet']}")
    return {
        "tool": "web_search",
        "text": "\n".join(lines),
        "query": query,
        "source": source,
        "results": results,
    }


def _is_blocked_host(host: str) -> bool:
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        return True
    if host in {"localhost", "127.0.0.1", "::1"}:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ValueError(f"Не удалось разрешить хост {host}: {exc}") from exc
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if ip.is_loopback:
            continue
        if (
            ip.is_private
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return True
    return False


def _check_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValueError("Нужен URL")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Разрешены только http и https")
    if parsed.username or parsed.password:
        raise ValueError("URL с логином и паролем запрещены")
    host = parsed.hostname or ""
    if _is_blocked_host(host):
        raise ValueError("Локальные и частные адреса, кроме 127.0.0.1, закрыты")
    return url


def web_fetch(url: str) -> dict[str, Any]:
    url = _check_url(url)
    try:
        status, charset, body = _http(url, timeout=FETCH_TIMEOUT, max_bytes=FETCH_MAX_BYTES)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} для {url}") from exc
    except Exception as exc:
        raise RuntimeError(f"Не удалось открыть {url}: {exc}") from exc
    raw = body.decode(charset, "replace")
    content_guess = raw.lstrip()[:32].lower()
    if content_guess.startswith("{") or content_guess.startswith("["):
        text = raw[:FETCH_MAX_CHARS]
    elif "<html" in raw[:500].lower() or "<!doctype html" in raw[:200].lower():
        parser = _HTMLText()
        try:
            parser.feed(raw)
            text = parser.text()
        except Exception:
            text = _clean_text(raw)
    else:
        text = raw
    text = text[:FETCH_MAX_CHARS]
    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
    title = _clean_text(title_m.group(1)) if title_m else ""
    summary = f"URL: {url}\nStatus: {status}"
    if title:
        summary += f"\nTitle: {title}"
    summary += "\n\n" + text
    return {
        "tool": "web_fetch",
        "text": summary,
        "url": url,
        "title": title,
        "status": status,
    }


def _rel_under(path: Path, root: Path) -> Path | None:
    try:
        return path.resolve().relative_to(root.resolve())
    except ValueError:
        return None


def resolve_allowed(path_str: str, write: bool = False) -> Path:
    raw = (path_str or "").strip() or "."
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        # Bare names go to the agent workspace; project-relative paths stay in the project.
        if write and ("/" not in raw and "\\" not in raw):
            candidate = WORKSPACE / raw
        else:
            under_workspace = WORKSPACE / raw
            under_root = ROOT / raw
            if write:
                candidate = under_workspace if raw.startswith("agent_workspace") else under_root
                if raw.startswith("agent_workspace/"):
                    candidate = ROOT / raw
            else:
                candidate = under_root if under_root.exists() else under_workspace
    resolved = candidate.resolve()
    if _rel_under(resolved, ROOT) is None and _rel_under(resolved, WORKSPACE) is None:
        raise ValueError("Можно работать только с файлами проекта и agent_workspace")
    rel = _rel_under(resolved, ROOT)
    if write and rel is not None:
        first = rel.parts[0] if rel.parts else ""
        if first in WRITE_BLOCK_PREFIXES:
            raise ValueError("Нельзя писать в служебные папки .venv, cache и .git")
    return resolved


def file_list(path_str: str = "") -> dict[str, Any]:
    path = resolve_allowed(path_str or "agent_workspace")
    if not path.exists():
        raise FileNotFoundError(f"Путь не найден: {path}")
    if path.is_file():
        stat = path.stat()
        text = f"{path} file {stat.st_size} bytes"
        return {"tool": "file_list", "text": text, "path": str(path)}
    entries: list[str] = []
    try:
        children = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except PermissionError as exc:
        raise ValueError(f"Нет доступа: {path}") from exc
    for child in children:
        rel = _rel_under(child, ROOT)
        rel_s = rel.as_posix() if rel is not None else child.name
        if child.name in SKIP_DIR_NAMES or child.name.startswith("._"):
            continue
        if any(rel_s == prefix or rel_s.startswith(prefix + "/") for prefix in SKIP_PREFIXES):
            continue
        kind = "dir" if child.is_dir() else "file"
        extra = ""
        if child.is_file():
            try:
                extra = f" {child.stat().st_size}b"
            except OSError:
                extra = ""
        entries.append(f"{kind:4} {rel_s}{extra}")
        if len(entries) >= LIST_MAX_ENTRIES:
            entries.append("... список обрезан")
            break
    text = f"Listing {path}:\n" + ("\n".join(entries) if entries else "(пусто)")
    return {"tool": "file_list", "text": text, "path": str(path), "entries": entries}


def file_read(path_str: str) -> dict[str, Any]:
    path = resolve_allowed(path_str)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Файл не найден: {path}")
    data = path.read_bytes()
    if b"\x00" in data[:4096]:
        raise ValueError("Это бинарный файл, его нельзя показать как текст")
    text = data.decode("utf-8", "replace")
    clipped = False
    if len(text) > READ_MAX_CHARS:
        text = text[:READ_MAX_CHARS]
        clipped = True
    header = f"File: {path}\n"
    if clipped:
        header += f"(показаны первые {READ_MAX_CHARS} символов)\n"
    return {
        "tool": "file_read",
        "text": header + "\n" + text,
        "path": str(path),
        "file": {"path": str(path), "name": path.name},
    }


def _strip_fences(code: str) -> str:
    code = (code or "").strip()
    fence = re.search(r"```(?:python|py|bash|sh|zsh|shell)?\s*\n(.*?)```", code, re.S | re.I)
    if fence:
        return fence.group(1).strip("\n")
    return code


_PROTOCOL_LINE = re.compile(
    r"^(ACTION|TOOL|FILE|ARG|PATH|URL|QUERY|CODE|CMD|LANG|OP|WIDTH|TEXT|PROMPT)\s*:",
    re.I,
)


def _clean_source(code: str) -> str:
    code = _strip_fences(code)
    lines = code.splitlines()
    if not any(_PROTOCOL_LINE.match(line.strip()) for line in lines):
        return code
    kept: list[str] = []
    started = False
    for line in lines:
        stripped = line.strip()
        if _PROTOCOL_LINE.match(stripped):
            if started:
                break
            continue
        if stripped.startswith("```"):
            continue
        if not started and not stripped:
            continue
        started = True
        kept.append(line)
    cleaned = "\n".join(kept).strip("\n")
    return cleaned or code


def code_write(path_str: str, code: str) -> dict[str, Any]:
    code = _clean_source(code)
    if not code.strip():
        raise ValueError("Нет кода для записи")
    if len(code) > WRITE_MAX_CHARS:
        raise ValueError("Слишком большой файл")
    name = (path_str or "").strip() or "snippet.py"
    path = resolve_allowed(name, write=True)
    if path.exists() and path.is_dir():
        raise ValueError("Это папка, а не файл")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code if code.endswith("\n") else code + "\n", encoding="utf-8")
    return {
        "tool": "code_write",
        "text": f"Wrote {path} ({path.stat().st_size} bytes)\n\n{code}",
        "path": str(path),
        "file": {"path": str(path), "name": path.name},
    }


def _blocked_command(command: str) -> str | None:
    blob = command or ""
    if BLOCKED_CMD.search(blob):
        return "Команда отклонена: опасные или разрушительные действия запрещены"
    lowered = blob.lower()
    for needle in ("sudo ", "diskutil", "rm -rf /", "rm -rf /*", ":(){", "mkfs", "shutdown", "reboot"):
        if needle in lowered:
            return "Команда отклонена: опасные или разрушительные действия запрещены"
    return None


def code_run(
    code: str = "",
    path_str: str = "",
    lang: str = "",
    command: str = "",
) -> dict[str, Any]:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    lang = (lang or "").strip().lower()
    command = (command or "").strip()
    code = _strip_fences(code)
    cwd = WORKSPACE
    env = os.environ.copy()
    env["PWD"] = str(cwd)
    env["HOME"] = str(WORKSPACE)
    env["TMPDIR"] = str(WORKSPACE)

    argv: list[str] | str
    shell = False
    if path_str:
        path = resolve_allowed(path_str)
        if not path.exists():
            raise FileNotFoundError(f"Файл не найден: {path}")
        if path.suffix == ".py" or lang in {"python", "py"}:
            argv = [sys.executable, str(path)]
        else:
            command = f"bash {json.dumps(str(path))}"
            blocked = _blocked_command(command)
            if blocked:
                raise ValueError(blocked)
            argv = command
            shell = True
    elif command or lang in {"shell", "bash", "sh", "zsh"}:
        command = command or code
        blocked = _blocked_command(command)
        if blocked:
            raise ValueError(blocked)
        argv = command
        shell = True
    else:
        if not code.strip():
            raise ValueError("Нужен код, команда или путь к файлу")
        blocked = _blocked_command(code)
        if blocked:
            raise ValueError(blocked)
        argv = [sys.executable, "-c", code]

    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            env=env,
            shell=shell,
            capture_output=True,
            text=True,
            timeout=RUN_TIMEOUT,
        )
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        code_n = proc.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = ((exc.stderr or "") if isinstance(exc.stderr, str) else "") + "\nTimeout"
        code_n = 124
    out = (stdout + (("\n" + stderr) if stderr else "")).strip()
    if len(out) > RUN_MAX_OUTPUT:
        out = out[:RUN_MAX_OUTPUT] + "\n... вывод обрезан"
    text = f"exit: {code_n}\ncwd: {cwd}\n{out or '(нет вывода)'}"
    result: dict[str, Any] = {
        "tool": "code_run",
        "text": text,
        "exit_code": code_n,
        "stdout": stdout[:RUN_MAX_OUTPUT],
        "stderr": stderr[:RUN_MAX_OUTPUT],
    }
    if path_str:
        path = resolve_allowed(path_str)
        result["path"] = str(path)
        result["file"] = {"path": str(path), "name": path.name}
    return result
