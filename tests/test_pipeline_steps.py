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


def sk(h1, h2):
    return json.dumps({
        "goal": "Цель",
        "outcomes": [{"id": "Зн1", "kind": "knowledge", "text": "знать"}, {"id": "Ум1", "kind": "ability", "text": "уметь"}],
        "modules": [{"id": "m1", "title": "Модуль 1. Основы", "plannedHours": 14, "topics": [
            {"id": "t1", "title": "А", "hours": {"lec": 4, "pr": 6, "lab": 0, "srs": 0}, "outcomeIds": ["Зн1"]},
            {"id": "t2", "title": "Б", "hours": {"lec": 0, "pr": h1, "lab": 0, "srs": 0}, "outcomeIds": ["Ум1"]}]}],
        "attestation": {"form": "Защита проекта", "hours": h2},
    }, ensure_ascii=False)


def test_skeleton_retries_with_errors_and_passes():
    req = Request(topic="Python", volume=16, min_practice_hours=8)
    c, backend = client(sk(4, 1), sk(4, 2))
    res = build_skeleton(c, req)
    assert res.ok and res.attempts == 2
    second_prompt = backend.calls[1]["messages"][1]["content"]
    assert "дают 14 ч" in second_prompt or "вместе дают" in second_prompt
    assert final_checks(res.value, req).sum == 16


def test_skeleton_returned_with_errors_if_never_fixed():
    req = Request(topic="Python", volume=16, min_practice_hours=30)
    c, _ = client(sk(4, 1), sk(4, 1), sk(4, 1))
    res = build_skeleton(c, req)
    assert not res.ok and res.value is not None and res.attempts == 3


def test_skeleton_bad_structure_is_retried():
    req = Request(topic="Python", volume=16)
    c, _ = client(json.dumps({"modules": [{"title": "без id"}]}), sk(4, 2))
    res = build_skeleton(c, req)
    assert res.ok and res.attempts == 2


def test_never_fixed_hours_are_rebalanced_by_code_and_marked():
    req = Request(topic="Python", volume=16, min_practice_hours=8)
    c, _ = client(sk(8, 0), sk(8, 0), sk(8, 0))
    res = build_skeleton(c, req)
    assert res.ok and res.notes
    assert final_checks(res.value, req).sum == 16
    assert final_checks(res.value, req).practice >= 8


def test_retry_prompt_contains_code_computed_table():
    req = Request(topic="Python", volume=16)
    c, backend = client(sk(8, 2), sk(4, 2))
    build_skeleton(c, req)
    assert "Итого 20 ч, нужно 16 ч: убери 4 ч." in backend.calls[1]["messages"][1]["content"]
