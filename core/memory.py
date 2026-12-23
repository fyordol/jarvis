"""Память: заметки о пользователе, недавний диалог и фоновые задачи в одном JSON."""
from __future__ import annotations

import json
import threading
from typing import Any, Callable

from core.config import get
from core.paths import LEGACY_MEMORY, MEMORY_FILE

SEED_NOTES = [
    "Браузер пользователя — Яндекс Браузер.",
    "Город — Мытищи.",
    "Электронный дневник с домашними заданиями: https://authedu.mosreg.ru/diary/homeworks/homeworks",
    "Решения домашки и черновики клади в Documents/Jarvis и показывай слева.",
]

_lock = threading.RLock()


def _read() -> dict:
    for path in (MEMORY_FILE, LEGACY_MEMORY):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _old_macros(data: dict) -> list[str]:
    notes = []
    for item in data.get("patterns") or []:
        action = item.get("action")
        if item.get("kind") not in ("command", "macro") or not action:
            continue
        steps = ", ".join(map(str, action)) if isinstance(action, list) else str(action)
        notes.append(f"Когда говорю «{item.get('phrase', '')}», делай: {steps}")
    return notes


def load() -> dict:
    with _lock:
        data = _read()
        if "notes" not in data:
            data["notes"] = SEED_NOTES + _old_macros(data)
        data.setdefault("history", [])
        data.setdefault("jobs", [])
        data.setdefault("recent_files", [])
        return data


def update(change: Callable[[dict], Any]) -> Any:
    """Прочитать, изменить и атомарно записать под одним замком."""
    with _lock:
        data = load()
        result = change(data)
        tmp = MEMORY_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(MEMORY_FILE)
        return result


def notes() -> list[str]:
    return list(load()["notes"])


def remember(note: str) -> str:
    note = note.strip()
    if not note:
        return "пустая заметка"

    def change(data: dict) -> str:
        if note not in data["notes"]:
            data["notes"].append(note)
        return f"запомнил: {note}"

    return update(change)


def forget(query: str) -> str:
    needle = query.strip().lower()
    if not needle:
        return "что забыть?"

    def change(data: dict) -> str:
        kept = [n for n in data["notes"] if needle not in n.lower()]
        removed = len(data["notes"]) - len(kept)
        data["notes"] = kept
        return f"забыл заметок: {removed}"

    return update(change)


def add_history(user: str, assistant: str) -> None:
    def change(data: dict) -> None:
        data["history"].append({"user": user.strip(), "assistant": str(assistant).strip()[:600]})
        del data["history"][: -int(get("memory.history_max", 20))]

    update(change)


def history(n: int = 6) -> list[dict]:
    return list(load()["history"][-n:])
