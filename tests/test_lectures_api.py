from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation

from app.api.app import create_app
from app.llm import LLMClient
from fakes import FakeBackend
from app.models import Skeleton
from app.pipeline.lectures import lecture_topics

from test_assessment import M1, M2, OK, reply
from test_lectures import good_reply
from test_pipeline_steps import draft, intake_reply
from test_projects_api import ANSWERS, started

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def make(tmp_path, *responses):
    backend = FakeBackend(list(responses))
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none", background=False)
    return TestClient(app), backend


def specs(sk, module_id):
    return lecture_topics(Skeleton.from_dict(sk), module_id)


def approved_project(c, backend):
    """Проект до готового комплекта; ответ лекций первого модуля уже стоит в очереди после тестов."""
    pid, _ = started(c)
    p = c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False}).json()
    backend._responses.extend([reply(M1), OK, reply(M2), OK, good_reply(specs(p["skeleton"], "m1"))])
    return pid, c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).json()


def test_kit_builds_first_module_lectures_and_exports(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = approved_project(c, backend)
    assert p["stage"] == "check" and not p["error"]
    assert p["lectures"]["m1"]["status"] == "done" and p["lectures"]["m1"]["ok"] and "m2" not in p["lectures"]
    assert [r["moduleId"] for r in c.get(f"/projects/{pid}/lectures").json()] == ["m1"]

    r = c.get(f"/projects/{pid}/export/pptx?module=m1")
    assert r.status_code == 200 and r.headers["content-type"] == PPTX
    lectures = c.get(f"/projects/{pid}/lectures").json()[0]["lectures"]
    assert len(Presentation(BytesIO(r.content)).slides) == 2 + 2 * len(lectures) + sum(len(l["slides"]) for l in lectures)
    assert c.get(f"/projects/{pid}/export/pptx").status_code == 200
    assert c.get(f"/projects/{pid}/export/pptx?module=m2").status_code == 404

    item = {i["number"]: i for i in p["report"]["fullReport"]["checklist"]}[7]
    assert item["status"] == "warn" and item["details"]["missing"] == ["m2"]

    doc = Document(BytesIO(c.get(f"/projects/{pid}/export/docx").content))
    text = "\n".join(par.text for par in doc.paragraphs)
    assert "План лекций модуля 1" in text
    assert any(t.rows[0].cells[0].text == "Этап" for t in doc.tables)


def test_extra_module_is_created_on_request_and_report_refreshes(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = approved_project(c, backend)
    backend._responses.append(good_reply(specs(p["skeleton"], "m2")))
    again = c.post(f"/projects/{pid}/lectures", json={"moduleId": "m2"}).json()
    assert again["lectures"]["m2"]["status"] == "done" and again["lectures"]["m1"]["status"] == "done"
    item = {i["number"]: i for i in again["report"]["fullReport"]["checklist"]}[7]
    assert item["status"] == "ok" and item["details"]["missing"] == []
    assert again["report"]["sources"] == p["report"]["sources"]
    assert len(c.get(f"/projects/{pid}/lectures").json()) == 2


def test_lecture_failure_does_not_break_the_kit(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False})
    backend._responses.extend([reply(M1), OK, reply(M2), OK])  # ответа на лекции нет
    p = c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).json()
    assert p["stage"] == "check" and not p["error"] and p["report"]
    assert p["lectures"]["m1"]["status"] == "error" and p["lectures"]["m1"]["error"]
    assert c.get(f"/projects/{pid}/export/pptx").status_code == 404
    assert c.get(f"/projects/{pid}/export/docx").status_code == 200


def test_create_lectures_validates_request(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    p = c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False}).json()
    assert c.post(f"/projects/{pid}/lectures", json={"moduleId": "m1"}).status_code == 409  # комплект ещё не готов
    backend._responses.extend([reply(M1), OK, reply(M2), OK, good_reply(specs(p["skeleton"], "m1"))])
    c.post(f"/projects/{pid}/approve", json={"acceptIssues": False})
    assert c.post(f"/projects/{pid}/lectures", json={"moduleId": "нет"}).status_code == 422
    assert c.post(f"/projects/{pid}/lectures", json={"moduleId": "zz"}).status_code == 404
    assert c.post("/projects/zzzzzzzz/lectures", json={"moduleId": "m1"}).status_code == 404
    assert c.get("/projects/zzzzzzzz/lectures").status_code == 404
    assert c.get("/projects/zzzzzzzz/export/pptx").status_code == 404


def test_module_without_lecture_hours_is_refused(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    p = c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False}).json()
    sk = p["skeleton"]
    for m in sk["modules"]:
        for t in m["topics"]:
            t["hours"]["pr"] += t["hours"]["lec"]
            t["hours"]["lec"] = 0
    c.patch(f"/projects/{pid}/skeleton", json=sk)
    backend._responses.extend([reply(M1), OK, reply(M2), OK])
    p = c.post(f"/projects/{pid}/approve", json={"acceptIssues": True}).json()
    assert p["stage"] == "check" and not p.get("lectures")
    assert c.post(f"/projects/{pid}/lectures", json={"moduleId": "m1"}).status_code == 422
    item = {i["number"]: i for i in p["report"]["fullReport"]["checklist"]}[7]
    assert item["status"] == "ok"


def test_run_endpoint_builds_first_module_lectures(tmp_path):
    from app.pipeline.skeleton import build_skeleton
    from app.models import Request

    sk = build_skeleton(LLMClient(FakeBackend([draft()])), Request(topic="Python", volume=16)).value.to_dict()
    c, _ = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK, reply(M2), OK,
                good_reply(specs(sk, "m1")))
    r = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов", "assessment": True, "lectures": True}).json()
    assert r["lectures"]["ok"] and r["lectures"]["moduleId"] == "m1" and r["lectures"]["lectures"]
    assert c.get(f"/projects/{r['projectId']}/export/pptx").status_code == 200
    plain = make(tmp_path / "b", intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                              attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK, reply(M2), OK)[0]
    assert "lectures" not in plain.post("/run", json={"text": "Общеразвивающая программа, 16 часов", "assessment": True}).json()


def test_zip_archive_lists_files_and_missing_parts(tmp_path):
    import zipfile

    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = approved_project(c, backend)
    r = c.get(f"/projects/{pid}/export/zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(BytesIO(r.content))
    names = set(z.namelist())
    assert {"программа.docx", "слайды_m1.pptx", "тесты.gift.txt", "тесты.moodle.xml", "тесты.csv",
            "проект.json", "отчёт_автопроверки.json", "метрики.json", "карта_компетенций.csv", "ПРОЧТИ.txt"} == names
    assert z.testzip() is None
    Document(BytesIO(z.read("программа.docx")))
    readme = z.read("ПРОЧТИ.txt").decode("utf-8")
    assert "слайды .pptx для модулей без лекций" in readme and "Что подтвердить методисту" in readme
    assert c.get("/projects/00000000/export/zip").status_code == 404


def test_zip_archive_without_kit_names_missing_parts(tmp_path):
    import zipfile

    c, _ = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False})
    z = zipfile.ZipFile(BytesIO(c.get(f"/projects/{pid}/export/zip").content))
    assert set(z.namelist()) == {"программа.docx", "проект.json", "отчёт_автопроверки.json", "метрики.json", "карта_компетенций.csv", "ПРОЧТИ.txt"}
    readme = z.read("ПРОЧТИ.txt").decode("utf-8")
    assert "лекции не созданы" in readme and "комплект не создан" in readme
