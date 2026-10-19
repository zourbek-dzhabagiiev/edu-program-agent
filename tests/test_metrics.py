from __future__ import annotations

from app.metrics import build_metrics

MIN = 60_000


def step(name, seconds, rub=0.5, calls=2, tin=1000, tout=400):
    return {"step": name, "label": name, "startedAt": 0, "seconds": seconds, "calls": calls,
            "tokensIn": tin, "tokensOut": tout, "rub": rub}


def project(milestones=None, steps=None, edits=None):
    return {"steps": steps if steps is not None else [step("skeleton", 360.0, rub=1.0), step("kit", 360.0, rub=2.0)],
            "milestones": milestones or {}, "edits": edits or [], "skeleton": None}


def test_methodist_time_adds_to_agent_hours():
    ms = {"skeletonReadyAt": 0, "approvedAt": 30 * MIN, "kitReadyAt": 40 * MIN, "checkedAt": 100 * MIN}
    m = build_metrics(project(ms), None)
    assert m["generation"]["seconds"] == 720.0
    assert m["methodist"] == {"skeletonMinutes": 30, "kitMinutes": 60, "edits": m["methodist"]["edits"]}
    eff = m["effect"]
    assert eff["methodistMeasured"] is True
    assert eff["agentHours"] == 1.7
    assert (eff["manualHoursMin"], eff["manualHoursMax"]) == (80, 320)
    assert (eff["savedHoursMin"], eff["savedHoursMax"]) == (78.3, 318.3)
    assert "Оценка, не замер" in eff["basis"]


def test_without_milestones_effect_uses_generation_only():
    m = build_metrics(project(), None)
    assert m["methodist"]["skeletonMinutes"] is None and m["methodist"]["kitMinutes"] is None
    eff = m["effect"]
    assert eff["methodistMeasured"] is False
    assert eff["agentHours"] == 0.2
    assert "ещё не измерено" in eff["basis"]


def test_generation_totals_and_rounding():
    m = build_metrics(project(), None)
    g = m["generation"]
    assert g["rub"] == 3.0 and g["calls"] == 4 and g["tokensIn"] == 2000 and g["tokensOut"] == 800
    assert [s["step"] for s in g["steps"]] == ["skeleton", "kit"]


def test_edits_counted_from_history():
    edits = [{"op": "regenerate"}, {"op": "regenerate"}, {"op": "manual"}, {"op": "revert"}]
    m = build_metrics(project(edits=edits), None)
    e = m["methodist"]["edits"]
    assert (e["regenerated"], e["manual"], e["reverted"]) == (2, 1, 1)


def report(sources=(3, 1), sections=(9, 11)):
    return {
        "summary": {"total": 7, "ok": 5, "todo": 0, "warn": 2, "error": 0},
        "toConfirm": [{"kind": "keys"}, {"kind": "requisites"}],
        "checklist": [
            {"number": 2, "details": {"sections": [{"status": "filled"}] * sections[0] + [{"status": "empty"}] * (sections[1] - sections[0])}},
            {"number": 3, "details": {"topicsPerOutcome": {"Зн1": ["t1"], "Ум1": ["t2"], "Нв1": []},
                                      "outcomesWithoutTopic": ["Нв1"], "assessmentPerOutcome": {"Зн1": 3, "Ум1": 1, "Нв1": 0},
                                      "uncoveredByAssessment": ["Ум1", "Нв1"]}},
            {"number": 4, "details": {"confirmed": sources[0], "unconfirmed": sources[1]}},
        ],
    }


def kit():
    q = lambda p: {"id": "q", "provenance": p}
    return {"modules": [{"questions": [q("model_reviewed"), q("model"), q("methodist")], "quarantined": [q("model"), q("model")]}],
            "summary": {"quarantined": 2}}


def test_quality_from_report_and_kit():
    m = build_metrics(project(), report(), kit())
    q = m["quality"]
    assert (q["checksOk"], q["checksTotal"]) == (5, 7)
    assert (q["outcomesWithTopic"], q["outcomesTotal"], q["outcomesWithEnoughMeans"]) == (2, 3, 1)
    assert (q["keysConfirmed"], q["keysTotal"]) == (2, 3)
    assert q["quarantined"] == 2
    assert (q["sourcesConfirmed"], q["sourcesTotal"]) == (3, 4)
    assert (q["sectionsFilled"], q["sectionsTotal"]) == (9, 11)
    assert q["toConfirm"] == 2


