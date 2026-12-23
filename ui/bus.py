"""Шина для внешнего агента: JSON-шаги → мгновенное исполнение без модели. Скрин только на «хз»."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from brain.reflex import quick
from control.keyboard import hotkey, write
from control.mouse import double_click, move_and_click, right_click
from core import cancel
from core.config import get
from core.paths import BUS_DIR
from desktop import screen, ui_tree

INBOX = BUS_DIR / "inbox.json"
RESULT = BUS_DIR / "result.json"
SCREEN = screen.SCREEN

NEED_SCREEN_TOKENS = {
    "хз", "не знаю", "idk", "hz", "?", "скрин", "screenshot", "screen", "wait_screen", "нужен скрин",
}
CLICK_RE = re.compile(
    r"^(?P<kind>кликни|клик|click|двойной клик|правый клик)\s+"
    r"(?P<x>\d+(?:\.\d+)?)\s*[, ]\s*(?P<y>\d+(?:\.\d+)?)$",
    re.IGNORECASE,
)
NAMED_CLICK_RE = re.compile(r"^(?:кликни по|кликни|нажми на|выбери)\s+(?P<name>.+)$", re.IGNORECASE)
WAIT_RE = re.compile(r"^(?:жди|wait|sleep)\s+(?P<sec>\d+(?:[.,]\d+)?)$", re.IGNORECASE)
HOTKEY_RE = re.compile(r"^(?:hotkey|хоткей|комбо)\s+(?P<keys>.+)$", re.IGNORECASE)
TYPE_RE = re.compile(r"^напиши\s+(?P<text>.+)$", re.IGNORECASE | re.DOTALL)
FIND_RE = re.compile(r"^найди\s+(?P<query>.+)$", re.IGNORECASE)
FAIL_MARKERS = ("не нашёл", "не запущен", "файл не найден", "не знаю")

_last_shot: dict[str, int] = {}
_watcher_started = False


def save_screenshot() -> dict[str, Any]:
    _, width, height, screen_w, screen_h = screen.capture()
    _last_shot.update(
        image_width=width, image_height=height, screen_width=screen_w, screen_height=screen_h
    )
    return {**_last_shot, "path": str(SCREEN)}


def _click_at(x: float, y: float, kind: str) -> str:
    if _last_shot:
        x, y = screen.to_screen(
            x, y,
            (_last_shot["image_width"], _last_shot["image_height"]),
            (_last_shot["screen_width"], _last_shot["screen_height"]),
        )
    action = {"двойной клик": double_click, "правый клик": right_click}.get(kind, move_and_click)
    action(int(x), int(y))
    return f"Клик {int(x)},{int(y)}"


def _step_from_obj(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if not isinstance(item, dict):
        return str(item)
    if item.get("хз") or item.get("screen") or item.get("need_screen"):
        return "хз"
    for key, verb in (("click", "клик"), ("dblclick", "двойной клик"), ("rightclick", "правый клик")):
        if key in item:
            return f"{verb} {item[key][0]} {item[key][1]}"
    if "wait" in item:
        return f"жди {item['wait']}"
    for key in ("cmd", "step"):
        if key in item:
            return str(item[key]).strip()
    return json.dumps(item, ensure_ascii=False)


def parse_payload(raw: Any) -> tuple[str, list[str]]:
    if isinstance(raw, list):
        return "", [s for s in map(_step_from_obj, raw) if s]
    if not isinstance(raw, dict):
        raise ValueError("нужен JSON-массив шагов или объект с steps")
    steps = raw.get("steps") or raw.get("commands") or raw.get("plan") or []
    if isinstance(steps, str):
        steps = [steps]
    goal = str(raw.get("goal") or raw.get("text") or raw.get("command") or "")
    return goal, [s for s in map(_step_from_obj, steps) if s]


def _run_step(step: str) -> Optional[str]:
    """None — шаг не понят, внешнему агенту нужен скрин."""
    if m := CLICK_RE.match(step):
        return _click_at(float(m["x"]), float(m["y"]), m["kind"].lower())
    if m := WAIT_RE.match(step):
        seconds = float(m["sec"].replace(",", "."))
        cancel.sleep(min(seconds, 5.0))
        return f"Подождал {seconds} с"
    if m := HOTKEY_RE.match(step):
        keys = [k for k in re.split(r"[+\s]+", m["keys"].lower()) if k]
        hotkey(*keys)
        return f"Хоткей {'+'.join(keys)}"
    if m := TYPE_RE.match(step):
        write(m["text"])
        return "Напечатал"
    if m := NAMED_CLICK_RE.match(step):
        point = ui_tree.find(m["name"])
        if point:
            move_and_click(*point)
            return f"Клик по «{m['name']}»"
        return quick(step)
    if m := FIND_RE.match(step):
        step = f"загугли {m['query']}"
    return quick(step)


def run_plan(steps: list[str], *, plan_id: str = "", goal: str = "") -> dict[str, Any]:
    from ui.stage import set_stage

    plan_id = plan_id or uuid.uuid4().hex[:12]
    steps = [s.strip() for s in steps if str(s).strip()]
    done: list[dict[str, str]] = []
    need_screen = False
    stopped = ""
    for index, step in enumerate(steps):
        cancel.check()
        print(f"-> Шина: {step}")
        set_stage("click", step, done=index, total=len(steps), step=step)
        if step.lower().rstrip(".!") in NEED_SCREEN_TOKENS:
            result = None
        else:
            result = _run_step(step)
        done.append({"step": step, "result": result or "нужен скрин"})
        if result is None or any(marker in result.lower() for marker in FAIL_MARKERS):
            need_screen = True
            stopped = step
            break
        time.sleep(float(get("bus.step_delay_sec", 0.3)))

    shot = save_screenshot() if need_screen else {}
    texts = [item["result"] for item in done]
    payload = {
        "id": plan_id,
        "ok": not any(marker in t.lower() for t in texts for marker in FAIL_MARKERS),
        "goal": goal,
        "need_screen": need_screen,
        "stopped_at": stopped,
        "results": done,
        "summary": " → ".join(texts) if texts else "Пустой план",
        "screen": shot.get("path"),
        "image_width": shot.get("image_width"),
        "image_height": shot.get("image_height"),
        "screen_width": shot.get("screen_width"),
        "screen_height": shot.get("screen_height"),
    }
    _write_result(payload)
    return payload


def _write_result(payload: dict) -> None:
    BUS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = RESULT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(RESULT)


def ingest(raw: Any) -> dict[str, Any]:
    plan_id = str(raw.get("id") or "") if isinstance(raw, dict) else ""
    goal, steps = parse_payload(raw)
    if not steps:
        raise ValueError("нет шагов")
    return run_plan(steps, plan_id=plan_id, goal=goal)


def _inbox_stable(path: Path) -> bool:
    if not path.is_file():
        return False
    first = (path.stat().st_mtime_ns, path.stat().st_size)
    time.sleep(0.05)
    if not path.is_file():
        return False
    second = (path.stat().st_mtime_ns, path.stat().st_size)
    return first == second and second[1] > 1


def process_inbox() -> Optional[dict[str, Any]]:
    if not _inbox_stable(INBOX):
        return None
    try:
        raw = json.loads(INBOX.read_text(encoding="utf-8-sig"))
    except OSError:
        return None
    except json.JSONDecodeError as exc:
        bad = INBOX.with_name("inbox.bad.json")
        try:
            INBOX.replace(bad)
        except OSError:
            return None
        payload = {"id": "", "ok": False, "need_screen": False, "summary": f"inbox.json не JSON: {exc}", "results": []}
        _write_result(payload)
        print("Шина: битый inbox.json отложен в", bad.name)
        return payload
    try:
        INBOX.unlink(missing_ok=True)
    except OSError:
        return None
    try:
        return ingest(raw)
    except Exception as exc:
        payload = {
            "id": str(raw.get("id") if isinstance(raw, dict) else ""),
            "ok": False,
            "need_screen": False,
            "summary": str(exc),
            "results": [],
        }
        _write_result(payload)
        print("Шина:", exc)
        return payload


def start_bus_watcher(drain) -> None:
    global _watcher_started
    if _watcher_started or not get("bus.enabled", True):
        return
    BUS_DIR.mkdir(parents=True, exist_ok=True)
    _watcher_started = True
    interval = max(int(get("bus.poll_ms", 60)), 30) / 1000.0

    def loop() -> None:
        while True:
            try:
                drain()
            except Exception as exc:
                print("Шина:", exc)
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True, name="jarvis-bus").start()
    print("Шина агента:", INBOX)
