from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol, Union

from app.config import get_settings
from app.logs import log

from .catalog import ensure_allowed_base_url, ensure_allowed_model, gateway_settings
from .errors import GatewayError


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Редирект не выполняется: ключ не должен уйти на адрес вне белого списка."""

    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


@dataclass
class RawResponse:
    text: str
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str = "stop"


class Backend(Protocol):
    def __call__(
        self,
        model: str,
        messages: List[Dict[str, str]],
        max_tokens: int,
        temperature: float,
        json_mode: bool,
    ) -> RawResponse: ...


class CloudRuGatewayBackend:
    """Шлюз Cloud.ru (хост llm-gateway.example.com или *.cloud.ru). Потоковая выдача не поддерживается."""

    retry_delays = (3, 8, 20, 40)

    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None, timeout: Optional[float] = None):
        if base_url is None or api_key is None:
            env_url, env_key = gateway_settings()
            base_url, api_key = base_url or env_url, api_key or env_key
        ensure_allowed_base_url(base_url)
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout = timeout if timeout is not None else get_settings().llm_timeout_s

    def __call__(self, model, messages, max_tokens, temperature, json_mode) -> RawResponse:
        ensure_allowed_model(model)
        body: Dict[str, Any] = dict(model=model, messages=messages, max_tokens=max_tokens, temperature=temperature)
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = self._request("POST", "/chat/completions", body)
        choice = data["choices"][0]
        usage = data.get("usage") or {}
        return RawResponse(
            text=(choice.get("message") or {}).get("content") or "",
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            finish_reason=choice.get("finish_reason") or "stop",
        )

    def __repr__(self) -> str:
        return f"CloudRuGatewayBackend(base_url='{self.base_url}', api_key='***')"

    def _mask(self, text: str) -> str:
        return text.replace(self._api_key, "***") if self._api_key else text

    def _request(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Временные сбои шлюза (5xx, обрыв, лимит запросов) повторяются с паузой; остальные ошибки сразу наверх."""
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        delays = self.retry_delays
        for attempt, delay in enumerate(list(delays) + [None]):
            req = urllib.request.Request(self.base_url + path, data=payload, headers=headers, method=method)
            try:
                with _OPENER.open(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if not (e.code == 429 or 500 <= e.code <= 599):
                    detail = e.read().decode("utf-8", "replace")[:300]
                    raise GatewayError(self._mask(f"Шлюз ответил {e.code}: {detail}")) from e
                reason = f"HTTP {e.code}"
                error: Exception = e
            except (urllib.error.URLError, TimeoutError, ConnectionResetError) as e:
                reason = type(e).__name__
                error = e
            if delay is None:
                raise GatewayError(f"Шлюз недоступен после {len(delays) + 1} попыток ({reason})") from error
            log.warning("[llm] временный сбой шлюза (%s), повтор %d через %s с", reason, attempt + 1, delay)
            time.sleep(delay)
        raise AssertionError("unreachable")

    def list_models(self) -> List[str]:
        return [m["id"] for m in self._request("GET", "/models")["data"]]