def test_quality_without_report_is_null():
    m = build_metrics(project(), None)
    assert m["quality"]["checksTotal"] is None and m["quality"]["keysTotal"] is None


def test_run_project_has_generation_from_usage_file():
    usage = {"total": {"calls": 3, "prompt_tokens": 3000, "completion_tokens": 900, "cost_rub": 1.25},
             "calls": [{"at": 1000}, {"at": 61000}]}
    m = build_metrics(None, report(), None, usage)
    g = m["generation"]
    assert (g["calls"], g["tokensIn"], g["tokensOut"], g["rub"]) == (3, 3000, 900, 1.25)
    assert g["seconds"] == 60.0 and g["steps"] == []
    assert m["methodist"]["skeletonMinutes"] is None


# --- через API ---

import io
import json
import zipfile

from docx import Document

from test_assessment import M1, M2, OK, reply
from test_lectures import good_reply
from test_lectures_api import approved_project, make as make_lec, specs
from test_pipeline_steps import draft, intake_reply
from test_projects_api import ANSWERS, started


def full_project(tmp_path, monkeypatch, extras=True):
    from app.config import get_settings
    from app.validators import sources

    monkeypatch.setenv("ASSESSMENT_EXTRAS", "1" if extras else "0")
    get_settings.cache_clear()
    monkeypatch.setattr(sources, "http_status", lambda url: 200)
    c, backend = make_lec(tmp_path, intake_reply(audience="школьники"), draft())
    pid, done = approved_project(c, backend)
    assert done["stage"] == "check"
    return c, pid


def test_project_records_steps_and_milestones(tmp_path, monkeypatch):
    c, pid = full_project(tmp_path, monkeypatch)
    p = c.get(f"/projects/{pid}").json()
    names = [s["step"] for s in p["steps"]]
    assert names[:2] == ["intake", "skeleton"] and "kit" in names and "extras" in names and "lectures:m1" in names
    assert all(s["seconds"] >= 0 and s["label"] for s in p["steps"])
    assert abs(sum(s["rub"] for s in p["steps"]) - p["usage"]["rub"]) < 0.01
    ms = p["milestones"]
    assert {"skeletonReadyAt", "approvedAt", "kitReadyAt"} <= set(ms) and "checkedAt" not in ms
    assert ms["skeletonReadyAt"] <= ms["approvedAt"] <= ms["kitReadyAt"]
    assert c.post(f"/projects/{pid}/finish-check").status_code == 200
    assert c.get(f"/projects/{pid}").json()["milestones"]["checkedAt"] >= ms["kitReadyAt"]


def test_metrics_endpoint_json_archive_and_docx(tmp_path, monkeypatch):
    c, pid = full_project(tmp_path, monkeypatch, extras=False)
    c.post(f"/projects/{pid}/finish-check")
    m = c.get(f"/projects/{pid}/metrics").json()
    assert m["generation"]["calls"] > 0 and m["generation"]["steps"]
    assert m["methodist"]["skeletonMinutes"] is not None and m["effect"]["methodistMeasured"] is True
    assert m["quality"]["checksTotal"] and m["quality"]["keysTotal"] is not None
    assert c.get("/projects/00000000/metrics").status_code == 404

    assert c.get(f"/projects/{pid}/export/json").json()["metrics"]["generation"]["calls"] == m["generation"]["calls"]
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/projects/{pid}/export/zip").content))
    assert json.loads(z.read("метрики.json"))["generation"]["calls"] == m["generation"]["calls"]
    text = "\n".join(p.text for p in Document(io.BytesIO(c.get(f"/projects/{pid}/export/docx").content)).paragraphs)
    assert "Черновик создан агентом за" in text and "токенов, модели GigaChat в Cloud.ru" in text


def test_run_endpoint_returns_metrics(tmp_path):
    c, _ = make_lec(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                           attestation="защита проекта", kindHint="general"), draft())
    r = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()
    m = r["metrics"]
    assert m["generation"]["calls"] == 2 and m["generation"]["steps"] == []
    assert m["quality"]["checksTotal"] and m["effect"]["methodistMeasured"] is False
