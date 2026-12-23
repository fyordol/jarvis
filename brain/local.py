"""Мозг на OpenAI-совместимой модели (llama-server или внешний API): цикл JSON-действий."""
from __future__ import annotations

from brain import tools
from core import cancel
from core.config import get
from core.jsonutil import loads_loose
from core.llm import chat_completion

PROTOCOL = """
Отвечай ТОЛЬКО JSON: {"actions":[{"tool":"имя", ...аргументы}], "reply":"", "done":false}
- Вопрос или болтовня: {"actions":[], "reply":"ответ", "done":true}
- Нужны действия: перечисли их. Увидеть результат — done=false, на следующем ходу получишь его.
- Всё сделано и проверять нечего: done=true и короткий reply.

Инструменты:
"""


def _manual() -> str:
    lines = []
    for spec in tools.TOOLS.values():
        args = ", ".join(f"{name}{'' if name in spec.required else '?'}: {desc}" for name, (_, desc) in spec.args.items())
        lines.append(f"- {spec.name}({args}) — {spec.about}")
    return "\n".join(lines)


def _parse(answer: str) -> dict | None:
    if "{" not in answer:
        return None
    try:
        data = loads_loose(answer)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _drop_old_images(messages: list[dict]) -> None:
    for message in messages:
        if isinstance(message["content"], list):
            message["content"] = "\n".join(p["text"] for p in message["content"] if p["type"] == "text")


def run(command: str, system: str, context: str) -> str:
    messages: list[dict] = [
        {"role": "system", "content": system + PROTOCOL + _manual()},
        {"role": "user", "content": f"{context}\n\nЗадача: {command}"},
    ]
    last = ""
    for _ in range(int(get("agent.max_steps", 16))):
        cancel.check()
        answer = chat_completion(messages)
        print("Мозг:", answer)
        plan = _parse(answer)
        if plan is None:
            if "{" not in answer:
                return answer.strip() or "модель ничего не ответила"
            messages += [
                {"role": "assistant", "content": answer},
                {"role": "user", "content": "Невалидный JSON. Повтори ход строго в формате."},
            ]
            continue

        actions = [a for a in plan.get("actions") or [] if isinstance(a, dict)]
        last = str(plan.get("reply") or "").strip()
        results, shot, need_look, final = [], None, False, bool(actions)
        for action in actions:
            name = str(action.get("tool") or "")
            args = action.get("args") if isinstance(action.get("args"), dict) else action
            value = tools.call(name, args)
            spec = tools.TOOLS.get(name)
            need_look |= bool(spec and spec.looks)
            final &= bool(spec and spec.final)
            if isinstance(value, tools.Shot):
                shot, value = value, value.text
            need_look |= str(value).startswith(("ошибка", "не "))
            results.append(f"{name}: {value}")

        if not need_look and (not actions or final or plan.get("done") is not False):
            told = [r for r in results if not r.startswith("say: ")] or results
            return last or (told[-1].split(": ", 1)[-1] if told else "сделал")

        feedback = "Результаты:\n" + "\n".join(results)[:24000] + "\n\nПродолжай. Ответ — JSON."
        _drop_old_images(messages)
        content = feedback
        if shot:
            content = [
                {"type": "text", "text": feedback},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{shot.jpeg_b64}"}},
            ]
        messages += [{"role": "assistant", "content": answer}, {"role": "user", "content": content}]
    return last or "не уложился в лимит шагов"
