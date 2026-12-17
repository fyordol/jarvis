"""Клик по подписи: UI-дерево → OCR/пиксель → Tab+Enter / Ctrl+F → скрин «хз»."""
from __future__ import annotations

import time
from typing import Optional

from core.config import get
from desktop.ui_intents import expand_queries, strip_filler

CLICK_PREFIXES = (
    "нажми на ",
    "кликни по ",
    "кликни ",
    "клик по ",
    "выбери ",
)
_MULTI = (" и напиши", " и введи", " потом ", " затем ", " и нажми")


def is_click_command(command: str) -> bool:
    low = (command or "").strip().lower()
    if not low:
        return False
    if any(s in low for s in _MULTI):
        return False
    return any(low.startswith(p) for p in CLICK_PREFIXES)


def click_target_of(command: str) -> str:
    low = (command or "").strip().lower()
    for prefix in CLICK_PREFIXES:
        if low.startswith(prefix):
            return strip_filler(low[len(prefix):])
    return strip_filler(low)


def _tab_limit() -> int:
    return max(4, int(get("click.tab_limit", 16)))


def _recover() -> bool:
    return bool(get("click.recover", True))


def _click_xy(x: int, y: int) -> None:
    from control.mouse import move_and_click
    from desktop.vision import invalidate_shot_cache

    move_and_click(int(x), int(y))
    invalidate_shot_cache()
    time.sleep(float(get("timing.after_click", 0.12)))


def _fg_title() -> str:
    from desktop.ui_tree import foreground_title

    return foreground_title()


def _title_changed(before: str) -> bool:
    time.sleep(0.45)
    now = _fg_title()
    if not before or not now:
        return now != before
    return now.strip().lower() != before.strip().lower()


def _find_enter(target: str) -> bool:
    if not get("click.find_enter", True):
        return False
    query = strip_filler(target)
    if len(query) < 2:
        return False
    from control.keyboard import hotkey, press, write

    before = _fg_title()
    hotkey("ctrl", "f")
    time.sleep(0.18)
    write(query)
    time.sleep(0.2)
    press("enter")
    time.sleep(0.15)
    press("esc")
    time.sleep(0.12)
    press("enter")
    time.sleep(0.25)
    if _title_changed(before):
        print(f"Клик-путь: Ctrl+F+Enter «{query}»")
        return True
    return False


def _tab_enter(target: str) -> bool:
    from control.keyboard import press
    from desktop.ui_tree import focused_matches

    before = _fg_title()
    queries = expand_queries(target)
    for i in range(_tab_limit()):
        press("tab")
        time.sleep(0.08)
        if focused_matches(queries):
            press("enter")
            time.sleep(0.25)
            print(f"Клик-путь: Tab×{i + 1}+Enter «{target}»")
            return True
    if _title_changed(before):
        return True
    return False


def _pixel_click(target: str) -> Optional[tuple[int, int, str]]:
    from desktop.ocr import find_text_ocr
    from desktop.vision import find_screen_object

    result = find_screen_object(target)
    coords = result.get("coords") if result else None
    reason = str((result or {}).get("reason") or "")
    if coords:
        return int(coords[0]), int(coords[1]), reason or "vision"
    for q in expand_queries(target)[:6]:
        ocr = find_text_ocr(q)
        if ocr:
            return int(ocr[0]), int(ocr[1]), f"OCR {q}"
    return None


def click_with_recovery(target: str) -> dict:
    """Именованный клик с запасными путями. Не только слепые координаты."""
    target = strip_filler(target or "")
    if not target:
        return {"ok": False, "need_screen": True, "method": "", "result": "что кликнуть?"}

    from desktop.ui_tree import find_ui_element
    try:
        from ui.stage import log_step, set_stage

        set_stage("click", target, progress=-1, step=f"клик «{target}»")
    except Exception:
        log_step = lambda *_a, **_k: None  # noqa: E731

    before = _fg_title()
    uia = find_ui_element(target)
    if uia and uia.get("coords"):
        x, y = uia["coords"]
        _click_xy(x, y)
        log_step(f"UI-дерево «{target}»")
        return {
            "ok": True,
            "need_screen": False,
            "method": "uia",
            "result": f"Нажал «{target}» (UI-дерево)",
        }

    pixel = _pixel_click(target)
    if pixel:
        x, y, why = pixel
        _click_xy(x, y)
        missed = False
        if _recover():
            time.sleep(0.35)
            still = find_ui_element(target)
            if still and still.get("coords") and not _title_changed(before):
                missed = True
                print(f"Клик-путь: пиксель мимо ({why}), пробую клавиши")
        if not missed:
            return {
                "ok": True,
                "need_screen": False,
                "method": "pixel",
                "result": f"Нажал «{target}» ({why})",
            }

    if _recover():
        if _find_enter(target):
            return {
                "ok": True,
                "need_screen": False,
                "method": "find_enter",
                "result": f"Нажал «{target}» (поиск на странице + Enter)",
            }
        if _tab_enter(target):
            return {
                "ok": True,
                "need_screen": False,
                "method": "tab_enter",
                "result": f"Нажал «{target}» (Tab+Enter)",
            }

    return {
        "ok": False,
        "need_screen": True,
        "method": "screen",
        "result": f"не попал по «{target}» — нужен скрин",
    }


def handle_click_command(command: str) -> str:
    target = click_target_of(command)
    hit = click_with_recovery(target)
    if hit["ok"]:
        return str(hit["result"])
    try:
        from ui.bus import save_screenshot

        save_screenshot()
    except Exception as exc:
        print("скрин после промаха:", exc)
    return str(hit["result"])


def try_click_command(command: str) -> Optional[str]:
    if not is_click_command(command):
        return None
    try:
        return handle_click_command(command)
    except Exception as exc:
        return f"Клик не вышел: {exc}"
