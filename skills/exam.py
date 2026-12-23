"""Память про экзамен, напоминание и черновик ответа на билет слева."""
from __future__ import annotations

import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from core.config import get
from core.memory import _load_data, _save_data

TICKET_NAME_BITS = (
    "ticket", "tickets", "exam", "exams", "bilety", "bilet", "bilets",
    "билет", "билеты", "билетов", "экзамен", "экзамена", "кдр",
)
GET_EXACT = (
    "когда экзамен", "какой экзамен", "что за экзамен", "экзамен когда",
    "когда экзамен?", "экзамен",
)
MONTHS = {
    "января": 1, "январь": 1, "янв": 1,
    "февраля": 2, "февраль": 2, "фев": 2,
    "марта": 3, "март": 3,
    "апреля": 4, "апрель": 4, "апр": 4,
    "мая": 5, "май": 5,
    "июня": 6, "июнь": 6, "июн": 6,
    "июля": 7, "июль": 7, "июл": 7,
    "августа": 8, "август": 8, "авг": 8,
    "сентября": 9, "сентябрь": 9, "сен": 9, "сент": 9,
    "октября": 10, "октябрь": 10, "окт": 10,
    "ноября": 11, "ноябрь": 11, "ноя": 11, "нояб": 11,
    "декабря": 12, "декабрь": 12, "дек": 12,
}
SPLIT = re.compile(
    r"(?im)(?:^|\n)\s*(?:билет|ticket|вариант)\s*[№#:]?\s*(\d+)\b"
)
_started = False
_reminded_on = ""


def _fold(text: str) -> str:
    return (text or "").strip().lower().replace("ё", "е")


def is_ticket_filename(name: str) -> bool:
    stem = _fold(Path(name or "").stem)
    if not stem:
        return False
    compact = re.sub(r"[^a-zа-я0-9]+", " ", stem)
    parts = compact.split()
    blob = " ".join(parts)
    for bit in TICKET_NAME_BITS:
        if bit in parts or re.search(rf"\b{re.escape(bit)}\b", blob):
            return True
    return False


def get_exam() -> Optional[dict]:
    raw = _load_data().get("exam")
    if not isinstance(raw, dict):
        return None
    day = str(raw.get("day") or "")
    subject = str(raw.get("subject") or "").strip()
    if not day:
        return None
    try:
        date.fromisoformat(day)
    except ValueError:
        return None
    return {"day": day, "subject": subject, "note": str(raw.get("note") or "")}


def set_exam(subject: str, day: date, note: str = "") -> str:
    data = _load_data()
    data["exam"] = {
        "subject": (subject or "").strip(),
        "day": day.isoformat(),
        "note": (note or "").strip(),
        "set_at": datetime.now().isoformat(timespec="minutes"),
    }
    _save_data(data)
    who = subject.strip() or "экзамен"
    return f"Запомнил: {who} {day.strftime('%d.%m.%Y')}. Напомню за день."


def format_exam(item: Optional[dict] = None) -> str:
    item = item if item is not None else get_exam()
    if not item:
        return "Экзамен ещё не записан. Скажи «экзамен информатика 15 января»."
    day = date.fromisoformat(item["day"])
    who = item.get("subject") or "экзамен"
    left = (day - date.today()).days
    if left < 0:
        when = "уже прошёл"
    elif left == 0:
        when = "сегодня"
    elif left == 1:
        when = "завтра"
    else:
        when = f"через {left} дн."
    return f"Экзамен: {who}, {day.strftime('%d.%m.%Y')} ({when})"


def parse_day(text: str, today: Optional[date] = None) -> Optional[date]:
    today = today or date.today()
    low = _fold(text)
    if "послезавтра" in low:
        return today + timedelta(days=2)
    if re.search(r"\bзавтра\b", low):
        return today + timedelta(days=1)
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b", low)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
        y = int(m.group(3)) if m.group(3) else today.year
        if y < 100:
            y += 2000
        try:
            day = date(y, mo, d)
        except ValueError:
            return None
        if not m.group(3) and day < today:
            try:
                day = date(y + 1, mo, d)
            except ValueError:
                return None
        return day
    m = re.search(r"\b(\d{1,2})\s+([а-я]+)", low)
    if m:
        token = m.group(2)
        mo = 0
        for name, num in MONTHS.items():
            if token == name or name.startswith(token) or token.startswith(name):
                mo = num
                break
        if mo:
            d = int(m.group(1))
            y = today.year
            try:
                day = date(y, mo, d)
            except ValueError:
                return None
            if day < today:
                try:
                    day = date(y + 1, mo, d)
                except ValueError:
                    return None
            return day
    return None


