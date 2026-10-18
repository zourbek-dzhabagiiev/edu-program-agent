import json

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.llm import LLMClient
from fakes import FakeBackend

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


def test_export_docx(tmp_path):
    from io import BytesIO

    from docx import Document

    c, _ = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft())
    pid = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()["projectId"]
    r = c.get(f"/projects/{pid}/export/docx")
    assert r.status_code == 200
    doc = Document(BytesIO(r.content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Учебно-тематический план" in text and "Черновик" in text
    assert len(doc.tables) >= 2
    assert c.get("/projects/zzzzzzzz/export/docx").status_code == 404
    assert c.get("/projects/..%2F..%2Fx/export/docx").status_code == 404


def test_assessment_endpoint(tmp_path):
    from test_assessment import M1, M2, OK, reply

    c, _ = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK, reply(M2), OK)
    pid = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()["projectId"]
    r = c.post(f"/projects/{pid}/assessment")
    assert r.status_code == 200 and r.json()["ok"]
    assert (tmp_path / "projects" / pid / "assessment.json").exists()
    assert c.post("/projects/zzzzzzzz/assessment").status_code == 404


def test_export_tests_formats(tmp_path):
    from test_assessment import M1, M2, OK, reply

    c, _ = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK, reply(M2), OK)
    pid = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()["projectId"]
    assert c.get(f"/projects/{pid}/export/gift").status_code == 404
    c.post(f"/projects/{pid}/assessment")
    for fmt, marker in (("gift", "$CATEGORY"), ("moodle-xml", "<quiz>"), ("csv", "module,id")):
        r = c.get(f"/projects/{pid}/export/{fmt}")
        assert r.status_code == 200 and marker in r.content.decode("utf-8-sig")
    assert c.get(f"/projects/{pid}/export/docx").status_code == 200
    assert c.get(f"/projects/{pid}/export/pdf").status_code == 404


def test_docx_includes_assessment_when_present(tmp_path):
    from io import BytesIO

    from docx import Document
    from test_assessment import M1, M2, OK, reply

    c, _ = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK, reply(M2), OK)
    pid = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()["projectId"]

    def text():
        d = Document(BytesIO(c.get(f"/projects/{pid}/export/docx").content))
        return "\n".join(p.text for p in d.paragraphs), d

    assert "Приложение. Оценочные материалы" not in text()[0]
    c.post(f"/projects/{pid}/assessment")
    t, d = text()
    assert "Приложение. Оценочные материалы" in t and "Ключ: " in t and "Задание m1-z1" in t
    assert any(row.cells[0].text == "Итого" and row.cells[1].text == "100" for tb in d.tables for row in tb.rows)


def test_run_with_assessment_flag_and_json_export(tmp_path):
    from test_assessment import M1, M2, OK, reply

    c, _ = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK, reply(M2), OK)
    body = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов", "assessment": True}).json()
    assert body["assessment"]["ok"] and body["assessment"]["summary"]["questions"] == 4
    exported = c.get(f"/projects/{body['projectId']}/export/json").json()
    assert exported["assessment"]["summary"]["tasks"] == 2 and exported["run"]["skeleton"]
    assert c.get("/projects/zzzzzzzz/export/json").status_code == 404


def test_assessment_rejects_parallel_start_and_keeps_partial_on_budget(tmp_path):
    from app.llm.errors import BudgetExceeded
    from test_assessment import M1, OK, reply

    class Broke(FakeBackend):
        def __call__(self, model, messages, max_tokens, temperature, json_mode):
            if "Модуль 2" in messages[-1]["content"]:
                raise BudgetExceeded("лимит")
            return super().__call__(model, messages, max_tokens, temperature, json_mode)

    backend = Broke([intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                  attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK])
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none")
    c = TestClient(app)
    pid = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()["projectId"]
    r = c.post(f"/projects/{pid}/assessment")
    assert r.status_code == 200 and r.json()["budgetExceeded"] and r.json()["modules"][0]["questions"]
    assert (tmp_path / "projects" / pid / "assessment.json").exists()
