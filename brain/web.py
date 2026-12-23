"""Поиск в сети и чтение страницы текстом."""
from __future__ import annotations

import html
import re
import subprocess
import tempfile
import urllib.parse
from pathlib import Path

import requests

from core.config import get
from core.proc import run as run_hidden
from desktop.apps import chrome_exe

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}


def _plain(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg|head|nav|footer).*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def fetch(url: str, limit: int = 12000) -> str:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    response = requests.get(url, headers=UA, timeout=15)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or response.encoding
    text = response.text
    if "html" in response.headers.get("Content-Type", "html"):
        text = _plain(text)
    return text[:limit] or "страница пустая"


def _headless_dom(url: str) -> str:
    exe = chrome_exe()
    if not exe:
        return ""
    profile = Path(tempfile.gettempdir()) / "jarvis-headless"
    result = run_hidden(
        [exe, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-agent={UA['User-Agent']}",
         f"--user-data-dir={profile}", "--lang=ru", "--dump-dom", url],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=int(get("search.headless_timeout_sec", 20)),
    )
    return result.stdout


def search(query: str) -> str:
    """Выдача DuckDuckGo: ссылка, заголовок, сниппет. Подробности агент берёт через fetch."""
    url = "https://html.duckduckgo.com/html/?kl=ru-ru&q=" + urllib.parse.quote(query)
    try:
        dom = requests.get(url, headers=UA, timeout=8).text
        if "result__a" not in dom:
            dom = _headless_dom(url)
    except (requests.RequestException, subprocess.TimeoutExpired, OSError) as exc:
        return f"поиск недоступен: {exc}"
    blocks = re.findall(
        r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', dom, re.S
    )
    lines = []
    for href, title, snippet in blocks[:8]:
        if "uddg=" in href:
            href = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [href])[0]
        lines.append(f"- {_plain(title)}: {_plain(snippet)} ({href})")
    return "\n".join(lines) or "ничего не нашёл; открой поиск в браузере и посмотри на экран"
