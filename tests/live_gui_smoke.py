import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from control.media import _focus_win32
from core.proc import popen
from desktop.click_path import click_with_recovery
from desktop.ui_tree import foreground_title
from skills.search import chrome_exe


def api(text: str, timeout: int = 60) -> dict:
    req = urllib.request.Request(
        "http://127.0.0.1:8765/api/command",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def main() -> None:
    p = Path.home() / "Documents" / "jarvis-scratch" / "greeter.py"
    p.write_text("print('hello fyordol')\n", encoding="utf-8")
    patch = api("замени в файле greeter.py hello fyordol на Hello, fyordol!", 30)
    print("PATCH", json.dumps(patch, ensure_ascii=False)[:800])
    assert "Hello, fyordol!" in (patch.get("result") or ""), patch

    exe = chrome_exe()
    if not exe:
        raise SystemExit("нет Chrome")
    popen([exe, "https://example.com/"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3.0)
    _focus_win32("example") or _focus_win32("chrome")
    time.sleep(0.4)
    before = foreground_title()
    print("TITLE before", before)
    api_hit = api("кликни Learn more", 50)
    print("API CLICK", json.dumps(api_hit, ensure_ascii=False)[:800])
    time.sleep(1.2)
    after = foreground_title()
    print("TITLE after", after)
    blob = f"{after} {api_hit.get('result') or ''}".lower()
    if api_hit.get("ok") and ("iana" in after.lower() or "нажал" in blob):
        print("GUI ok")
        return
    print("API click weak, library recovery")
    hit = click_with_recovery("Learn more")
    print("CLICK", json.dumps(hit, ensure_ascii=False))
    time.sleep(1.0)
    print("TITLE final", foreground_title())


if __name__ == "__main__":
    main()
