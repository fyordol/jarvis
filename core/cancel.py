"""Отмена текущей команды по «стоп»: флаг, проверка и прерываемое ожидание."""
from __future__ import annotations

import threading
from typing import Callable

STOP_WORDS = (
    "стоп", "стой", "хватит", "отмена", "отмени", "остановись", "остановка",
    "прекрати", "харэ", "харе", "stop",
)


class Cancelled(BaseException):
    """BaseException, чтобы общие `except Exception` по пути не глотали отмену."""


_flag = threading.Event()
_hooks: list[Callable[[], None]] = []
_hooks_lock = threading.Lock()


def is_stop_phrase(text: str) -> bool:
    words = (text or "").lower().replace("ё", "е").strip(" .,!?").split()
    if not words or len(words) > 3:
        return False
    return words[0].strip(".,!?") in STOP_WORDS


def request() -> None:
    _flag.set()
    with _hooks_lock:
        hooks = list(_hooks)
    for hook in hooks:
        try:
            hook()
        except Exception as exc:
            print("отмена:", exc)


def clear() -> None:
    _flag.clear()
    with _hooks_lock:
        _hooks.clear()


def requested() -> bool:
    return _flag.is_set()


def check() -> None:
    if _flag.is_set():
        raise Cancelled()


def sleep(seconds: float) -> None:
    if _flag.wait(max(0.0, seconds)):
        raise Cancelled()


def on_cancel(hook: Callable[[], None]) -> Callable[[], None]:
    with _hooks_lock:
        _hooks.append(hook)

    def remove() -> None:
        with _hooks_lock:
            if hook in _hooks:
                _hooks.remove(hook)

    return remove
