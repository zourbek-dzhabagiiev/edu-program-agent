import base64
import io
import json
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.config import get_settings
from app.ingest import (Reference, TooLargeReference, UnsupportedReference, digest, extract_text,
                        hours_mismatches, topic_titles)
from app.llm import LLMClient
from fakes import FakeBackend
from app.models import Request
from app.pipeline.intake import parse_request
from app.pipeline.skeleton import build_skeleton

from test_pipeline_steps import draft, intake_reply

FIXTURES = Path(__file__).parent / "fixtures"

MAX_BYTES = get_settings().max_reference_mb * 1024 * 1024


def make_docx(rows, paragraphs=("Образец программы", "Профстандарт 06.015, аудитория: аналитики")):
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            table.cell(i, j).text = str(cell)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


RIGHT = [["Тема", "Часы"], ["Тема 1. Основы", 4], ["Тема 2. Практика", 6], ["Итого", 10]]
WRONG = [["Тема", "Часы"], ["Тема 1. Основы", 4], ["Тема 2. Практика", 6], ["Итого", 12]]


def test_docx_paragraphs_and_tables_are_extracted():
    ref = extract_text("a.docx", make_docx(RIGHT))
    assert ref.kind == "docx" and "Образец программы" in ref.text
    assert "Тема 1. Основы | 4" in ref.text and ref.chars == len(ref.text)
    assert ref.standards == ["06.015"]


def test_pdf_text_is_extracted():
    ref = extract_text("reference.pdf", (FIXTURES / "reference.pdf").read_bytes())
    assert ref.kind == "pdf" and ref.pages == 1 and "16 hours" in ref.text and not ref.warnings


def test_txt_falls_back_to_cp1251():
    assert extract_text("a.txt", "Тема: сети".encode("cp1251")).text == "Тема: сети"
    assert extract_text("a.md", "# Тема".encode("utf-8")).kind == "md"


def test_unsupported_and_oversized_files_are_rejected():
    with pytest.raises(UnsupportedReference) as e:
        extract_text("virus.exe", b"MZ")
    assert e.value.status == 415
    with pytest.raises(UnsupportedReference) as e:
        extract_text("old.doc", b"x")
    assert ".docx" in e.value.message
    with pytest.raises(TooLargeReference) as e:
        extract_text("big.txt", b"a" * (MAX_BYTES + 1))
    assert e.value.status == 413
    with pytest.raises(UnsupportedReference):
        extract_text("broken.docx", b"not a zip")


def test_digest_respects_limit_and_keeps_keyword_lines():
    lines = ["Вступление"] + [f"Обычная строка {i}" for i in range(400)] + ["В программе 72 часа аттестации"]
    ref = Reference(name="a.txt", kind="txt", text="\n".join(lines))
    out = digest([ref], limit=500)
    assert len(out) <= 500 and "Вступление" in out
    big = digest([ref], limit=6000)
    assert "72 часа аттестации" in big and "Обычная строка 200" not in big


def test_hours_mismatches_found_and_silent_when_right():
    wrong = extract_text("a.docx", make_docx(WRONG))
    found = hours_mismatches(wrong)
    assert len(found) == 1 and "сумма тем 10 ≠ итог 12" in found[0] and "a.docx" in found[0]
    assert hours_mismatches(extract_text("b.docx", make_docx(RIGHT))) == []
    assert hours_mismatches(Reference(name="c.txt", kind="txt", text="просто текст | без чисел")) == []


def test_module_rows_are_checked_against_their_topics():
    rows = [["Раздел", "Часы"], ["Модуль 1", 8], ["Тема 1.1", 3], ["Тема 1.2", 4], ["Модуль 2", 4], ["Тема 2.1", 4], ["Итого", 12]]
    found = hours_mismatches(extract_text("m.docx", make_docx(rows)))
    assert len(found) == 1 and "сумма тем 7 ≠ итог 8" in found[0]


def test_topic_titles_have_no_hours_or_numbers():
    ref = extract_text("a.docx", make_docx(RIGHT))
    assert topic_titles([ref]) == ["Основы", "Практика"]


def test_intake_sends_digest_and_marks_reference_params():
    backend = FakeBackend([intake_reply(volume=16, audience="аналитики", fromReference=["audience", "volume", "form"])])
    ref = extract_text("a.docx", make_docx(RIGHT))
    req = parse_request(LLMClient(backend), "Нужна программа по Python", [ref])
    user = backend.calls[0]["messages"][1]["content"]
    assert "Материалы методиста (выжимка)" in user and "Тема 1. Основы" in user
    assert req.param_sources == {"audience": "reference", "volume": "reference"}  # form пуст: не помечается
    assert req.reference_topics == ["Основы", "Практика"]


def test_intake_without_references_is_unchanged():
    backend = FakeBackend([intake_reply(volume=16)])
    req = parse_request(LLMClient(backend), "Нужна программа")
    assert backend.calls[0]["messages"][1]["content"] == "Нужна программа" and req.param_sources == {}


def test_skeleton_ignores_hours_from_reference():
    req = Request(topic="Python", volume=16, reference_topics=["Основы"])
    backend = FakeBackend([draft()])
    res = build_skeleton(LLMClient(backend), req)
    assert "Основы" in backend.calls[0]["messages"][1]["content"]
    assert sum(t.hours.total for m in res.value.modules for t in m.topics) + res.value.attestation.hours == 16


