"""Живой прогон: Scroll Lock в UI и быстрый локальный путь без Composer."""
import json
import time
import urllib.request


def get(path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:8765{path}", timeout=8) as r:
        raw = r.read().decode("utf-8")
        if "json" in (r.headers.get("Content-Type") or ""):
            return json.loads(raw)
        return raw


def cmd(text: str, timeout: int = 20) -> tuple[float, dict]:
    req = urllib.request.Request(
        "http://127.0.0.1:8765/api/command",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.loads(r.read().decode())
    return time.perf_counter() - t0, body


def main() -> None:
    html = get("/")
    if "scroll lock" not in html.lower():
        raise SystemExit("в HTML нет scroll lock")
    status = get("/api/status")
    print("STATUS ptt", status.get("ptt"), "stage", (status.get("stage") or {}).get("label"))
    if status.get("ptt") != "scroll lock":
        raise SystemExit(f"ptt={status.get('ptt')!r}, ждал scroll lock")

    dt, data = cmd("что я скачал")
    print(f"DOWNLOADS {dt:.2f}s", json.dumps(data, ensure_ascii=False)[:400])
    if dt > 4.0:
        raise SystemExit(f"тривиальная команда {dt:.1f}s — похоже ждала модель")
    result = (data.get("result") or "")
    if "COMPOSER" in result.upper() and "скачал" not in result.lower() and "загруз" not in result.lower():
        raise SystemExit("ответ не похож на локальные загрузки")
    print("LADDER ok")


if __name__ == "__main__":
    main()
