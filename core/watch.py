"""Следит за папками (Загрузки, Telegram Desktop) и сообщает о новых файлах."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable, Optional

from core import memory
from core.config import get

INCOMPLETE = {".crdownload", ".tmp", ".part", ".download", ".opdownload", ".!qb"}
SKIP_NAMES = {"desktop.ini", "thumbs.db"}
_started = False


def folders() -> list[Path]:
    raw = get("watch.folders", ["Downloads", "Downloads/Telegram Desktop", "Documents/Telegram Desktop"])
    return [Path(p) if Path(p).is_absolute() else Path.home() / p for p in raw]


def _files(folder: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    if not folder.is_dir():
        return out
    for path in folder.iterdir():
        name = path.name.lower()
        if name in SKIP_NAMES or name.startswith((".", "~$")) or path.suffix.lower() in INCOMPLETE:
            continue
        try:
            if path.is_file():
                out[str(path.resolve())] = path.stat().st_size
        except OSError:
            continue
    return out


def poll(seen: dict[str, int], dirs: list[Path]) -> list[Path]:
    """Новые файлы, чей размер не менялся между двумя опросами."""
    fresh: list[Path] = []
    present: dict[str, int] = {}
    for folder in dirs:
        present.update(_files(folder))
    for key in seen.keys() - present.keys():
        del seen[key]
    for key, size in present.items():
        old = seen.get(key)
        if old == -1:
            continue
        if old == size and size > 0:
            fresh.append(Path(key))
            seen[key] = -1
        else:
            seen[key] = size
    return fresh


def is_interesting(path: Path) -> bool:
    """О таких файлах говорим вслух в чате и открываем слева."""
    extensions = [e.lower().lstrip(".") for e in get("watch.extensions", ["pdf", "docx"])]
    keywords = [k.lower() for k in get("watch.keywords", ["ticket", "билет", "bilet", "exam"])]
    name = path.name.lower()
    return path.suffix.lower().lstrip(".") in extensions or any(k in name for k in keywords)


def _record(path: Path) -> None:
    def change(data: dict) -> None:
        recent = [p for p in data["recent_files"] if p != str(path)]
        recent.insert(0, str(path))
        data["recent_files"] = recent[:20]

    memory.update(change)


def recent(limit: int = 8) -> list[str]:
    return [p for p in memory.load()["recent_files"][:limit] if isinstance(p, str)]


def start(on_new: Callable[[Path], None], dirs: Optional[list[Path]] = None) -> None:
    global _started
    if _started or not get("watch.enabled", True):
        return
    _started = True
    dirs = dirs or folders()
    seen = {key: -1 for folder in dirs for key in _files(folder)}
    interval = max(0.5, float(get("watch.poll_sec", 2)))

    def loop() -> None:
        while True:
            time.sleep(interval)
            try:
                for path in poll(seen, dirs):
                    print("Новый файл:", path)
                    _record(path)
                    on_new(path)
            except Exception as exc:
                print("Слежка за папками:", exc)

    threading.Thread(target=loop, daemon=True, name="jarvis-watch").start()
