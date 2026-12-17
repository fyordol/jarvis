"""Скачать URL, вытащить текст, сжать смысл. Не сниппеты Яндекса."""
from __future__ import annotations

import html
import re
from typing import Optional
from urllib.parse import urlparse

import requests

from core.config import get

PREFIXES = (
    "скачай страницу ",
    "скачай сайт ",
    "прочитай страницу ",
    "прочитай сайт ",
    "суммаризируй ",
    "суммаризируй страницу ",
    "что на странице ",
    "что на сайте ",
    "открой и расскажи ",
    "скачай url ",
    "fetch ",
)
_URL_RE = re.compile(r"(https?://[^\s<>\"']+|(?:www\.)?[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s]*)?)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}

_SUM_SYS = (
    "Сжато по-русски перескажи страницу: о чём она, 2–4 предложения, без воды и без «в этой статье». "
    "Опирайся только на текст."
)


def is_fetch_command(command: str) -> bool:
    low = (command or "").strip().lower()
    if not low:
        return False
    if any(low.startswith(p) for p in PREFIXES):
        return True
    if low.startswith(("прочитай http", "прочитай www", "скачай http")):
        return True
    return False


def extract_url(command: str) -> str:
    m = _URL_RE.search(command or "")
    if not m:
        return ""
    url = m.group(1).rstrip(").,;]")
    if not url.lower().startswith("http"):
        url = "https://" + url
    return url


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg|head|nav|footer).*?</\1>", " ", raw or "")
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def _headless_dom(url: str) -> str:
    import tempfile
    from pathlib import Path

    from skills.search import chrome_exe

    exe = chrome_exe()
    if not exe:
        return ""
    profile = Path(tempfile.gettempdir()) / "jarvis-headless"
    from core.proc import run as run_hidden

    r = run_hidden(
        [
            exe,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            f"--user-agent={UA['User-Agent']}",
            f"--user-data-dir={str(profile)}",
            "--lang=ru",
            "--dump-dom",
            url,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=int(get("brain.headless_timeout_sec", 20)),
    )
    return r.stdout or ""


def fetch_text(url: str) -> tuple[int, str]:
    timeout = int(get("fetch.timeout_sec", 15))
    try:
        r = requests.get(url, headers=UA, timeout=timeout)
        status = r.status_code
        r.encoding = r.apparent_encoding or r.encoding or "utf-8"
        text = html_to_text(r.text)
    except Exception as exc:
        status = 0
        text = ""
        print("fetch:", exc)
    if len(text) < 80:
        try:
            dom = _headless_dom(url)
            if dom:
                text = html_to_text(dom) or text
                status = status or 200
        except Exception as exc:
            print("fetch headless:", exc)
    limit = int(get("fetch.max_chars", 12000))
    if len(text) > limit:
        text = text[:limit]
    return status, text


def summarize_text(url: str, text: str) -> str:
    if not text:
        return "пустая страница"
    try:
        from core.llm import chat_completion

        answer = chat_completion(
            [
                {"role": "system", "content": _SUM_SYS},
                {"role": "user", "content": f"URL: {url}\n\nТекст:\n{text[:6000]}"},
            ],
            role="search",
            temperature=0.2,
            timeout=40,
            max_tokens=220,
        )
        out = re.sub(r"<think>.*?</think>", "", answer or "", flags=re.S).strip()
        if out:
            return out.splitlines()[0] if len(out) < 40 else out
    except Exception as exc:
        print("резюме страницы:", exc)
    return text[: int(get("fetch.summary_chars", 800))]


def fetch_and_summarize(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return "Какой URL?"
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return "Нужен http(s) URL"
    status, text = fetch_text(url)
    if not text:
        return f"Не скачал {url}" + (f" (HTTP {status})" if status else "")
    summary = summarize_text(url, text)
    return f"{url} → HTTP {status}, {len(text)} символов.\n{summary}"


def run_fetch_command(command: str) -> str:
    url = extract_url(command)
    if not url:
        return "Какую страницу скачать? Дай URL."
    return fetch_and_summarize(url)


def try_fetch_command(command: str) -> Optional[str]:
    if not is_fetch_command(command):
        return None
    try:
        return run_fetch_command(command)
    except Exception as exc:
        return f"Страницу не скачал: {exc}"
