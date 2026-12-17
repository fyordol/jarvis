"""Сложные команды: Composer 2.5 думает, руки Jarvis выполняют."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from core.config import get
from core.paths import REPO_ROOT

_agent = None
_agent_lock = threading.Lock()
_execute_step: Optional[Callable[[str], str]] = None
_busy = False
_tool_hits = 0
_REFUSAL = (
    "недоступн", "не выполнено", "mcp", "в этом чате",
    "custom-user-tools", "инструменты jarvis",
)

SYSTEM = """Ты Composer — мозг Джарвиса на Windows-ПК.

У тебя обычные инструменты Composer (поиск в интернете, чтение страниц) И руки Jarvis. Пользуйся поиском. Не пиши, что инструментов нет, MCP или Cursor — это ложь.

ДЗ, задачи, факты, «реши», «найди ответ» — сначала веб-поиск (ГДЗ, условие, разбор), потом решение по найденному. Не выдумывай номера из головы, если можно нагуглить.

ПК: jarvis_cmd / jarvis_type / jarvis_keys / jarvis_screen / jarvis_look / jarvis_script / jarvis_patch / jarvis_fetch / jarvis_click. Не правь репозиторий Jarvis без просьбы. Браузер пользователя — Яндекс Браузер.

Ответ пользователю — коротко и сухо, как свой человек за этим компом: факт в прошедшем времени («открыл ютуб», «не нашёл чат — какой?»). Без «сэр», «системы», «выполняю», «к вашим услугам», без восклицаний. Решения ДЗ и ответы на вопросы — полностью, но без вступлений.

Инструменты Jarvis:
- jarvis_cmd: открой X, закрой X, поиск на ютуб X, найди X (Яндекс), найди файл X, что я скачал, зайди на site.ru, файл/папка, громче, пауза, сделай дз …
- jarvis_type / jarvis_keys / jarvis_screen / jarvis_look / jarvis_web / jarvis_python / jarvis_wait
- jarvis_script: написать Python-файл, прогнать, по ошибке починить (цикл)
- jarvis_patch: правка файла в проекте + git diff (не алиас папки)
- jarvis_fetch: скачать URL, текст страницы, резюме (не сниппеты Яндекса)
- jarvis_click: клик с восстановлением — UI-дерево, иначе Tab+Enter / Ctrl+F, иначе скрин «хз»

