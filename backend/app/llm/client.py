from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from app.config import get_settings
from app.logs import log
from app.storage.files import atomic_write_text

from .backends import Backend, CloudRuGatewayBackend, RawResponse
from .catalog import ensure_allowed_model
from .deadline import Deadline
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
        self.deadline: Optional[Deadline] = None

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

        if self.deadline:
            self.deadline.check()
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
        path = self.cache_dir / f"{key}.json"
        try:
            if path.stat().st_mtime < time.time() - get_settings().llm_cache_ttl_hours * 3600:
                path.unlink(missing_ok=True)
                return None
            return json.loads(path.read_text(encoding="utf-8"))["text"]
        except FileNotFoundError:
            return None
        except (ValueError, KeyError):
            path.unlink(missing_ok=True)
            log.warning("Файл кэша %s повреждён и удалён", key[:12])
            return None

    def _cache_write(self, key: str, text: str) -> None:
        if not self.cache_dir:
            return
        self.cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        atomic_write_text(self.cache_dir / f"{key}.json", json.dumps({"text": text}, ensure_ascii=False))


def client_from_env(data_dir: Path, usage_path: Optional[Path] = None, session: str = "") -> LLMClient:
    """Боевая сборка. Кэш включается только переменной LLM_CACHE=1 (разработка), на прогонах он выключен."""
    settings = get_settings()
    budget = DailyBudget(data_dir / "llm_budget.json")
    cache_dir = data_dir / "llm_cache" if settings.cache_enabled else None
    return LLMClient(CloudRuGatewayBackend(), UsageTracker(usage_path, session), budget, cache_dir)
