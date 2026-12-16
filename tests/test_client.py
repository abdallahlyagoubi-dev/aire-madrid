"""The LLM client on a free tier: wait out a short 429, give up fast on a spent quota."""

from __future__ import annotations

import pytest

from aire.llm import client as client_mod
from aire.llm.client import OpenAICompatibleChat, QuotaExhausted


class _Resp:
    def __init__(self, status, retry_after=None, text="ok"):
        self.status_code = status
        self.headers = {} if retry_after is None else {"retry-after": str(retry_after)}
        self._text = text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def json(self):
        return {"choices": [{"message": {"content": self._text}}]}


def _serve(monkeypatch, *responses):
    queue, sleeps = list(responses), []
    monkeypatch.setattr(client_mod.requests, "post", lambda *a, **k: queue.pop(0))
    monkeypatch.setattr(client_mod.time, "sleep", sleeps.append)
    return sleeps


def test_short_429_is_waited_out(monkeypatch):
    sleeps = _serve(monkeypatch, _Resp(429, 3), _Resp(200, text="select 1"))
    chat = OpenAICompatibleChat(api_key="k", max_wait=20)
    assert chat.complete([{"role": "user", "content": "q"}]) == "select 1"
    assert sleeps == [3.0] and chat.calls == 2


def test_spent_daily_quota_raises_at_once(monkeypatch):
    sleeps = _serve(monkeypatch, _Resp(429, 3600))
    with pytest.raises(QuotaExhausted) as err:
        OpenAICompatibleChat(api_key="k", max_wait=20).complete([])
    assert err.value.wait_seconds == 3600 and sleeps == []


def test_gives_up_after_the_last_retry(monkeypatch):
    _serve(monkeypatch, *[_Resp(429, 1)] * 3)
    with pytest.raises(QuotaExhausted):
        OpenAICompatibleChat(api_key="k", retries=2).complete([])
