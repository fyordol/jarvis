"""Универсальные инструменты агента. Ни один не знает про конкретные задачи."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from brain import confirm, web
from core import cancel, memory, schedule
from core.config import get
from core.paths import BUS_DIR
from core.proc import popen
from desktop import apps, files, screen, ui_tree

DANGER = (
    r"\brmtree\b", r"\bos\.remove\b", r"\bos\.unlink\b", r"\.unlink\(", r"\brmdir\b", r"\bos\.system\b",
    r"\bsubprocess\b", r"\bwinreg\b", r"\bshutdown\b", r"\bctypes\b", r"send2trash",
    r"requests\.(?:post|put|delete|patch)", r"\bsmtplib\b", r"\bos\.replace\b", r"shutil\.move", r"\.rename\(",
)
MESSENGERS = ("дискорд", "discord", "телеграм", "telegram", "телег", " тг", "вк", "whatsapp", "ватсап", "чат", "личк")
SEND_WORDS = ("напиши", "отправь", "сообщ", "ответь", "передай")
MAX_OUTPUT = 4000


@dataclass
class Turn:
    """Что инструменты знают о текущей задаче."""

    grid: bool = False
    messaging: bool = False
    background: bool = False
    started: datetime | None = None
    switcher: bool = False
    frame: tuple[int, int] = (1000, 1000)
    screen: tuple[int, int] = (1000, 1000)


turn = Turn()


def begin_turn(command: str, *, grid: bool, background: bool = False) -> None:
    """grid: модель даёт координаты в сетке 0..1000, а не в пикселях картинки."""
    global turn
    low = f" {command.lower()} "
    messaging = any(m in low for m in MESSENGERS) and any(v in low for v in SEND_WORDS)
    turn = Turn(grid=grid, messaging=messaging, background=background, started=datetime.now())


@dataclass
class Shot:
    text: str
    jpeg_b64: str


@dataclass(frozen=True)
class Tool:
    name: str
    about: str
    args: dict[str, tuple[str, str]]
    required: tuple[str, ...]
    run: Callable[..., Any]
    looks: bool
    stage: str
    final: bool = False

    def schema(self) -> dict:
        props = {k: {"type": t, "description": d} for k, (t, d) in self.args.items()}
        return {"type": "object", "properties": props, "required": list(self.required)}


TOOLS: dict[str, Tool] = {}


def tool(about: str, *, required: str = "", looks: bool = False, stage: str = "think", final: bool = False,
         **args: tuple[str, str]):
    """looks: результат надо прочитать, прежде чем отвечать пользователю.
    final: после успешного вызова продолжать нечего, даже если модель не поставила done."""

    def wrap(fn):
        name = fn.__name__.rstrip("_")
        TOOLS[name] = Tool(name, about, args, tuple(required.split()), fn, looks, stage, final)
        return fn

    return wrap


def call(name: str, args: dict) -> Any:
    """Запуск инструмента. Ошибка возвращается текстом; confirm.Hold и отмена пролетают наверх."""
    cancel.check()
    spec = TOOLS.get(name)
    if spec is None:
        return f"нет инструмента {name}"
    kwargs = {k: v for k, v in (args or {}).items() if k in spec.args}
    missing = [k for k in spec.required if k not in kwargs]
    if missing:
        return f"не хватает: {', '.join(missing)}"
    _report(spec, kwargs)
    try:
        return spec.run(**kwargs)
    except confirm.Hold:
        raise
    except Exception as exc:
        return f"ошибка: {exc}"


def _report(spec: Tool, kwargs: dict) -> None:
    detail = str(next(iter(kwargs.values()), ""))[:80]
    print(f"→ {spec.name} {detail}")
    try:
        from ui.stage import set_stage

        set_stage(spec.stage, detail, step=f"{spec.name} {detail}".strip())
    except Exception:
        pass


def _gate(question: str, action: Callable[[], str]) -> str:
    if turn.background:
        return "в фоновой задаче это нельзя: только расскажи пользователю"
    confirm.hold(question, action)
    return ""


@tool("Открыть программу, сайт, URL, файл или папку", required="target", stage="click",
      target=("string", "имя программы или сайта, URL или путь"))
def open_(target: str) -> str:
    result = apps.open_target(target)
    return result or f"не знаю «{target}»: найди через find_files, web_search или глазами на экране"


@tool("Снимок экрана. Бери, только когда правда надо увидеть", looks=True, stage="search")
def screenshot() -> Shot:
    image, width, height, screen_w, screen_h = screen.capture()
    turn.screen = (screen_w, screen_h)
    turn.frame = (1000, 1000) if turn.grid else (width, height)
    units = "сетка 0..1000 по обеим осям" if turn.grid else f"пиксели картинки {width}x{height}"
    return Shot(f"Координаты для click: {units}. Копия: {screen.SCREEN.as_posix()}", image)


@tool("Клик. Лучше по подписи name (быстро, без скриншота), иначе по x,y с последнего screenshot",
      stage="click", name=("string", "подпись кнопки или ссылки в активном окне"),
      x=("number", "x"), y=("number", "y"),
      button=("string", "left, right или double"))
def click(name: str = "", x: float = -1, y: float = -1, button: str = "left") -> str:
    from control import mouse

    if name:
        point = ui_tree.find(name)
        if point is None:
            return f"«{name}» по подписи не найден, сделай screenshot и кликни по координатам"
    elif float(x) >= 0 and float(y) >= 0:
        point = screen.to_screen(x, y, turn.frame, turn.screen)
    else:
        return "нужен name или x и y"
    action = {"right": mouse.right_click, "double": mouse.double_click}.get(button, mouse.move_and_click)
    action(*point)
    return f"кликнул {name or point}"


@tool("Прокрутка активного окна", required="amount", stage="click",
      amount=("integer", "щелчки колеса, отрицательное вниз"))
def scroll(amount: int) -> str:
    from control import mouse

    step = 120 if sys.platform == "win32" else 1
    mouse.scroll(int(amount) * step)
    return "прокрутил"


@tool("Напечатать текст в активное окно", required="text", stage="click", text=("string", "текст"))
def type_(text: str) -> str:
    from control.keyboard import write

    write(str(text))
    return f"напечатал {len(str(text))} символов"


@tool("Клавиши: enter, esc, tab, ctrl+l, alt+tab, win", required="combo", stage="click",
      combo=("string", "клавиша или комбинация через +"))
def keys(combo: str) -> str:
    from control.keyboard import hotkey

    parts = [k for k in re.split(r"[+\s]+", str(combo).lower()) if k]
    enter = parts in (["enter"], ["return"])
    picks_chat = enter and turn.switcher
    turn.switcher = parts == ["ctrl", "k"]
    if enter and not picks_chat and turn.messaging and get("safety.confirm_messages", True):
        def send() -> str:
            hotkey("enter")
            return "отправил"

        return _gate("Сообщение набрано. Проверь чат и скажи «отправить» или «нет»", send)
    hotkey(*parts)
    return f"нажал {'+'.join(parts)}"


@tool("Подождать, максимум 10 секунд", required="seconds", seconds=("number", "секунды"))
def wait(seconds: float) -> str:
    cancel.sleep(min(max(float(seconds), 0), 10))
    return "подождал"


def run_python(code: str) -> str:
    scripts = BUS_DIR / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    path = scripts / f"task_{int(time.time() * 1000)}.py"
    path.write_text(code, encoding="utf-8")
    process = popen(
        [sys.executable, str(path)], cwd=str(Path.home()), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    unhook = cancel.on_cancel(process.kill)
    try:
        out, err = process.communicate(timeout=int(get("safety.python_timeout_sec", 60)))
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        return "таймаут скрипта"
    finally:
        unhook()
    cancel.check()
    out = out.strip()
    if process.returncode:
        tail = "\n".join(err.strip().splitlines()[-6:])
        out = f"{out}\nОШИБКА: {tail}".strip()
    return (out or "(ничего не напечатано)")[:MAX_OUTPUT]


@tool("Python на этом ПК: всё, для чего нет отдельного инструмента. Результат — вывод print",
      required="code", looks=True, code=("string", "код Python 3, пути прямыми слешами"))
def python(code: str) -> str:
    if get("safety.confirm_risky_code", True) and any(re.search(p, code) for p in DANGER):
        print("Скрипт ждёт подтверждения:\n" + code)
        return _gate(
            "Скрипт меняет или удаляет файлы или систему. Выполнить? Скажи «да, выполни» или «нет»",
            lambda: f"выполнил. {run_python(code)[:300]}",
        )
    return run_python(code)


@tool("Найти файлы по имени (понимает синонимы: билеты = tickets, exam)", required="query", looks=True,
      stage="search", query=("string", "что искать"))
def find_files(query: str) -> str:
    return "\n".join(p.as_posix() for p in files.search(str(query))) or "не нашёл"


@tool("Прочитать txt, md, pdf, docx", required="path", looks=True, stage="search",
      path=("string", "путь"), offset=("integer", "с какого символа, если файл длинный"))
def read_file(path: str, offset: int = 0) -> str:
    target = files.resolve(path)
    if not target.is_file():
        return f"файл не найден: {target}"
    text = files.read_text(target)
    start = max(0, int(offset))
    part = text[start:start + 20000]
    if start + len(part) < len(text):
        part += f"\n…дальше есть ещё, offset={start + len(part)}"
    return part or "в файле нет текста (возможно, это скан: открой и посмотри screenshot)"


@tool("Поиск в интернете", required="query", looks=True, stage="search", query=("string", "запрос"))
def web_search(query: str) -> str:
    return web.search(str(query))


@tool("Прочитать страницу по URL", required="url", looks=True, stage="download", url=("string", "адрес"))
def fetch(url: str) -> str:
    return web.fetch(str(url))


@tool("Показать в левой панели. path — открыть файл; text — новый документ (черновик, решение); "
      "path и text — переписать файл и показать", stage="click",
      path=("string", "путь к файлу"), text=("string", "содержимое в markdown"), title=("string", "имя документа"))
def show(path: str = "", text: str = "", title: str = "") -> str:
    from ui.pane import offer_file

    if not path and not text:
        return "нужен path или text"
    if path:
        target = files.resolve(path)
    else:
        name = re.sub(r'[\\/:*?"<>|]+', "", title).strip()[:60] or f"черновик {time.strftime('%d.%m %H-%M')}"
        target = Path.home() / "Documents" / "Jarvis" / f"{name}.md"
    if text:
        def write() -> str:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(text), encoding="utf-8")
            offer_file(target)
            return f"записал {target.name}"

        if target.exists() and not target.resolve().is_relative_to((Path.home() / "Documents" / "Jarvis").resolve()):
            return _gate(f"Перезаписать {target.name}? Скажи «да» или «нет»", write)
        write()
    elif not target.is_file():
        return f"файл не найден: {target}"
    else:
        offer_file(target)
    return f"слева: {target.as_posix()}"


@tool("Прочитать вслух текст или целый файл (файл заодно целиком уйдёт в чат). "
      "Финальный ответ озвучивается сам", final=True,
      text=("string", "текст"), path=("string", "файл, который прочитать вслух"))
def say(text: str = "", path: str = "") -> str:
    from ui.app import push_event
    from voice.tts import speak

    if path:
        text = files.read_text(files.resolve(path))
        push_event("bot", text[:100_000])
    if not str(text).strip():
        return "не прочитал: нечего читать"
    if not get("voice.tts_enabled", True):
        return "озвучка выключена, весь текст в чате" if path else "озвучка выключена в config.yaml"
    speak(str(text), full=True)
    return "читаю вслух"


@tool("Запомнить факт о пользователе или как он хочет, чтобы что-то делалось", required="note", final=True,
      note=("string", "одно предложение"))
def remember(note: str) -> str:
    return memory.remember(str(note))


@tool("Забыть заметки с этим текстом", required="query", final=True, query=("string", "часть заметки"))
def forget(query: str) -> str:
    return memory.forget(str(query))


@tool("Напомнить или сделать позже, в том числе повторять («следи за…», «каждый час проверяй»)",
      required="task", final=True, task=("string", "что сделать, только из слов пользователя; тему не выдумывать"),
      at=("string", "время по часам: ЧЧ:ММ или ГГГГ-ММ-ДД ЧЧ:ММ"),
      in_minutes=("number", "для «через …»: сколько минут от этого момента"),
      every_minutes=("number", "повторять каждые N минут"),
      do=("boolean", "true, если в это время надо самому что-то сделать или проверить; для напоминания не ставь"))
def schedule_(task: str, at: str = "", in_minutes: float = 0, every_minutes: float = 0, do: bool = False) -> str:
    if turn.background:
        return "не планирую заново: это и есть запланированная задача, просто напомни или выполни"
    return schedule.add(str(task), at=str(at), in_minutes=in_minutes, every_minutes=every_minutes,
                        asked=turn.started, do=str(do).lower() == "true")


@tool("Отменить запланированное", required="id", final=True, id=("string", "id из списка фоновых задач"))
def unschedule(id: str) -> str:
    return schedule.remove(str(id))
