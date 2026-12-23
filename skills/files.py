"""Работа с файлами — только в разрешённых папках."""
import os
import re
import shutil
import time
from pathlib import Path
from typing import Optional

from core.memory import remember_file
from core.paths import REPO_ROOT

JARVIS_DIR = REPO_ROOT

ALLOWED_ROOTS = [
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    JARVIS_DIR,
]

FOLDER_ALIASES = {
    "рабочий стол": Path.home() / "Desktop",
    "рабочем столе": Path.home() / "Desktop",
    "документы": Path.home() / "Documents",
    "документах": Path.home() / "Documents",
    "загрузки": Path.home() / "Downloads",
    "загрузках": Path.home() / "Downloads",
    "телеграм": Path.home() / "Downloads" / "Telegram Desktop",
    "телеграме": Path.home() / "Downloads" / "Telegram Desktop",
    "telegram": Path.home() / "Downloads" / "Telegram Desktop",
    "jarvis": JARVIS_DIR,
    "джарвис": JARVIS_DIR,
    "джарvis": JARVIS_DIR,
}

MAX_READ_LINES = 50
MAX_READ_CHARS = 4000
_pending_delete: Optional[Path] = None

SKIP_DIR_NAMES = {
    "windows", "program files", "program files (x86)", "programdata",
    "appdata", "application data", "local settings",
    "node_modules", ".git", "__pycache__", "venv", ".venv", "env",
    "$recycle.bin", "system volume information", ".chrome-app",
    "intel", "amd", "nvidia", "temp", "cache", ".cache", "msocache",
}
CHEAP_TEXT_EXTS = {
    ".txt", ".md", ".csv", ".json", ".log", ".py", ".xml", ".html", ".htm",
    ".ini", ".yaml", ".yml", ".rtf", ".cfg", ".toml", ".css", ".js", ".ts",
}
FIND_NAME_PREFIXES = ("найди файл ", "где файл ", "поищи файл ", "найди файлы ")
FIND_TEXT_PREFIXES = ("найди в файлах ", "найди текст ", "поищи в файлах ", "найди по тексту ")
INCOMPLETE_EXTS = {".crdownload", ".tmp", ".part", ".download"}
_STOP_WORDS = {
    "на", "по", "в", "и", "для", "с", "из", "к", "от", "мой", "мои", "моё", "мое",
    "файл", "файла", "файлы", "the", "a", "of", "to", "my",
}
_EXT_TOKENS = {
    "txt", "pdf", "doc", "docx", "json", "py", "md", "html", "htm", "css", "js",
    "png", "jpg", "jpeg", "gif", "zip", "rar", "7z", "xlsx", "xls", "ppt", "pptx",
    "csv", "xml", "yml", "yaml", "log", "ini", "toml", "rtf", "cfg",
}
NAME_GROUPS = (
    frozenset({
        "билет", "билеты", "билетов", "билета", "билетам", "билете",
        "ticket", "tickets", "bilety", "bilet", "bilets",
        "экзамен", "экзамена", "экзамену", "экзамены", "экзамене",
        "exam", "exams",
        "задание", "задания", "заданий", "заданию",
        "вариант", "варианты", "вариантов", "варианта",
        "кдр",
    }),
    frozenset({
        "дз", "домашка", "домашнее", "homework", "hw",
    }),
    frozenset({
        "инф", "инфа", "информатика", "информатике", "информатики",
    }),
)


def _sorted_aliases():
    return sorted(FOLDER_ALIASES.items(), key=lambda x: len(x[0]), reverse=True)


