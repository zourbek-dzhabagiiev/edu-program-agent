import json

from app.llm import FakeBackend, LLMClient
from app.models import Request
from app.pipeline.assessment import build_assessment
from app.pipeline.skeleton import build_skeleton
from app.validators.assessment import check_module_assessment

from test_pipeline_steps import draft


def q(oid, text, answer=1, opts=None):
    return {"text": text, "options": opts or [f"{text} а", f"{text} б", f"{text} в", f"{text} г"],
            "answer": answer, "outcomeId": oid, "difficulty": "medium"}


def task(oids):
    return {"title": "Задание", "description": "Сделайте и сдайте.", "topicIds": ["t1"], "outcomeIds": oids,
            "criteria": [{"text": "а", "weight": 3}, {"text": "б", "weight": 1}, {"text": "в", "weight": 1}]}


def skeleton():
    req = Request(topic="Python", volume=16)
    return build_skeleton(LLMClient(FakeBackend([draft()])), req).value, req


def reply(data):
    return json.dumps(data, ensure_ascii=False)


M1 = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
M2 = {"questions": [q("Ум1", "в3"), q("Ум1", "в4")], "tasks": [task(["Ум1"])]}


def test_builds_keys_ids_and_percent_points():
    sk, req = skeleton()
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), reply(M2)])), sk, req)
    assert kit["ok"] and kit["coverage"] == {"Зн1": 3, "Ум1": 3}
    m1 = kit["modules"][0]
    assert [x["id"] for x in m1["questions"]] == ["m1-q1", "m1-q2"]
    for x in m1["questions"]:
        assert x["options"][x["answer"]].endswith("б")
    assert [c["points"] for c in m1["tasks"][0]["criteria"]] == [60, 20, 20]


def test_weak_coverage_is_fed_back():
    sk, req = skeleton()
    bad = {"questions": [q("Зн1", "в1")], "tasks": []}
    backend = FakeBackend([reply(bad), reply(M1), reply(M2)])
    kit = build_assessment(LLMClient(backend), sk, req)
    assert kit["ok"] and kit["modules"][0]["attempts"] == 2
    assert "Зн1 проверяется 1" in backend.calls[1]["messages"][1]["content"]


def test_unfixable_module_is_reported_not_hidden():
    sk, req = skeleton()
    bad = reply({"questions": [], "tasks": []})
    kit = build_assessment(LLMClient(FakeBackend([bad, bad, bad, reply(M2)])), sk, req)
    assert not kit["ok"] and kit["uncovered"] == ["Зн1"] and kit["modules"][0]["errors"]


def test_validator_catches_bad_questions():
    data = {"questions": [q("Зн1", "x", answer=7, opts=["a", "a", "b", "c"]), q("Чужой", "y")], "tasks": []}
    errs = check_module_assessment(data, ["Зн1"], needs_task=True)
    text = "\n".join(errs)
    assert "4 непустых разных" in text and "answer" in text and "Чужой" in text and "хотя бы одно задание" in text
