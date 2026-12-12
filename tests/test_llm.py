from dataclasses import replace

import pytest
import requests

from sa import llm as llm_mod
from sa.llm import LLM, LLMError


class Resp:
    def __init__(self, status, data=None, text=""):
        self.status_code, self._data, self.text = status, data, text

    def json(self):
        if self._data is None:
            raise ValueError("not json")
        return self._data


OK = {"choices": [{"message": {"role": "assistant", "content": "hi"}}], "usage": {"prompt_tokens": 7, "completion_tokens": 2}}


@pytest.fixture
def calls(monkeypatch):
    log, script = [], []

    def post(url, headers, json, timeout):
        log.append(json["model"])
        r = script.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(llm_mod.requests, "post", post)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    return log, script


def test_retries_server_errors_then_succeeds(settings, calls):
    log, script = calls
    script += [Resp(503, text="busy"), requests.ConnectionError("down"), Resp(200, OK)]
    client = LLM(settings)
    assert client.chat([{"role": "user", "content": "x"}])["content"] == "hi"
    assert len(log) == 3 and client.ledger.prompt_tokens == 7


def test_falls_back_to_next_model_on_4xx(settings, calls):
    log, script = calls
    script += [Resp(400, text="bad model"), Resp(200, OK)]
    client = LLM(replace(settings, model="a", fallbacks=["b"]))
    client.chat([{"role": "user", "content": "x"}])
    assert log == ["a", "b"]


def test_all_fail_raises_typed_error(settings, calls):
    log, script = calls
    script += [Resp(200, {"error": {"message": "quota"}}), Resp(200, {"choices": []})]
    with pytest.raises(LLMError):
        LLM(replace(settings, model="a", fallbacks=["b"])).chat([{"role": "user", "content": "x"}])
