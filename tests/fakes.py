from typing import Any, Dict, List, Union

from app.llm import RawResponse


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
