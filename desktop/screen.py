"""Экранный агент: один скриншот → план с координатами → клик без второго LLM."""
import time
from typing import Optional

from core import cancel
from core.config import get
from control.keyboard import hotkey, press, write
from core.llm import chat_completion
from core.memory import build_memory_hints, set_last_action
from control.mouse import move_and_click, scroll
from desktop.ui_intents import vision_intent_hint
from desktop.ui_tree import find_ui_element
from desktop.vision import from_model_coords, invalidate_shot_cache, screenshot_for_vision

SCREEN_AGENT_MARKERS = (
    "отправь", "отправить", "сообщение", "комментар",
    "на экране", "что на экране", "прочитай экран",
    "иконк", "кнопк", "поле ввода", "чат", "напиши в",
    "кликни", "нажми", "выбери", "перейди",
    "скач", "download", "сохран", "установ",
    "лайк", "подписк", "поделись", "share",
    "play", "плей", "воспроизв",
)

SIMPLE_SKIP = (
    "громче", "тише", "пауза", "посчитай", "вычисли", "сколько будет",
    "покажи папку", "выполни", "запомни", "забудь", "покажи память",
    "покажи паттерны", "громче на", "тише на",
)

UI_OPEN_WORDS = (
    "комментар", "вкладк", "иконк", "кнопк", "меню", "чат",
    "поле", "видео", "результат", "настройк", "профил", "уведомлен",
)

SYSTEM_PROMPT = """Ты экранный агент Jarvis. Видишь скриншот и выполняешь задачу пользователя.

Верни ТОЛЬКО JSON-массив, без текста вокруг.

Доступные action:
- click: {"action":"click","x":123,"y":456,"target":"что кликнул"}
- click_object: {"action":"click_object","target":"точная подпись кнопки"}  // только для кнопки с текстом, если совсем не видишь, где она
- write: {"action":"write","text":"..."}
- press: {"action":"press","key":"enter"}
- hotkey: {"action":"hotkey","keys":["ctrl","l"]}
- scroll: {"action":"scroll","amount":-3}
- wait: {"action":"wait","seconds":0.4}

Правила:
1. Для кликов почти всегда используй click с x,y — центр кликабельной области на ЭТОМ скриншоте, в сетке 0..1000.
2. Ищи по НАЗНАЧЕНИЮ, не по точному тексту. «скачай» = иконка загрузки / стрелка вниз / Save, даже без слова Download.
3. Перед write кликни поле ввода.
4. Не более 6 шагов. Сделай с этого скриншота ВСЮ задачу, что на нём видна (клик + ввод + клавиша), второго скриншота не будет. Не добавляй wait без нужды.
5. Отправить сообщение — только press enter. Не кликай кнопку отправки, самолёт, Send.
6. Координаты — целые JSON-числа БЕЗ запятой внутри: {"action":"click","x":439,"y":10,"target":"..."}. Не пиши 439,10.
"""

_pending_send: bool = False
SEND_ONLY = (
    "отправь", "отправить", "отправь сообщение", "отправить сообщение",
    "отправь смс", "send", "send message",
)
SEND_CONFIRM = (*SEND_ONLY, "да", "да отправь", "enter", "энтер")
SEND_CLICK = ("отправ", "send", "самолет", "самолёт", "paper plane", "submit")


def _is_send_only(command: str) -> bool:
    return command.strip().lower().strip(".!") in SEND_ONLY


def _looks_like_send_click(act: dict, command: str = "") -> bool:
    target = str(act.get("target") or "").lower()
    if any(w in target for w in SEND_CLICK):
        return True
    low = (command or "").lower()
    if not target and any(w in low for w in ("отправь", "отправить", "send")) and "сообщен" in low:
        return True
    return False


def needs_screen_agent(command: str) -> bool:
    command = command.strip().lower()
    if not command:
        return False
    if command.startswith("напиши в чат "):
        return False
    if any(command.startswith(s) or command == s for s in SIMPLE_SKIP):
        return False
    key_tail = command[6:].strip() if command.startswith("нажми ") else ""
    if key_tail in ("enter", "энтер", "escape", "эскейп", "tab", "таб", "пробел", "space"):
        return False
    if _is_send_only(command):
        return False
    if any(m in command for m in SCREEN_AGENT_MARKERS):
        return True
    if command.startswith("открой "):
        target = command[len("открой "):].strip()
        if any(w in target for w in UI_OPEN_WORDS):
            return True
        if target and not any(name in target for name in ("http", ".com", ".ru")):
            if len(target.split()) <= 3 and any(
                w in target for w in ("перв", "втор", "верх", "низ", "справа", "слева")
            ):
                return True
    return False


def try_confirm_send(command: str) -> Optional[str]:
    global _pending_send
    raw = command.strip().lower().strip(".!")
    if _pending_send:
        if raw in SEND_CONFIRM:
            _pending_send = False
            press("enter")
            return "Отправил сообщение"
        if raw in ("нет", "отмена", "не отправляй"):
            _pending_send = False
            return "Отправка отменена"
        return None
    if raw in SEND_ONLY:
        press("enter")
        return "Отправил сообщение"
    return None


def _parse_actions(answer: str) -> list[dict]:
    from core.jsonutil import loads_loose

    actions = loads_loose(answer)
    if not isinstance(actions, list):
        raise ValueError("Ответ не массив")
    return [a for a in actions if isinstance(a, dict)]


