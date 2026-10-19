import json

import pytest

from test_regenerate import digest, kit_of, ready, regen
from test_assessment import OK, q, reply, task


def patch(c, pid, kind, tid, action, value=None):
    body = {"target": {"kind": kind, "id": tid}, "action": action}
    if value is not None:
        body["value"] = value
    return c.patch(f"/projects/{pid}/kit/item", json=body)


def question_value(kit, qid, **over):
    old = next(x for m in kit["modules"] for x in m["questions"] if x["id"] == qid)
    value = {k: old[k] for k in ("text", "options", "answer", "outcomeId", "difficulty")}
    value.update(over)
    return value


def task_value(kit, tid, **over):
    old = next(t for m in kit["modules"] for t in m["tasks"] if t["id"] == tid)
    value = {"title": old["title"], "description": old["description"], "materials": old.get("materials", ""),
             "outcomeIds": old["outcomeIds"], "criteria": [{"text": c["text"], "weight": c.get("weight", 1)} for c in old["criteria"]]}
    value.update(over)
    return value


def test_edit_question_changes_only_it(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    before = kit_of(tmp_path, pid)
    value = question_value(before, "m2-q1", text="Исправленное условие")
    r = patch(c, pid, "question", "m2-q1", "edit", value)
    assert r.status_code == 200, r.text
    after = kit_of(tmp_path, pid)
    q1 = next(x for x in after["modules"][1]["questions"] if x["id"] == "m2-q1")
    assert q1["text"] == "Исправленное условие" and q1["provenance"] == "methodist" and "review" not in q1
    assert digest(after["modules"][0]) == digest(before["modules"][0])
    assert digest(after["modules"][1]["tasks"]) == digest(before["modules"][1]["tasks"])
    assert [x["id"] for x in after["modules"][1]["questions"]] == [x["id"] for x in before["modules"][1]["questions"]]
    edits = c.get(f"/projects/{pid}").json()["edits"]
    assert edits[-1]["op"] == "manual" and edits[-1]["kind"] == "question" and edits[-1]["id"] == "m2-q1"
    assert (tmp_path / "projects" / pid / "history" / f"question_m2-q1_{edits[-1]['version']}.json").is_file()
    assert c.get(f"/projects/{pid}").json()["report"]["fullReport"]["checklist"]


@pytest.mark.parametrize("over", [
    {"options": ["а", "б", "в"]},
    {"answer": 4},
    {"options": ["а", "б", "в", ""]},
    {"outcomeId": "Нет"},
    {"difficulty": "hard"},
    {"text": "  "},
])
def test_edit_question_rejects_bad_value(tmp_path, over):
    c, backend, pid, _ = ready(tmp_path)
    value = question_value(kit_of(tmp_path, pid), "m2-q1", **over)
    before = kit_of(tmp_path, pid)
    r = patch(c, pid, "question", "m2-q1", "edit", value)
    assert r.status_code == 422 and r.json()["message"]
    assert kit_of(tmp_path, pid) == before


def test_exclude_question_lowers_coverage(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    before = kit_of(tmp_path, pid)
    assert patch(c, pid, "question", "m2-q1", "exclude").status_code == 200
    mid = kit_of(tmp_path, pid)
    assert [x["id"] for x in mid["modules"][1]["questions"]] == ["m2-q2"]
    assert mid["coverage"]["Ум1"] == before["coverage"]["Ум1"] - 1 and not mid["uncovered"]
    assert patch(c, pid, "question", "m2-q2", "exclude").status_code == 200
    after = kit_of(tmp_path, pid)
    gone = after["modules"][1]["quarantined"][0]
    assert gone["id"] == "m2-q1" and gone["excludedBy"] == "methodist"
    assert "Ум1" in after["uncovered"] and after["ok"] is False
    full = c.get(f"/projects/{pid}").json()["report"]["fullReport"]
    assert {i["number"]: i for i in full["checklist"]}[3]["status"] == "error"
    confirm = full["toConfirm"]
    assert any("исключили" in x["text"] for x in confirm)
    assert not any(x["kind"] == "quarantined" for x in confirm)


def test_restore_question_with_doubt_stays_in_kit(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    kit = kit_of(tmp_path, pid)
    kit["modules"][1]["questions"][0]["review"] = "ключ вызывает сомнение"
    (tmp_path / "projects" / pid / "assessment.json").write_text(json.dumps(kit, ensure_ascii=False), encoding="utf-8")
    assert patch(c, pid, "question", "m2-q1", "exclude").status_code == 200
    assert patch(c, pid, "question", "m2-q1", "restore").status_code == 200
    after = kit_of(tmp_path, pid)
    restored = next(x for x in after["modules"][1]["questions"] if x["id"] == "m2-q1")
    assert "review" not in restored and "excludedBy" not in restored and restored["provenance"] == "methodist"
    assert not after["modules"][1].get("quarantined")


def test_edit_task_recalculates_points(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    kit = kit_of(tmp_path, pid)
    value = task_value(kit, "m1-z1", criteria=[{"text": "а", "weight": 1}, {"text": "б", "weight": 1}, {"text": "в", "weight": 2}])
    assert patch(c, pid, "task", "m1-z1", "edit", value).status_code == 200
    t = kit_of(tmp_path, pid)["modules"][0]["tasks"][0]
    assert [x["points"] for x in t["criteria"]] == [25, 25, 50] and sum(x["points"] for x in t["criteria"]) == 100
    assert [x["weight"] for x in t["criteria"]] == [1, 1, 2] and t["provenance"] == "methodist"


@pytest.mark.parametrize("over", [
    {"criteria": [{"text": "а", "weight": 1}, {"text": "б", "weight": 1}]},
    {"criteria": [{"text": "а", "weight": 9}, {"text": "б", "weight": 1}, {"text": "в", "weight": 1}]},
    {"criteria": [{"text": "а", "weight": 1}, {"text": "", "weight": 1}, {"text": "в", "weight": 1}]},
    {"outcomeIds": []},
    {"outcomeIds": ["Нет"]},
    {"title": ""},
])
def test_edit_task_rejects_bad_value(tmp_path, over):
    c, backend, pid, _ = ready(tmp_path)
    value = task_value(kit_of(tmp_path, pid), "m1-z1", **over)
    assert patch(c, pid, "task", "m1-z1", "edit", value).status_code == 422


def test_manual_edit_survives_regeneration_of_other_module(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    value = question_value(kit_of(tmp_path, pid), "m2-q1", text="Моя правка")
    assert patch(c, pid, "question", "m2-q1", "edit", value).status_code == 200
    new1 = {"questions": [q("Зн1", "новый1"), q("Зн1", "новый2")], "tasks": [task(["Зн1"])]}
    backend._responses.extend([reply(new1), OK])
    assert regen(c, pid, "module_tests", "m1").status_code == 200
    kept = next(x for x in kit_of(tmp_path, pid)["modules"][1]["questions"] if x["id"] == "m2-q1")
    assert kept["text"] == "Моя правка" and kept["provenance"] == "methodist"


def test_revert_manual_edit_restores_question_exactly(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    kit = kit_of(tmp_path, pid)
    original = next(x for x in kit["modules"][1]["questions"] if x["id"] == "m2-q1")
    assert patch(c, pid, "question", "m2-q1", "edit", question_value(kit, "m2-q1", text="Другое")).status_code == 200
    version = c.get(f"/projects/{pid}").json()["edits"][-1]["version"]
    r = c.post(f"/projects/{pid}/revert", json={"target": {"kind": "question", "id": "m2-q1"}, "version": version})
    assert r.status_code == 200
    back = next(x for x in kit_of(tmp_path, pid)["modules"][1]["questions"] if x["id"] == "m2-q1")
    assert back == original


def test_revert_exclusion_returns_question_to_kit(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    original = next(x for x in kit_of(tmp_path, pid)["modules"][1]["questions"] if x["id"] == "m2-q1")
    patch(c, pid, "question", "m2-q1", "exclude")
    version = c.get(f"/projects/{pid}").json()["edits"][-1]["version"]
    assert c.post(f"/projects/{pid}/revert", json={"target": {"kind": "question", "id": "m2-q1"}, "version": version}).status_code == 200
    after = kit_of(tmp_path, pid)["modules"][1]
    assert next(x for x in after["questions"] if x["id"] == "m2-q1") == original and not after.get("quarantined")


def test_edit_refused_while_regen_claimed(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    service = c.app.state.service
    assert service.claim(f"{pid}#regen")
    try:
        value = question_value(kit_of(tmp_path, pid), "m2-q1", text="Нельзя")
        assert patch(c, pid, "question", "m2-q1", "edit", value).status_code == 409
    finally:
        service.release(f"{pid}#regen")


def test_unknown_question_and_kind(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    assert patch(c, pid, "question", "m2-q99", "exclude").status_code == 404
    assert patch(c, pid, "module_tests", "m2", "edit", {}).status_code == 422
    assert patch(c, pid, "question", "m2-q1", "burn").status_code == 422


def test_excluded_question_cannot_be_edited_until_restored(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    kit = kit_of(tmp_path, pid)
    value = question_value(kit, "m2-q1", text="Правка исключённого")
    assert patch(c, pid, "question", "m2-q1", "exclude").status_code == 200
    r = patch(c, pid, "question", "m2-q1", "edit", value)
    assert r.status_code == 422 and "верните" in r.json()["message"].lower()
    assert patch(c, pid, "question", "m2-q1", "exclude").status_code == 422
    assert patch(c, pid, "question", "m2-q1", "restore").status_code == 200
    assert patch(c, pid, "question", "m2-q1", "restore").status_code == 422


def test_excluded_by_methodist_has_own_line_in_to_confirm(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    patch(c, pid, "question", "m2-q1", "exclude")
    confirm = c.get(f"/projects/{pid}").json()["report"]["fullReport"]["toConfirm"]
    kinds = [x["kind"] for x in confirm]
    assert "excluded" in kinds and "quarantined" not in kinds
    assert next(x for x in confirm if x["kind"] == "excluded")["items"] == ["m2-q1"]


def test_task_without_weights_is_editable(tmp_path):
    c, backend, pid, _ = ready(tmp_path)
    kit = kit_of(tmp_path, pid)
    for crit in kit["modules"][0]["tasks"][0]["criteria"]:
        crit.pop("weight")
    (tmp_path / "projects" / pid / "assessment.json").write_text(json.dumps(kit, ensure_ascii=False), encoding="utf-8")
    value = task_value(kit_of(tmp_path, pid), "m1-z1")
    assert [c_["weight"] for c_ in value["criteria"]] == [1, 1, 1]
    assert patch(c, pid, "task", "m1-z1", "edit", value).status_code == 200
    crit = kit_of(tmp_path, pid)["modules"][0]["tasks"][0]["criteria"]
    assert [x["points"] for x in crit] == [34, 33, 33] and all(x["weight"] == 1 for x in crit)
