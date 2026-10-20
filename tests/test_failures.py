import json
import logging
import os
import threading

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.llm import LLMClient
from app.llm.errors import GatewayError
from app.llm.usage import DailyBudget, UsageRecord, UsageTracker
from app.logs import install_thread_hook
from app.pipeline.assessment import build_assessment
from app.validators.report import build_report
from fakes import FakeBackend

from test_assessment import M1, M2, OK, reply
from test_pipeline_steps import intake_reply
from test_report import by_number, run_data

TEXT = "Нужна программа по Python для школьников"


def make(tmp_path, *responses, background=False):
    backend = FakeBackend(list(responses) or [intake_reply(audience="школьники") for _ in range(10)])
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none", background=background)
    return app, TestClient(app)


def test_watchdog_pass_counts_and_logs_errors(tmp_path, caplog):
    app, _ = make(tmp_path)
    service = app.state.service

    def boom():
        raise RuntimeError("сбой обхода")

    service.sweep = boom
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        service._watchdog_once(1)
    assert service.watchdog_errors == 1 and "Сторож шагов" in caplog.text


def test_thread_exception_reaches_the_log(caplog, monkeypatch):
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    install_thread_hook()
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        t = threading.Thread(target=lambda: 1 / 0, name="probe")
        t.start()
        t.join()
    assert "Необработанная ошибка в потоке probe" in caplog.text


def test_corrupt_usage_file_is_set_aside_not_overwritten(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text("{обрыв", encoding="utf-8")
    UsageTracker(path, "s").add(UsageRecord("шаг", "GigaChat/GigaChat-3-Pro", 10, 5, 0.1, False))
    assert len(json.loads(path.read_text(encoding="utf-8"))["calls"]) == 1
    saved = list(tmp_path.glob("usage.json.corrupt-*"))
    assert len(saved) == 1 and saved[0].read_text(encoding="utf-8") == "{обрыв"


def test_corrupt_budget_file_is_set_aside(tmp_path):
    path = tmp_path / "llm_budget.json"
    path.write_text("не json", encoding="utf-8")
    budget = DailyBudget(path)
    budget.add(1.5)
    assert budget.spent() == 1.5 and len(list(tmp_path.glob("llm_budget.json.corrupt-*"))) == 1


def test_corrupt_cache_file_is_removed_and_model_is_called(tmp_path, caplog):
    backend = FakeBackend(["свежий"])
    client = LLMClient(backend, cache_dir=tmp_path)
    msgs = [{"role": "user", "content": "x"}]
    key = client._cache_key("GigaChat/GigaChat-3-Pro", msgs, 10, 0.2, False)
    (tmp_path / f"{key}.json").write_text("{", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        res = client.complete(msgs, step="t", max_tokens=10)
    assert res.text == "свежий" and len(backend.calls) == 1 and "повреждён" in caplog.text


def test_one_corrupt_project_does_not_break_the_list(tmp_path):
    app, c = make(tmp_path)
    ids = [c.post("/projects", json={"text": TEXT}).json()["id"] for _ in range(3)]
    (tmp_path / "projects" / ids[0] / "project.json").write_text("{", encoding="utf-8")
    listed = [p["id"] for p in c.get("/projects").json()]
    assert sorted(listed) == sorted(ids[1:])
    r = c.get(f"/projects/{ids[0]}")
    assert r.status_code == 500 and r.json()["error"] == "corrupt_file" and r.json()["requestId"]


def test_gateway_failure_in_step_shows_neutral_text(tmp_path):
    _, c = make(tmp_path, GatewayError("upstream secret body"))
    p = c.post("/projects", json={"text": TEXT}).json()
    err = c.get(f"/projects/{p['id']}").json()["error"]
    assert "Сервис генерации текста не ответил" in err
    assert "secret" not in err and "модел" not in err.lower()


def test_gateway_error_in_api_hides_gateway_text(tmp_path):
    _, c = make(tmp_path, GatewayError("upstream secret body"))
    r = c.post("/run", json={"text": TEXT})
    assert r.status_code == 502 and r.json()["error"] == "gateway_error" and r.json()["requestId"]
    assert "secret" not in r.json()["message"]


class ReviewDown(FakeBackend):
    def __call__(self, model, messages, max_tokens, temperature, json_mode):
        if messages[0]["content"].startswith("Ты рецензент"):
            raise GatewayError("Шлюз недоступен: HTTP 502")
        return super().__call__(model, messages, max_tokens, temperature, json_mode)


def test_review_failure_is_marked_logged_and_reported(caplog):
    run, sk, req = run_data()
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        kit = build_assessment(LLMClient(ReviewDown([reply(M1), reply(M2)])), sk, req)
    assert all(m.get("reviewError") for m in kit["modules"] if m["questions"])
    assert "Вторая проверка ключей модуля" in caplog.text
    item = by_number(build_report(run, kit))[3]
    assert "Вторая проверка ключей не выполнена в модулях" in item["message"]


def test_health_reports_checks(tmp_path):
    _, c = make(tmp_path)
    body = c.get("/health").json()
    assert body["status"] == "ok" and body["checks"] == {"dataDir": "ok", "watchdog": "off"} and body["watchdogErrors"] == 0
    assert "set-cookie" not in c.get("/health").headers


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="права POSIX, не root")
def test_health_degraded_when_data_dir_is_not_writable(tmp_path):
    _, c = make(tmp_path)
    (tmp_path / "projects").mkdir(exist_ok=True)
    (tmp_path / "projects").chmod(0o500)
    try:
        r = c.get("/health")
        assert r.status_code == 503 and r.json()["status"] == "degraded" and r.json()["checks"]["dataDir"] == "error"
    finally:
        (tmp_path / "projects").chmod(0o700)


def test_health_degraded_when_watchdog_thread_is_dead(tmp_path):
    app, c = make(tmp_path, background=True)
    thread = app.state.service._watchdog_thread
    assert thread is not None and c.get("/health").json()["checks"]["watchdog"] == "ok"
    app.state.service._watchdog_thread = threading.Thread(target=lambda: None)
    r = c.get("/health")
    assert r.status_code == 503 and r.json()["checks"]["watchdog"] == "stopped"
