"""Прячем консоли дочерних процессов на Windows — иначе они крадут фокус."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = 0x08000000
_patched_popen = False
_patched_bridge = False


def hidden_kwargs(kwargs: dict[str, Any] | None = None) -> dict[str, Any]:
    out = dict(kwargs or {})
    if sys.platform != "win32":
        return out
    out["creationflags"] = int(out.get("creationflags") or 0) | CREATE_NO_WINDOW
    if "startupinfo" not in out:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        out["startupinfo"] = si
    return out


def run(*args, **kwargs):
    return subprocess.run(*args, **hidden_kwargs(kwargs))


def popen(*args, **kwargs):
    return subprocess.Popen(*args, **hidden_kwargs(kwargs))


def hide_console() -> None:
    """Все последующие Popen/run без чёрного окна."""
    global _patched_popen
    if _patched_popen or sys.platform != "win32":
        return
    original = subprocess.Popen

    class HiddenPopen(original):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **hidden_kwargs(kwargs))

    subprocess.Popen = HiddenPopen  # type: ignore[misc]
    _patched_popen = True


def patch_cursor_bridge() -> None:
    """cursor-sdk на Windows падает в os.get_blocking (WinError 10038) и мелькает консолью."""
    global _patched_bridge
    if _patched_bridge:
        return
    hide_console()
    try:
        import cursor_sdk._bridge as bridge
        from cursor_sdk._vendor import resolve_bridge_path
        from cursor_sdk.errors import CursorSDKError
    except Exception:
        return

    orig_launch = bridge.Bridge.launch.__func__

    @classmethod
    def launch(cls, command=None, **kwargs):
        if command is None:
            launcher = Path(resolve_bridge_path())
            node = launcher.parent / "node.exe"
            script = launcher.parent.parent / "dist" / "bin" / "cursor-sdk-bridge.js"
            if node.is_file() and script.is_file():
                command = [str(node), str(script)]
        return orig_launch(cls, command, **kwargs)

    bridge.Bridge.launch = launch

    def _read_discovery(process: subprocess.Popen, timeout: float):
        if process.stderr is None:
            raise CursorSDKError("Bridge process stderr is unavailable")
        box: dict[str, Any] = {"discovery": None, "err": None, "text": ""}

        def reader() -> None:
            try:
                for line in process.stderr:
                    box["text"] += line
                    found = bridge.parse_discovery_line(line)
                    if found is not None:
                        box["discovery"] = found
                        return
            except Exception as exc:
                box["err"] = exc

        thread = threading.Thread(target=reader, daemon=True, name="jarvis-bridge")
        thread.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if box["discovery"] is not None:
                return box["discovery"]
            if box["err"] is not None:
                raise CursorSDKError(str(box["err"])) from box["err"]
            if process.poll() is not None and not thread.is_alive():
                raise CursorSDKError(
                    f"Bridge exited before discovery with status {process.returncode}: {box['text']}"
                )
            thread.join(0.05)
        raise CursorSDKError("Timed out waiting for bridge discovery")

    bridge._read_discovery = _read_discovery
    _patched_bridge = True
