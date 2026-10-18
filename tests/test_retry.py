import json

from app.llm import LLMClient, parse_json
from fakes import FakeBackend
from app.pipeline.retry import generate_validated


def hours_errors(plan):
    total = sum(t["hours"] for t in plan["topics"])
    return [] if total == plan["target"] else [f"Сумма часов {total}, нужно {plan['target']}"]


def run(responses, max_attempts=3):
    backend = FakeBackend(responses)
    client = LLMClient(backend)

    def generate(errors):
        content = "Составь план." + ("\nИсправь ошибки: " + "; ".join(errors) if errors else "")
        return client.complete([{"role": "user", "content": content}], step="skeleton").text

    return generate_validated(generate, parse_json, hours_errors, max_attempts), backend


def plan(*hours):
    return json.dumps({"target": 72, "topics": [{"hours": h} for h in hours]})


def test_passes_first_time():
    res, backend = run([plan(36, 36)])
    assert res.ok and res.attempts == 1 and len(backend.calls) == 1


def test_wrong_hours_are_fed_back_then_fixed():
    res, backend = run([plan(36, 38), plan(36, 36)])
    assert res.ok and res.attempts == 2
    assert "Сумма часов 74, нужно 72" in backend.calls[1]["messages"][0]["content"]


def test_broken_json_triggers_retry():
    res, _ = run(["не json", plan(72)])
    assert res.ok and res.attempts == 2


def test_gives_up_after_max_attempts_and_keeps_errors():
    res, backend = run([plan(70), plan(71), plan(73)])
    assert not res.ok and res.attempts == 3 and len(backend.calls) == 3
    assert res.errors == ["Сумма часов 73, нужно 72"]
