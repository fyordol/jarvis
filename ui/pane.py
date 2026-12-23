"""Левая панель файлов: дз, pdf, длинные ответы — не в чат сырым markdown."""
from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Optional

from desktop import files

_LOCK = threading.Lock()
_ITEMS: list[dict] = []
_TEXT: dict[str, str] = {}
_SEQ = 0
_TURN: list[int] = []

_WIN_PATH = re.compile(r'(?:[A-Za-z]:\\|\\\\)[^\s\n"<>|*?]+\.[A-Za-z0-9]{1,8}')
_DOC_HEAD = re.compile(r"(?m)^#{1,3}\s")


def _kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in {".md", ".markdown"}:
        return "md"
    if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
        return "image"
    if ext in {".html", ".htm"}:
        return "html"
    return "text"


def snapshot() -> list[dict]:
    with _LOCK:
        return [dict(x) for x in _ITEMS]


def _remember(item: dict, text: str = "") -> None:
    global _SEQ
    key = (item.get("path") or item.get("name") or "").lower()
    with _LOCK:
        _SEQ += 1
        item["id"] = _SEQ
        kept = [x for x in _ITEMS if (x.get("path") or x.get("name") or "").lower() != key]
        kept.append(item)
        del kept[:-8]
        _ITEMS[:] = kept
        _TURN.append(item["id"])
        if text:
            _TEXT[str(item["id"])] = text
        elif str(item["id"]) in _TEXT:
            del _TEXT[str(item["id"])]


def begin_turn() -> None:
    with _LOCK:
        _TURN.clear()


def offer_file(path: Path, *, text: str = "") -> Optional[dict]:
    try:
        resolved = path.resolve()
    except OSError:
        return None
    if not resolved.is_file() and not text:
        return None
    item = {
        "name": resolved.name,
        "path": str(resolved),
        "kind": _kind(resolved),
    }
    _remember(item, text)
    return item


def offer_document(name: str, text: str, *, kind: str = "md") -> dict:
    item = {"name": name, "path": "", "kind": kind}
    _remember(item, text)
    return item


def looks_like_document(text: str) -> bool:
    raw = (text or "").strip()
    heads = len(_DOC_HEAD.findall(raw))
    if heads >= 2:
        return True
    if len(raw) < 700:
        return False
    if _DOC_HEAD.search(raw):
        return True
    if raw.count("**") >= 8:
        return True
    if raw.count("\n") >= 18:
        return True
    return False


def extract_paths(text: str) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for m in _WIN_PATH.finditer(text or ""):
        raw = m.group(0).rstrip(".,);:")
        try:
            p = Path(raw)
            key = str(p).lower()
            if key in seen:
                continue
            seen.add(key)
            if p.is_file():
                out.append(p)
        except OSError:
            continue
    return out[:8]


def publish_result(result: str) -> str:
    """Короткий текст в чат; файлы и длинный markdown — на панель."""
    raw = result or ""
    for p in extract_paths(raw):
        offer_file(p)
    if looks_like_document(raw):
        first = next((ln.strip() for ln in raw.splitlines() if ln.strip()), "ответ")
        if first.startswith("#"):
            first = first.lstrip("#").strip()
        if len(first) > 80:
            first = first[:77] + "…"
        offer_document("ответ.md", raw)
        return f"{first} — полный текст слева."
    with _LOCK:
        turn = list(_TURN)
        names = [x.get("name") for x in _ITEMS if x.get("id") in turn]
    if turn and names and ("**" in raw or _DOC_HEAD.search(raw)) and not raw.startswith("Нашёл "):
        shown = ", ".join(n for n in names if n)[:80]
        return f"Открыл {shown} слева."
    return raw


def save_text(file_id: str, text) -> tuple[int, dict]:
    """Правка из левой панели: только то, что там уже открыто и лежит в папках пользователя."""
    with _LOCK:
        item = next((x for x in _ITEMS if str(x.get("id")) == file_id), None)
    if item is None or not isinstance(text, str) or item.get("kind") not in {"md", "text", "html"}:
        return 400, {"ok": False, "error": "этот файл тут не правится"}
    target = Path(item["path"]) if item.get("path") else Path.home() / "Documents" / "Jarvis" / item["name"]
    if not files.is_user_file(target):
        return 403, {"ok": False, "error": "нет доступа"}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    except OSError as exc:
        return 500, {"ok": False, "error": str(exc)}
    with _LOCK:
        for stored in _ITEMS:
            if stored.get("id") == item["id"]:
                stored["path"] = str(target.resolve())
        _TEXT.pop(file_id, None)
    return 200, {"ok": True, "path": str(target)}


def preview_payload(path: str = "", file_id: str = "") -> tuple[int, dict | bytes, str]:
    """(code, body, content_type). body dict → JSON, bytes → raw file."""
    item = None
    with _LOCK:
        if file_id:
            item = next((x for x in _ITEMS if str(x.get("id")) == str(file_id)), None)
        elif path:
            want = str(Path(path)).lower()
            item = next((x for x in _ITEMS if str(x.get("path") or "").lower() == want), None)
            if item is None:
                item = {"path": path, "name": Path(path).name, "kind": _kind(Path(path))}
        text = _TEXT.get(str(item.get("id"))) if item else None
    if item and text:
        return 200, {
            "ok": True,
            "name": item.get("name") or "ответ.md",
            "kind": item.get("kind") or "md",
            "path": item.get("path") or "",
            "text": text,
        }, "json"
    disk = Path(item["path"]) if item and item.get("path") else None
    if disk is None:
        return 404, {"ok": False, "error": "нет файла"}, "json"
    if not _preview_allowed(disk):
        return 403, {"ok": False, "error": "нет доступа"}, "json"
    if not disk.is_file():
        return 404, {"ok": False, "error": "нет файла"}, "json"
    kind = _kind(disk)
    if kind in {"pdf", "image"}:
        try:
            if disk.stat().st_size > 12_000_000:
                return 413, {"ok": False, "error": "файл слишком большой"}, "json"
            data = disk.read_bytes()
        except OSError as exc:
            return 500, {"ok": False, "error": str(exc)}, "json"
        ctype = "application/pdf" if kind == "pdf" else {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }.get(disk.suffix.lower(), "application/octet-stream")
        return 200, data, ctype
    try:
        blob = disk.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return 500, {"ok": False, "error": str(exc)}, "json"
    if len(blob) > 400_000:
        blob = blob[:400_000] + "\n… (обрезано)"
    return 200, {
        "ok": True,
        "name": disk.name,
        "kind": kind,
        "path": str(disk),
        "text": blob,
    }, "json"


def _preview_allowed(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    with _LOCK:
        for item in _ITEMS:
            p = item.get("path") or ""
            if p and Path(p).resolve() == resolved:
                return True
    home = Path.home()
    skip = {
        "appdata", "application data", "windows", "program files",
        "program files (x86)", "programdata",
    }
    try:
        if resolved == home or home in resolved.parents:
            if any(part.lower() in skip for part in resolved.parts):
                return False
            return True
    except OSError:
        return False
    return False
