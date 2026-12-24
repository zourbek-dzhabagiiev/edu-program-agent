from __future__ import annotations

import pytest

from app import serve


@pytest.mark.parametrize("env, needle", [
    ({}, "LLM_API_KEY"),
    ({"LLM_BASE_URL": "https://foundation-models.api.cloud.ru/v1", "LLM_API_KEY": ""}, "LLM_API_KEY"),
    ({"LLM_BASE_URL": "https://api.example.com/v1", "LLM_API_KEY": "placeholder"}, "cloud.ru"),
])
def test_serve_stops_with_one_line_error_without_gateway(monkeypatch, caplog, env, needle):
    for name in ("LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(serve, "load_env_file", lambda path: [])
    monkeypatch.setattr(serve.uvicorn, "run", lambda *a, **kw: pytest.fail("служба не должна стартовать"))
    with pytest.raises(SystemExit) as stop:
        serve.main()
    assert stop.value.code == 2
    message = caplog.records[-1].getMessage()
    assert message.startswith("[config]") and needle in message
    assert caplog.records[-1].exc_info is None
