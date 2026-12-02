"""Groq chat client (OpenAI-compatible) with JSON mode, retries and model fallback."""
from __future__ import annotations

import json
import re
import time

import httpx

from src.config import get_config, secret

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


class LLMError(Exception):
    pass


def available() -> bool:
    return bool(secret("GROQ_API_KEY"))


def models() -> list[str]:
    main = secret("GROQ_MODEL", "llama-3.3-70b-versatile")
    fallback = secret("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")
    return [m for m in dict.fromkeys([main, fallback]) if m]


def chat(system: str, user: str, *, json_mode: bool = False, temperature: float | None = None,
         max_tokens: int | None = None) -> str:
    """Return the model's text. Retries on rate limits (429) and falls back to the second model."""
    if not available():
        raise LLMError("GROQ_API_KEY is not set")
    cfg = get_config()["llm"]
    last = None
    for model in models():
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": cfg["temperature"] if temperature is None else temperature,
            "max_tokens": max_tokens or cfg["max_tokens"],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        for attempt in range(4):
            try:
                r = httpx.post(GROQ_URL, json=body, timeout=cfg["timeout_seconds"],
                               headers={"Authorization": f"Bearer {secret('GROQ_API_KEY')}"})
                if r.status_code == 429:                      # free-tier rate limit -> wait and retry
                    wait = float(r.headers.get("retry-after", 2 ** attempt * 3))
                    time.sleep(min(wait, 30))
                    continue
                if r.status_code == 400 and json_mode and "response_format" in body:
                    body.pop("response_format")              # model without JSON mode -> plain retry
                    continue
                r.raise_for_status()
                text = r.json()["choices"][0]["message"].get("content") or ""
                return THINK.sub("", text).strip()
            except (httpx.HTTPError, KeyError, ValueError) as e:
                last = e
                time.sleep(1.5)
        last = last or LLMError(f"{model} kept rate-limiting")
    raise LLMError(f"All Groq models failed: {last}")


def chat_json(system: str, user: str, **kw) -> dict:
    text = chat(system, user, json_mode=True, **kw)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError(f"No JSON in reply: {text[:200]}")
    return json.loads(m.group(0))
