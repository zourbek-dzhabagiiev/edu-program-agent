import json

import pytest
from fakes import FakeBackend

from app.llm import (
    PRO, REASONING, BudgetExceeded, DailyBudget, LLMClient,
    RawResponse, TruncatedResponse, UsageTracker, cost_rub, parse_json,
)

MSG = [{"role": "user", "content": "привет"}]


def test_cost_matches_price_list():
    # 1 млн токенов входа и 1 млн выхода у Pro: 73,03 + 176,39
    assert cost_rub(PRO, 1_000_000, 1_000_000) == pytest.approx(249.42)
    assert cost_rub(REASONING, 1000, 0) == pytest.approx(0.09622)


def test_usage_is_recorded_and_written(tmp_path):
    usage = UsageTracker(tmp_path / "usage.json")
    backend = FakeBackend([RawResponse("ок", 1000, 500)])
    res = LLMClient(backend, usage).complete(MSG, step="intake")
    assert res.cost_rub == pytest.approx(1000 * 73.03 / 1e6 + 500 * 176.39 / 1e6)
    saved = json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))
    assert saved["total"]["calls"] == 1
    assert saved["by_step"]["intake"]["prompt_tokens"] == 1000


def test_cache_hit_costs_nothing_and_skips_backend(tmp_path):
    backend = FakeBackend(["первый ответ"])
    client = LLMClient(backend, cache_dir=tmp_path / "cache")
    first = client.complete(MSG, step="s")
    second = client.complete(MSG, step="s")
    assert second.text == first.text and second.cached and second.cost_rub == 0
    assert len(backend.calls) == 1


def test_cache_key_depends_on_prompt(tmp_path):
    backend = FakeBackend(["а", "б"])
    client = LLMClient(backend, cache_dir=tmp_path / "cache")
    client.complete(MSG, step="s")
    client.complete([{"role": "user", "content": "другое"}], step="s")
    assert len(backend.calls) == 2


def test_reasoning_requires_enough_max_tokens():
    client = LLMClient(FakeBackend(["x"]))
    with pytest.raises(ValueError):
        client.complete(MSG, step="s", model=REASONING, max_tokens=500)


def test_truncated_response_raises_but_is_still_billed():
    usage = UsageTracker()
    backend = FakeBackend([RawResponse("обрыв", 100, 1000, finish_reason="length")])
    with pytest.raises(TruncatedResponse):
        LLMClient(backend, usage).complete(MSG, step="s")
    assert usage.records[0].cost_rub > 0


def test_budget_blocks_calls_over_threshold(tmp_path):
    budget = DailyBudget(tmp_path / "b.json", limit_rub=10, stop_ratio=0.5, today=lambda: "2026-10-20")
    backend = FakeBackend([RawResponse("ок", 1_000_000, 0), "не должен вызваться"])
    client = LLMClient(backend, budget=budget)
    client.complete(MSG, step="s")  # 73 ₽ сверх порога 5 ₽
    with pytest.raises(BudgetExceeded):
        client.complete(MSG, step="s")
    assert len(backend.calls) == 1


def test_budget_resets_next_day(tmp_path):
    day = {"d": "2026-10-20"}
    budget = DailyBudget(tmp_path / "b.json", limit_rub=10, today=lambda: day["d"])
    budget.add(9.6)
    with pytest.raises(BudgetExceeded):
        budget.check()
    day["d"] = "2026-10-21"
    budget.check()


def test_parse_json_strips_code_fence_and_rejects_garbage():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        parse_json("это не json")