def _resolve_path(raw: str) -> Path:
    raw = raw.strip().strip('"').strip("'")
    raw_lower = raw.lower()

    for alias, folder in _sorted_aliases():
        if raw_lower == alias:
            return folder
        if raw_lower.startswith(alias + " ") or raw_lower.startswith(alias + "/") or raw_lower.startswith(alias + "\\"):
            rest = raw[len(alias):].strip(" /\\")
            return folder / rest if rest else folder
        if raw_lower.endswith(" " + alias) or raw_lower.endswith("/" + alias) or raw_lower.endswith("\\" + alias):
            rest = raw[: raw_lower.rfind(alias)].strip(" /\\")
            return folder / rest if rest else folder
        if f" {alias} " in f" {raw_lower} ":
            idx = raw_lower.index(alias)
            before = raw[:idx].strip(" /\\")
            after = raw[idx + len(alias):].strip(" /\\")
            rest = before or after
            return folder / rest if rest else folder

    path = Path(raw)
    if not path.is_absolute():
        path = Path.home() / "Documents" / path
    return path.resolve()


def _allowed_roots() -> list[Path]:
    roots = list(ALLOWED_ROOTS)
    try:
        from skills.downloads import telegram_dirs

        roots.extend(telegram_dirs())
    except Exception:
        pass
    return roots


