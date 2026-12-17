"""Следит за папкой Загрузки и помнит новые файлы. Не индекс всего диска."""
from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.config import get

INCOMPLETE = {".crdownload", ".tmp", ".part", ".download", ".opdownload", ".!qB"}
SKIP_NAMES = {"desktop.ini", "thumbs.db"}
_LOCK = threading.Lock()
_seen: dict[str, tuple[int, int]] = {}
_recent: list[dict] = []
_started = False


def downloads_dir() -> Path:
    raw = str(get("downloads.folder", "") or "").strip()
    if raw:
        return Path(raw)
    return Path.home() / "Downloads"


def _cap() -> int:
    return max(10, int(get("downloads.remember", 80)))


def _poll_sec() -> float:
    return max(0.8, float(get("downloads.poll_sec", 2)))


def _is_complete(path: Path) -> bool:
    if not path.is_file():
        return False
    name = path.name.lower()
    if name in SKIP_NAMES or name.startswith("."):
        return False
    if path.suffix.lower() in INCOMPLETE:
        return False
    if name.endswith(".crdownload") or name.endswith(".tmp"):
        return False
    return True


def _sig(path: Path) -> Optional[tuple[int, int]]:
    try:
        st = path.stat()
    except OSError:
        return None
    return (int(st.st_mtime_ns), int(st.st_size))


def _entry(path: Path) -> dict:
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = time.time()
    local = datetime.fromtimestamp(mtime)
    return {
        "name": path.name,
        "path": str(path.resolve()),
        "time": local.strftime("%d.%m %H:%M"),
        "ts": mtime,
    }


def _persist() -> None:
    try:
        from core.memory import _load_data, _save_data

        data = _load_data()
        data["recent_downloads"] = list(_recent)[: _cap()]
        _save_data(data)
    except Exception as exc:
        print("Загрузки, память:", exc)


def _load_persisted() -> None:
    global _recent
    try:
        from core.memory import _load_data

        raw = _load_data().get("recent_downloads") or []
    except Exception:
        raw = []
    out = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("path") and item.get("name"):
                out.append(item)
    _recent = out[: _cap()]


def snapshot(folder: Optional[Path] = None) -> int:
    """Запомнить текущие файлы, не считая их новыми."""
    folder = folder or downloads_dir()
    n = 0
    if not folder.is_dir():
        return 0
    with _LOCK:
        for path in folder.iterdir():
            if not _is_complete(path):
                continue
            sig = _sig(path)
            if sig is None:
                continue
            _seen[str(path.resolve())] = sig
            n += 1
    return n


def poll_once(folder: Optional[Path] = None) -> list[dict]:
    folder = folder or downloads_dir()
    fresh: list[dict] = []
    if not folder.is_dir():
        return fresh
    with _LOCK:
        for path in folder.iterdir():
            if not _is_complete(path):
                continue
            sig = _sig(path)
            if sig is None:
                continue
            key = str(path.resolve())
            old = _seen.get(key)
            if old == sig:
                continue
            appeared = old is None
            grew_up = old is not None and old[1] != sig[1]
            _seen[key] = sig
            if appeared or grew_up:
                item = _entry(path)
                _recent.insert(0, item)
                fresh.append(item)
        if len(_recent) > _cap():
            del _recent[_cap():]
    if fresh:
        _persist()
        for item in fresh:
            print(f"Скачал: {item['name']}")
            try:
                from ui.stage import log_step

                log_step(f"скачал {item['name']}")
            except Exception:
                pass
    return fresh


def recent_downloads(limit: int = 15) -> list[dict]:
    poll_once()
    with _LOCK:
        return list(_recent[: max(1, limit)])


def format_recent(limit: int = 15) -> str:
    items = recent_downloads(limit)
    if not items:
        folder = downloads_dir()
        return f"Пока ничего нового. Слежу за {folder}"
    lines = [f"Скачал {len(items)} файл(ов):"]
    for item in items:
        lines.append(f"{item.get('time', '')}  {item['name']}  {item['path']}")
    return "\n".join(lines)


LIST_EXACT = (
    "что я скачал",
    "что скачал",
    "что я качал",
    "новые загрузки",
    "последние загрузки",
    "что в загрузках",
    "покажи загрузки",
    "что скачалось",
)
LIST_PREFIXES = (
    "что я скачал ",
    "что скачал ",
    "новые загрузки ",
    "последние загрузки ",
)


def is_downloads_command(command: str) -> bool:
    low = (command or "").strip().lower().strip(".?!")
    if not low:
        return False
    if low in LIST_EXACT:
        return True
    return any(low.startswith(p) for p in LIST_PREFIXES)


def run_downloads_command(command: str) -> str:
    try:
        from ui.stage import log_step, set_stage

        set_stage("download", "загрузки", progress=-1, step="смотрю загрузки")
    except Exception:
        pass
    low = (command or "").strip().lower()
    n = 15
    for token in low.replace("?", " ").split():
        if token.isdigit():
            n = min(40, max(1, int(token)))
            break
    return format_recent(n)


def try_downloads_command(command: str) -> Optional[str]:
    if not is_downloads_command(command):
        return None
    try:
        return run_downloads_command(command)
    except Exception as exc:
        return f"Загрузки: {exc}"


def start_downloads_watcher() -> None:
    global _started
    if _started:
        return
    if not get("downloads.watch", True):
        return
    _started = True
    _load_persisted()
    n = snapshot()
    print(f"Слежу за загрузками: {downloads_dir()} ({n} уже было)")

    def loop() -> None:
        while True:
            try:
                poll_once()
            except Exception as exc:
                print("Загрузки:", exc)
            time.sleep(_poll_sec())

    threading.Thread(target=loop, daemon=True, name="jarvis-downloads").start()
