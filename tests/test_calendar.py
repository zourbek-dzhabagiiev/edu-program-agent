import json
from io import BytesIO

from docx import Document

from app.export.docx import build_docx
from app.llm import LLMClient
from app.models import Request, Skeleton
from app.models.skeleton import Attestation, Hours, Module, Topic
from app.pipeline.extras import calendar_plan, calendar_rows, requirement_status
from app.pipeline.intake import parse_request
from app.pipeline.skeleton import _brief
from fakes import FakeBackend


def sk_of(topic_hours, att, srs=0):
    topics = [Topic(id=f"t{i}", title=f"Тема {i + 1}", hours=Hours(lec=h, srs=srs)) for i, h in enumerate(topic_hours)]
    return Skeleton(goal="цель", outcomes=[], modules=[Module(id="m1", title="Модуль", planned_hours=sum(topic_hours) + srs * len(topic_hours), topics=topics)],
                    attestation=Attestation(form="зачёт", hours=att))


def req(**kw):
    return Request(**{"topic": "Python", "volume": 16, **kw})


def test_eight_sessions_in_four_weeks():
    plan = calendar_plan(sk_of([7, 7], 2), req(session_hours=2, sessions_per_week=2))
    assert plan["mode"] == "sessions" and len(plan["sessions"]) == 8 and len(plan["weeks"]) == 4 and plan["fits"]
    assert sum(s["hours"] for s in plan["sessions"]) == 16


def test_attestation_shares_the_last_session_with_the_last_hour():
    plan = calendar_plan(sk_of([15], 1), req(session_hours=2, sessions_per_week=2))
    last = plan["sessions"][-1]
    assert len(plan["sessions"]) == 8 and len(plan["weeks"]) == 4
    assert last["hours"] == 2 and "Итоговая аттестация" in last["topics"] and "Тема 1" in last["topics"]


def test_does_not_fit_shorter_term():
    plan = calendar_plan(sk_of([14], 2), req(session_hours=2, sessions_per_week=2, duration_weeks=3))
    assert not plan["fits"] and "не укладывается в 3 недель: нужно 4" in plan["note"]


def test_weeks_only_splits_audit_hours_evenly():
    plan = calendar_plan(sk_of([20, 20, 20, 10], 2, srs=0), req(volume=72, duration_weeks=4))
    assert plan["mode"] == "weeks" and len(plan["weeks"]) == 4
    assert [w["hours"] for w in plan["weeks"]] == [18, 18, 18, 18]
    assert sum(w["hours"] for w in plan["weeks"]) == 72


def test_srs_goes_to_the_week_where_topic_starts():
    plan = calendar_plan(sk_of([4, 4], 0, srs=3), req(session_hours=2, sessions_per_week=1))
    assert [s["srs"] for s in plan["sessions"]] == [3, 0, 3, 0]


def test_no_numbers_keeps_old_sequence():
    sk = sk_of([14], 2)
    plan = calendar_plan(sk, req())
    assert plan["mode"] == "sequence" and plan["sessions"] == [] and calendar_rows(sk)


def test_brief_names_the_term():
    line = [x for x in _brief(req(session_hours=2, sessions_per_week=2)).splitlines() if x.startswith("Занятия")][0]
    assert "4 недель" in line and "16 ч" in line


def test_requirement_about_term_follows_fits():
    sk = sk_of([14], 2)
    r = req(session_hours=2, sessions_per_week=2, duration_weeks=3, extra_requirements=["срок 3 недели"])
    assert requirement_status(r, None, None, sk)[0]["status"] == "not_done"
    r.duration_weeks = 4
    assert requirement_status(r, None, None, sk)[0]["status"] == "done"


def test_intake_takes_schedule_and_drops_out_of_range():
    reply = json.dumps({"topic": "Python", "volume": 16, "durationWeeks": 99, "sessionsPerWeek": 2, "sessionHours": 2})
    r = parse_request(LLMClient(FakeBackend([reply])), "по 2 часа два раза в неделю")
    assert r.duration_weeks is None and r.sessions_per_week == 2 and r.session_hours == 2
    assert Request.from_dict(r.to_dict()).session_hours == 2


def test_docx_has_week_table():
    sk = sk_of([14], 2)
    doc = Document(BytesIO(build_docx(sk, req(session_hours=2, sessions_per_week=2, template="dop"))))
    heads = [[c.text for c in t.rows[0].cells] for t in doc.tables]
    assert ["Неделя", "Занятие", "Темы", "Часы"] in heads
