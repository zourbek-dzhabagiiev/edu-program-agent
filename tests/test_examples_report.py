import json

from app.export.examples_report import build_report, split_results
from app.llm import LLMClient
from fakes import FakeBackend
from app.pipeline.run import run_pipeline

from test_pipeline_steps import draft, intake_reply


def test_report_has_summary_assumptions_and_table():
    client = LLMClient(FakeBackend([intake_reply(audience="студенты"), draft()]))
    res = run_pipeline(client, "Курс по кибербезопасности")
    res["usage"] = {"cost_rub": 0.4}
    res["seconds"] = 5.0
    reqs = [{"id": "04a", "title": "Кибербезопасность", "text": "Курс по кибербезопасности"}]
    md = build_report(reqs, {"04a": res}, "Пока нет комплекта.")
    assert "| 04a |" in md and "72 из 72" in md
    assert "принял по умолчанию" in md and "Пока нет комплекта." in md
    assert "| Модуль / тема |" in md
    assert json.loads(split_results({"04a": res})["04a"])["ok"] is True


def test_report_shows_failed_run():
    md = build_report([{"id": "01", "title": "x", "text": "t"}], {"01": {"error": "timeout", "seconds": 1}}, "-")
    assert "сбой: timeout" in md


def test_report_shows_kit_counts_selfcheck_and_sample_error():
    client = LLMClient(FakeBackend([intake_reply(audience="студенты"), draft()]))
    res = run_pipeline(client, "Курс по DevOps")
    res["usage"] = {"cost_rub": 1.0}
    res["seconds"] = 9.0
    res["assessment"] = {"modules": [{"questions": [{}, {}, {}], "tasks": [{}]}]}
    res["lectures"] = {"lectures": [{"slides": [{}, {}]}]}
    res["report"] = {
        "checklist": [{"number": 1, "title": "Часы сходятся", "status": "ok", "message": "Сумма верна | да"}],
        "requirements": [{"text": "тест на 10 вопросов", "status": "partial", "note": "7 из 10."}],
        "toConfirm": [{"title": "Профстандарт"}],
    }
    res["files"] = {"report.json": 10, "pptx": "лекции не созданы"}
    md = build_report([{"id": "05", "title": "DevOps", "text": "t"}], {"05": res}, "-")
    assert "| 3 | 1 | 2 |" in md
    assert "Отчёт самопроверки по чек-листу кейса" in md and "Сумма верна / да" in md
    assert "частично. 7 из 10." in md and "Профстандарт" in md
    assert "Ошибка образца (запрос 5)" in md and "лекции не созданы" in md


def test_report_shows_checks_passed_from_metrics():
    client = LLMClient(FakeBackend([intake_reply(audience="студенты"), draft()]))
    res = run_pipeline(client, "Курс по DevOps")
    res["usage"] = {"cost_rub": 1.0}
    res["seconds"] = 9.0
    res["metrics"] = {"quality": {"checksOk": 5, "checksTotal": 7}}
    md = build_report([{"id": "05", "title": "DevOps", "text": "t"}], {"05": res}, "-")
    assert "Проверок пройдено" in md and "| 5 из 7 |" in md