def _subject_from(text: str) -> str:
    try:
        from skills.homework import _detect_subject

        found = _detect_subject(text)
        if found:
            return found
    except Exception:
        pass
    low = _fold(text)
    low = re.sub(r"\b(запомни|экзамен|по|на|к|про|дата|число)\b", " ", low)
    low = re.sub(r"\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?", " ", low)
    low = re.sub(r"\b\d{1,2}\s+[а-я]+\b", " ", low)
    low = re.sub(r"\b(сегодня|завтра|послезавтра)\b", " ", low)
    return re.sub(r"\s+", " ", low).strip(" .,!")


def reminder_line(today: Optional[date] = None) -> Optional[str]:
    item = get_exam()
    if not item:
        return None
    today = today or date.today()
    day = date.fromisoformat(item["day"])
    hours = max(1, int(get("exam.remind_hours", 24)))
    left = (day - today).days
    if left < 0:
        return None
    window = max(1, (hours + 23) // 24)
    if left > window:
        return None
    who = item.get("subject") or "экзамен"
    if left == 0:
        return f"Экзамен сегодня: {who}."
    if left == 1:
        return f"Завтра экзамен: {who}, {day.strftime('%d.%m')}."
    return f"Скоро экзамен: {who}, {day.strftime('%d.%m')}."


def notice_ticket(item: dict) -> str:
    name = item.get("name") or "файл"
    extra = format_exam()
    if extra.startswith("Экзамен ещё"):
        return f"Новые билеты: {name}. Открыл слева."
    return f"Новые билеты: {name}. {extra} Открыл слева."


def is_exam_command(command: str) -> bool:
    low = _fold(command).strip(" .?!")
    if not low:
        return False
    if low in GET_EXACT:
        return True
    if low.startswith("запомни экзамен"):
        return True
    if low.startswith("экзамен ") or low.startswith("экзамен по "):
        return True
    return False


def is_ticket_draft_command(command: str) -> bool:
    low = _fold(command)
    if "билет" not in low and "ticket" not in low:
        return False
    if any(
        p in low
        for p in (
            "напиши ответ", "черновик билет", "ответь на билет", "реши билет",
            "ответ на билет", "напиши на билет", "набросай ответ",
        )
    ):
        return True
    if re.search(r"(?:билет[аеу]?|ticket)\s*[№#:]?\s*\d+", low) and any(
        v in low for v in ("напиши", "ответ", "черновик", "реши", "набросай")
    ):
        return True
    return False


def _ticket_n(command: str) -> Optional[int]:
    m = re.search(r"(?:билет[аеу]?|ticket|вариант)\s*[№#:]?\s*(\d+)", _fold(command))
    if m:
        n = int(m.group(1))
        if 1 <= n <= 200:
            return n
    return None


def extract_ticket(text: str, n: int) -> str:
    blob = text or ""
    hits = list(SPLIT.finditer(blob))
    if not hits:
        return blob.strip()[:8000]
    for i, m in enumerate(hits):
        if int(m.group(1)) == n:
            start = m.start()
            end = hits[i + 1].start() if i + 1 < len(hits) else len(blob)
            return blob[start:end].strip()[:8000]
    return blob.strip()[:4000]


def _file_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from skills.files import _pdf_pages

        blob, _note = _pdf_pages(path, max_pages=20, max_chars=20000)
        return blob
    if ext == ".docx":
        from skills.homework import _read_docx

        return _read_docx(path)[:20000]
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:20000]
    except OSError:
        return ""


