"""A minimal client for any OpenAI-compatible chat endpoint.

That one interface covers every free option worth using here:

    provider  AIRE_LLM_BASE_URL                                         AIRE_LLM_MODEL (example)
    Groq      https://api.groq.com/openai/v1  (default)                 openai/gpt-oss-120b
    Gemini    https://generativelanguage.googleapis.com/v1beta/openai/  a current gemini-*-flash
    Ollama    http://localhost:11434/v1  (local, no key)                qwen2.5-coder:7b

Model names change over time: check the provider's model list if a call returns 404.

Plain `requests` instead of a vendor SDK keeps the provider swappable with two
environment variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

import requests

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-120b"  # on Groq's free tier; override with AIRE_LLM_MODEL


class ChatModel(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str: ...


@dataclass
class OpenAICompatibleChat:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api_key: str | None = None
    temperature: float = 0.0
    timeout: int = 60

    @classmethod
    def from_env(cls) -> OpenAICompatibleChat:
        return cls(
            base_url=os.environ.get("AIRE_LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            model=os.environ.get("AIRE_LLM_MODEL", DEFAULT_MODEL),
            api_key=os.environ.get("AIRE_LLM_API_KEY") or os.environ.get("GROQ_API_KEY"),
        )

    def complete(self, messages: list[dict[str, str]]) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json={"model": self.model, "messages": messages, "temperature": self.temperature},
            timeout=self.timeout,
        )
        if resp.status_code == 401:
            raise RuntimeError("LLM provider rejected the API key (set AIRE_LLM_API_KEY)")
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
