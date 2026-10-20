import json
import time

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.api.projects import ProjectService
from app.config import get_settings
from app.llm import BudgetExceeded, Deadline, GatewayError, LLMClient, StepTimeout
from fakes import FakeBackend
from app.storage.projects import ProjectStore

from test_assessment import M1, M2, OK, reply
from test_pipeline_steps import draft, intake_reply
from test_projects_api import ANSWERS, started


class SlowBackend(FakeBackend):
    """Вызов с номером slow_call (с нуля) отвечает после паузы: к следующему вызову срок шага уже вышел."""

    def __init__(self, responses, slow_call, pause):
        super().__init__(responses)
        self.slow_call, self.pause = slow_call, pause

    def __call__(self, *args, **kwargs):
        n = len(self.calls)
        out = super().__call__(*args, **kwargs)
        if n == self.slow_call:
            time.sleep(self.pause)
        return out


def make(tmp_path, backend, **kw):
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none", background=False)
    return app, TestClient(app, raise_server_exceptions=False)


def test_deadline_stops_model_calls():
    d = Deadline(0.05, "Шаг")
    d.check()
    time.sleep(0.08)
    try:
        d.check()
    except StepTimeout as e:
        assert "не уложился" in str(e) and "можно повторить" in str(e)
    else:
        raise AssertionError("срок вышел, а вызов не остановлен")


def short_timeouts(monkeypatch, **fields):
    """Сроки короче допустимого в окружении: подменяем готовые настройки."""
    import dataclasses

    from app import config

    base = config._load_settings()
    monkeypatch.setattr(config, "_load_settings", lambda: dataclasses.replace(base, **fields))
    get_settings.cache_clear()


def test_kit_timeout_keeps_ready_modules(tmp_path, monkeypatch):
    short_timeouts(monkeypatch, step_timeout_kit=1)
    # вызов 3 (проверка ключей первого модуля) идёт дольше срока: второй модуль уже не стартует
    backend = SlowBackend([intake_reply(audience="школьники"), draft(), reply(M1), OK], slow_call=3, pause=1.2)
    _, c = make(tmp_path, backend)
    pid, _ = started(c)
    c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False})
    p = c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).json()
    assert p["stage"] == "kit" and not p["running"]
    assert "не уложился" in p["error"] and "Готовая часть сохранена" in p["error"]
    kit = json.loads((tmp_path / "projects" / pid / "assessment.json").read_text(encoding="utf-8"))
    by_id = {m["moduleId"]: m for m in kit["modules"]}
    assert by_id["m1"]["questions"] and by_id["m2"]["errors"] and kit["timedOut"] and not kit["budgetExceeded"]


def test_watchdog_fails_hung_step(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    svc = ProjectService(store, lambda pid, tag="usage": LLMClient(FakeBackend([intake_reply(audience="школьники")]), None), background=False)
    pid = svc.create("Нужна программа по Python для школьников", [])["id"]
    p = store.read(pid, "project.json")
    now = int(time.time() * 1000)
    store.write(pid, "project.json", dict(p, running=True, nextStage="clarify", error=None, deadline=now - 120_000))
    svc.sweep()
    assert store.read(pid, "project.json")["running"] is True  # пока не в списке выполняемых
    svc._active.add(pid)
    svc.sweep()
    got = store.read(pid, "project.json")
    assert not got["running"] and "не уложился" in got["error"]


def test_watchdog_waits_for_grace_period(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    svc = ProjectService(store, lambda pid, tag="usage": LLMClient(FakeBackend([intake_reply(audience="школьники")]), None), background=False)
    pid = svc.create("Нужна программа по Python для школьников", [])["id"]
    p = store.read(pid, "project.json")
    store.write(pid, "project.json", dict(p, running=True, nextStage="clarify", error=None, deadline=int(time.time() * 1000) - 5_000))
    svc._active.add(pid)
    svc.sweep()
    assert store.read(pid, "project.json")["running"] is True


def test_internal_error_has_request_id_and_no_traceback(tmp_path):
    app, c = make(tmp_path, FakeBackend([]))

    @app.get("/boom")
    def boom():
        raise RuntimeError("секретная трассировка")

    r = c.get("/boom")
    body = r.json()
    assert r.status_code == 500 and body["error"] == "internal" and len(body["requestId"]) == 8
    assert "секретная" not in r.text and "Traceback" not in r.text


def test_known_errors_use_one_format(tmp_path):
    app, c = make(tmp_path, FakeBackend([]))
    r = c.get("/projects/zzzzzzzz")
    assert r.status_code == 404 and r.json() == {"error": "not_found", "message": "Проект не найден"}
    pid, _ = started(c)
    r = c.post(f"/projects/{pid}/approve", json={"acceptIssues": False})
    assert r.status_code == 409 and r.json()["error"] == "conflict" and r.json()["message"]
    r = c.post("/projects", json={"text": "  ", "references": []})
    assert r.status_code == 422 and r.json()["error"] == "bad_request"
    r = c.post("/run", json={"nope": 1})
    assert r.status_code == 422 and r.json()["error"] == "bad_request" and "text" in r.json()["message"]
    assert c.get("/projects/%2e%2e/export/docx").json()["error"] == "not_found"


def test_gateway_budget_and_timeout_codes(tmp_path):
    for exc, status, code in [(BudgetExceeded("лимит"), 429, "budget_exceeded"), (GatewayError("шлюз недоступен"), 502, "gateway_error"),
                              (StepTimeout("Шаг не уложился"), 504, "step_timeout")]:
        _, c = make(tmp_path, FakeBackend([exc]))
        r = c.post("/run", json={"text": "Программа по Python для школьников, 16 часов"})
        assert r.status_code == status and r.json()["error"] == code and r.json()["message"]


def test_run_timeout_returns_partial_assessment(tmp_path, monkeypatch):
    short_timeouts(monkeypatch, step_timeout_intake=1, step_timeout_skeleton=1, step_timeout_kit=1)
    backend = SlowBackend([intake_reply(audience="школьники"), draft(), reply(M1), OK], slow_call=3, pause=3.2)
    _, c = make(tmp_path, backend)
    r = c.post("/run", json={"text": "Программа по Python для школьников, 16 часов", "assessment": True, "answers": ANSWERS})
    body = r.json()
    assert r.status_code == 504 and body["error"] == "step_timeout" and "не уложился" in body["message"]
    modules = {m["moduleId"]: m for m in body["partial"]["assessment"]["modules"]}
    assert modules["m1"]["questions"] and modules["m2"]["errors"]
