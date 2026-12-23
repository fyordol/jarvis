"""Живой прогон: левая панель файла, markdown не сырыми звёздами в чате."""
import json
import urllib.request
from pathlib import Path


def get(path: str, timeout: int = 8):
    with urllib.request.urlopen(f"http://127.0.0.1:8765{path}", timeout=timeout) as r:
        raw = r.read()
        ctype = r.headers.get("Content-Type") or ""
        if "json" in ctype:
            return json.loads(raw.decode("utf-8"))
        return raw.decode("utf-8", errors="replace")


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
    if 'id="filesPane"' not in html or 'id="stageLabel"' not in html:
        raise SystemExit("в HTML нет колонки файлов или этапов")
    status = get("/api/status")
    print("STATUS stage", (status.get("stage") or {}).get("label"))
    if not (status.get("stage") or {}).get("label"):
        raise SystemExit("нет stage.label")

    path = Path.home() / "Documents" / "jarvis_pane_live.md"
    path.write_text(
        "# ДЗ информатика\n\n**Задание:** мосты.\n\n### 1. Мосты\n\n**Мост:** ребро uv.\n",
        encoding="utf-8",
    )
    try:
        found = cmd(f"прочитай файл {path}")
        print("READ", json.dumps(found, ensure_ascii=False)[:800])
        result = found.get("result") or ""
        if "**Задание:**" in result or "### 1." in result:
            raise SystemExit("файл свалился в чат сырым markdown")
        if "слева" not in result:
            raise SystemExit("нет пометки про левую панель")
        files = found.get("files") or []
        if not any((x.get("path") or "").lower() == str(path).lower() for x in files):
            raise SystemExit(f"нет файла в files: {files}")
        item = next(x for x in files if (x.get("path") or "").lower() == str(path).lower())
        prev = get(f"/api/preview?id={item['id']}")
        if "**Задание:**" not in (prev.get("text") or ""):
            raise SystemExit("preview без текста дз")
        print("PREVIEW ok", prev.get("name"))
    finally:
        path.unlink(missing_ok=True)

    pdf = Path.home() / "Downloads" / "tickets.pdf"
    if pdf.is_file():
        opened = cmd(f"открой файл {pdf}")
        print("PDF", json.dumps(opened, ensure_ascii=False)[:600])
        if "слева" not in (opened.get("result") or ""):
            raise SystemExit("pdf не ушёл налево")
    print("PANE ok")


if __name__ == "__main__":
    main()
