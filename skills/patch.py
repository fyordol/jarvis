"""Правка файла в проекте и показ diff — не алиасы папок."""
from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Optional

from core.config import get

PATCH_PREFIXES = (
    "поправь файл ",
    "патч файл ",
    "патч ",
    "поправь ",
)
REPLACE_PREFIXES = ("замени в файле ", "замени в ")
DIFF_PREFIXES = ("покажи diff ", "покажи дифф ", "покажи git diff ", "git diff ")
DIFF_BARE = ("покажи diff", "покажи дифф", "git diff")
_SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv", ".chrome-app"}
_ARROW = re.compile(r"\s*(?:→|->|—>|=>)\s*")

_last_patch: Optional[Path] = None

_PATCH_SYS = (
    "Ты правишь один текстовый файл. Ответ — JSON без текста вокруг: "
    '{"find":"точный кусок из файла","replace":"на что заменить"}. '
    "find обязан встречаться в файле как есть. Не переписывай весь файл."
)


def is_patch_command(command: str) -> bool:
    low = (command or "").strip().lower()
    if not low:
        return False
    if low in DIFF_BARE or any(low.startswith(p) for p in DIFF_PREFIXES):
        return True
    if any(low.startswith(p) for p in REPLACE_PREFIXES):
        return True
    if any(low.startswith(p) for p in PATCH_PREFIXES):
        if low.startswith("поправь ") and not any(
            x in low for x in ("файл", ".py", ".js", ".ts", ".json", ".md", ".txt", ".yaml", ".html")
        ):
            return False
        return True
    return False


def _git_root(path: Path) -> Optional[Path]:
    cur = path if path.is_dir() else path.parent
    for parent in [cur, *cur.parents]:
        if (parent / ".git").exists():
            return parent
        if parent == parent.parent:
            break
    return None


def _locate(raw: str) -> Path:
    from skills.files import ALLOWED_ROOTS, _guard, _resolve_path

    raw = (raw or "").strip().strip('"').strip("'")
    if not raw:
        raise FileNotFoundError("какой файл")
    path = _resolve_path(raw)
    if path.exists():
        err = _guard(path)
        if err:
            raise PermissionError(err)
        return path
    name = Path(raw.replace("\\", "/")).name
    hits: list[Path] = []
    for root in ALLOWED_ROOTS:
        if not root.exists():
            continue
        for p in root.rglob(name):
            if not p.is_file():
                continue
            if any(part in _SKIP_DIRS for part in p.parts):
                continue
            hits.append(p)
            if len(hits) >= 8:
                break
        if len(hits) >= 8:
            break
    if not hits:
        raise FileNotFoundError(f"файл не найден: {raw}")
    if len(hits) > 1:
        prefer = [p for p in hits if "scratch" in p.as_posix().lower() or p.parent.name not in ("jarvis",)]
        path = prefer[0] if prefer else hits[0]
    else:
        path = hits[0]
    err = _guard(path)
    if err:
        raise PermissionError(err)
    return path


def unified_diff(before: str, after: str, path: Path) -> str:
    a = before.splitlines(keepends=True)
    b = after.splitlines(keepends=True)
    if not a and not before:
        a = []
    if a and not a[-1].endswith("\n"):
        a[-1] += "\n"
    if b and not b[-1].endswith("\n"):
        b[-1] += "\n"
    lines = list(difflib.unified_diff(a, b, fromfile=f"a/{path.name}", tofile=f"b/{path.name}"))
    return "".join(lines).strip() or "(нет изменений)"


