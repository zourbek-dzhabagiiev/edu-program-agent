import json

from app.export.examples_report import build_report, split_results
from app.llm import FakeBackend, LLMClient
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
