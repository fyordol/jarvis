"""Клиент OpenAI-совместимого API: локальный llama-server или любой внешний."""
import time
from typing import Optional

import requests

from core.config import get, secret

DEFAULT_API_URL = "http://127.0.0.1:8080/v1/chat/completions"


def chat_completion(messages: list[dict], *, temperature: float = 0.2) -> str:
    payload = {
        "model": str(get("llm.model", "qwen")),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": int(get("llm.max_tokens", 1500)),
    }
    key = str(get("llm.api_key", "") or "") or secret("LLM_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    retries = int(get("llm.retry_count", 1))
    last_error: Optional[Exception] = None

    for attempt in range(retries + 1):
        try:
            response = requests.post(
                str(get("llm.api_url", DEFAULT_API_URL)),
                json=payload,
                headers=headers,
                timeout=int(get("llm.timeout_sec", 90)),
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"] or ""
        except Exception as e:
            last_error = e
            if attempt < retries:
                print(f"LLM retry {attempt + 1}/{retries}: {e}")
                time.sleep(float(get("llm.retry_delay_sec", 0.4)) * (attempt + 1))
    raise last_error  # type: ignore[misc]