def make_client(tmp_path, *responses):
    backend = FakeBackend(list(responses))
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none", background=False)
    return TestClient(app), backend


def test_post_projects_multipart_keeps_prints_not_the_file(tmp_path):
    c, backend = make_client(tmp_path, intake_reply(volume=16, fromReference=["volume"]))
    files = [("files", ("образец.docx", make_docx(WRONG), "application/octet-stream"))]
    p = c.post("/projects", data={"text": "Нужна программа по Python"}, files=files).json()
    assert p["stage"] == "clarify" and p["references"][0]["name"] == "образец.docx"
    assert p["references"][0]["mismatches"] and "text" not in p["references"][0]
    assert p["paramSources"] == {"volume": "образец.docx"}
    folder = tmp_path / "projects" / p["id"]
    assert not (folder / "references" / "1.txt").exists() and (folder / "references" / "1.fp.json").is_file()
    assert json.loads((folder / "references.json").read_text(encoding="utf-8"))[0]["name"] == "образец.docx"
    assert not list(folder.rglob("*.docx"))
    assert "Материалы методиста" in backend.calls[0]["messages"][1]["content"]


def test_post_projects_limits_and_formats(tmp_path):
    c, _ = make_client(tmp_path)
    r = c.post("/projects", data={"text": "x"}, files=[("files", ("a.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 415 and "формат" in r.json()["message"]
    six = [("files", (f"{i}.txt", b"abc", "text/plain")) for i in range(6)]
    assert c.post("/projects", data={"text": "x"}, files=six).status_code == 413
    big = [("files", ("big.txt", b"a" * (MAX_BYTES + 1), "text/plain"))]
    assert c.post("/projects", data={"text": "x"}, files=big).status_code == 413


def test_max_reference_files_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_REFERENCE_FILES", "1")
    get_settings.cache_clear()
    c, _ = make_client(tmp_path)
    two = [("files", (f"{i}.txt", b"abc", "text/plain")) for i in range(2)]
    assert c.post("/projects", data={"text": "x"}, files=two).status_code == 413


def test_post_projects_json_accepts_text_references_and_old_names(tmp_path):
    c, backend = make_client(tmp_path, intake_reply(), intake_reply())
    p = c.post("/projects", json={"text": "Нужна программа", "references": [{"name": "заметки.txt", "text": "Тема 1. Сети"}, "старый.docx"]}).json()
    assert [r["name"] for r in p["references"]] == ["заметки.txt", "старый.docx"]
    assert p["references"][1]["warnings"]
    assert "Тема 1. Сети" in backend.calls[0]["messages"][1]["content"]


def test_run_accepts_references(tmp_path):
    c, backend = make_client(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                                    attestation="зачёт", kindHint="general"), draft())
    body = {"text": "Python для школьников", "references": [{"name": "a.docx", "contentBase64": base64.b64encode(make_docx(WRONG)).decode()}]}
    out = c.post("/run", json=body).json()
    assert out["references"][0]["name"] == "a.docx" and out["references"][0]["mismatches"]
    assert "Материалы методиста" in backend.calls[0]["messages"][1]["content"]
    assert out["checks"]["totals"]["sum"] == 16
    bad = c.post("/run", json={"text": "x", "references": [{"name": "a.docx", "contentBase64": "***"}]})
    assert bad.status_code == 415


def test_report_lists_references_and_unconfirmed_standards(tmp_path):
    c, _ = make_client(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                              attestation="зачёт", kindHint="professional"), draft())
    body = {"text": "Повышение квалификации по Python", "references": [{"name": "a.docx", "contentBase64": base64.b64encode(make_docx(WRONG)).decode()}]}
    pid = c.post("/run", json=body).json()["projectId"]
    report = c.get(f"/projects/{pid}/report").json()
    item = next(i for i in report["checklist"] if i["number"] == 8)
    assert item["status"] == "warn" and "не перенесены" in item["message"] and item["details"]["mismatches"]
    sources = next(i for i in report["checklist"] if i["number"] == 4)["details"]["items"]
    assert any("06.015" in s["title"] and s["status"] == "unconfirmed" and s["origin"] == "reference" for s in sources)


def test_attestation_row_is_not_a_topic_of_the_last_module():
    rows = [["Раздел", "Часы"], ["Модуль 1", 8], ["Тема 1.1", 3], ["Тема 1.2", 5], ["Итоговая аттестация", 2], ["Итого", 10]]
    assert hours_mismatches(extract_text("ok.docx", make_docx(rows))) == []
    rows[-1][1] = 12
    found = hours_mismatches(extract_text("bad.docx", make_docx(rows)))
    assert len(found) == 1 and "сумма тем 10 ≠ итог 12" in found[0]


def test_params_written_in_the_request_are_not_marked_as_from_file():
    backend = FakeBackend([intake_reply(volume=72, attestation="защита проекта", audience="аналитики",
                                        fromReference=["volume", "attestation", "audience"])])
    ref = extract_text("a.docx", make_docx(RIGHT))
    req = parse_request(LLMClient(backend), "Программа на 72 часа, итог — защита проекта", [ref])
    assert req.param_sources == {"audience": "reference"}
