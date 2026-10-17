from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol, Union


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


class OpenAICompatibleBackend:
    """Шлюз Cloud.ru. Адрес и ключ берутся из OPENAI_BASE_URL и OPENAI_API_KEY. Потоковая выдача не поддерживается."""

    retry_delays = (2, 5, 10)

    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None, timeout: float = 120.0):
        from openai import OpenAI

        self._client = OpenAI(
            base_url=base_url or os.environ["OPENAI_BASE_URL"],
            api_key=api_key or os.environ["OPENAI_API_KEY"],
            timeout=timeout,
        )

    def __call__(self, model, messages, max_tokens, temperature, json_mode) -> RawResponse:
        kwargs: Dict[str, Any] = dict(model=model, messages=messages, max_tokens=max_tokens, temperature=temperature)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = self._create_with_retry(kwargs)
        choice = resp.choices[0]
        usage = resp.usage
        return RawResponse(
            text=choice.message.content or "",
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            finish_reason=choice.finish_reason or "stop",
        )

    def _create_with_retry(self, kwargs: Dict[str, Any]):
        """Временные сбои шлюза (5xx, обрыв, лимит запросов) повторяются с паузой; остальные ошибки сразу наверх."""
        import openai

        transient = (openai.InternalServerError, openai.APIConnectionError, openai.RateLimitError)
        delays = self.retry_delays
        for attempt, delay in enumerate(list(delays) + [None]):
            try:
                return self._client.chat.completions.create(**kwargs)
            except transient as e:
                if delay is None:
                    raise
                print(f"[llm] временный сбой шлюза ({type(e).__name__}), повтор {attempt + 1} через {delay} с", file=sys.stderr)
                time.sleep(delay)

    def list_models(self) -> List[str]:
        return [m.id for m in self._client.models.list().data]


class FakeBackend:
    """Подставная модель для тестов: отдаёт заготовленные ответы по очереди. Исключение в списке будет выброшено."""

    def __init__(self, responses: List[Union[str, RawResponse, Exception]]):
        self._responses = list(responses)
        self.calls: List[Dict[str, Any]] = []

    def __call__(self, model, messages, max_tokens, temperature, json_mode) -> RawResponse:
        self.calls.append(dict(model=model, messages=messages, max_tokens=max_tokens, temperature=temperature, json_mode=json_mode))
        if not self._responses:
            raise AssertionError("FakeBackend: заготовленные ответы закончились")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, RawResponse):
            return item
        prompt_chars = sum(len(m["content"]) for m in messages)
        return RawResponse(text=item, prompt_tokens=prompt_chars // 4 + 1, completion_tokens=len(item) // 4 + 1)
