import json
from io import BytesIO

from docx import Document

from app.export.docx import build_docx
from app.llm import LLMClient
from app.pipeline.context import build_context
from app.validators.context import check_context
from app.validators.report import build_report
from fakes import FakeBackend
from test_assessment import skeleton

TEXT = ("Программа предназначена для школьников, которые только начинают знакомство с программированием. "
        "Она нужна, чтобы за короткий срок получить первый опыт решения задач и собрать небольшой проект. " * 2).strip()


def context_reply(annotation=TEXT, software=None):
    soft = software if software is not None else [{"name": "Python", "purpose": "Язык для практических заданий"},
                                                  {"name": "Visual Studio Code", "purpose": "Редактор кода"}]
    return json.dumps({"annotation": annotation, "software": soft}, ensure_ascii=False)


def doc_text(data):
    d = Document(BytesIO(data))
    return "\n".join(p.text for p in d.paragraphs) + "\n" + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)


def test_check_context_rules():
    assert check_context(json.loads(context_reply())) == []
    assert check_context({"annotation": "коротко", "software": []})
    assert check_context({"annotation": "x" * 1600, "software": []})
    assert check_context({"annotation": TEXT, "software": [{"name": "", "purpose": "a"}]})
    assert check_context({"annotation": TEXT, "software": [{"name": "n", "purpose": "a"}] * 9})
    assert check_context({"annotation": TEXT + " Иванов И. И.", "software": []})
    english = "This program is designed for school students who want to learn how to write simple programs and build projects. " * 4
    assert check_context({"annotation": english, "software": []})


def test_build_context_ok_and_retry():
    sk, req = skeleton()
    ok = build_context(LLMClient(FakeBackend([context_reply()])), sk, req)
    assert ok["annotation"] == TEXT and ok["software"][0]["name"] == "Python" and ok["provenance"] == "model"
    backend = FakeBackend([context_reply(annotation="Иванов И. И. " + TEXT), context_reply()])
    assert build_context(LLMClient(backend), sk, req)["annotation"] == TEXT and len(backend.calls) == 2
    assert "Иванов" in backend.calls[1]["messages"][1]["content"]


def test_build_context_gives_none_after_two_failures():
    sk, req = skeleton()
    backend = FakeBackend([context_reply(annotation="мало"), context_reply(annotation="мало")])
    assert build_context(LLMClient(backend), sk, req) is None and len(backend.calls) == 2


def kit_for(sk, req):
    from test_literature import kit_with_extras
    return kit_with_extras(sk, req)


def test_docx_dpp_sections_filled():
    sk, req = skeleton()
    req.template, req.form = "dpp_pk", "очно-заочно с применением дистанционных технологий"
    text = doc_text(build_docx(sk, req, kit_for(sk, req), []))
    assert TEXT in text and "Visual Studio Code" in text
    assert "Учебная аудитория" in text and "Для дистанционной части" in text and "Обучение с применением дистанционных технологий" in text
    assert "Доля практических и лабораторных занятий" in text and "Профессиональные компетенции" in text
    assert "Перечень предложен агентом" in text


def test_docx_dop_sections_filled():
    sk, req = skeleton()
    req.template, req.form = "dop", "очно"
    text = doc_text(build_docx(sk, req, kit_for(sk, req), []))
    assert TEXT in text and "Тестовые вопросы с ключами:" in text and "GIFT, Moodle XML и CSV" in text
    assert "Литература и интернет-ресурсы: раздел 3.3." in text and "Для дистанционной части" not in text


def test_docx_without_kit_keeps_placeholders():
    sk, req = skeleton()
    req.template, req.form = "dop", "очно"
    text = doc_text(build_docx(sk, req))
    assert "Учебная аудитория" in text and "ещё не созданы агентом" in text and TEXT not in text
    run = {"skeleton": sk.to_dict(), "request": req.to_dict(), "assumptions": [], "errors": [], "notes": []}
    st = {s["title"][:10]: s["status"] for s in {i["number"]: i for i in build_report(run, None)["checklist"]}[2]["details"]["sections"]}
    assert st["Актуальнос"] == "empty" and st["Учебно-мет"] == "partial" and st["Материальн"] == "filled"


def test_report_has_no_empty_sections_with_full_kit():
    sk, req = skeleton()
    req.template = "dpp_pk"
    kit = kit_for(sk, req)
    run = {"skeleton": sk.to_dict(), "request": req.to_dict(), "assumptions": [], "errors": [], "notes": []}
    secs = {i["number"]: i for i in build_report(run, kit)["checklist"]}[2]["details"]["sections"]
    assert [s["title"] for s in secs if s["status"] == "empty" and s["title"] != "Литература"] == []


def test_unverifiable_claims_are_cut_from_software_purpose():
    sk, req = skeleton()
    soft = [{"name": "Python 3", "purpose": "Среда для запуска кода; доступна для скачивания с официального сайта, полностью на русском языке"},
            {"name": "Replit", "purpose": "Онлайн-редактор без установки ПО, доступна в России, интерфейс на русском языке"},
            {"name": "Бесплатный сервис", "purpose": "бесплатно и доступна в России"},
            {"name": "VS Code", "purpose": "Редактор кода"}]
    ctx = build_context(LLMClient(FakeBackend([context_reply(software=soft)])), sk, req)
    assert ctx["software"] == [{"name": "Python 3", "purpose": "Среда для запуска кода"},
                               {"name": "Replit", "purpose": "Онлайн-редактор без установки ПО"},
                               {"name": "VS Code", "purpose": "Редактор кода"}]


def test_context_skill_forbids_claims_about_language_and_availability():
    from app.skills.loader import load_skill
    body = load_skill("context").body
    assert "языке интерфейса" in body and "доступности" in body
