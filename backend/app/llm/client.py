from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .backends import Backend, CloudRuGatewayBackend, RawResponse
from .catalog import ensure_allowed_model
from .errors import TruncatedResponse
from .pricing import PRO, REASONING, REASONING_MIN_MAX_TOKENS, cost_rub
from .usage import DailyBudget, UsageRecord, UsageTracker


@dataclass
class LLMResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_rub: float
    cached: bool


class LLMClient:
    """Единственная точка вызова модели. Шаги конвейера не обращаются к шлюзу напрямую."""

    def __init__(
        self,
        backend: Backend,
        usage: Optional[UsageTracker] = None,
        budget: Optional[DailyBudget] = None,
        cache_dir: Optional[Path] = None,
    ):
        self.backend = backend
        self.usage = usage or UsageTracker()
        self.budget = budget
        self.cache_dir = cache_dir

    def complete(
        self,
        messages: List[Dict[str, str]],
        *,
        step: str,
        model: str = PRO,
        max_tokens: int = 2000,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> LLMResult:
        ensure_allowed_model(model)
        if model == REASONING and max_tokens < REASONING_MIN_MAX_TOKENS:
            raise ValueError(f"Для {model} max_tokens должен быть не меньше {REASONING_MIN_MAX_TOKENS}")

        key = self._cache_key(model, messages, max_tokens, temperature, json_mode)
        cached = self._cache_read(key)
        if cached is not None:
            self.usage.add(UsageRecord(step, model, 0, 0, 0.0, True))
            return LLMResult(cached, model, 0, 0, 0.0, True)

        if self.budget:
            self.budget.check()
        raw: RawResponse = self.backend(model, messages, max_tokens, temperature, json_mode)
        cost = cost_rub(model, raw.prompt_tokens, raw.completion_tokens)
        self.usage.add(UsageRecord(step, model, raw.prompt_tokens, raw.completion_tokens, cost, False))
        if self.budget:
            self.budget.add(cost)

        if raw.finish_reason == "length":
            raise TruncatedResponse(f"Шаг «{step}»: ответ оборван по max_tokens={max_tokens}")
        self._cache_write(key, raw.text)
        return LLMResult(raw.text, model, raw.prompt_tokens, raw.completion_tokens, cost, False)

    @staticmethod
    def _cache_key(model, messages, max_tokens, temperature, json_mode) -> str:
        payload = json.dumps([model, messages, max_tokens, temperature, json_mode], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _cache_read(self, key: str) -> Optional[str]:
        if not self.cache_dir:
            return None
        try:
            return json.loads((self.cache_dir / f"{key}.json").read_text(encoding="utf-8"))["text"]
        except (FileNotFoundError, ValueError, KeyError):
            return None

    def _cache_write(self, key: str, text: str) -> None:
        if not self.cache_dir:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{key}.json").write_text(json.dumps({"text": text}, ensure_ascii=False), encoding="utf-8")


def client_from_env(data_dir: Path, usage_path: Optional[Path] = None) -> LLMClient:
    """Боевая сборка. Кэш включается только переменной LLM_CACHE=1 (разработка), на прогонах он выключен."""
    budget = DailyBudget(
        data_dir / "llm_budget.json",
        limit_rub=float(os.environ.get("LLM_DAILY_LIMIT_RUB", "100")),
        stop_ratio=float(os.environ.get("LLM_STOP_RATIO", "0.8")),
    )
    cache_dir = data_dir / "llm_cache" if os.environ.get("LLM_CACHE") == "1" else None
    return LLMClient(CloudRuGatewayBackend(), UsageTracker(usage_path), budget, cache_dir)
