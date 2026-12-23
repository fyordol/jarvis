"""Мозг на Cursor SDK: один живой агент с инструментами Jarvis."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from brain import confirm, tools
from core import cancel
from core.config import get, secret
from core.proc import patch_cursor_bridge

PREFIX = "jarvis_"
# Из встроенных инструментов Cursor — только безопасные: shell и правки обошли бы подтверждения.
BUILTIN_TOOLS = ["mcp", "webSearch", "read"]

_agent = None
_turns = 0
_used_at = 0.0
_lock = threading.RLock()


def api_key() -> str:
    return str(get("composer.api_key", "") or "").strip() or secret("CURSOR_API_KEY")


def tool_result(value) -> str | dict:
    if isinstance(value, tools.Shot):
        return {"content": [
            {"type": "text", "text": value.text},
            {"type": "image", "data": value.jpeg_b64, "mimeType": "image/jpeg"},
        ]}
    return str(value)


def _execute(name: str):
    def run(args, _context=None):
        try:
            return tool_result(tools.call(name, dict(args)))
        except confirm.Hold as held:
            return f"Ждём подтверждение пользователя. Больше ничего не делай и спроси его: {held}"
        except cancel.Cancelled:
            return "Пользователь сказал «стоп». Прекрати задачу."

    return run


def custom_tools() -> dict:
    from cursor_sdk import CustomTool

    return {
        PREFIX + spec.name: CustomTool(description=spec.about, input_schema=spec.schema(), execute=_execute(spec.name))
        for spec in tools.TOOLS.values()
        if spec.name != "web_search"
    }


def _create():
    from cursor_sdk import Agent, AgentOptions, LocalAgentOptions

    patch_cursor_bridge()
    # Отдельная папка: в репозитории Jarvis агент подхватил бы чужие правила и скиллы.
    workdir = Path.home() / "Documents" / "Jarvis"
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        options = AgentOptions(
            api_key=api_key(),
            model=str(get("composer.model", "composer-2.5")),
            local=LocalAgentOptions(cwd=str(workdir), custom_tools=custom_tools()),
            tools=BUILTIN_TOOLS,
        )
    except TypeError:
        raise RuntimeError("старый cursor-sdk, обнови: pip install -U cursor-sdk") from None
    return Agent.create(options)


def _session() -> tuple[object, bool]:
    """Живой агент и признак, что в нём ещё не было разговора.
    После простоя или долгого диалога начинаем с чистого листа, чтобы не тормозить."""
    global _agent, _turns, _used_at
    with _lock:
        idle = time.time() - _used_at > float(get("agent.session_idle_min", 20)) * 60
        long = _turns >= int(get("agent.session_max_turns", 25))
        if _agent is not None and (idle or long):
            close()
        if _agent is None:
            _agent = _create()
            _turns = 0
        _used_at = time.time()
        return _agent, _turns == 0


def warm() -> None:
    """Поднять мост и агента заранее, чтобы первая команда не ждала."""
    _session()


def close() -> None:
    global _agent
    with _lock:
        agent, _agent = _agent, None
    if agent is not None:
        try:
            agent.close()
        except Exception as exc:
            print("Composer close:", exc)


def run(command: str, system: str, context: str) -> str:
    global _turns
    agent, first = _session()
    prompt = f"{context}\n\nЗадача: {command}"
    if first:
        prompt = f"{system}\n\n{prompt}"
    unhook = lambda: None
    try:
        run_ = agent.send(prompt)
        _turns += 1
        unhook = cancel.on_cancel(run_.cancel)
        cancel.check()
        result = run_.wait()
        cancel.check()
        text = str(getattr(result, "result", "") or "").strip() or run_.text().strip()
        if getattr(result, "status", "") == "error":
            close()
            return f"Composer не доделал: {text or 'ошибка'}"
        return text or "сделал"
    except Exception:
        cancel.check()
        close()
        raise
    finally:
        unhook()
