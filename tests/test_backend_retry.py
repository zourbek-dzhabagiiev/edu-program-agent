from types import SimpleNamespace

import openai
import pytest

from app.llm import OpenAICompatibleBackend


class Boom:
    def __init__(self, fails):
        self.fails, self.calls = fails, 0

    def create(self, **kw):
        self.calls += 1
        if self.calls <= self.fails:
            resp = SimpleNamespace(request=None, status_code=502, headers={})
            raise openai.InternalServerError("502", response=resp, body=None)
        return "ok"


def backend(fails):
    b = OpenAICompatibleBackend.__new__(OpenAICompatibleBackend)
    b.retry_delays = (0, 0, 0)
    comp = Boom(fails)
    b._client = type("C", (), {"chat": type("Ch", (), {"completions": comp})()})()
    return b, comp


def test_transient_gateway_error_is_retried():
    b, comp = backend(2)
    assert b._create_with_retry({}) == "ok" and comp.calls == 3


def test_gives_up_after_all_delays():
    b, comp = backend(10)
    with pytest.raises(openai.InternalServerError):
        b._create_with_retry({})
    assert comp.calls == 4