def git_diff(path: Path) -> str:
    root = _git_root(path)
    if root is None:
        return ""
    from core.proc import run as run_hidden

    rel = path.resolve().relative_to(root.resolve()).as_posix()
    r = run_hidden(
        ["git", "-C", str(root), "diff", "--no-color", "--", rel],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    text = (r.stdout or "").strip()
    if not text and r.returncode == 0:
        r2 = run_hidden(
            ["git", "-C", str(root), "status", "--short", "--", rel],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        extra = (r2.stdout or "").strip()
        if extra:
            return extra
    return text


def _llm_replace(before: str, task: str) -> tuple[str, str]:
    from core.jsonutil import loads_loose
    from core.llm import chat_completion

    snippet = before if len(before) <= 8000 else before[:8000]
    answer = chat_completion(
        [
            {"role": "system", "content": _PATCH_SYS},
            {"role": "user", "content": f"Задача: {task}\n\nФайл:\n{snippet}"},
        ],
        role="brain",
        temperature=0,
        timeout=int(get("brain.timeout_sec", 90)),
        max_tokens=600,
    )
    text = re.sub(r"<think>.*?</think>", "", answer or "", flags=re.S).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1:
        raise ValueError("модель не вернула find/replace")
    data = loads_loose(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("модель не вернула объект")
    find = str(data.get("find") or "")
    replace = str(data.get("replace") if data.get("replace") is not None else data.get("to") or "")
    if not find:
        raise ValueError("пустой find")
    if find not in before:
        raise ValueError(f"в файле нет куска «{find[:80]}»")
    return before.replace(find, replace, 1), find


def _split_replace(rest: str) -> Optional[tuple[str, str, str]]:
    low = rest.lower()
    if " на " not in f" {low} ":
        return None
    m = re.match(r"^(.+?)\s+замени\s+(.+?)\s+на\s+(.+)$", rest, re.IGNORECASE)
    if m:
        return m.group(1).strip(), m.group(2).strip().strip("«»\"'"), m.group(3).strip().strip("«»\"'")
    if ":" in rest:
        file_part, rest2 = rest.split(":", 1)
        parts = _ARROW.split(rest2.strip(), maxsplit=1)
        if len(parts) == 2:
            return file_part.strip(), parts[0].strip().strip("«»\"'"), parts[1].strip().strip("«»\"'")
        if " на " in rest2.lower():
            left, right = re.split(r"\s+на\s+", rest2.strip(), maxsplit=1, flags=re.I)
            return file_part.strip(), left.strip().strip("«»\"'"), right.strip().strip("«»\"'")
    idx = low.rfind(" на ")
    left, new = rest[:idx].strip(), rest[idx + 4 :].strip()
    tokens = left.split()
    if len(tokens) < 2:
        return None
    return tokens[0], " ".join(tokens[1:]).strip("«»\"'"), new.strip("«»\"'")


def apply_patch(path: Path, *, find: str = "", replace: str = "", task: str = "") -> str:
    global _last_patch
    if not path.is_file():
        return f"Файл не найден: {path}"
    before = path.read_text(encoding="utf-8", errors="replace")
    used = ""
    if find:
        if find not in before:
            return f"В {path.name} нет «{find[:80]}»"
        after = before.replace(find, replace, 1)
        used = find
    else:
        if not task:
            return "Что поменять?"
        after, used = _llm_replace(before, task)
    if after == before:
        return f"В {path.name} нечего менять"
    path.write_text(after, encoding="utf-8")
    _last_patch = path
    diff = git_diff(path) or unified_diff(before, after, path)
    return f"Поправил {path}\n{diff}"


def show_diff(path: Optional[Path]) -> str:
    if path is None:
        path = _last_patch
    if path is None:
        return "Нет файла для diff"
    gd = git_diff(path)
    if gd:
        return f"diff {path}:\n{gd}"
    return f"нет git diff для {path} (не в репозитории или нет правок)"


def run_patch_command(command: str) -> str:
    cmd = (command or "").strip()
    low = cmd.lower()
    if low in DIFF_BARE:
        return show_diff(None)
    for prefix in DIFF_PREFIXES:
        if low.startswith(prefix):
            rest = cmd[len(prefix):].strip()
            return show_diff(_locate(rest) if rest else None)
    for prefix in REPLACE_PREFIXES:
        if low.startswith(prefix):
            rest = cmd[len(prefix):].strip()
            parsed = _split_replace(rest)
            if not parsed:
                return "Формат: замени в файле X старое на новое"
            name, find, new = parsed
            return apply_patch(_locate(name), find=find, replace=new)
    for prefix in PATCH_PREFIXES:
        if low.startswith(prefix):
            rest = cmd[len(prefix):].strip()
            if rest.lower().startswith("файл "):
                rest = rest[5:].strip()
            parsed = _split_replace(rest)
            if parsed:
                name, find, new = parsed
                return apply_patch(_locate(name), find=find, replace=new)
            if ":" in rest:
                name, task = rest.split(":", 1)
                return apply_patch(_locate(name.strip()), task=task.strip())
            m = re.match(r"^(\S+)\s+(.+)$", rest)
            if not m:
                return "Какой файл поправить?"
            return apply_patch(_locate(m.group(1)), task=m.group(2).strip())
    return "Не понял правку"


def try_patch_command(command: str) -> Optional[str]:
    if not is_patch_command(command):
        return None
    try:
        return run_patch_command(command)
    except (FileNotFoundError, PermissionError) as exc:
        return str(exc)
    except Exception as exc:
        return f"Правка не вышла: {exc}"
