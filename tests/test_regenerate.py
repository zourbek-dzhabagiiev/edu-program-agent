import copy
import hashlib
import json
from io import BytesIO

from docx import Document

from test_assessment import M1, M2, OK, q, reply, task
from test_lectures import good_reply
from test_lectures_api import approved_project, make, specs
from test_pipeline_steps import draft, intake_reply


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def ready(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = approved_project(c, backend)
    return c, backend, pid, p


def kit_of(tmp_path, pid):
    return json.loads((tmp_path / "projects" / pid / "assessment.json").read_text(encoding="utf-8"))


def regen(c, pid, kind, tid, comment=""):
    return c.post(f"/projects/{pid}/regenerate", json={"target": {"kind": kind, "id": tid}, "comment": comment})


def test_regenerate_module_tests_changes_only_that_module(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    before = kit_of(tmp_path, pid)
    lec_before = c.get(f"/projects/{pid}/lectures").json()
    new2 = {"questions": [q("Ум1", "новый1"), q("Ум1", "новый2"), q("Ум1", "новый3")], "tasks": [task(["Ум1"])]}
    backend._responses.extend([reply(new2), OK])
    r = regen(c, pid, "module_tests", "m2", "Сделай вопросы про циклы")
    assert r.status_code == 200 and r.json()["regen"] is None
    after = kit_of(tmp_path, pid)
    assert digest(after["modules"][0]) == digest(before["modules"][0])
    assert digest(after["modules"][1]["tasks"]) == digest(before["modules"][1]["tasks"])
    assert digest(after["modules"][1]["questions"]) != digest(before["modules"][1]["questions"])
    assert digest(c.get(f"/projects/{pid}/lectures").json()) == digest(lec_before)
    sent = "\n".join(m["content"] for call in backend.calls for m in call["messages"])
    assert "Что исправить по замечанию методиста" in sent and "Сделай вопросы про циклы" in sent
    assert all(x["provenance"] in ("model", "model_reviewed") for x in after["modules"][1]["questions"])
    edits = c.get(f"/projects/{pid}").json()["edits"]
    assert edits[-1]["kind"] == "module_tests" and edits[-1]["comment"] == "Сделай вопросы про циклы"


def test_regenerate_task_and_report_and_docx(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    before = kit_of(tmp_path, pid)
    t = task(["Зн1"])
    t["title"] = "Совсем новое задание"
    backend._responses.append(reply({"questions": [], "tasks": [t]}))
    assert regen(c, pid, "task", "m1-z1", "Проще").status_code == 200
    after = kit_of(tmp_path, pid)
    assert after["modules"][0]["tasks"][0]["id"] == "m1-z1" and after["modules"][0]["tasks"][0]["title"] == "Совсем новое задание"
    assert digest(after["modules"][0]["questions"]) == digest(before["modules"][0]["questions"])
    assert digest(after["modules"][1]) == digest(before["modules"][1])
    doc = Document(BytesIO(c.get(f"/projects/{pid}/export/docx").content))
    assert "Совсем новое задание" in "\n".join(p.text for p in doc.paragraphs)


def test_revert_restores_previous_version_exactly(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    before = kit_of(tmp_path, pid)["modules"][0]["tasks"][0]
    t = task(["Зн1"])
    t["title"] = "Другое"
    backend._responses.append(reply({"questions": [], "tasks": [t]}))
    regen(c, pid, "task", "m1-z1")
    version = c.get(f"/projects/{pid}").json()["edits"][-1]["version"]
    r = c.post(f"/projects/{pid}/revert", json={"target": {"kind": "task", "id": "m1-z1"}, "version": version})
    assert r.status_code == 200
    assert kit_of(tmp_path, pid)["modules"][0]["tasks"][0] == before
    assert c.post(f"/projects/{pid}/revert", json={"target": {"kind": "task", "id": "m1-z1"}, "version": 99}).status_code == 404


def test_report_is_recomputed_after_new_questions(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    cov_before = kit_of(tmp_path, pid)["coverage"]
    only_one = {"questions": [q("Ум1", "единственный")], "tasks": [task(["Ум1"])]}
    backend._responses.extend([reply(only_one), OK])
    regen(c, pid, "module_tests", "m2")
    kit = kit_of(tmp_path, pid)
    assert kit["coverage"]["Ум1"] != cov_before["Ум1"]
    full = c.get(f"/projects/{pid}").json()["report"]["fullReport"]
    assert full["summary"]["total"] == len(full["checklist"])


def test_regenerate_lectures(tmp_path):
    c, backend, pid, p = ready(tmp_path)
    sk = c.get(f"/projects/{pid}").json()["skeleton"]
    backend._responses.append(good_reply(specs(sk, "m1")))
    assert regen(c, pid, "lectures", "m1", "Больше примеров").status_code == 200
    assert (tmp_path / "projects" / pid / "history" / "lectures_m1_1.json").is_file()


def test_rejections(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    assert regen(c, pid, "skeleton", "x").status_code == 422
    assert regen(c, pid, "task", "m1-z9").status_code == 404
    assert regen(c, pid, "module_tests", "zz").status_code == 404
    assert regen(c, pid, "task", "m1-z1", "я" * 1001).status_code == 422
    assert regen(c, pid, "lectures", "m2").status_code in (404, 409)


def test_refresh_workprogram_updates_copies_of_tasks_and_lecture_plans():
    from app.pipeline.workprogram import refresh_workprogram
    wp = {"modules": [{"moduleId": "m1", "assessment": {"questions": 1, "tasks": [{"id": "m1-z1", "title": "Старое"}]},
                       "topics": [{"topicId": "t1", "lecturePlan": []}]}]}
    refresh_workprogram(wp, "m1", {"questions": [1, 2], "tasks": [{"id": "m1-z1", "title": "Новое"}]})
    assert wp["modules"][0]["assessment"] == {"questions": 2, "tasks": [{"id": "m1-z1", "title": "Новое"}]}
    refresh_workprogram(wp, "m1", None, {"lectures": [{"topicId": "t1", "plan": [{"stage": "Введение", "minutes": 5, "x": 1}]}]})
    assert wp["modules"][0]["topics"][0]["lecturePlan"] == [{"stage": "Введение", "minutes": 5}]
    refresh_workprogram(None, "m1", None)
    refresh_workprogram(wp, "нет", {"questions": [], "tasks": []})
