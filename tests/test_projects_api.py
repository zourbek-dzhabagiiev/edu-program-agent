import copy

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.llm import LLMClient
from fakes import FakeBackend

from test_assessment import M1, M2, OK, reply
from test_pipeline_steps import draft, intake_reply

TEXT = "Нужна программа по Python для школьников"
ANSWERS = {"template": "общеразвивающая", "volume": "16", "entryLevel": "без опыта", "attestation": "защита проекта",
           "form": "очно"}


def make(tmp_path, *responses):
    backend = FakeBackend(list(responses))
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none", background=False)
    return TestClient(app), backend


def started(c):
    p = c.post("/projects", json={"text": TEXT, "references": ["образец.docx"]}).json()
    return p["id"], p


def to_approve(c):
    pid, _ = started(c)
    return pid, c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False}).json()


def test_create_returns_questions_for_missing_fields(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники", topic="Python"))
    pid, p = started(c)
    assert p["stage"] == "clarify" and not p["running"] and p["title"] == "Python"
    assert [q["id"] for q in p["questions"]] == ["volume", "entryLevel", "attestation", "form"]
    assert p["template"] == "dop" and p["templateReason"]
    assert p["params"]["audience"] == "школьники" and [r["name"] for r in p["references"]] == ["образец.docx"]
    assert c.get(f"/projects/{pid}").json()["id"] == pid
    assert [x["id"] for x in c.get("/projects").json()] == [pid]


def test_answers_build_skeleton_and_move_to_approve(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = to_approve(c)
    assert p["stage"] == "approve" and not p["running"] and p["template"] == "dop"
    assert p["params"]["volume"] == 16 and p["skeleton"]["modules"]
    checks = c.get(f"/projects/{pid}/checks").json()
    assert checks["totals"]["sum"] == 16 and not [i for i in checks["issues"] if i["severity"] == "error"]
    assert (tmp_path / "projects" / pid / "run.json").exists()


def test_skip_uses_defaults_and_records_assumptions(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    p = c.post(f"/projects/{pid}/answers", json={"params": {}, "answers": {}, "skip": True}).json()
    assert p["stage"] == "approve" and p["clarifySkipped"] and p["params"]["volume"] == 72
    run = c.get(f"/projects/{pid}/report").json()
    assert {a["field"] for a in run["assumptions"]} >= {"volume", "form"}


def test_answers_require_clarify_stage_and_volume(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    r = c.post(f"/projects/{pid}/answers", json={"params": {}, "answers": {"template": "общеразвивающая"}, "skip": False})
    assert r.status_code == 422
    to = c.post(f"/projects/{pid}/answers", json={"params": {}, "answers": ANSWERS, "skip": False})
    assert to.status_code == 200
    assert c.post(f"/projects/{pid}/answers", json={"params": {}, "answers": ANSWERS, "skip": False}).status_code == 409


def test_patch_skeleton_returns_fresh_checks_and_approve_needs_confirmation(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft(), reply(M1), OK, reply(M2), OK)
    pid, p = to_approve(c)
    sk = copy.deepcopy(p["skeleton"])
    sk["modules"][0]["topics"][0]["hours"]["lec"] += 3
    r = c.patch(f"/projects/{pid}/skeleton", json=sk).json()
    assert any(i["severity"] == "error" for i in r["checks"]["issues"])
    assert c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).status_code == 409
    approved = c.post(f"/projects/{pid}/approve", json={"acceptIssues": True}).json()
    assert approved["stage"] == "check" and approved["knownIssues"] and approved["report"]["sources"]
    assert approved["report"]["assessmentCoverage"]["total"] == len(sk["outcomes"])
    assert c.patch(f"/projects/{pid}/skeleton", json=sk).status_code == 409


def test_full_flow_to_export(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft(), reply(M1), OK, reply(M2), OK)
    pid, _ = to_approve(c)
    p = c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).json()
    assert p["stage"] == "check" and p["usage"]["rub"] >= 0 and p["report"]["fullReport"]["checklist"]
    src = p["report"]["sources"][0]["id"]
    assert c.put(f"/projects/{pid}/sources/{src}/decision", json={"decision": "keep"}).json()["report"]["sources"][0]["decision"] == "keep"
    assert c.put(f"/projects/{pid}/sources/{src}/decision", json={"decision": "bad"}).status_code == 422
    assert c.put(f"/projects/{pid}/sources/nope/decision", json={"decision": "keep"}).status_code == 404
    assert c.post(f"/projects/{pid}/finish-check").json()["stage"] == "export"
    assert c.get(f"/projects/{pid}/export/docx").status_code == 200
    assert c.get(f"/projects/{pid}/export/gift").status_code == 200
    assert c.get(f"/projects/{pid}/report").status_code == 200


def test_failed_step_is_reported_not_left_running(tmp_path):
    c, _ = make(tmp_path)  # у подставной модели нет ответов
    pid, p = started(c)
    assert not p["running"] and p["error"] and p["stage"] == "request"


def test_interrupted_step_is_detected_after_restart(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"))
    pid, p = started(c)
    stale = dict(p, running=True, nextStage="clarify", stage="skeleton", error=None)
    (tmp_path / "projects" / pid / "project.json").write_text(__import__("json").dumps(stale), encoding="utf-8")
    got = c.get(f"/projects/{pid}").json()
    assert not got["running"] and "перезапускался" in got["error"]


def test_unknown_and_malformed_ids(tmp_path):
    c, _ = make(tmp_path)
    assert c.get("/projects/zzzzzzzz").status_code == 404
    assert c.get("/projects/..%2Fx").status_code == 404
    assert c.post("/projects", json={"text": "  ", "references": []}).status_code == 422


def test_retry_repeats_failed_step(tmp_path):
    c, backend = make(tmp_path)  # первый шаг падает: нет ответов у подставной модели
    pid, p = started(c)
    assert p["error"] and p["stage"] == "request"
    backend._responses.append(intake_reply(audience="школьники"))
    again = c.post(f"/projects/{pid}/retry").json()
    assert not again["error"] and again["stage"] == "clarify"
    assert c.post(f"/projects/{pid}/retry").status_code == 409


def test_retry_skeleton_step(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"))  # на каркас ответов нет
    pid, _ = started(c)
    failed = c.post(f"/projects/{pid}/answers", json={"params": {}, "answers": ANSWERS, "skip": False}).json()
    assert failed["stage"] == "skeleton" and failed["error"]
    backend._responses.append(draft())
    ok = c.post(f"/projects/{pid}/retry").json()
    assert ok["stage"] == "approve" and ok["skeleton"] and not ok["error"]


def test_patch_skeleton_rejects_oversized_input(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = to_approve(c)
    sk = copy.deepcopy(p["skeleton"])
    sk["modules"][0]["topics"][0]["title"] = "я" * 301
    r = c.patch(f"/projects/{pid}/skeleton", json=sk)
    assert r.status_code == 422 and "модуль 1, тема 1" in r.json()["message"]
    sk["modules"][0]["topics"][0]["title"] = "Тема"
    sk["modules"][0]["topics"][0]["hours"]["lec"] = -1
    assert c.patch(f"/projects/{pid}/skeleton", json=sk).status_code == 422


def test_skeleton_reset_returns_agent_version(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft(), reply(M1), OK, reply(M2), OK)
    pid, p = to_approve(c)
    original = copy.deepcopy(p["skeleton"])
    sk = copy.deepcopy(original)
    sk["goal"] = "Другая цель"
    sk["modules"] = sk["modules"][:1]
    assert c.patch(f"/projects/{pid}/skeleton", json=sk).json()["project"]["skeleton"]["goal"] == "Другая цель"
    r = c.post(f"/projects/{pid}/skeleton/reset")
    assert r.status_code == 200
    body = r.json()
    assert body["project"]["skeleton"]["goal"] == original["goal"]
    assert len(body["project"]["skeleton"]["modules"]) == len(original["modules"])
    assert body["checks"]["totals"]["requested"] == 16
    assert c.get(f"/projects/{pid}").json()["skeleton"]["goal"] == original["goal"]


def test_skeleton_reset_conflicts_after_approval(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft(), reply(M1), OK, reply(M2), OK)
    pid, _ = to_approve(c)
    c.post(f"/projects/{pid}/approve", json={"acceptIssues": True})
    assert c.post(f"/projects/{pid}/skeleton/reset").status_code == 409


def test_skeleton_reset_without_saved_copy_is_404(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft(), reply(M1), OK, reply(M2), OK)
    pid, _ = to_approve(c)
    (tmp_path / "projects" / pid / "skeleton_agent.json").unlink()
    r = c.post(f"/projects/{pid}/skeleton/reset")
    assert r.status_code == 404 and "Вариант агента не сохранён" in r.json()["message"]
