"""Пути, быстрый поиск файлов по синонимам имени и чтение txt/pdf/docx."""
from __future__ import annotations

import os
import re
import time
import zipfile
from pathlib import Path

from core.config import get

FOLDER_ALIASES = {
    "рабочий стол": "Desktop",
    "документы": "Documents",
    "загрузки": "Downloads",
}
SKIP_DIRS = {
    "windows", "program files", "program files (x86)", "programdata", "appdata", "application data",
    "local settings", "node_modules", "__pycache__", "venv", "env", "$recycle.bin",
    "system volume information", "intel", "amd", "nvidia", "temp", "cache", "msocache",
}
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".json", ".log", ".py", ".xml", ".html", ".htm",
    ".ini", ".yaml", ".yml", ".rtf", ".cfg", ".toml", ".css", ".js", ".ts",
}
NAME_GROUPS = (
    {
        "билет", "билеты", "билетов", "билета", "ticket", "tickets", "bilety", "bilet",
        "экзамен", "экзамена", "экзамену", "экзамены", "exam", "exams",
        "задание", "задания", "заданий", "вариант", "варианты", "кдр",
    },
    {"дз", "домашка", "домашнее", "homework", "hw"},
    {"инф", "инфа", "информатика", "информатике", "информатики"},
)
STOP_WORDS = {"на", "по", "в", "и", "для", "с", "из", "к", "от", "мой", "мои", "файл", "файла", "файлы"}


def resolve(raw: str) -> Path:
    """«загрузки/отчёт.pdf», «~/x», «x.txt» → полный путь. Без папки — в Документах."""
    text = raw.strip().strip('"').strip("'")
    low = text.lower()
    for alias, folder in FOLDER_ALIASES.items():
        if low == alias or low.startswith((alias + "/", alias + "\\")):
            return Path.home() / folder / text[len(alias):].strip("/\\")
    path = Path(text).expanduser()
    return path if path.is_absolute() else Path.home() / "Documents" / path


def user_folders() -> list[Path]:
    return [Path.home() / name for name in ("Desktop", "Documents", "Downloads")]


def is_user_file(path: Path) -> bool:
    resolved = path.resolve()
    return any(resolved.is_relative_to(root.resolve()) for root in user_folders())


def _fold(text: str) -> str:
    return text.strip().lower().replace("ё", "е")


def name_variants(query: str) -> list[str]:
    raw = _fold(query)
    variants = [raw] if raw else []
    for token in re.findall(r"[a-zа-я0-9]+", raw):
        if token in STOP_WORDS:
            continue
        group = next((g for g in NAME_GROUPS if token in g), None)
        if group:
            variants.extend(sorted(group))
        elif len(token) >= 3:
            variants.append(token)
    return list(dict.fromkeys(variants))


def _hits(name: str, variants: list[str]) -> bool:
    low = _fold(name)
    words = re.findall(r"[a-zа-я0-9]+", low)
    return any(v in words if len(v) <= 4 else v in low for v in variants)


def search(query: str, limit: int = 30) -> list[Path]:
    """Поиск по имени в профиле пользователя, с лимитом времени."""
    variants = name_variants(query)
    if not variants:
        return []
    deadline = time.time() + float(get("files.search_budget_sec", 3.5))
    home = Path.home()
    found: dict[str, Path] = {}
    top = {"desktop", "documents", "downloads"}
    for root in [*user_folders(), home]:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                d for d in dirnames
                if d.lower() not in SKIP_DIRS and not d.startswith(".")
                and not (root == home and Path(dirpath) == home and d.lower() in top)
            ]
            if len(Path(dirpath).parts) - len(root.parts) >= 8:
                dirnames[:] = []
            for name in filenames:
                if _hits(name, variants):
                    path = Path(dirpath) / name
                    found.setdefault(str(path), path)
            if len(found) >= limit or time.time() > deadline:
                return list(found.values())[:limit]
    return list(found.values())[:limit]


def read_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        return "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)
    if ext == ".docx":
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
        return re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", xml))
    return path.read_text(encoding="utf-8", errors="replace")
