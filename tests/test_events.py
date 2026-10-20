import time

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.llm import LLMClient
from fakes import FakeBackend

from test_assessment import M1, M2, OK, reply, skeleton
from test_pipeline_steps import draft, intake_reply
from test_projects_api import make, started, to_approve
from app.pipeline.assessment import build_assessment


def test_version_grows_with_every_update(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, first = started(c)
    assert first["version"] >= 1
    after = c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": {}, "skip": True}).json()
    assert after["version"] > first["version"]


def test_events_send_project_and_close(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = to_approve(c)
    started_at = time.monotonic()
    with c.stream("GET", f"/projects/{pid}/events?maxSeconds=1") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["cache-control"] == "no-cache"
        body = "".join(r.iter_text())
    assert time.monotonic() - started_at < 4
    assert body.startswith("event: project\ndata: ")
    assert f'"id": "{pid}"' in body.split("\n")[1]


def test_events_of_foreign_project_is_404(tmp_path):
    app = create_app(tmp_path, lambda usage: LLMClient(FakeBackend([intake_reply(audience="школьники")]), usage),
                     static_dir=tmp_path / "none", background=False)
    a, b = TestClient(app), TestClient(app)
    pid = a.post("/projects", json={"text": "Нужна программа по Python для школьников", "references": []}).json()["id"]
    assert b.get(f"/projects/{pid}/events?maxSeconds=1").status_code == 404


def test_build_assessment_reports_progress_per_module():
    sk, req = skeleton()
    seen = []
    build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req, on_progress=lambda d, t: seen.append((d, t)))
    assert len(seen) == len(sk.modules) and seen[-1] == (len(sk.modules), len(sk.modules))


def test_progress_is_cleared_after_kit(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft(), reply(M1), OK, reply(M2), OK)
    pid, _ = to_approve(c)
    approved = c.post(f"/projects/{pid}/approve", json={"acceptIssues": True}).json()
    assert approved["stage"] == "check" and approved["progress"] is None
