import json

from app.llm import FakeBackend, LLMClient
from app.models import Request
from app.pipeline.intake import apply_answers, build_questions, parse_request, select_template
from app.pipeline.skeleton import build_skeleton, final_checks


def client(*responses):
    backend = FakeBackend(list(responses))
    return LLMClient(backend), backend


def intake_reply(**kw):
    base = dict(topic="Кибербезопасность", volume=None, audience=None, entryLevel=None, form=None,
                attestation=None, minPracticeHours=None, kindHint=None)
    base.update(kw)
    return json.dumps(base, ensure_ascii=False)


def test_vague_request_asks_up_to_five_questions_and_invents_nothing():
    c, _ = client(intake_reply(audience="студенты колледжа"))
    req = parse_request(c, "Нужен студентам колледжа курс по кибербезопасности длиной около месяца")
    assert req.volume is None and req.template is None
    qs = build_questions(req)
    assert [q["id"] for q in qs] == ["template", "volume", "entryLevel", "attestation", "form"]
    assert len(qs) <= 5


def test_complete_request_has_no_questions():
    c, _ = client(intake_reply(volume=16, audience="школьники 8-9 классов", entryLevel="без опыта",
                               form="очно", attestation="защита проекта", minPracticeHours=8))
    req = parse_request(c, "Общеразвивающая программа для школьников, 16 часов")
    assert req.template == "dop" and req.min_practice_hours == 8
    assert build_questions(req) == []


def test_template_keywords_beat_each_other_and_hint():
    assert select_template("Стажировка для аналитиков", None)[0] == "dpp_pk"
    assert select_template("Интенсив для школьников", "professional")[0] == "dop"
    assert select_template("Курс про данные", "professional")[0] == "dpp_pk"
    assert select_template("Курс про данные", None)[0] is None


def test_answers_fill_request():
    req = Request(topic="x")
    req = apply_answers(req, {"template": "Повышение квалификации", "volume": "72 часа", "form": "очно", "attestation": " "})
    assert req.template == "dpp_pk" and req.volume == 72 and req.form == "очно" and req.attestation == ""


def topic(tid, weight, oid, split=None):
    return {"id": tid, "title": f"Тема {tid}", "weight": weight, "outcomeIds": oid,
            "split": split or {"lec": 40, "pr": 40, "lab": 0, "srs": 20}}


def draft(att=2, outcome_for_t3="Ум1", split=None):
    return json.dumps({
        "goal": "Цель",
        "outcomes": [{"id": "Зн1", "kind": "knowledge", "text": "знать"}, {"id": "Ум1", "kind": "ability", "text": "уметь"}],
        "modules": [
            {"id": "m1", "title": "Модуль 1. Основы", "topics": [topic("t1", 2, ["Зн1"], split), topic("t2", 3, ["Зн1"], split)]},
            {"id": "m2", "title": "Модуль 2. Практика", "topics": [topic("t3", 3, [outcome_for_t3] if outcome_for_t3 else [], split)]},
        ],
        "attestation": {"form": "Защита проекта", "hours": att},
    }, ensure_ascii=False)


def test_code_allocates_hours_so_total_always_matches():
    for volume in (16, 24, 72, 256):
        req = Request(topic="Python", volume=volume)
        c, _ = client(draft())
        res = build_skeleton(c, req)
        assert res.ok and res.attempts == 1 and not res.notes
        assert final_checks(res.value, req).sum == volume
        assert all(t.hours.total >= 1 for m in res.value.modules for t in m.topics)


def test_min_practice_is_enforced_by_code():
    req = Request(topic="Python", volume=16, min_practice_hours=8)
    c, _ = client(draft(split={"lec": 70, "pr": 10, "lab": 0, "srs": 20}))
    res = build_skeleton(c, req)
    assert res.ok and final_checks(res.value, req).practice >= 8


def test_attestation_hours_are_clamped():
    req = Request(topic="Python", volume=16)
    c, _ = client(draft(att=8))
    res = build_skeleton(c, req)
    assert res.value.attestation.hours == 2 and final_checks(res.value, req).sum == 16


def test_uncovered_outcome_is_fed_back_and_fixed():
    req = Request(topic="Python", volume=16)
    c, backend = client(draft(outcome_for_t3=None), draft())
    res = build_skeleton(c, req)
    assert res.ok and res.attempts == 2
    assert "Ум1" in backend.calls[1]["messages"][1]["content"]


def test_bad_structure_is_retried():
    req = Request(topic="Python", volume=16)
    c, _ = client(json.dumps({"modules": [{"title": "без id", "topics": [{}]}]}), draft())
    res = build_skeleton(c, req)
    assert res.ok and res.attempts == 2


def test_never_fixed_returns_errors():
    req = Request(topic="Python", volume=16)
    c, _ = client(*[draft(outcome_for_t3=None)] * 3)
    res = build_skeleton(c, req)
    assert not res.ok and res.value is not None and res.attempts == 3
