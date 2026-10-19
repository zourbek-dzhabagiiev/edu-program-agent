import io
import json
import urllib.error

import pytest

from app.llm import CloudRuGatewayBackend, ForbiddenProvider, GatewayError, LLMClient, PRO
from fakes import FakeBackend
from app.llm.catalog import ensure_allowed_base_url, gateway_settings
from app.llm.usage import DailyBudget

URL = "https://llm-gateway.example.com/api/v1/llm/v1"


class FakeResp:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode()

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


OK = {
    "choices": [{"message": {"content": "готов"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 12, "completion_tokens": 3},
}


def http_error(code):
    return urllib.error.HTTPError(URL, code, "err", {}, io.BytesIO(b"boom"))


def make(monkeypatch, outcomes):
    """Подменяет открытие запроса: каждый вызов берёт следующий исход (ответ или исключение)."""
    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append(req)
        item = outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return FakeResp(item)

    monkeypatch.setattr("app.llm.backends._OPENER.open", fake_urlopen)
    b = CloudRuGatewayBackend(URL, "key")
    b.retry_delays = (0, 0, 0)
    return b, sent


def call(b, json_mode=False, model=PRO):
    return b(model, [{"role": "user", "content": "привет"}], 20, 0.2, json_mode)


def test_success_parsed(monkeypatch):
    b, sent = make(monkeypatch, [OK])
    r = call(b)
    assert (r.text, r.finish_reason, r.prompt_tokens, r.completion_tokens) == ("готов", "stop", 12, 3)
    assert sent[0].full_url == URL + "/chat/completions"
    assert sent[0].get_header("Authorization") == "Bearer key"


def test_missing_usage_gives_zeros(monkeypatch):
    b, _ = make(monkeypatch, [{"choices": [{"message": {"content": "x"}, "finish_reason": "length"}]}])
    r = call(b)
    assert (r.prompt_tokens, r.completion_tokens, r.finish_reason) == (0, 0, "length")


def test_json_mode_flag(monkeypatch):
    b, sent = make(monkeypatch, [OK, OK])
    call(b, json_mode=True)
    call(b, json_mode=False)
    assert json.loads(sent[0].data)["response_format"] == {"type": "json_object"}
    body = json.loads(sent[1].data)
    assert "response_format" not in body and "stream" not in body


def test_502_then_success(monkeypatch):
    b, sent = make(monkeypatch, [http_error(502), OK])
    assert call(b).text == "готов" and len(sent) == 2


def test_429_retried_and_gives_up(monkeypatch):
    b, sent = make(monkeypatch, [http_error(429)] * 4)
    with pytest.raises(GatewayError):
        call(b)
    assert len(sent) == 4


def test_connection_error_retried(monkeypatch):
    b, sent = make(monkeypatch, [urllib.error.URLError("down"), TimeoutError(), OK])
    assert call(b).text == "готов" and len(sent) == 3


def test_400_not_retried(monkeypatch):
    b, sent = make(monkeypatch, [http_error(400)])
    with pytest.raises(GatewayError, match="400"):
        call(b)
    assert len(sent) == 1


def test_forbidden_model_never_sent(monkeypatch):
    b, sent = make(monkeypatch, [OK])
    with pytest.raises(ForbiddenProvider):
        call(b, model="gpt-4o")
    assert sent == []


def test_list_models(monkeypatch):
    b, sent = make(monkeypatch, [{"data": [{"id": "a"}, {"id": "b"}]}])
    assert b.list_models() == ["a", "b"]
    assert sent[0].get_method() == "GET"


@pytest.mark.parametrize("url", [URL, "https://foundation-models.api.cloud.ru/v1"])
def test_allowed_urls(url):
    ensure_allowed_base_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/v1",
        "https://api.anthropic.com",
        "https://generativelanguage.googleapis.com",
        "http://llm-gateway.example.com",
        "https://llm-gateway.example.com.evil.com/v1",
        "https://evilcloud.ru/v1",
    ],
)
def test_forbidden_urls(url):
    with pytest.raises(ForbiddenProvider):
        ensure_allowed_base_url(url)
    with pytest.raises(ForbiddenProvider):
        CloudRuGatewayBackend(url, "key")


def test_settings_read_llm_variables_only(monkeypatch):
    for k in ("LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(GatewayError):
        gateway_settings()
    monkeypatch.setenv("LLM_BASE_URL", "https://b")
    with pytest.raises(GatewayError):
        gateway_settings()
    monkeypatch.setenv("LLM_API_KEY", "k2")
    assert gateway_settings() == ("https://b", "k2")


def test_client_rejects_forbidden_model_before_backend_and_budget(tmp_path):
    backend = FakeBackend(["x"])
    budget = DailyBudget(tmp_path / "b.json", limit_rub=100)
    client = LLMClient(backend, budget=budget)
    with pytest.raises(ForbiddenProvider):
        client.complete([{"role": "user", "content": "q"}], step="t", model="gpt-4o")
    assert backend.calls == [] and budget.spent() == 0


def test_redirect_is_not_followed():
    import urllib.request
    from app.llm.backends import _NoRedirect

    req = urllib.request.Request("https://llm-gateway.example.com/x", headers={"Authorization": "Bearer k"})
    assert _NoRedirect().redirect_request(req, None, 302, "Found", {}, "https://evil.example.com/") is None


def test_repr_hides_key():
    b = CloudRuGatewayBackend(URL, "sk-secret-value-123")
    assert "sk-secret-value-123" not in repr(b) and "api_key='***'" in repr(b)


def test_error_text_hides_key(monkeypatch):
    secret = "sk-secret-value-123"
    err = urllib.error.HTTPError(URL, 400, "err", {}, io.BytesIO(("bad key " + secret).encode()))
    monkeypatch.setattr("app.llm.backends._OPENER.open", lambda req, timeout=None: (_ for _ in ()).throw(err))
    b = CloudRuGatewayBackend(URL, secret)
    with pytest.raises(GatewayError) as info:
        call(b)
    assert secret not in str(info.value) and "***" in str(info.value)
