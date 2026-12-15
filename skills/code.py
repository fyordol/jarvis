"""Написать Python, прогнать, по ошибке починить. Цикл, не одноразовый print."""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import Optional

from core.config import get

WRITE_PREFIXES = (
    "напиши и запусти скрипт ",
    "напиши и запусти python ",
    "напиши python скрипт ",
    "напиши скрипт ",
    "создай скрипт ",
    "напиши python ",
)
RUN_PREFIXES = (
    "прогони скрипт ",
    "запусти скрипт ",
    "выполни скрипт ",
)
FIX_PREFIXES = ("исправь скрипт ", "почини скрипт ")
_FILE_RE = re.compile(r"([A-Za-zА-Яа-я0-9_./\\-]+\.py)", re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:python)?\s*([\s\S]*?)```", re.IGNORECASE)

_last_script: Optional[Path] = None
_last_error = ""
_last_task = ""

_GEN_SYS = (
    "Ты пишешь Python 3 для Windows. Ответ — только исходник, без markdown и пояснений. "
    "Код должен печатать результат через print и при необходимости проверять себя assert."
)
_FIX_SYS = (
    "Скрипт упал. Верни полный исправленный Python 3, только код, без markdown. "
    "Не меняй смысл задачи, почини ошибку."
)


def _scripts_dir() -> Path:
    raw = str(get("code.scripts_dir", "") or "").strip()
    if raw:
        return Path(raw)
    return Path.home() / "Documents" / "Jarvis scripts"


def _timeout() -> int:
    return int(get("code.timeout_sec", get("brain.python_timeout_sec", 60)))


def _max_rounds() -> int:
    return max(1, int(get("code.max_rounds", 3)))


def is_code_command(command: str) -> bool:
    low = (command or "").strip().lower()
    if not low:
        return False
    return any(low.startswith(p) for p in (*WRITE_PREFIXES, *RUN_PREFIXES, *FIX_PREFIXES))


def _strip_code(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    m = _FENCE_RE.search(text)
    if m:
        text = m.group(1).strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text[: -3]
    return text.strip() + "\n"


def _looks_like_code(text: str) -> bool:
    t = text or ""
    return any(s in t for s in ("def ", "print(", "import ", "assert ", "if __name__", "class "))


def _split_inline(rest: str) -> tuple[str, str]:
    low = rest.lower()
    for sep in (" с кодом ", " код:", " с кодом:", ":\n"):
        idx = low.find(sep)
        if idx >= 0:
            return rest[:idx].strip(), rest[idx + len(sep):].strip()
    return rest.strip(), ""


def _parse_file_and_task(rest: str) -> tuple[str, str, str]:
    rest, inline = _split_inline(rest)
    m = _FILE_RE.search(rest)
    if m:
        name = m.group(1)
        task = (rest[: m.start()] + rest[m.end():]).strip(" ,:—-")
        return name, task, inline
    return "", rest, inline


def _resolve_script(name: str) -> Path:
    from skills.files import _guard, _resolve_path

    raw = (name or "").strip() or f"task_{int(time.time())}.py"
    if not raw.lower().endswith(".py"):
        raw += ".py"
    path = Path(raw)
    if not path.is_absolute() and "/" not in raw and "\\" not in raw:
        path = _scripts_dir() / raw
    else:
        path = _resolve_path(raw)
    err = _guard(path)
    if err:
        raise PermissionError(err)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _generate(task: str, filename: str, *, code: str = "", error: str = "") -> str:
    if error:
        user = f"Файл: {filename}\nЗадача: {task}\n\nКод:\n{code}\n\nОшибка:\n{error}"
        system = _FIX_SYS
    else:
        user = f"Файл: {filename}\nЗадача: {task}"
        system = _GEN_SYS
    from core.llm import chat_completion

    answer = chat_completion(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        role="brain",
        temperature=0.1,
        timeout=int(get("brain.timeout_sec", 90)),
        max_tokens=1800,
    )
    out = _strip_code(answer)
    if not out or not _looks_like_code(out):
        raise ValueError("модель не вернула код")
    return out


def run_python_file(path: Path) -> tuple[int, str]:
    from core.proc import run as run_hidden

    env = dict(__import__("os").environ, PYTHONIOENCODING="utf-8")
    try:
        r = run_hidden(
            [sys.executable, str(path)],
            cwd=str(path.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_timeout(),
            env=env,
        )
    except Exception as exc:
        msg = str(exc)
        if "timed out" in msg.lower() or "timeout" in msg.lower():
            return 1, f"таймаут скрипта ({_timeout()} с)"
        return 1, f"не запустился: {exc}"
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    text = out
    if r.returncode:
        tail = "\n".join(err.splitlines()[-8:])
        text = f"{out}\nОШИБКА: {tail}".strip() if out else f"ОШИБКА: {tail or err}"
    return r.returncode, (text or "(ничего не напечатано)")[:4000]


def write_run_fix(
    task: str,
    *,
    filename: str = "",
    code: str = "",
    path: Optional[Path] = None,
) -> str:
    global _last_script, _last_error, _last_task
    task = (task or "").strip()
    if not task and not code:
        return "Что написать в скрипте?"
    dest = path or _resolve_script(filename)
    current = _strip_code(code) if code else ""
    rounds = _max_rounds()
    log: list[str] = []
    _last_task = task or dest.name

    for i in range(rounds):
        if not current:
            try:
                current = _generate(task, dest.name)
            except Exception as exc:
                return f"Не смог написать {dest.name}: {exc}"
        dest.write_text(current, encoding="utf-8")
        _last_script = dest
        code_rc, output = run_python_file(dest)
        log.append(f"запуск {i + 1}: {output}")
        print(f"Скрипт {dest.name} ({code_rc}): {output[:500]}")
        if code_rc == 0:
            _last_error = ""
            return f"Написал и прогнал {dest}. {output}"
        _last_error = output
        if i >= rounds - 1:
            break
        try:
            current = _generate(task, dest.name, code=current, error=output)
            log.append(f"правка {i + 1}")
        except Exception as exc:
            return f"Упал {dest.name}: {output}. Починить не смог: {exc}"

    return f"Не починил за {rounds} попыток: {dest}. {_last_error}"


def _run_existing(name: str) -> str:
    global _last_script, _last_error
    if name:
        path = _resolve_script(name)
    elif _last_script is not None:
        path = _last_script
    else:
        return "Какой скрипт запустить?"
    if not path.is_file():
        return f"Нет файла {path}"
    _last_script = path
    rc, output = run_python_file(path)
    if rc:
        _last_error = output
        return f"Упал {path.name}: {output}"
    _last_error = ""
    return f"Прогнал {path.name}: {output}"


def _fix_existing(name: str, hint: str = "") -> str:
    path = _resolve_script(name) if name else _last_script
    if path is None or not path.is_file():
        return "Нет скрипта, который чинить"
    code = path.read_text(encoding="utf-8", errors="replace")
    task = hint or _last_task or path.name
    err = _last_error or "скрипт нужно исправить"
    return write_run_fix(task, filename=path.name, code=code, path=path)


def run_code_command(command: str) -> str:
    cmd = (command or "").strip()
    low = cmd.lower()
    for prefix in FIX_PREFIXES:
        if low.startswith(prefix):
            rest = cmd[len(prefix):].strip()
            name, task, _inline = _parse_file_and_task(rest)
            return _fix_existing(name, task)
    for prefix in RUN_PREFIXES:
        if low.startswith(prefix):
            rest = cmd[len(prefix):].strip()
            name, _task, _inline = _parse_file_and_task(rest)
            return _run_existing(name or rest)
    for prefix in WRITE_PREFIXES:
        if low.startswith(prefix):
            rest = cmd[len(prefix):].strip()
            name, task, inline = _parse_file_and_task(rest)
            code = _strip_code(inline) if inline else ""
            if not task and code:
                task = name or "скрипт"
            return write_run_fix(task, filename=name, code=code)
    return "Не понял, какой скрипт"


def try_code_command(command: str) -> Optional[str]:
    if not is_code_command(command):
        return None
    try:
        return run_code_command(command)
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Скрипт не вышел: {exc}"
