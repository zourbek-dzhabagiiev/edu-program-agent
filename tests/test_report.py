import json

from app.llm import LLMClient
from fakes import FakeBackend
from app.pipeline.assessment import build_assessment
from app.validators.report import build_report

from test_api import make
from test_assessment import M1, M2, OK, reply, skeleton
from test_pipeline_steps import draft, intake_reply

TEXT = "Общеразвивающая программа для школьников, 16 часов"
FULL = dict(volume=16, audience="школьники", entryLevel="без опыта", form="очно", attestation="защита проекта", kindHint="general")


def run_data():
    sk, req = skeleton()
    return {"skeleton": sk.to_dict(), "request": req.to_dict(), "assumptions": [], "errors": [], "notes": []}, sk, req


def by_number(report):
    return {i["number"]: i for i in report["checklist"]}


def test_report_without_assessment_marks_outcome_check_as_todo():
    run, _, _ = run_data()
    r = build_report(run, None)
    items = by_number(r)
    assert items[1]["details"]["sum"] == 16
    assert [i["code"] for i in items[1]["details"]["issues"]] == ["outcomes.kind-missing"]
    assert items[3]["status"] == "todo" and "gift" not in items[6]["details"]["formats"]
    assert items[5]["status"] == "ok" and r["verdict"] == "warn"


def test_report_with_clean_assessment():
    run, sk, req = run_data()
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)
    r = build_report(run, kit)
    items = by_number(r)
    assert items[3]["status"] == "ok" and "gift" in items[6]["details"]["formats"]
    assert items[2]["details"]["sections"] and all(s["status"] for s in items[2]["details"]["sections"])


def test_report_recomputes_hours_instead_of_trusting_saved_checks():
    run, _, _ = run_data()
    run["skeleton"]["modules"][0]["topics"][0]["hours"]["lec"] += 3
    items = by_number(build_report(run, None))
    assert items[1]["status"] == "error" and items[1]["details"]["sum"] == 19


def test_report_flags_uncovered_and_unreviewed():
    run, sk, req = run_data()
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)
    kit["uncovered"] = ["Ум1"]
    assert by_number(build_report(run, kit))[3]["status"] == "error"
    kit["uncovered"], kit["summary"]["keyDoubts"] = [], 2
    assert by_number(build_report(run, kit))[3]["status"] == "warn"


def test_report_topic_without_outcome_is_error_when_outcome_has_no_topic():
    run, _, _ = run_data()
    for m in run["skeleton"]["modules"]:
        for t in m["topics"]:
            t["outcomeIds"] = [o for o in t["outcomeIds"] if o != "Ум1"]
    items = by_number(build_report(run, None))
    assert "Ум1" in items[3]["details"]["outcomesWithoutTopic"] and items[3]["status"] == "error"


def test_report_endpoint(tmp_path):
    c, _ = make(tmp_path, intake_reply(**FULL), draft(), reply(M1), OK, reply(M2), OK)
    pid = c.post("/run", json={"text": TEXT}).json()["projectId"]
    r = c.get(f"/projects/{pid}/report")
    assert r.status_code == 200 and by_number(r.json())[3]["status"] == "todo"
    c.post(f"/projects/{pid}/assessment")
    assert by_number(c.get(f"/projects/{pid}/report").json())[3]["status"] == "ok"
    assert c.get("/projects/zzzzzzzz/report").status_code == 404


def test_report_tells_the_screen_whether_workprograms_and_literature_exist():
    run, sk, req = run_data()
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)
    assert by_number(build_report(run, kit))[3]["details"]["extras"] == {"workprograms": 0, "literature": False, "errors": []}
    kit["workprograms"] = {"modules": [{}, {}], "ok": True}
    kit["literature"] = {"web": [{"title": "Док", "url": "https://x", "status": "confirmed"}], "books": []}
    assert by_number(build_report(run, kit))[3]["details"]["extras"] == {"workprograms": 2, "literature": True, "errors": []}


def test_report_flags_names_foreign_language_and_unconfirmed_mentions():
    run, sk, req = run_data()
    kit = {"modules": [{"moduleId": "M1", "questions": [],
                        "tasks": [{"id": "M1-z1", "title": "Задание", "description": "Принять у Иванова И. И. отчёт по 273-ФЗ",
                                   "materials": "", "criteria": []},
                                  {"id": "M1-z2", "title": "Task", "criteria": [], "materials": "",
                                   "description": "This assignment asks students to build a complete report with tables and charts"}]}]}
    items = by_number(build_report(run, kit))
    assert items[5]["status"] == "warn" and "Иванов" in items[5]["message"]
    assert items[6]["status"] == "warn" and "Не на русском" in items[6]["message"]
    assert items[4]["status"] == "warn" and items[4]["details"]["mentions"]
