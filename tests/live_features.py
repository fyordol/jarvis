"""Живой прогон плана: TTS, черновик билета, загрузка, стоп-клавиша, PDF в чат."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8765"


def get(path: str, timeout: int = 8):
    with urllib.request.urlopen(f"{BASE}{path}", timeout=timeout) as r:
        raw = r.read()
        ctype = r.headers.get("Content-Type") or ""
        if "json" in ctype:
            return json.loads(raw.decode("utf-8"))
        return raw.decode("utf-8", errors="replace")


def cmd(text: str, timeout: int = 40) -> dict:
    req = urllib.request.Request(
        f"{BASE}/api/command",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def plan(steps: list[str], timeout: int = 20) -> dict:
    req = urllib.request.Request(
        f"{BASE}/api/plan",
        data=json.dumps({"steps": steps, "goal": "стоп-проверка"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {"ok": False, "error": body, "code": exc.code}


def write_pdf(path: Path, text: str) -> None:
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET"
    chunks = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream".encode("latin-1"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, chunk in enumerate(chunks, 1):
        offsets.append(len(body))
        body.extend(f"{i} 0 obj\n".encode("ascii"))
        body.extend(chunk)
        body.extend(b"\nendobj\n")
    xref = len(body)
    body.extend(f"xref\n0 {len(chunks) + 1}\n".encode("ascii"))
    body.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    body.extend(
        f"trailer << /Size {len(chunks) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(body))


def tap_pause() -> None:
    import ctypes

    user32 = ctypes.windll.user32
    vk = 0x13
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, 2, 0)


def wait_up(timeout: float = 40) -> dict:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = get("/api/status")
            if last.get("ok"):
                return last
        except Exception:
            time.sleep(0.4)
    raise SystemExit(f"Jarvis не поднялся: {last}")


def wait_tts(timeout: float = 25) -> dict:
    end = time.time() + timeout
    seen_speak = False
    last = {}
    while time.time() < end:
        last = get("/api/status")
        if last.get("tts"):
            if last.get("speaking"):
                seen_speak = True
            elif seen_speak or last.get("tts"):
                return last
        time.sleep(0.2)
    return last


def events_since(n: int) -> list:
    data = get(f"/api/events?since={n}")
    return data.get("events") or []


def main() -> None:
    status = wait_up()
    print("STATUS", json.dumps({
        k: status.get(k) for k in ("ok", "ptt", "stop", "tts", "speaking", "busy")
    }, ensure_ascii=False))
    if status.get("ptt") != "scroll lock":
        raise SystemExit("ptt не scroll lock")
    if status.get("stop") != "pause":
        raise SystemExit("stop не pause")

    print("=== TTS ===")
    spoken = cmd("что я скачал")
    print("CMD", json.dumps(spoken, ensure_ascii=False)[:800])
    tts = wait_tts()
    print("TTS_STATUS", json.dumps({
        k: tts.get(k) for k in ("tts", "speaking")
    }, ensure_ascii=False))
    if not (tts.get("tts") or spoken.get("result")):
        raise SystemExit("TTS не записал фразу")

    print("=== TICKET DRAFT ===")
    tickets = Path.home() / "Downloads" / "jarvis_live_tickets.md"
    tickets.write_text(
        "Билет 3.\nЧто такое мост в графе? Приведи пример.\n",
        encoding="utf-8",
    )
    try:
        draft = cmd("напиши ответ на билет 3")
        print("DRAFT", json.dumps(draft, ensure_ascii=False)[:1200])
        result = (draft.get("result") or "").lower()
        if "слева" not in result:
            raise SystemExit("черновик не ушёл налево")
        files = draft.get("files") or []
        if not any("билет-3" in (x.get("name") or "") for x in files):
            raise SystemExit(f"нет билет-3 в files: {files}")
        item = next(x for x in files if "билет-3" in (x.get("name") or ""))
        prev = get(f"/api/preview?id={item['id']}")
        print("PREVIEW", (prev.get("name"), (prev.get("text") or "")[:400]))
        if "Билет 3" not in (prev.get("text") or ""):
            raise SystemExit("превью без черновика")
    finally:
        tickets.unlink(missing_ok=True)

    print("=== DOWNLOADS ===")
    before = get("/api/events")
    since = int(before.get("last") or 0)
    dname = f"jarvis_live_ticket_{uuid.uuid4().hex[:6]}.pdf"
    dpath = Path.home() / "Downloads" / dname
    write_pdf(dpath, "Live exam ticket")
    try:
        found = None
        for _ in range(16):
            time.sleep(0.5)
            for ev in events_since(since):
                text = ev.get("text") or ""
                if dname in text:
                    found = ev
                    break
            if found:
                break
            since = int(get("/api/events").get("last") or since)
        print("NUDGE", json.dumps(found, ensure_ascii=False) if found else "NONE")
        if not found:
            raise SystemExit("новая загрузка не объявлена в чате")
    finally:
        dpath.unlink(missing_ok=True)

    print("=== STOP KEY ===")
    holder: dict = {}

    def run_plan() -> None:
        holder["out"] = plan(["wait 8", "wait 8"], timeout=20)

    t = threading.Thread(target=run_plan, daemon=True)
    t.start()
    time.sleep(0.6)
    tap_pause()
    t.join(15)
    out = holder.get("out") or {}
    print("STOP", json.dumps(out, ensure_ascii=False)[:800])
    blob = json.dumps(out, ensure_ascii=False).lower()
    if "останов" not in blob and "stop" not in blob and out.get("ok") is not False:
        raise SystemExit("стоп-клавиша не оборвала план")

    print("=== PDF READ ===")
    pdf = Path.home() / "Documents" / f"jarvis_live_read_{uuid.uuid4().hex[:6]}.pdf"
    write_pdf(pdf, "PDF live text about bridges")
    try:
        read = cmd(f"прочитай файл {pdf}")
        print("READ", json.dumps(read, ensure_ascii=False)[:1200])
        body = read.get("result") or ""
        if not body.startswith("Прочитал"):
            raise SystemExit("PDF не попал в чат")
        if "bridges" not in body.lower() and "PDF live" not in body:
            raise SystemExit("в чате нет текста PDF")
    finally:
        pdf.unlink(missing_ok=True)

    print("FEATURES ok")


if __name__ == "__main__":
    main()
