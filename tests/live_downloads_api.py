import json
import time
import urllib.request
import uuid
from pathlib import Path


def cmd(text: str, timeout: int = 40) -> dict:
    req = urllib.request.Request(
        "http://127.0.0.1:8765/api/command",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def main() -> None:
    dname = f"jarvis_api_dl_{uuid.uuid4().hex[:8]}.txt"
    dpath = Path.home() / "Downloads" / dname
    dpath.write_text("api smoke", encoding="utf-8")
    time.sleep(3.2)
    listed = cmd("что я скачал")
    print("LIST", json.dumps(listed, ensure_ascii=False)[:1200])
    sname = f"jarvis_api_find_{uuid.uuid4().hex[:8]}.txt"
    spath = Path.home() / sname
    spath.write_text("profile", encoding="utf-8")
    try:
        found = cmd(f"найди файл {sname}", 25)
        print("FIND", json.dumps(found, ensure_ascii=False)[:1200])
        if dname not in (listed.get("result") or ""):
            raise SystemExit("API не показал новый файл из Загрузок")
        if sname not in (found.get("result") or ""):
            raise SystemExit("API не нашёл файл в профиле")
        print("API ok")
    finally:
        dpath.unlink(missing_ok=True)
        spath.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
