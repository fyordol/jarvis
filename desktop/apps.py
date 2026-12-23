"""Открыть и закрыть что угодно: программа, сайт, файл, папка. И окно самого Jarvis."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Optional

from core.config import get
from core.paths import REPO_ROOT
from core.proc import popen
from desktop import files

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    "/usr/local/bin/google-chrome",
]
YANDEX_PATHS = [
    r"C:\Program Files\Yandex\YandexBrowser\Application\browser.exe",
    r"C:\Program Files (x86)\Yandex\YandexBrowser\Application\browser.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Yandex\YandexBrowser\Application\browser.exe"),
]
SITES = {
    "ютуб": "https://youtube.com", "youtube": "https://youtube.com",
    "яндекс": "https://yandex.ru", "гугл": "https://google.com", "вк": "https://vk.com",
    "твич": "https://twitch.tv", "чатгпт": "https://chatgpt.com",
    "github": "https://github.com", "гитхаб": "https://github.com",
}
ALIASES = {
    "дискорд": "discord", "телеграм": "telegram", "телеграмм": "telegram", "телега": "telegram",
    "телегу": "telegram", "тг": "telegram", "стим": "steam", "курсор": "cursor", "спотифай": "spotify",
    "браузер": "яндекс браузер",
}


def chrome_exe() -> Optional[str]:
    return next((p for p in CHROME_PATHS if os.path.isfile(p)), None)


def yandex_exe() -> Optional[str]:
    return next((p for p in YANDEX_PATHS if os.path.isfile(p)), None)


def open_url(url: str) -> None:
    chrome_first = str(get("search.browser", "yandex")).lower() in ("chrome", "хром", "google")
    exe = chrome_exe() if chrome_first else (yandex_exe() or chrome_exe())
    if exe:
        popen([exe, "--new-tab", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def web_search_in_browser(query: str) -> str:
    google = str(get("search.engine", "yandex")).lower() in ("google", "гугл")
    base = "https://www.google.com/search?q=" if google else "https://yandex.ru/search/?text="
    open_url(base + urllib.parse.quote(query))
    return f"ищу «{query}»"


def start_file(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _start_menu() -> list[Path]:
    roots = [os.environ.get("PROGRAMDATA"), os.environ.get("APPDATA")]
    menus = [Path(r) / r"Microsoft\Windows\Start Menu\Programs" for r in roots if r]
    return [lnk for menu in menus if menu.is_dir() for lnk in menu.rglob("*.lnk")]


def find_app(name: str) -> Optional[Path]:
    """Ярлык из «Пуска»: точное имя, потом слово или начало имени."""
    want = name.lower().strip()
    if len(want) < 2:
        return None
    shortcuts = _start_menu()
    for lnk in shortcuts:
        if lnk.stem.lower() == want:
            return lnk
    if len(want) < 4:
        return None
    for lnk in shortcuts:
        stem = lnk.stem.lower()
        if stem.startswith(want) or want in stem.split():
            return lnk
    return None


def open_target(target: str) -> Optional[str]:
    """Что-то известное открывает и отвечает строкой. None — не знаю такого."""
    name = target.strip().strip(".!,")
    low = name.lower()
    if not name:
        return None
    if low.startswith(("http://", "https://")):
        open_url(name)
        return "открыл ссылку"
    low = ALIASES.get(low, low)

    path = files.resolve(name)
    if ("/" in name or "\\" in name or "." in name or low in files.FOLDER_ALIASES) and path.exists():
        start_file(path)
        return f"открыл {path.name}"

    from control.media import focus_running, focus_site

    if low in SITES:
        if not focus_site(low):
            open_url(SITES[low])
        return f"открыл {low}"
    if focus_running(low):
        return f"переключился на {low}"
    shortcut = find_app(low)
    if shortcut:
        start_file(shortcut)
        return f"открыл {low}"
    domain = low.rsplit(".", 1)
    if len(domain) == 2 and " " not in low and domain[1] in {"com", "ru", "net", "org", "io", "dev", "app", "me", "tv", "gg"}:
        open_url("https://" + low)
        return f"открыл {low}"
    return None


def close_app(name: str) -> Optional[str]:
    """Закрывает только программы с известным именем процесса."""
    import psutil

    from control.media import _APP_HINTS

    low = name.lower().strip()
    low = ALIASES.get(low, low)
    parts = (_APP_HINTS.get(low) or {}).get("proc")
    if not parts:
        return None
    closed = False
    for proc in psutil.process_iter(["name"]):
        try:
            if any(p in (proc.info["name"] or "").lower() for p in parts):
                proc.kill()
                closed = True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return f"закрыл {low}" if closed else f"{low} не запущен"


def open_app_window(url: str) -> bool:
    """Окно Jarvis: Chrome в режиме приложения со своим профилем."""
    chrome = chrome_exe()
    if not chrome:
        return False
    profile = REPO_ROOT / ".chrome-app"
    profile.mkdir(exist_ok=True)
    args = [chrome, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1280,820",
            "--window-position=80,40", "--no-first-run", "--no-default-browser-check"]
    kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 1
        kwargs["startupinfo"] = si
    subprocess.Popen(args, **kwargs)
    raise_window_later("JARVIS")
    return True


def raise_window_later(title: str, wait_sec: float = 6.0) -> None:
    def run() -> None:
        from control.media import _focus_win32

        end = time.time() + wait_sec
        while time.time() < end:
            time.sleep(0.4)
            if _focus_win32(title, exact=True):
                return

    threading.Thread(target=run, daemon=False, name="jarvis-raise").start()
