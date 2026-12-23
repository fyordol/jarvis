"""Сообщения в Telegram / Discord: человеку или в уже открытый чат."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from core.config import get

_WRITE = ("напиши ", "написать ", "отправь ", "отправить ", "передай ", "пиши ")
_TYPE_ONLY = ("напечатай ", "набери ", "введи ")

RECIPIENTS: dict[str, str] = {
    "другу": "друг", "друга": "друг", "друган": "друг", "другану": "друг",
    "бро": "друг", "корешу": "друг", "кенту": "друг", "приятелю": "друг",
    "маме": "мама", "мами": "мама", "мамой": "мама", "маман": "мама",
    "папе": "папа", "папи": "папа", "отцу": "папа",
    "брату": "брат", "братухе": "брат", "сестре": "сестра", "сестрёнке": "сестра",
    "бабушке": "бабушка", "дедушке": "дедушка", "деду": "дедушка",
    "девушке": "девушка", "деву": "девушка", "парню": "парень",
    "жене": "жена", "мужу": "муж",
    "учителю": "учитель", "преподу": "препод",
    "маме в": "мама",
}

MESSENGERS: list[tuple[str, str]] = [
    ("в телеграме", "telegram"), ("в телеграмме", "telegram"), ("в телеге", "telegram"),
    ("в тг", "telegram"), ("в telegram", "telegram"), ("телеге", "telegram"),
    ("в дискорде", "discord"), ("в дискорд", "discord"), ("в discord", "discord"),
    ("в вк", "вк"), ("во вконтакте", "вк"), ("в контакте", "вк"),
    ("в ватсапе", "whatsapp"), ("в вотсапе", "whatsapp"), ("в whatsapp", "whatsapp"),
]

COMPOSE_TASK = "нажми на поле ввода сообщения внизу чата"


@dataclass
class Message:
    who: str
    text: str
    messenger: str
    who_raw: str


def parse_message(command: str) -> Optional[Message]:
    cmd = (command or "").strip().lower()
    if not cmd or cmd.startswith(_TYPE_ONLY):
        return None
    if cmd.startswith("напиши в чат "):
        return None
    rest = ""
    for prefix in _WRITE:
        if cmd.startswith(prefix):
            rest = cmd[len(prefix):].strip()
            break
    if not rest:
        return None

    messenger = ""
    for marker, app in MESSENGERS:
        if marker in rest:
            messenger = app
            rest = rest.replace(marker, " ", 1)
            break
    rest = " ".join(rest.split())
    if rest.startswith("в "):
        rest = rest[2:].strip()

    words = rest.split()
    if not words:
        return None

    who = ""
    who_raw = ""
    idx = -1
    for i, word in enumerate(words):
        key = word.strip(".,!?")
        if key in RECIPIENTS:
            who = RECIPIENTS[key]
            who_raw = key
            idx = i
            break
    if not who:
        return None

    body = words[:idx] + words[idx + 1:]
    if body and body[0] in ("что", "чтобы", "шо"):
        body = body[1:]
    text = " ".join(body).strip(" .,!")
    return Message(who=who, text=text, messenger=messenger, who_raw=who_raw)


def is_message_command(command: str) -> bool:
    return parse_message(command) is not None


def parse_chat_text(command: str) -> Optional[str]:
    cmd = (command or "").strip().lower()
    prefix = "напиши в чат "
    if not cmd.startswith(prefix):
        return None
    text = cmd[len(prefix):].strip(" .,!")
    return text or None


def _pick_messenger(preferred: str) -> str:
    if preferred:
        return preferred
    from control.media import focus_running

    for name in ("telegram", "discord", "вк"):
        if focus_running(name):
            return name
    return str(get("message.app", "telegram") or "telegram")


def _sleep_open() -> None:
    time.sleep(float(get("timing.after_open", 0.8)))


def _focus_compose() -> str:
    from desktop.screen import run_screen_agent

    try:
        return run_screen_agent(COMPOSE_TASK)
    except Exception as exc:
        return f"не кликнул поле ({exc})"


def _compose_focused() -> bool:
    try:
        import uiautomation as auto

        ctrl = auto.GetFocusedControl()
        return ctrl is not None and ctrl.ControlTypeName in ("EditControl", "DocumentControl")
    except Exception:
        return False


def _ensure_compose() -> str:
    if _compose_focused():
        return "поле ввода уже в фокусе"
    return _focus_compose()


def _mark_pending() -> None:
    import desktop.screen as screen_agent

    screen_agent._pending_send = True


def type_in_chat(text: str, app: str = "") -> str:
    from control.keyboard import write
    from desktop.commands import execute_simple

    opened = ""
    if app:
        opened = execute_simple(f"открой {app}", skip_memory=True, allow_vision=False) or ""
        _sleep_open()
    clicked = _focus_compose()
    write(text)
    _mark_pending()
    prefix = (opened + ". ") if opened else ""
    return (
        f"{prefix}{clicked}. Набрал в чат «{text[:40]}», не отправил. "
        f"Скажи «отправить» или «нет»"
    )


def _open_person_chat(who: str, app: str) -> str:
    from control.keyboard import hotkey, press, write
    from desktop.commands import execute_simple

    opened = execute_simple(f"открой {app}", skip_memory=True, allow_vision=False) or f"Открыл {app}"
    _sleep_open()
    hotkey("ctrl", "k")
    time.sleep(0.35)
    write(who)
    time.sleep(0.55)
    press("enter")
    time.sleep(0.45)
    return opened


def try_message(command: str) -> Optional[str]:
    chat_text = parse_chat_text(command)
    if chat_text is not None:
        return type_in_chat(chat_text)

    parsed = parse_message(command)
    if parsed is None:
        return None
    if not parsed.text:
        hint = parsed.who_raw or parsed.who
        return f"Кому: {parsed.who}. Что написать {hint}? Скажи «напиши {hint} …» и текст"

    from control.keyboard import write

    app = _pick_messenger(parsed.messenger)
    opened = _open_person_chat(parsed.who, app)
    clicked = _ensure_compose()
    write(parsed.text)
    _mark_pending()
    who = parsed.who_raw or parsed.who
    return (
        f"{opened}. {clicked}. Сообщение {who} набрано, не отправлено. "
        f"Скажи «отправить» или «нет»"
    )
