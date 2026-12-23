"""Мгновенные команды без модели. Всё, в чём есть сомнение, уходит агенту."""
from __future__ import annotations

import re
from typing import Optional

from brain import confirm
from control.keyboard import COMMANDS
from control.media import try_media_command
from core.cancel import is_stop_phrase
from desktop import apps

STOP_PHRASES = {"хватит читать", "перестань читать", "стоп чтение"}
FILLERS = {"джарвис", "жарвис", "jarvis", "пожалуйста", "плиз", "пж", "ну", "слушай", "эй", "мне"}
# С этих слов начинаются просьбы агенту, даже если внутри есть «тише» или «пауза».
TALK = {"напиши", "отправь", "скажи", "найди", "запомни", "напомни", "прочитай", "объясни"}


def clean(command: str) -> str:
    """Без обращения и вежливости. Регистр сохраняется."""
    words = [w for w in command.split() if w.lower().strip(",.!?") not in FILLERS]
    return " ".join(words).strip(" ,.!?")


def try_reflex(command: str) -> Optional[str]:
    answered = confirm.resolve(clean(command) or command)
    if answered is not None:
        return answered
    low = clean(command).lower()
    if low in STOP_PHRASES or (len(low.split()) == 1 and is_stop_phrase(low)):
        return "остановил"
    return quick(command)


def quick(command: str) -> Optional[str]:
    """Только мгновенные действия, без «да/нет» и «стоп»."""
    text = clean(command)
    low = text.lower()
    words = low.split()
    if not words:
        return None
    if low in COMMANDS:
        COMMANDS[low]()
        return "сделал"
    if len(words) <= 4 and words[0] not in TALK:
        media = try_media_command(low)
        if media:
            return media

    verb, rest = words[0], text[len(words[0]):].strip()
    if not rest:
        return None
    if verb == "загугли":
        return apps.web_search_in_browser(rest)
    if len(words) > 4 or re.search(r"(^| )(и|потом|затем)( |$)|,", rest.lower()):
        return None
    if verb in ("открой", "запусти", "включи"):
        return apps.open_target(rest)
    if verb == "закрой":
        return apps.close_app(rest)
    return None
