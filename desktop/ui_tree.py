"""Клик по подписи без скриншота: Windows UI Automation."""
from __future__ import annotations

import time
from contextlib import nullcontext
from typing import Optional

from core.config import get

CLICKABLE = {
    "ButtonControl", "HyperlinkControl", "MenuItemControl", "SplitButtonControl", "TabItemControl",
    "ListItemControl", "EditControl", "ComboBoxControl", "CheckBoxControl", "RadioButtonControl",
    "ImageControl", "TreeItemControl", "TextControl",
}


def _score(name: str, want: str) -> float:
    name = name.lower().strip()
    if not name:
        return 0.0
    if name == want:
        return 1.0
    if want in name:
        return 0.9 if len(want) >= 4 else 0.6
    return 0.0


def _walk(ctrl, depth: int, out: list, deadline: float) -> None:
    if depth < 0 or len(out) >= 400 or time.time() > deadline:
        return
    try:
        if ctrl.ControlTypeName in CLICKABLE:
            out.append(ctrl)
        children = ctrl.GetChildren()
    except Exception:
        return
    for child in children:
        _walk(child, depth - 1, out, deadline)


def find(name: str) -> Optional[tuple[int, int]]:
    """Центр элемента активного окна с такой подписью или None."""
    try:
        import uiautomation as auto
    except Exception:
        return None
    # Инструменты агента работают в своих потоках, а UIA требует COM в каждом.
    init = getattr(auto, "UIAutomationInitializerInThread", nullcontext)
    with init():
        return _find(auto, name)


def _find(auto, name: str) -> Optional[tuple[int, int]]:
    want = name.lower().strip()
    if not want:
        return None
    try:
        auto.SetGlobalSearchTimeout(0.05)
        root = auto.GetForegroundControl() or auto.GetRootControl()
    except Exception as exc:
        print("UIA:", exc)
        return None

    controls: list = []
    deadline = time.time() + float(get("screen.uia_timeout_sec", 0.7))
    _walk(root, int(get("screen.uia_depth", 14)), controls, deadline)

    best, best_score = None, 0.0
    for ctrl in controls:
        try:
            score = _score(ctrl.Name or "", want)
            rect = ctrl.BoundingRectangle
        except Exception:
            continue
        if score > best_score and rect.right - rect.left >= 4 and rect.bottom - rect.top >= 4 and rect.right > 0:
            best, best_score = ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2), score
    return best
