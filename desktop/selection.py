"""Что пользователь выделил в активном окне: файлы, папки (Проводник, рабочий стол) или текст."""
from __future__ import annotations

import ctypes
import os
import struct
import time
from dataclasses import dataclass
from typing import Optional

MARKERS = (
    "выдел", "этот", "этого", "этому", "этим", "эту", "этой", "эти", "этих",
    "это ", "отсюда", "из него", "из неё", "из нее", "оттуда",
)
TERMINALS = {
    "windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe",
    "openconsole.exe", "wezterm-gui.exe", "alacritty.exe",
}
TEXT_LIMIT = 6000


@dataclass
class Selection:
    paths: list[str]
    text: str
    app: str
    title: str


_current: Optional[Selection] = None


def mentions_selection(command: str) -> bool:
    low = f" {(command or '').lower()} "
    return any(m in low for m in MARKERS)


def current() -> Optional[Selection]:
    return _current


def set_current(sel: Optional[Selection]) -> None:
    global _current
    _current = sel


def _open_clipboard() -> bool:
    import win32clipboard

    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            return True
        except Exception:
            time.sleep(0.03)
    return False


def _read_clipboard() -> tuple[Optional[str], Optional[list[str]]]:
    import win32clipboard
    import win32con

    if not _open_clipboard():
        return None, None
    try:
        files = None
        text = None
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_HDROP):
            files = [str(p) for p in win32clipboard.GetClipboardData(win32con.CF_HDROP)]
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            text = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
        return text, files
    finally:
        win32clipboard.CloseClipboard()


def _drop_files(paths: list[str]) -> bytes:
    body = ("\0".join(paths) + "\0\0").encode("utf-16-le")
    return struct.pack("<IiiII", 20, 0, 0, 0, 1) + body


def _write_clipboard(text: Optional[str], files: Optional[list[str]]) -> None:
    import win32clipboard
    import win32con

    if text is None and not files:
        return
    if not _open_clipboard():
        return
    try:
        win32clipboard.EmptyClipboard()
        if files:
            win32clipboard.SetClipboardData(win32con.CF_HDROP, _drop_files(files))
        if text is not None:
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()


def _foreground() -> tuple[str, str]:
    import psutil
    import win32gui
    import win32process

    hwnd = win32gui.GetForegroundWindow()
    title = win32gui.GetWindowText(hwnd) or ""
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        exe = psutil.Process(pid).name().lower()
    except Exception:
        exe = ""
    return exe, title


def capture() -> Optional[Selection]:
    """Копирует выделение активного окна и возвращает буфер как был. None — ничего не выделено."""
    from control.keyboard import hotkey

    exe, title = _foreground()
    if title.strip().lower() == "jarvis":
        return None
    old_text, old_files = _read_clipboard()
    seq = ctypes.windll.user32.GetClipboardSequenceNumber()
    if exe in TERMINALS:
        hotkey("ctrl", "insert")
    else:
        hotkey("ctrl", "c")
    end = time.monotonic() + 0.6
    while ctypes.windll.user32.GetClipboardSequenceNumber() == seq and time.monotonic() < end:
        time.sleep(0.02)
    if ctypes.windll.user32.GetClipboardSequenceNumber() == seq:
        return None
    time.sleep(0.05)
    text, files = _read_clipboard()
    _write_clipboard(old_text, old_files)
    if files:
        return Selection(paths=files, text="", app=exe, title=title)
    if text and text.strip():
        return Selection(paths=[], text=text, app=exe, title=title)
    return None


def format_for_prompt(sel: Optional[Selection]) -> str:
    if sel is None:
        return ""
    where = f"в окне «{sel.title}»" if sel.title else "в активном окне"
    lines = [f"Выделено пользователем {where}. «это/этот/этого/выделенное» в задаче — вот это:"]
    if sel.paths:
        for p in sel.paths[:20]:
            kind = "папка" if os.path.isdir(p) else "файл"
            lines.append(f"- {kind}: {p.replace(os.sep, '/')}")
        if len(sel.paths) > 20:
            lines.append(f"- и ещё {len(sel.paths) - 20}")
        return "\n".join(lines)
    text = sel.text
    if len(text) > TEXT_LIMIT:
        text = text[:TEXT_LIMIT] + "\n… (обрезано)"
    lines.append("<<<\n" + text + "\n>>>")
    return "\n".join(lines)
