import io
import json

from docx import Document

from test_assessment import reply
from test_kit_edit import patch, question_value, task_value
from test_pipeline_steps import draft, intake_reply
from test_projects_api import ANSWERS, make, started, to_approve
from test_regenerate import kit_of, ready, regen


def answers(c, pid, **kw):
    body = {"params": kw.get("params", {}), "answers": kw.get("answers", ANSWERS), "skip": False}
    return c.post(f"/projects/{pid}/answers", json=body)


def clarify(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    return c, backend, pid


def test_request_too_long_and_empty(tmp_path):
    c, _ = make(tmp_path)
    r = c.post("/projects", json={"text": "я" * 20001})
    assert r.status_code == 413 and "20000" in r.json()["message"]
    assert c.post("/projects", json={"text": " \x0b\x00 "}).status_code == 422
    assert c.post("/run", json={"text": "я" * 20001}).status_code == 413
    assert c.post("/run", json={"text": "\x00"}).status_code == 422


def test_unknown_answer_key_dropped_and_long_answer_rejected(tmp_path):
    c, _, pid = clarify(tmp_path)
    r = answers(c, pid, answers={**ANSWERS, "evil": "x"})
    assert r.status_code == 200
    assert "evil" not in json.dumps(r.json()["answers"])
    c2, _, pid2 = clarify(tmp_path / "b")
    r = answers(c2, pid2, answers={**ANSWERS, "form": "о" * 501})
    assert r.status_code == 422 and "500" in r.json()["message"] and "о" * 40 not in r.json()["message"]


def test_volume_bounds_in_interface(tmp_path):
    c, _, pid = clarify(tmp_path)
    r = answers(c, pid, answers={**ANSWERS, "volume": "0"})
    assert r.status_code == 422 and "Не указан объём" in r.json()["message"]
    r = answers(c, pid, answers={**ANSWERS, "volume": "2001"})
    assert r.status_code == 422 and "2000" in r.json()["message"]
    r = answers(c, pid, answers={**ANSWERS, "volume": "2000"})
    assert r.status_code == 200


def test_volume_outside_case_range_is_not_restricted_in_run(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники", volume=12), draft())
    body = c.post("/run", json={"text": "Программа по Python на 12 часов"}).json()
    assert not [a for a in body["assumptions"] if "вне диапазона" in a["note"]]


def test_edit_cleans_control_chars_and_limits_length(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    kit = kit_of(tmp_path, pid)
    r = patch(c, pid, "question", "m2-q1", "edit", question_value(kit, "m2-q1", text="Условие\x0bс переносом\x00"))
    assert r.status_code == 200, r.text
    q1 = next(x for x in kit_of(tmp_path, pid)["modules"][1]["questions"] if x["id"] == "m2-q1")
    assert q1["text"] == "Условие\nс переносом"
    opts = question_value(kit, "m2-q1")["options"]
    opts[0] = "в" * 301
    r = patch(c, pid, "question", "m2-q1", "edit", question_value(kit, "m2-q1", options=opts))
    assert r.status_code == 422 and "300" in r.json()["message"]
    r = patch(c, pid, "task", "m2-z1", "edit", task_value(kit, "m2-z1", description="ж" * 4001))
    assert r.status_code == 422 and "4000" in r.json()["message"]


def test_part_ids_are_validated_before_paths(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    r = c.post(f"/projects/{pid}/revert", json={"target": {"kind": "task", "id": "m1-z1/../x"}, "version": 1})
    assert r.status_code == 404
    assert regen(c, pid, "question", "m1-q1").status_code == 422
    assert regen(c, pid, "task", "m1-zx").status_code == 422
    assert patch(c, pid, "question", "m2-q1x", "exclude").status_code == 422
    assert c.post(f"/projects/{pid}/revert", json={"target": {"kind": "task", "id": "m1-z1"}, "version": 0}).status_code == 404


def test_source_id_is_validated(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    for bad in ("src-abc", "src-1234", "..%2Fx"):
        assert c.put(f"/projects/{pid}/sources/{bad}/decision", json={"decision": None}).status_code == 404


def test_control_chars_do_not_break_docx(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    folder = tmp_path / "projects" / pid
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    run["skeleton"]["modules"][0]["topics"][0]["title"] = "Тема\x0bс переносом\x01"
    run["skeleton"]["goal"] = "Цель\x0b"
    (folder / "run.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
    kit = kit_of(tmp_path, pid)
    kit["modules"][0]["questions"][0]["text"] = "Вопрос\x0bс \x00 символами"
    (folder / "assessment.json").write_text(json.dumps(kit, ensure_ascii=False), encoding="utf-8")
    r = c.get(f"/projects/{pid}/export/docx")
    assert r.status_code == 200
    text = "\n".join(p.text for p in Document(io.BytesIO(r.content)).paragraphs)
    assert "Тема\nс переносом" in text or "Тема" in text
    assert c.get(f"/projects/{pid}/export/zip").status_code == 200
    assert c.get(f"/projects/{pid}/export/moodle-xml").status_code == 200
