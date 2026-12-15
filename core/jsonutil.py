"""Разбор кривого JSON от локальной модели: запятая в числе, хвосты, одинарные кавычки."""
from __future__ import annotations

import ast
import json
import re
from typing import Any

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I | re.S)
_NUM_COMMA = re.compile(r'(:\s*-?\d+)\s*,\s*(\d+)(\s*,\s*")')
_TRAIL_COMMA = re.compile(r",\s*([}\]])")
_TRUE = re.compile(r"\bTrue\b")
_FALSE = re.compile(r"\bFalse\b")
_NONE = re.compile(r"\bNone\b")


def _strip_fence(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0]
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0]
    return text.strip()


def _slice(text: str) -> str:
    a, b = text.find("["), text.find("{")
    if a == -1 and b == -1:
        return text
    if a == -1 or (b != -1 and b < a):
        start, open_c, close_c = b, "{", "}"
    else:
        start, open_c, close_c = a, "[", "]"
    end = text.rfind(close_c)
    if end <= start:
        return text
    return text[start : end + 1]


def _repair(text: str) -> str:
    prev = ""
    cur = text
    while cur != prev:
        prev = cur
        cur = _NUM_COMMA.sub(r"\1\3", cur)
    return _TRAIL_COMMA.sub(r"\1", cur)


def _try_load(text: str) -> Any:
    return json.loads(text, strict=False)


def loads_loose(text: str) -> Any:
    raw = _slice(_strip_fence(text))
    if not raw:
        raise ValueError("Нет JSON в ответе")
    variants = [raw, _repair(raw)]
    pyish = _TRUE.sub("true", _FALSE.sub("false", _NONE.sub("null", variants[-1])))
    if pyish not in variants:
        variants.append(pyish)
    last = None
    for cand in variants:
        try:
            return _try_load(cand)
        except json.JSONDecodeError as exc:
            last = exc
    try:
        val = ast.literal_eval(variants[-1])
        if isinstance(val, (dict, list)):
            return val
    except (SyntaxError, ValueError):
        pass
    raise last or ValueError("Не разобрал JSON")
