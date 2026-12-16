"""A minimal client for any OpenAI-compatible chat endpoint.

That one interface covers every free option worth using here:

    provider  AIRE_LLM_BASE_URL                                         AIRE_LLM_MODEL (example)
    Groq      https://api.groq.com/openai/v1  (default)                 openai/gpt-oss-120b
    Gemini    https://generativelanguage.googleapis.com/v1beta/openai/  a current gemini-*-flash
    Ollama    http://localhost:11434/v1  (local, no key)                qwen2.5-coder:7b

Model names change over time: check the provider's model list if a call returns 404.

Plain `requests` instead of a vendor SDK keeps the provider swappable with two
environment variables.

Free tiers are small (Groq's free plan allowed 10 requests a minute and 100 a day for
gpt-oss-120b in December 2026), so the client can space its calls (`min_interval`) and
waits out a short 429. A long Retry-After means the daily quota is spent: it raises
`QuotaExhausted` at once instead of sleeping for hours.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Protocol

import requests

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-120b"  # on Groq's free tier; override with AIRE_LLM_MODEL


class ChatModel(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str: ...


class QuotaExhausted(RuntimeError):
    """The provider asked us to wait longer than `max_wait`: the daily quota is spent."""

    def __init__(self, wait_seconds: float):
        super().__init__(f"LLM quota used up; the provider asks to wait {wait_seconds:.0f} s")
        self.wait_seconds = wait_seconds


def _retry_after(resp: requests.Response, fallback: float) -> float:
    try:
        return float(resp.headers.get("retry-after", fallback))
    except ValueError:
        return fallback


@dataclass
class OpenAICompatibleChat:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api_key: str | None = None
    temperature: float = 0.0
    timeout: int = 60
    min_interval: float = 0.0  # seconds between calls, to stay under a requests-per-minute cap
    max_wait: float = 20.0     # longest 429 wait worth sitting through
    retries: int = 4
    calls: int = 0             # requests sent, retries included (the eval reports quota use)
    _last_call: float = field(default=0.0, repr=False)

    @classmethod
    def from_env(cls, **overrides) -> OpenAICompatibleChat:
        settings = dict(
            base_url=os.environ.get("AIRE_LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            model=os.environ.get("AIRE_LLM_MODEL", DEFAULT_MODEL),
            api_key=os.environ.get("AIRE_LLM_API_KEY") or os.environ.get("GROQ_API_KEY"),
        )
        return cls(**{**settings, **overrides})

    def _pace(self) -> None:
        wait = self._last_call + self.min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def complete(self, messages: list[dict[str, str]]) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        for attempt in range(self.retries + 1):
            self._pace()
            self.calls += 1
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json={"model": self.model, "messages": messages, "temperature": self.temperature},
                timeout=self.timeout,
            )
            if resp.status_code == 401:
                raise RuntimeError("LLM provider rejected the API key (set AIRE_LLM_API_KEY)")
            if resp.status_code == 429:
                wait = _retry_after(resp, fallback=min(2 ** attempt * 5, self.max_wait))
                if wait > self.max_wait or attempt == self.retries:
                    raise QuotaExhausted(wait)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        raise AssertionError("unreachable")
