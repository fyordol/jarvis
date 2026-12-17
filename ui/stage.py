"""Этап в окне Jarvis: слушаю / думаю / кликаю / качаю / ищу файлы / готово."""
from __future__ import annotations

import threading
import time
from typing import Optional

_LOCK = threading.Lock()
LABELS = {
    "boot": "гружу",
    "listen": "слушаю",
    "think": "думаю",
    "click": "кликаю",
    "download": "качаю",
    "search": "ищу файлы",
    "idle": "готово",
}
_SPECIFIC = {"click", "download", "search", "listen"}
_state = {
    "id": "boot",
    "label": LABELS["boot"],
    "detail": "",
    "progress": -1,
    "done": 0,
    "total": 0,
    "log": [],
}


def infer(command: str) -> str:
    low = (command or "").strip().lower()
    try:
        from desktop.click_path import is_click_command
        from skills.downloads import is_downloads_command
        from skills.files import is_find_file_command

        if is_click_command(low):
            return "click"
        if is_downloads_command(low):
            return "download"
        if is_find_file_command(low):
            return "search"
    except Exception:
        pass
    if low.startswith(("скачай страницу", "скачай сайт")):
        return "download"
    return "think"


def snapshot() -> dict:
    with _LOCK:
        return {
            "id": _state["id"],
            "label": _state["label"],
            "detail": _state["detail"],
            "progress": _state["progress"],
            "done": _state["done"],
            "total": _state["total"],
            "log": list(_state["log"]),
        }


def log_step(text: str) -> None:
    line = (text or "").strip()
    if not line:
        return
    if len(line) > 140:
        line = line[:137] + "…"
    item = {"t": time.strftime("%H:%M:%S"), "text": line}
    with _LOCK:
        log = _state["log"]
        if log and log[-1].get("text") == line:
            return
        log.append(item)
        del log[:-8]


def set_stage(
    stage_id: str,
    detail: str = "",
    *,
    progress: Optional[int] = None,
    done: Optional[int] = None,
    total: Optional[int] = None,
    step: str = "",
) -> None:
    if stage_id not in LABELS:
        stage_id = "think"
    with _LOCK:
        _state["id"] = stage_id
        _state["label"] = LABELS[stage_id]
        if detail is not None:
            _state["detail"] = str(detail)[:160]
        if total is not None:
            _state["total"] = max(0, int(total))
        if done is not None:
            _state["done"] = max(0, int(done))
        if progress is not None:
            _state["progress"] = int(progress)
        elif _state["total"] > 0:
            _state["progress"] = min(100, int(100 * _state["done"] / _state["total"]))
        elif stage_id == "idle":
            _state["progress"] = 100
        elif stage_id == "boot":
            _state["progress"] = -1
        else:
            _state["progress"] = -1
    if step:
        log_step(step)


def from_voice(state: str, text: str = "") -> None:
    s = (state or "").lower()
    if s in ("listening", "recognizing"):
        set_stage("listen", text or "")
        return
    if s == "working":
        with _LOCK:
            current = _state["id"]
        if current not in _SPECIFIC:
            set_stage("think", text or "")
        elif text:
            with _LOCK:
                _state["detail"] = str(text)[:160]
        return
    if s in ("armed", "off"):
        with _LOCK:
            busy_stage = _state["id"] not in ("idle", "boot", "listen")
        if not busy_stage:
            set_stage("idle", "")
        return


def begin_command(command: str) -> None:
    stage = infer(command)
    set_stage(stage, command, done=0, total=0, progress=-1, step=command)


def end_command(result: str = "") -> None:
    set_stage("idle", (result or "")[:160], progress=100)
    if result:
        log_step(result.split("\n")[0][:140])
