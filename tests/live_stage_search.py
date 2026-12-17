"""Живой прогон: HUD этапа и поиск «билеты» по имени ticket."""
import json
import threading
import time
import urllib.request
import uuid
from pathlib import Path


def get(path: str, timeout: int = 5) -> dict | str:
    with urllib.request.urlopen(f"http://127.0.0.1:8765{path}", timeout=timeout) as r:
        raw = r.read().decode("utf-8")
        if "json" in (r.headers.get("Content-Type") or ""):
            return json.loads(raw)
        return raw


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
    html = get("/")
    assert isinstance(html, str)
    if 'id="stageLabel"' not in html or "mission-stage" not in html:
        raise SystemExit("в HTML нет HUD этапа")
    status = get("/api/status")
    assert isinstance(status, dict)
    stage = status.get("stage") or {}
    print("STATUS stage", json.dumps(stage, ensure_ascii=False)[:800])
    if not stage.get("label"):
        raise SystemExit("в /api/status нет stage.label")

    seen: list[str] = []

    def poll() -> None:
        for _ in range(40):
            try:
                data = get("/api/events?since=0")
                if isinstance(data, dict):
                    lab = ((data.get("stage") or {}).get("label") or "")
                    if lab:
                        seen.append(lab)
            except Exception:
                pass
            time.sleep(0.12)

    name = f"jarvis_syn_ticket_{uuid.uuid4().hex[:8]}.txt"
    path = Path.home() / "Downloads" / name
    path.write_text("synonym smoke", encoding="utf-8")
    t = threading.Thread(target=poll, daemon=True)
    t.start()
    try:
        found = cmd("найди файл билеты", 35)
        print("FIND", json.dumps(found, ensure_ascii=False)[:1500])
        result = found.get("result") or ""
        if name not in result:
            raise SystemExit("поиск «билеты» не нашёл файл ticket")
        print("SYNONYM ok", name)
    finally:
        path.unlink(missing_ok=True)
        t.join(timeout=2)

    print("STAGES seen", seen)
    if "ищу файлы" not in seen and "готово" not in seen:
        raise SystemExit("страница не показала этап поиска")
    print("HUD ok")


if __name__ == "__main__":
    main()
