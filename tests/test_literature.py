import json
import socket

import pytest

from app.config import get_settings
from app.export.docx import build_docx
from app.llm import LLMClient
from fakes import FakeBackend
from app.pipeline.literature import build_literature
from app.pipeline.workprogram import assemble_module, build_workprograms
from app.validators import sources
from app.validators.report import build_report
from app.validators.sources import check_literature, check_url, verify_links
from app.validators.workprogram import check_summaries

from docx import Document
from io import BytesIO
from test_assessment import M1, M2, OK, reply, skeleton
from test_lectures import good_reply as lectures_reply
from test_projects_api import ANSWERS, make, started
from test_pipeline_steps import draft, intake_reply
from app.pipeline.lectures import lecture_topics


def lit_reply(web=None, books=None):
    return json.dumps({"web": web if web is not None else [{"title": "Документация Python", "url": "https://docs.python.org/3/"},
                                                            {"title": "Устаревшая страница", "url": "https://example.org/missing"}],
                       "books": books if books is not None else [{"author": "Лутц М.", "title": "Изучаем Python", "year": "2020", "publisher": "Диалектика"}]},
                      ensure_ascii=False)


def fetch_by_url(url, timeout):
    if "missing" in url:
        return 404
    if "slow" in url:
        raise socket.timeout()
    return 200


def test_check_url_statuses():
    assert check_url("https://a.org/x", lambda u, t: 200, "01.01.2027")["status"] == "confirmed"
    assert check_url("https://a.org/x", lambda u, t: 302, "01.01.2027")["status"] == "confirmed"
    r404 = check_url("https://a.org/x", lambda u, t: 404, "01.01.2027")
    assert r404["status"] == "unconfirmed" and "404" in r404["note"]

    def boom(u, t):
        raise socket.timeout()

    assert check_url("https://a.org/x", boom, "01.01.2027")["status"] == "unconfirmed"
    ok = check_url("https://a.org/x", lambda u, t: 200, "01.01.2027")
    assert "01.01.2027" in ok["note"] and ok["checkedAt"] == "01.01.2027"


@pytest.mark.parametrize("url", ["http://127.0.0.1/admin", "http://localhost:8000/", "ftp://example.org/x", "http://10.0.0.5/"])
def test_real_fetch_refuses_internal_and_non_http_addresses(url):
    r = check_url(url)
    assert r["status"] == "unconfirmed"


def test_verify_links_checks_at_most_fifteen():
    web = [{"title": f"s{i}", "url": f"https://a.org/{i}"} for i in range(20)]
    calls = []

    def fetch(u, t):
        calls.append(u)
        return 200

    out = verify_links(web, fetch)
    assert len(calls) == 15 and len(out) == 20
    assert [w["status"] for w in out].count("confirmed") == 15 and out[19]["status"] == "unconfirmed"


def test_check_literature_rules():
    assert check_literature(json.loads(lit_reply())) == []
    assert check_literature({"web": [{"title": "a", "url": "ftp://x"}], "books": []})
    assert check_literature({"web": [{"title": "a", "url": "https://x.org"}] * 2, "books": []})
    assert check_literature({"web": [{"title": str(i), "url": f"https://x.org/{i}"} for i in range(11)], "books": []})
    assert check_literature({"web": [], "books": [{"title": "Книга"}]})


def test_build_literature_marks_links_by_code_and_books_always_unconfirmed():
    sk, req = skeleton()
    res = build_literature(LLMClient(FakeBackend([lit_reply()])), sk, req, fetch=fetch_by_url, today="01.01.2027")
    status = {w["url"]: w["status"] for w in res["web"]}
    assert status == {"https://docs.python.org/3/": "confirmed", "https://example.org/missing": "unconfirmed"}
    assert res["confirmed"] == 1 and res["ok"]
    assert [b["status"] for b in res["books"]] == ["unconfirmed"] and "наличие издания" in res["books"][0]["note"]


def test_build_literature_retries_bad_structure():
    sk, req = skeleton()
    bad = lit_reply(web=[{"title": "x", "url": "не ссылка"}])
    backend = FakeBackend([bad, lit_reply()])
    res = build_literature(LLMClient(backend), sk, req, fetch=fetch_by_url)
    assert res["ok"] and len(backend.calls) == 2 and "http" in backend.calls[1]["messages"][1]["content"]


def summaries_reply(ids, text="Тема рассказывает о приёмах работы. Слушатели выполняют упражнения."):
    return json.dumps({"topics": [{"topicId": t, "summary": text} for t in ids]}, ensure_ascii=False)


def test_check_summaries():
    assert check_summaries(json.loads(summaries_reply(["t1"])), ["t1"]) == []
    assert check_summaries(json.loads(summaries_reply(["t1"])), ["t1", "t2"]) == ["Тема t2: нет краткого содержания"]
    assert check_summaries(json.loads(summaries_reply(["t1"], "я" * 701)), ["t1"])


