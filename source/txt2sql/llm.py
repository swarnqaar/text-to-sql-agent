"""LLM client abstraction (Groq) with error normalisation."""
from __future__ import annotations

import re
from typing import Protocol

import groq

from source.txt2sql.config import ConfigError


class LLMError(RuntimeError):
    """Upstream LLM failure (after SDK-level retries)."""


class LLM(Protocol):
    def complete(self, messages: list[dict], max_tokens: int = 2048) -> str: ...


class GroqLLM:
    def __init__(self, api_key: str, model: str, timeout_s: float = 30.0, max_retries: int = 3):
        if not api_key or api_key.startswith("your_"):
            raise ConfigError("GROQ_API_KEY is missing. Set it in .env (free key: console.groq.com/keys).")
        self.model = model
        # The SDK retries 408/409/429/5xx and connection errors with exponential backoff.
        self.client = groq.Groq(api_key=api_key, timeout=timeout_s, max_retries=max_retries)

    def complete(self, messages: list[dict], max_tokens: int = 2048) -> str:
        try:
            resp = self.client.chat.completions.create(
                model=self.model, messages=messages, temperature=0, max_tokens=max_tokens)
        except groq.APIStatusError as exc:
            raise LLMError(f"Groq API error {exc.status_code}: {exc.message}") from exc
        except groq.APIConnectionError as exc:
            raise LLMError(f"Cannot reach Groq: {exc}") from exc
        text = resp.choices[0].message.content or ""
        return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