def get_screen_plan(
    command: str, *, error_context: str = "", shot: Optional[tuple] = None
) -> tuple[list[dict], tuple[int, int, int, int], tuple]:
    if shot is None:
        shot = screenshot_for_vision(force=True)
    image_b64, img_w, img_h, screen_w, screen_h = shot
    memory_hints = build_memory_hints(command)
    err_block = f"\nПредыдущая ошибка: {error_context}\nСкорректируй план." if error_context else ""
    intent = vision_intent_hint(command)

    user_text = f"""Задача пользователя: {command}
Координаты click — в сетке 0..1000 по каждой оси: x=0 левый край, x=1000 правый, y=0 верх, y=1000 низ.
{intent}
{memory_hints}{err_block}
Верни JSON-массив действий."""

    answer = chat_completion(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                ],
            },
        ],
        role="screen_agent",
        temperature=0.1,
        timeout=int(get("vision.timeout_sec", 45)),
    )
    print(f"Экранный агент, план: {answer}")
    return _parse_actions(answer), (img_w, img_h, screen_w, screen_h), shot


def _after_click_pause() -> None:
    time.sleep(float(get("timing.after_click", 0.12)))


def _click_xy(x: float, y: float, dims: tuple[int, int, int, int], target: str = "") -> None:
    _, _, screen_w, screen_h = dims
    sx, sy = from_model_coords(float(x), float(y), screen_w, screen_h)
    print(f"Клик {target or ''} -> ({sx},{sy})")
    move_and_click(sx, sy)
    invalidate_shot_cache()
    _after_click_pause()


def execute_screen_plan(
    actions: list[dict],
    *,
    require_send_confirm: bool = False,
    command: str = "",
    dims: tuple[int, int, int, int] = (1280, 720, 1920, 1080),
) -> tuple[str, Optional[str], bool]:
    global _pending_send
    results = []

    for act in actions[:6]:
        cancel.check()
        atype = act.get("action")
        print(f"-> Экранный шаг: {act}")

        if atype in ("click", "click_xy", "click_object") and _looks_like_send_click(act, command):
            atype = "press"
            act = {**act, "key": "enter"}

        if atype in ("click", "click_xy"):
            if act.get("x") is None or act.get("y") is None:
                atype = "click_object"
            else:
                _click_xy(act["x"], act["y"], dims, str(act.get("target", "")))
                results.append(f"клик: {act.get('target', 'по координатам')}")
                continue

        if atype == "click_object":
            target = act.get("target", "").strip()
            if not target:
                continue
            uia = find_ui_element(target)
            coords = uia.get("coords") if uia else None
            if coords is None:
                return (
                    f"Не нашёл «{target}»",
                    f"для «{target}» нет x,y — дай click с координатами центра на этом скриншоте",
                    bool(results),
                )
            move_and_click(*coords)
            invalidate_shot_cache()
            _after_click_pause()
            results.append(f"клик: {target}")

        elif atype == "write":
            text = act.get("text", "")
            if text:
                write(text)
                results.append(f"ввод: {text[:30]}")

        elif atype == "press":
            key = act.get("key", "enter")
            if require_send_confirm and key in ("enter", "return"):
                _pending_send = True
                msg = " → ".join(results) if results else "сделал"
                return f"{msg}. Сообщение готово. Скажи «отправить» или «да».", None, True
            press(key)
            results.append(f"нажал {key}")

        elif atype == "hotkey":
            keys = act.get("keys", [])
            if keys:
                hotkey(*keys)
                results.append(f"hotkey: {'+'.join(keys)}")

        elif atype == "scroll":
            scroll(int(act.get("amount", -3)))
            results.append("прокрутка")

        elif atype == "wait":
            cancel.sleep(min(float(act.get("seconds", 0.4)), 3))

    if not results:
        return "Экранный агент не выполнил шагов", "пустой план", False
    return "Выполнил на экране: " + " → ".join(results), None, True


def run_screen_agent(command: str) -> str:
    if _is_send_only(command):
        press("enter")
        set_last_action(command, "Отправил сообщение")
        return "Отправил сообщение"
    require_confirm = False
    from desktop.click_path import click_target_of, click_with_recovery, is_click_command

    if is_click_command(command):
        hit = click_with_recovery(click_target_of(command))
        if hit.get("ok"):
            set_last_action(command, hit["result"])
            return str(hit["result"])
    elif not any(w in command for w in ("напиши", "введи", " потом ", " затем ")):
        uia = find_ui_element(command)
        if uia and uia.get("coords"):
            move_and_click(*uia["coords"])
            invalidate_shot_cache()
            msg = f"Нажал: {command}"
            set_last_action(command, msg)
            return msg

    max_replan = int(get("vision.replan_count", 1))
    error_ctx = ""
    result = "Не удалось выполнить на экране"
    shot = None

    for attempt in range(max_replan + 1):
        cancel.check()
        if shot is None:
            shot = screenshot_for_vision(force=True)
        try:
            actions, dims, shot = get_screen_plan(command, error_context=error_ctx, shot=shot)
        except Exception as e:
            error_ctx = str(e)
            print(f"План JSON: {e}")
            if attempt >= max_replan:
                return f"Не смог составить план: {e}"
            continue

        if not actions:
            if attempt >= max_replan:
                return "Экранный агент вернул пустой план"
            error_ctx = "пустой план"
            continue

        result, err, acted = execute_screen_plan(
            actions, require_send_confirm=require_confirm, command=command, dims=dims
        )
        if err is None:
            set_last_action(command, result)
            return result
        if acted:
            shot = None
        error_ctx = err
        print(f"Replan {attempt + 1}: {err}")

    set_last_action(command, result)
    return result
