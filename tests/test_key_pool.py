"""Several API keys: move to the next one when a key reaches its daily limit."""

import pytest

from agent import llm as llm_mod
from agent.llm import LLMRequestError, make_llm


class Reply:
    def __init__(self, status, text="", data=None):
        self.status_code, self.text, self._data = status, text, data or {}
        self.headers = {}

    def json(self):
        return self._data


OK = {"choices": [{"message": {"content": "hi"}}], "usage": {}}
DAILY = "Rate limit reached: tokens per day (TPD)"


def build(keys="k1,k2,k3"):
    llm = make_llm({"LLM_PROVIDER": "openai_compat", "LLM_MODEL": "m",
                    "LLM_BASE_URL": "http://x/v1", "LLM_API_KEYS": keys})
    llm._sleep = lambda s: None
    return llm


def test_moves_to_next_key_on_daily_limit(monkeypatch):
    used = []

    def post(url, json, headers, timeout):
        used.append(headers["Authorization"])
        return Reply(429, DAILY) if headers["Authorization"] == "Bearer k1" else Reply(200, data=OK)

    monkeypatch.setattr(llm_mod.httpx, "post", post)
    llm = build()
    llm._post_with_retries({})
    assert used == ["Bearer k1", "Bearer k2"]
    llm._post_with_retries({})
    assert used[-1] == "Bearer k2"  # the spent key is not tried again


def test_raises_when_every_key_is_spent(monkeypatch):
    monkeypatch.setattr(llm_mod.httpx, "post", lambda *a, **k: Reply(429, DAILY))
    with pytest.raises(LLMRequestError):
        build()._post_with_retries({})


def test_single_key_still_works_and_dedupes():
    llm = make_llm({"LLM_PROVIDER": "openai_compat", "LLM_MODEL": "m", "LLM_BASE_URL": "http://x/v1",
                    "LLM_API_KEY": "a", "LLM_API_KEYS": "a, b"})
    assert llm.api_key == "a" and llm._spare_keys == ["b"]


def test_no_key_is_an_error():
    with pytest.raises(ValueError):
        make_llm({"LLM_PROVIDER": "openai_compat", "LLM_BASE_URL": "http://x/v1"})
