"""Необратимое действие ждёт «да» от пользователя."""
from __future__ import annotations

from typing import Callable, Optional

YES = {"да", "да выполни", "выполняй", "подтверждаю", "да давай", "делай", "отправить", "отправь", "да отправить"}
NO = {"нет", "отмена", "не надо", "не отправляй", "стоп"}

_pending: Optional[tuple[str, Callable[[], str]]] = None


class Hold(Exception):
    """Действие отложено, в args[0] вопрос пользователю."""


def hold(question: str, action: Callable[[], str]) -> None:
    global _pending
    _pending = (question, action)
    raise Hold(question)


def question() -> str:
    return _pending[0] if _pending else ""


def resolve(command: str) -> Optional[str]:
    """Ответ на «да»/«нет». Любая другая команда отменяет отложенное действие."""
    global _pending
    if _pending is None:
        return None
    word = command.lower().replace(",", "").strip(" .!")
    _, action = _pending
    _pending = None
    if word in YES:
        return action()
    if word in NO:
        return "отменил"
    return None
