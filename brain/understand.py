"""Сначала понять всю фразу, потом шаги. «там» — место, не текст."""
from __future__ import annotations

import re
from typing import Optional

PLACE = ("там", "туда", "здесь", "тут", "сюда")
WRITE_VERBS = ("напиши", "написать", "напечатай", "введи", "набери", "отправь", "передай", "пиши")
OPEN_VERBS = ("открой", "открыть", "запусти", "запустить", "вруби")
MESSENGER_CANON = ("telegram", "discord", "вк")

_OPEN_WRITE = re.compile(
    r"^(?:открой|открыть|запусти|запустить|вруби)\s+(.+?)\s+"
    r"(?:и|потом|затем|,)\s+"
    r"(?:напиши|написать|напечатай|введи|набери|отправь|передай|пиши)\s+"
    r"(?:(?:там|туда|здесь|тут|сюда)\s+)?"
    r"(.+)$",
    re.IGNORECASE,
)
_IN_APP_WRITE = re.compile(
    r"^(?:напиши|написать|напечатай|введи|набери)\s+"
    r"(?:(?:там|туда|здесь|тут|сюда)\s+)?"
    r"(?:в|во)\s+(.+?)\s+"
    r"(.+)$",
    re.IGNORECASE,
)
_CHAT_WRITE = re.compile(
    r"^(?:напиши|написать|напечатай|введи|набери)\s+в\s+чат\s+(.+)$",
    re.IGNORECASE,
)
_BARE_PLACE_WRITE = re.compile(
    r"^(?:напиши|написать|напечатай|введи|набери)\s+"
    r"(?:там|туда|здесь|тут|сюда)\s+(.+)$",
    re.IGNORECASE,
)


def _fold(text: str) -> str:
    return text.lower().replace("ё", "е")


def _is_messenger(name: str) -> bool:
    n = _fold(name)
    return any(m in n for m in ("telegram", "телег", "тг", "discord", "дискорд", "дис", " вк", "вк", "ватсап", "whatsapp"))


def _canon_app(raw: str) -> str:
    from brain.router import canon_target

    return canon_target(raw.strip())


def _strip_place(text: str) -> str:
    words = text.split()
    while words and _fold(words[0]) in PLACE:
        words = words[1:]
    if words and words[0] in ("что", "чтобы", "шо"):
        words = words[1:]
    return " ".join(words).strip(" .,!")


def _last_messenger() -> str:
    try:
        from core.memory import get_last_action
    except Exception:
        return ""
    last = get_last_action() or {}
    blob = _fold(f"{last.get('command', '')} {last.get('result', '')}")
    if any(w in blob for w in ("telegram", "телег", "тг")):
        return "telegram"
    if any(w in blob for w in ("discord", "дискорд")):
        return "discord"
    if "вк" in blob or "вконтакте" in blob:
        return "вк"
    return ""


def _as_person_message(body: str, app: str) -> Optional[str]:
    from skills.message import parse_message

    parsed = parse_message("напиши " + body)
    if parsed is None or not parsed.text:
        return None
    marker = {
        "telegram": "в телеге",
        "discord": "в дискорде",
        "вк": "в вк",
    }.get(app, f"в {app}" if app else "")
    who = parsed.who_raw or parsed.who
    if marker:
        return f"напиши {who} {marker} {parsed.text}"
    return f"напиши {who} {parsed.text}"


def understand(command: str) -> Optional[list[str]]:
    """Разбор целой фразы. None — пусть дальше режет обычный роутер."""
    from brain.router import normalize

    cmd = normalize(command)
    if not cmd:
        return None

    from skills.message import parse_chat_text, parse_message

    if parse_chat_text(cmd) or parse_message(cmd):
        return [cmd]

    m = _CHAT_WRITE.match(cmd)
    if m:
        text = _strip_place(m.group(1))
        return [f"напиши в чат {text}"] if text else None

    m = _OPEN_WRITE.match(cmd)
    if m:
        app = _canon_app(m.group(1))
        body = _strip_place(m.group(2))
        if not body:
            return None
        person = _as_person_message(body, app)
        if person:
            return [person]
        if _is_messenger(app):
            return [f"открой {app}", f"напиши в чат {body}"]
        return [f"открой {app}", f"напиши {body}"]

    m = _IN_APP_WRITE.match(cmd)
    if m:
        app_raw, body = m.group(1), _strip_place(m.group(2))
        if app_raw.strip() == "чат" or not body:
            return [f"напиши в чат {body}"] if body else None
        app = _canon_app(app_raw)
        person = _as_person_message(body, app)
        if person:
            return [person]
        if _is_messenger(app):
            return [f"открой {app}", f"напиши в чат {body}"]
        return None

    m = _BARE_PLACE_WRITE.match(cmd)
    if m:
        body = _strip_place(m.group(1))
        if not body:
            return None
        person = _as_person_message(body, _last_messenger())
        if person:
            return [person]
        app = _last_messenger()
        if app:
            return [f"напиши в чат {body}"]
        return [f"напиши {body}"]

    return None