def _is_allowed(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    for root in _allowed_roots():
        try:
            root_resolved = root.resolve()
            if resolved == root_resolved or root_resolved in resolved.parents:
                return True
        except OSError:
            continue
    return False


def _guard(path: Path) -> Optional[str]:
    if not _is_allowed(path):
        return "Нет доступа. Разрешены: рабочий стол, документы, загрузки, jarvis"
    return None


def cmd_read_file(command: str) -> Optional[str]:
    for prefix in ("прочитай файл ", "прочитай "):
        if command.startswith(prefix):
            rest = command[len(prefix):].strip()
            if prefix == "прочитай " and rest.startswith(("страницу", "сайт")):
                return None
            path = _resolve_path(rest)
            err = _guard(path)
            if err:
                return err
            if not path.is_file():
                return f"Файл не найден: {path}"
            try:
                from ui.pane import offer_file

                offer_file(path)
            except Exception:
                pass
            if path.suffix.lower() == ".pdf":
                blob, note = _pdf_pages(path, max_pages=20, max_chars=18000)
                if not blob.strip():
                    extra = f" ({note})" if note else ""
                    return f"Открыл {path.name} слева. Текст из PDF не достал{extra}."
                tail = f"\n\n({note})" if note else ""
                return f"Прочитал {path.name}:\n\n{blob.strip()}{tail}"
            return f"Открыл {path.name} слева"


def _search_limit() -> int:
    from core.config import get

    return max(20, int(get("files.search_max", 40)))


def _search_budget() -> float:
    from core.config import get

    return max(1.0, float(get("files.search_budget_sec", 3.5)))


def _skip_dir(name: str) -> bool:
    n = name.lower()
    if n in SKIP_DIR_NAMES:
        return True
    if n.startswith(".") and n not in {".cursor"}:
        return True
    return False


def _search_roots() -> list[Path]:
    home = Path.home()
    ordered = [
        home / "Desktop",
        home / "Documents",
        home / "Downloads",
        home / "Videos",
        home / "Music",
        home / "Pictures",
        JARVIS_DIR,
        home,
    ]
    seen: set[str] = set()
    out: list[Path] = []
    for root in ordered:
        try:
            key = str(root.resolve()).lower()
        except OSError:
            continue
        if key in seen or not root.is_dir():
            continue
        seen.add(key)
        out.append(root)
    return out


def _cheap_text(path: Path, limit: int = 8000) -> str:
    try:
        if path.stat().st_size > 1_500_000:
            return ""
        return path.read_text(encoding="utf-8", errors="ignore")[:limit]
    except OSError:
        return ""


def _pdf_pages(path: Path, max_pages: int = 20, max_chars: int = 18000) -> tuple[str, str]:
    try:
        from pypdf import PdfReader
    except ImportError:
        return "", "пропустил PDF (нет pypdf)"
    try:
        if path.stat().st_size > 12_000_000:
            return "", "пропустил большой PDF"
        reader = PdfReader(str(path))
        parts = []
        limit = max(1, max_pages)
        for page in reader.pages[:limit]:
            parts.append(page.extract_text() or "")
        blob = "\n".join(parts)
        note = ""
        n = len(reader.pages)
        if n > limit:
            note = f"первые {limit} стр. из {n}"
        return blob[:max_chars], note
    except Exception:
        return "", "не прочитал PDF"


def _pdf_text(path: Path) -> tuple[str, str]:
    return _pdf_pages(path, max_pages=4, max_chars=8000)


def _fold(text: str) -> str:
    return (text or "").strip().lower().replace("ё", "е")


def name_variants(query: str) -> list[str]:
    """Маленький набор вариантов имени: синонимы и английские сокращения."""
    raw = _fold(query)
    if not raw:
        return []
    seen: set[str] = set()
    out: list[str] = []

    def add(s: str) -> None:
        v = _fold(s)
        if not v or v in seen or v in _STOP_WORDS:
            return
        if len(v) < 2:
            return
        seen.add(v)
        out.append(v)

    add(raw)
    add(raw.replace(" ", ""))
    tokens = [
        t for t in re.findall(r"[a-zа-я0-9]+", raw)
        if t not in _STOP_WORDS and t not in _EXT_TOKENS
    ]
    for tok in tokens:
        grouped = False
        for group in NAME_GROUPS:
            if tok in group:
                grouped = True
                for g in group:
                    add(g)
        if grouped:
            continue
        if len(tokens) == 1 and len(tok) >= 3:
            add(tok)
        elif len(tok) >= 5 and tok != "jarvis":
            add(tok)
    return out[:48]


def _hay_tokens(text: str) -> list[str]:
    return re.findall(r"[a-zа-я0-9]+", _fold(text))


def _variant_hits(text: str, variants: list[str]) -> bool:
    hay = _fold(text)
    if not hay:
        return False
    parts = _hay_tokens(hay)
    for v in variants:
        if len(v) <= 4:
            if v in parts:
                return True
        elif v in hay:
            return True
    return False


def search_files(query: str, *, content: bool = False) -> tuple[list[Path], list[str], bool]:
    """Имя по профилю пользователя. Текст — только дешёвые файлы и PDF, с бюджетом."""
    q = _fold(query)
    variants = name_variants(query)
    if not q:
        return [], [], False
    limit = _search_limit()
    deadline = time.time() + _search_budget()
    name_hits: list[Path] = []
    text_hits: list[Path] = []
    notes: list[str] = []
    seen: set[str] = set()
    timed_out = False
    walked = 0

    for root in _search_roots():
        if time.time() > deadline or len(name_hits) + len(text_hits) >= limit:
            timed_out = time.time() > deadline
            break
        base_depth = len(root.parts)
        skip_children = set()
        if root == Path.home():
            skip_children = {
                "desktop", "documents", "downloads", "videos", "music", "pictures",
            }
        for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
            if time.time() > deadline:
                timed_out = True
                break
            dirnames[:] = [
                d for d in dirnames
                if not _skip_dir(d) and d.lower() not in skip_children
            ]
            if len(Path(dirpath).parts) - base_depth >= 8:
                dirnames[:] = []
            for name in filenames:
                walked += 1
                if walked > 14_000 or time.time() > deadline:
                    timed_out = True
                    break
                path = Path(dirpath) / name
                if path.suffix.lower() in INCOMPLETE_EXTS:
                    continue
                try:
                    key = str(path.resolve()).lower()
                except OSError:
                    continue
                if key in seen:
                    continue
                seen.add(key)
                if _variant_hits(name, variants):
                    name_hits.append(path)
                    stem = _fold(Path(name).stem)
                    if not content and (_fold(name) == q or stem == q):
                        return name_hits[:limit], notes, False
                    if len(name_hits) + len(text_hits) >= limit:
                        break
                    continue
                if not content:
                    continue
                ext = path.suffix.lower()
                blob = ""
                if ext in CHEAP_TEXT_EXTS:
                    blob = _cheap_text(path)
                elif ext == ".pdf":
                    blob, note = _pdf_text(path)
                    if note and note not in notes:
                        notes.append(note)
                if blob and _variant_hits(blob, variants):
                    text_hits.append(path)
                    if len(name_hits) + len(text_hits) >= limit:
                        break
            if timed_out or len(name_hits) + len(text_hits) >= limit:
                break

    hits = name_hits + [p for p in text_hits if p not in name_hits]
    return hits[:limit], notes, timed_out


def is_find_file_command(command: str) -> bool:
    low = (command or "").strip().lower()
    return any(low.startswith(p) for p in (*FIND_NAME_PREFIXES, *FIND_TEXT_PREFIXES))


def is_file_view_command(command: str) -> bool:
    low = (command or "").strip().lower()
    if low.startswith(("прочитай страницу", "прочитай сайт")):
        return False
    if low.startswith(("прочитай файл ", "открой файл ")):
        return True
    if low.startswith("прочитай "):
        rest = low[len("прочитай "):]
        return any(mark in rest for mark in (".pdf", ".md", ".txt", ".docx", "\\", "/", ":"))
    return False


def cmd_find_file(command: str) -> Optional[str]:
    try:
        from ui.stage import log_step, set_stage

        set_stage("search", command, progress=-1)
    except Exception:
        log_step = lambda *_a, **_k: None  # noqa: E731
    low = command.strip().lower()
    content = False
    query = ""
    for prefix in FIND_TEXT_PREFIXES:
        if low.startswith(prefix):
            query = command[len(prefix):].strip()
            content = True
            break
    if not query:
        for prefix in FIND_NAME_PREFIXES:
            if low.startswith(prefix):
                query = command[len(prefix):].strip()
                break
    if not query and not any(low.startswith(p) for p in (*FIND_NAME_PREFIXES, *FIND_TEXT_PREFIXES)):
        return None
    if not query:
        return "Какой файл искать?"
    extra = [v for v in name_variants(query) if v != _fold(query)][:6]
    if extra:
        log_step(f"ищу «{query}» · {', '.join(extra)}")
    else:
        log_step(f"ищу «{query}»")
    hits, notes, timed_out = search_files(query, content=content)
    if not hits and not content:
        hits, notes, timed_out = search_files(query, content=True)
        content = True
    if not hits:
        extra = (" " + "; ".join(notes)) if notes else ""
        more = " Обход оборвал по времени." if timed_out else ""
        return f"Файл «{query}» не найден.{extra}{more}".strip()
    for p in hits:
        print(f"  {p}")
        try:
            from ui.pane import offer_file

            offer_file(p)
        except Exception:
            pass
    kind = "по имени и тексту" if content else "по имени"
    extra = (" " + "; ".join(notes)) if notes else ""
    more = " (обход не весь, лимит времени)" if timed_out else ""
    return f"Нашёл {len(hits)} файл(ов) {kind}:{more}\n" + "\n".join(str(p) for p in hits) + extra


def cmd_open_file(command: str) -> Optional[str]:
    if not command.startswith("открой файл "):
        return None
    path = _resolve_path(command[len("открой файл "):])
    err = _guard(path)
    if err:
        return err
    if not path.exists():
        return f"Файл не найден: {path}"
    try:
        from ui.pane import offer_file

        offer_file(path)
    except Exception:
        pass
    remember_file(path, "открыл")
    if path.suffix.lower() not in {".md", ".markdown", ".pdf", ".txt", ".png", ".jpg", ".jpeg"}:
        os.startfile(path)
        return f"Открываю {path.name}"
    return f"Открыл {path.name} слева"


def cmd_create_file(command: str) -> Optional[str]:
    if not command.startswith("создай файл "):
        return None
    rest = command[len("создай файл "):].strip()
    if " с текстом " in rest:
        path_part, content = rest.split(" с текстом ", 1)
        path = _resolve_path(path_part)
        err = _guard(path)
        if err:
            return err
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        remember_file(path, "создал")
        return f"Создал {path.name} с текстом"
    path = _resolve_path(rest)
    err = _guard(path)
    if err:
        return err
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    remember_file(path, "создал")
    return f"Создал {path.name}"


def cmd_append_file(command: str) -> Optional[str]:
    for prefix in ("допиши в файл ", "запиши в файл "):
        if not command.startswith(prefix):
            continue
        rest = command[len(prefix):].strip()
        parts = rest.split(" ", 1)
        if len(parts) < 2:
            return "Укажи файл и текст"
        path = _resolve_path(parts[0])
        err = _guard(path)
        if err:
            return err
        with path.open("a", encoding="utf-8") as f:
            f.write(parts[1] + "\n")
        remember_file(path, "дописал")
        return f"Дописал в {path.name}"


def cmd_rename_file(command: str) -> Optional[str]:
    if not command.startswith("переименуй файл "):
        return None
    rest = command[len("переименуй файл "):].strip()
    if " в " not in rest:
        return "Формат: переименуй файл X в Y"
    old_part, new_part = rest.split(" в ", 1)
    old_path = _resolve_path(old_part.strip())
    new_path = _resolve_path(new_part.strip())
    err = _guard(old_path) or _guard(new_path)
    if err:
        return err
    if not old_path.exists():
        return f"Файл не найден: {old_path}"
    old_path.rename(new_path)
    remember_file(new_path, "переименовал")
    return f"Переименовал {old_path.name} → {new_path.name}"


def cmd_copy_file(command: str) -> Optional[str]:
    if not command.startswith("скопируй файл "):
        return None
    rest = command[len("скопируй файл "):].strip()
    if " в " not in rest:
        return "Формат: скопируй файл X в Y"
    src_part, dst_part = rest.split(" в ", 1)
    src = _resolve_path(src_part.strip())
    dst = _resolve_path(dst_part.strip())
    err = _guard(src) or _guard(dst)
    if err:
        return err
    if not src.exists():
        return f"Не найден: {src}"
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return f"Скопировал {src.name} → {dst}"


def cmd_move_file(command: str) -> Optional[str]:
    if not command.startswith("перемести файл "):
        return None
    rest = command[len("перемести файл "):].strip()
    if " в " not in rest:
        return "Формат: перемести файл X в Y"
    src_part, dst_part = rest.split(" в ", 1)
    src = _resolve_path(src_part.strip())
    dst = _resolve_path(dst_part.strip())
    err = _guard(src) or _guard(dst)
    if err:
        return err
    if not src.exists():
        return f"Не найден: {src}"
    shutil.move(str(src), str(dst))
    return f"Переместил {src.name} → {dst}"


def cmd_delete_file(command: str) -> Optional[str]:
    global _pending_delete
    if command in ("да удали", "подтверди удаление", "да удалить"):
        if _pending_delete is None:
            return "Нет файла, ожидающего удаления"
        path = _pending_delete
        _pending_delete = None
        if not path.exists():
            return "Файл уже не существует"
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        return f"Удалил {path.name}"

    if command.startswith("удали файл "):
        path = _resolve_path(command[len("удали файл "):])
        err = _guard(path)
        if err:
            return err
        if not path.exists():
            return f"Не найден: {path}"
        _pending_delete = path
        return f"Удалить {path.name}? Скажи «да удали» для подтверждения"
    return None


def cmd_list_folder(command: str) -> Optional[str]:
    for prefix in ("покажи папку ", "список файлов ", "содержимое папки ", "открой папку "):
        if not command.startswith(prefix):
            continue
        path = _resolve_path(command[len(prefix):])
        err = _guard(path)
        if err:
            return err
        if not path.is_dir():
            return f"Папка не найдена: {path}"
        os.startfile(path)
        return f"Открываю папку {path.name}"


def try_files_command(command: str) -> Optional[str]:
    for handler in (
        cmd_delete_file,
        cmd_find_file,
        cmd_read_file,
        cmd_open_file,
        cmd_create_file,
        cmd_append_file,
        cmd_rename_file,
        cmd_copy_file,
        cmd_move_file,
        cmd_list_folder,
    ):
        result = handler(command)
        if result is not None:
            return result
    return None
