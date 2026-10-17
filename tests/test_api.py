import json

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.llm import FakeBackend, LLMClient

from test_pipeline_steps import draft, intake_reply


def make(tmp_path, *responses, static=None):
    backend = FakeBackend(list(responses))
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=static or tmp_path / "none")
    return TestClient(app), backend


def test_run_full_request(tmp_path):
    c, _ = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft())
    r = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] and body["assumptions"] == []
    assert body["checks"]["totals"]["sum"] == 16 and body["usage"]["calls"] == 2
    folder = tmp_path / "projects" / body["projectId"]
    assert all((folder / n).exists() for n in ("request.json", "skeleton.json", "run.json", "usage.json"))


def test_run_closes_questions_with_defaults_and_reports_them(tmp_path):
    c, _ = make(tmp_path, intake_reply(audience="студенты колледжа"), draft())
    body = c.post("/run", json={"text": "Курс по кибербезопасности, примерно месяц"}).json()
    fields = [a["field"] for a in body["assumptions"]]
    assert fields == ["template", "volume", "entryLevel", "attestation", "form"]
    assert body["request"]["volume"] == 72 and body["checks"]["totals"]["sum"] == 72


def test_run_uses_given_answers(tmp_path):
    c, _ = make(tmp_path, intake_reply(), draft())
    body = c.post("/run", json={"text": "Курс по кибербезопасности", "answers": {"volume": "24", "template": "общеразвивающая"}}).json()
    assert body["request"]["volume"] == 24 and body["request"]["template"] == "dop"
    assert "volume" not in [a["field"] for a in body["assumptions"]]


def test_empty_text_rejected(tmp_path):
    c, _ = make(tmp_path)
    assert c.post("/run", json={"text": "  "}).status_code == 422


def test_serves_frontend_when_built(tmp_path):
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<h1>ok</h1>", encoding="utf-8")
    c, _ = make(tmp_path, static=tmp_path / "dist")
    assert "ok" in c.get("/").text and c.get("/health").json() == {"status": "ok"}
