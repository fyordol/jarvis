"""Напоминания и отложенные задачи. Напоминание показывается само, задачу в нужный момент выполняет агент."""
from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Callable

from core import memory

MIN_EVERY = 5
_started = False


def _parse_at(at: str, now: datetime) -> datetime:
    at = at.strip()
    for fmt in ("%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(at, fmt)
        except ValueError:
            pass
    try:
        clock = datetime.strptime(at, "%H:%M")
    except ValueError:
        raise ValueError("время пиши как ЧЧ:ММ или ГГГГ-ММ-ДД ЧЧ:ММ") from None
    when = now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=1)


def add(prompt: str, *, at: str = "", in_minutes: float = 0, every_minutes: float = 0,
        asked: datetime | None = None, do: bool = False) -> str:
    """asked — когда пользователь попросил: модель считает at от этой минуты, а отвечает позже."""
    prompt = prompt.strip()
    if not prompt:
        return "не запланировал: пустая задача"
    now = datetime.now()
    every = max(MIN_EVERY, float(every_minutes)) if every_minutes else 0
    if at:
        when = _parse_at(at, asked or now)
    elif in_minutes or every:
        when = now + timedelta(minutes=float(in_minutes or every))
    else:
        return "не запланировал: нужно at, in_minutes или every_minutes"
    job = {"id": uuid.uuid4().hex[:6], "prompt": prompt, "next": when.timestamp(), "every": every,
           "do": bool(do or every)}
    memory.update(lambda data: data["jobs"].append(job))
    repeat = f", дальше каждые {every:g} мин" if every else ""
    return f"запланировал {job['id']} на {when:%d.%m %H:%M}{repeat}"


def remove(job_id: str) -> str:
    def change(data: dict) -> str:
        kept = [j for j in data["jobs"] if j["id"] != job_id.strip()]
        found = len(kept) != len(data["jobs"])
        data["jobs"] = kept
        return "отменил" if found else "не нашёл такую задачу"

    return memory.update(change)


def describe() -> list[str]:
    out = []
    for job in memory.load()["jobs"]:
        when = datetime.fromtimestamp(job["next"])
        repeat = f", каждые {job['every']:g} мин" if job.get("every") else ""
        out.append(f"[{job['id']}] {when:%d.%m %H:%M}{repeat}: {job['prompt']}")
    return out


def pop_due(now: float | None = None) -> dict | None:
    """Забирает одну созревшую задачу: разовую удаляет, повторяющуюся переносит."""
    now = time.time() if now is None else now
    if not any(j["next"] <= now for j in memory.load()["jobs"]):
        return None

    def change(data: dict) -> dict | None:
        for job in data["jobs"]:
            if job["next"] > now:
                continue
            due = dict(job)
            if job.get("every"):
                job["next"] = now + job["every"] * 60
            else:
                data["jobs"].remove(job)
            return due
        return None

    return memory.update(change)


def start(run_job: Callable[[str, bool], None], is_busy: Callable[[], bool]) -> None:
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        while True:
            time.sleep(10)
            try:
                if not is_busy():
                    job = pop_due()
                    if job:
                        run_job(job["prompt"], job.get("do", False))
            except Exception as exc:
                print("Расписание:", exc)

    threading.Thread(target=loop, daemon=True, name="jarvis-schedule").start()
