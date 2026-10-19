import json
from io import BytesIO

from docx import Document

from app.export.docx import build_docx
from app.export.lms import to_csv, to_gift, to_moodle_xml
from app.llm import LLMClient
from app.llm.backends import RawResponse
from app.models import Request
from app.pipeline.assessment import build_assessment
from app.pipeline.extras import build_final_test, calendar_rows, final_test_size, requirement_status
from app.validators.report import build_report

from test_assessment import M1, M2, OK, reply, skeleton


def req_with(*texts, attestation=""):
    return Request(topic="Python", volume=16, extra_requirements=list(texts), attestation=attestation)


def test_final_test_size_is_read_from_the_request():
    assert final_test_size(req_with("итоговый тест на 10 вопросов")) == 10
    assert final_test_size(req_with("Тест из 15 вопросов в конце")) == 15
    assert final_test_size(req_with("слайды для первых занятий")) is None
    assert final_test_size(req_with(attestation="тест на 20 вопросов")) == 20


class ByPrompt:
    """Потокобезопасная подставная модель: отвечает по содержимому запроса, а не по очереди."""

    def __init__(self, att=None):
        self.att = att

    def __call__(self, model, messages, max_tokens, temperature, json_mode):
        system, user = messages[0]["content"], messages[-1]["content"]
        if system.startswith("Ты рецензент"):
            text = OK
        elif system.startswith("Ты методист-разработчик образовательных программ. Составь критерии"):
            text = self.att
        else:
            text = reply(M1 if "Модуль 1" in user else M2)
        return RawResponse(text=text, prompt_tokens=10, completion_tokens=10)


def test_modules_run_in_parallel_and_keep_their_order(monkeypatch):
    monkeypatch.setenv("ASSESSMENT_WORKERS", "3")
    sk, req = skeleton()
    kit = build_assessment(LLMClient(ByPrompt()), sk, req)
    assert [m["moduleId"] for m in kit["modules"]] == ["m1", "m2"] and kit["ok"]
    assert kit["modules"][0]["questions"][0]["outcomeId"] == "Зн1" and kit["modules"][1]["questions"][0]["outcomeId"] == "Ум1"


ATT = json.dumps({"criteria": [{"text": "Проект запускается и решает заявленную задачу", "weight": 3, "outcomeIds": ["Зн1", "Ум1"]},
                               {"text": "Автор объясняет принятые решения", "weight": 1, "outcomeIds": ["Зн1"]},
                               {"text": "Код оформлен и содержит комментарии", "weight": 1, "outcomeIds": ["Ум1"]}]}, ensure_ascii=False)


def test_attestation_criteria_and_final_test_are_built(monkeypatch):
    monkeypatch.setenv("ASSESSMENT_ATTESTATION", "1")
    sk, req = skeleton()
    req.extra_requirements = ["итоговый тест на 3 вопроса", "слайды для первых двух занятий"]
    kit = build_assessment(LLMClient(ByPrompt(ATT)), sk, req)
    crit = kit["attestation"]["criteria"]
    assert sum(c["points"] for c in crit) == 100 and crit[0]["points"] == 60
    ft = kit["finalTest"]
    assert ft["size"] == 3 and ft["shortage"] == 0 and len(set(ft["questionIds"])) == 3
    assert kit["summary"]["attestationCriteria"] and kit["summary"]["finalTest"]["size"] == 3


def test_attestation_failure_is_not_fatal(monkeypatch):
    monkeypatch.setenv("ASSESSMENT_ATTESTATION", "1")
    sk, req = skeleton()
    kit = build_assessment(LLMClient(ByPrompt("не json")), sk, req)
    assert kit["attestation"] is None and kit["ok"]


def test_final_test_skips_doubtful_questions_and_reports_shortage():
    modules = [{"questions": [{"id": "a", "outcomeId": "Зн1", "difficulty": "basic"},
                              {"id": "b", "outcomeId": "Зн1", "difficulty": "medium", "review": "сомнение"}]}]
    ft = build_final_test(modules, 5, ["Зн1"])
    assert ft["questionIds"] == ["a"] and ft["shortage"] == 4


def test_requirement_status_is_honest():
    req = req_with("итоговый тест на 10 вопросов", "слайды для первых двух занятий", "использовать только сервисы РФ")
    st = {r["text"]: r["status"] for r in requirement_status(req, None)}
    assert st["итоговый тест на 10 вопросов"] == "todo" and st["слайды для первых двух занятий"] == "todo"
    assert st["использовать только сервисы РФ"] == "manual"
    kit = {"finalTest": {"requested": 10, "size": 7, "shortage": 3, "questionIds": []}}
    assert requirement_status(req, kit)[0]["status"] == "partial"


def test_calendar_rows_accumulate_hours_up_to_the_requested_volume():
    sk, req = skeleton()
    rows = calendar_rows(sk)
    assert rows[-1]["cumulative"] == req.volume and rows[-1]["module"] == "Итоговая аттестация"
    assert [r["cumulative"] for r in rows] == sorted(r["cumulative"] for r in rows)


def test_docx_and_lms_contain_the_new_parts(monkeypatch):
    monkeypatch.setenv("ASSESSMENT_ATTESTATION", "1")
    sk, req = skeleton()
    req.extra_requirements = ["итоговый тест на 3 вопроса", "слайды для первых двух занятий"]
    kit = build_assessment(LLMClient(ByPrompt(ATT)), sk, req)
    doc = Document(BytesIO(build_docx(sk, req, kit)))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Критерии итоговой аттестации" in text and "Итоговый тест (3 вопросов)" in text
    assert "Слайды создаются вместе с комплектом" in text and "Недели и даты занятий задаёт методист" in text
    cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
    assert "Нарастающим итогом" in cells
    assert "$CATEGORY: Итоговый тест" in to_gift(kit, {})
    assert 'Итоговый тест' in to_moodle_xml(kit, {})
    assert to_csv(kit, {}).count("Итоговый тест") == 3


def test_report_lists_requirements_and_marks_calendar_partial():
    sk, req = skeleton()
    req.extra_requirements = ["слайды для первых двух занятий"]
    run = {"skeleton": sk.to_dict(), "request": req.to_dict(), "assumptions": [], "errors": [], "notes": []}
    r = build_report(run, None)
    assert r["requirements"][0]["status"] == "todo"
    sections = {s["title"]: s["status"] for s in r["checklist"][1]["details"]["sections"]}
    assert sections["Календарный учебный график"] == "partial"


def test_literature_requirement_follows_the_kit():
    req = req_with("список литературы")
    assert requirement_status(req, {})[0]["status"] == "todo"
    kit = {"literature": {"web": [{"title": "Док", "url": "https://x", "status": "confirmed"}], "books": []}}
    assert requirement_status(req, kit)[0]["status"] == "done"


def test_plan_table_has_zeros_and_column_sums_in_attestation_and_total_rows():
    from app.export.docx.tables import plan_rows as _plan_rows

    sk, _ = skeleton()
    rows = _plan_rows(sk, False)
    assert rows[-2][2:6] == ["0", "0", "0", "0"]
    topics = [t.hours for m in sk.modules for t in m.topics]
    assert rows[-1][2:6] == [str(int(sum(getattr(h, k) for h in topics))) for k in ("lec", "pr", "lab", "srs")]