def test_workprograms_one_call_per_module_and_code_assembles_the_rest():
    sk, req = skeleton()
    replies = [summaries_reply([t.id for t in m.topics]) for m in sk.modules]
    backend = FakeBackend(replies)
    kit = {"modules": [{"moduleId": m.id, "questions": [{}, {}], "tasks": [{"id": f"{m.id}-z1", "title": "Задание"}]} for m in sk.modules]}
    wp = build_workprograms(LLMClient(backend), sk, req, kit, [])
    assert wp["ok"] and len(backend.calls) == len(sk.modules)
    m1 = wp["modules"][0]
    assert m1["hours"]["total"] == sum(t.hours.total for t in sk.modules[0].topics)
    assert m1["assessment"] == {"questions": 2, "tasks": [{"id": "m1-z1", "title": "Задание"}]}
    assert all(t["summary"] for t in m1["topics"]) and m1["outcomes"] and m1["goal"]


def test_workprogram_failure_keeps_module_with_error():
    sk, req = skeleton()
    bad = json.dumps({"topics": []})
    wp = build_workprograms(LLMClient(FakeBackend([bad] * 3 + [summaries_reply([t.id for t in sk.modules[1].topics])])), sk, req, None, [])
    assert not wp["ok"] and wp["modules"][0]["errors"] and not wp["modules"][1]["errors"]
    assert wp["modules"][0]["topics"][0]["summary"] == ""


def kit_with_extras(sk, req):
    from app.pipeline.assessment import build_assessment

    kit = build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)
    wp = build_workprograms(LLMClient(FakeBackend([summaries_reply([t.id for t in m.topics]) for m in sk.modules])), sk, req, kit, [])
    kit["workprograms"] = wp
    kit["literature"] = build_literature(LLMClient(FakeBackend([lit_reply()])), sk, req, fetch=fetch_by_url, today="01.01.2027")
    from test_context import context_reply
    from app.pipeline.context import build_context

    kit["context"] = build_context(LLMClient(FakeBackend([context_reply()])), sk, req)
    return kit


def doc_text(data):
    d = Document(BytesIO(data))
    return "\n".join(p.text for p in d.paragraphs) + "\n" + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)


def test_docx_has_work_programs_and_literature():
    sk, req = skeleton()
    kit = kit_with_extras(sk, req)
    text = doc_text(build_docx(sk, req, kit, []))
    assert "Рабочая программа модуля 1" in text and "Тема рассказывает о приёмах работы" in text
    assert "https://docs.python.org/3/" in text and "Подтверждён: ссылка открывается (01.01.2027)" in text
    assert "Не подтверждён: сервер ответил кодом 404" in text
    assert "Лутц М., Изучаем Python, 2020, Диалектика. не подтверждён" in text


def test_docx_without_literature_keeps_empty_marker():
    sk, req = skeleton()
    assert "Источники не подобраны агентом" in doc_text(build_docx(sk, req, None, []))


def test_report_counts_confirmed_and_unconfirmed_sources():
    sk, req = skeleton()
    kit = kit_with_extras(sk, req)
    run = {"skeleton": sk.to_dict(), "request": req.to_dict(), "assumptions": [], "errors": [], "notes": []}
    item = {i["number"]: i for i in build_report(run, kit)["checklist"]}[4]
    d = item["details"]
    assert d["confirmed"] == 3 and d["unconfirmed"] == len(d["items"]) - 3  # две сверенные нормы шаблона и одна открывшаяся ссылка
    assert {i["kind"] for i in d["items"]} >= {"web", "book"} and "открываются при проверке: 1" in item["message"]
    sections = {s["title"][:12]: s["status"] for s in {i["number"]: i for i in build_report(run, kit)["checklist"]}[2]["details"]["sections"]}
    assert any(v == "partial" for k, v in sections.items() if "Учебно-метод" in k or "Литература" in k)


def test_kit_stage_builds_extras_and_survives_their_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSESSMENT_EXTRAS", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(sources, "http_status", fetch_by_url)
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    p = c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False}).json()
    sk = p["skeleton"]
    from app.models import Skeleton

    skm = Skeleton.from_dict(sk)
    ids = [[t.id for t in m.topics] for m in skm.modules]
    backend._responses.extend([reply(M1), OK, reply(M2), OK, lectures_reply(lecture_topics(skm, "m1")),
                               summaries_reply(ids[0]), summaries_reply(ids[1]), lit_reply(),
                               __import__('test_context').context_reply()])
    done = c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).json()
    assert done["stage"] == "check" and not done["error"]
    srcs = done["report"]["sources"]
    assert any(s["status"] == "confirmed" for s in srcs) and not any(s["id"] == "src-lit" for s in srcs)
    kit = c.get(f"/projects/{pid}/kit").json()
    assert kit["workprograms"]["ok"] and kit["literature"]["confirmed"] == 1
    assert c.get(f"/projects/{pid}/export/docx").status_code == 200


def test_kit_stage_without_extras_replies_still_completes(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSESSMENT_EXTRAS", "1")
    get_settings.cache_clear()
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False})
    backend._responses.extend([reply(M1), OK, reply(M2), OK])  # дальше ответов нет: лекции, программы и литература падают
    p = c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).json()
    assert p["stage"] == "check" and not p["error"]
    assert any(s["id"] == "src-lit" for s in p["report"]["sources"])
