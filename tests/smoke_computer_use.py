"""Живой прогон четырёх умений на этой машине."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.proc import run as run_hidden
from skills.code import run_python_file, write_run_fix
from skills.fetch import fetch_and_summarize, fetch_text
from skills.patch import git_diff


def log(title: str, body: str) -> None:
    print("\n===", title, "===")
    print(body[:2000])


def smoke_code() -> str:
    folder = Path.home() / "Documents" / "Jarvis scripts"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "primes.py"
    broken = "print(count)\n"
    path.write_text(broken, encoding="utf-8")
    rc, out = run_python_file(path)
    assert rc != 0, out
    good = (
        "def sieve(n):\n"
        "    a = [True] * (n + 1)\n"
        "    a[0] = a[1] = False\n"
        "    p = 2\n"
        "    while p * p <= n:\n"
        "        if a[p]:\n"
        "            for i in range(p * p, n + 1, p):\n"
        "                a[i] = False\n"
        "        p += 1\n"
        "    return [i for i, ok in enumerate(a) if ok]\n\n"
        "primes = sieve(50)\n"
        "assert len(primes) == 15\n"
        "print('count=' + str(len(primes)))\n"
    )
    msg = write_run_fix(
        "решето Эратосфена до 50, assert count==15",
        filename=str(path),
        code=good,
        path=path,
    )
    assert "count=15" in msg, msg
    return msg


def smoke_patch() -> str:
    folder = Path.home() / "Documents" / "jarvis-scratch"
    folder.mkdir(parents=True, exist_ok=True)
    run_hidden(["git", "init"], cwd=str(folder), capture_output=True, timeout=10)
    run_hidden(["git", "-C", str(folder), "config", "user.email", "jarvis@local"], capture_output=True, timeout=10)
    run_hidden(["git", "-C", str(folder), "config", "user.name", "Jarvis"], capture_output=True, timeout=10)
    path = folder / "greeter.py"
    path.write_text("print('hello fyordol')\n", encoding="utf-8")
    run_hidden(["git", "-C", str(folder), "add", "greeter.py"], capture_output=True, timeout=10)
    run_hidden(["git", "-C", str(folder), "commit", "-m", "init"], capture_output=True, timeout=10)
    from skills.patch import run_patch_command

    msg = run_patch_command("замени в файле greeter.py hello fyordol на Hello, fyordol!")
    gd = git_diff(path)
    assert "Hello, fyordol!" in path.read_text(encoding="utf-8"), msg
    assert "Hello, fyordol!" in (gd or msg), (gd, msg)
    return f"{msg}\n--- git diff ---\n{gd}"


def smoke_fetch() -> str:
    status, text = fetch_text("https://example.com/")
    assert status == 200, status
    assert "example" in text.lower(), text[:400]
    summary = fetch_and_summarize("https://example.com/")
    return f"text_len={len(text)}\n{summary}"


def smoke_click() -> str:
    from desktop.click_path import click_with_recovery
    from skills.search import chrome_exe, open_url

    exe = chrome_exe()
    if not exe:
        return "нет Chrome"
    from core.proc import popen
    import subprocess

    popen([exe, "--new-tab", "https://example.com/"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2.5)
    hit = click_with_recovery("Learn more")
    time.sleep(1.2)
    return json.dumps(hit, ensure_ascii=False)


if __name__ == "__main__":
    which = sys.argv[1:] or ["code", "patch", "fetch"]
    fns = {"code": smoke_code, "patch": smoke_patch, "fetch": smoke_fetch, "click": smoke_click}
    for name in which:
        try:
            log(name, fns[name]())
        except Exception as exc:
            log(name, f"FAIL {type(exc).__name__}: {exc}")
            raise
