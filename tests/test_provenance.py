import copy
from io import BytesIO

from docx import Document

from app.export.docx import build_docx
from app.llm import LLMClient
from fakes import FakeBackend
from app.models import Skeleton
from app.pipeline.assessment import build_assessment
from app.provenance import LEVELS, skeleton_provenances
from app.validators.report import build_report

from test_assessment import M1, M2, OK, reply, skeleton
from test_projects_api import make, to_approve
from test_pipeline_steps import draft, intake_reply
from test_report import run_data


def kit_with_review():
    sk, req = skeleton()
    return sk, req, build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)


def test_skeleton_elements_have_known_provenance():
    sk, _ = skeleton()
    values = skeleton_provenances(sk)
    assert values and set(values) <= set(LEVELS)
    assert sk.attestation.provenance == "code" and all(t.hours_provenance == "code" for m in sk.modules for t in m.topics)


def test_reference_topic_title_marks_topic_as_reference():
    from app.models import Request
    from app.pipeline.skeleton import build_skeleton

    req = Request(topic="Python", volume=16, reference_topics=["Основы"])
    sk = build_skeleton(LLMClient(FakeBackend([draft()])), req).value
    titles = {t.title: t.provenance for m in sk.modules for t in m.topics}
    assert set(titles.values()) <= {"model", "reference"}


def test_kit_items_have_provenance_and_reviewed_keys():
    _, _, kit = kit_with_review()
    for m in kit["modules"]:
        for item in m["questions"] + m["tasks"]:
            assert item["provenance"] in LEVELS
        assert all(q["provenance"] == "model_reviewed" for q in m["questions"])
    kit["modules"][0]["questions"][0]["review"] = "сомнение"
    from app.provenance import stamp_kit
    stamp_kit(kit)
    assert kit["modules"][0]["questions"][0]["provenance"] == "model"


def test_methodist_patch_marks_only_changed_elements(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = to_approve(c)
    sk = copy.deepcopy(p["skeleton"])
    topic = sk["modules"][0]["topics"][0]
    topic["title"] = "Моя тема"
    sk["modules"][0]["topics"][1]["provenance"] = "methodist"  # присланное клиентом не принимается
    r = c.patch(f"/projects/{pid}/skeleton", json=sk).json()["project"]["skeleton"]
    t0, t1 = r["modules"][0]["topics"][:2]
    assert t0["provenance"] == "methodist" and t0["hoursProvenance"] == "code"
    assert t1["provenance"] == "model"
    assert r["goalProvenance"] == "model" and r["outcomes"][0]["provenance"] == "model"
    sk2 = copy.deepcopy(r)
    sk2["modules"][0]["topics"][1]["hours"]["srs"] += 1
    sk2["goal"] = "Новая цель"
    r2 = c.patch(f"/projects/{pid}/skeleton", json=sk2).json()["project"]["skeleton"]
    assert r2["modules"][0]["topics"][1]["hoursProvenance"] == "methodist"
    assert r2["goalProvenance"] == "methodist" and r2["modules"][0]["topics"][0]["provenance"] == "methodist"


def test_report_has_summary_and_to_confirm():
    run, sk, req = run_data()
    r = build_report(run, None)
    s = r["summary"]
    assert s["total"] == len(r["checklist"]) and s["ok"] + s["todo"] + s["warn"] + s["error"] == s["total"]
    kinds = {c["kind"] for c in r["toConfirm"]}
    assert {"requisites", "literature", "sources"} <= kinds
    _, _, kit = kit_with_review()
    kit["modules"][0]["questions"][0]["review"] = "сомнение"
    assert "keys" in {c["kind"] for c in build_report(run, kit)["toConfirm"]}


def test_docx_has_draft_line_and_report_appendix():
    run, sk, req = run_data()
    _, _, kit = kit_with_review()
    report = build_report(run, kit)
    doc = Document(BytesIO(build_docx(sk, req, kit, None, report)))
    texts = [p.text for p in doc.paragraphs]
    assert "Черновик, подготовленный агентом. Требует утверждения методистом." in texts
    assert "Приложение. Отчёт автопроверки" in texts and "Что подтвердить методисту" in texts
    assert any(row.cells[0].text.startswith("1. Часы") for t in doc.tables for row in t.rows)
    assert Skeleton.from_dict(run["skeleton"]) and "Приложение. Отчёт автопроверки" not in [
        p.text for p in Document(BytesIO(build_docx(sk, req))).paragraphs]


def test_patch_marks_new_outcome_and_module_as_methodist(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft(), reply(M1), OK, reply(M2), OK)
    pid, p = to_approve(c)
    sk = copy.deepcopy(p["skeleton"])
    sk["outcomes"].append({"id": "Нв9", "kind": "skill", "text": "Новый навык"})
    sk["modules"].append({"id": "m9", "title": "Модуль 9. Новый модуль", "plannedHours": 0,
                          "topics": [{"id": "t-new", "title": "9.1 Новая тема", "outcomeIds": [],
                                      "hours": {"lec": 0, "pr": 0, "lab": 0, "srs": 0}}]})
    out = c.patch(f"/projects/{pid}/skeleton", json=sk).json()["project"]["skeleton"]
    assert next(o for o in out["outcomes"] if o["id"] == "Нв9")["provenance"] == "methodist"
    new_module = next(m for m in out["modules"] if m["id"] == "m9")
    assert new_module["provenance"] == "methodist" and new_module["topics"][0]["provenance"] == "methodist"
    old = p["skeleton"]["modules"][0]
    assert next(m for m in out["modules"] if m["id"] == old["id"])["provenance"] == old["provenance"]