def _ticket_files() -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()

    def add(path: Path) -> None:
        try:
            key = str(path.resolve()).lower()
        except OSError:
            return
        if key in seen or not path.is_file():
            return
        seen.add(key)
        out.append(path)

    try:
        from skills.downloads import watch_folders

        for folder in watch_folders():
            if not folder.is_dir():
                continue
            for path in sorted(
                folder.iterdir(),
                key=lambda p: p.stat().st_mtime if p.is_file() else 0,
                reverse=True,
            ):
                if path.is_file() and is_ticket_filename(path.name):
                    add(path)
    except Exception:
        pass
    if out:
        return out[:10]
    try:
        from skills.files import search_files

        hits, _notes, _to = search_files("билеты", content=False)
        for path in hits:
            add(path)
    except Exception:
        pass
    return out[:10]


def _draft_body(n: int, question: str) -> str:
    prompt = (
        f"Напиши черновик ответа на экзаменационный билет {n} школьника. "
        "По-русски, коротко и по делу, как в тетради: план, факты, вывод. "
        "Без вступлений вроде «конечно».\n\nБилет:\n"
        + (question or "текст билета не найден — дай общий каркас ответа.")
    )
    try:
        from core.llm import chat_completion

        text = chat_completion(
            [
                {"role": "system", "content": "Ты Джарвис. Черновик ответа на билет, без воды."},
                {"role": "user", "content": prompt},
            ],
            role="brain",
            temperature=0.2,
            timeout=12,
            max_tokens=900,
        ).strip()
        if len(text) >= 40:
            if f"билет {n}" not in text.lower():
                return f"# Билет {n}\n\n{text}"
            return text
    except Exception as exc:
        print("Черновик билета, модель:", exc)
    q = (question or "").strip() or "текст билета не нашёл — дополни сам."
    return (
        f"# Билет {n}\n\n"
        f"**Вопрос:**\n\n{q}\n\n"
        f"**Черновик:**\n\n"
        f"- Вступление: о чём билет и определение.\n"
        f"- Основная часть: 3–5 пунктов с примером.\n"
        f"- Вывод: зачем это и где применяется.\n"
    )


def run_ticket_draft(command: str) -> str:
    n = _ticket_n(command)
    if n is None:
        return "Какой номер билета? Скажи «напиши ответ на билет 3»."
    files = _ticket_files()
    question = ""
    source = ""
    for path in files:
        blob = _file_text(path)
        if not blob.strip():
            continue
        piece = extract_ticket(blob, n)
        if piece.strip():
            question = piece
            source = path.name
            try:
                from ui.pane import offer_file

                offer_file(path)
            except Exception:
                pass
            break
    draft = _draft_body(n, question)
    name = f"билет-{n}.md"
    try:
        from ui.pane import offer_document

        offer_document(name, draft, kind="md")
    except Exception:
        pass
    extra = f" из {source}" if source else " (файл билетов не нашёл — каркас)"
    return f"Черновик билета {n}{extra} слева."


def run_exam_command(command: str) -> str:
    low = _fold(command).strip(" .?!")
    if low in GET_EXACT:
        return format_exam()
    rest = command
    for prefix in ("запомни экзамен по ", "запомни экзамен ", "экзамен по ", "экзамен "):
        if low.startswith(_fold(prefix)):
            rest = command[len(prefix):].strip(" :,.—")
            break
    day = parse_day(rest) or parse_day(command)
    subject = _subject_from(rest)
    if day is None:
        item = get_exam()
        if item:
            return format_exam(item) + " Чтобы обновить: «экзамен информатика 15 января»."
        return "Назови предмет и дату: «экзамен информатика 15 января»."
    return set_exam(subject, day)


def try_exam(command: str) -> Optional[str]:
    if is_ticket_draft_command(command):
        return run_ticket_draft(command)
    if is_exam_command(command):
        return run_exam_command(command)
    return None


def start_exam_watcher() -> None:
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        global _reminded_on
        time.sleep(2)
        while True:
            try:
                line = reminder_line()
                today = date.today().isoformat()
                if line and _reminded_on != today:
                    _reminded_on = today
                    from ui.app import nudge

                    nudge(line)
            except Exception as exc:
                print("Экзамен, напоминание:", exc)
            time.sleep(max(60, int(get("exam.poll_sec", 900))))

    threading.Thread(target=loop, daemon=True, name="jarvis-exam").start()
    print("Экзамен: напомню за день, новые билеты подсуну сам")