Правила:
1. Сначала пойми всю фразу. «там/туда» — место, не текст. «открой телегу и напиши там привет» → открыть telegram, один jarvis_screen «кликни поле ввода сообщения и напиши привет».
2. Telegram/Discord: jarvis_keys ctrl+k → jarvis_type имя → jarvis_wait 0.8 → jarvis_keys enter → jarvis_type текст. Поле ввода после выбора чата уже в фокусе, jarvis_screen не нужен. Enter для отправки — только после «отправь сообщение».
3. Сначала окно, потом type/keys/screen.
4. jarvis_screen и jarvis_look — по ~10 секунд каждый. Сначала jarvis_cmd/jarvis_keys/jarvis_type. jarvis_screen — одной задачей на всё, что уже видно («кликни поле поиска и напиши X»), не два вызова подряд. Новый jarvis_screen — только после смены экрана. jarvis_look — только прочитать текст с экрана, не проверять перед вводом.
5. Ответ пользователю — по фактам поиска и инструментов.
6. Блок «Выделено пользователем» в контексте — это то, что он выделил мышкой. «это/этот файл/эта папка/выделенное» — про него. Файлы и папки читай по указанным путям (своими инструментами чтения или jarvis_python), выделенный текст уже в блоке.
"""


def _key() -> str:
    raw = str(get("composer.api_key", "") or "").strip()
    if raw:
        return raw
    env = REPO_ROOT / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, _, val = line.partition("=")
            if name.strip() == "CURSOR_API_KEY":
                return val.strip().strip('"').strip("'")
    return str(os.environ.get("CURSOR_API_KEY") or "").strip()


def enabled() -> bool:
    return bool(get("composer.enabled", True)) and bool(_key())


def should_handle(command: str, *, routed_kind: str = "") -> bool:
    """Только последняя ступень лестницы. Сам вызов — после локального пути и Qwen."""
    return enabled()


def _needs_desktop(command: str) -> bool:
    low = (command or "").lower()
    try:
        from skills.homework import is_homework_command

        if is_homework_command(low):
            return False
    except Exception:
        pass
    if any(w in low for w in ("реши", "ответ", "почему", "что такое", "объясни", "перевод")):
        return False
    try:
        from brain.router import route

        routed = route(low)
    except Exception:
        return False
    if routed is None:
        return False
    blob = " ".join(routed.steps)
    return any(blob.startswith(p) or f" {p}" in f" {blob}" for p in (
        "открой ", "закрой ", "напиши ", "нажми ", "клик", "отправь",
    ))


def _tool(name: str, **kwargs: Any) -> str:
    from brain.qwen import _Stop, _do
    from core.cancel import Cancelled

    try:
        obs, spoken = _do({"tool": name, **kwargs}, _execute_step or (lambda s: s))
    except _Stop as stop:
        return stop.message
    except Cancelled:
        return "пользователь сказал «стоп» — прекрати задачу и ничего больше не делай"
    if spoken:
        return spoken if not obs else f"{spoken}\n{obs}"
    return obs or "готово"


def _tools() -> dict:
    from cursor_sdk import CustomTool

    def wrap(name: str, execute):
        def run(args, _ctx):
            global _tool_hits
            _tool_hits += 1
            print(f"Composer → {name} {args}")
            return execute(args)

        return run

    return {
        "jarvis_cmd": CustomTool(
            description="Быстрая команда Jarvis: открой/закрой/найди/поиск на/громче/пауза/файл.",
            input_schema={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            execute=wrap("cmd", lambda a: _tool("cmd", text=a.get("text") or "")),
        ),
        "jarvis_type": CustomTool(
            description="Напечатать текст в активное окно.",
            input_schema={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            execute=wrap("type", lambda a: _tool("type", text=a.get("text") or "")),
        ),
        "jarvis_keys": CustomTool(
            description="Нажать клавиши. Пример: keys=['ctrl','l'] или keys=['enter'].",
            input_schema={
                "type": "object",
                "properties": {
                    "keys": {
                        "type": "array",
                        "items": {"type": "string"},
                    }
                },
                "required": ["keys"],
            },
            execute=wrap("keys", lambda a: _tool("keys", keys=a.get("keys") or [])),
        ),
        "jarvis_screen": CustomTool(
            description="Один скриншот (~10 с) и до 6 действий по нему: клики, ввод, клавиши. Пример: «кликни поле поиска и напиши котики».",
            input_schema={
                "type": "object",
                "properties": {"task": {"type": "string"}},
                "required": ["task"],
            },
            execute=wrap("screen", lambda a: _tool("screen", task=a.get("task") or "")),
        ),
        "jarvis_look": CustomTool(
            description="Скриншот (~10 с) и ответ на вопрос по нему. Только чтобы прочитать текст с экрана.",
            input_schema={
                "type": "object",
                "properties": {"question": {"type": "string"}},
                "required": ["question"],
            },
            execute=wrap("look", lambda a: _tool("look", question=a.get("question") or "что на экране?")),
        ),
        "jarvis_web": CustomTool(
            description="Поиск в интернете, вернёт краткий текст результатов.",
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            execute=wrap("web", lambda a: _tool("web", query=a.get("query") or "")),
        ),
        "jarvis_python": CustomTool(
            description="Короткий Python 3. Результат — то, что напечатал print. Пути: C:/Users/PC/...",
            input_schema={
                "type": "object",
                "properties": {"code": {"type": "string"}},
                "required": ["code"],
            },
            execute=wrap("python", lambda a: _tool("python", code=a.get("code") or "")),
        ),
        "jarvis_wait": CustomTool(
            description="Подождать секунды, максимум 5.",
            input_schema={
                "type": "object",
                "properties": {"seconds": {"type": "number"}},
                "required": ["seconds"],
            },
            execute=wrap("wait", lambda a: _tool("wait", seconds=a.get("seconds") or 1)),
        ),
        "jarvis_script": CustomTool(
            description="Написать Python-файл, прогнать, по ошибке починить. Цикл write→run→fix.",
            input_schema={
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "task": {"type": "string"},
                },
                "required": ["task"],
            },
            execute=wrap("script", lambda a: _tool("script", file=a.get("file") or "", task=a.get("task") or "")),
        ),
        "jarvis_patch": CustomTool(
            description="Поправить файл в проекте и вернуть git diff.",
            input_schema={
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "task": {"type": "string"},
                    "find": {"type": "string"},
                    "to": {"type": "string"},
                },
                "required": ["file"],
            },
            execute=wrap(
                "patch",
                lambda a: _tool(
                    "patch",
                    file=a.get("file") or "",
                    task=a.get("task") or "",
                    find=a.get("find") or "",
                    to=a.get("to") or "",
                ),
            ),
        ),
        "jarvis_fetch": CustomTool(
            description="Скачать URL, вытащить текст, кратко пересказать. Не поиск Яндекса.",
            input_schema={
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
            execute=wrap("fetch", lambda a: _tool("fetch", url=a.get("url") or "")),
        ),
        "jarvis_click": CustomTool(
            description="Клик по подписи: UI-дерево, пиксель, Tab+Enter, иначе скрин.",
            input_schema={
                "type": "object",
                "properties": {"target": {"type": "string"}},
                "required": ["target"],
            },
            execute=wrap("click", lambda a: _tool("click", target=a.get("target") or "")),
        ),
    }


def _local_opts():
    from cursor_sdk import LocalAgentOptions

    return LocalAgentOptions(cwd=str(REPO_ROOT), custom_tools=_tools())


def _options():
    from cursor_sdk import AgentOptions

    return AgentOptions(
        api_key=_key(),
        model=str(get("composer.model", "composer-2.5")),
        local=_local_opts(),
    )


def _get_agent():
    global _agent
    from core.proc import patch_cursor_bridge
    from cursor_sdk import Agent, CursorAgentError

    patch_cursor_bridge()
    with _agent_lock:
        if _agent is not None:
            return _agent
        try:
            _agent = Agent.create(_options())
        except TypeError:
            _agent = Agent.create(
                model=str(get("composer.model", "composer-2.5")),
                api_key=_key(),
                local=_local_opts(),
            )
        except CursorAgentError:
            raise
        print(f"Composer 2.5 подключён, инструментов: {len(_tools())}")
        return _agent


def close() -> None:
    global _agent
    with _agent_lock:
        agent = _agent
        _agent = None
    if agent is None:
        return
    try:
        agent.close()
    except Exception:
        pass


def used_tools() -> bool:
    return _tool_hits > 0


def looks_like_refusal(text: str) -> bool:
    low = (text or "").lower()
    return any(m in low for m in _REFUSAL)


def think(command: str, execute_step: Callable[[str], str]) -> str:
    global _execute_step, _busy, _tool_hits
    from brain.qwen import _context_block
    from cursor_sdk import CursorAgentError

    if _busy:
        return "Composer уже выполняет другую команду"
    _execute_step = execute_step
    _tool_hits = 0
    _busy = True
    try:
        from ui.app import set_voice_state

        set_voice_state("working", "думаю")
        try:
            from ui.stage import set_stage

            set_stage("think", "думаю", progress=-1)
        except Exception:
            pass
    except Exception:
        pass
    from core import cancel

    prompt = f"{SYSTEM}\n\n{_context_block()}\n\nЗадача: {command}"
    unhook = lambda: None
    try:
        agent = _get_agent()
        run = agent.send(prompt)
        print("Composer run", getattr(run, "id", ""))
        unhook = cancel.on_cancel(run.cancel)
        cancel.check()
        text = ""
        if hasattr(run, "text"):
            text = (run.text() or "").strip()
        result = run.wait() if hasattr(run, "wait") else None
        cancel.check()
        if result is not None and getattr(result, "status", "") == "error":
            return f"Composer не доделал: {getattr(result, 'result', '') or text or 'ошибка'}"
        spoken = text or (getattr(result, "result", None) if result is not None else "") or "сделал"
        if looks_like_refusal(spoken):
            print("Composer отказ, локальный путь")
            return ""
        if not _tool_hits and _needs_desktop(command):
            print("Composer не взял инструменты, локальный путь")
            return ""
        try:
            from skills.homework import is_homework_command

            if is_homework_command(command) and not _tool_hits and len(spoken) < 240:
                print("Composer мало по ДЗ, локальный решатель")
                return ""
        except Exception:
            pass
        if not _tool_hits:
            print("Composer ответил без jarvis_* (встроенный поиск ок)")
        return spoken
    except CursorAgentError as exc:
        cancel.check()
        print("Composer старт:", exc)
        close()
        return ""
    except Exception as exc:
        cancel.check()
        print("Composer:", exc)
        close()
        return ""
    finally:
        unhook()
        _busy = False
        _execute_step = None
